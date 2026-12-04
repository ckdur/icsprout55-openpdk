#!/usr/bin/env python3
"""Translate the (TVF-expanded) Calibre SVRF DRC deck into Magic DRC rules.

Used by gen_magic_tech.py (translate()); run alone it prints the coverage report:
  svrf2magic_drc.py [--report out.txt]

Every rule gets a status with a reason (drc_coverage.txt): ok (all outputs translated with
operations believed exact; hacking/magic/testing/drc_diff.py checks that against KLayout),
partial (named approximations or missing outputs), no (not expressible, reason given),
never (layers Magic does not read and the deck defaults never draw).

  * native rules (variants fast, full): width / spacing / area / edge4way on unions of
    drawn layers (Magic type sets on one plane). The drawn front-end and metal layers are
    read a second time into DRC types (drcact, drcpoly, drcct, drcctbar, drcm1 .. drcm7,
    gen_magic_tech.py MARKERS; drcmN without the metal slots, the deck's "Mn = METno NOT
    METnsloti"), because Magic's device types hold them only where the type model puts them;
  * CIF rules: cifwidth / cifspacing / cifarea / cifmaxwidth X 0 bend_illegal (X must be
    empty) on templayers built with and / and-not / or / grow / shrink / bloat-all
    (INTERACT, INSIDE, OUTSIDE, ENCLOSE, TOUCH: whole connected regions) / close (HOLES,
    AREA selections) / squares. ENC is CIF (two-layer cifspacing from the inner part to a
    band outside the outer layer): Magic's surround looks at the outer edges instead;
  * the region operators of cifoutput (interacting, overlapping ...) are not used: in Magic
    8.3.697 they output nothing, and the flagged ones crash the style load next to squares;
  * a style holds at most 255 CIF layers: the rules are packed into several styles drc,
    drc2, ... checked by DRC variants full, full2, ... (ics55_drc_waivers.json "styles",
    librelane_plugin_ics55/scripts/ics55_drc_all.tcl runs them all, flat and in one tile);
  * exemption wrappers ("<check> NOT INSIDE NODRC", "... AND INDALL") are stripped from the
    rule and written to ics55_drc_waivers.json (per output where the outputs of a rule
    differ, message suffix " {i}"); librelane_plugin_ics55/magic_drc.py applies them to the
    markers.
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
# layers of the other metal stacks (deck default: 6 metals, 1 top metal): never drawn
OTHER_STACK = re.compile(r'^(MET[678]|T2M|T2V|T4M1|T4V1|T8M|T8V|VIA[567])')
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
    def __init__(self, deck_path, gds_types, planes, minus=None):
        """gds_types: {(layer, datatype): magic type list}; planes: {type or alias: set of
        planes} (native width / spacing rules need all types on one plane); minus: {type:
        GDS layers subtracted when Magic reads it} (drcm1 = MET1 without the slots)."""
        self.planes = planes
        self.minus = {t: sorted(tuple(x) for x in v) for t, v in (minus or {}).items()}
        self.deck = P.Deck(deck_path)
        env = {}
        self.stmts = flatten(self.deck.stmts, env, [])
        self.env = env
        # primary layers
        num2gds = collections.defaultdict(set)
        self.primary = {}
        self.prim_gds = {}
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
                self.prim_gds[s[1].upper()] = sorted({ld for n in s[2] for ld in num2gds.get(n, {(n, 0)})})
        # drawn layers Magic reads into the same types (CTi / CTbar, VIA1i / VIA1bar ...):
        # exact only where an expression takes their union
        by = collections.defaultdict(set)
        for k, v in self.primary.items():
            if v:
                by[v].add(k)
        self.groups = {k: frozenset(g) for g in by.values() if len(g) > 1 for k in g}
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
        self.notes = []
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
                ts = set(self.primary[nmu].split(','))
                if ts & set(self.minus):
                    self.notes.append('%s read by Magic without its slots' % nmu)
                return ts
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
                except Empty as e:
                    self.unread(e)
                    pass
            if not out:
                raise Empty('or')
            return out
        if n.op == 'bool' and n.kw.get('op_') == 'NOT':
            # "M1 = MET1o NOT MET1sloti": Magic's drcm1 is read as MET1 without the slots
            if len(n.args) == 2:
                a0 = self._resolve(n.args[0], local)
                a1 = self._resolve(n.args[1], local)
                if a0 in self.primary and a1 in self.prim_gds and self.primary[a0]:
                    ts = set(self.primary[a0].split(','))
                    if len(ts) == 1 and self.minus.get(next(iter(ts))) == \
                            sorted(tuple(x) for x in self.prim_gds[a1]):
                        return ts
            # subtracting layers Magic never has
            out = self.types_of(n.args[0], local, depth + 1)
            for b in n.args[1:]:
                try:
                    self.cif(b, local, Ctx(self), depth + 1)
                except Empty as e:
                    self.unread(e)
                    continue
                raise Unsupported('not a type set')
            return out
        raise Unsupported('not a type set')

    def _resolve(self, n, local, depth=0):
        """the primary layer name an expression is a plain copy of, else None"""
        while depth < 40 and isinstance(n, P.Node):
            depth += 1
            if n.op == 'name':
                nmu = n.kw['name'].upper()
                if nmu in local:
                    n = local[nmu]
                elif nmu in self.primary:
                    return nmu
                elif nmu in self.defs:
                    n, local = self.defs[nmu], {}
                else:
                    return None
            elif n.op == 'copy' and len(n.args) == 1:
                n = n.args[0]
            elif n.op == 'bracket' and len(n.args) == 1:
                n = n.args[0]
            else:
                return None
        return None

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
                    except Empty as e:
                        self.unread(e)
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
                    except Empty as e:
                        self.unread(e)
                        pass
                if not lines:
                    return a
                return self._mk(ctx, a[1], lines)
            if bop == 'XOR' and len(n.args) == 2:
                a = self.cif(n.args[0], local, ctx, depth + 1)
                b = self.cif(n.args[1], local, ctx, depth + 1)
                t1 = self._mk(ctx, a[1], ['and-not %s' % b[1]])
                t2 = self._mk(ctx, b[1], ['and-not %s' % a[1]])
                return self._mk(ctx, t1[1], ['or %s' % t2[1]])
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
            # "close" without an argument fills every enclosed space region (with an area
            # argument Magic multiplies it by the grid rescale factor: 2e9 overflowed). The
            # result is the hole space, islands left out: exact for "HOLES X ... NOT X".
            if n.kw.get('empty') or n.kw.get('cons'):
                raise Unsupported('HOLES EMPTY / with an area constraint')
            if n.kw.get('inner'):
                # INNER drops holes around a ring that has a hole itself; with the minimum
                # width / space / enclosed area of this deck such a hole is large
                self.notes.append('HOLES INNER taken as all holes (differs around nested rings)')
            a = self.cif(n.args[0], local, ctx, depth + 1)
            return self._mk(ctx, a[1], ['close', 'and-not %s' % a[1]])
        if op == 'sel':
            # Polygon selections keep or drop whole connected regions of the first layer
            # (bloat-all from a seed inside it; Magic's tiles connect through edges only,
            # like Calibre's polygons that touch in a point). Touching: edge_touch below.
            if n.kw.get('cons'):
                raise Unsupported('selection with a count')
            if any(k in n.kw for k in ('by_net', 'even', 'odd')):
                raise Unsupported('selection option')
            kind, neg = n.kw['kind'], n.kw.get('neg')
            a = self.cif(n.args[0], local, ctx, depth + 1)
            A = self._lay(ctx, a)
            try:
                b = self.cif(n.args[1], local, ctx, depth + 1)
            except Empty as e:
                self.unread(e)
                b = None
            if b is None:
                # empty second operand
                keep = {'interact': neg, 'inside': neg, 'outside': not neg, 'enclose': neg,
                        'touch': neg}.get(kind)
                if keep is None:
                    raise Unsupported('selection %s' % kind)
                if keep:
                    return a
                raise Empty('%s empty' % kind)
            B = self._lay(ctx, b)
            # Region selection with bloat-all (flood from a seed into the connected regions
            # of a layer), seeded inside the flooded layer. The region operators of 8.3.69x
            # cifoutput ("interacting", "overlapping", ...) cannot be used with Magic 8.3.697:
            # they never output anything (their copy loop pushes no tile; fixed upstream in
            # 8.3.70x, commit 2c6d97b2), and the flagged ones crash the style load next to
            # "squares" (co_client taken for a BloatData pointer in CIFTechFinal).

            def over(x, neg_):
                seed = self._mk(ctx, x, ['and %s' % A])[1]
                hit = self._mk(ctx, None, ['bloat-all %s %s' % (seed, A), 'and %s' % A])
                return self._mk(ctx, A, ['and-not %s' % hit[1]]) if neg_ else hit

            def over_in(base, x):
                seed = self._mk(ctx, x, ['and %s' % base])[1]
                return self._mk(ctx, None, ['bloat-all %s %s' % (seed, base), 'and %s' % base])[1]
            def edge_touch(base):
                # the parts of base next to B (B grown by 1 nm, outside B). A contact in a
                # single point (corner to corner, Manhattan) leaves an isolated 1 x 1 nm
                # square there, which not-square removes: only shared edge parts of positive
                # length count, as for Calibre / KLayout INTERACT and TOUCH
                return self._mk(ctx, B, ['grow 1', 'and %s' % base, 'and-not %s' % B, 'not-square'])[1]
            if kind == 'interact':
                ov = self._mk(ctx, B, ['and %s' % A])[1]
                return over(self._mk(ctx, ov, ['or %s' % edge_touch(A)])[1], neg)
            if kind == 'inside':
                out = self._mk(ctx, A, ['and-not %s' % B])[1]
                return over(out, not neg)
            if kind == 'outside':
                return over(B, not neg)
            if kind == 'enclose':
                bout = self._mk(ctx, B, ['and-not %s' % A])[1]
                bin_ = self._mk(ctx, B, ['and-not %s' % over_in(B, bout)])[1]
                return over(bin_, neg)
            if kind == 'touch':
                hit = self._mk(ctx, over_in(A, edge_touch(A)), ['and-not %s' % over_in(A, B)])
                return self._mk(ctx, A, ['and-not %s' % hit[1]]) if neg else hit
            raise Unsupported('selection %s' % kind)
        if op == 'area':
            # AREA selection: the regions of A are the enclosed space regions of a 1 nm frame
            # around A; "close" fills the ones with an area below the limit
            a = self.cif(n.args[0], local, ctx, depth + 1)
            A = self._lay(ctx, a)
            lo, hi = self.area_range(n.kw['cons'])
            frame = self._mk(ctx, A, ['grow 1', 'and-not %s' % A])[1]

            def small(x):
                # "close a": Magic compares the space area in CIF plane units (1 nm at the
                # tech grid of 10 nm, 0.5 nm after the rescale to the 5 nm GDS grid) with a
                # multiplied by the rescale factor (2). ics55_drc_all.tcl always rescales
                # to 5 nm (scalegrid 1 2), so the area in nm^2 is written times 2
                x = 2 * x
                if x >= 2 ** 31:
                    raise Unsupported('AREA beyond the range of close')
                c = self._mk(ctx, frame, ['close %d' % x])[1]
                return self._mk(ctx, c, ['and-not %s' % frame, 'and %s' % A])[1]
            if hi is not None and lo is not None:
                r = self._mk(ctx, small(hi), ['and-not %s' % small(lo)])
            elif hi is not None:
                r = ('layer', small(hi))
            else:
                r = self._mk(ctx, A, ['and-not %s' % small(lo)])
            return self._mk(ctx, A, ['and-not %s' % r[1]]) if n.kw.get('neg') else r
        if op == 'with_width':
            # WITH WIDTH as the KLayout runtime defines it (sv_with_width): the opening of A
            # by the width; on the 5 nm grid "shrink s, grow s" with s = (w - 1) // 2 keeps
            # exactly the parts at least w wide
            a = self.cif(n.args[0], local, ctx, depth + 1)
            A = self._lay(ctx, a)
            lo, hi = self.len_range(n.kw['cons'])

            def opened(w):
                s = (w - 1) // 2
                if s <= 0:
                    return A
                return self._mk(ctx, A, ['shrink %d' % s, 'grow %d' % s, 'and %s' % A])[1]
            r = opened(lo) if lo else A
            if hi is not None:
                r = self._mk(ctx, r, ['and-not %s' % opened(hi)])[1]
            return self._mk(ctx, A, ['and-not %s' % r]) if n.kw.get('neg') else ('layer', r)
        raise Unsupported(op if op != 'esel' else 'edge operation')

    def unread(self, e):
        """an operand Magic does not read, at a point where it would be dropped (OR, NOT,
        second operand of a selection). Exact for the layers of other metal stacks (never
        drawn with the deck default 1P6M1TM) and the exemption markers (applied to the
        markers afterwards); for any other drawn layer dropping it changes the result in
        either direction (more area flagged after a NOT, false narrow parts after an OR):
        not expressible."""
        name = str(e)
        if name in self.primary and name not in self.waiver_prims and not OTHER_STACK.match(name):
            raise Unsupported('%s not read by Magic' % name)

    def _lay(self, ctx, x):
        """a CIF layer for an operand (type lists become a templayer, so that stacked contact
        types are included and region operators see one plane)"""
        return x[1] if x[0] == 'layer' else self._mk(ctx, x[1], [])[1]

    @staticmethod
    def _bounds(cons, scale, what):
        lo = hi = None
        for c in cons:
            if not isinstance(c[1], (int, float)):
                raise Unsupported('%s constraint expression' % what)
            v = int(round(c[1] * scale))
            if c[0] == '<':
                hi = v
            elif c[0] == '<=':
                hi = v + 1
            elif c[0] == '>':
                lo = v + 1
            elif c[0] == '>=':
                lo = v
            elif c[0] == '==':
                lo, hi = v, v + 1
            else:
                raise Unsupported('%s constraint %s' % (what, c[0]))
        return lo, hi

    def area_range(self, cons):
        """[lo, hi) in nm^2"""
        return self._bounds(cons, UM * UM, 'AREA')

    def len_range(self, cons):
        """[lo, hi) in nm"""
        return self._bounds(cons, UM, 'WITH WIDTH')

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
            # ENC is not native: Magic's surround looks at the edges of the outer layer (the
            # d wide strip inside them must not hold the inner layer), Calibre at the edges
            # of the inner layer inside the outer one; they differ wherever the inner layer
            # covers an outer edge (SAB across AA: Magic flags the AA edges under the SAB)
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
                at = self._mk(ctx, a, ['grow 1', 'and %s' % b])[1]
                bhit = self._mk(ctx, None, ['bloat-all %s %s' % (at, b), 'and %s' % b])[1]
                b = self._mk(ctx, b, ['and-not %s' % bhit])[1]
                self.notes.append('two-layer EXT: shapes of the second layer touching the first not measured')
            return ('cif', ctx, ['cifspacing %s %s %d %s \\\n\t"%s"' % (a, b, d, adj, msg)])
        if kind == 'enc' and len(ops) == 2:
            inner, outer = ops
            if n.kw.get('outside_also'):
                lines = ['grow %d' % d, 'and-not %s' % outer[1]]
                err = self._mk(ctx, inner[1], lines)
            else:
                self.notes.append('ENC: inner parts outside the outer layer not measured near the crossing')
                # Calibre measures the edges of inner inside outer against the edges of outer
                # (Euclidean). part = inner inside outer; ring = the d wide band outside outer.
                # Magic's two-layer cifspacing looks out of the edges of part (Euclidean with
                # "drc euclidean on"), a coincident edge touches the ring (distance 0, flagged).
                # Where inner leaves outer the cut edge of part is no inner edge and the inner
                # edges running out are perpendicular to the outer edge (ABUT 90, not
                # measured): the ring within d of the inner parts outside outer is dropped
                # (violations there are missed: partial)
                part = self._mk(ctx, inner[1], ['and %s' % outer[1]])
                outp = self._mk(ctx, inner[1], ['and-not %s' % outer[1], 'grow %d' % d])
                ring = self._mk(ctx, outer[1], ['grow %d' % d, 'and-not %s' % outer[1],
                                                'and-not %s' % outp[1]])
                return ('cif', ctx, ['cifspacing %s %s %d touching_illegal \\\n\t"%s"'
                                     % (part[1], ring[1], d, msg)])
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
        waivers = []
        for _ in range(40):
            if n.op == 'name' and n.kw['name'].upper() in local:
                n = local[n.kw['name'].upper()]
                continue
            if n.op == 'bracket' and n.args:
                n = n.args[0]
                continue
            if n.op in ('sel', 'esel') and n.kw.get('neg') and n.kw.get('kind') in \
                    ('inside', 'interact', 'inside_edge') and not n.kw.get('cons') \
                    and self.waiver_only(n.args[1], local):
                inner = n.args[0]
                while inner.op == 'name' and inner.kw['name'].upper() in local:
                    inner = local[inner.kw['name'].upper()]
                if inner.op != 'name':
                    waivers.append(('inside' if 'inside' in n.kw['kind'] else 'interact',
                                    n.args[1], local))
                    n = inner
                    continue
            if n.op == 'bool' and n.kw.get('op_') in ('NOT', 'AND') and len(n.args) == 2 \
                    and self.waiver_only(n.args[1], local):
                inner = n.args[0]
                while inner.op == 'name' and inner.kw['name'].upper() in local:
                    inner = local[inner.kw['name'].upper()]
                if inner.op != 'name':
                    waivers.append(('not' if n.kw['op_'] == 'NOT' else 'and', n.args[1], local))
                    n = inner
                    continue
            break
        return n, waivers

    def ambiguous(self, n, local, depth=0, seen=None):
        """notes for drawn layers of one Magic type used without the rest of their group"""
        seen = set() if seen is None else seen
        out = set()
        if depth > 200 or not isinstance(n, P.Node):
            return out

        def leaves(x, loc, d=0):
            # names unioned at this point (through OR / COPY / names of such)
            if d > 60:
                return [], []
            if x.op == 'name':
                k = x.kw['name'].upper()
                if k in loc:
                    return leaves(loc[k], loc, d + 1)
                if k in self.primary:
                    return [k], []
                if k in self.defs:
                    return leaves(self.defs[k], {}, d + 1)
                return [], []
            if (x.op in ('bool', 'nary') and x.kw.get('op_') == 'OR') or x.op in ('copy', 'bracket'):
                ps, rest = [], []
                for a in x.args:
                    p_, r_ = leaves(a, loc, d + 1)
                    ps += p_
                    rest += r_
                return ps, rest
            return [], [(x, loc)]
        ps, rest = leaves(n, local)
        for p in ps:
            g = self.groups.get(p)
            if g and not g <= set(ps):
                out.add('%s is read with %s into one Magic type' % (p, '/'.join(sorted(g - {p}))))
        for x, loc in rest:
            key = id(x)
            if key in seen:
                continue
            seen.add(key)
            for a in x.args:
                out |= self.ambiguous(a, loc, depth + 1, seen)
        return out

    def waiver_gds(self, n, local, depth=0):
        """GDS (layer, datatype) list of a waiver expression that is a union of drawn layers,
        else None (then the waiver cannot be applied exactly)"""
        if depth > 40:
            return None
        if n.op == 'bracket' and n.args:
            return self.waiver_gds(n.args[0], local, depth + 1)
        if n.op == 'name':
            k = n.kw['name'].upper()
            if k in local:
                return self.waiver_gds(local[k], local, depth + 1)
            if k in self.prim_gds:
                return self.prim_gds[k]
            if k in self.defs:
                return self.waiver_gds(self.defs[k], {}, depth + 1)
            return None
        if (n.op in ('bool', 'nary') and n.kw.get('op_') == 'OR') or n.op == 'copy':
            out = []
            for a in n.args:
                g = self.waiver_gds(a, local, depth + 1)
                if g is None:
                    return None
                out += g
            return sorted(set(out))
        return None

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
        lay = self._lay(ctx, x)
        # (squares straight on the contact type list crashes Magic 8.3.697: via a templayer)
        sq = self._mk(ctx, lay, ['squares 0 %d %d' % (d, 4 * d)])
        rest = self._mk(ctx, lay, ['and-not %s' % sq[1]])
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
            # the drawn-layer copies are on planes of their own: Magic's cut types and the
            # routing metals (a cut carries its metal; the metal around it is drawn metal)
            inner = {NATIVE_OF.get(t, t) for t in inner}
            outer = {NATIVE_OF.get(t, t) for t in outer}
            self.notes.append('RECTANGLE ENCLOSURE on the cut types: cuts Magic does not read as a contact are not checked')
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
        if len(goods) > 1 or nm(max(dirv)) != d or nm(max(allv)) != a:
            self.notes.append('RECTANGLE ENCLOSURE: only the enclosure every GOOD set implies')
        return ('native', rules)

    def output(self, rule, n, local, msg):
        """-> (list of results, waivers)"""
        n, waivers = self.unwrap(n, local)
        amb = self.ambiguous(n, local)
        if amb:
            # e.g. VIA1BAR alone: Magic has VIA1i and VIA1bar in one type, a bar-only rule
            # would flag the square cuts too
            raise Unsupported('; '.join(sorted(amb)))
        res = None
        try:
            if n.op == 'check':
                res = self.check(rule, n, local, msg)
            elif n.op == 'area' and not n.kw.get('neg'):
                res = self.area(n, local, msg)
            elif n.op == 'rectangle':
                res = self.rectangle(n, local, msg)
            elif n.op == 'rect_enc':
                res = self.rect_enc(n, local, msg)
        except Unsupported:
            if n.op in ('check', 'rect_enc'):
                raise
        if res is None:
            # any other region expression: must be empty
            ctx = Ctx(self)
            r = self.cif(n, local, ctx)
            lay = self._lay(ctx, r)
            res = ('cif', ctx, ['cifmaxwidth %s 0 bend_illegal \\\n\t"%s"' % (lay, msg)])
        return (res if isinstance(res, list) else [res]), waivers

    # -- driver ----------------------------------------------------------------------------
    def run(self, budget=CIF_BUDGET):
        pending = []
        nrules = 0
        self.waivers = {}
        self.halo = {}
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
            if name in KLAYOUT_ONLY_RULES:
                self.report.append((name, 'no', KLAYOUT_ONLY_RULES[name]))
                continue
            done, why = [], None
            self.notes = []

            def gds_of(waivers):
                out = []
                for mode, expr, loc in waivers:
                    g = self.waiver_gds(expr, loc)
                    if g is None:
                        self.notes.append('waiver %s not a union of drawn layers' % mode)
                    elif [mode, [list(x) for x in g]] not in out:
                        out.append([mode, [list(x) for x in g]])
                return out
            # exemptions per output; outputs with different exemptions ("... NOT INDALL" /
            # "... AND INDALL") get their own message (suffix " {i}") so that the markers
            # can be told apart, waiver key "<rule>#<i>"
            per = [gds_of(self.unwrap(o, dict(local))[1]) for o in outs]
            split = any(w != per[0] for w in per)
            for i, o in enumerate(outs):
                omsg = '%s {%d}' % (msg, i + 1) if split else msg
                try:
                    res, _ = self.output(name, o, dict(local), omsg)
                    done += res
                except Empty as e:
                    done.append(('empty', str(e)))
                except Unsupported as e:
                    why = str(e)
                except (KeyError, AttributeError, TypeError, IndexError) as e:
                    why = 'translator: %s' % e
            if why is not None and not any(d[0] in ('native', 'cif') for d in done):
                self.report.append((name, 'no', why))
                continue
            for d in done:
                if d[0] == 'native':
                    self.native.append((name, d[1]))
                elif d[0] == 'cif':
                    pending.append((name, d))
            # Magic's error boxes reach up to the rule distance past Calibre's error region:
            # the exemption regions are grown by the largest distance of the rule (a marker
            # within that distance of a NODRC edge may be dropped: misses, never false ones)
            dist = 0
            for d in done:
                lines = d[1] if d[0] == 'native' else d[2] if d[0] == 'cif' else []
                for l in lines:
                    w = l.split('\\')[0].split()
                    if not w:
                        continue
                    # edge rules only: the boxes of area / cifmaxwidth rules lie inside the
                    # error region
                    if w[0] in ('width', 'spacing', 'edge4way', 'surround', 'cifwidth', 'cifspacing'):
                        dist = max([dist] + [int(x) for x in w[1:] if x.isdigit()])
            self.halo[name] = dist / UM
            if split:
                for i, w in enumerate(per):
                    if w:
                        self.waivers['%s#%d' % (name, i + 1)] = w
            elif per[0]:
                self.waivers[name] = per[0]
            if all(d[0] == 'empty' for d in done):
                self.report.append((name, 'never', 'uses layers Magic does not read'))
            elif why:
                self.report.append((name, 'partial', why))
            elif self.notes:
                self.report.append((name, 'partial', '; '.join(sorted(set(self.notes)))))
            else:
                self.report.append((name, 'ok', ''))
        # CIF rules: whole rules, in deck order (neighbouring rules share layers), into as
        # many CIF styles of at most `budget` layers as needed. Style k is checked by DRC
        # style drc(full) (k = 1) or drc(full<k>); scripts/ics55_drc_all.tcl runs them all.
        byrule = collections.OrderedDict()
        for name, d in pending:
            byrule.setdefault(name, []).append(d)
        self.styles = []          # [{'layers': [(name, lines)], 'memo': {}, 'rules': []}]

        def need_of(st, ds):
            memo, need = dict(st['memo']), 0
            for d in ds:
                sim = {}
                for (lname, lines) in d[1].new:
                    key = self._key(lines, sim)
                    if key not in memo:
                        need += 1
                        memo[key] = 'n%d' % need
                    sim[lname] = memo[key]
            return need

        # Magic computes the derived layers of a style over every check area plus the
        # largest grow / shrink of the style: rules with a large reach are packed together
        # (after the others), so that the styles of the short-range rules stay fast
        def reach(ds):
            r = 0
            for d in ds:
                for _, lines in d[1].new:
                    for l in lines:
                        m = re.match(r'(grow|shrink) (\d+)', l)
                        if m:
                            r = max(r, int(m.group(2)))
            return r
        order = sorted(byrule.items(), key=lambda kv: reach(kv[1]) > 1000)
        for name, ds in order:
            st = self.styles[-1] if self.styles else None
            if st is None or len(st['layers']) + need_of(st, ds) > budget:
                st = {'layers': [], 'memo': {}, 'rules': []}
                self.styles.append(st)
                if need_of(st, ds) > budget:
                    raise RuntimeError('rule %s needs more than %d CIF layers' % (name, budget))
            for d in ds:
                mapping = {}
                for (lname, lines) in d[1].new:
                    key = self._key(lines, mapping)
                    if key in st['memo']:
                        mapping[lname] = st['memo'][key]
                        continue
                    newname = 'c%d' % len(st['layers'])
                    mapping[lname] = newname
                    st['memo'][key] = newname
                    st['layers'].append((newname, self._subst(lines, mapping)))
                st['rules'].append((name, self._subst(d[2], mapping)))
        self.cif_rules = [r for st in self.styles for r in st['rules']]
        self.cif_layers = [l for st in self.styles for l in st['layers']]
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
    @staticmethod
    def style_names(k):
        """(cifoutput style, DRC variant) of CIF partition k (0 based)"""
        return ('drc', 'full') if k == 0 else ('drc%d' % (k + 1), 'full%d' % (k + 1))

    def variants(self):
        return [self.style_names(k)[1] for k in range(1, len(self.styles))]

    def cif_style(self):
        out = []
        for k, st in enumerate(self.styles):
            out += ['style %s' % self.style_names(k)[0], ' scalefactor 10 nanometers', ' gridlimit 1', '']
            for name, lines in st['layers']:
                head = lines[0].split()
                out.append(' templayer %s %s' % (name, ' '.join(head[2:])) if len(head) > 2 else ' templayer %s' % name)
                for l in lines[1:]:
                    out.append('  ' + l)
            out.append('')
        return '\n'.join(out) + '\n'

    def drc_section(self):
        out = [' # ---- native rules (Calibre rules on unions of drawn layers)']
        out.append(' variants (fast),(full)')
        for name, rules in self.native:
            for r in rules:
                out.append(' ' + r)
        out.append('')
        for k, st in enumerate(self.styles):
            cs, var = self.style_names(k)
            out.append(' # ---- CIF rules on derived layers, part %d of %d (cifoutput style "%s")'
                       % (k + 1, len(self.styles), cs))
            out.append(' variants (%s)' % var)
            out.append(' cifstyle %s' % cs)
            for name, rules in st['rules']:
                for r in rules:
                    out.append(' ' + r)
            out.append('')
        out.append(' variants *')
        return '\n'.join(out) + '\n'

    def waiver_json(self):
        """for the DRC runner: CIF styles to run and the exemption regions per rule"""
        import json
        return json.dumps({
            'styles': ['drc(%s)' % self.style_names(k)[1] for k in range(max(1, len(self.styles)))],
            'waivers': self.waivers,
            'halo': {k: v for k, v in self.halo.items() if v and any(
                w == k or w.startswith(k + '#') for w in self.waivers)},
            'status': {n: s for n, s, _ in self.report},
        }, indent=1, sort_keys=True) + '\n'

    def summary(self):
        c = collections.Counter(st for _, st, _ in self.report)
        why = collections.Counter(self.reason_class(w) for _, st, w in self.report if st == 'no')
        pwhy = collections.Counter(w for _, st, w in self.report if st == 'partial')
        lines = ['Calibre rules: %d   translated fully: %d   partly: %d   not expressible: %d   never apply: %d'
                 % (self.nrules, c['ok'], c['partial'], c['no'], c['never']),
                 'native Magic rules: %d   CIF rules: %d   CIF layers: %d in %d styles (<= %d each)'
                 % (sum(len(r) for _, r in self.native), len(self.cif_rules), len(self.cif_layers),
                    len(self.styles), CIF_BUDGET),
                 '', 'not expressible in Magic, by reason (first unsupported operation met):']
        for w, k in why.most_common():
            lines.append('  %4d  %s' % (k, w))
        lines += ['', 'partly translated, by reason:']
        for w, k in pwhy.most_common():
            lines.append('  %4d  %s' % (k, w))
        lines += ['', 'status: ok = every output translated with operations believed exact (see the',
                  'differential test results in README.md); partial = translated with the named',
                  'approximation or with some outputs missing; no = not expressible; never = uses',
                  'layers Magic does not read. Exemption regions (NODRC ...) are applied by the',
                  'runner (magic_drc.py of the LibreLane plugin + ics55_drc_waivers.json), not by Magic.',
                  'The status is for GDS input. On DEF / LEF abstracts (MAGIC_DRC_USE_GDS false) the',
                  'runner paints the metal copies drcm1 .. drcm7 from the routing, vias and LEF pins',
                  '(ics55_abstract_paint); the front-end copies stay empty, LEF OBS is not checked and',
                  'no exemption region is known, so there only the metal / via rules apply, to the',
                  'routing and the pins.', '']
        for name, st, w in self.report:
            lines.append('%-28s %-8s %s' % (name, st, w))
        return '\n'.join(lines) + '\n'

    @staticmethod
    def reason_class(w):
        for k, v in REASON_CLASSES:
            if re.search(k, w):
                return v
        return w


# why an operation has no Magic equivalent (summary grouping)
REASON_CLASSES = [
    (r'^density', 'DENSITY (KLayout only: windowed density)'),
    (r'net_area_ratio', 'NET AREA RATIO (antenna, KLayout only)'),
    (r'^edge operation|edge_or|expand_edge|convex_edge|^length|^angle',
     'edge layer operation (COIN / INSIDE / TOUCH EDGE, LENGTH, ANGLE, EXPAND EDGE, CONVEX EDGE):'
     ' Magic DRC has no edge layers'),
    (r'count', 'selection with a polygon count: no counting region operator'),
    (r'^rectangle|enclose_rect', 'RECTANGLE / ENCLOSE RECTANGLE selection: no per-region'
     ' bounding-box test without false hits between neighbouring regions'),
    (r'^extent', 'EXTENT: extent of the whole database, also of layers Magic does not read (cifoutput bbox only sees Magic types)'),
    (r'^check$|^check', 'check result used as a layer: Magic rules give markers, not regions'),
    (r'connected', 'EXT CONNECTED: no net information in Magic DRC'),
    (r'angled|ANGLED|PROJECTING|PARALLEL|corner_to_edge|inside_also|opt|option',
     'check option (PROJECTING / PARALLEL / ANGLED / CORNER TO EDGE ...) without Magic equivalent'),
    (r'with_text', 'WITH TEXT: no text in Magic DRC'),
    (r'> 0|coincident|touching allowed', 'zero distance allowed (coincident / touching shapes),'
     ' Magic flags them'),
    (r'same drawn layer', 'EXT between layers derived from the same drawn layer'),
    (r'int with 2|with 2 operands', 'two-layer INT'),
]
KLAYOUT_ONLY_RULES = {}
# drawn-layer copies (gen_magic_tech.py MARKERS 'drc*') -> the Magic types of that layer
NATIVE_OF = {'drcct': 'allcont', 'drcact': 'allactive', 'drcpoly': 'allpoly',
             'drcm1': 'allm1', 'drcm2': 'allm2', 'drcm3': 'allm3', 'drcm4': 'allm4',
             'drcm5': 'allm5', 'drcm6': 'allm6', 'drcm7': 'allm7'}


def translate(gds_types, planes, minus=None, deck=DRC_DECK):
    tr = Translator(deck, gds_types, planes, minus)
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
