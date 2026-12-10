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


AADUM = (2, 2)


def aa_dummy(ly: "pya.Layout", cell: "pya.Cell", edge: float = 1.6, w: float = 0.467,
             space: float = 0.28, cross: float = 0.1):
    """Dummy AA squares (AADUM, 2;2, the 0.467 class of AADUM_W_1) in the channels between the
    0.92 PODUM squares of po_dummy (2026-12-10, step 5 of the density closure): every PODUM
    square offers three sites, the middle of the channel to its right / top neighbour and the
    crossing of the channels; with the PODUM pitch 1.6 the AADUM square is 0.1065 um from the
    PODUM squares on both sides (no rule relates AADUM and PODUM: AADUM_S_5 / PODUM_S_4 see the
    drawn PO / AA only) and the sites are 0.333 apart (AADUM_S_3 0.28). So the cell gets AA
    density without giving up any dummy poly; this is what lets the tap strips under the
    supply tracks be thinner (io.py, `_acttap`). Keep-outs: 1.6 from AA and PO (AADUM_S_4 /
    S_5), 0.3 from both sides of the NW1 border (S_6), 0.6 from NW1res (S_8), not on CT (R_1),
    `edge` (1.6) inside the cell boundary (a neighbour's AA at its edge; S_11 0.6 to CHIPBLK),
    ESDIOE / SAB / DIODE / POLYres + 0.5 as for the dummy poly."""
    dbu = ly.dbu
    um = lambda v: int(round(v/dbu))
    def reg(ld):
        li = ly.find_layer(*ld)
        return pya.Region(cell.begin_shapes_rec(li)) if li is not None else pya.Region()
    bnd = reg(PRBND)
    if not bnd.is_empty():
        box = bnd.bbox()
    else:
        box = pya.Box()
        for ld in ((2, 1), (81, 1), (82, 1), (83, 1), (84, 1), (85, 1), (103, 1)):
            box += reg(ld).bbox()
    base = pya.Region(box).sized(-um(edge))
    for ld, d in (((2, 1), 1.6), ((41, 1), 1.6), (NW1RES, 0.6), (CT, 0.0),
                  (ESDIOE, 0.5), (SAB, 0.5), (DIODE, 0.5), (POLYRES, 0.5)):
        r = reg(ld)
        if not r.is_empty():
            base -= r.sized(um(d)) if d > 0 else r
    nw = reg(NW)
    nw.merge()
    if not nw.is_empty():
        d = um(0.3)
        base -= nw.edges().extended(d, d, d, d, True)
    podum = reg(PODUM)
    podum.merge()
    base -= podum.sized(um(cross))
    base -= reg(AADUM).sized(um(space))
    base.merge()
    cw = um(w)
    big = um(0.92)
    half = um(0.8)  # half the PODUM pitch (0.92 + 0.68)
    sites = set()
    for p in podum.each():
        b = p.bbox()
        if b.width() != big or b.height() != big:
            continue
        cx, cy = b.left + big // 2, b.bottom + big // 2
        for dx, dy in ((half, 0), (0, half), (half, half)):
            sites.add((cx + dx - cw // 2, cy + dy - cw // 2))
    cand = pya.Region([pya.Box(x, y, x + cw, y + cw) for x, y in sorted(sites)])
    cand.merged_semantics = False
    ok = cand.inside(base)
    # sites of different PODUM lattices (po_dummy picks the lattice origin per free polygon)
    # can come closer than AADUM_S_3: keep a site only if it is `space` from the kept ones
    out = cell.shapes(ly.layer(*AADUM))
    sp = um(space)
    hb = um(1.0)
    grid = {}
    for b in sorted((s.bbox() for s in ok.each()), key=lambda b: (b.bottom, b.left)):
        gx, gy = b.left // hb, b.bottom // hb
        clash = False
        for ix in (gx - 1, gx, gx + 1):
            for iy in (gy - 1, gy, gy + 1):
                for o in grid.get((ix, iy), ()):
                    if (o.left - b.right < sp and b.left - o.right < sp and
                            o.bottom - b.top < sp and b.bottom - o.top < sp):
                        clash = True
        if clash:
            continue
        out.insert(b)
        grid.setdefault((gx, gy), []).append(b)


MET1 = (81, 1)


def ring_tie(ly: "pya.Layout", cell: "pya.Cell", maxgap: float = 6.0, mingap: float = 1.0,
             enc: float = 0.12):
    """Reconnect p+ guard rings that sat on the top tap strip of the iovss track (2026-12-10).
    c4m-flexio ends that track at the bottom of the LevelDown active, so the guard rings of the
    secondary protection (schematic: iovss, no metal of their own to it) were tied by abutment of
    their AA / M1 to the top strip. With the end space of the strips (patch 0018,
    `acttracksegment_endspace`) the strip ends below the rings and they were connected through
    the substrate only (LVS SOFTCHK / Calibre "Stamping conflict in SCONNECT", netlists still
    matching). Here every C4MIO_GuardRing_P* whose bottom edge faces a full width p tap strip
    (AA + M1 + PP) `mingap` .. `maxgap` below gets an AA + M1 bridge over its width (PP with the
    strip's enclosure), only where the bridge area is empty on AA / M1 / CT and 0.1 um clear of PO / NW / dummies."""
    dbu = ly.dbu
    um = lambda v: int(round(v/dbu))
    def reg(ld):
        li = ly.find_layer(*ld)
        return pya.Region(cell.begin_shapes_rec(li)) if li is not None else pya.Region()
    act, m1, pp = reg(ACT).merged(), reg(MET1).merged(), reg(PP).merged()
    block = (reg(POLY) + reg((41, 2)) + reg(NW) + reg((2, 2))).merged()
    ct = reg(CT)
    rings = []
    it = pya.RecursiveInstanceIterator(ly, cell)
    while not it.at_end():
        ic = it.inst_cell()
        if ic.name.startswith("C4MIO_GuardRing_P"):
            rings.append(ic.bbox().transformed(it.trans() * it.inst_trans()))
        it.next()
    added = 0
    for rb in rings:
        rb = (act & pya.Region(rb)).bbox()  # the ring's AA (the cell box includes the PP)
        if rb.empty():
            continue
        probe = pya.Region(pya.Box(rb.left, rb.bottom - um(maxgap), rb.right, rb.bottom - 1))
        strips = [p.bbox() for p in (act & probe).each()]
        # the facing strip (a tap strip runs over the whole pad cell, the rings are < 10 um)
        cand = [s for s in strips if s.top < rb.bottom]
        if not cand:
            continue
        top = max(s.top for s in cand)
        if rb.bottom - top < um(mingap):  # abutting (as before the end space) or no strip gap
            continue
        full = [p.bbox() for p in act.interacting(pya.Region(pya.Box(rb.left, top - 1, rb.right, top))).each()
                if p.bbox().width() >= um(20.0)]
        if not full:
            continue
        br = pya.Box(rb.left, top, rb.right, rb.bottom)
        brr = pya.Region(br)
        inner = pya.Region(br.enlarged(-1, -1))
        if not (act & inner).is_empty() or not (m1 & inner).is_empty() \
                or not (ct & inner).is_empty() or not (block & brr.sized(um(0.1))).is_empty():
            continue
        cell.shapes(ly.layer(*ACT)).insert(br)
        cell.shapes(ly.layer(*MET1)).insert(br)
        cell.shapes(ly.layer(*PP)).insert(br.enlarged(um(enc), um(enc)))
        added += 1
    return added


def dens_enabled() -> bool:
    return os.environ.get("ICS55IO_DENS", "1") != "0"


def process_file(path: str, top: str):
    """Post process the GDS file of one top cell in place."""
    ly = pya.Layout()
    ly.read(path)
    if dens_enabled() and os.environ.get("ICS55IO_RING_TIE", "1") != "0":
        n = ring_tie(ly, ly.cell(top))
        if n:
            print("%s: %d guard ring(s) tied to the iovss tap strip" % (top, n))
    implant_fill(ly, ly.cell(top))
    # no dummy poly in the bond pad cell: it overlaps the pad cell by 1.5 um and has no AA of
    # its own to keep the dummies away from (chip fill under the pads is top metal only)
    if dens_enabled() and not top.endswith("Bondpad"):
        po_dummy(ly, ly.cell(top))
        if os.environ.get("ICS55IO_DENS_AA", "1") != "0":
            aa_dummy(ly, ly.cell(top))
    ly.write(path)
