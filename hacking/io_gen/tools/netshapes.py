"""Bounding boxes per layer of layout nets in a KLayout LVS database (debug).
python3 netshapes.py CELL.lvsdb [NETNAME]"""
import sys
import klayout.db as db

l = db.LayoutVsSchematic()
l.read(sys.argv[1])
nl = l.netlist()
want = sys.argv[2] if len(sys.argv) > 2 else None
dbu = l.internal_layout().dbu
for top in nl.each_circuit_top_down():
    for net in top.each_net():
        name = net.expanded_name()
        if want and want != name:
            continue
        print(top.name, "net", name, "terminals", net.terminal_count(), "pins", net.pin_count())
        for ln in l.layer_names():
            li = l.layer_by_name(ln)
            r = l.shapes_of_net(net, li, True)
            if not r.is_empty():
                print(f"  {ln:20s} n={r.count():5d} bbox={r.bbox().to_dtype(dbu)}")
    break
