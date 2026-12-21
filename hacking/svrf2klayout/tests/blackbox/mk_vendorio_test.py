#!/usr/bin/env python3
"""Test layout and CDL for -rd blackbox_cells with the vendor ICS55 v2 IO library
IC055L_GPIO3P3V_CDG (its GDS has no AA 2;1 and no gate poly 41;1: no IO transistor can be
extracted and the front-end DRC rules fire inside the cells).

Usage (klayout python module, e.g. in the asic-all container):
  mk_vendorio_test.py IO.gds PAD.gds IO_LVS.cdl OUTDIR
    IO.gds      IC055L_GPIO3P3V_CDG_6M_0901.gds (vendor asset, not in the repository)
    PAD.gds     IC055L_PAD_1P6M_5IM_T4M2.gds (bond pads)
    IO_LVS.cdl  the IO CDL made LVS-ready: hacking/cdl_convert.py IC055L_GPIO3P3V_CDG.cdl IO_LVS.cdl
                --lef IC055L_GPIO3P3V_CDG_6M.lef --lef IC055L_PAD_1P6M_5IM_T4M2.lef
Writes OUTDIR/vendorio.gds (top cells below) and OUTDIR/<top>[_<variant>].cdl.

One pad ring side, the IO cells abutted along y = 0 (pad side down, core side up at y = 119.5):
PCORNER at x 0, PDBSDU (bidirectional, with the bond pad cell PAD_P50_DUP_LINE_B on it) at 119.5,
PVDD1 at 149.5, PVSS1 at 179.5, PFILL10 at 209.5. Chip level: MET2 wires from the PDBSDU pins A,
C, OE, IE to labels a_in / c_out / oe / ie, MET2 wires from the core supply pins of PVDD1 / PVSS1
to labels VDD / VSS, a MET4 label pad_a on the PAD pin under the bond pad, and a MET2 space
violation (0.05 um) at x 300 outside every IO cell. The other PDBSDU pins stay open.

Top cells:
  TOP       the above
  TOP_OPEN  the same without the ie wire (LVS negative test: missing connection)
CDL (OUTDIR, IO_LVS.cdl included in each):
  TOP.cdl         matches TOP
  TOP_swap.cdl    A and C of the PDBSDU swapped (a_in on C, c_out on A): must not match
  TOP_OPEN.cdl    the TOP netlist under the name TOP_OPEN: must not match TOP_OPEN (ie open)
"""
import os
import sys

import klayout.db as db

MET2, MET2T, MET4, MET4T = (82, 1), (82, 6), (84, 1), (84, 6)

# PDBSDU core side pins on MET2 (LEF), x range in um; y from 119.24 (C from 116.277) to 119.5
PINS = {'A': (5.235, 5.735), 'C': (13.025, 13.525), 'OE': (4.085, 4.585), 'IE': (20.875, 21.375)}
WIRES = {'A': 'a_in', 'C': 'c_out', 'OE': 'oe', 'IE': 'ie'}
IO_X = {'PCORNER': 0.0, 'PDBSDU': 119.5, 'PVDD1': 149.5, 'PVSS1': 179.5, 'PFILL10': 209.5}
PAD_CELL = 'PAD_P50_DUP_LINE_B'


def build(io_gds, pad_gds, out):
    ly = db.Layout()
    ly.read(io_gds)
    lp = db.Layout()
    lp.read(pad_gds)
    common = set(c.name for c in ly.each_cell()) & set(c.name for c in lp.each_cell())
    if common:
        sys.exit('cell names in both GDS files (would be merged): %s' % ' '.join(sorted(common)))
    ly.read(pad_gds)
    for n in list(IO_X) + [PAD_CELL]:
        if ly.cell(n) is None:
            sys.exit('cell %s missing' % n)
    li = {k: ly.layer(*k) for k in (MET2, MET2T, MET4, MET4T)}

    def top(name, skip=()):
        t = ly.create_cell(name)
        for n, x in IO_X.items():
            t.insert(db.DCellInstArray(ly.cell(n).cell_index(), db.DTrans(db.DVector(x, 0))))
        t.insert(db.DCellInstArray(ly.cell(PAD_CELL).cell_index(), db.DTrans(db.DVector(IO_X['PDBSDU'], 0))))
        x0 = IO_X['PDBSDU']
        for i, (pin, (a, b)) in enumerate(sorted(PINS.items())):
            if pin in skip:
                continue
            top_y = 135.0 + 3 * i
            t.shapes(li[MET2]).insert(db.DBox(x0 + a, 119.3, x0 + b, top_y))
            t.shapes(li[MET2T]).insert(db.DText(WIRES[pin], db.DTrans(db.DVector(x0 + (a + b) / 2, top_y - 0.2))))
        # core supply pins of PVDD1 / PVSS1 (MET2 2.6 .. 27.4, 117.8 .. 119.5)
        for cell, net in (('PVDD1', 'VDD'), ('PVSS1', 'VSS')):
            x = IO_X[cell]
            t.shapes(li[MET2]).insert(db.DBox(x + 10, 119.4, x + 20, 150))
            t.shapes(li[MET2T]).insert(db.DText(net, db.DTrans(db.DVector(x + 15, 149))))
        # pad label on the PAD pin (MET4 4.5 .. 25.5, 68.6 .. 72.415) under the bond pad
        t.shapes(li[MET4]).insert(db.DBox(x0 + 14, 70, x0 + 16, 71))
        t.shapes(li[MET4T]).insert(db.DText('pad_a', db.DTrans(db.DVector(x0 + 15, 70.5))))
        # chip level MET2 space violation (0.05 < 0.1) outside the IO cells
        t.shapes(li[MET2]).insert(db.DBox(300, 150, 310, 151))
        t.shapes(li[MET2]).insert(db.DBox(300, 151.05, 310, 152))
        return t

    top('TOP')
    top('TOP_OPEN', skip=('IE',))
    # write only the two tops and what they use
    keep = set()
    for n in ('TOP', 'TOP_OPEN'):
        c = ly.cell(n)
        keep.add(c.cell_index())
        keep.update(c.called_cells())
    for ci in [c.cell_index() for c in ly.each_cell() if c.cell_index() not in keep]:
        if ly.is_valid_cell_index(ci):
            ly.delete_cell(ci)
    opt = db.SaveLayoutOptions()
    ly.write(out, opt)


def cdl(io_cdl, path, top, swap=False):
    a_net, c_net = ('c_out', 'a_in') if swap else ('a_in', 'c_out')
    # PDBSDU pins: A C IE OE PAD PD POC PU S0 S1 S2 ST VDD VDDD VSS VSSD
    ring = 'POC VDD VDDD VSS VSSD'
    txt = open(io_cdl, encoding='latin-1').read()
    txt += '\n\n.SUBCKT %s a_in c_out oe ie pad_a VDD VSS\n' % top
    txt += 'XCORNER %s PCORNER\n' % ring
    txt += 'XIO %s %s ie oe pad_a pd_nc POC pu_nc s0_nc s1_nc s2_nc st_nc VDD VDDD VSS VSSD PDBSDU\n' % (a_net, c_net)
    txt += 'XBOND %s\n' % PAD_CELL
    txt += 'XVDD %s PVDD1\n' % ring
    txt += 'XVSS %s PVSS1\n' % ring
    txt += 'XFILL %s PFILL10\n' % ring
    txt += '.ENDS\n'
    open(path, 'w').write(txt)


def main():
    io_gds, pad_gds, io_cdl, outdir = sys.argv[1:5]
    os.makedirs(outdir, exist_ok=True)
    build(io_gds, pad_gds, os.path.join(outdir, 'vendorio.gds'))
    cdl(io_cdl, os.path.join(outdir, 'TOP.cdl'), 'TOP')
    cdl(io_cdl, os.path.join(outdir, 'TOP_swap.cdl'), 'TOP', swap=True)
    cdl(io_cdl, os.path.join(outdir, 'TOP_OPEN.cdl'), 'TOP_OPEN')


if __name__ == '__main__':
    main()
