#!/usr/bin/env python3
"""
chip_level_test.py [--work DIR] [--calibre]

Test of the deck option -rd chip_level=on|off|auto (svrf2klayout.py CHIP_LEVEL_RX,
svrf_runtime.rb sv_chip_level_skip) on chip_level.svrf / chip_level.json:

  CHIPEDGE_EN_1, SRCK_5_M1   chip-level rules (names match CHIP_LEVEL_RX)
  MET1_W_1                   control rule, runs in every mode

Top cells (the marker layers sit in a subcell, auto looks through the hierarchy):
  SR    seal ring marker SRINGBLK 354;13   auto = on
  NOSR  no marker                          auto = off
  DRM   only the DRM datatype 354;12       auto = on (SRCK silent: the deck reads 354;13)

Each case also runs with -rd jobs=2 (the parent leaves auto to its child processes).
--calibre: also compares the default (on) with Calibre (microtest.py, needs ". 616cad").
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

RULES = ('CHIPEDGE_EN_1', 'SRCK_5_M1', 'MET1_W_1')
EXPECT = {
    # top: {mode: (CHIPEDGE_EN_1, SRCK_5_M1, MET1_W_1)}
    'SR': {'on': (1, 1, 1), 'off': (0, 0, 1), 'auto': (1, 1, 1)},
    'NOSR': {'on': (1, 0, 1), 'off': (0, 0, 1), 'auto': (0, 0, 1)},
    'DRM': {'on': (1, 0, 1), 'off': (0, 0, 1), 'auto': (1, 0, 1)},
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work')
    ap.add_argument('--calibre', action='store_true')
    a = ap.parse_args()
    work = os.path.abspath(a.work or tempfile.mkdtemp(prefix='chip_level_'))
    os.makedirs(work, exist_ok=True)
    svrf = os.path.join(HERE, 'chip_level.svrf')
    gds = os.path.join(work, 'chip_level.gds')
    rc, log = K.run_klayout(os.path.join(TOOLS, 'mkgds.py'),
                            {'spec': os.path.join(HERE, 'chip_level.json'), 'out': gds}, cwd=work)
    if rc or not os.path.exists(gds):
        sys.exit('mkgds failed:\n' + log)
    deck = os.path.join(work, 'deck.drc')
    T.generate(svrf, deck, name='MICRO')
    bad = 0
    for top, modes in EXPECT.items():
        for mode, exp in modes.items():
            for jobs in ('1', '2'):
                rep = os.path.join(work, '%s_%s_j%s.lyrdb' % (top, mode, jobs))
                rd = {'input': gds, 'topcell': top, 'report': rep, 'flat': '1', 'strict': '1',
                      'chip_level': mode, 'jobs': jobs}
                rc, log = K.run_klayout(deck, rd, cwd=work)
                got = tuple(len(K.parse_lyrdb(rep).get(r, [])) if os.path.exists(rep) else -1 for r in RULES)
                ok = rc == 0 and got == exp
                bad += not ok
                note = [l.strip() for l in log.split('\n') if l.startswith('SVRF: chip_level')]
                print('%-5s chip_level=%-4s jobs=%s %s %s  %s' % (top, mode, jobs, dict(zip(RULES, got)),
                                                                'OK' if ok else 'FAIL (expected %s)' % (exp,),
                                                                ' | '.join(note)))
                if not ok and rc:
                    print(log[-3000:])
    rep = os.path.join(work, 'bogus.lyrdb')
    rc, log = K.run_klayout(deck, {'input': gds, 'topcell': 'SR', 'report': rep, 'flat': '1',
                                   'chip_level': 'bogus'}, cwd=work)
    ok = rc != 0 and 'chip_level must be on, off or auto' in log
    bad += not ok
    print('SR    chip_level=bogus: %s' % ('OK (rejected)' if ok else 'FAIL (not rejected)'))
    if a.calibre:
        import microtest
        for top in EXPECT:
            b, _ = microtest.run(svrf, gds, top, os.path.join(work, 'cal_' + top))
            bad += b
    print('%s (%s)' % ('PASS' if not bad else 'FAIL: %d' % bad, work))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
