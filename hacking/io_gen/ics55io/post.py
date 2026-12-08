"""GDS post processing of the generated cells (KLayout), applied to each written top cell.

implant_fill: c4m-flexio draws NP / PP per transistor and per contact row. With both implants
present (IHP has only a p implant) this leaves gaps and overlaps between the n and p implant
of neighbouring devices: contacted gate poly without implant (PO_R_2), implant edges closer
than the minimum space (NP_S_1 / PP_S_1), NP / PP overlaps (PP_R_1), field poly too close to
the implant border (NP_EN_3). Steps: (1) overlaps are split at their middle, (2) the gap
between facing NP and PP edges closer than `reach` is split at its middle line (Manhattan
rectangles), (3) gaps of one implant below its minimum space are filled, (4) the border is moved
0.15 um away from field poly that stays inside one implant, where the other implant does not
need the area, (5) slivers below the minimum width go to the touching other implant. The
result is checked like everything else by DRC (ACT_R_1, NP_* / PP_*) and LVS.
"""
import os

import pya

NP = (52, 1)
PP = (53, 1)
ACT = (2, 1)
POLY = (41, 1)


def _region(ly, cell, ld):
    li = ly.find_layer(*ld)
    if li is None:
        return pya.Region(), ly.layer(*ld)
    return pya.Region(cell.begin_shapes_rec(li)), li


def _snap(v, g):
    return int(round(v/g))*g


def _split_gaps(a: "pya.Region", b: "pya.Region", d: int, grid: int):
    """Rectangles filling the facing gaps between a and b (< d), split at the middle:
    returns (part for a, part for b)."""
    ra, rb = pya.Region(), pya.Region()
    pairs = a.separation_check(b, d, False, pya.Region.Projection)
    for ep in pairs.each():
        e1, e2 = ep.first, ep.second
        if e1.dx() == 0 and e2.dx() == 0:  # vertical edges, horizontal gap
            ylo = max(min(e1.p1.y, e1.p2.y), min(e2.p1.y, e2.p2.y))
            yhi = min(max(e1.p1.y, e1.p2.y), max(e2.p1.y, e2.p2.y))
            if yhi <= ylo:
                continue
            xa, xb = e1.p1.x, e2.p1.x
            xm = _snap((xa + xb)/2, grid)
            ra.insert(pya.Box(min(xa, xm), ylo, max(xa, xm), yhi))
            rb.insert(pya.Box(min(xb, xm), ylo, max(xb, xm), yhi))
        elif e1.dy() == 0 and e2.dy() == 0:  # horizontal edges, vertical gap
            xlo = max(min(e1.p1.x, e1.p2.x), min(e2.p1.x, e2.p2.x))
            xhi = min(max(e1.p1.x, e1.p2.x), max(e2.p1.x, e2.p2.x))
            if xhi <= xlo:
                continue
            ya, yb = e1.p1.y, e2.p1.y
            ym = _snap((ya + yb)/2, grid)
            ra.insert(pya.Box(xlo, min(ya, ym), xhi, max(ya, ym)))
            rb.insert(pya.Box(xlo, min(yb, ym), xhi, max(yb, ym)))
    return ra.merged(), rb.merged()


def implant_fill(ly: "pya.Layout", cell: "pya.Cell", reach: float = 0.6,
                 min_space: float = 0.18, min_width: float = 0.18, po_enclosure: float = 0.15,
                 grid: float = 0.005):
    dbu = ly.dbu
    g = int(round(grid/dbu))
    np_r, np_li = _region(ly, cell, NP)
    pp_r, pp_li = _region(ly, cell, PP)
    np_r.merge()
    pp_r.merge()
    if np_r.is_empty() and pp_r.is_empty():
        return
    d = int(round(reach/dbu))
    # overlaps drawn by the generator (implants of poly contacts): split at the middle of
    # each overlap, the half towards the rest of an implant goes to that implant
    ovl = (np_r & pp_r).merged()
    if not ovl.is_empty():
        np_only, pp_only = np_r - ovl, pp_r - ovl
        for poly in ovl.each():
            b = poly.bbox()
            if b.height() <= b.width():
                ym = _snap((b.bottom + b.top)/2, g)
                lo, hi = pya.Box(b.left, b.bottom, b.right, ym), pya.Box(b.left, ym, b.right, b.top)
                probe_lo = pya.Region(pya.Box(b.left, b.bottom - g, b.right, b.bottom))
            else:
                xm = _snap((b.left + b.right)/2, g)
                lo, hi = pya.Box(b.left, b.bottom, xm, b.top), pya.Box(xm, b.bottom, b.right, b.top)
                probe_lo = pya.Region(pya.Box(b.left - g, b.bottom, b.left, b.top))
            lo_is_n = (probe_lo & np_only).area() >= (probe_lo & pp_only).area()
            part = pya.Region(poly)
            n_part = part & pya.Region(lo if lo_is_n else hi)
            p_part = part - n_part
            pp_r -= n_part
            np_r -= p_part
        np_r.merge()
        pp_r.merge()
    if not (np_r.is_empty() or pp_r.is_empty()):
        add_n, add_p = _split_gaps(np_r, pp_r, d, g)
        np_r = (np_r + (add_n - pp_r)).merged()
        pp_r = (pp_r + (add_p - np_r)).merged()
    # same implant closer than its minimum space: fill the gap (not over the other one)
    s = int(round(min_space/dbu))
    for own, other in ((np_r, pp_r), (pp_r, np_r)):
        fill = pya.Region()
        for ep in own.space_check(s, False, pya.Region.Projection).each():
            fill.insert(ep.polygon(0))
        own += (fill.merged() - other)
        own.merge()
    # field poly inside one implant needs 0.15 enclosure by it (NP_EN_3 / PP_EN_3) unless it
    # crosses into the other implant: move the boundary away from the poly where the other
    # implant does not need the area (its AA enclosure 0.16, its gates 0.3)
    act = pya.Region(cell.begin_shapes_rec(ly.layer(*ACT)))
    poly = pya.Region(cell.begin_shapes_rec(ly.layer(*POLY)))
    fpoly = (poly - act).merged()
    e_po = int(round(po_enclosure/dbu))
    for own, other in ((np_r, pp_r), (pp_r, np_r)):
        fp = fpoly.interacting(own).not_interacting(other)
        need = fp.sized(e_po) - own
        if need.is_empty():
            continue
        oact = act & other
        protect = oact.sized(int(round(0.16/dbu))) + (poly & oact).sized(int(round(0.3/dbu)))
        take = (need - protect) & other
        if not take.is_empty():
            other -= take
            own += take
            own.merge()
            other.merge()
    # slivers narrower than the minimum width (left over from the splits): give them to the
    # other implant when they touch it
    w = int(round(0.5*min_width/dbu))
    for _ in range(2):
        for own, other in ((np_r, pp_r), (pp_r, np_r)):
            sl = own - own.sized(-w).sized(w)
            sl = sl.interacting(other)
            if not sl.is_empty():
                own -= sl
                other += sl
                own.merge()
                other.merge()
    # write back: implants of every cell below the top removed, the fixed flat implants in the
    # top cell; all other layers (and labels) keep their hierarchy. The layout must only hold
    # this top cell's tree (see process_file).
    for ci in [cell.cell_index()] + list(cell.called_cells()):
        c = ly.cell(ci)
        c.shapes(np_li).clear()
        c.shapes(pp_li).clear()
    cell.shapes(np_li).insert(np_r)
    cell.shapes(pp_li).insert(pp_r)


# dummy poly (PODUM, 41;2) and its keep-outs (PODUM_* rules of the Calibre deck)
PODUM = (41, 2)
NW, NW1RES, CT = (9, 1), (9, 4), (72, 1)
SAB, ESDIOE, DIODE, POLYRES = (71, 1), (232, 12), (191, 12), (41, 4)
PRBND = (351, 12)


def po_dummy(ly: "pya.Layout", cell: "pya.Cell", edge: float = 0.9,
             classes=((0.92, 0.68), (0.381, 0.36)), grid: float = 0.005):
    """Dummy poly squares in the free area of a cell (density, PO_D_2_min). Only the shapes
    of PODUM_W_1 (0.92 / 0.381 squares; 2.4 gives less on the narrow gaps), spaced by
    PODUM_S_2 / S_3 (and the larger value to the other class), 0.8 from AA and PO (PODUM_S_4 /
    S_5), 0.3 from both sides of the NW1 border (PODUM_S_6), 0.6 from NW1res (PODUM_S_7), not on
    CT (PODUM_R_1), 0.9 inside the cell boundary (PODUM_S_10: 0.6 / 0.3 to CHIPBLK, and a
    neighbour's AA / PO at its own edge stays 0.8 away). Kept out of ESDIOE, SAB, DIODE and
    POLYres (+0.5): no rule asks for it, but the ESD devices and recognised devices stay as
    they were. 41;2 is not gate poly for the LVS deck (poGate = gpoly NOT POLYdm), so no
    device changes; the dummies touch nothing (0.8 from every AA / PO, no CT). Squares go
    flat into the top cell on a lattice from the cell origin (abutted copies line up)."""
    dbu = ly.dbu
    um = lambda v: int(round(v/dbu))
    def reg(ld):
        li = ly.find_layer(*ld)
        return pya.Region(cell.begin_shapes_rec(li)) if li is not None else pya.Region()
    bnd = reg(PRBND)
    if not bnd.is_empty():
        box = bnd.bbox()
    else:
        # no boundary layer (Corner): the extent of AA and metal; the n-well and the implants
        # reach 0.31 um past the cell edge
        box = pya.Box()
        for ld in ((2, 1), (81, 1), (82, 1), (83, 1), (84, 1), (85, 1), (103, 1)):
            box += reg(ld).bbox()
    base = pya.Region(box).sized(-um(edge))
    for ld, d in (((2, 1), 0.8), ((2, 2), 0.8), ((41, 1), 0.8), (PODUM, 0.0), (NW1RES, 0.6), (CT, 0.0),
                  (ESDIOE, 0.5), (SAB, 0.5), (DIODE, 0.5), (POLYRES, 0.5)):
        r = reg(ld)
        if not r.is_empty():
            base -= r.sized(um(d)) if d > 0 else r
    nw = reg(NW)
    nw.merge()
    if not nw.is_empty():
        d = um(0.3)
        base -= nw.edges().extended(d, d, d, d, True)
    base.merge()
    placed = reg(PODUM)
    out = cell.shapes(ly.layer(*PODUM))
    g = um(grid)
    sp_all = [c[1] for c in classes]
    for ci, (w, sp) in enumerate(classes):
        cw = um(w)
        sp_prev = max([sp] + sp_all[:ci])
        allowed = base - placed.sized(um(sp_prev))
        # 0.01 um extra: the corners are snapped to the 5 nm grid afterwards
        h = um((sp + 0.01)/2)
        step = cw + 2*h
        # footprint = square + half the spacing: footprints inside `allowed` + sp/2 that do
        # not overlap give squares inside `allowed`, sp apart (KLayout picks the lattice
        # origin per polygon, so narrow strips between taps are used as well)
        fc = ly.create_cell("__podum_tmp")
        fc.shapes(ly.layer(*PODUM)).insert(pya.Box(0, 0, cw, cw))
        cell.fill_region(allowed.sized(h), fc.cell_index(), pya.Box(-h, -h, cw + h, cw + h),
                         pya.Vector(step, 0), pya.Vector(0, step), None, None, pya.Vector(0, 0),
                         None, pya.Box())
        boxes = []
        for inst in list(cell.each_inst()):
            if inst.cell_index != fc.cell_index():
                continue
            ca = inst.cell_inst
            for ia in range(max(ca.na, 1) if ca.is_regular_array() else 1):
                for ib in range(max(ca.nb, 1) if ca.is_regular_array() else 1):
                    d = ca.trans.disp + ((ca.a*ia + ca.b*ib) if ca.is_regular_array() else pya.Vector())
                    x, y = _snap(d.x, g), _snap(d.y, g)
                    boxes.append(pya.Box(x, y, x + cw, y + cw))
            inst.delete()
        fc.delete()
        cand = pya.Region(boxes)
        cand.merged_semantics = False
        for b in cand.inside(allowed).each():
            out.insert(b.bbox())
            placed.insert(b.bbox())
        placed.merge()


def dens_enabled() -> bool:
    return os.environ.get("ICS55IO_DENS", "1") != "0"


def process_file(path: str, top: str):
    """Post process the GDS file of one top cell in place."""
    ly = pya.Layout()
    ly.read(path)
    implant_fill(ly, ly.cell(top))
    # no dummy poly in the bond pad cell: it overlaps the pad cell by 1.5 um and has no AA of
    # its own to keep the dummies away from (chip fill under the pads is top metal only)
    if dens_enabled() and not top.endswith("Bondpad"):
        po_dummy(ly, ly.cell(top))
    ly.write(path)
