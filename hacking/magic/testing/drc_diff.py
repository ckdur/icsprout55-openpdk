#!/usr/bin/env python3
"""Differential test of the Magic DRC translation against the KLayout deck (signoff).

Usage (repo root, inside the asic-all container):
  python3 hacking/magic/testing/drc_diff.py --out DIR [--rules REGEX] [--samples N] [--seed S]
         [--replay OLD_DIR]   (the windows of an earlier run, of the rules selected)
         [--reuse] [--report]

For every translated rule (status ok / partial in hacking/magic/drc_coverage.txt) the script
generates N small random layouts ("windows") from the drawn layers the rule is built from,
with rectangle sizes, gaps and enclosures taken around the rule's own constraint values
(value - 5 nm, value, value + 5 nm, ...), on the 5 nm grid, plus implant / well context so
that Magic's derived device types exist. All windows go into one GDS, far enough apart not to
interact. KLayout (ics55.drc, flat, the tested rules selected) and Magic (every DRC style,
scripts/ics55_drc_all.tcl, exemptions applied as ICS55.MagicDRC does) check it, and every
window is compared for every rule: fires in both / KLayout only / Magic only / neither. Every
window counts for every rule, not only for the rule it was generated for.

Output in DIR: test.gds, kl.lyrdb, magic.raw, result.json (per rule counts and the windows
that differ) and a table on stdout. --report prints the table of a previous run.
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
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
PDK = os.path.join(ROOT, 'icsprout55')
TECH = os.path.join(PDK, 'libs.tech', 'magic', 'ics55.tech')
WAIVERS = os.path.join(PDK, 'libs.tech', 'magic', 'ics55_drc_waivers.json')
PLUGIN = os.path.join(PDK, 'libs.tech', 'librelane', 'librelane_plugin_ics55')
DECK = os.path.join(PDK, 'libs.tech', 'klayout', 'tech', 'ics55.drc')
sys.path.insert(0, os.path.join(ROOT, 'hacking', 'magic'))
sys.path.insert(0, os.path.join(ROOT, 'hacking', 'svrf2klayout'))
sys.path.insert(0, os.path.dirname(PLUGIN))

GRID = 0.005
# layers that give Magic's device types their context (NP / PP / wells)
CONTEXT = ['NPI', 'PPI', 'NW1I']


def snap(v):
    return round(round(v / GRID) * GRID, 3)


# ------------------------------------------------------------------------------------------
# rule analysis
# ------------------------------------------------------------------------------------------

def rule_info(tr):
    """rule -> (primary layer names of the whole expression tree, distances in um)"""
    import svrf_parse as P
    out = {}
    for s in tr.stmts:
        if s[0] != 'rule':
            continue
        local, outs = {}, []
        for st in s[3]:
            if st[0] == 'assign':
                local[st[1].upper()] = st[2]
            elif st[0] == 'out':
                outs.append(st[1])
        prims, dist, seen = set(), set(), set()

        def num(v):
            if isinstance(v, (int, float)) and 0 < v < 50:
                dist.add(float(v))

        def walk(n, loc, depth=0):
            if not isinstance(n, P.Node) or depth > 300:
                return
            if n.op == 'name':
                k = n.kw['name'].upper()
                if k in loc and ('L', k) not in seen:
                    seen.add(('L', k))
                    walk(loc[k], loc, depth + 1)
                elif k in tr.prim_gds:
                    prims.add(k)
                elif k in tr.defs and ('D', k) not in seen:
                    seen.add(('D', k))
                    walk(tr.defs[k], {}, depth + 1)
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
                num(abs(n.kw.get('d')) if isinstance(n.kw.get('d'), (int, float)) else None)
            for g in n.kw.get('goods') or []:
                for v, _ in g:
                    num(v)
            for a in n.args:
                walk(a, loc, depth + 1)
        for o in outs:
            walk(o, local)
        out[s[1]] = (prims, sorted(dist))
    return out


# ------------------------------------------------------------------------------------------
# layout generation
# ------------------------------------------------------------------------------------------

def gen_window(rng, prims, dists, waiver_prims):
    """list of (layer name, x1, y1, x2, y2) in um, window origin at 0, and the window size"""
    d = [x for x in dists if x >= GRID] or [0.1]
    dmax = max(d)
    W = snap(min(max(2.0, 5 * dmax + 1.0), 16.0))
    cand = set()
    for x in d:
        for v in (x - GRID, x, x + GRID, 2 * x, 3 * x):
            if 0 < v <= 20.0:
                cand.add(snap(v))
    cand = sorted(cand)
    gaps = [0.0] + cand
    layers = sorted(p for p in prims if p not in waiver_prims) or sorted(prims)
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
                g = rng.choice(gaps)
                side = rng.randrange(4)
                if side == 0:
                    x, y = px2 + g, snap(rng.uniform(py1 - h, py2))
                elif side == 1:
                    x, y = px1 - g - w, snap(rng.uniform(py1 - h, py2))
                elif side == 2:
                    x, y = snap(rng.uniform(px1 - w, px2)), py2 + g
                else:
                    x, y = snap(rng.uniform(px1 - w, px2)), py1 - g - h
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
        return gen_window(rng, prims, dists, waiver_prims)
    # implant / well context (Magic derives its device types from them)
    x1 = min(r[1] for r in rects) - 1.0
    y1 = min(r[2] for r in rects) - 1.0
    x2 = max(r[3] for r in rects) + 1.0
    y2 = max(r[4] for r in rects) + 1.0
    if not (set(CONTEXT) & prims) or rng.random() < 0.5:
        xm = snap(rng.uniform(x1, x2))
        kind = rng.randrange(4)
        if kind == 0:
            rects.append(('NPI', x1, y1, x2, y2))
        elif kind == 1:
            rects += [('NW1I', x1, y1, x2, y2), ('PPI', x1, y1, x2, y2)]
        elif kind == 2:
            rects += [('NPI', x1, y1, xm, y2), ('NW1I', xm, y1, x2, y2), ('PPI', xm, y1, x2, y2)]
        else:
            rects += [('PPI', x1, y1, xm, y2), ('NPI', xm, y1, x2, y2)]
    if waiver_prims & prims and rng.random() < 0.1:
        rects.append((sorted(waiver_prims & prims)[0], x1, y1, snap((x1 + x2) / 2), y2))
    # window from (0, 0)
    mx = min(r[1] for r in rects)
    my = min(r[2] for r in rects)
    rects = [(r[0], snap(r[1] - mx), snap(r[2] - my), snap(r[3] - mx), snap(r[4] - my)) for r in rects]
    return rects, max(max(r[3] for r in rects), max(r[4] for r in rects))


def build(out, rules, info, prim_gds, waiver_prims, samples, seed, replay=None):
    import klayout.db as db
    rng = random.Random(seed)
    wins = []                       # (rule, rects)
    if replay:
        # the windows of an earlier run (same rectangles), of the selected rules
        for w in json.load(open(os.path.join(replay, 'windows.json')))['windows']:
            if w['rule'] in rules:
                rects = [tuple(r) for r in w['rects']]
                wins.append((w['rule'], rects, max(max(r[3] for r in rects), max(r[4] for r in rects))))
    else:
        for r in rules:
            prims, dists = info[r]
            for _ in range(samples):
                rects, size = gen_window(rng, prims, dists, waiver_prims)
                wins.append((r, rects, size))
    dmax = max([max(info[r][1] or [0]) for r in rules] + [0])
    gap = min(max(20.0, 3 * dmax), 40.0)
    pitch = snap(max(w[2] for w in wins) + gap + 2.0)
    ncol = int(math.ceil(math.sqrt(len(wins))))
    ly = db.Layout()
    ly.dbu = 0.001
    top = ly.create_cell('TOP')
    lidx = {}
    meta = []
    for i, (r, rects, size) in enumerate(wins):
        ox, oy = (i % ncol) * pitch, (i // ncol) * pitch
        for lay, x1, y1, x2, y2 in rects:
            for l, d in prim_gds[lay]:
                if (l, d) not in lidx:
                    lidx[(l, d)] = ly.layer(l, d)
                top.shapes(lidx[(l, d)]).insert(db.Box(int(round((ox + x1) * 1000)), int(round((oy + y1) * 1000)),
                                                       int(round((ox + x2) * 1000)), int(round((oy + y2) * 1000))))
        meta.append({'rule': r, 'x': ox, 'y': oy, 'rects': rects})
    gds = os.path.join(out, 'test.gds')
    ly.write(gds)
    json.dump({'pitch': pitch, 'gap': gap, 'ncol': ncol, 'windows': meta}, open(os.path.join(out, 'windows.json'), 'w'))
    return gds


# ------------------------------------------------------------------------------------------
# runs
# ------------------------------------------------------------------------------------------

def run_klayout(gds, out, rules):
    rep = os.path.join(out, 'kl.lyrdb')
    sel = '^(%s)$' % '|'.join(re.escape(r) for r in rules)
    cmd = ['klayout', '-b', '-r', DECK, '-rd', 'input=' + gds, '-rd', 'report=' + rep, '-rd', 'flat=1',
           '-rd', 'select=' + sel, '-rd', 'topcell=TOP']
    with open(os.path.join(out, 'kl.log'), 'w') as lf:
        subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, check=True)
    return rep


def run_magic(gds, out, styles):
    from librelane_plugin_ics55.magic_gds import convert
    mg = os.path.join(out, 'test_magic.gds')
    convert(gds, mg)
    raw = os.path.join(out, 'magic.raw')
    tcl = os.path.join(out, 'magic.tcl')
    with open(tcl, 'w') as f:
        f.write('tech load %s\ngds read %s\nsource %s\nics55_drc_all TOP {%s} %s\nquit -noprompt\n' % (
            TECH, mg, os.path.join(PLUGIN, 'scripts', 'ics55_drc_all.tcl'),
            ' '.join('{%s}' % s for s in styles), raw))
    with open(os.path.join(out, 'magic.log'), 'w') as lf:
        subprocess.run(['magic', '-dnull', '-noconsole', '-norcfile', tcl], stdout=lf,
                       stderr=subprocess.STDOUT, cwd=out, check=True)
    return raw


# ------------------------------------------------------------------------------------------
# comparison
# ------------------------------------------------------------------------------------------

def win_of(x, y, pitch, ncol, n):
    c, r = int(math.floor(x / pitch + 0.0)), int(math.floor(y / pitch))
    i = r * ncol + c
    return i if 0 <= c < ncol and 0 <= i < n else None


def compare(out, rules, status):
    import klayout_run as K
    from librelane_plugin_ics55.magic_drc import apply_waivers, read_raw, rule_of
    W = json.load(open(os.path.join(out, 'windows.json')))
    pitch, ncol, n = W['pitch'], W['ncol'], len(W['windows'])
    # window i covers [origin, origin + pitch - gap]: markers up to half a gap outside count
    off = W.get('gap', 20.0) / 2

    def wi(x, y):
        return win_of(x + off, y + off, pitch, ncol, n)
    kl = collections.defaultdict(set)
    for rule, geos in K.parse_lyrdb(os.path.join(out, 'kl.lyrdb')).items():
        for g in geos:
            if g[0] == 'p':
                xs = [p[0] for p in g[1]]
                ys = [p[1] for p in g[1]]
            elif g[0] == 'ep':
                xs = [e[k] for e in g[1] for k in (0, 2)]
                ys = [e[k] for e in g[1] for k in (1, 3)]
            else:
                xs, ys = [g[1][0][0], g[1][0][2]], [g[1][0][1], g[1][0][3]]
            w = wi((min(xs) + max(xs)) / 2000.0, (min(ys) + max(ys)) / 2000.0)
            if w is not None:
                kl[rule].add(w)
    markers, _ = apply_waivers(read_raw(os.path.join(out, 'magic.raw')), WAIVERS, os.path.join(out, 'test.gds'))
    mg = collections.defaultdict(set)
    for st, why, (x1, y1, x2, y2) in markers:
        w = wi((x1 + x2) / 2, (y1 + y2) / 2)
        if w is not None:
            mg[rule_of(why)].add(w)
    res = {}
    for r in rules:
        k, m = kl.get(r, set()), mg.get(r, set())
        both, ko, mo = k & m, k - m, m - k
        if not k and not m:
            verdict = 'untested'
        elif not ko and not mo:
            verdict = 'agree'
        else:
            verdict = 'differs'
        res[r] = {'status': status.get(r, '?'), 'verdict': verdict, 'both': len(both),
                  'klayout_only': len(ko), 'magic_only': len(mo), 'clean_both': n - len(k | m),
                  'klayout_only_windows': sorted(ko)[:20], 'magic_only_windows': sorted(mo)[:20],
                  'generated_for': collections.Counter(W['windows'][i]['rule'] for i in ko | mo).most_common(3)}
    other = sorted(set(mg) - set(rules))
    json.dump({'rules': res, 'magic_rules_not_tested': other, 'windows': n},
              open(os.path.join(out, 'result.json'), 'w'), indent=1, sort_keys=True)
    return res


def table(out):
    d = json.load(open(os.path.join(out, 'result.json')))
    res = d['rules']
    print('%-24s %-8s %-9s %6s %6s %6s %7s' % ('rule', 'status', 'verdict', 'both', 'kl', 'magic', 'clean'))
    for r in sorted(res):
        x = res[r]
        print('%-24s %-8s %-9s %6d %6d %6d %7d' % (r, x['status'], x['verdict'], x['both'],
                                                     x['klayout_only'], x['magic_only'], x['clean_both']))
    c = collections.Counter((x['status'], x['verdict']) for x in res.values())
    print('\nwindows: %d' % d['windows'])
    for k, v in sorted(c.items()):
        print('  %-8s %-9s %4d' % (k[0], k[1], v))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', required=True)
    ap.add_argument('--rules', default='.')
    ap.add_argument('--samples', type=int, default=16)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--reuse', action='store_true', help='reuse test.gds / kl.lyrdb / magic.raw')
    ap.add_argument('--replay', metavar='DIR', help='the windows of an earlier run (of --rules)')
    ap.add_argument('--report', action='store_true')
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    if a.report:
        table(out)
        return
    import gen_magic_tech as G
    import svrf2magic_drc as S
    tr = S.translate(*G.gds_type_map())
    status = {n: s for n, s, _ in tr.report}
    rules = [n for n, s, _ in tr.report if s in ('ok', 'partial') and re.search(a.rules, n)]
    info = rule_info(tr)
    rules = [r for r in rules if info.get(r, (set(),))[0]]
    styles = json.load(open(WAIVERS))['styles']
    gds = os.path.join(out, 'test.gds')
    if not (a.reuse and os.path.exists(gds)):
        gds = build(out, rules, info, tr.prim_gds, tr.waiver_prims, a.samples, a.seed, a.replay)
        print('windows: %d rules: %d' % (len(json.load(open(os.path.join(out, 'windows.json')))['windows']),
                                         len(rules)), flush=True)
    if not (a.reuse and os.path.exists(os.path.join(out, 'magic.raw'))):
        run_magic(gds, out, styles)
        print('magic done', flush=True)
    if not (a.reuse and os.path.exists(os.path.join(out, 'kl.lyrdb'))):
        run_klayout(gds, out, rules)
        print('klayout done', flush=True)
    compare(out, rules, status)
    table(out)


if __name__ == '__main__':
    main()
