#!/usr/bin/env python3
"""
vendorio_test.py IO.gds PAD.gds IO_LVS.cdl [--work DIR] [--deck-dir DIR] [--quick] [--lvs-only]

-rd blackbox_cells with the vendor ICS55 v2 IO library on the test layout of
mk_vendorio_test.py (see there for the layout and the CDL files). Runs the installed decks
(default icsprout55/libs.tech/klayout/tech, --deck-dir for others) in the asic-all container
(klayout_run.py), one KLayout process at a time:

  DRC  (ics55.drc, flat 1, chip_level off: the test layout is no chip)
    none     without the option: thousands of front-end markers inside the IO cells (CT_EN_1 ...)
    io       blackbox_cells=BB: no marker inside an IO cell; the chip level M2 space violation at
             x 300 (M2_S_1 / M2_S_2) is still reported; the only other markers are the whole-chip
             ACT_D_4_min / PO_D_1_min (the test die has no AA / PO outside the IO cells)
    io_deep  the same in deep mode (not with --quick)
  antenna (ics55_antenna.drc): none / io, both without markers (no gate in the layout); checks
             that the option runs and logs the black boxes
  LVS  (ics55.lvs; deep extraction = default, and run_mode=flat)
    none     without the option: the IO cells extract no device -> no match
    io       match
    swap     schematic with A / C of the PDBSDU swapped: no match
    open     layout without the ie wire (TOP_OPEN): no match
    extra    schematic PFILL10 without the pin POC (the layout cell has a POC text): no match
    fill     schematic PFILL10 connected wrongly (ring pins on _unconnected_* nets and VDD / VSS
             swapped, like a netlister leaves fillers): no match
  with blackbox_ignore_cells=IG as well (fillers and corners not compared):
    ign      match
    ign_fill the wrongly connected filler is ignored by design: match
    ign_swap the PDBSDU (a real pad) is still compared: no match
BB = P(ANA|CUT|DBSDU|DISDU|OSCX|VDD|VSS|FILL|CLAMP|CORNER).* (every vendor IO cell, not the bond pads),
IG = P(FILL|CORNER).*
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(os.path.dirname(TOOLS))
sys.path.insert(0, TOOLS)
import klayout_run as K  # noqa: E402

BB = 'P(ANA|CUT|DBSDU|DISDU|OSCX|VDD|VSS|FILL|CLAMP|CORNER).*'
IG = 'P(FILL|CORNER).*'
# IO cell placements of mk_vendorio_test.py (um, cell bounding boxes)
IO_BOXES = [(0, 0, 119.65, 119.65), (119.35, 0, 149.65, 119.5), (149.35, 0, 179.65, 119.5),
            (179.35, 0, 209.65, 119.5), (209.35, 0, 219.65, 119.5)]
WHOLE_CHIP = ('ACT_D_4_min', 'PO_D_1_min')


def inside_io(geo, dbu=0.001):
    pts = []
    for e in geo[1]:
        if geo[0] == 'p':
            pts.append(e)
        else:
            pts += [(e[0], e[1]), (e[2], e[3])]
    for x1, y1, x2, y2 in IO_BOXES:
        if all(x1 / dbu <= x <= x2 / dbu and y1 / dbu <= y <= y2 / dbu for x, y in pts):
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('io_gds')
    ap.add_argument('pad_gds')
    ap.add_argument('io_cdl')
    ap.add_argument('--work')
    ap.add_argument('--deck-dir', default=os.path.join(REPO, 'icsprout55/libs.tech/klayout/tech'))
    ap.add_argument('--quick', action='store_true', help='no deep mode DRC')
    ap.add_argument('--lvs-only', action='store_true')
    a = ap.parse_args()
    work = os.path.abspath(a.work or tempfile.mkdtemp(prefix='vendorio_'))
    os.makedirs(work, exist_ok=True)
    os.environ.setdefault('KLAYOUT_MEMORY', '16g')
    gds = os.path.join(work, 'vendorio.gds')
    if not os.path.exists(gds):
        cmd = K.klayout_cmd([], work)[:-1]   # the docker part, without 'klayout'
        cmd = (cmd + ['python3'] if not K.KLAYOUT_BIN else [sys.executable])
        subprocess.run(cmd + [os.path.join(HERE, 'mk_vendorio_test.py'), os.path.abspath(a.io_gds),
                              os.path.abspath(a.pad_gds), os.path.abspath(a.io_cdl), work], check=True, cwd=work)
    bad = 0

    def note(ok, msg):
        nonlocal bad
        bad += not ok
        print('%-4s %s' % ('OK' if ok else 'FAIL', msg))

    drc = os.path.join(a.deck_dir, 'ics55.drc')
    cases = [('none', None, '1'), ('io', BB, '1')] + ([] if a.quick else [('io_deep', BB, '0')])
    if a.lvs_only:
        cases = []
    for name, bb, flat in cases:
        rep = os.path.join(work, 'drc_%s.lyrdb' % name)
        rd = {'input': gds, 'topcell': 'TOP', 'report': rep, 'flat': flat, 'chip_level': 'off', 'threads': '4'}
        if bb:
            rd['blackbox_cells'] = bb
        t0 = time.time()
        rc, log = K.run_klayout(drc, rd, cwd=work)
        open(os.path.join(work, 'drc_%s.log' % name), 'w').write(log)
        res = K.parse_lyrdb(rep) if os.path.exists(rep) else {}
        cnt = {k: len(v) for k, v in res.items() if v}
        inner = sum(1 for k, v in res.items() if k not in WHOLE_CHIP for g in v if inside_io(g))
        failed = re.findall(r'FAILED .*', log)
        msg = 'DRC %-7s %4.0f s, %d markers in %d rules, %d inside the IO cells: %s' % (
            name, time.time() - t0, sum(cnt.values()), len(cnt), inner,
            ' '.join('%s=%d' % kv for kv in sorted(cnt.items(), key=lambda x: -x[1])[:8]))
        if bb is None:
            ok = rc == 0 and not failed and cnt.get('CT_EN_1', 0) > 1000 and inner > 1000
        else:
            ok = (rc == 0 and not failed and inner == 0 and cnt.get('M2_S_1') == 1
                  and set(cnt) <= {'M2_S_1', 'M2_S_2'} | set(WHOLE_CHIP)
                  and '5 instance(s) black-boxed' in log)
        note(ok, msg)
    ant = os.path.join(a.deck_dir, 'ics55_antenna.drc')
    for name, bb in ((('none', None), ('io', BB)) if not a.lvs_only else ()):
        rep = os.path.join(work, 'ant_%s.lyrdb' % name)
        rd = {'input': gds, 'topcell': 'TOP', 'report': rep, 'threads': '4'}
        if bb:
            rd['blackbox_cells'] = bb
        t0 = time.time()
        rc, log = K.run_klayout(ant, rd, cwd=work)
        open(os.path.join(work, 'ant_%s.log' % name), 'w').write(log)
        res = K.parse_lyrdb(rep) if os.path.exists(rep) else {}
        cnt = {k: len(v) for k, v in res.items() if v}
        failed = re.findall(r'FAILED .*', log)
        ok = rc == 0 and not failed and not cnt and (bb is None or '5 instance(s) black-boxed' in log)
        note(ok, 'antenna %-4s %4.0f s, markers %s' % (name, time.time() - t0, cnt or 0))
    # schematic whose PFILL10 has no pin POC (the layout cell has a POC text): must not match
    cdl = open(os.path.join(work, 'TOP.cdl')).read()
    cdl = re.sub(r'(?mi)^(\.SUBCKT PFILL10) POC ', r'\1 ', cdl)
    cdl = re.sub(r'(?m)^(XFILL) POC ', r'\1 ', cdl)
    open(os.path.join(work, 'TOP_extra.cdl'), 'w').write(cdl)
    # schematic with a wrongly connected filler (POC VDD VDDD VSS VSSD)
    cdl = open(os.path.join(work, 'TOP.cdl')).read()
    cdl, n = re.subn(r'(?m)^XFILL .*$', 'XFILL _unconnected_0 VSS _unconnected_1 VDD _unconnected_2 PFILL10', cdl)
    assert n == 1
    open(os.path.join(work, 'TOP_fill.cdl'), 'w').write(cdl)
    lvs = os.path.join(a.deck_dir, 'ics55.lvs')
    lcases = [('none', 'TOP', 'TOP.cdl', None, False), ('io', 'TOP', 'TOP.cdl', BB, True),
              ('swap', 'TOP', 'TOP_swap.cdl', BB, False), ('open', 'TOP_OPEN', 'TOP_OPEN.cdl', BB, False),
              ('extra', 'TOP', 'TOP_extra.cdl', BB, False), ('fill', 'TOP', 'TOP_fill.cdl', BB, False),
              ('ign', 'TOP', 'TOP.cdl', (BB, IG), True), ('ign_fill', 'TOP', 'TOP_fill.cdl', (BB, IG), True),
              ('ign_swap', 'TOP', 'TOP_swap.cdl', (BB, IG), False)]
    for mode in ('deep', 'flat'):
        for name, top, cdl, bb, exp in lcases:
            if mode == 'flat' and bb is None:
                continue
            rep = os.path.join(work, 'lvs_%s_%s.lvsdb' % (mode, name))
            rd = {'input': gds, 'topcell': top, 'schematic': os.path.join(work, cdl), 'report': rep,
                  'run_mode': mode, 'threads': '4'}
            if isinstance(bb, tuple):
                rd['blackbox_cells'], rd['blackbox_ignore_cells'] = bb
            elif bb:
                rd['blackbox_cells'] = bb
            t0 = time.time()
            rc, log = K.run_klayout(lvs, rd, cwd=work)
            open(os.path.join(work, 'lvs_%s_%s.log' % (mode, name)), 'w').write(log)
            match = 'Congratulations! Netlists match' in log
            dropped = ('2 placement(s) not compared' in log and '2 instance(s) not compared' in log)
            if isinstance(bb, tuple) and not dropped:
                match = None   # the option did not drop the corner and the filler on both sides
            info = [l for l in log.splitlines() if ('blackbox_cells: ' in l and 'device' in l) or 'blackbox_ignore_cells: ' in l or l.startswith('ERROR : ')]
            note(rc == 0 and match == exp, 'LVS %-4s %-5s %4.0f s: %s (expected %s)%s' % (
                mode, name, time.time() - t0, {True: 'match', False: 'no match', None: 'not dropped'}[match], 'match' if exp else 'no match',
                ''.join('\n       ' + l[:200] for l in info)))
    print('%s (%s)' % ('PASS' if not bad else 'FAIL: %d' % bad, work))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
