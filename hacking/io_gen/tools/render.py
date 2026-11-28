"""Render a cell (or a box of it) to PNG for debugging.
klayout -b -r render.py -rd gds=F -rd cell=C -rd out=X.png [-rd box=x1,y1,x2,y2] [-rd layers=2/1,9/1]"""
import pya

colors = {
    "2/1": 0x00cc00, "9/1": 0x8888ff, "28/1": 0xffaa00, "41/1": 0xff0000, "41/4": 0xff88ff,
    "52/1": 0x00ffff, "53/1": 0xffff00, "71/1": 0x888888, "72/1": 0x000000, "81/1": 0x0000ff,
    "82/1": 0xff00ff, "83/1": 0x00aaaa, "84/1": 0xaa5500, "85/1": 0x55aa00, "103/1": 0x5555ff,
    "121/1": 0xff5555, "122/1": 0xaaaaaa, "191/12": 0xff0088, "91/1": 0x222222,
}
lv = pya.LayoutView()
lv.set_config("background-color", "#ffffff")
lv.set_config("grid-visible", "false")
lv.load_layout(gds, True)
ly = lv.cellview(0).layout()
lv.select_cell(ly.cell(cell).cell_index(), 0)
want = None
try:
    want = set(layers.split(","))
except NameError:
    pass
lv.clear_layers()
for li in ly.layer_indexes():
    info = ly.get_info(li)
    key = f"{info.layer}/{info.datatype}"
    if want and key not in want:
        continue
    if key not in colors and want is None:
        continue
    lp = pya.LayerPropertiesNode()
    lp.source = f"{info.layer}/{info.datatype}@1"
    col = colors.get(key, 0x444444)
    lp.fill_color = col
    lp.frame_color = col
    lp.dither_pattern = 5
    lv.insert_layer(lv.end_layers(), lp)
lv.max_hier()
try:
    x1, y1, x2, y2 = (float(v) for v in box.split(","))
    lv.zoom_box(pya.DBox(x1, y1, x2, y2))
except NameError:
    lv.zoom_fit()
lv.save_image(out, 1400, 1400)
