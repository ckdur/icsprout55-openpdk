#!/usr/bin/env python3
"""Test layout for the density filler cells FILLDENS<n><sfx> (hacking/stdcell_fix/density_fill9.py).

Every cell of the library is placed in a row between FILLDENS4 cells, once as is and once
mirrored left / right, and the cell rows alternate with rows made of FILLDENS64 / 16 / 4 only,
mirrored like a placed design (R0 / MX, shared rails). So FILLDENS meets every cell on its left
and right side in both orientations, every cell meets FILLDENS above and below, and FILLDENS
meets itself in all four directions. With --baseline the FILLDENS cells are replaced by the
library's plain FILL cells of the same width (FILL64 = two FILL32 where the library has none):
markers that only appear without --baseline come from FILLDENS.

  python3 filldens_wrap.py LIB_GDS FILLDENS_GDS OUT.gds [--sfx SFX] [--exclude FILE] [--baseline]
"""
import argparse
import sys

import klayout.db as db

from wrap_lib import unpack_container

ROW_W = 120.0


def build(lib_gds, fd_gds, out, sfx='', exclude=None, baseline=False):
    ly = db.Layout()
    ly.read(lib_gds)
    unpack_container(ly)
    ly.read(fd_gds)
    dbu = ly.dbu
    bnd = ly.find_layer(351, 12)
    skip = set()
    if exclude:
        skip = {l.strip() for l in open(exclude) if l.strip() and not l.startswith('#')}

    def box(c):
        return c.dbbox_per_layer(bnd)

    def fill(n):
        if not baseline:
            return [ly.cell('FILLDENS%d%s' % (n, sfx))]
        c = ly.cell('FILL%d%s' % (n, sfx))
        return [c] if c is not None else fill(n // 2) * 2

    for n in (4, 16, 64):
        if any(c is None for c in fill(n)):
            sys.exit('no FILLDENS%d%s / FILL%d%s' % (n, sfx, n, sfx))
    row_h = box(fill(4)[0]).height()
    cells = sorted((c for c in ly.top_cells() if not c.name.startswith('FILLDENS') and c.name not in skip
                    and not box(c).empty() and abs(box(c).height() - row_h) < 1e-6),
                   key=lambda c: c.name)
    top = ly.create_cell('ALL')

    def place(c, x, row, mirror=False):
        """Boundary of c at x in row (odd rows MX); mirror: left / right."""
        b = box(c)
        y = row * row_h
        if row % 2:
            t = db.DCplxTrans(1, 180, False, x + b.right, y + b.top) if mirror else \
                db.DCplxTrans(1, 0, True, x - b.left, y + b.top)
        else:
            t = db.DCplxTrans(1, 180, True, x + b.right, y - b.bottom) if mirror else \
                db.DCplxTrans(1, 0, False, x - b.left, y - b.bottom)
        top.insert(db.DCellInstArray(c.cell_index(), t))
        return x + b.width()

    def place_fill(n, x, row):
        for c in fill(n):
            x = place(c, x, row)
        return x

    def filler_row(row, x=0.0):
        for n in (64, 16, 4):
            w = n * 0.2
            while x + w <= ROW_W + 1e-6:
                x = place_fill(n, x, row)
        # the rest below 4 sites with the plain FILL2 / FILL1 (in both modes)
        for n in (2, 1):
            while x + n * 0.2 <= ROW_W + 1e-6:
                x = place(ly.cell('FILL%d%s' % (n, sfx)), x, row)
        return x

    row = 0
    filler_row(row)
    row += 1
    x = place_fill(4, 0.0, row)
    for c, m in [(c, False) for c in cells] + [(c, True) for c in cells]:
        w = box(c).width()
        if x + w + 0.8 > ROW_W:
            filler_row(row, x)
            row += 1
            filler_row(row)
            row += 1
            x = place_fill(4, 0.0, row)
        x = place(c, x, row, m)
        x = place_fill(4, x, row)
    filler_row(row, x)
    row += 1
    filler_row(row)
    ly.write(out)
    print('%s: %d cells, %d rows -> %s' % ('baseline' if baseline else 'filldens', len(cells), row + 1, out))
    return len(cells)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('lib_gds')
    ap.add_argument('fd_gds')
    ap.add_argument('out')
    ap.add_argument('--sfx', default='')
    ap.add_argument('--exclude')
    ap.add_argument('--baseline', action='store_true')
    a = ap.parse_args()
    build(a.lib_gds, a.fd_gds, a.out, a.sfx, a.exclude, a.baseline)
