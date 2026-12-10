#!/usr/bin/env python3
"""Evaluate the vendor Calibre xRC capacitance models on canonical structures and
compare them with our FasterCap solutions (= the OpenRCX rules, which are written
from them) and with the vendor StarRC CAPTAB.

Structure: three parallel lines of drawn width w at drawn spacing s on metal m,
nothing but the substrate below and nothing above (OpenRCX "OVER 0", CSV rows
m,0,0), centre line evaluated; plus the isolated line.  Everything is printed in
fF per drawn um (the deck runs with PEX MAGNIFY 0.9: geometry and length are
shrunk before the models are evaluated; the CSV is fF/um of physical length).

Usage: corr_cap.py [--corner TYP] [--decks DIR] [--csv generate_rcx_rules/solutions]
                   [--captab hacking/decrypted_output] [--summary]
Prints numbers only (no deck text).
"""

import argparse
import csv
import math
import os
import statistics
import sys

H = os.path.dirname(os.path.abspath(__file__))
R = os.path.abspath(os.path.join(H, "..", ".."))
sys.path.insert(0, H)
import xrcdeck  # noqa: E402

SHRINK = 0.9
METALS = [(1, "M1", 0.09), (2, "M2", 0.10), (3, "M3", 0.10), (4, "M4", 0.10), (5, "M5", 0.10), (6, "TM", 0.40)]
CAPTAB_FILE = {"TYP": "Typ", "Cbest": "Cbest", "Cworst": "Cworst", "RCbest": "Rcbest", "RCworst": "Rcworst"}
BIG = 1.0e4


def models_for(deck, lay):
    full = "XCALIBRATE__" + lay
    plate = fringe = near = None
    for m in deck.models:
        c = m["comment"]
        h = m["hdr"]
        if not (c.endswith("ultra_base," + full) or c.endswith("ultra_base," + lay)):
            continue
        if h[:3] == ["CAPACITANCE", "INTRINSIC", "PLATE"] and h[3] == full:
            plate = m
        elif h[:3] == ["CAPACITANCE", "INTRINSIC", "FRINGE"] and h[3] == full:
            fringe = m
        elif h[:2] == ["CAPACITANCE", "NEARBODY"] and h[2] == full and len([x for x in h if x.startswith("XCAL")]) == 1:
            near = m
    return plate, fringe, near


def geom(w, s, L, thick, wn=None):
    """Edge context: neighbour at s (s <= 0: none), the line behind at s too."""
    wn = w if wn is None else wn
    g = {
        "width": w, "width1": w, "width2": wn, "length": L, "area": w * L,
        "distance": s if s > 0 else 0.0,
        "distance_behind": (w + s) if s > 0 else BIG,
        "distance2": 0.0, "distance3": 0.0, "distance2_behind": BIG,
        "radius_up": BIG, "radius_down": BIG, "radius_up_behind": BIG, "radius_down_behind": BIG,
        "inside_up": 0.0, "inside_down": 0.0, "enclose": BIG,
        "same_net": 0.0, "length_shield": 0.0, "distance_shield": 0.0, "mask_offset": -1.0,
        "thickness1": thick, "thickness": thick, "corner_index": 0.0, "upper_loading": 0.0,
        "wire_width": 0.0,
    }
    return g


def deck_point(deck, mods, lay, w_d, s_d):
    plate, fringe, near = mods
    full = "XCALIBRATE__" + lay
    thick = deck.lookup1("NOM_THICKNESS", full, 0, -1, -1) or 0.0
    w, L = w_d * SHRINK, 1.0 * SHRINK
    s = s_d * SHRINK if s_d else 0.0
    maxd = deck.vars.get("MAXDISTANCE_" + full, BIG)
    se = s if (s and s <= maxd) else 0.0
    cp, _ = deck.evaluate(plate, geom(w, se, L, thick))
    cf, _ = deck.evaluate(fringe, geom(w, se, L, thick))
    cc = 0.0
    if se > 0:
        cc, _ = deck.evaluate(near, geom(w, se, L, thick))
    return {"cg": cp + 2 * cf, "cc": cc, "plate": cp, "fringe": cf, "maxd_drawn": maxd / SHRINK}


def read_csv(path):
    rows = {}
    for r in csv.DictReader(open(path)):
        if r["under"] != "0" or r["over"] != "0":
            continue
        s = float(r["s_drawn"]) if r["s_drawn"] not in ("", "None") else None
        rows[(int(r["metal"]), float(r["w_drawn"]), s)] = (float(r["ctot"]), float(r["cc"]), float(r["cg"]))
    return rows


def read_captab(path):
    out = {}
    cur = None
    for line in open(path):
        if line.startswith("*"):
            continue
        w = line.split()
        if not w:
            continue
        if w[0] in ("A", "B"):
            cur = " ".join(w[1:]) if w[0] == "A" else None
            continue
        if cur:
            out.setdefault(cur, []).append(tuple(float(x) for x in w[:3]))
    return out


def pct(a, b):
    return 100.0 * (a - b) / b if b else float("nan")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corner", default="TYP")
    ap.add_argument("--decks", default=os.path.join(R, "hacking/decrypted_output/calibre_xrc"))
    ap.add_argument("--csv", default=os.path.join(R, "generate_rcx_rules/solutions"))
    ap.add_argument("--captab", default=os.path.join(R, "hacking/decrypted_output"))
    ap.add_argument("--summary", action="store_true", help="only the per layer summary")
    ap.add_argument("--sol-corner", help="corner of our solutions / CAPTAB (default: --corner)")
    a = ap.parse_args()
    deck = xrcdeck.Deck(os.path.join(a.decks, a.corner + "_rules.C.txt"))
    sc = a.sol_corner or a.corner
    sol = read_csv(os.path.join(a.csv, sc + ".csv"))
    cap = {}
    cp = os.path.join(a.captab, "kCaptab%s.txt" % CAPTAB_FILE[sc])
    if os.path.exists(cp):
        cap = read_captab(cp)
    print("# ours / CAPTAB corner %s" % sc)
    print("# corner %s, fF per drawn um, line over substrate, 3 parallel lines (centre) / isolated" % a.corner)
    print("# ours = FasterCap 2D of the ITF (OpenRCX rules); xrc = vendor Calibre xRC deck models; err = ours vs xrc")
    summary = []
    for m, lay, wmin in METALS:
        mods = models_for(deck, lay)
        if None in mods:
            print("# %s: models not found %s" % (lay, [x is None for x in mods]))
            continue
        errs_t, errs_c, errs_g, errs_iso = [], [], [], []
        if not a.summary:
            print("\n%-3s %6s %6s | %8s %8s %6s | %8s %8s %6s | %8s %8s %6s" % (
                lay, "w", "s", "Cc_ours", "Cc_xrc", "err%", "Cg_ours", "Cg_xrc", "err%", "Ct_ours", "Ct_xrc", "err%"))
        widths = sorted({k[1] for k in sol if k[0] == m})
        for w in widths:
            for s in sorted({k[2] for k in sol if k[0] == m and k[1] == w and k[2] is not None}) + [None]:
                if (m, w, s) not in sol:
                    continue
                ct, cc, cg = (x * SHRINK for x in sol[(m, w, s)])
                d = deck_point(deck, mods, lay, w, s)
                if s is None:
                    ct = cg
                dct = d["cg"] + 2 * d["cc"]
                e_t = pct(ct, dct)
                if s is None:
                    errs_iso.append(pct(cg, d["cg"]))
                elif s <= d["maxd_drawn"]:
                    errs_t.append(e_t)
                    errs_c.append(pct(cc, d["cc"]))
                    errs_g.append(pct(cg, d["cg"]))
                if not a.summary and (w in (wmin, 2 * wmin, round(5 * wmin, 4)) or s is None):
                    print("%-3s %6.3f %6s | %8.5f %8.5f %6.1f | %8.5f %8.5f %6.1f | %8.5f %8.5f %6.1f" % (
                        "", w, "iso" if s is None else "%.3f" % s, cc, d["cc"], pct(cc, d["cc"]),
                        cg, d["cg"], pct(cg, d["cg"]), ct, dct, e_t))
        # vendor StarRC CAPTAB (min width, two columns per spacing)
        cerr = []
        key = "%s OVER SUBSTRATE" % lay
        for row in cap.get(key, []):
            s = row[0]
            d = deck_point(deck, mods, lay, wmin, s)
            if s <= d["maxd_drawn"] and d["cc"] > 0:
                cerr.append((pct(row[1], d["cc"]), pct(2 * row[1] + row[2], d["cg"] + 2 * d["cc"])))
        md = lambda v: statistics.median(v) if v else float("nan")
        mx = lambda v: max(v, key=abs) if v else float("nan")
        summary.append((lay, md(errs_c), mx(errs_c), md(errs_g), mx(errs_g), md(errs_t), mx(errs_t), md(errs_iso),
                        mx(errs_iso), md([c[0] for c in cerr]), md([c[1] for c in cerr]),
                        deck.vars.get("MAXDISTANCE_XCALIBRATE__" + lay, 0) / SHRINK))
    print("\n# summary (ours vs xRC, %%; median / worst; spacings up to the deck MAXDISTANCE): corner %s" % a.corner)
    print("%-3s | %7s %7s | %7s %7s | %7s %7s | %7s %7s | %8s %8s | %6s" % (
        "lay", "Cc_med", "Cc_max", "Cg_med", "Cg_max", "Ct_med", "Ct_max", "iso_med", "iso_max",
        "capCc", "capCt", "maxd"))
    for r in summary:
        print("%-3s | %7.1f %7.1f | %7.1f %7.1f | %7.1f %7.1f | %7.1f %7.1f | %8.1f %8.1f | %6.3f" % r)
    print("# capCc / capCt: vendor StarRC CAPTAB (min width, 'over substrate') vs xRC, median %")


if __name__ == "__main__":
    main()
