#!/usr/bin/env python3
"""Translate the (TVF-expanded) Calibre SVRF DRC deck into Magic DRC rules.

Used by gen_magic_tech.py (translate()); run alone it prints the coverage report:
  svrf2magic_drc.py [--report out.txt]

Magic's rule language is much smaller than SVRF, so only part of the deck translates:

  * native rules (all variants): width / spacing / surround / area on layers that are a
    union of drawn layers, i.e. Magic type sets;
  * CIF rules (variant "full"): cifwidth / cifspacing / cifmaxwidth (zero-width = the error
    layer must be empty) on derived layers. Derived layers are templayers of the CIF style
    "drc", built with and / and-not / or / grow / shrink / bloat-all (INTERACT, INSIDE,
    OUTSIDE, ENCLOSE) / close (HOLES). Magic allows at most 255 CIF layers per style, so
    rules are taken cheapest first until that budget is used;
  * everything else (edge operations, RECTANGLE, WITH WIDTH, LENGTH, ANGLE, DENSITY, NET
    AREA RATIO, WITH TEXT, AREA selections, constrained INTERACT counts, CONNECTED spacing,
    PROJECTING / PARALLEL / ANGLED filters ...) is skipped and listed in the report.

Rule names and values are the Calibre ones. Exemption wrappers ("... NOT INSIDE NODRC")
around a check are dropped (Magic cannot exempt regions per rule), so a translated rule may
flag inside such regions where Calibre does not.
"""

import argparse
import collections
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'hacking', 'svrf2klayout'))
import svrf_parse as P  # noqa: E402

DRC_DECK = os.path.join(ROOT, 'hacking', 'svrf2klayout', 'ICsprout_CalDRC_expanded.svrf')
CIF_BUDGET = 250          # Magic: at most 255 CIF layers per style
UM = 1000.0               # DRC scalefactor 10 with lambda 10 nm: values in nm
# CIF rules that get the CIF layer budget last: recommended rules and the special resistors
LOW_PRIORITY = r'_R_|^NWres|^AAres|^HRP'
# exemption markers of the deck ("... NOT INSIDE NODRC", "... NOT SRINGBLK"): rule results
# restricted by them are translated without the restriction
WAIVERS = ['NODRC', 'SRAMALL', 'SRINGBLK', 'INDALL', 'LATCHUP', 'SRBLK', 'GRID', 'EFUSEALL',
           'ESDIOE', 'LDMOS']


class Unsupported(Exception):
    pass


class Empty(Exception):
    """the layer expression is always empty in Magic (uses a layer Magic does not have)"""


def nm(v):
    return int(round(v * UM))


# ------------------------------------------------------------------------------------------
# Deck flattening (#IFDEF evaluated with the deck's own #DEFINEs)
# ------------------------------------------------------------------------------------------

def flatten(stmts, env, out):
    for s in stmts:
        k = s[0]
        if k == 'define':
            env[s[1]] = s[2]
        elif k == 'ifdef':
            name, val, negated = s[1], s[2], s[3]
            hit = name in env and (val is None or env[name].upper() == str(val).upper())
            if negated:
                hit = not hit
            flatten(s[4] if hit else s[5], env, out)
        elif k == 'rule':
            body = []
            flatten(s[3], env, body)
            out.append(('rule', s[1], s[2], body, s[4]))
        else:
            out.append(s)
    return out


# ------------------------------------------------------------------------------------------
# Expressions
# ------------------------------------------------------------------------------------------

class Ctx:
    """CIF templayer allocation for one translation attempt; the layers get their final
    names (c<n>, shared between rules) when the rule is committed."""
    seq = 0

    def __init__(self, tr):
        Ctx.seq += 1
        self.id = Ctx.seq
        self.tr = tr
        self.new = []            # (name, lines) in definition order
        self.newkeys = {}

    def layer(self, key, lines):
        if key in self.newkeys:
            return self.newkeys[key]
        name = 't%d_%d' % (self.id, len(self.new))
        self.new.append((name, lines))
        self.newkeys[key] = name
        return name


class Translator:
    def __init__(self, deck_path, gds_types, planes):
        """gds_types: {(layer, datatype): magic type list}; planes: {type or alias: set of
        planes} (native width / spacing rules need all types on one plane)."""
        self.planes = planes
        self.deck = P.Deck(deck_path)
        env = {}
        self.stmts = flatten(self.deck.stmts, env, [])
        self.env = env
        # primary layers
        num2gds = collections.defaultdict(set)
        self.primary = {}
        for s in self.stmts:
            if s[0] == 'layermap' and s[2] == 'DATATYPE':
                num2gds[s[4]].add((s[1], s[3]))
        for s in self.stmts:
            if s[0] == 'layer':
                types, missing = [], []
                for n in s[2]:
                    for ld in num2gds.get(n, {(n, 0)}):
                        t = gds_types.get(ld)
                        (types.append(t) if t else missing.append(ld))
                self.primary[s[1].upper()] = (','.join(sorted(set(','.join(types).split(',')))) if types else None)
        self.defs = {}
        for s in self.stmts:
            if s[0] == 'assign':
                self.defs[s[1].upper()] = s[2]
        self.waiver_prims = set()
        for w in WAIVERS:
            try:
                self.waiver_prims |= self.prims(P.Node('name', name=w), {})
            except Exception:
                pass
        self.cif_layers = []     # (name, lines)
        self.cif_memo = {}
        self.native = []
        self.cif_rules = []
        self.report = []

    # -- type-set (native) evaluation: union of primary layers --------------------------
    def types_of(self, n, local, depth=0):
        if depth > 80:
            raise Unsupported('recursion')
        if n.op == 'name':
            nmu = n.kw['name'].upper()
            if nmu in local:
                return self.types_of(local[nmu], local, depth + 1)
            if nmu in self.primary:
                if self.primary[nmu] is None:
                    raise Empty(nmu)
                return set(self.primary[nmu].split(','))
            if nmu in self.defs:
                return self.types_of(self.defs[nmu], {}, depth + 1)
            raise Unsupported('undefined layer %s' % nmu)
        if n.op == 'copy' and len(n.args) == 1:
            return self.types_of(n.args[0], local, depth + 1)
        if (n.op == 'bool' and n.kw.get('op_') == 'OR') or (n.op == 'nary' and n.kw.get('op_') == 'OR') \
                or (n.op == 'copy' and len(n.args) > 1):
            out = set()
            for a in n.args:
                try:
                    out |= self.types_of(a, local, depth + 1)
                except Empty:
                    pass
            if not out:
                raise Empty('or')
            return out
        if n.op == 'bool' and n.kw.get('op_') == 'NOT':
            # "M1 = MET1o NOT MET1sloti": subtracting layers Magic never has (metal slots)
            out = self.types_of(n.args[0], local, depth + 1)
            for b in n.args[1:]:
                try:
                    self.cif(b, local, Ctx(self), depth + 1)
                except Empty:
                    continue
                raise Unsupported('not a type set')
            return out
        raise Unsupported('not a type set')

    # -- CIF evaluation --------------------------------------------------------------------
    def cif(self, n, local, ctx, depth=0):
        """Returns ('types', str) or ('layer', name)."""
        if depth > 80:
            raise Unsupported('recursion')
        try:
            return ('types', ','.join(sorted(self.types_of(n, local))))
        except Unsupported:
            pass
        op = n.op
        if op == 'name':
            nmu = n.kw['name'].upper()
            if nmu in local:
                return self.cif(local[nmu], local, ctx, depth + 1)
            if nmu in self.defs:
                return self.cif(self.defs[nmu], {}, ctx, depth + 1)
            raise Unsupported('undefined layer %s' % nmu)
        if op == 'copy':
            if len(n.args) == 1:
                return self.cif(n.args[0], local, ctx, depth + 1)
            return self.cif(P.Node('nary', n.args, op_='OR'), local, ctx, depth + 1)
        if op in ('bool', 'nary'):
            bop = n.kw.get('op_')
            if bop == 'OR':
                parts = []
                for a in n.args:
                    try:
                        parts.append(self.cif(a, local, ctx, depth + 1))
                    except Empty:
                        pass
                if not parts:
                    raise Empty('or')
                if len(parts) == 1:
                    return parts[0]
                lines = ['or %s' % p[1] for p in parts[1:]]
                return self._mk(ctx, parts[0][1], lines)
            if bop == 'AND':
                parts = [self.cif(a, local, ctx, depth + 1) for a in n.args]   # Empty propagates
                lines = ['and %s' % p[1] for p in parts[1:]]
                return self._mk(ctx, parts[0][1], lines)
            if bop == 'NOT':
                a = self.cif(n.args[0], local, ctx, depth + 1)
                lines = []
                for b in n.args[1:]:
                    try:
                        lines.append('and-not %s' % self.cif(b, local, ctx, depth + 1)[1])
                    except Empty:
                        pass
                if not lines:
                    return a
                return self._mk(ctx, a[1], lines)
            raise Unsupported('boolean %s' % bop)
        if op == 'size':
            if any(k in n.kw for k in ('inside_of', 'outside_of', 'step', 'truncate')):
                raise Unsupported('SIZE INSIDE OF / STEP / TRUNCATE')
            d = n.kw['d']
            if not isinstance(d, (int, float)):
                raise Unsupported('SIZE by expression')
            a = self.cif(n.args[0], local, ctx, depth + 1)
            g = nm(abs(d))
            mode = n.kw.get('mode')
            if mode == 'overunder':
                lines = ['grow %d' % g, 'shrink %d' % g]
            elif mode == 'underover':
                lines = ['shrink %d' % g, 'grow %d' % g]
            else:
                lines = ['grow %d' % g] if d > 0 else ['shrink %d' % g]
            return self._mk(ctx, a[1], lines)
        if op == 'holes':
            a = self.cif(n.args[0], local, ctx, depth + 1)
            return self._mk(ctx, a[1], ['close 2000000000', 'and-not %s' % a[1]])
        if op == 'sel':
            if n.kw.get('cons'):
                raise Unsupported('selection with a count')
            if any(k in n.kw for k in ('singular', 'by_net', 'even', 'odd')):
                raise Unsupported('selection option')
            kind, neg = n.kw['kind'], n.kw.get('neg')
            a = self.cif(n.args[0], local, ctx, depth + 1)

            def flood(x):
                # bloat-all floods into a CIF layer: a type list there misses the stacked
                # contact types (a via on a contact), a templayer of the same types does not
                return x[1] if x[0] == 'layer' else self._mk(ctx, x[1], [])[1]
            try:
                b = self.cif(n.args[1], local, ctx, depth + 1)
            except Empty:
                b = None
            if kind == 'interact':
                if b is None:
                    if neg:
                        return a
                    raise Empty('interact empty')
                # Magic's bloat-all only floods reliably from seeds inside the flood layer
                # (a seed region larger than the flood shapes reaches few of them), so the seed
                # is the part of a within 1 nm of b (INTERACT includes touching shapes)
                seed = self._mk(ctx, b[1], ['grow 1', 'and %s' % a[1]])
                hit = self._mk(ctx, None, ['bloat-all %s %s' % (seed[1], flood(a)), 'and %s' % a[1]])
                return self._mk(ctx, a[1], ['and-not %s' % hit[1]]) if neg else hit
            if kind in ('inside', 'outside'):
                if b is None:
                    if (kind == 'inside') == bool(neg):
                        return a
                    raise Empty('inside empty')
                part = self._mk(ctx, a[1], ['and-not %s' % b[1]] if kind == 'inside' else ['and %s' % b[1]])
                touched = self._mk(ctx, None, ['bloat-all %s %s' % (part[1], flood(a)), 'and %s' % a[1]])
                return touched if neg else self._mk(ctx, a[1], ['and-not %s' % touched[1]])
            if kind == 'enclose':
                if b is None:
                    if neg:
                        return a
                    raise Empty('enclose empty')
                bout = self._mk(ctx, b[1], ['and-not %s' % a[1]])
                bcross = self._mk(ctx, None, ['bloat-all %s %s' % (bout[1], flood(b)), 'and %s' % b[1]])
                binside = self._mk(ctx, b[1], ['and-not %s' % bcross[1]])
                hit = self._mk(ctx, None, ['bloat-all %s %s' % (binside[1], flood(a)), 'and %s' % a[1]])
                return self._mk(ctx, a[1], ['and-not %s' % hit[1]]) if neg else hit
            raise Unsupported('selection %s' % kind)
        raise Unsupported(op if op != 'esel' else 'edge operation')

    def _mk(self, ctx, first, lines):
        head = 'templayer @ %s' % first if first else 'templayer @'
        key = (head, tuple(lines))
        name = ctx.layer(key, [head] + lines)
        return ('layer', name)

    # -- checks ----------------------------------------------------------------------------
    @staticmethod
    def limit(cons):
        """'< d' / '<= d' constraint -> distance in nm; anything else unsupported. A lower
        bound of 0 ('> 0 < d') is the same for Magic, which never flags zero distance."""
        cons = [c for c in cons if not (c[0] in ('>', '>=') and c[1] == 0)]
        if len(cons) == 1 and cons[0][0] in ('<', '<='):
            d = cons[0][1]
            if not isinstance(d, (int, float)):
                raise Unsupported('constraint expression')
            return nm(d) + (1 if cons[0][0] == '<=' else 0)
        raise Unsupported('constraint %s' % (cons,))

    BAD_OPTS = ('connected', 'projecting', 'not_projecting', 'parallel', 'perp', 'angled', 'notch',
                'space', 'exclude_shielded', 'acute', 'obtuse', 'ortho', 'corner_to_edge',
                'inside_also', 'measure_all', 'measure_coincident', 'overlap')

    def check(self, rule, n, local, msg):
        kind = n.kw['kind']
        for k in self.BAD_OPTS:
            if k in n.kw:
                raise Unsupported('%s option %s' % (kind.upper(), k))
        if n.kw.get('intersecting') == 'only':
            raise Unsupported('INTERSECTING ONLY')
        if n.kw.get('singular') == 'only':
            raise Unsupported('SINGULAR ONLY')
        if n.kw.get('metric', 'opposite') not in ('opposite', 'square', 'opposite_extended'):
            raise Unsupported('metric %s' % n.kw.get('metric'))
        d = self.limit(n.kw['cons'])
        # '> 0': coincident edges (ENC) or touching shapes (EXT) are allowed. Magic's surround
        # flags a coincident edge and the two-layer cifspacing touching shapes, so those forms
        # cannot take such a rule (single layer spacing and native touching_ok can)
        zero_ok = any(c[0] == '>' and c[1] == 0 for c in n.kw['cons'])
        if zero_ok and kind == 'enc':
            raise Unsupported('ENC > 0 (coincident edges allowed)')
        args = n.args
        # native form
        try:
            tsets = [self.types_of(a, local) for a in args]
            if kind in ('int', 'ext') and not self.plane_of(set().union(*tsets)):
                raise Unsupported('types on several planes')
            ts = [','.join(sorted(t)) for t in tsets]
            if kind == 'int' and len(ts) == 1:
                return ('native', ['width %s %d \\\n\t"%s"' % (ts[0], d, msg)])
            if kind == 'ext' and n.kw.get('metric') == 'opposite' and \
                    (len(ts) == 1 or not (tsets[0] & tsets[1])):
                # OPPOSITE: only edges facing each other count, no corner to corner distance.
                # Magic's spacing rule always checks the corners, edge4way with corner
                # distance 0 does not: from the edges between a and the space (neither a nor
                # b), the d wide region in front must hold no b (touching_ok as above)
                b = ts[-1]
                pl = sorted(self.plane_of(set().union(*tsets)))[0]
                both = ','.join(sorted(set().union(*tsets)))
                return ('native', ['edge4way %s ~(%s)/%s %d ~(%s)/%s 0 0 \\\n\t"%s"'
                                   % (ts[0], both, pl, d, b, pl, msg)])
            if kind == 'ext' and len(ts) == 1:
                return ('native', ['spacing %s %s %d touching_ok \\\n\t"%s"' % (ts[0], ts[0], d, msg)])
            if kind == 'ext' and len(ts) == 2:
                return ('native', ['spacing %s %s %d touching_ok \\\n\t"%s"' % (ts[0], ts[1], d, msg)])
            if kind == 'enc' and len(ts) == 2 and not n.kw.get('outside_also'):
                return ('native', ['surround %s %s %d absence_ok \\\n\t"%s"' % (ts[0], ts[1], d, msg)])
        except Unsupported:
            pass
        ctx = Ctx(self)
        ops = [self.cif(a, local, ctx) for a in args]

        def as_layer(x):
            return x[1] if x[0] == 'layer' else self._mk(ctx, x[1], [])[1]

        if kind == 'int' and len(ops) == 1:
            return ('cif', ctx, ['cifwidth %s %d \\\n\t"%s"' % (as_layer(ops[0]), d, msg)])
        if kind == 'ext':
            if len(ops) == 2 and self.prims(args[0], local) & self.prims(args[1], local):
                # Magic's two-layer cifspacing is touching_illegal: shapes of one layer that
                # are part of the other (AA vs. AA inside TGOX) would all be flagged
                raise Unsupported('EXT between layers derived from the same drawn layer')
            a = as_layer(ops[0])
            b = as_layer(ops[1]) if len(ops) == 2 else a
            # Magic: touching_ok only between a layer and itself; for two layers it looks
            # outward from the edges of the first, so overlap inside it is not flagged
            adj = 'touching_ok' if a == b else 'touching_illegal'
            if zero_ok and a != b:
                raise Unsupported('EXT > 0 between two layers (touching allowed)')
            if a != b:
                # Calibre measures exterior edges only: a shape of b that overlaps or crosses a
                # (poly through a SAB edge) is not a spacing error at the crossing, Magic would
                # flag it. Shapes of b touching a are left out (also their far parts: partial)
                seed = self._mk(ctx, a, ['grow 1', 'and %s' % b])
                cross = self._mk(ctx, None, ['bloat-all %s %s' % (seed[1], b), 'and %s' % b])
                b = self._mk(ctx, b, ['and-not %s' % cross[1]])[1]
            return ('cif', ctx, ['cifspacing %s %s %d %s \\\n\t"%s"' % (a, b, d, adj, msg)])
        if kind == 'enc' and len(ops) == 2:
            inner, outer = ops
            if n.kw.get('outside_also'):
                lines = ['grow %d' % d, 'and-not %s' % outer[1]]
                err = self._mk(ctx, inner[1], lines)
            else:
                part = self._mk(ctx, inner[1], ['and %s' % outer[1]])
                # where inner leaves outer, the cut edge of part is no inner edge, and the
                # inner edges running out of outer are perpendicular to its edge (ABUT 90, not
                # measured): the error region near the inner parts outside outer is dropped
                # (partial there)
                outp = self._mk(ctx, inner[1], ['and-not %s' % outer[1], 'grow %d' % d])
                err = self._mk(ctx, part[1], ['grow %d' % d, 'and-not %s' % outer[1],
                                              'and-not %s' % outp[1]])
            return ('cif', ctx, ['cifmaxwidth %s 0 bend_illegal \\\n\t"%s"' % (err[1], msg)])
        raise Unsupported('%s with %d operands' % (kind, len(ops)))

    def prims(self, n, local, depth=0):
        """drawn (primary) layers an expression is built from"""
        if depth > 80 or not isinstance(n, P.Node):
            return set()
        if n.op == 'name':
            nmu = n.kw['name'].upper()
            if nmu in local:
                return self.prims(local[nmu], local, depth + 1)
            if nmu in self.primary:
                return {nmu}
            if nmu in self.defs:
                return self.prims(self.defs[nmu], {}, depth + 1)
            return set()
        out = set()
        # only the first operand of a selection / NOT contributes shapes
        args = n.args[:1] if (n.op == 'sel' or (n.op == 'bool' and n.kw.get('op_') == 'NOT')) else n.args
        for a in args:
            out |= self.prims(a, local, depth + 1)
        return out

    def plane_of(self, types):
        """planes on which every type of the set is present (contacts are on all the planes
        of their residues)"""
        out = None
        for t in types:
            p = self.planes.get(t.lstrip('*'), set())
            out = set(p) if out is None else out & p
        return out or set()

    def area(self, n, local, msg):
        cons = n.kw['cons']
        if n.kw.get('neg') or not (len(cons) == 1 and cons[0][0] in ('<', '<=')):
            raise Unsupported('AREA constraint %s' % (cons,))
        a = cons[0][1] * UM * UM
        try:
            tset = self.types_of(n.args[0], local)
            if not self.plane_of(tset):
                raise Unsupported('AREA on several planes')
            ts = ','.join(sorted(tset))
            return ('native', ['area %s %d %d \\\n\t"%s"' % (ts, int(round(a)), max(1, int(a ** 0.5)), msg)])
        except Unsupported:
            pass
        ctx = Ctx(self)
        x = self.cif(n.args[0], local, ctx)
        lay = x[1] if x[0] == 'layer' else self._mk(ctx, x[1], [])[1]
        return ('cif', ctx, ['cifarea %s %d %d \\\n\t"%s"' % (lay, int(round(a)), max(1, int(a ** 0.5)), msg)])

    def waiver_only(self, n, local):
        """True if the expression is built from waiver / exemption markers only (NODRC,
        SRAMALL, SRINGBLK, ...): Magic cannot exempt regions per rule, so a rule result
        restricted by them is translated without the restriction."""
        try:
            p = self.prims(n, local)
        except Exception:
            return False
        return bool(p) and p <= self.waiver_prims

    def unwrap(self, n, local):
        """Strips the exemption wrappers around a check result: "<check> NOT INSIDE /
        NOT INTERACT <marker>", "<check> NOT <waiver marker>", with the check given directly
        or through a name of the rule ("X = EXT ...", "(X NOT INSIDE SRAMALL) NOT INSIDE
        NODRC"). Returns (node, restricted): restricted is True when the result was limited
        to the inside of a waiver marker ("<check> AND INDALL"), a variant Magic sees as
        the unrestricted check."""
        restricted = False
        for _ in range(40):
            if n.op == 'name' and n.kw['name'].upper() in local:
                n = local[n.kw['name'].upper()]
                continue
            if n.op == 'bracket' and n.args:
                n = n.args[0]
                continue
            if n.op == 'sel' and n.kw.get('neg') and n.kw.get('kind') in ('inside', 'interact') \
                    and not n.kw.get('cons'):
                inner = n.args[0]
                while inner.op == 'name' and inner.kw['name'].upper() in local:
                    inner = local[inner.kw['name'].upper()]
                if inner.op in ('check', 'sel', 'area', 'bool', 'rectangle', 'rect_enc'):
                    n = inner
                    continue
            if n.op == 'bool' and n.kw.get('op_') in ('NOT', 'AND') and len(n.args) == 2 \
                    and self.waiver_only(n.args[1], local):
                inner = n.args[0]
                while inner.op == 'name' and inner.kw['name'].upper() in local:
                    inner = local[inner.kw['name'].upper()]
                if inner.op in ('check', 'sel', 'area', 'bool', 'rectangle', 'rect_enc'):
                    restricted |= n.kw.get('op_') == 'AND'
                    n = inner
                    continue
            break
        return n, restricted

    def rectangle(self, n, local, msg):
        """NOT RECTANGLE <layer> == a BY == a (fixed square cut size). Magic's maxwidth only
        bounds the narrow side of a shape, so the size is checked with the CIF "squares"
        operator: the layer minus the a x a squares it holds must be empty (a smaller or
        larger cut, or a bar, leaves a rest), plus width a."""
        if not n.kw.get('neg') or n.kw.get('aspect') or n.kw.get('ortho'):
            raise Unsupported('rectangle')
        w, l = n.kw.get('w'), n.kw.get('l')
        if not (w and l and len(w) == 1 and len(l) == 1 and w[0][0] == '==' and l[0][0] == '=='
                and isinstance(w[0][1], (int, float)) and w[0][1] == l[0][1]):
            raise Unsupported('rectangle')
        d = nm(w[0][1])
        out = []
        ctx = Ctx(self)
        x = self.cif(n.args[0], local, ctx)
        if x[0] == 'types' and self.plane_of(set(x[1].split(','))):
            out.append(('native', ['width %s %d \\\n\t"%s"' % (x[1], d, msg)]))
            rules = []
        else:
            lay = x[1] if x[0] == 'layer' else self._mk(ctx, x[1], [])[1]
            rules = ['cifwidth %s %d \\\n\t"%s"' % (lay, d, msg)]
        sq = self._mk(ctx, x[1], ['squares 0 %d %d' % (d, 4 * d)])
        rest = self._mk(ctx, x[1], ['and-not %s' % sq[1]])
        rules.append('cifmaxwidth %s 0 bend_illegal \\\n\t"%s"' % (rest[1], msg))
        out.append(('cif', ctx, rules))
        return out

    def rect_enc(self, n, local, msg):
        """RECTANGLE ENCLOSURE <cut> <metal> GOOD ... (cut enclosure, several allowed sets).
        Each GOOD set asks for p on one pair of opposite sides and q on the other (sides are
        given cyclically, svrf_runtime.rb sv_rect_enc). Magic has no "one of these sets", so
        what every set implies is checked: enclosure >= min(p, q) on all sides and >=
        max(p, q) on two opposite sides (surround ... directional), each the smallest over
        the sets. Never flags a cut Calibre accepts; misses some it rejects."""
        if n.kw.get('bads'):
            raise Unsupported('rect_enc BAD')
        goods = n.kw.get('goods') or []
        if not goods:
            raise Unsupported('rect_enc without GOOD')
        allv, dirv = [], []
        for spec in goods:
            vals = [v for v, _ in spec]
            if not vals or not all(isinstance(v, (int, float)) for v in vals):
                raise Unsupported('rect_enc value')
            vals = vals + [vals[-1]] * (4 - len(vals))
            p, q = max(vals[0], vals[2]), max(vals[1], vals[3])
            allv.append(min(p, q))
            dirv.append(max(p, q))
        inner = self.types_of(n.args[0], local)
        outer = self.types_of(n.args[1], local)
        if not self.plane_of(inner | outer):
            raise Unsupported('rect_enc on several planes')
        ti, to = ','.join(sorted(inner)), ','.join(sorted(outer))
        rules = []
        a, d = nm(min(allv)), nm(min(dirv))
        if a > 0:
            rules.append('surround %s %s %d absence_illegal \\\n\t"%s"' % (ti, to, a, msg))
        if d > a:
            rules.append('surround %s %s %d directional \\\n\t"%s"' % (ti, to, d, msg))
        if not rules:
            raise Unsupported('rect_enc: no enclosure to check')
        return ('native', rules)

    def output(self, rule, n, local, msg):
        n, restricted = self.unwrap(n, local)
        if n.op == 'check':
            return self.check(rule, n, local, msg)
        if n.op == 'area' and not n.kw.get('neg'):
            return self.area(n, local, msg)
        if n.op == 'rectangle':
            return self.rectangle(n, local, msg)
        if n.op == 'rect_enc':
            return self.rect_enc(n, local, msg)
        # any other region expression: must be empty
        ctx = Ctx(self)
        r = self.cif(n, local, ctx)
        lay = r[1] if r[0] == 'layer' else self._mk(ctx, r[1], [])[1]
        return ('cif', ctx, ['cifmaxwidth %s 0 bend_illegal \\\n\t"%s"' % (lay, msg)])

    # -- driver ----------------------------------------------------------------------------
    def run(self, budget=CIF_BUDGET):
        pending = []
        nrules = 0
        for s in self.stmts:
            if s[0] != 'rule':
                continue
            nrules += 1
            name, comments, body = s[1], s[2], s[3]
            text = (comments[0] if comments else '').strip()
            text = re.sub(r'\s+', ' ', text).replace('"', "'").replace('\\', '/')[:110]
            msg = ('%s: %s' % (name, text)).replace('%', '%%')
            local = {}
            outs = []
            for st in body:
                if st[0] == 'assign':
                    local[st[1].upper()] = st[2]
                elif st[0] == 'out':
                    outs.append(st[1])
            if not outs:
                continue
            done, why = [], None
            for o in outs:
                try:
                    res = self.output(name, o, dict(local), msg)
                    done += res if isinstance(res, list) else [res]
                except Empty as e:
                    done.append(('empty', str(e)))
                except Unsupported as e:
                    why = str(e)
                except (KeyError, AttributeError, TypeError, IndexError) as e:
                    why = 'translator: %s' % e
            if why is not None and not any(d[0] in ('native', 'cif') for d in done):
                self.report.append((name, 'skipped', why))
                continue
            for d in done:
                if d[0] == 'native':
                    self.native.append((name, d[1]))
                elif d[0] == 'cif':
                    pending.append((len(d[1].new), name, d))
            status = 'partial' if why else 'ok'
            if all(d[0] == 'empty' for d in done):
                self.report.append((name, 'never', 'uses layers Magic does not read'))
            else:
                self.report.append((name, status, why or ''))
        # CIF rules: whole rules (all their outputs or none), cheapest first by the number of
        # layers they still need once the layers committed so far are shared; the
        # recommended rules (*_R_*) and those of the special resistors (NW / AA / high
        # resistance poly, LOW_PRIORITY) only after all the others
        byrule = collections.OrderedDict()
        for _, name, d in pending:
            byrule.setdefault(name, []).append(d)
        dropped = set()

        def need_of(ds):
            memo, need = dict(self.cif_memo), 0
            for d in ds:
                sim = {}
                for (lname, lines) in d[1].new:
                    key = self._key(lines, sim)
                    if key not in memo:
                        need += 1
                        memo[key] = 'n%d' % need
                    sim[lname] = memo[key]
            return need

        left = dict(byrule)
        while left:
            costs = sorted(((bool(re.search(LOW_PRIORITY, name)), need_of(ds), name)
                            for name, ds in left.items()))
            rec, need, name = costs[0]
            ds = left.pop(name)
            if len(self.cif_layers) + need > budget:
                dropped.add(name)
                continue
            for d in ds:
                mapping = {}
                for (lname, lines) in d[1].new:
                    key = self._key(lines, mapping)
                    if key in self.cif_memo:
                        mapping[lname] = self.cif_memo[key]
                        continue
                    newname = 'c%d' % len(self.cif_layers)
                    mapping[lname] = newname
                    self.cif_memo[key] = newname
                    self.cif_layers.append((newname, self._subst(lines, mapping)))
                self.cif_rules.append((name, self._subst(d[2], mapping)))
        for i, (name, st, why) in enumerate(self.report):
            if name in dropped:
                ncif = sum(1 for r in self.cif_rules if r[0] == name)
                nnat = sum(1 for r in self.native if r[0] == name)
                if ncif + nnat == 0:
                    self.report[i] = (name, 'skipped', 'CIF layer budget (255 per style)')
                else:
                    self.report[i] = (name, 'partial', 'CIF layer budget (255 per style)')
        self.nrules = nrules

    @staticmethod
    def _subst(lines, mapping):
        out = []
        for l in lines:
            out.append(re.sub(r'\bt\d+_\d+\b', lambda m: mapping.get(m.group(0), m.group(0)), l))
        return out

    def _key(self, lines, mapping):
        sub = self._subst(lines, mapping)
        return (sub[0].split()[0] + ' @' + (' ' + ' '.join(sub[0].split()[2:]) if len(sub[0].split()) > 2 else ''),
                tuple(sub[1:]))

    # -- output ----------------------------------------------------------------------------
    def cif_style(self):
        out = ['style drc', ' scalefactor 10 nanometers', ' gridlimit 1', '']
        for name, lines in self.cif_layers:
            head = lines[0].split()
            out.append(' templayer %s %s' % (name, ' '.join(head[2:])) if len(head) > 2 else ' templayer %s' % name)
            for l in lines[1:]:
                out.append('  ' + l)
        return '\n'.join(out) + '\n'

    def drc_section(self):
        out = [' cifstyle drc', '']
        out.append(' # ---- native rules (Calibre rules on unions of drawn layers)')
        out.append(' variants (fast),(full)')
        for name, rules in self.native:
            for r in rules:
                out.append(' ' + r)
        out.append('')
        out.append(' # ---- CIF rules on derived layers (style "drc" of cifoutput)')
        out.append(' variants (full)')
        for name, rules in self.cif_rules:
            for r in rules:
                out.append(' ' + r)
        out.append(' variants *')
        return '\n'.join(out) + '\n'

    def summary(self):
        c = collections.Counter(st for _, st, _ in self.report)
        why = collections.Counter(w for _, st, w in self.report if st == 'skipped')
        lines = ['Calibre rules: %d   translated fully: %d   partly: %d   skipped: %d   never apply: %d'
                 % (self.nrules, c['ok'], c['partial'], c['skipped'], c['never']),
                 'native Magic rules: %d   CIF rules: %d   CIF layers used: %d / 255'
                 % (sum(len(r) for _, r in self.native), len(self.cif_rules), len(self.cif_layers)),
                 '', 'skipped by reason:']
        for w, k in why.most_common():
            lines.append('  %4d  %s' % (k, w))
        lines.append('')
        for name, st, w in self.report:
            lines.append('%-28s %-8s %s' % (name, st, w))
        return '\n'.join(lines) + '\n'


def translate(gds_types, planes, deck=DRC_DECK):
    tr = Translator(deck, gds_types, planes)
    tr.run()
    return tr


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--report')
    a = ap.parse_args()
    import gen_magic_tech as G
    tr = translate(*G.gds_type_map())
    s = tr.summary()
    if a.report:
        open(a.report, 'w').write(s)
    print('\n'.join(s.split('\n')[:12]))


if __name__ == '__main__':
    main()
