#!/usr/bin/env python3
"""
Translate a (TVF-expanded) Calibre SVRF DRC deck into a KLayout DRC deck.

Usage:
  svrf2klayout.py expanded.svrf out.drc [--name ICS55]

The generated deck embeds svrf_runtime.rb, which implements the SVRF
operations on top of the KLayout DRC DSL. Rules are executed lazily: derived
layers are evaluated on first use and cached.

Run-time variables (klayout -rd):
  input, topcell, report, log     (files; log is optional)
  thr / threads                   number of threads
  select / unselect               regexp of rule names to run / skip
  flat                            "1" -> flat mode (default deep)
  densityRules                    "False" disables density rules
  release                         "0" keeps every computed layer to the end (default: release
                                  layers no later rule needs, README "Release of computed layers")
  release_check / mem_log         "1": check the static dependencies / log memory per rule
  chip_level                      on (default) | off | auto: chip border / seal ring rules
                                  (CHIP_LEVEL_RX and the --extra rules); auto runs them only
                                  with SRINGBLK shapes
  density_edge                    skip (default) | check: skip = windows of the windowed DENSITY
                                  rules overlapping SRINGBLK are not checked (deliberate deviation
                                  from Calibre, svrf_runtime.rb sv_density_edge_mode); check =
                                  Calibre (all parity scripts)
  blackbox_cells                  "RE1 RE2 ...": Ruby regexps (blank separated, whole cell name,
                                  case-insensitive); the matching cells and everything below them
                                  are removed from every rule input, density windows over them are
                                  not checked (svrf_runtime.rb sv_blackbox_setup). Default: none
  <SWITCH>=<value>                override any #DEFINE switch (e.g. OPEN_RECOMMENDED_ON=YES)
"""

import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import svrf_parse as P  # noqa: E402


def rb_str(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"').replace('#', '\\#') + '"'


def rb_num(v):
    if v == int(v) and abs(v) < 1e12:
        return '%d.0' % int(v)
    return repr(float(v))


def rb_cons(c):
    if not c:
        return '[]'
    return '[' + ', '.join('[%s, %s]' % (rb_str(op), rb_num(v)) for op, v in c) + ']'


class Gen:
    def __init__(self, deck):
        self.deck = deck
        self.layer_numbers = {}   # name -> [numbers]
        self.num_poly = {}        # number -> [(l,d)]
        self.num_text = {}        # number -> [(l,t)]
        self.unsupported = []
        self.out = []
        self.rule_names = []
        self.warnings = []
        self.incremental = False   # DRC INCREMENTAL CONNECT YES seen
        self.nconnect = 0          # CONNECT statements emitted so far (connectivity stage)
        self.text_layers = set()
        self._collect_layers(deck.stmts)
        self._collect_text_usage(deck.stmts)
        self.conn_layers = set()
        self.global_defs = {}
        self.local_defs = {}
        self.global_names = set(self.layer_numbers)

        def fc(s, p):
            if s[0] == 'connect':
                for x in s[2]:
                    self.conn_layers.add(x.upper())
                if s[3]:
                    self.conn_layers.add(s[3].upper())
            elif s[0] == 'assign' and not any(q[0] == 'rule' for q in p):
                self.global_defs.setdefault(s[1].upper(), s[2])
                self.global_names.add(s[1].upper())
        P.walk_stmts(deck.stmts, fc)

    # Layer lookups in the generated code: s["X"] / $sv_G["X"] and the lazy sv_lzn(s, "X"). The
    # names a definition or rule looks up are its static dependencies; the runtime releases a
    # computed global layer once no rule left to run can need it (SvScope#release_unneeded).
    # Operations that use the connectivity depend on all CONNECT layers ("@CONN"), the direct
    # sv_input of DRAWN on the input layer cache ("@INPUTS").
    REF_RX = re.compile(r'(?:(?:\$sv_G|(?<![\w$])s)\[|sv_lzn\((?:\$sv_G|s), )"((?:[^"\\]|\\.)*)"')
    CONN_RX = re.compile(r'\bsv_(?:nets|stamp|net_area_ratio|nar|net_area|net_sel|pathchk)\(|:connected =>|:netbase_[ab] =>')

    def refs(self, code):
        r = set(re.sub(r'\\(.)', r'\1', m).upper() for m in self.REF_RX.findall(code))
        if self.CONN_RX.search(code):
            r.add('@CONN')
        if 'sv_input(' in code:
            r.add('@INPUTS')
        return sorted(r)

    @staticmethod
    def deps_rb(deps):
        return '[' + ', '.join(rb_str(d) for d in deps) + ']'

    def net_base(self, n, depth=0):
        """name of a layer in the connectivity from which n derives"""
        if depth > 50 or not isinstance(n, P.Node):
            return None
        if n.op == 'name':
            nm = n.kw['name'].upper()
            if nm in self.conn_layers:
                return n.kw['name']
            d = self.local_defs.get(nm) or self.global_defs.get(nm)
            return self.net_base(d, depth + 1) if d is not None else None
        if n.op == 'stamp':
            return self.net_base(n.args[1], depth + 1)
        if n.op in ('bool', 'nary', 'sel', 'copy', 'bracket', 'negbracket', 'size', 'with_width', 'area', 'rectangle',
                    'holes', 'enclose_rect', 'net_area_ratio', 'net_area', 'esel'):
            return self.net_base(n.args[0], depth + 1) if n.args else None
        return None

    # -- layer bookkeeping --
    def _collect_layers(self, stmts):
        def f(s, p):
            if s[0] == 'layermap':
                _, gl, kind, gd, num = s
                if kind == 'DATATYPE':
                    self.num_poly.setdefault(num, []).append((gl, gd))
                else:
                    self.num_text.setdefault(num, []).append((gl, gd))
            elif s[0] == 'layer':
                self.layer_numbers[s[1].upper()] = s[2]
        P.walk_stmts(stmts, f)

    def _collect_text_usage(self, stmts):
        def visit(n):
            if not isinstance(n, P.Node):
                return
            if n.op == 'with_text':
                t = n.args[1]
                if t.op == 'name' and not n.kw.get('all_text'):
                    self.text_layers.add(t.kw['name'].upper())
            for a in n.args:
                visit(a)
            for v in n.kw.values():
                if isinstance(v, P.Node):
                    visit(v)

        def f(s, p):
            if s[0] in ('assign',):
                visit(s[2])
            elif s[0] == 'out':
                visit(s[1])
        P.walk_stmts(stmts, f)

    def layer_specs(self, name, text=False):
        nums = self.layer_numbers.get(name.upper(), [])
        specs = []
        for n in nums:
            m = self.num_text if text else self.num_poly
            if n in m:
                specs.extend(m[n])
            elif not text and n not in self.num_text:
                # unmapped number: GDS layer n datatype 0
                specs.append((n, 0))
        return specs

    # -- expression codegen --
    def expr(self, n, sc):
        m = getattr(self, 'x_' + n.op, None)
        if m is None:
            raise NotImplementedError('op %s' % n.op)
        return m(n, sc)

    def x_name(self, n, sc):
        return '%s[%s]' % (sc, rb_str(n.kw['name']))

    def x_bracket(self, n, sc):
        return self.expr(n.args[0], sc)

    x_negbracket = x_bracket

    # Rough cost of proving a layer empty, used to order the operands of the
    # lazy operations (svrf_runtime.rb SvLazy): through a lazy operation it is
    # the cost of its cheapest short-circuiting operand, otherwise the sum of
    # the inputs plus the operation. Checks and other measurements are
    # expensive; global layers are shared and count as free.
    HEAVY_OPS = ('check', 'density', 'dfm_space', 'dfm_property', 'net_area', 'net_area_ratio',
                 'rect_enc', 'area_ratio')

    def cost(self, n, seen=None):
        seen = set() if seen is None else seen
        while n.op in ('bracket', 'negbracket'):
            n = n.args[0]
        if n.op == 'name':
            k = n.kw['name'].upper()
            d = getattr(self, 'local_defs', {}).get(k)
            if d is None or k in seen:
                return 0
            memo = self.__dict__.setdefault('_cost_memo', {})
            # keep the dict alive: a freed one's id is reused by the next rule's (stale costs,
            # output that changed from run to run)
            self.__dict__.setdefault('_cost_keep', {})[id(self.local_defs)] = self.local_defs
            key = (id(self.local_defs), k)
            if key not in memo:
                memo[key] = self.cost(d, seen | {k})
            return memo[key]
        args = n.args
        if n.op == 'bool' and len(args) == 2 and n.kw.get('op_') in ('NOT', 'AND'):
            return 1 + self.cost(args[0], seen)
        if n.op == 'esel':
            c = self.cost(args[0], seen)
            if self._esel_b_cuts(n):
                c = min(c, self.cost(args[1], seen))
            return 1 + c
        if n.op == 'check' and len(args) > 1 and self._check_cuts(n):
            return 10 + min(self.cost(args[0], seen), self.cost(args[1], seen))
        sub = list(args) + [v for v in n.kw.values() if isinstance(v, P.Node)]
        return (10 if n.op in self.HEAVY_OPS else 1) + sum(self.cost(a, seen) for a in sub)

    @staticmethod
    def _esel_b_cuts(n):
        return not n.kw.get('neg') and n.kw['kind'] != 'outside_edge' and not n.kw.get('cons')

    @staticmethod
    def _check_cuts(n):
        return n.kw['kind'] in ('ext', 'int', 'enc') and not n.kw.get('outside_also') \
            and 'connected' not in n.kw and not n.kw.get('negout')

    def lazy_order(self, a, b):
        """'true' if operand b is the cheaper one to probe first."""
        return 'true' if self.cost(b) < self.cost(a) else 'false'

    def lazy(self, n, sc):
        """Operand as an SvLazy (svrf_runtime.rb): plain layer names can tell whether
        they are computed already, anything else is wrapped in a block."""
        while n.op in ('bracket', 'negbracket'):
            n = n.args[0]
        if n.op == 'name':
            return 'sv_lzn(%s, %s)' % (sc, rb_str(n.kw['name']))
        return 'sv_lz { %s }' % self.expr(n, sc)

    def x_str(self, n, sc):
        return rb_str(n.kw['value'])

    def x_copy(self, n, sc):
        return self.expr(n.args[0], sc)

    def x_bool(self, n, sc):
        op = n.kw['op_']
        if len(n.args) > 2:
            return 'sv_nary(%s, %s)' % (rb_str(op), ', '.join(self.expr(a, sc) for a in n.args))
        if op in ('NOT', 'AND'):
            return 'sv_bool_lz(%s, %s, %s)' % (rb_str(op), self.lazy(n.args[0], sc), self.lazy(n.args[1], sc))
        return 'sv_bool(%s, %s, %s)' % (rb_str(op), self.expr(n.args[0], sc), self.expr(n.args[1], sc))

    def x_nary(self, n, sc):
        return 'sv_nary(%s, %s)' % (rb_str(n.kw['op_']), ', '.join(self.expr(a, sc) for a in n.args))

    def x_edge_or(self, n, sc):
        return 'sv_edge_or(%s, %s)' % (self.expr(n.args[0], sc), self.expr(n.args[1], sc))

    def _opts(self, d):
        parts = []
        for k, v in d.items():
            if isinstance(v, P.Node):
                vs = self._cur_expr(v)
            elif isinstance(v, bool):
                vs = 'true' if v else 'false'
            elif isinstance(v, (int, float)):
                vs = rb_num(v)
            elif isinstance(v, str) and k == 'bases':
                vs = v
            elif isinstance(v, str):
                vs = rb_str(v)
            elif isinstance(v, list):
                if v and isinstance(v[0], tuple) and len(v[0]) == 2 and isinstance(v[0][0], str):
                    vs = rb_cons(v)
                else:
                    vs = repr(v)
            elif v is None:
                vs = 'nil'
            else:
                vs = repr(v)
            parts.append(':%s => %s' % (k, vs))
        return '{' + ', '.join(parts) + '}'

    def x_sel(self, n, sc):
        kw = {k: v for k, v in n.kw.items() if k in ('singular', 'by_net')}
        return 'sv_sel_any(%s, %s, %s, %s, %s, %s)' % (
            rb_str(n.kw['kind']), self.expr(n.args[0], sc), self.expr(n.args[1], sc),
            rb_cons(n.kw.get('cons')), 'true' if n.kw.get('neg') else 'false', self._opts(kw))

    def x_esel(self, n, sc):
        return 'sv_esel_lz(%s, %s, %s, %s, %s, %s)' % (
            rb_str(n.kw['kind']), self.lazy(n.args[0], sc), self.lazy(n.args[1], sc),
            rb_cons(n.kw.get('cons')), 'true' if n.kw.get('neg') else 'false',
            self.lazy_order(n.args[0], n.args[1]))

    def x_size(self, n, sc):
        kw = dict(n.kw)
        d = kw.pop('d')
        self._sc = sc
        return 'sv_size(%s, %s, %s)' % (self.expr(n.args[0], sc), rb_num(d), self._opts(kw))

    def _cur_expr(self, v):
        return self.expr(v, self._sc)

    def x_check(self, n, sc):
        kw = dict(n.kw)
        kind = kw.pop('kind')
        cons = kw.pop('cons')
        args = n.args
        out = None
        if args[0].op in ('bracket', 'negbracket'):
            out = 1
        if len(args) > 1 and args[1].op in ('bracket', 'negbracket'):
            out = 2
        if out:
            kw['out'] = out
            if args[out - 1].op == 'negbracket':
                kw['negout'] = True
        if 'connected' in kw:
            ba = self.net_base(args[0])
            bb = self.net_base(args[1]) if len(args) > 1 else None
            if ba:
                kw['netbase_a'] = P.Name(ba)
            if bb:
                kw['netbase_b'] = P.Name(bb)
        self._sc = sc
        if len(args) > 1:
            a, b = self.lazy(args[0], sc), self.lazy(args[1], sc)
            return 'sv_check_lz(%s, %s, %s, %s, %s, %s)' % (rb_str(kind), a, b, rb_cons(cons), self._opts(kw),
                                                         self.lazy_order(args[0], args[1]))
        a = self.expr(args[0], sc)
        return 'sv_check(%s, %s, nil, %s, %s)' % (rb_str(kind), a, rb_cons(cons), self._opts(kw))

    def x_area(self, n, sc):
        return 'sv_area(%s, %s, %s)' % (self.expr(n.args[0], sc), rb_cons(n.kw['cons']),
                                        'true' if n.kw.get('neg') else 'false')

    def x_perimeter(self, n, sc):
        return 'sv_perimeter(%s, %s, %s)' % (self.expr(n.args[0], sc), rb_cons(n.kw['cons']),
                                             'true' if n.kw.get('neg') else 'false')

    def x_length(self, n, sc):
        return 'sv_length(%s, %s, %s)' % (self.expr(n.args[0], sc), rb_cons(n.kw['cons']),
                                          'true' if n.kw.get('neg') else 'false')

    def x_angle(self, n, sc):
        return 'sv_angle(%s, %s, %s)' % (self.expr(n.args[0], sc), rb_cons(n.kw['cons']),
                                         'true' if n.kw.get('neg') else 'false')

    def x_holes(self, n, sc):
        self._sc = sc
        return 'sv_holes(%s, %s)' % (self.expr(n.args[0], sc), self._opts(n.kw))

    def x_donut(self, n, sc):
        return 'sv_donut(%s, %s, %s)' % (self.expr(n.args[0], sc), rb_cons(n.kw.get('cons')),
                                         'true' if n.kw.get('neg') else 'false')

    def x_extent(self, n, sc):
        layers = list(n.kw.get('layers') or [])
        ign = set(x.upper() for x in (n.kw.get('ignore') or []))
        if not layers and ign:
            # all original layers except the ignored ones
            layers = [nm for nm in self.layer_numbers if nm not in ign and self.layer_specs(nm)]
        if layers:
            ls = []
            for l in layers:
                if isinstance(l, P.Node):
                    ls.append(self.expr(l, sc))
                elif l.upper() not in ign:
                    ls.append('%s[%s]' % (sc, rb_str(l)))
            return 'sv_extent({:layers => [%s]})' % ', '.join(ls)
        return 'sv_extent()'

    def x_extents(self, n, sc):
        return 'sv_extents(%s)' % self.expr(n.args[0], sc)

    def x_expand_edge(self, n, sc):
        self._sc = sc
        return 'sv_expand_edge(%s, %s)' % (self.expr(n.args[0], sc), self._opts(n.kw))

    def x_convex_edge(self, n, sc):
        self._sc = sc
        return 'sv_convex_edge(%s, %s)' % (self.expr(n.args[0], sc), self._opts(n.kw))

    def x_with_width(self, n, sc):
        return 'sv_with_width(%s, %s, %s)' % (self.expr(n.args[0], sc), rb_cons(n.kw['cons']),
                                              'true' if n.kw.get('neg') else 'false')

    def x_with_text(self, n, sc):
        t = n.args[1]
        if n.kw.get('all_text'):
            tl = 'sv_text_all'
        elif t.op == 'name':
            specs = self.layer_specs(t.kw['name'], text=True)
            tl = 'sv_text(%s)' % repr([list(s) for s in specs])
        else:
            raise NotImplementedError('WITH TEXT on derived text layer')
        return 'sv_with_text(%s, %s, %s, %s)' % (self.expr(n.args[0], sc), tl, rb_str(n.kw['pattern']),
                                                 'true' if n.kw.get('neg') else 'false')

    def x_rectangle(self, n, sc):
        self._sc = sc
        return 'sv_rectangle(%s, %s)' % (self.expr(n.args[0], sc), self._opts(n.kw))

    def x_enclose_rect(self, n, sc):
        kw = dict(n.kw)
        w = kw.pop('w')
        l = kw.pop('l')
        self._sc = sc
        return 'sv_enclose_rect(%s, %s, %s, %s)' % (self.expr(n.args[0], sc), rb_num(w), rb_num(l), self._opts(kw))

    def x_rect_enc(self, n, sc):
        goods = '[' + ', '.join('[' + ', '.join('[%s, %s]' % (rb_num(v), 'true' if o else 'false') for v, o in g)
                                + ']' for g in n.kw['goods']) + ']'
        kw = {k: v for k, v in n.kw.items() if k not in ('goods', 'bads')}
        self._sc = sc
        return 'sv_rect_enc(%s, %s, %s, %s)' % (self.expr(n.args[0], sc), self.expr(n.args[1], sc), goods,
                                               self._opts(kw))

    def x_density(self, n, sc):
        kw = dict(n.kw)
        cons = kw.pop('cons')
        if 'inside_of_box' in kw:
            kw['inside_of_box'] = list(kw['inside_of_box'])
        self._sc = sc
        return 'sv_density([%s], %s, %s)' % (', '.join(self.expr(a, sc) for a in n.args), rb_cons(cons),
                                             self._opts(kw))

    def x_dfm_space(self, n, sc):
        kw = dict(n.kw)
        cons = kw.pop('cons')
        return 'sv_dfm_space([%s], %s, %s)' % (', '.join(self.expr(a, sc) for a in n.args), rb_cons(cons),
                                               self._opts(kw))

    def x_dfm_copy(self, n, sc):
        return 'sv_dfm_copy(%s, %s)' % (self.expr(n.args[0], sc), rb_str(n.kw.get('mode') or ''))

    def x_dfm_property(self, n, sc):
        props = '[' + ', '.join('[%s, %s]' % (rb_str(e), rb_cons(c)) for e, c in n.kw.get('props')) + ']'
        return 'sv_dfm_property([%s], %s)' % (', '.join(self.expr(a, sc) for a in n.args), props)

    @staticmethod
    def nar_lambda(expr, names):
        """Calibre NET AREA RATIO expression -> Ruby lambda { |a, p| ... } over the per net
        areas a[name] (um2) and perimeters p[name] (um). !!X is 1 if X is not zero."""
        toks = expr.split() if expr else None
        if not toks:
            # default: AREA(first) / AREA(last)
            return 'lambda { |a, p| a[%s] / a[%s] }' % (rb_str(names[0]), rb_str(names[-1]))
        out = []
        i = 0

        def atom(i):
            t = toks[i].upper()
            if t in ('AREA', 'PERIMETER') and toks[i + 1] == '(' and toks[i + 3] == ')':
                ln = toks[i + 2].upper()
                if ln not in names:
                    raise NotImplementedError('NET AREA RATIO expression layer %s' % ln)
                return '%s[%s]' % ('a' if t == 'AREA' else 'p', rb_str(ln)), i + 4
            if t == '(':
                depth, j = 1, i + 1
                while depth:
                    depth += {'(': 1, ')': -1}.get(toks[j], 0)
                    j += 1
                inner, _ = conv(toks[i + 1:j - 1])
                return '(%s)' % inner, j
            if t == '!':
                k = i
                while toks[k] == '!':
                    k += 1
                x, j = atom(k)
                odd = (k - i) % 2 == 1
                return '((%s) %s 0 ? 1.0 : 0.0)' % (x, '==' if odd else '!='), j
            float(toks[i])
            return toks[i] if '.' in toks[i] or 'e' in toks[i].lower() else toks[i] + '.0', i + 1

        def conv(tl):
            nonlocal toks
            save = toks
            toks = tl
            res, j = [], 0
            while j < len(toks):
                if toks[j] in '+-*/':
                    res.append(toks[j])
                    j += 1
                    continue
                x, j = atom(j)
                res.append(x)
            toks = save
            return ' '.join(res), j
        body, _ = conv(toks)
        return 'lambda { |a, p| %s }' % body

    def x_net_area(self, n, sc):
        return 'sv_net_area(%s, %s, %d)' % (self.expr(n.args[0], sc), rb_cons(n.kw['cons']), self.nconnect)

    def x_net_area_ratio(self, n, sc):
        if self.incremental:
            names = [a.kw['name'].upper() if a.op == 'name' else None for a in n.args]
            if None in names:
                raise NotImplementedError('NET AREA RATIO on an expression')
            acc = n.kw.get('accumulate')
            if acc is None:
                accs = 'nil'
            elif acc is True:
                accs = 'true'
            else:
                accs = self.expr(acc, sc)
            bases = []
            for a in n.args:
                b = self.net_base(a)
                bases.append(('%s[%s]' % (sc, rb_str(b))) if b and b.upper() != a.kw['name'].upper() else 'nil')
            return 'sv_nar([%s], [%s], %s, %s, %d, %s, [%s])' % (
                ', '.join(self.expr(a, sc) for a in n.args), ', '.join(rb_str(x) for x in names),
                self.nar_lambda(n.kw.get('expr'), names), rb_cons(n.kw['cons']), self.nconnect, accs,
                ', '.join(bases))
        kw = dict(n.kw)
        cons = kw.pop('cons')
        expr = kw.pop('expr')
        bases = [self.net_base(a) for a in n.args]
        kw['bases'] = '[' + ', '.join(('%s[%s]' % (sc, rb_str(b))) if b else 'nil' for b in bases) + ']'
        self._sc = sc
        return 'sv_net_area_ratio([%s], %s, %s, %s)' % (', '.join(self.expr(a, sc) for a in n.args),
                                                        rb_str(expr) if expr else 'nil', rb_cons(cons),
                                                        self._opts(kw))

    def x_stamp(self, n, sc):
        b = self.net_base(n.args[1])
        return 'sv_stamp(%s, %s, %s)' % (self.expr(n.args[0], sc), self.expr(n.args[1], sc),
                                         ('%s[%s]' % (sc, rb_str(b))) if b else 'nil')

    def x_drawn(self, n, sc):
        specs = sorted(set(tuple(x) for nm in self.layer_numbers for x in self.layer_specs(nm)))
        return 'sv_drawn(%s, [%s])' % (rb_str(n.kw['kind']), ', '.join('sv_input([[%d, %d]])' % x for x in specs))

    def x_area_ratio(self, n, sc):
        raise NotImplementedError('AREA RATIO')

    # -- statements --
    def emit(self, s, ind=0):
        self.out.append('  ' * ind + s)

    def gen_stmts(self, stmts, ind, sc, in_rule=False):
        for s in stmts:
            k = s[0]
            if k == 'define':
                self.emit('sv_define(%s, %s)' % (rb_str(s[1]), rb_str(s[2])), ind)
            elif k == 'ifdef':
                _, name, val, neg, body, other = s
                cond = 'sv_ifdef(%s, %s)' % (rb_str(name), rb_str(val) if val is not None else 'nil')
                if neg:
                    cond = '!' + cond
                self.emit('if %s' % cond, ind)
                self.gen_stmts(body, ind + 1, sc, in_rule)
                if other:
                    self.emit('else', ind)
                    self.gen_stmts(other, ind + 1, sc, in_rule)
                self.emit('end', ind)
            elif k == 'layer':
                name = s[1]
                specs = self.layer_specs(name)
                self.emit('%s.define(%s, []) { sv_input(%s) }' % (sc, rb_str(name), repr([list(x) for x in specs])),
                          ind)
            elif k == 'directive' and ' '.join(s[1].upper().split()) == 'DRC INCREMENTAL CONNECT YES':
                self.incremental = True
                self.emit('$sv_incremental = true', ind)
                # the per stage re-extraction (clear_connections) only works in flat mode
                self.emit('flat', ind)
                self.emit('$sv_flat = true', ind)
            elif k in ('layermap', 'layermap_range', 'variable', 'directive', 'error'):
                if k == 'error':
                    self.warnings.append(s)
                    self.emit('# PARSE ERROR: %s' % s[2], ind)
                continue
            elif k == 'assign':
                name, e = s[1], s[2]
                try:
                    code = self.expr(e, sc)
                    if in_rule:
                        self.emit('%s.define(%s) { %s }' % (sc, rb_str(name), code), ind)
                    else:
                        self.emit('%s.define(%s, %s) { %s }' % (sc, rb_str(name), self.deps_rb(self.refs(code)),
                                                               code), ind)
                        m = re.match(r'sv_nar\(.*\]\], (\d+), ', code)
                        if m:
                            # a global NET AREA RATIO layer (ACCUMULATE start / step): computed
                            # together with the others of its stage (sv_nar_prefetch)
                            self.emit('sv_nar_stage_layer(%s, %s)' % (rb_str(name), m.group(1)), ind)
                except NotImplementedError as ex:
                    self.unsupported.append((name, str(ex)))
                    self.emit('%s.define(%s) { raise "SVRF unsupported: %s" }' % (sc, rb_str(name), str(ex)), ind)
            elif k == 'connect':
                _, soft, layers, via = s
                self.emit('sv_connect(%s, %s%s)' % ('[' + ', '.join(rb_str(x) for x in layers) + ']',
                                                    rb_str(via) if via else 'nil', ', true' if soft else ''), ind)
                self.nconnect += 1
            elif k == 'rule':
                _, name, comments, body, ln = s
                desc = ' '.join(comments)
                self.rule_names.append(name)
                head = len(self.out)
                self.emit('', ind)   # the sv_rule line, once the dependencies are known
                self.emit('s = SvScope.new(self, $sv_G, %s)' % rb_str(name), ind + 1)
                self.local_defs = {}
                P.walk_stmts(body, lambda q, pth: self.local_defs.setdefault(q[1].upper(), q[2])
                             if q[0] == 'assign' else None)
                self.gen_stmts(body, ind + 1, 's', in_rule=True)
                self.emit('end', ind)
                # global layers the rule may use: every name its code looks up that is not one of
                # its own layers (a local name that is also global counts: it may be defined in
                # one #IFDEF branch only)
                refs = self.refs('\n'.join(self.out[head:]))
                deps = [r for r in refs if r.startswith('@') or r not in self.local_defs or r in self.global_names]
                self.out[head] = '  ' * ind + 'sv_rule(%s, %s, %s) do |outs|' % (rb_str(name), rb_str(desc),
                                                                              self.deps_rb(deps))
            elif k == 'out':
                e = s[1]
                try:
                    code = self.expr(e, sc)
                    self.emit('outs << proc { %s }' % code, ind)
                except NotImplementedError as ex:
                    self.unsupported.append(('out@%d' % s[2], str(ex)))
                    self.emit('raise "SVRF unsupported: %s"' % str(ex), ind)
            else:
                raise RuntimeError('unknown stmt %s' % k)


PRELUDE = r'''# frozen_string_literal: false
# ============================================================================
# KLayout DRC deck for {name}
#
# AUTOMATICALLY GENERATED by hacking/svrf2klayout/svrf2klayout.py from the
# Calibre SVRF deck {src}
# Do not edit by hand: edit the translator/runtime and regenerate.
#
# DELIBERATE DEVIATION FROM CALIBRE (default): -rd density_edge=skip does not check the
# windows of the windowed density rules (DENSITY ... WINDOW: *_D_1 / *_D_2 windows, *_D_3
# gradients) that overlap the seal ring (SRINGBLK 354;13 / 354;12); without SRINGBLK nothing
# is skipped, whole-chip density rules are always checked. -rd density_edge=check gives the
# Calibre result (used by every comparison against Calibre).
#
# -rd blackbox_cells="RE ...": the matching cells (and everything below them) are not checked
# (signoff with a hole: their content and their interface to the chip are not checked).
# ============================================================================

require 'time'
require 'logger'

$sv_exec_start = Time.now

# -rd jobs=N: the parent splits the selected rules into N groups and runs each in its own
# KLayout process (-rd rules_file=...), then merges their reports (sv_run_jobs). The parent
# reads no layout.
$sv_jobs = ($jobs || "1").to_i
$sv_parent = $sv_jobs > 1 && !$rules_file
$sv_deck = File.expand_path(__FILE__)

if $input && !$sv_parent
  if $topcell
    source($input, $topcell)
  else
    source($input)
  end
end

if $sv_parent
  # the children write the reports, the parent merges them into $report
elsif $report
  report("{name} DRC (translated from Calibre)", $report)
else
  report("{name} DRC (translated from Calibre)")
end

$sv_flat = ($flat.to_s == "1" || $flat.to_s.downcase == "true")
# deep mode: join the collinear pieces of an edge marker (split at cell boundaries); -rd edge_merge=0 off
$sv_deep_edge_merge = ($edge_merge.to_s != "0")
if $sv_flat
  flat
else
  deep
end

nthr = ($threads || $thr || "4").to_i
$sv_nthr = nthr
threads(nthr)
verbose(false)

# -rd log=<file>: also write the log messages to a file
if $log
  $sv_logf = File.open($log, "w")
  def log(msg, indent = 0)
    puts msg
    $sv_logf.puts(msg)
    $sv_logf.flush
  end
end

$sv_verbose = ($sv_verbose_flag.to_s == "1")
$sv_strict = ($strict.to_s == "1")
$sv_select = $select ? Regexp.new($select) : nil
$sv_unselect = $unselect ? Regexp.new($unselect) : nil
$sv_failed = []

# #DEFINE overrides from the command line (-rd NAME=VALUE)
$sv_defines = {{}}
$sv_overrides = {{}}
$sv_switches = {{}}
{overrides}
# options handed to the child processes of -rd jobs=N
$sv_fwd_vars = %w[input topcell flat densityRules chip_level density_edge blackbox_cells sv_verbose_flag strict break_points release release_check mem_log trim{fwd}]
if $densityRules && $densityRules.to_s.downcase == "false"
  $sv_overrides["DENSITY_RULES"] = "NO"
end

'''

POSTLUDE = r'''
$sv_G_scope_done = true
if $dump
  $dump.split(",").each do |n|
    next if n.include?(":")
    begin
      l = $sv_G[n]
      if $sv_flat
        d = l.data.dup; d.flatten; l = sv_w(d)
      end
      l.output("DUMP_#{n}", "debug dump of #{n}")
    rescue => ex
      log("dump #{n} failed: #{ex}")
    end
  end
end
if $sv_parent
  nrules = sv_run_jobs("{name} DRC (translated from Calibre)")
else
  nrules = sv_run_rules
end
log("SVRF: #{nrules} rules executed, #{$sv_failed.size} failed")
$sv_failed.each { |n, m| log("  FAILED #{n}: #{m}") }
log("SVRF: total runtime #{'%.1f' % (Time.now - $sv_exec_start)} s")
'''


# Exact performance rewrites of SVRF rule text (applied before parsing). Each one keeps the
# result of the rule identical; settled against Calibre (README, tests/micro/exp_s7).
#
# MnDUM_S_7 / T4M2DUM_S_7 (space 0.6 between metal / dummy with a >= 1.5 run when one of them is
# >= 1.5 wide): "X1 = EXT MnALL < 0.6 OPPOSITE REGION PARA ONLY" measures every pair of
# neighbouring dummies (millions on a filled chip: hours). Only the space regions of pairs with a
# wide polygon can give X3 (= edges >= 1.5 of X1 that lie on a wide polygon): X1W from the
# polygons within 0.6 of X0. The later uses of X1 (X6_near, X7_edge, X8) only look within
# 1.5 + 0.6 + 0.01 of X4_near / X4_far: X1 from the polygons within 2.2 of them. Polygons that
# could shield a pair lie inside the same halo.
_S7_RX = re.compile(r'(\n(?:M\d|T\dM\d)DUM_S_7 \{.*?\n\})', re.S)


def _rewrite_s7(block):
    m = re.search(r'\n(\s*)X1 = EXT (\w+) < 0\.6 OPPOSITE REGION PARA ONLY\n', block)
    if not m or 'X2 = LENGTH X1 >= 1.5' not in block or 'X4_far' not in block:
        return block
    ind, lay = m.group(1), m.group(2)
    block = block.replace(m.group(0), '\n%sX1W = EXT (%s INTERACT (SIZE X0 BY 0.6)) < 0.6 OPPOSITE REGION PARA ONLY\n' % (ind, lay))
    block = block.replace('X2 = LENGTH X1 >= 1.5', 'X2 = LENGTH X1W >= 1.5')
    far = re.search(r'\n(\s*)X4_far = [^\n]*\n', block)
    block = block.replace(far.group(0), far.group(0) + '%sX1 = EXT (%s INTERACT (SIZE (X4_near OR X4_far) BY 2.2)) < 0.6 OPPOSITE REGION PARA ONLY\n' % (ind, lay))
    return block


# Chip-level rules (-rd chip_level=on|off|auto, svrf_runtime.rb sv_chip_level_skip): checks of
# the chip border and of the seal ring, meaningless on a block / macro.
#   CHIPEDGE_EN_1..3: enclosure of the layout / DNW / seal ring metal by the chip border CHIPBLK
#   (inside "#IFDEF CHIPEDGE_CHECK YES", the vendor's own switch, still honoured).
#   SRCK_*: construction rules of a seal ring (only look at shapes inside SRINGBLK).
# Not included: rules that use SRINGBLK / SRBLK only as an exclusion, and the dummy fill
# spacing to CHIPBLK (AADUM_S_11, PODUM_S_9, MnDUM_S_12, T4M2DUM_S_12), which are fill rules.
CHIP_LEVEL_RX = re.compile(r'^(CHIPEDGE_EN_\d+|SRCK_\w+)$')
# "auto": the seal ring marker layers. SRINGBLK as the deck reads it (354;13) plus the DRM
# layer table's datatype 354;12, which ics55_sealring.py also draws.
CHIP_LEVEL_MARKER_LAYER = 'SRINGBLK'
CHIP_LEVEL_EXTRA_MARKERS = [(354, 12)]


def rewrite_svrf(text):
    return _S7_RX.sub(lambda m: _rewrite_s7(m.group(1)), text)


# Extra KLayout-only rules (Ruby, e.g. chip_rules.rb: checks of the design rule manual that the
# Calibre deck lacks), appended after the translated rules. All of them are chip-level rules.
EXTRA_RULE_RX = re.compile(r'^\s*sv_rule\("(\w+)"', re.M)


def generate(svrf, out, name='ICS55', runtime=None, extra=None):
    raw = open(svrf, encoding='latin-1').read()
    new = rewrite_svrf(raw)
    if new != raw:
        import tempfile
        tf = tempfile.NamedTemporaryFile('w', suffix='.svrf', delete=False, encoding='latin-1')
        tf.write(new)
        tf.close()
        deck = P.Deck(tf.name)
        os.unlink(tf.name)
    else:
        deck = P.Deck(svrf)
    if deck.errors:
        for e in deck.errors:
            print('parse error:', e, file=sys.stderr)
    g = Gen(deck)
    g.gen_stmts(deck.stmts, 0, '$sv_G')
    # defines that may be overridden
    defines = []

    def f(s, p):
        if s[0] == 'define':
            defines.append(s[1])
    P.walk_stmts(deck.stmts, f)
    ov = []
    for d in sorted(set(x.upper() for x in defines)):
        var = d
        ov.append('$sv_overrides[%s] = $%s.to_s if defined?($%s) && $%s' % (rb_str(d), var, var, var))
    rt = open(runtime or os.path.join(HERE, 'svrf_runtime.rb')).read()
    fwd = ''.join(' ' + d for d in sorted(set(x.upper() for x in defines)))
    text = PRELUDE.format(name=name, src=os.path.basename(svrf), overrides='\n'.join(ov), fwd=fwd)
    text += rt + '\n'
    # -rd blackbox_cells: replace the default source before any layer is read (not in the
    # jobs=N parent, which reads no layout)
    text += 'sv_blackbox_setup unless $sv_parent\n'
    chip = [n for n in g.rule_names if CHIP_LEVEL_RX.match(n)]
    extra_text = ''
    for e in extra or []:
        t = open(e).read()
        chip += [n for n in EXTRA_RULE_RX.findall(t) if n not in chip]
        extra_text += '# ---- extra KLayout-only rules: %s\n%s\n' % (os.path.basename(e), t)
    marks = []
    if chip:
        marks = g.layer_specs(CHIP_LEVEL_MARKER_LAYER)
        marks += [m for m in CHIP_LEVEL_EXTRA_MARKERS if m not in marks]
    text += '# chip-level rules (-rd chip_level=on|off|auto) and the seal ring marker layers for auto\n'
    text += '$sv_chip_level_rules = [%s]\n' % ', '.join(rb_str(n) for n in chip)
    text += '$sv_chip_level_markers = [%s]\n' % ', '.join('[%d, %d]' % tuple(m) for m in marks)
    text += '$sv_G = SvScope.new(self, nil, "GLOBAL")\n'
    text += '\n'.join(g.out) + '\n'
    text += extra_text
    text += POSTLUDE.replace('{name}', name)
    with open(out, 'w') as f:
        f.write(text)
    return g


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('svrf')
    ap.add_argument('out')
    ap.add_argument('--name', default='ICS55')
    ap.add_argument('--extra', action='append', default=[],
                    help='Ruby file with extra KLayout-only (chip-level) rules, e.g. chip_rules.rb')
    a = ap.parse_args()
    g = generate(a.svrf, a.out, a.name, extra=a.extra)
    print('rules: %d, unsupported constructs: %d' % (len(g.rule_names), len(g.unsupported)))
    for u in g.unsupported:
        print('  unsupported:', u)


if __name__ == '__main__':
    main()
