#!/usr/bin/env python3
"""WPE / LOD test layout: one top cell per case (PCells of libs.tech/klayout/python).

  (asic-all container) mk_wpe_test.py wpe_test.gds

  T1  nm1p2_svt_lp w=1 l=0.06, nothing around (well edge = EXTENT SIZE 0.1 of the cell)
  T2  the same, nf=2 (two gates, SA / SB 0.175 / 0.435)
  T3  T1 with an NW box 0.765 um right of the gate (P-well edge, side) that also widens the extent
  T4  pm1p2_svt_lp w=1 (N-well of the PCell)
  U1  nm1p2_svt_lp w=2 l=0.1 turned 90 degrees and moved, an AA jog on half of one S/D:
      two LOD segments (SA = 0.255357)
  U2  pm1p2_svt_lp w=2 nf=3, mirrored
  U3  NW above the gate end (PAR) and a stepped NW at the right side (two WPE segments)
  U4  one cell (nf=2) placed twice, the second turned 180 degrees next to an NW box: the same
      cell gets other values per placement
"""
import os
import sys

import klayout.db as db

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
sys.path.insert(0, os.path.join(REPO, 'icsprout55', 'libs.tech', 'klayout', 'python'))
import ics55_pycell_lib as I  # noqa: E402

I.register()
ly = db.Layout()
ly.dbu = 0.001
ly.technology_name = "ics55"
ACT = ly.layer(2, 1)
NW = ly.layer(9, 1)


def pc(dev, **p):
    p.setdefault('doports', True)
    return ly.create_cell(dev, "ICS55", p)


def top(name, cell, trans=db.Trans()):
    t = ly.create_cell(name)
    t.insert(db.CellInstArray(cell.cell_index(), trans))
    return t


top("T1", pc("nm1p2_svt_lp", w=1.0, l=0.06, nf=1))
top("T2", pc("nm1p2_svt_lp", w=1.0, l=0.06, nf=2))
top("T3", pc("nm1p2_svt_lp", w=1.0, l=0.06, nf=1)).shapes(NW).insert(db.Box(1000, -1000, 3000, 2000))
top("T4", pc("pm1p2_svt_lp", w=1.0, l=0.06, nf=1))
u1 = top("U1", pc("nm1p2_svt_lp", w=2.0, l=0.1, nf=1), db.Trans(db.Trans.R90, 3000, 4000))
j = ly.create_cell("U1J")
j.shapes(ACT).insert(db.Box(-250, 0, 0, 1000))
u1.insert(db.CellInstArray(j.cell_index(), db.Trans(db.Trans.R90, 3000, 4000)))
top("U2", pc("pm1p2_svt_lp", w=2.0, l=0.06, nf=3), db.Trans(db.Trans.M0, 0, 0))
u3 = top("U3", pc("nm1p2_svt_lp", w=1.0, l=0.06, nf=1))
u3.shapes(NW).insert(db.Box(-2000, 2400, 3000, 4000))
u3.shapes(NW).insert(db.Polygon([db.Point(1300, -300), db.Point(1300, 500), db.Point(1000, 500),
                                 db.Point(1000, 1700), db.Point(3000, 1700), db.Point(3000, -300)]))
c4 = ly.create_cell("C4")
c4.insert(db.CellInstArray(pc("nm1p2_svt_lp", w=1.0, l=0.06, nf=2).cell_index(), db.Trans()))
u4 = ly.create_cell("U4")
u4.insert(db.CellInstArray(c4.cell_index(), db.Trans(0, 0)))
u4.insert(db.CellInstArray(c4.cell_index(), db.Trans(db.Trans.R180, 10000, 1000)))
u4.shapes(NW).insert(db.Box(10500, -3000, 13000, 4000))
ly.write(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'wpe_test.gds'))
