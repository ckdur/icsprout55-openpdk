#!/usr/bin/env python3
"""
density_edge_test.py [--work DIR] [--calibre]

Test of the deck option -rd density_edge=skip|check (svrf_runtime.rb sv_density_edge_*) on
density_edge.svrf / density_edge.json: a 300 um die, PO only in the centre [100,200]^2 (and two
dots for the extent), seal ring marker = a 20 um band.

  PO_D_1_min  whole chip (11 %): always 1 marker
  PO_D_2_min  only the windows on the ring fail: skip 0, check 1 (merged frame)
  PO_D_2_max  the interior window [100,200]^2 (100 %) fails: 1 in both modes (not skipped)
  PO_D_3      the centre window differs from its ring neighbours only: skip 0, check 1

Tops: SR (SRINGBLK 354;13), DRM (only 354;12, also a seal ring marker for density_edge), NOSR
(no marker: skip = check). SR skip also runs with jobs=2 (the option is forwarded).
--calibre: compares the Calibre result with check (microtest.py, needs ". 616cad").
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

RULES = ('PO_D_1_min', 'PO_D_2_min', 'PO_D_2_max', 'PO_D_3')
EXPECT = {
    ('SR', 'skip', '1'): (1, 0, 1, 0), ('SR', 'skip', '2'): (1, 0, 1, 0), ('SR', 'check', '1'): (1, 1, 1, 1),
    ('DRM', 'skip', '1'): (1, 0, 1, 0), ('DRM', 'check', '1'): (1, 1, 1, 1),
    ('NOSR', 'skip', '1'): (1, 1, 1, 1), ('NOSR', 'check', '1'): (1, 1, 1, 1),
    ('SR', None, '1'): (1, 0, 1, 0),   # default = skip
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work')
    ap.add_argument('--calibre', action='store_true')
    a = ap.parse_args()
    work = os.path.abspath(a.work or tempfile.mkdtemp(prefix='density_edge_'))
    os.makedirs(work, exist_ok=True)
    svrf = os.path.join(HERE, 'density_edge.svrf')
    gds = os.path.join(work, 'density_edge.gds')
    rc, log = K.run_klayout(os.path.join(TOOLS, 'mkgds.py'),
                            {'spec': os.path.join(HERE, 'density_edge.json'), 'out': gds}, cwd=work)
    if rc or not os.path.exists(gds):
        sys.exit('mkgds failed:\n' + log)
    deck = os.path.join(work, 'deck.drc')
    T.generate(svrf, deck, name='MICRO')
    bad = 0
    for (top, mode, jobs), exp in EXPECT.items():
        rep = os.path.join(work, '%s_%s_j%s.lyrdb' % (top, mode, jobs))
        rd = {'input': gds, 'topcell': top, 'report': rep, 'flat': '1', 'strict': '1', 'jobs': jobs}
        # klayout_run sets density_edge=check unless given: the default case passes an empty value
        rd['density_edge'] = mode if mode else ''
        rc, log = K.run_klayout(deck, rd, cwd=work)
        got = tuple(len(K.parse_lyrdb(rep).get(r, [])) if os.path.exists(rep) else -1 for r in RULES)
        ok = rc == 0 and got == exp
        bad += not ok
        print('%-4s density_edge=%-7s jobs=%s %s %s' % (top, mode or '(dflt)', jobs, dict(zip(RULES, got)),
                                                     'OK' if ok else 'FAIL (expected %s)' % (exp,)))
        if not ok and rc:
            print(log[-3000:])
    rc, log = K.run_klayout(deck, {'input': gds, 'topcell': 'SR', 'report': os.path.join(work, 'bogus.lyrdb'),
                                   'flat': '1', 'density_edge': 'bogus'}, cwd=work)
    ok = rc != 0 and 'density_edge must be skip or check' in log
    bad += not ok
    print('SR   density_edge=bogus: %s' % ('OK (rejected)' if ok else 'FAIL (not rejected)'))
    if a.calibre:
        import microtest
        for top in ('SR', 'DRM', 'NOSR'):
            b, _ = microtest.run(svrf, gds, top, os.path.join(work, 'cal_' + top))
            bad += b
    print('%s (%s)' % ('PASS' if not bad else 'FAIL: %d' % bad, work))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
