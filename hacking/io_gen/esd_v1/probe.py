"""Scratch copy of the v1 IO GDS with ESDIOE (232;12) added. probe.py IN OUT mode
mode=dev : ESDIOE over every MOS active block with a gate W >= 15 um and SAB on a drain (bbox + 0.5 um)
mode=cell: ESDIOE over the whole bbox of every cell that has ESD1 (55;1) or such a block"""
import klayout.db as db, sys
src, out, mode = sys.argv[1:4]
ly = db.Layout(); ly.read(src)
L = lambda l, d: ly.layer(l, d)
E = L(232, 12)
for c in ly.each_cell():
    if not c.name.startswith('P65_1233_') or c.name == 'P65_1233_1P6M': continue
    AA = db.Region(c.begin_shapes_rec(L(2, 1))).merged()
    PO = db.Region(c.begin_shapes_rec(L(41, 1))).merged()
    SAB = db.Region(c.begin_shapes_rec(L(71, 1))).merged()
    ESD = db.Region(c.begin_shapes_rec(L(55, 1))).merged()
    boxes = []
    for aa in AA.each():
        g = (AA & PO) & db.Region(aa)
        if g.is_empty(): continue
        if max(max(b.bbox().width(), b.bbox().height()) for b in g.each()) < 15000: continue
        if ((db.Region(aa) - PO) & SAB).is_empty(): continue
        boxes.append(aa.bbox().enlarged(500, 500))
    if not boxes and ESD.is_empty(): continue
    if mode == 'dev':
        for b in boxes: c.shapes(E).insert(b)
    else:
        c.shapes(E).insert(c.bbox())
    print(c.name, mode, len(boxes), 'blocks')
ly.write(out)
