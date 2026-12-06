#!/usr/bin/env python3
"""
chip_rules_test.py [--work DIR]

Test of the KLayout-only chip-level rules of chip_rules.rb (svrf2klayout.py --extra), on
chip_rules.svrf / chip_rules.json (die 200 x 200 um). Calibre cannot run these rules (they are
not in its deck): the expected marker counts below are the reference.

  SR_CORNER_1   DRM 3.3.46.4: no layout in the 35 um corner triangles when the fab adds the ring
                (no SRINGBLK 354;13 / 354;12). CONTENT: M1 at (10, 10) from the lower left and the
                upper right corner and PO at (5, 5) from the upper left one are flagged; M1 at
                (20, 20) from two corners (x + y = 40 > 35), NODRC in a triangle and a central box
                are not.
  CHIPEDGE_R_1  CHIPEDGE-R.1: CHIPBLK = seal ring window (SRINGBLK with its holes)
  FRAME_R_1     register frame 183;4: one rectangle equal to the die (CHIPEDGE)

The die is the CHIPBLK of the top cell only: LIB (cells with CHIPBLK as their boundary, like the
vendor library GDS) gives nothing.

chip_level on: as listed; off: nothing; auto: only the tops with a SRINGBLK marker (SR_CORNER_1
therefore needs chip_level=on: a fab-ring chip has no marker). Some tops also run with jobs=2,
and -rd CHIPEDGE_CHECK=NO removes CHIPEDGE_R_1 (like CHIPEDGE_EN_*).
"""
import argparse
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, TOOLS)
import klayout_run as K  # noqa: E402
import svrf2klayout as T  # noqa: E402

RULES = ('SR_CORNER_1', 'CHIPEDGE_R_1', 'FRAME_R_1', 'MET1_W_1')
# top: (expected with chip_level=on, has a SRINGBLK marker)
EXPECT = {
    'CORNER_FAB': ((3, 0, 0, 0), False),
    'CORNER_SR': ((0, 0, 0, 0), True),
    'CORNER_DRM': ((0, 0, 0, 0), True),
    'CORNER_NOCHIP': ((0, 0, 0, 0), False),
    'EDGE_EQ': ((0, 0, 0, 0), True),
    'EDGE_GROW': ((0, 1, 1, 0), True),
    'EDGE_SHRINK': ((0, 1, 1, 0), True),
    'EDGE_MISSING': ((0, 1, 1, 0), True),
    'EDGE_OCT': ((0, 4, 0, 0), True),
    'EDGE_DRM_SHRINK': ((0, 1, 1, 0), True),
    'FRAME_EQ': ((0, 0, 0, 0), False),
    'FRAME_MISSING': ((0, 0, 1, 0), False),
    'FRAME_GROW': ((0, 0, 1, 0), False),
    'FRAME_TWO': ((0, 0, 2, 0), False),
    'FRAME_L': ((0, 0, 1, 0), False),
    'FRAME_NOCHIP': ((0, 0, 1, 0), False),
    'FRAME_NONE': ((0, 0, 0, 0), False),
    'LIB': ((0, 0, 0, 0), False),
}
JOBS2 = ('CORNER_FAB', 'EDGE_GROW', 'FRAME_TWO')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work')
    a = ap.parse_args()
    work = os.path.abspath(a.work or tempfile.mkdtemp(prefix='chip_rules_'))
    os.makedirs(work, exist_ok=True)
    gds = os.path.join(work, 'chip_rules.gds')
    rc, log = K.run_klayout(os.path.join(TOOLS, 'mkgds.py'),
                            {'spec': os.path.join(HERE, 'chip_rules.json'), 'out': gds}, cwd=work)
    if rc or not os.path.exists(gds):
        sys.exit('mkgds failed:\n' + log)
    deck = os.path.join(work, 'deck.drc')
    T.generate(os.path.join(HERE, 'chip_rules.svrf'), deck, name='MICRO',
               extra=[os.path.join(TOOLS, 'chip_rules.rb')])
    cases = []
    for top, (exp, ring) in EXPECT.items():
        cases.append((top, 'on', '1', {}, exp))
        cases.append((top, 'off', '1', {}, (0, 0, 0, exp[3])))
        cases.append((top, 'auto', '1', {}, exp if ring else (0, 0, 0, exp[3])))
        if top in JOBS2:
            cases.append((top, 'on', '2', {}, exp))
    exp = EXPECT['EDGE_GROW'][0]
    cases.append(('EDGE_GROW', 'on', '1', {'CHIPEDGE_CHECK': 'NO'}, (exp[0], 0, exp[2], exp[3])))
    bad = 0
    for top, mode, jobs, extra, exp in cases:
        tag = '%s_%s_j%s%s' % (top, mode, jobs, ''.join('_%s%s' % kv for kv in extra.items()))
        rep = os.path.join(work, tag + '.lyrdb')
        rd = {'input': gds, 'topcell': top, 'report': rep, 'flat': '1', 'strict': '1',
              'chip_level': mode, 'jobs': jobs}
        rd.update(extra)
        rc, log = K.run_klayout(deck, rd, cwd=work)
        got = tuple(len(K.parse_lyrdb(rep).get(r, [])) if os.path.exists(rep) else -1 for r in RULES)
        ok = rc == 0 and got == exp
        bad += not ok
        print('%-16s chip_level=%-4s jobs=%s %-22s %s %s' % (top, mode, jobs, ' '.join('%s=%s' % kv for kv in extra.items()),
                                                           dict(zip(RULES, got)), 'OK' if ok else 'FAIL (expected %s)' % (exp,)))
        if not ok and rc:
            print(log[-3000:])
    print('%s (%s)' % ('PASS' if not bad else 'FAIL: %d' % bad, work))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
