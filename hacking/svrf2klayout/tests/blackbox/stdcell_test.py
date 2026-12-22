#!/usr/bin/env python3
"""
stdcell_test.py [--lib LIBDIR] [--work DIR] [--deck-dir DIR]

LVS -rd blackbox_cells with standard cells (vendor 9-track SVT library, default
icsprout55/libs.ref/ICsprout55_9TSVT_basic): signal and supply pin texts on the M1 text layer, the
well pins VNW / VPW as texts on the n-well / substrate (388;12 / 387;12), tied to the supplies by
a tap cell of the row only. Layout: INVX1 -> INVX1, FILLCAP4, TAPX1 abutted in one row, the
inverters wired on MET1; variants with a short, without the wire and without the tap cell.
Every case runs deep and flat; exit 1 if a verdict differs from the expected one.
"""
import argparse
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(os.path.dirname(TOOLS))
LIB = 'ICsprout55_9TSVT_basic'
INV, CAP, TAP = 'INVX1_9TSVT', 'FILLCAP4_9TSVT', 'TAPX1_9TSVT'
BB = INV + ' ' + CAP


def build(gds, out):
    import klayout.db as db
    ly = db.Layout()
    ly.read(gds)
    keep = [ly.cell(c).cell_index() for c in (INV, CAP, TAP)]
    m1 = ly.layer(81, 1)
    m1t = ly.layer(81, 6)
    tops = []
    for name in ('TOP', 'TOP_short', 'TOP_open', 'TOP_notap'):
        top = ly.create_cell(name)
        tops.append(top.cell_index())
        for c, x in ((INV, 0), (INV, 600), (CAP, 1200), (TAP, 2000)):
            if c != TAP or name != 'TOP_notap':
                top.insert(db.CellInstArray(ly.cell(c).cell_index(), db.Trans(x, 0)))
        if name != 'TOP_open':
            top.shapes(m1).insert(db.Box(480, 760, 720, 840))      # Y of the first to A of the second
        if name == 'TOP_short':
            top.shapes(m1).insert(db.Box(100, 750, 500, 850))      # A to Y of the first
        for t, x, y in (('a', 100, 800), ('y', 1100, 800), ('VDD', 100, 1800), ('VSS', 100, 0)):
            top.shapes(m1t).insert(db.Text(t, x, y))
    for c in list(ly.each_cell_top_down()):
        if not ly.is_valid_cell_index(c) or c in tops:
            continue
        if not any(c == k or c in ly.cell(k).called_cells() for k in keep):
            ly.prune_cell(c, 0)
    ly.write(out)


def sch(path, lib_cdl, top, inv1='a VDD VSS n VDD VSS', inv2='n VDD VSS y VDD VSS', extra='',
        cap='XC VDD VSS VDD VSS %s\n' % CAP):
    # pin order of the library: INVX1 A VDD VSS Y VNW VPW, FILLCAP4 / TAPX1 VDD VSS VNW VPW
    with open(path, 'w') as f:
        f.write('.INCLUDE "%s"\n.SUBCKT %s a y VDD VSS\nX1 %s %s\nX2 %s %s\n%s%s.ENDS\n' % (
            lib_cdl, top, inv1, INV, inv2, INV, cap, extra))


def main():
    if sys.argv[1:2] == ['--build']:
        return build(*sys.argv[2:4])
    sys.path.insert(0, TOOLS)
    import klayout_run as K
    ap = argparse.ArgumentParser()
    ap.add_argument('--lib', default=os.path.join(REPO, 'icsprout55/libs.ref', LIB))
    ap.add_argument('--work')
    ap.add_argument('--deck-dir', default=os.path.join(REPO, 'icsprout55/libs.tech/klayout/tech'))
    a = ap.parse_args()
    work = os.path.abspath(a.work or tempfile.mkdtemp(prefix='bbstdcell_'))
    os.makedirs(work, exist_ok=True)
    os.environ.setdefault('KLAYOUT_MEMORY', '8g')
    gds = os.path.join(work, 'stdcell.gds')
    cmd = K.klayout_cmd([], work)[:-1]
    cmd = cmd + ['python3'] if not K.KLAYOUT_BIN else [sys.executable]
    subprocess.run(cmd + [os.path.abspath(__file__), '--build', os.path.join(a.lib, 'gds', LIB + '.gds'), gds],
                   check=True, cwd=work)
    lib_cdl = os.path.join(os.path.abspath(a.lib), 'cdl', LIB + '.cdl')
    xtap = 'XT VDD VSS VDD VSS %s\n' % TAP
    # name: layout top, blackbox_cells, blackbox_ignore_cells, schematic changes, expected match
    cases = [
        ('match', 'TOP', BB, None, {}, True),
        ('tapbb', 'TOP', BB + ' ' + TAP, None, {'extra': xtap}, True),
        ('tapign', 'TOP', BB + ' ' + TAP, TAP, {}, True),
        ('short', 'TOP_short', BB, None, {}, False),
        ('open', 'TOP_open', BB, None, {}, False),
        ('notap', 'TOP_notap', BB, None, {}, False),
        ('swap', 'TOP', BB, None, {'inv2': 'y VDD VSS n VDD VSS'}, False),
        ('well', 'TOP', BB, None, {'inv1': 'a VDD VSS n VSS VSS'}, False),
        ('laycnt', 'TOP', BB, None, {'extra': 'X3 n VDD VSS y VDD VSS %s\n' % INV}, False),
        ('laytype', 'TOP', BB, None, {'cap': ''}, False),          # FILLCAP4 in the layout only
        ('schtype', 'TOP', BB + ' ' + TAP, CAP, {'cap': ''}, False),   # TAPX1 in the layout only
        ('schonly', 'TOP', BB + ' INVX2_9TSVT', None,
         {'extra': 'X3 n VDD VSS y VDD VSS INVX2_9TSVT\n'}, False),  # INVX2 in the schematic only
    ]
    bad = 0
    for mode in ('deep', 'flat'):
        for name, top, bb, ign, chg, exp in cases:
            cdl = os.path.join(work, name + '.cdl')
            sch(cdl, lib_cdl, top, **chg)
            rd = {'input': gds, 'topcell': top, 'schematic': cdl, 'run_mode': mode, 'blackbox_cells': bb,
                  'report': os.path.join(work, '%s_%s.lvsdb' % (mode, name))}
            if ign:
                rd['blackbox_ignore_cells'] = ign
            rc, log = K.run_klayout(os.path.join(a.deck_dir, 'ics55.lvs'), rd, cwd=work)
            open(os.path.join(work, '%s_%s.log' % (mode, name)), 'w').write(log)
            match = 'Congratulations! Netlists match' in log
            verdict = match or "Netlists don't match" in log
            ok = rc == 0 and verdict and match == exp and 'compared as sub circuits' in log
            bad += not ok
            print('%-4s %s %-8s rc %s, %s (expected %s)' % ('OK' if ok else 'FAIL', mode, name, rc,
                  'match' if match else 'no match', 'match' if exp else 'no match'), flush=True)
    print('%s (%s)' % ('PASS' if not bad else 'FAIL: %d' % bad, work))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
