#!/usr/bin/env python3
"""Density filler cells FILLDENS{4,8,16,32,64}<sfx> for the 9-track vendor libraries and the
generated libraries (the port of density_fill.py, which made them for the 7-track libraries).

  python3 density_fill9.py [--lib LIB ...] [--root DIR]
      (KLayout python module needed: run in the tools container, after install.sh)

  LIB: ICsprout55_9TSVT_basic ICsprout55_9THVT_basic ICsprout55_9TLVT_basic ics55t9 ics55t7
       (default: all five)

Why: LibreLane puts filler cells on every free site of the standard cell rows, and dummy AA / PO
cannot be placed inside the rows (AADUM / PODUM: 0.3 from the NW boundary, 0.8 - 1.6 from AA and
PO), so the poly density of the core (PO_D_2 >= 20 % in every 100 um window, PO_D_1 >= 14 %
globally) comes from the cells. The vendor 9-track FILL* cells have 5 - 17 % PO (FILL4 14 %), the
generated FILL* none, so filled core rows stay near 15 % PO.

Each cell is the library's FILL1 stretched to the width (rails, NW, NP / PP, boundary 351/12, the
same as the library's FILL<n>; in the 9-track libraries also the vendor texts), without its AA / PO,
plus per 4 sites (0.8 um, cell coordinates, NW boundary at y = nw), see unit_shapes():
  - two vertical field poly lines, outer edges x 0.08 and 0.72, y 0.06 .. h-0.06 (0.13 wide in the
    9-track libraries, 0.10 in ics55t7: no PO_S_2 wide spacing, above the PO_S_9 line-end width),
    joined by a 0.13 bar on the NW boundary (y nw +- 0.065): an H, no enclosed area, never over AA
    (no gate, no device). Every usable cell keeps its PO >= 0.06 from the cell sides and from the
    top / bottom edge, so the lines are >= 0.14 from any neighbour poly: PO_S_9 (dense line end:
    a neighbour's 0.06 line end with poly < 0.14 opposite and beside it) and PO_S_2 (0.18 to the
    wide poly of OR3X4 / OR4X4 ...) were found at 0.06 (first version);
  - floating AA of the well's own type: N+ (under NP) up to nw-0.15 (ACT_S_5 to NW), P+ (under PP)
    from nw+0.15 (ACT_EN_2), 0.085 from the poly bar and 0.05 (PO_S_11) from the lines. Same type
    diffusion is no junction and no device (the vendor FILL4 / FILL8 carry the same floating AA).
  Densities (cell area): 9-track and ics55t9 (h 1.8, nw 0.84) PO 33.8 % / AA 21.4 %; ics55t7
  (h 1.4, nw 0.67) PO 28.0 % / AA 25.5 %.

Writes stdcell_fixed/<lib>/filldens/<lib>_filldens.{gds,lef,cdl,spice}: the CDL has the pins of
the library's FILL cells (vendor 9-track: VDD VSS VNW VPW), the spice the netgen reference pins
(VDD VSS, the well pins tied as in install.sh). install.sh / the fork's `make openpdk` copy them into
libs.ref and the PDK config.tcl adds them to CELL_GDS / CELL_LEFS / CELL_CDLS / CELL_SPICE_MODELS.
"""
import argparse
import gzip
import os
import re
import shutil
import tempfile

try:
    import klayout.db as db
except ImportError:
    import pya as db

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
LIBS_REF = os.path.join(REPO, "icsprout55", "libs.ref")

WIDTHS = [4, 8, 16, 32, 64]  # sites
SITE = 0.2
UNIT = 0.8                   # one AA column + two PO lines
AA_L, PO_L, BND_L = (2, 1), (41, 1), (351, 12)

VENDOR = {"ICsprout55_9T%sVT_basic" % v: "_9T%sVT" % v for v in "SHL"}
GENERATED = ["ics55t9", "ics55t7"]


def lib_spec(lib):
    """(suffix, gds source, lef source, CDL pins, spice pins)."""
    if lib in VENDOR:
        d = os.path.join(LIBS_REF, lib)
        return (VENDOR[lib], os.path.join(d, "gds", lib + ".gds"), os.path.join(d, "lef", lib + ".lef"),
                "VDD VSS VNW VPW", "VDD VSS")
    if lib in GENERATED:
        d = os.path.join(REPO, "stdcell_gen", lib)
        return ("", os.path.join(d, "gds", lib + ".gds.gz"), os.path.join(d, "lef", lib + ".lef"),
                "VDD VSS", "VDD VSS")
    raise SystemExit("unknown library " + lib)


def name(n, sfx):
    return "FILLDENS%d%s" % (n, sfx)


def unit_shapes(h, nw):
    """(AA boxes, PO boxes) of one 0.8 um unit, um.

    9-track (h 1.8): PO lines 0.13 wide, AA 0.2 from the top / bottom edge (as the vendor FILL4).
    ics55t7 (h 1.4): its cells have little AA (ACT_D_1 >= 20 %, ACT_D_4 >= 25 % globally), so
    0.10 wide PO lines (still above the PO_S_9 line-end width) and a wider AA, 0.13 from the top /
    bottom edge (the generated cells keep their AA 0.2 and their PO 0.06 from it: ACT_S_2 0.33,
    PO_S_11 0.19).
    """
    if h > 1.6:
        pw, aax, aay = 0.13, (0.26, 0.54), 0.20
    else:
        pw, aax, aay = 0.10, (0.23, 0.57), 0.13
    x1, x2 = 0.08, 0.72  # outer edges of the two lines: 0.14 from any neighbour poly (PO_S_9)
    aa = [(aax[0], aay, aax[1], nw - 0.15), (aax[0], nw + 0.15, aax[1], h - aay)]
    po = [(x1, 0.06, x1 + pw, h - 0.06), (x2 - pw, 0.06, x2, h - 0.06),
          (x1 + pw, nw - 0.065, x2 - pw, nw + 0.065)]
    return aa, po


def stretch(poly, dx, xmid):
    """Polygon of the 1-site filler with every point right of xmid moved by dx."""
    pts = [db.Point(p.x + dx if p.x > xmid else p.x, p.y) for p in poly.each_point_hull()]
    return db.Polygon(pts)


def make_gds(src_path, out_path, sfx):
    src = db.Layout()
    if src_path.endswith(".gz"):
        tmp = tempfile.NamedTemporaryFile(suffix=".gds", delete=False)
        with gzip.open(src_path, "rb") as f:
            shutil.copyfileobj(f, tmp)
        tmp.close()
        src.read(tmp.name)
        os.remove(tmp.name)
    else:
        src.read(src_path)
    f1 = src.cell("FILL1" + sfx)
    if f1 is None:
        raise SystemExit("%s: no FILL1%s" % (src_path, sfx))
    dbu = src.dbu
    bnd = f1.bbox_per_layer(src.find_layer(*BND_L))
    if bnd.width() != round(SITE / dbu):
        raise SystemExit("FILL1%s is not one site wide" % sfx)
    h = bnd.height() * dbu
    # NW boundary inside the row: bottom edge of the well (layer 9/1)
    nwr = db.Region(f1.shapes(src.find_layer(9, 1)))
    nw = nwr.bbox().bottom * dbu
    aa_u, po_u = unit_shapes(h, nw)

    ly = db.Layout()
    ly.dbu = dbu
    skip = {src.find_layer(*AA_L), src.find_layer(*PO_L)}
    dens = {}
    for n in WIDTHS:
        c = ly.create_cell(name(n, sfx))
        dx = round((n - 1) * SITE / dbu)
        xmid = bnd.center().x
        for li in src.layer_indexes():
            if li in skip:
                continue
            tl = ly.layer(src.get_info(li))
            for s in f1.shapes(li).each():
                if s.is_text():
                    c.shapes(tl).insert(s.text)
                elif s.is_box() or s.is_polygon() or s.is_path():
                    c.shapes(tl).insert(stretch(s.polygon, dx, xmid))
        aa, po = ly.layer(*AA_L), ly.layer(*PO_L)
        for k in range(int(round(n * SITE / UNIT))):
            ox = k * UNIT
            for x1, y1, x2, y2 in aa_u:
                c.shapes(aa).insert(db.DBox(x1 + ox, y1, x2 + ox, y2))
            for x1, y1, x2, y2 in po_u:
                c.shapes(po).insert(db.DBox(x1 + ox, y1, x2 + ox, y2))
        area = n * SITE * h
        dens[n] = tuple(db.Region(c.shapes(l)).merged().area() * dbu * dbu / area for l in (aa, po))
    ly.write(out_path)
    return h, nw, dens


def make_lef(src_text, sfx):
    """LEF macros: the library's FILL1 macro renamed and widened (rails, well pins as they are)."""
    m = re.search(r"(?m)^MACRO FILL1%s\s*\n.*?^END FILL1%s\s*$" % (sfx, sfx), src_text, flags=re.S)
    if not m:
        raise SystemExit("no MACRO FILL1%s" % sfx)
    tmpl = m.group(0)
    out = ["VERSION 5.8 ;", 'BUSBITCHARS "[]" ;', 'DIVIDERCHAR "/" ;', ""]
    for n in WIDTHS:
        w = n * SITE
        t = re.sub(r"\bFILL1%s\b" % sfx, name(n, sfx), tmpl)
        t = re.sub(r"SIZE\s+0?\.20*\s+BY", "SIZE %.3f BY" % w, t)

        def rect(mo):
            v = [float(x) for x in mo.group(1).split()]
            v = [x + (w - SITE) if i % 2 == 0 and x > SITE / 2 else x for i, x in enumerate(v)]
            return "RECT " + " ".join("%.3f" % x for x in v) + " ;"
        t = re.sub(r"RECT\s+([-\d.\s]+?)\s*;", rect, t)
        if "SIZE %.3f BY" % w not in t:
            raise SystemExit("SIZE of FILL1%s not replaced" % sfx)
        out += [t, ""]
    out.append("END LIBRARY")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lib", action="append", help="library (default: all five)")
    ap.add_argument("--root", default=os.path.join(REPO, "stdcell_fixed"))
    a = ap.parse_args()
    for lib in a.lib or (list(VENDOR) + GENERATED):
        sfx, gds, lef, cdl_pins, spice_pins = lib_spec(lib)
        o = os.path.join(a.root, lib, "filldens")
        os.makedirs(o, exist_ok=True)
        h, nw, dens = make_gds(gds, os.path.join(o, lib + "_filldens.gds"), sfx)
        with open(lef) as f:
            text = make_lef(f.read(), sfx)
        with open(os.path.join(o, lib + "_filldens.lef"), "w") as f:
            f.write(text)
        hdr = "* density filler cells (hacking/stdcell_fix/density_fill9.py): no devices\n"
        for ext, pins in (("cdl", cdl_pins), ("spice", spice_pins)):
            with open(os.path.join(o, "%s_filldens.%s" % (lib, ext)), "w") as f:
                f.write(hdr)
                for n in WIDTHS:
                    f.write(".SUBCKT %s %s\n*.PININFO %s\n.ENDS\n\n"
                            % (name(n, sfx), pins, " ".join(p + ":B" for p in pins.split())))
        print("%s (h %.2f, nw %.3f) -> %s" % (lib, h, nw, o))
        for n in WIDTHS:
            print("  %-22s AA %.1f %%  PO %.1f %%" % (name(n, sfx), 100 * dens[n][0], 100 * dens[n][1]))


if __name__ == "__main__":
    main()
