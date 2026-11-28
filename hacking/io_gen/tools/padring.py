"""Small square pad ring from the generated cells (KLayout), plus its CDL netlist.

    python3 padring.py OUTDIR      (in the tools container; OUTDIR holds C4MIO_<cell>.gds/.cdl)

Four sides with two pads each, the four corners, a Bondpad under every pad cell. Writes
OUTDIR/C4MIO_PadRing.gds and OUTDIR/C4MIO_PadRing.cdl. Supply bond pads are labelled VDD,
VSS, IOVDD, IOVSS on T4M2 text (the decks find power pads by these names).
"""
import re
import sys

import klayout.db as db

out = sys.argv[1]
H, W = 180.0, 80.0  # cell height / width (ics55io/io.py)
SIDES = (  # bottom, right, top, left; two cells each, in counter clockwise order
    ("IOPadVss", "IOPadIn"),
    ("IOPadVdd", "IOPadOut4mA"),
    ("IOPadIOVss", "IOPadTriOut4mA"),
    ("IOPadIOVdd", "IOPadAnalog"),
)
SUPPLY = {"IOPadVss": "VSS", "IOPadVdd": "VDD", "IOPadIOVss": "IOVSS", "IOPadIOVdd": "IOVDD"}
names = sorted({c for s in SIDES for c in s} | {"Corner", "Bondpad"})

ly = db.Layout()
ly.dbu = 0.001
for n in names:
    ly.read(f"{out}/C4MIO_{n}.gds")
top = ly.create_cell("C4MIO_PadRing")
L = W*len(SIDES[0])  # length of the pad cells per side
dbu = ly.dbu


def place(name, rot, x, y, mirror=False):
    t = db.DCplxTrans(1.0, rot, mirror, x, y)
    top.insert(db.DCellInstArray(ly.cell(f"C4MIO_{name}").cell_index(), t))
    return t


# corners (Corner occupies -H .. 0, 0 .. H in its own coordinates)
place("Corner", 0, 0, 0)                      # bottom left
place("Corner", 180, L, 0, mirror=True)       # bottom right (MY = R180 + MX)
place("Corner", 180, L, L + 2*H)              # top right
place("Corner", 0, 0, L + 2*H, mirror=True)   # top left (MX)
# side cells: (rotation, origin of cell k)
side_trans = (
    lambda k: (0, W*k, 0.0),
    lambda k: (90, L + H, H + W*k),
    lambda k: (180, L - W*k, L + 2*H),
    lambda k: (270, -H, H + W*(k + 1)),
)
txt_li = ly.layer(103, 6)
insts = []
for side, cells in enumerate(SIDES):
    for k, name in enumerate(cells):
        rot, x, y = side_trans[side](k)
        t = place(name, rot, x, y)
        # bond pad: centre of the cell, T4M2 overlapping the pad pin (y 0 .. 3)
        tb = t*db.DCplxTrans(1.0, 0, False, W/2, 1.5 - 31.5)
        top.insert(db.DCellInstArray(ly.cell("C4MIO_Bondpad").cell_index(), tb))
        label = SUPPLY.get(name, f"PAD_{name}")
        c = tb*db.DPoint(0, 0)
        top.shapes(txt_li).insert(db.DText(label, db.DTrans(c.x, c.y)))
        insts.append((name, label))
ly.write(f"{out}/C4MIO_PadRing.gds")

# netlist: subcircuits of all cells (first definition wins), then the ring
subckts, order = {}, []
for n in names:
    text = open(f"{out}/C4MIO_{n}.cdl").read()
    for m in re.finditer(r"^\.subckt (\S+)(.*?)^\.ends\b.*?$", text, re.S | re.M | re.I):
        if m.group(1) not in subckts:
            subckts[m.group(1)] = m.group(0)
            order.append(m.group(1))
ports = {}
for n in names:
    m = re.search(rf"^\.subckt C4MIO_{n} (.*)$", open(f"{out}/C4MIO_{n}.cdl").read(), re.M)
    ports[n] = m.group(1).split()
lines = []
ext = ["VSS", "VDD", "IOVSS", "IOVDD"]
for i, (name, label) in enumerate(insts):
    conn = []
    for p in ports[name]:
        if p in ("vss", "vdd", "iovss", "iovdd"):
            conn.append(p.upper())
        else:
            net = label if p == "pad" else f"{p}_{name}"
            conn.append(net)
            if net not in ext:
                ext.append(net)
    lines.append(f"X{i} {' '.join(conn)} C4MIO_{name}")
    pad = SUPPLY.get(name, label)
    lines.append(f"XBP{i} {pad} C4MIO_Bondpad")
for i in range(4):
    lines.append(f"XC{i} VSS VDD IOVSS IOVDD C4MIO_Corner")
with open(f"{out}/C4MIO_PadRing.cdl", "w") as f:
    f.write("* C4MIO_PadRing: hacking/io_gen/tools/padring.py\n")
    for n in order:
        f.write(subckts[n] + "\n\n")
    f.write(f".subckt C4MIO_PadRing {' '.join(ext)}\n" + "\n".join(lines) + "\n.ends C4MIO_PadRing\n")
print("wrote", f"{out}/C4MIO_PadRing.gds", len(insts), "pad cells")
