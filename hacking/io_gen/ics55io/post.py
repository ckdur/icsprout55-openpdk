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


def process_file(path: str, top: str):
    """Post process the GDS file of one top cell in place."""
    ly = pya.Layout()
    ly.read(path)
    implant_fill(ly, ly.cell(top))
    ly.write(path)
