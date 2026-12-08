#!/usr/bin/env python3
"""ICS55 KLayout DRC and LVS regression on the vendor 9-track standard cells and the IO library.

DRC testcases run tech/ics55.drc and compare the markers per rule and per
cell against golden/<testcase>.json; antenna testcases (ant_*) do the same with
tech/ics55_antenna.drc. ant_vehicle is the test layout antenna/ant_test.gds
(hacking/svrf2klayout/tests/antenna), whose golden is what Calibre reports on it.
LVS testcases run tech/ics55.lvs and compare the match status per cell.

Usage:
  python3 run_regression.py [--tests T1,T2] [--run-dir DIR] [--update]

  --tests    Comma separated subset of testcases (default: all)
  --run-dir  Where wrapper GDS, reports and logs go (default: testing/run)
  --update   Overwrite the golden files with the current results

Exit code is 1 if any testcase differs from its golden file.
Needs `klayout` in PATH and the `klayout` python module.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from lvs_summary import circuit_status
from lvs_wrap import main as lvs_wrap
from lvs_wrap import subckt_pins
from summary import summarize
from wrap_lib import wrap
from filldens_wrap import build as filldens_build

import klayout.db as db

TESTING_DIR = Path(__file__).resolve().parent
TECH_DIR = TESTING_DIR.parent
DRC_DECK = TECH_DIR / 'ics55.drc'
ANT_DECK = TECH_DIR / 'ics55_antenna.drc'
LVS_DECK = TECH_DIR / 'ics55.lvs'
LIBS_REF = TESTING_DIR.parents[3] / 'libs.ref'
GOLDEN_DIR = TESTING_DIR / 'golden'

# The vendor 9-track libraries (ICS55 v2). Their GDS holds the 719 cells in one container cell,
# which wrap_lib.unpack_container removes before the cells are placed.
STDCELL_GDS = 'ICsprout55_9T{v}VT_basic/gds/ICsprout55_9T{v}VT_basic.gds'
STDCELL_CDL = 'ICsprout55_9T{v}VT_basic/cdl/ICsprout55_9T{v}VT_basic.cdl'
# the generated IO library (iocell_gen/ics55io, experimental), the only IO library of the PDK (the
# vendor v2 IO IC055L_GPIO3P3V_CDG is excluded and not installed: no active / gate poly layers)
ICS55IO_GDS = 'ics55io/gds/ics55io.gds'
# density filler cells FILLDENS<n><sfx> of the 9-track and the generated libraries
# (hacking/stdcell_fix/density_fill9.py, installed from stdcell_fixed/<lib>/filldens)
FILLDENS_LIBS = {'ICsprout55_9TSVT_basic': '_9TSVT', 'ICsprout55_9THVT_basic': '_9THVT',
                 'ICsprout55_9TLVT_basic': '_9TLVT', 'ics55t9': '', 'ics55t7': ''}
FILLDENS_GDS = '{lib}/gds/{lib}_filldens.gds'
FILLDENS_CDL = '{lib}/cdl/{lib}_filldens.cdl'
ICS55IO_CDL = 'ics55io/cdl/ics55io.cdl'

# DRC / antenna: name -> (kind, gds, filler cell to abut with or None, wrap in "ALL" top)
#   wrapped without a filler: the cells in a grid, apart from each other
# LVS: name -> (kind, gds, cdl, mode) with mode 'library' (all cells under "ALL") or 'per_cell'
# FILLDENS DRC: name -> ('drcfd', library gds, filldens gds, cell suffix): filldens_wrap.py, every
#   cell of the library between FILLDENS4, both orientations, FILLDENS rows above / below
TESTCASES = {
    # the 9-track cells as the vendor placed them in the container (apart from each other)
    'drc_stdcell_9TSVT': ('drc', STDCELL_GDS.format(v='S'), None, False),
    'drc_stdcell_9THVT': ('drc', STDCELL_GDS.format(v='H'), None, False),
    'drc_stdcell_9TLVT': ('drc', STDCELL_GDS.format(v='L'), None, False),
    # abutted like a placed design (alternately mirrored rows, fillers around)
    'drc_abut_9TSVT': ('drc', STDCELL_GDS.format(v='S'), 'FILL4_9TSVT', True),
    'drc_abut_9THVT': ('drc', STDCELL_GDS.format(v='H'), 'FILL4_9THVT', True),
    'drc_abut_9TLVT': ('drc', STDCELL_GDS.format(v='L'), 'FILL4_9TLVT', True),
    'lvs_stdcell_9TSVT': ('lvs', STDCELL_GDS.format(v='S'), STDCELL_CDL.format(v='S'), 'library'),
    'lvs_stdcell_9THVT': ('lvs', STDCELL_GDS.format(v='H'), STDCELL_CDL.format(v='H'), 'library'),
    'lvs_stdcell_9TLVT': ('lvs', STDCELL_GDS.format(v='L'), STDCELL_CDL.format(v='L'), 'library'),
    # ics55io: all cells in a grid (DRC), every cell against its subcircuit (LVS)
    'drc_ics55io': ('drc', ICS55IO_GDS, None, True),
    'lvs_ics55io': ('lvs', ICS55IO_GDS, ICS55IO_CDL, 'per_cell'),
    'ant_vehicle': ('ant', str(TESTING_DIR / 'antenna' / 'ant_test.gds'), None, False),
    'ant_stdcell_9TSVT': ('ant', STDCELL_GDS.format(v='S'), 'FILL4_9TSVT', True),
}
for _lib, _sfx in FILLDENS_LIBS.items():
    _short = _sfx.lstrip('_') or _lib
    TESTCASES[f'drc_filldens_{_short}'] = ('drcfd', f'{_lib}/gds/{_lib}.gds', FILLDENS_GDS.format(lib=_lib), _sfx)
    TESTCASES[f'lvs_filldens_{_short}'] = ('lvs', FILLDENS_GDS.format(lib=_lib), FILLDENS_CDL.format(lib=_lib),
                                           'per_cell')


# extra deck options per testcase: the ics55io IO transistors are the v2 OD devices (deck
# defaults: IO=1833 / TGOX_33, the former TG device set)
EXTRA_DEFINES = {
    'drc_ics55io': ['-rd', 'IO=1825'],
    'lvs_ics55io': ['-rd', 'IO=TGOX_25'],
}
# per_cell LVS: names joined like Calibre VIRTUAL CONNECT NAME, per testcase (the ics55io cells do
# not split their supply rails, nothing to join)
IMPLICIT_NETS = {}
# per_cell LVS of the library cells only: the ics55io subcells carry no implants of their own
# (the generator's implant fix is drawn flat in each library cell), so standalone they have no
# devices
CELL_LISTS = {'lvs_ics55io': 'ics55io/cell_list'}


def missing_inputs(name):
    """Input files of a testcase that are not in libs.ref (not installed)."""
    kind, *rest = TESTCASES[name]
    rels = rest[:2] if kind in ('lvs', 'drcfd') else rest[:1]
    return [r for r in rels if not (LIBS_REF / r).exists()]


def run_klayout(cmd):
    subprocess.run(['klayout', '-b'] + cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


#---------------- DRC ----------------

def run_drc(name, run_dir):
    kind, gds_rel, filler, wrapped = TESTCASES[name]
    gds = LIBS_REF / gds_rel
    cmd = ['-r', str(ANT_DECK if kind == 'ant' else DRC_DECK)]
    if kind == 'drcfd':
        wrapper = run_dir / f'{name}.gds'
        filldens_build(str(gds), str(LIBS_REF / filler), str(wrapper), sfx=wrapped)
        wrapped = True
        cmd += ['-rd', f'input={wrapper}', '-rd', 'topcell=ALL']
    elif wrapped:
        wrapper = run_dir / f'{name}.gds'
        wrap(str(gds), str(wrapper), filler, grid=filler is None)
        cmd += ['-rd', f'input={wrapper}', '-rd', 'topcell=ALL']
    else:
        cmd += ['-rd', f'input={gds}']
    report = run_dir / f'{name}.lyrdb'
    cmd += ['-rd', f'report={report}', '-rd', f'log={run_dir / f"{name}.log"}']
    # the goldens are Calibre results: every density window is checked (the deck default
    # density_edge=skip leaves out the windows on the seal ring, a deliberate deviation)
    cmd += ['-rd', 'density_edge=check']
    cmd += EXTRA_DEFINES.get(name, [])
    print(f'[{name}] running {"antenna check" if kind == "ant" else "DRC"}')
    run_klayout(cmd)
    # markers of the wrapper top cell go to the cell / neighbour pair they are in
    res = summarize(str(report), str(wrapper) if wrapped else None)
    return {rule: {'count': sum(cells.values()), 'cells': dict(sorted(cells.items()))}
            for rule, cells in sorted(res.items())}


def compare_drc(name, result, golden):
    """Print the differences and return True if result matches golden."""
    ok = True
    for rule in sorted(set(result) | set(golden)):
        got = result.get(rule, {'count': 0, 'cells': {}})
        exp = golden.get(rule, {'count': 0, 'cells': {}})
        if got == exp:
            continue
        ok = False
        print(f'[{name}] {rule}: {exp["count"]} -> {got["count"]} markers')
        for cell in sorted(set(got['cells']) | set(exp['cells'])):
            g, e = got['cells'].get(cell, 0), exp['cells'].get(cell, 0)
            if g != e:
                print(f'    {cell}: {e} -> {g}')
    return ok


def drc_total(result):
    return f'{sum(r["count"] for r in result.values())} markers'


#---------------- LVS ----------------

def has_elements(netlist, cell):
    """Whether a SPICE / CDL netlist has device or instance lines, in the .SUBCKT of cell (in the
    whole netlist with cell None). A cell that only holds instances of empty stubs counts too."""
    inside = cell is None
    for line in netlist.splitlines():
        toks = line.split()
        if not toks or toks[0][0] in '*+':
            continue
        key = toks[0].upper()
        if key == '.SUBCKT' and cell is not None:
            inside = toks[1].upper() == cell.upper()
        elif key == '.ENDS' and cell is not None:
            inside = False
        elif inside and key[0] in 'MDRCQX':
            return True
    return False


def run_lvs(name, run_dir):
    """Return {cell: status} for every cell compared."""
    _, gds_rel, cdl_rel, mode = TESTCASES[name]
    gds, cdl = LIBS_REF / gds_rel, LIBS_REF / cdl_rel
    print(f'[{name}] running LVS')
    if mode == 'library':
        wrapper_gds, wrapper_cdl = run_dir / f'{name}.gds', run_dir / f'{name}.cdl'
        lvs_wrap(str(gds), str(cdl), str(wrapper_gds), str(wrapper_cdl))
        report = run_dir / f'{name}.lvsdb'
        run_klayout(['-r', str(LVS_DECK), '-rd', f'input={wrapper_gds}', '-rd', 'topcell=ALL',
                     '-rd', f'schematic={wrapper_cdl}', '-rd', f'report={report}',
                     '-rd', f'log={run_dir / f"{name}.log"}', '-rd', 'tapless=true'])
        return {c: st for c, st in circuit_status(str(report)).items() if c != 'ALL'}

    # One LVS run per cell that has a schematic
    layout = db.Layout()
    layout.read(str(gds))
    sch = subckt_pins(str(cdl))
    cells = sorted(c.name for c in layout.each_cell() if c.name.upper() in sch)
    if name in CELL_LISTS:
        keep = set((LIBS_REF / CELL_LISTS[name]).read_text().split())
        cells = [c for c in cells if c in keep]
    cell_dir = run_dir / name
    cell_dir.mkdir(exist_ok=True)
    result = {}
    for cell in cells:
        report = cell_dir / f'{cell}.lvsdb'
        implicit = IMPLICIT_NETS.get(name)
        run_klayout(['-r', str(LVS_DECK), '-rd', f'input={gds}', '-rd', f'topcell={cell}',
                     '-rd', f'schematic={cdl}', '-rd', f'report={report}',
                     '-rd', f'target_netlist={cell_dir / f"{cell}.cir"}',
                     '-rd', f'log={cell_dir / f"{cell}.log"}']
                    + (['-rd', f'implicit_nets={implicit}'] if implicit else [])
                    + EXTRA_DEFINES.get(name, []))
        status = circuit_status(str(report)).get(cell)
        extracted = has_elements((cell_dir / f'{cell}.cir').read_text(), None)
        if not extracted and has_elements(cdl.read_text(encoding='latin-1'), cell):
            # Never a pass: KLayout reports "Netlists match" when it extracts nothing (as on the
            # excluded ICS55 v2 vendor IO GDS, which has no active / gate poly layers)
            status = 'no_layout_devices'
        elif status is None:
            # Cells without devices (IO corner / spacers) are simplified away on
            # both sides; the overall verdict is in the log
            log = (cell_dir / f'{cell}.log').read_text()
            status = 'match' if 'Netlists match' in log else 'none'
        result[cell] = status
    return result


def lvs_golden(status):
    """Golden format: number of matching cells and the status of the others."""
    return {'match': sum(st == 'match' for st in status.values()),
            'not_matching': {c: st for c, st in sorted(status.items()) if st != 'match'}}


def compare_lvs(name, result, golden):
    ok = result == golden
    if result['match'] != golden['match']:
        print(f'[{name}] matching cells: {golden["match"]} -> {result["match"]}')
    got, exp = result['not_matching'], golden['not_matching']
    for cell in sorted(set(got) | set(exp)):
        if got.get(cell) != exp.get(cell):
            print(f'    {cell}: {exp.get(cell, "match")} -> {got.get(cell, "match")}')
    return ok


def lvs_total(result):
    return f'{result["match"]} cells match, {len(result["not_matching"])} do not'


#---------------- main ----------------

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--tests', default=','.join(TESTCASES))
    parser.add_argument('--run-dir', default=str(TESTING_DIR / 'run'))
    parser.add_argument('--update', action='store_true')
    args = parser.parse_args()

    run_dir = Path(args.run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    failed = []
    for name in args.tests.split(','):
        if name not in TESTCASES:
            sys.exit(f'Unknown testcase {name}. Available: {", ".join(TESTCASES)}')
        missing = missing_inputs(name)
        if missing:
            print(f'[{name}] SKIP ({", ".join(missing)} not installed)')
            continue
        if TESTCASES[name][0] in ('drc', 'ant', 'drcfd'):
            result = run_drc(name, run_dir)
            compare, total = compare_drc, drc_total
        else:
            result = lvs_golden(run_lvs(name, run_dir))
            compare, total = compare_lvs, lvs_total
        golden_file = GOLDEN_DIR / f'{name}.json'
        if args.update:
            golden_file.write_text(json.dumps(result, indent=1) + '\n')
            print(f'[{name}] {total(result)}, golden updated')
        elif not golden_file.exists():
            print(f'[{name}] no golden file, run with --update')
            failed.append(name)
        elif compare(name, result, json.loads(golden_file.read_text())):
            print(f'[{name}] PASS ({total(result)}, matches golden)')
        else:
            print(f'[{name}] FAIL (differs from golden)')
            failed.append(name)

    if failed:
        print(f'Failed: {", ".join(failed)}')
        sys.exit(1)


if __name__ == '__main__':
    main()
