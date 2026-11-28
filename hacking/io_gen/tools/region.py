"""Print the merged polygons of every layer of CELL inside a box (debug helper).
klayout -b -r region.py -rd gds=F -rd cell=C -rd box=x1,y1,x2,y2 [-rd layers=2/1,53/1]"""
import pya

ly = pya.Layout()
ly.read(gds)
c = ly.cell(cell)
x1, y1, x2, y2 = (float(v) for v in box.split(","))
b = pya.Region(pya.DBox(x1, y1, x2, y2).to_itype(ly.dbu))
want = None
try:
    want = set(layers.split(","))
except NameError:
    pass
for li in ly.layer_indexes():
    info = ly.get_info(li)
    key = f"{info.layer}/{info.datatype}"
    if want and key not in want:
        continue
    r = (pya.Region(c.begin_shapes_rec(li)) & b).merged()
    if r.is_empty():
        continue
    polys = [p.to_dtype(ly.dbu) for p in r.each()]
    print(f"{key}: {len(polys)}")
    for p in polys[:12]:
        print("   ", str(p)[:150])
