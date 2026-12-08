#!/usr/bin/env python3
"""Differential fuzz test of the KLayout DRC deck against Calibre (the reference).

  fuzz_drc.py --out DIR [--rules REGEX] [--samples N] [--seed S] [--diag P]
              [--rd KEY=VAL ...] [--build-only] [--reuse] [--report]

For every rule of the expanded Calibre deck (ICsprout_CalDRC_expanded.svrf) the script builds
N small random layouts ("windows") from the drawn layers the rule is built from (the input
layers its derived layers come from), with sizes, gaps and enclosures around the rule's own
values (value - 5 nm, value, value + 5 nm, 2 x, 3 x), implant / well context, and with
probability --diag 45 degree shapes (chamfered rectangles, 45 degree bars). All windows go
into one GDS (TOP), far apart. Calibre and KLayout (the generated deck, flat) run the whole
deck on it, and every window is compared for every rule: per window the marker count of
each tool and whether every marker of one tool overlaps one of the other (compare.match).
Density rules (_D_) are compared on the total count only (their windows span the layout).

Output in DIR: test.gds, windows.json, cal/out.db, kl.lyrdb, result.json and a table:
  rule  windows-fired(cal) windows-fired(kl) differing-windows ...
--report prints the table of a previous run. KLayout runs through KLAYOUT_BIN (klayout_run.py).
"""
import argparse
import collections
import json
import math
import os
import random
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, HERE)
import svrf_parse as P  # noqa: E402
from svrf2klayout import Gen  # noqa: E402
import calibre_run as C  # noqa: E402
import klayout_run as K  # noqa: E402
import compare as M  # noqa: E402

SVRF = os.path.join(HERE, 'ICsprout_CalDRC_expanded.svrf')
DECK = os.path.join(ROOT, 'icsprout55', 'libs.tech', 'klayout', 'tech', 'ics55.drc')
GRID = 0.005
# implant / well context (device recognition needs it)
CONTEXT = ['NPI', 'PPI', 'NW1I']
# marker layers that exempt checks: rarely drawn (they would hide the rule)
WAIVERS = {'NODRC', 'NODRCI', 'SRINGBLK', 'SRINGBLKI', 'LATCHUP', 'LATCHUPI', 'CHIPBLK', 'CHIPBLKI',
           'DUMBLK', 'DUMBLKI'}


def snap(v):
    return round(round(v / GRID) * GRID, 3)


# ------------------------------------------------------------------------------------------
# rule analysis
# ------------------------------------------------------------------------------------------

def rule_info(deck, g):
    """rule -> (input layer names of the whole expression tree, distances in um)"""
    out = {}
    order = []

    def visit_rule(s):
        local, outs = {}, []
        P.walk_stmts(s[3], lambda q, p: local.setdefault(q[1].upper(), q[2]) if q[0] == 'assign' else None)
        P.walk_stmts(s[3], lambda q, p: outs.append(q[1]) if q[0] == 'out' else None)
        prims, dist, seen = set(), set(), set()

        def num(v):
            if isinstance(v, (int, float)) and 0 < v < 50:
                dist.add(float(v))

        def walk(n, loc, depth=0):
            if not isinstance(n, P.Node) or depth > 400:
                return
            if n.op == 'name':
                k = n.kw['name'].upper()
                if k in loc and ('L', k) not in seen:
                    seen.add(('L', k))
                    walk(loc[k], loc, depth + 1)
                elif k in g.global_defs and ('D', k) not in seen:
                    seen.add(('D', k))
                    walk(g.global_defs[k], {}, depth + 1)
                elif k in g.layer_numbers and g.layer_specs(k):
                    prims.add(k)
                return
            for key in ('cons', 'w', 'l'):
                v = n.kw.get(key)
                if isinstance(v, (int, float)):
                    num(v)
                    continue
                for c in v or []:
                    if isinstance(c, tuple) and len(c) == 2:
                        if n.op == 'area':
                            if isinstance(c[1], (int, float)) and c[1] > 0:
                                num(math.sqrt(c[1]))
                        else:
                            num(c[1])
            if n.op == 'size':
                d = n.kw.get('d')
                num(abs(d) if isinstance(d, (int, float)) else None)
            for gg in n.kw.get('goods') or []:
                for v, _ in gg:
                    num(v)
            for v in n.kw.values():
                if isinstance(v, P.Node):
                    walk(v, loc, depth + 1)
            for a in n.args:
                walk(a, loc, depth + 1)
        for o in outs:
            walk(o, local)
        out[s[1]] = (prims, sorted(dist))
        order.append(s[1])

    def visit(stmts, defines):
        for s in stmts:
            if s[0] == 'define':
                defines[s[1].upper()] = s[2]
            elif s[0] == 'ifdef':
                _, nm, val, neg, body, other = s
                v = defines.get(nm.upper())
                cond = v is not None and (val is None or str(v).upper() == str(val).upper())
                if neg:
                    cond = not cond
                visit(body if cond else other, defines)
            elif s[0] == 'rule':
                visit_rule(s)
    visit(deck.stmts, {})
    return out, order


# ------------------------------------------------------------------------------------------
# layout generation
# ------------------------------------------------------------------------------------------

def gen_window(rng, prims, dists, diag):
    """list of (layer, kind, data) in um from (0, 0): kind 'box' (x1, y1, x2, y2) or 'poly' points"""
    d = [x for x in dists if x >= GRID] or [0.1]
    dmax = max(d)
    W = snap(min(max(2.0, 5 * dmax + 1.0), 16.0))
    cand = set()
    for x in d:
        for v in (x - GRID, x, x + GRID, 2 * x, 3 * x):
            if 0 < v <= 20.0:
                cand.add(snap(v))
    cand = sorted(cand) or [snap(min(d)), snap(min(d)) - GRID] if not cand else sorted(cand)
    cand = [c for c in cand if c > 0] or [1.0]
    gaps = [0.0] + cand
    layers = sorted(p for p in prims if p not in WAIVERS) or sorted(prims)
    rects = []

    def size():
        if rng.random() < 0.7:
            return rng.choice(cand)
        return snap(rng.uniform(0.05, W / 2))

    n = rng.randint(2, 7)
    for i in range(n):
        lay = rng.choice(layers)
        w, h = size(), size()
        mode = rng.random()
        if not rects or mode < 0.1:
            x, y = snap(rng.uniform(0, W - w)), snap(rng.uniform(0, W - h))
        else:
            _, px1, py1, px2, py2 = rng.choice(rects)
            if mode < 0.5:       # beside, at a gap
                gp = rng.choice(gaps)
                side = rng.randrange(4)
                if side == 0:
                    x, y = px2 + gp, snap(rng.uniform(py1 - h, py2))
                elif side == 1:
                    x, y = px1 - gp - w, snap(rng.uniform(py1 - h, py2))
                elif side == 2:
                    x, y = snap(rng.uniform(px1 - w, px2)), py2 + gp
                else:
                    x, y = snap(rng.uniform(px1 - w, px2)), py1 - gp - h
            elif mode < 0.75:    # around the previous one, margin per side
                m = [rng.choice(gaps) for _ in range(4)]
                x, y = px1 - m[0], py1 - m[1]
                w, h = (px2 - px1) + m[0] + m[2], (py2 - py1) + m[1] + m[3]
            elif mode < 0.9:     # inside the previous one
                m = [rng.choice(gaps) for _ in range(4)]
                x, y = px1 + m[0], py1 + m[1]
                w, h = (px2 - px1) - m[0] - m[2], (py2 - py1) - m[1] - m[3]
                if w <= 0 or h <= 0:
                    continue
            else:                # crossing it
                if rng.random() < 0.5:
                    x, y = px1 - rng.choice(gaps), snap(rng.uniform(py1, py2 - min(h, py2 - py1)))
                    w = (px2 - px1) + 2 * (px1 - x)
                else:
                    y, x = py1 - rng.choice(gaps), snap(rng.uniform(px1, px2 - min(w, px2 - px1)))
                    h = (py2 - py1) + 2 * (py1 - y)
        x, y, w, h = snap(x), snap(y), snap(w), snap(h)
        if w <= 0 or h <= 0:
            continue
        rects.append((lay, x, y, x + w, y + h))
    if not rects:
        return gen_window(rng, prims, dists, diag)
    x1 = min(r[1] for r in rects) - 1.0
    y1 = min(r[2] for r in rects) - 1.0
    x2 = max(r[3] for r in rects) + 1.0
    y2 = max(r[4] for r in rects) + 1.0
    shapes = []
    for lay, a, b, c, e in rects:
        dp = diag_shape(rng, a, b, c, e, cand) if diag and rng.random() < diag else None
        dp = clean(dp) if dp else None
        if dp and simple(dp):
            shapes.append((lay, 'poly', dp))
        else:
            shapes.append((lay, 'box', (a, b, c, e)))
    if not (set(CONTEXT) & prims) or rng.random() < 0.5:
        xm = snap(rng.uniform(x1, x2))
        kind = rng.randrange(5)
        if kind == 0:
            shapes.append(('NPI', 'box', (x1, y1, x2, y2)))
        elif kind == 1:
            shapes += [('NW1I', 'box', (x1, y1, x2, y2)), ('PPI', 'box', (x1, y1, x2, y2))]
        elif kind == 2:
            shapes += [('NPI', 'box', (x1, y1, xm, y2)), ('NW1I', 'box', (xm, y1, x2, y2)),
                       ('PPI', 'box', (xm, y1, x2, y2))]
        elif kind == 3:
            shapes += [('PPI', 'box', (x1, y1, xm, y2)), ('NPI', 'box', (xm, y1, x2, y2))]
    waiv = sorted(WAIVERS & prims)
    if waiv and rng.random() < 0.1:
        shapes.append((waiv[0], 'box', (x1, y1, snap((x1 + x2) / 2), y2)))
    pts = []
    for s in shapes:
        if s[1] == 'box':
            pts += [(s[2][0], s[2][1]), (s[2][2], s[2][3])]
        else:
            pts += s[2]
    mx = min(p[0] for p in pts)
    my = min(p[1] for p in pts)
    out = []
    for lay, k, dd in shapes:
        if k == 'box':
            out.append((lay, k, (snap(dd[0] - mx), snap(dd[1] - my), snap(dd[2] - mx), snap(dd[3] - my))))
        else:
            out.append((lay, k, [(snap(x - mx), snap(y - my)) for x, y in dd]))
    size = max(max((s[2][2], s[2][3]) if s[1] == 'box' else (max(p[0] for p in s[2]), max(p[1] for p in s[2])))
               for s in out)
    return out, size


def diag_shape(rng, x1, y1, x2, y2, cand):
    """45 degree variant of a rectangle: chamfered corners or a 45 degree bar inside its box"""
    w, h = x2 - x1, y2 - y1
    if rng.random() < 0.6:
        c = [round(math.floor(min(rng.choice(cand + [0.0]), w / 2, h / 2) / GRID + 1e-6) * GRID, 3) for _ in range(4)]
        pts = [(x1 + c[0], y1), (x2 - c[1], y1), (x2, y1 + c[1]), (x2, y2 - c[2]), (x2 - c[2], y2),
               (x1 + c[3], y2), (x1, y2 - c[3]), (x1, y1 + c[0])]
        out = []
        for p in pts:
            if not out or out[-1] != p:
                out.append(p)
        if out[0] == out[-1]:
            out.pop()
        return out
    # 45 degree bar of width t (perpendicular) from the lower left to the upper right corner
    t = snap(min(rng.choice(cand), w, h))
    s = snap(t * math.sqrt(2) / 2) or GRID
    L = snap(min(w, h))
    if 2 * s >= L:
        return None
    return [(x1, y1), (x1 + s, y1), (x1 + L, y1 + L - s), (x1 + L, y1 + L), (x1 + L - s, y1 + L), (x1, y1 + s)]


def clean(pts):
    """drop repeated and collinear vertices"""
    p = list(pts)
    changed = True
    while changed and len(p) >= 3:
        changed = False
        for i in range(len(p)):
            a, b, c = p[i - 1], p[i], p[(i + 1) % len(p)]
            if b == a or (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) == 0:
                del p[i]
                changed = True
                break
    return p if len(p) >= 3 else None


def simple(pts):
    """polygon without repeated points, zero length or self-intersecting edges"""
    n = len(pts)
    if n < 3 or len(set(pts)) != n:
        return False
    for i in range(n):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) == 0:
            return False    # collinear vertex: Calibre rejects the polygon (degenerate boundary)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def inter(p1, p2, p3, p4):
        d1, d2 = cross(p3, p4, p1), cross(p3, p4, p2)
        d3, d4 = cross(p1, p2, p3), cross(p1, p2, p4)
        if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 and d2 and d3 and d4:
            return True
        return False
    e = [(pts[i], pts[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if inter(e[i][0], e[i][1], e[j][0], e[j][1]):
                return False
    area = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    return abs(area) > 1e-9


def build(out, rules, info, g, samples, seed, diag):
    import json as _j
    rng = random.Random(seed)
    wins = []
    for r in rules:
        prims, dists = info[r]
        for _ in range(samples):
            shapes, size = gen_window(rng, prims, dists, diag)
            wins.append((r, shapes, size))
    gap = 40.0
    pitch = snap(max(w[2] for w in wins) + gap)
    ncol = int(math.ceil(math.sqrt(len(wins))))
    spec_shapes = []
    meta = []
    for i, (r, shapes, size) in enumerate(wins):
        ox, oy = (i % ncol) * pitch, (i // ncol) * pitch
        for lay, k, dd in shapes:
            for l, dt in g.layer_specs(lay)[:1]:
                if k == 'box':
                    if dd[2] - dd[0] < GRID / 2 or dd[3] - dd[1] < GRID / 2:
                        continue
                    spec_shapes.append([l, dt, 'box', ox + dd[0], oy + dd[1], ox + dd[2], oy + dd[3]])
                else:
                    spec_shapes.append([l, dt, [[ox + x, oy + y] for x, y in dd]])
        meta.append({'rule': r, 'x': ox, 'y': oy, 'shapes': shapes})
    spec = {'top': 'TOP', 'dbu': 0.001, 'cells': {'TOP': {'shapes': spec_shapes}}}
    sp = os.path.join(out, 'spec.json')
    _j.dump(spec, open(sp, 'w'))
    _j.dump({'pitch': pitch, 'gap': gap, 'ncol': ncol, 'windows': meta}, open(os.path.join(out, 'windows.json'), 'w'))
    gds = os.path.join(out, 'test.gds')
    rc, log = K.run_klayout(os.path.join(HERE, 'mkgds.py'), {'spec': sp, 'out': gds}, cwd=out)
    if not os.path.exists(gds):
        raise RuntimeError('mkgds failed: ' + log[-2000:])
    return gds


# ------------------------------------------------------------------------------------------
# comparison
# ------------------------------------------------------------------------------------------

def compare(out, rules):
    W = json.load(open(os.path.join(out, 'windows.json')))
    pitch, ncol, n = W['pitch'], W['ncol'], len(W['windows'])
    off = W['gap'] / 2

    def wi(bb):
        x = (bb[0] + bb[2]) / 2000.0 + off
        y = (bb[1] + bb[3]) / 2000.0 + off
        c, r = int(math.floor(x / pitch)), int(math.floor(y / pitch))
        i = r * ncol + c
        return i if 0 <= c < ncol and 0 <= i < n else -1
    _, cal = C.parse_ascii_db(os.path.join(out, 'cal', 'out.db'))
    kl = K.parse_lyrdb(os.path.join(out, 'kl.lyrdb'))
    res = {}
    for r in sorted(set(cal) | set(kl)):
        cm = M.cal_markers(cal.get(r, []))
        km = M.kl_markers(kl.get(r, []))
        dens = '_D_' in r or r.endswith('_D') or re.search(r'_D_?\d', r) is not None
        cw = collections.defaultdict(list)
        kw = collections.defaultdict(list)
        for b in cm:
            cw[wi(b)].append(b)
        for b in km:
            kw[wi(b)].append(b)
        bad = []
        if dens:
            if len(cm) != len(km):
                bad.append(-1)
        else:
            for w in sorted(set(cw) | set(kw)):
                a, b = cw.get(w, []), kw.get(w, [])
                if len(a) != len(b) or M.match(a, b, 5)[0] != len(a) or M.match(b, a, 5)[0] != len(b):
                    bad.append(w)
        res[r] = {'cal': len(cm), 'kl': len(km), 'cal_windows': len(cw), 'kl_windows': len(kw),
                  'density': dens, 'bad_windows': bad[:50], 'n_bad': len(bad),
                  'bad_for': collections.Counter(W['windows'][w]['rule'] for w in bad if w >= 0).most_common(3)}
    gen = collections.Counter(w['rule'] for w in W['windows'])
    for r in rules:
        res.setdefault(r, {'cal': 0, 'kl': 0, 'cal_windows': 0, 'kl_windows': 0, 'density': False,
                           'bad_windows': [], 'n_bad': 0, 'bad_for': []})
        res[r]['generated'] = gen.get(r, 0)
    json.dump({'rules': res, 'windows': n}, open(os.path.join(out, 'result.json'), 'w'), indent=1, sort_keys=True)
    return res


def table(out):
    d = json.load(open(os.path.join(out, 'result.json')))
    res = d['rules']
    print('%-26s %6s %6s %5s %5s %5s' % ('rule', 'cal', 'kl', 'calW', 'klW', 'bad'))
    nb = 0
    for r in sorted(res):
        x = res[r]
        if x['n_bad']:
            nb += 1
        if x['n_bad'] or os.environ.get('ALL'):
            print('%-26s %6d %6d %5d %5d %5d %s' % (r, x['cal'], x['kl'], x['cal_windows'], x['kl_windows'],
                                                   x['n_bad'], x['bad_windows'][:6]))
    fired = sum(1 for x in res.values() if x['cal'] or x['kl'])
    print('windows %d, rules %d, fired (either tool) %d, differing %d' % (d['windows'], len(res), fired, nb))


def show(out, rule, win):
    """markers of both tools in one window (coordinates relative to the window) and its shapes"""
    W = json.load(open(os.path.join(out, 'windows.json')))
    w = W['windows'][win]
    ox, oy, pitch = w['x'], w['y'], W['pitch']
    off = W['gap'] / 2
    box = (ox - off, oy - off, ox + pitch - off, oy + pitch - off)
    _, cal = C.parse_ascii_db(os.path.join(out, 'cal', 'out.db'))
    kl = K.parse_lyrdb(os.path.join(out, 'kl.lyrdb'))

    def inwin(bb):
        x, y = (bb[0] + bb[2]) / 2000.0, (bb[1] + bb[3]) / 2000.0
        return box[0] <= x < box[2] and box[1] <= y < box[3]

    def rel(g):
        k, d = g
        if k == 'p':
            return 'poly ' + ' '.join('(%g,%g)' % (x / 1000.0 - ox, y / 1000.0 - oy) for x, y in d)
        return 'edges ' + ' '.join('(%g,%g;%g,%g)' % (e[0] / 1000.0 - ox, e[1] / 1000.0 - oy, e[2] / 1000.0 - ox,
                                                     e[3] / 1000.0 - oy) for e in d)
    print('window %d generated for %s at (%g, %g)' % (win, w['rule'], ox, oy))
    for lay, k, dd in w['shapes']:
        print('   %-10s %s %s' % (lay, k, dd))
    for nm, db in (('cal', cal), ('kl', kl)):
        for g in db.get(rule, []):
            if inwin(M.bbox(('p' if g[0] == 'p' else 'e', g[1]))):
                print('  %-3s %s' % (nm, rel(('p' if g[0] == 'p' else 'e', g[1]))))


def extract(out, win, dest):
    """the shapes of one window as a GDS spec (for a minimal reproduction)"""
    W = json.load(open(os.path.join(out, 'windows.json')))
    deck = P.Deck(SVRF)
    g = Gen(deck)
    shp = []
    for lay, k, dd in W['windows'][win]['shapes']:
        for l, dt in g.layer_specs(lay)[:1]:
            shp.append([l, dt, 'box'] + list(dd) if k == 'box' else [l, dt, [list(p) for p in dd]])
    json.dump({'top': 'TOP', 'dbu': 0.001, 'cells': {'TOP': {'shapes': shp}}}, open(dest, 'w'), indent=0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', required=True)
    ap.add_argument('--rules', default='.')
    ap.add_argument('--samples', type=int, default=8)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--diag', type=float, default=0.15)
    ap.add_argument('--svrf', default=SVRF)
    ap.add_argument('--drc', default=DECK)
    ap.add_argument('--rd', action='append', default=[], help='deck switch KEY=VAL for both tools')
    ap.add_argument('--build-only', action='store_true')
    ap.add_argument('--reuse', action='store_true')
    ap.add_argument('--report', action='store_true')
    ap.add_argument('--show', metavar='RULE:WINDOW', help='markers and shapes of one window')
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    if a.show:
        r, w = a.show.rsplit(':', 1)
        show(out, r, int(w))
        return
    if a.report:
        table(out)
        return
    deck = P.Deck(a.svrf)
    g = Gen(deck)
    info, order = rule_info(deck, g)
    rules = [r for r in order if re.search(a.rules, r) and info[r][0]]
    gds = os.path.join(out, 'test.gds')
    if not (a.reuse and os.path.exists(gds)):
        gds = build(out, rules, info, g, a.samples, a.seed, a.diag)
        print('rules %d, windows %d' % (len(rules), len(rules) * a.samples), flush=True)
    if a.build_only:
        return
    sw = dict(x.split('=', 1) for x in a.rd)
    if not (a.reuse and os.path.exists(os.path.join(out, 'cal', 'out.db'))):
        txt = open(a.svrf, encoding='latin-1').read()
        for k, v in sw.items():
            txt = re.sub(r'^#DEFINE\s+%s\b.*$' % re.escape(k), '#DEFINE %s %s' % (k, v), txt, flags=re.M)
        txt = M.calibre_deck(txt, gds, 'TOP', os.path.join(out, 'cal', 'out.db'))
        C.run_calibre(txt, gds, 'TOP', workdir=os.path.join(out, 'cal'), header=False, timeout=6 * 3600)
        if os.path.getsize(os.path.join(out, 'cal', 'out.db')) == 0:
            raise RuntimeError('Calibre wrote no results, see %s/cal/calibre.log' % out)
        print('calibre done', flush=True)
    if not (a.reuse and os.path.exists(os.path.join(out, 'kl.lyrdb'))):
        rd = {'input': gds, 'topcell': 'TOP', 'report': os.path.join(out, 'kl.lyrdb'), 'flat': '1', 'density_edge': 'check', 'sv_verbose_flag': '1', 'jobs': os.environ.get('FUZZ_JOBS', '4')}
        rd.update(sw)
        rc, log = K.run_klayout(a.drc, rd, cwd=out, timeout=6 * 3600)
        open(os.path.join(out, 'kl.log'), 'w').write(log)
        print('klayout done', flush=True)
    compare(out, rules)
    table(out)


if __name__ == '__main__':
    main()
