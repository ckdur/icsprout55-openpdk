#!/usr/bin/env python3
"""Magic DRC (every style, exemptions applied, as ICS55.MagicDRC) of a GDS, rule by rule
against KLayout on the translated rules.

Usage (repo root, inside the asic-all container):
  python3 hacking/magic/testing/drc_gds.py <gds> --out DIR [--top CELL] [--flatglob PAT ...]
         [--reuse] [--no-klayout]

Markers are merged per rule; a Magic marker "matches" when it overlaps (1 um halo) a KLayout
marker of the same rule. Output: DIR/compare.json and a table (rules firing in either tool).
"""

import argparse
import collections
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drc_diff as D  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('gds')
    ap.add_argument('--out', required=True)
    ap.add_argument('--top')
    ap.add_argument('--flatglob', action='append', default=[])
    ap.add_argument('--reuse', action='store_true')
    ap.add_argument('--no-klayout', action='store_true')
    a = ap.parse_args()
    import klayout.db as db
    import klayout_run as K
    from librelane_plugin_ics55.magic_drc import apply_waivers, read_raw, rule_of
    from librelane_plugin_ics55.magic_gds import convert
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    gds = os.path.abspath(a.gds)
    ly = db.Layout()
    ly.read(gds)
    top = a.top or ly.top_cell().name
    cov = {}
    for line in open(os.path.join(HERE, '..', 'drc_coverage.txt')):
        m = re.match(r'^(\S+)\s+(ok|partial|no|never)\b', line)
        if m:
            cov[m.group(1)] = m.group(2)
    rules = sorted(r for r, s in cov.items() if s in ('ok', 'partial'))
    raw = os.path.join(out, 'magic.raw')
    if not (a.reuse and os.path.exists(raw)):
        mg = os.path.join(out, 'magic_layers.gds')
        convert(gds, mg)
        styles = json.load(open(D.WAIVERS))['styles']
        tcl = os.path.join(out, 'magic.tcl')
        with open(tcl, 'w') as f:
            f.write('tech load %s\n%sgds read %s\nsource %s\nics55_drc_all %s {%s} %s\nquit -noprompt\n' % (
                D.TECH, ''.join('gds flatglob %s\n' % g for g in a.flatglob), mg,
                os.path.join(D.PLUGIN, 'scripts', 'ics55_drc_all.tcl'), top,
                ' '.join('{%s}' % s for s in styles), raw))
        with open(os.path.join(out, 'magic.log'), 'w') as lf:
            subprocess.run(['magic', '-dnull', '-noconsole', '-norcfile', tcl], stdout=lf,
                           stderr=subprocess.STDOUT, cwd=out, check=True)
    kept, dropped = apply_waivers(read_raw(raw), D.WAIVERS, gds, top)
    mreg = collections.defaultdict(db.Region)
    for st, why, (x1, y1, x2, y2) in kept:
        mreg[rule_of(why)].insert(db.Box(int(round(x1 * 1000)), int(round(y1 * 1000)),
                                         int(round(x2 * 1000)), int(round(y2 * 1000))))
    kreg = collections.defaultdict(db.Region)
    if not a.no_klayout:
        rep = os.path.join(out, 'kl.lyrdb')
        if not (a.reuse and os.path.exists(rep)):
            sel = '^(%s)$' % '|'.join(re.escape(r) for r in rules)
            with open(os.path.join(out, 'kl.log'), 'w') as lf:
                subprocess.run(['klayout', '-b', '-r', D.DECK, '-rd', 'input=' + gds, '-rd', 'report=' + rep,
                                '-rd', 'flat=1', '-rd', 'select=' + sel, '-rd', 'topcell=' + top],
                               stdout=lf, stderr=subprocess.STDOUT, check=True)
        for rule, geos in K.parse_lyrdb(rep).items():
            for g in geos:
                if g[0] == 'p':
                    kreg[rule].insert(db.Polygon([db.Point(x, y) for x, y in g[1]]))
                elif g[0] in ('ep', 'e'):
                    pts = [(e[0], e[1]) for e in g[1]] + [(e[2], e[3]) for e in g[1]]
                    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                    kreg[rule].insert(db.Box(min(xs), min(ys), max(xs) + 1, max(ys) + 1))
    res = {}
    for r in sorted(set(mreg) | set(kreg)):
        m, k = mreg[r].merged(), kreg[r].merged()
        mo = m.not_interacting(k.sized(1000)).count()
        ko = k.not_interacting(m.sized(1000)).count()
        res[r] = {'status': cov.get(r, '?'), 'magic': m.count(), 'klayout': k.count(),
                  'magic_unmatched': mo, 'klayout_unmatched': ko}
    json.dump({'rules': res, 'exempted': dropped}, open(os.path.join(out, 'compare.json'), 'w'), indent=1)
    print('%-24s %-8s %8s %8s %10s %10s' % ('rule', 'status', 'magic', 'klayout', 'magic_only', 'kl_only'))
    for r, x in res.items():
        print('%-24s %-8s %8d %8d %10d %10d' % (r, x['status'], x['magic'], x['klayout'],
                                                x['magic_unmatched'], x['klayout_unmatched']))
    print('exempted Magic markers: %d' % dropped)


if __name__ == '__main__':
    main()
