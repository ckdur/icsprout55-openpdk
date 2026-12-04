# routing-only GDS of a DEF (tech LEF only: cell instances stay empty), every wire / via shape
# labelled with its net name (text on the .6 datatype of its metal)
import sys, klayout.db as db
deff, techlef, mapf, out = sys.argv[1:5]
opt = db.LoadLayoutOptions()
c = opt.lefdef_config
c.map_file = mapf
c.read_lef_with_def = False
c.lef_files = [techlef]
c.produce_net_names = True
c.net_property_name = 1
c.produce_cell_outlines = False
c.produce_obstructions = False
c.produce_blockages = False
c.produce_pins = True
c.produce_via_geometry = True
c.produce_labels = False
ly = db.Layout()
ly.read(deff, opt)
top = ly.top_cell()
# empty cells = the standard cells (no LEF macros read); flatten the rest (vias)
for inst in list(top.each_inst()):
    if inst.cell.bbox().empty():
        inst.delete()
top.flatten(-1, True)
mets = {81: 6, 82: 6, 83: 6, 84: 6, 85: 6, 103: 6, 123: 6}
n = 0
for li in ly.layer_indexes():
    info = ly.get_info(li)
    if info.layer in mets and info.datatype == 1:
        tl = ly.layer(info.layer, 6)
        for s in top.shapes(li).each():
            name = s.property(1)
            if name is None or not s.is_box() and not s.is_polygon() and not s.is_path():
                continue
            c = s.bbox().center()
            top.shapes(tl).insert(db.Text(str(name), db.Trans(c)))
            n += 1
for li in ly.layer_indexes():   # drop the net properties
    for s in top.shapes(li).each():
        s.prop_id = 0
so = db.SaveLayoutOptions()
so.select_cell(top.cell_index())
ly.write(out, so)
print("labels", n, "layers", [str(ly.get_info(li)) for li in ly.layer_indexes()])
