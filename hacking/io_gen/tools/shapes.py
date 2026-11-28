"""Unmerged shapes of one layer touching a box, with the cell they come from (debug).
klayout -b -r shapes.py -rd gds=F -rd cell=C -rd box=x1,y1,x2,y2 -rd layer=83/1"""
import pya
ly = pya.Layout(); ly.read(gds)
c = ly.cell(cell)
x1, y1, x2, y2 = (float(v) for v in box.split(","))
l, d = (int(v) for v in layer.split("/"))
li = ly.find_layer(l, d)
it = c.begin_shapes_rec_touching(li, pya.DBox(x1, y1, x2, y2))
while not it.at_end():
    s = it.shape()
    print(ly.cell(it.cell_index()).name, s.polygon.transformed(it.trans()).to_dtype(ly.dbu) if s.is_box() or s.is_polygon() or s.is_path() else s)
    it.next()
