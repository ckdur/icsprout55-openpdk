#!/usr/bin/env python3
"""Minimal patterns where Calibre and the generated KLayout DRC deck still differ.

  patterns.py gds                      patterns.json -> patterns.gds (one cell per pattern, placed in TOP)
  patterns.py klayout [--drc DECK]     KLayout deck (flat, only the pattern rules) -> work/kl.lyrdb
  patterns.py calibre                  Calibre (expanded runset, DRC SELECT CHECK) -> work/cal/out.db
  patterns.py table                    markers of the pattern's rule per cell, both tools

Each cell is named after its rule (RULE_2 for a second pattern of the same rule) and holds the
shapes of one shape-removal minimised fuzz window (fuzz_drc.py, seed 11). The table counts the
markers of the cell's rule inside the cell's placement and says whether the two marker sets match
(same count, every marker overlapping one of the other tool, compare.match with 5 dbu).
KLayout runs through klayout_run.py (docker image or KLAYOUT_BIN), Calibre through calibre_run.py
(". 616cad").
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
S2K = os.path.abspath(os.path.join(HERE, '..', '..'))
ROOT = os.path.abspath(os.path.join(S2K, '..', '..'))
sys.path.insert(0, S2K)
import calibre_run as C  # noqa: E402
import klayout_run as K  # noqa: E402
import compare as M  # noqa: E402

SPEC = os.path.join(HERE, 'patterns.json')
GDS = os.path.join(HERE, 'patterns.gds')
WORK = os.path.join(HERE, 'work')
SVRF = os.path.join(S2K, 'ICsprout_CalDRC_expanded.svrf')
DECK = os.path.join(ROOT, 'icsprout55', 'libs.tech', 'klayout', 'tech', 'ics55.drc')
GAP = 20.0


def load():
    d = json.load(open(SPEC))
    cells = d['cells']
    ext = 0.0
    for c in cells:
        for s in c['shapes']:
            pts = [s['box'][:2], s['box'][2:]] if 'box' in s else s['poly']
            ext = max([ext] + [max(abs(x), abs(y)) for x, y in pts])
    pitch = math.ceil(ext + GAP)
    ncol = int(math.ceil(math.sqrt(len(cells))))
    for i, c in enumerate(cells):
        c['org'] = ((i % ncol) * pitch, (i // ncol) * pitch)
        c['pitch'] = pitch
    return cells


def rules(cells):
    return sorted(set(c['rule'] for c in cells))


def make_gds(cells):
    spec = {'top': 'TOP', 'dbu': 0.001, 'cells': {'TOP': {'shapes': [], 'insts': []}}}
    for c in cells:
        sh = []
        for s in c['shapes']:
            l, dt = s['gds']
            if 'box' in s:
                sh.append([l, dt, 'box'] + list(s['box']))
            else:
                sh.append([l, dt, [list(p) for p in s['poly']]])
        spec['cells'][c['cell']] = {'shapes': sh}
        spec['cells']['TOP']['insts'].append([c['cell'], c['org'][0], c['org'][1]])
    os.makedirs(WORK, exist_ok=True)
    sp = os.path.join(WORK, 'spec.json')
    json.dump(spec, open(sp, 'w'))
    K.run_klayout(os.path.join(S2K, 'mkgds.py'), {'spec': sp, 'out': GDS}, cwd=WORK)
    if not os.path.exists(GDS):
        raise SystemExit('mkgds failed')
    print('wrote %s (%d cells)' % (GDS, len(cells)))


def run_klayout(cells, deck):
    os.makedirs(WORK, exist_ok=True)
    rd = {'input': GDS, 'topcell': 'TOP', 'report': os.path.join(WORK, 'kl.lyrdb'), 'flat': '1', 'jobs': '1',
          'select': '^(' + '|'.join(rules(cells)) + ')$'}
    rc, log = K.run_klayout(deck, rd, cwd=WORK)
    open(os.path.join(WORK, 'kl.log'), 'w').write(log)
    print('klayout: %s' % os.path.join(WORK, 'kl.lyrdb'))


def run_calibre(cells):
    db = os.path.join(WORK, 'cal', 'out.db')
    txt = M.calibre_deck(open(SVRF, encoding='latin-1').read(), GDS, 'TOP', db, select=' '.join(rules(cells)))
    C.run_calibre(txt, GDS, 'TOP', workdir=os.path.join(WORK, 'cal'), header=False)
    print('calibre: %s' % db)


def table(cells):
    cal = C.parse_ascii_db(os.path.join(WORK, 'cal', 'out.db'))[1] if os.path.exists(os.path.join(WORK, 'cal', 'out.db')) else {}
    kl = K.parse_lyrdb(os.path.join(WORK, 'kl.lyrdb')) if os.path.exists(os.path.join(WORK, 'kl.lyrdb')) else {}
    print('%-22s %-18s %5s %5s  %s' % ('cell', 'rule', 'cal', 'kl', 'status'))
    nd = 0
    for c in cells:
        ox, oy = c['org']

        def inside(b):
            x, y = (b[0] + b[2]) / 2000.0 - ox, (b[1] + b[3]) / 2000.0 - oy
            h = GAP / 2
            return -h <= x < c['pitch'] - h and -h <= y < c['pitch'] - h
        cm = [b for b in M.cal_markers(cal.get(c['rule'], [])) if inside(b)]
        km = [b for b in M.kl_markers(kl.get(c['rule'], [])) if inside(b)]
        same = len(cm) == len(km) and M.match(cm, km, 5)[0] == len(cm) and M.match(km, cm, 5)[0] == len(km)
        if not same:
            nd += 1
        st = 'same' if same else ('one tool only' if (not cm) != (not km) else 'differs')
        print('%-22s %-18s %5d %5d  %s' % (c['cell'], c['rule'], len(cm), len(km), st))
    print('%d patterns, %d differ' % (len(cells), nd))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', choices=['gds', 'klayout', 'calibre', 'table'])
    ap.add_argument('--drc', default=DECK)
    a = ap.parse_args()
    cells = load()
    if a.what == 'gds':
        make_gds(cells)
    elif a.what == 'klayout':
        run_klayout(cells, os.path.abspath(a.drc))
    elif a.what == 'calibre':
        run_calibre(cells)
    else:
        table(cells)


if __name__ == '__main__':
    main()
