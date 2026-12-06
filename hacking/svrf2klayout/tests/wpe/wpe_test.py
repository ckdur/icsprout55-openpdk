#!/usr/bin/env python3
"""MOS WPE / LOD properties (SA SB SCA SCB SCC) of the KLayout LVS deck against Calibre.

  wpe_test.py [--deck ics55.lvs]        KLayout (RC_EXTRACT=TRUE, flat) per top cell of
                                        wpe_test.gds, compared with calibre_wpe.json
  wpe_test.py --calibre                 first rerun Calibre (". 616cad", the expanded runset with
                                        #DEFINE RC_EXTRACT TRUE, -spice) and rewrite calibre_wpe.json

The runset computes these properties only with RC_EXTRACT TRUE (DMACRO MOS_PRO; the LVS mode
uses MOS_LVS = W / L only). Devices are compared as sorted lists per cell (Calibre's -spice
netlist and the deck's target netlist are both unreduced there), SA / SB as an unordered pair
(the side order follows Calibre's hierarchical cell orientation: U4's turned placement has
them swapped), relative tolerance 1e-5. Exit 1 on any difference.
mk_wpe_test.py (container) rebuilds wpe_test.gds.
"""
import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
S2K = os.path.abspath(os.path.join(HERE, '..', '..'))
REPO = os.path.abspath(os.path.join(S2K, '..', '..'))
sys.path.insert(0, S2K)
import klayout_run as K  # noqa: E402

GDS = os.path.join(HERE, 'wpe_test.gds')
GOLD = os.path.join(HERE, 'calibre_wpe.json')
WORK = os.path.join(HERE, 'work')
CELLS = ['T1', 'T2', 'T3', 'T4', 'U1', 'U2', 'U3', 'U4']
KEYS = ('W', 'L', 'SA', 'SB', 'SCA', 'SCB', 'SCC')
UNIT = {'U': 1e-6, 'N': 1e-9, 'P': 1e-12, 'F': 1e-15}


def parse_spice(fn):
    txt = open(fn).read().replace('\n+', ' ')
    out = []
    for line in txt.split('\n'):
        if not line.startswith('M'):
            continue
        d = {}
        for k, v, u in re.findall(r'(\w+)=([-+0-9.eE]+)([A-Za-z]?)\b', line):
            d[k.upper()] = float(v) * UNIT.get(u.upper(), 1.0)
        t = [d.get(k, 0.0) for k in KEYS]
        if t[2] > t[3]:
            t[2], t[3] = t[3], t[2]
        out.append(t)
    return sorted(out)


def run_calibre():
    svrf = open(os.path.join(S2K, 'ICsprout_CalLVS_expanded.svrf'), encoding='latin-1').read()
    svrf = re.sub(r'^#DEFINE RC_EXTRACT FALSE', '#DEFINE RC_EXTRACT TRUE', svrf, flags=re.M)
    res = {}
    for c in CELLS:
        w = os.path.join(WORK, 'cal_' + c)
        os.makedirs(w, exist_ok=True)
        t = re.sub(r'^LAYOUT PATH .*$', 'LAYOUT PATH "%s"' % GDS, svrf, flags=re.M)
        t = re.sub(r'^LAYOUT PRIMARY .*$', 'LAYOUT PRIMARY "%s"' % c, t, flags=re.M)
        open(os.path.join(w, 'rules.svrf'), 'w', encoding='latin-1').write(t)
        subprocess.run('. /usr/local/bin/616cad >/dev/null 2>&1; calibre -spice %s.sp rules.svrf > calibre.log 2>&1' % c,
                       shell=True, cwd=w, executable='/bin/bash', timeout=1200)
        res[c] = parse_spice(os.path.join(w, c + '.sp'))
    json.dump(res, open(GOLD, 'w'), indent=1)
    print('wrote %s' % GOLD)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--deck', default=os.path.join(REPO, 'icsprout55', 'libs.tech', 'klayout', 'tech', 'ics55.lvs'))
    ap.add_argument('--calibre', action='store_true')
    a = ap.parse_args()
    os.makedirs(WORK, exist_ok=True)
    if a.calibre:
        run_calibre()
    gold = json.load(open(GOLD))
    nd = nbad = 0
    for c in CELLS:
        sp = os.path.join(WORK, c + '.ext.sp')
        if os.path.exists(sp):
            os.remove(sp)
        rc, log = K.run_klayout(os.path.abspath(a.deck), {'input': GDS, 'topcell': c, 'RC_EXTRACT': 'TRUE',
                                                          'no_compare': '1', 'target_netlist': sp}, cwd=WORK)
        kl = parse_spice(sp) if os.path.exists(sp) else []
        g = gold[c]
        bad = len(kl) != len(g)
        for x, y in zip(g, kl):
            nd += 1
            ok = all(abs(p - q) <= 1e-5 * max(abs(p), abs(q)) for p, q in zip(x, y))
            bad |= not ok
            print('%s %-3s cal %s' % ('ok ' if ok else 'BAD', c, ' '.join('%s=%.6g' % kv for kv in zip(KEYS, x))))
            if not ok:
                print('        kl  %s' % ' '.join('%s=%.6g' % kv for kv in zip(KEYS, y)))
        if len(kl) != len(g):
            print('BAD %s: %d Calibre devices, %d KLayout devices' % (c, len(g), len(kl)))
        nbad += bad
    print('%d devices, %d cells differ' % (nd, nbad))
    sys.exit(1 if nbad else 0)


if __name__ == '__main__':
    main()
