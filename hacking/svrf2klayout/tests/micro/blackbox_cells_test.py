#!/usr/bin/env python3
"""
blackbox_cells_test.py [--work DIR]

Test of the DRC deck option -rd blackbox_cells="RE ..." (svrf_runtime.rb sv_blackbox_*) on
blackbox_cells.svrf / blackbox_cells.json, a 300 um die:

  IOCELL (100 x 100, three placements: two in TOP, one through the plain cell WRAP) holds an M2
  space violation, a CT without PO (CT_EN_1, like the vendor IO GDS), the cell SUBV (M2 width
  violation; SUBV is also placed once in TOP) and the nested cell IOCORNER (another M2 space
  violation). TOP has one M2 space violation of its own and PO stripes (18 %) right of x = 100
  (no PO over the IO cells).

  M2_S_1 / M2_W_1 / CT_EN_1  plain rules: only the chip level markers stay with the black boxes
  PO_D_1_min  whole chip: 12 % over the extent (marker), 18 % without the black-box area (none)
  PO_D_2_min  window: only the windows over the IO cells fail (skipped with the black boxes)
  PO_D_2_max  window: the core windows (18 %) fail in every case (not skipped)

No Calibre comparison: blackbox_cells is a KLayout deck option (unset = the Calibre result,
checked byte for byte against the deck without the option with --compare-old).
"""
import argparse
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, TOOLS)
import klayout_run as K  # noqa: E402
import svrf2klayout as T  # noqa: E402

RULES = ('M2_S_1', 'M2_W_1', 'CT_EN_1', 'PO_D_1_min', 'PO_D_2_min', 'PO_D_2_max')
NONE = (7, 4, 3, 1, 1, 1)
IO = (1, 1, 0, 0, 0, 1)
# (name, blackbox_cells, flat, jobs, expected counts, expected log text)
CASES = [
    ('unset', None, '1', '1', NONE, None),
    ('empty', '', '1', '1', NONE, None),
    ('io', 'IO.*', '1', '1', IO, '3 instance(s) black-boxed (geometry removed from every rule input, density '
     'windows over them not checked): IOCELL x3; only inside other black boxes: IOCORNER'),
    ('io_case', 'iocell', '1', '1', IO, ': IOCELL x3\n'),
    ('io_list', 'NOPE IOCELL', '1', '1', IO, 'IOCELL x3'),
    # every window over x < 150 overlaps one of the three IOCORNER boxes: PO_D_2_min skipped
    ('corner', 'IOCORNER', '1', '1', (4, 4, 3, 1, 0, 1), ': IOCORNER x3\n'),
    ('io_jobs2', 'IO.*', '1', '2', IO, None),
    ('io_deep', 'IO.*', '0', '1', IO, '3 instance(s) black-boxed'),
    ('top', 'TOP', '1', '1', NONE, 'the top cell TOP matches, it is never black-boxed'),
    ('nomatch', 'NOPE', '1', '1', NONE, 'no cell below TOP matches'),
]


def run(deck, gds, work, name, bb, flat, jobs):
    rep = os.path.join(work, name + '.lyrdb')
    rd = {'input': gds, 'topcell': 'TOP', 'report': rep, 'flat': flat, 'strict': '1', 'jobs': jobs}
    if bb is not None:
        rd['blackbox_cells'] = bb
    rc, log = K.run_klayout(deck, rd, cwd=work)
    got = tuple(len(K.parse_lyrdb(rep).get(r, [])) if os.path.exists(rep) else -1 for r in RULES)
    return rc, log, got, rep


def strip_generator(path):
    # the report names the deck file it was made by
    return b''.join(l for l in open(path, 'rb') if b'<generator>' not in l)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work')
    ap.add_argument('--compare-old', metavar='REV',
                    help='also generate the deck with svrf_runtime.rb / svrf2klayout.py of git REV and '
                         'compare its report with the unset case byte for byte')
    a = ap.parse_args()
    work = os.path.abspath(a.work or tempfile.mkdtemp(prefix='blackbox_cells_'))
    os.makedirs(work, exist_ok=True)
    svrf = os.path.join(HERE, 'blackbox_cells.svrf')
    gds = os.path.join(work, 'blackbox_cells.gds')
    rc, log = K.run_klayout(os.path.join(TOOLS, 'mkgds.py'),
                            {'spec': os.path.join(HERE, 'blackbox_cells.json'), 'out': gds}, cwd=work)
    if rc or not os.path.exists(gds):
        sys.exit('mkgds failed:\n' + log)
    deck = os.path.join(work, 'deck.drc')
    T.generate(svrf, deck, name='MICRO')
    bad = 0
    reports = {}
    for name, bb, flat, jobs, exp, txt in CASES:
        rc, log, got, rep = run(deck, gds, work, name, bb, flat, jobs)
        reports[name] = rep
        ok = rc == 0 and got == exp and (txt is None or txt in log)
        bad += not ok
        print('%-9s blackbox_cells=%-14r flat=%s jobs=%s %s %s' % (
            name, bb, flat, jobs, dict(zip(RULES, got)),
            'OK' if ok else 'FAIL (expected %s%s)' % (exp, ', log "%s"' % txt if txt else '')))
        if not ok:
            print(log[-3000:])
    # deep mode without the option: the markers of the black boxes are there (per cell)
    rc, log, got, rep = run(deck, gds, work, 'unset_deep', None, '0', '1')
    ok = rc == 0 and all(g >= 1 for g in got[:3])
    bad += not ok
    print('unset_deep %s %s' % (dict(zip(RULES, got)), 'OK' if ok else 'FAIL'))
    rc, log = K.run_klayout(deck, {'input': gds, 'topcell': 'TOP', 'report': os.path.join(work, 'bogus.lyrdb'),
                                   'flat': '1', 'blackbox_cells': 'IO('}, cwd=work)
    ok = rc != 0 and 'blackbox_cells: invalid regular expression' in log
    bad += not ok
    print('bogus     blackbox_cells=IO( %s' % ('OK (rejected)' if ok else 'FAIL (not rejected)'))
    # unset / empty: the same report as without the option
    same = open(reports['unset'], 'rb').read() == open(reports['empty'], 'rb').read()
    bad += not same
    print('unset == empty (byte identical report): %s' % ('OK' if same else 'FAIL'))
    if a.compare_old:
        old = os.path.join(work, 'old')
        os.makedirs(old, exist_ok=True)
        for f in ('svrf_runtime.rb', 'svrf2klayout.py'):
            txt = subprocess.run(['git', 'show', '%s:./%s' % (a.compare_old, f)], cwd=TOOLS,
                                 capture_output=True, check=True).stdout
            open(os.path.join(old, f), 'wb').write(txt)
        odeck = os.path.join(work, 'deck_old.drc')
        subprocess.run([sys.executable, '-c', 'import sys; sys.path.insert(0, %r); sys.path.insert(1, %r); '
                        'import svrf2klayout as T; T.generate(%r, %r, name="MICRO")' % (old, TOOLS, svrf, odeck)],
                       check=True)
        rc, log, got, rep = run(odeck, gds, work, 'old', None, '1', '1')
        same = rc == 0 and strip_generator(rep) == strip_generator(reports['unset'])
        bad += not same
        print('deck of %s == unset (byte identical report but the deck name): %s %s' % (a.compare_old, 'OK' if same else 'FAIL',
                                                                      dict(zip(RULES, got))))
    print('%s (%s)' % ('PASS' if not bad else 'FAIL: %d' % bad, work))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
