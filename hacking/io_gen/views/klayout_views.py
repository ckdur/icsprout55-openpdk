"""GDS library and LEF of the ics55io IO cells (KLayout batch script, tools container).

    klayout -b -r klayout_views.py -rd src=DIR -rd cells=A,B,... -rd gds=OUT.gds -rd lef=OUT.lef
            -rd json=OUT.json

src: generator output (work/out/<tag>, one post-processed GDS per cell). Steps:
- one library GDS: the per cell files merged (subcells of the same name are taken once and checked
  to be identical: the flattened geometry of every top cell is XORed against its source file);
  Corner and Bondpad moved so that their lower left corner is the origin (LEF convention);
- LEF: SITE ics55io_site (1 x 180 um: the narrowest filler) and ics55io_corner_site (180 x 180),
  one MACRO per cell. PINs from the pin shapes (datatype 6) under the labels of the generator,
  OBS = the remaining metal geometry of MET1..MET5, T4M2 (exact shapes as rectangles) and the
  cuts VIA1..VIA4, T4V2 within 10 um of the core side edge (where the core pins are). Antenna data of the signal pins from a net extraction of the layout
  (ANTENNAGATEAREA = gate area (poly over active) on the pin net, ANTENNADIFFAREA = source /
  drain and diode active on the net);
- json: per cell size, pins with layers and the antenna numbers (for the README and checks).
"""
import json as _json
import os

import pya

src_dir = src  # noqa: F821 (klayout -rd)
cell_names = cells.split(",")  # noqa: F821
out_gds = gds  # noqa: F821
out_lef = lef  # noqa: F821
out_json = json  # noqa: F821

H = 180.0          # cell height of the frame (c4m-flexio IOFrameSpecification cell_height)
IO_W = 80.0        # IO cell width (monocell_width)
GRID = 0.005       # tech grid: FillerN is N * GRID wide (c4m-flexio filler naming)
SITE_W = 1.0       # narrowest filler (Filler200)
CUT_BAND = 10.0    # cut layer OBS only this far from the core side edge

METALS = {(81, 1): "MET1", (82, 1): "MET2", (83, 1): "MET3", (84, 1): "MET4", (85, 1): "MET5",
          (103, 1): "T4M2"}
PINS = {(81, 6): "MET1", (82, 6): "MET2", (83, 6): "MET3", (84, 6): "MET4", (85, 6): "MET5",
        (103, 6): "T4M2"}
CUTS = {(91, 1): "VIA1", (92, 1): "VIA2", (93, 1): "VIA3", (94, 1): "VIA4", (113, 1): "T4V2"}
LEF_ORDER = ["MET1", "VIA1", "MET2", "VIA2", "MET3", "VIA3", "MET4", "VIA4", "MET5", "T4V2", "T4M2"]

SUPPLY = {"vdd": "POWER", "iovdd": "POWER", "vss": "GROUND", "iovss": "GROUND"}


def short(name):
    return name[len("C4MIO_"):]


def size_of(name):
    n = short(name)
    if n.startswith("IOPad"):
        return IO_W, H
    if n.startswith("Filler"):
        return int(n[len("Filler"):])*GRID, H
    if n == "Corner":
        return H, H
    if n == "Bondpad":
        return 63.0, 63.0
    raise ValueError(name)


def shift_of(name):
    n = short(name)
    if n == "Corner":
        return pya.DTrans(H, 0.0)       # generator: x -180 .. 0
    if n == "Bondpad":
        return pya.DTrans(31.5, 31.5)   # generator: centred on the origin
    return pya.DTrans()


# ---------------------------------------------------------------------------- GDS
lib = pya.Layout()
lib.dbu = 0.001
opt = pya.LoadLayoutOptions()
opt.cell_conflict_resolution = pya.LoadLayoutOptions.SkipNewCell
for name in cell_names:
    lib.read(os.path.join(src_dir, f"{name}.gds"), opt)
for name in cell_names:
    c = lib.cell(name)
    t = shift_of(name)
    if t != pya.DTrans():
        c.transform(t)
# drop top cells that are not library cells (none expected)
lib.write(out_gds)

# identity check: flattened geometry of every cell == its source file (shifted)
bad = []
for name in cell_names:
    ref = pya.Layout()
    ref.read(os.path.join(src_dir, f"{name}.gds"))
    rc = ref.cell(name)
    lc = lib.cell(name)
    t = shift_of(name)
    for li in ref.layer_indexes():
        info = ref.get_info(li)
        lj = lib.find_layer(info.layer, info.datatype)
        a = pya.Region(rc.begin_shapes_rec(li)).transformed(
            pya.ICplxTrans(t.to_itype(ref.dbu)))
        b = pya.Region(lc.begin_shapes_rec(lj)) if lj is not None else pya.Region()
        x = a ^ b
        if not x.is_empty():
            bad.append(f"{name} {info}: {x.area()} dbu^2 differ")
if bad:
    raise RuntimeError("merged GDS differs from the cell files:\n" + "\n".join(bad))


# ---------------------------------------------------------------------------- LEF
def li(layout, ld):
    return layout.find_layer(*ld)


def rects(region):
    """Manhattan region -> list of DBox (horizontal slabs)."""
    out = []
    for p in region.merged().each():
        for t in p.decompose_trapezoids(pya.Polygon.TD_htrapezoids):
            b = t.bbox()
            out.append(b)
    return out


def fmt(v):
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


def pin_shapes(c):
    """{pin name: {lef layer: Region}} from the labels on the pin layers."""
    pins = {}
    for ld, lname in PINS.items():
        i = li(lib, ld)
        if i is None:
            continue
        reg = pya.Region(c.shapes(i))
        texts = [s for s in c.shapes(i).each() if s.is_text()]
        polys = list(reg.merged().each())
        for t in texts:
            pt = t.text.trans.disp
            for p in polys:
                if p.inside(pt) or p.bbox().contains(pt):
                    pins.setdefault(t.text_string, {}).setdefault(lname, pya.Region())
                    pins[t.text_string][lname].insert(p)
    for p in pins.values():
        for k in p:
            p[k].merge()
    return pins


def antenna(c, nets):
    """Gate and diffusion area (um^2) connected to the labelled nets of top cell c."""
    l2n = pya.LayoutToNetlist(pya.RecursiveShapeIterator(lib, c, []))

    def mk(ld):
        i = lib.find_layer(*ld)
        if i is None:
            return l2n.make_layer(f"e{ld[0]}_{ld[1]}")
        return l2n.make_layer(i, f"l{ld[0]}_{ld[1]}")

    def flat(ld):
        i = lib.find_layer(*ld)
        return pya.Region(c.begin_shapes_rec(i)) if i is not None else pya.Region()

    aa, po, ct, pres = mk((2, 1)), mk((41, 1)), mk((72, 1)), mk((41, 4))
    pw = po - pres
    l2n.register(pw, "pw")
    sd = aa - pw
    l2n.register(sd, "sd")
    gate_flat = (flat((41, 1)) - flat((41, 4))) & flat((2, 1))
    layers = {ld: mk(ld) for ld in list(METALS) + list(CUTS)}
    l2n.connect(pw)
    l2n.connect(sd)
    l2n.connect(pw, ct)
    l2n.connect(sd, ct)
    l2n.connect(ct, layers[(81, 1)])
    chain = [(81, 1), (91, 1), (82, 1), (92, 1), (83, 1), (93, 1), (84, 1), (94, 1), (85, 1),
             (113, 1), (103, 1)]
    for r in layers.values():
        l2n.connect(r)
    for a, b in zip(chain, chain[1:]):
        l2n.connect(layers[a], layers[b])
    for ld in PINS:
        i = lib.find_layer(*ld)
        if i is not None:
            t = l2n.make_text_layer(i, f"t{ld[0]}")
            l2n.connect(layers[(ld[0], 1)], t)
    l2n.extract_netlist()
    top = l2n.netlist().circuit_by_name(c.name)
    res = {}
    for n in nets:
        net = top.net_by_name(n) if top is not None else None
        if net is None:
            continue
        ga = (l2n.shapes_of_net(net, pw, True) & gate_flat).area()
        da = l2n.shapes_of_net(net, sd, True).area()
        res[n] = (ga*lib.dbu*lib.dbu, da*lib.dbu*lib.dbu)
    return res


lef_lines = [
    "VERSION 5.8 ;", 'BUSBITCHARS "[]" ;', 'DIVIDERCHAR "/" ;', "",
    "# ics55io: IO cells generated with c4m-flexio for ICsprout 55 nm (hacking/io_gen).",
    "# EXPERIMENTAL: not silicon proven, not ESD / latch-up qualified.", "",
    "SITE ics55io_site", "  CLASS PAD ;", "  SYMMETRY X Y R90 ;",
    f"  SIZE {fmt(SITE_W)} BY {fmt(H)} ;", "END ics55io_site", "",
    "SITE ics55io_corner_site", "  CLASS PAD ;", "  SYMMETRY X Y R90 ;",
    f"  SIZE {fmt(H)} BY {fmt(H)} ;", "END ics55io_corner_site", "",
]
info = {}
for name in cell_names:
    c = lib.cell(name)
    n = short(name)
    w, h = size_of(name)
    if n.startswith("IOPad"):
        if n in ("IOPadVdd", "IOPadIOVdd", "IOPadVss", "IOPadIOVss"):
            cls = "PAD POWER"
        elif n == "IOPadIn":
            cls = "PAD INPUT"
        elif n.startswith("IOPadOut"):
            cls = "PAD OUTPUT"
        else:
            cls = "PAD INOUT"
        site = "ics55io_site"
    elif n.startswith("Filler"):
        cls, site = "PAD SPACER", "ics55io_site"
    elif n == "Corner":
        cls, site = "ENDCAP BOTTOMLEFT", "ics55io_corner_site"
    else:  # Bondpad: placed by place_bondpad, outside the IO rows
        cls, site = "COVER", None
    pins = pin_shapes(c)
    sig = [p for p in pins if p not in SUPPLY]
    ant = antenna(c, sig) if sig else {}
    lef_lines += [f"MACRO {name}", f"  CLASS {cls} ;", "  ORIGIN 0 0 ;", f"  FOREIGN {name} 0 0 ;",
                  f"  SIZE {fmt(w)} BY {fmt(h)} ;", "  SYMMETRY X Y R90 ;"]
    if site:
        lef_lines.append(f"  SITE {site} ;")
    cinfo = {"size": [w, h], "class": cls, "pins": {}}
    for pname in sorted(pins):
        shapes = pins[pname]
        if pname in SUPPLY:
            direction, use = "INOUT", SUPPLY[pname]
        elif pname == "pad":
            direction = {"PAD INPUT": "INPUT", "PAD OUTPUT": "OUTPUT"}.get(cls, "INOUT")
            if n.startswith("IOPadTriOut"):
                direction = "OUTPUT TRISTATE"
            use = "ANALOG" if n == "IOPadAnalog" else "SIGNAL"
        elif pname in ("c2p", "c2p_en"):
            direction, use = "INPUT", "SIGNAL"
        elif pname == "p2c":
            direction, use = "OUTPUT", "SIGNAL"
        else:  # padres (analog core side)
            direction, use = "INOUT", "ANALOG"
        lef_lines += [f"  PIN {pname}", f"    DIRECTION {direction} ;", f"    USE {use} ;"]
        if pname in SUPPLY:
            lef_lines.append("    SHAPE ABUTMENT ;")
        if pname in ant:
            ga, da = ant[pname]
            for lname in ("MET1", "MET2", "MET3", "MET4", "MET5", "T4M2"):
                if ga > 0:
                    lef_lines.append(f"    ANTENNAGATEAREA {ga:.4f} LAYER {lname} ;")
            for lname in ("MET1", "MET2", "MET3", "MET4", "MET5", "T4M2"):
                if da > 0:
                    lef_lines.append(f"    ANTENNADIFFAREA {da:.4f} LAYER {lname} ;")
        lef_lines.append("    PORT")
        players = []
        for lname in LEF_ORDER:
            if lname not in shapes:
                continue
            players.append(lname)
            lef_lines.append(f"      LAYER {lname} ;")
            for b in rects(shapes[lname]):
                d = b.to_dtype(lib.dbu)
                lef_lines.append(f"        RECT {fmt(d.left)} {fmt(d.bottom)} {fmt(d.right)} {fmt(d.top)} ;")
        lef_lines += ["    END", f"  END {pname}"]
        cinfo["pins"][pname] = {"direction": direction, "use": use, "layers": players,
                                "antenna_gate_um2": ant.get(pname, (0, 0))[0],
                                "antenna_diff_um2": ant.get(pname, (0, 0))[1]}
    # OBS: all metal / cut geometry that is not a pin shape
    allpins = {}
    for shapes in pins.values():
        for lname, r in shapes.items():
            allpins.setdefault(lname, pya.Region())
            allpins[lname] += r
    obs = []
    for lname in LEF_ORDER:
        ld = next((k for k, v in {**METALS, **CUTS}.items() if v == lname))
        i = li(lib, ld)
        if i is None:
            continue
        r = pya.Region(c.begin_shapes_rec(i)).merged()
        pi = li(lib, (ld[0], 6))
        if lname in allpins:
            r -= allpins[lname]
        if lname in CUTS.values():
            # cuts only near the core side, where the router reaches the core pins (the metal
            # OBS covers them elsewhere; the full cut geometry is >150000 rectangles)
            band = pya.Box(0, int((h - CUT_BAND)/lib.dbu), int(w/lib.dbu), int((h + 1)/lib.dbu))
            r &= pya.Region(band)
        if r.is_empty():
            continue
        obs.append(f"    LAYER {lname} ;")
        for b in rects(r):
            d = b.to_dtype(lib.dbu)
            obs.append(f"      RECT {fmt(d.left)} {fmt(d.bottom)} {fmt(d.right)} {fmt(d.top)} ;")
    if obs:
        lef_lines += ["  OBS", *obs, "  END"]
    lef_lines += [f"END {name}", ""]
    info[name] = cinfo
lef_lines.append("END LIBRARY")
open(out_lef, "w").write("\n".join(lef_lines) + "\n")
open(out_json, "w").write(_json.dumps(info, indent=1))
print(f"wrote {out_gds}, {out_lef} ({len(cell_names)} cells)")
