#!/usr/bin/env python3
"""Sheet and via resistance: vendor Calibre xRC decks vs the StarRC ITF numbers our
generators use (generate_rcx_rules/itf.py, tech LEFs).  25 C, numbers only.

Usage: corr_res.py [--decks DIR] [--itf DIR]
"""

import argparse
import os
import re
import sys

H = os.path.dirname(os.path.abspath(__file__))
R = os.path.abspath(os.path.join(H, "..", ".."))
sys.path.insert(0, H)
import xrcdeck  # noqa: E402

CORNERS = ["TYP", "Cbest", "Cworst", "RCbest", "RCworst"]
LAYERS = ["M1", "M2", "M3", "M4", "M5", "TM", "RDL"]
VIAS = [("V1", "M1", "M2"), ("V2", "M2", "M3"), ("V3", "M3", "M4"), ("V4", "M4", "M5"), ("TV", "M5", "TM"),
        ("RV", "TM", "RDL")]


def read_itf(path):
    cond, via = {}, {}
    for line in open(path):
        m = re.match(r"\s*(CONDUCTOR|VIA)\s+(\S+)\s*\{(.*)\}", line)
        if not m:
            continue
        kv = dict(re.findall(r"(\w+)\s*=\s*([-0-9.eE]+)", m.group(3)))
        (cond if m.group(1) == "CONDUCTOR" else via)[m.group(2)] = {k: float(v) for k, v in kv.items()}
    return cond, via


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--decks", default=os.path.join(R, "hacking/decrypted_output/calibre_xrc"))
    ap.add_argument("--itf", default=os.path.join(R, "..", "pdk", "ICsprout_55LLULP1225_1P6M_5Ic_1T4Mc_RDL1_v1p11",
                                                  "StarRC", "ITF"))
    a = ap.parse_args()
    for c in CORNERS:
        deck = xrcdeck.Deck(os.path.join(a.decks, c + "_rules.C.txt"))
        cond, via = read_itf(os.path.join(a.itf, "ICsprout_55LLULP_StarRC_1P6M_5Ic_V1p1_%s.itf" % c))
        print("\n# %s, 25 C: sheet resistance ohm/sq (xRC rho / thickness vs ITF RPSQ), via ohm per min cut" % c)
        print("%-4s %9s %9s %7s %9s" % ("lay", "xrc", "itf", "err%", "thk_xrc"))
        for lay in LAYERS:
            full = "XCALIBRATE__" + lay
            rho = deck.lookup1("RHO", full, 0, -1, -1)
            thk = deck.lookup1("NOM_THICKNESS", full, 0, -1, -1)
            if not thk:
                # NOM_THICKNESS is only written for layers above another; fall back to the profile
                thk = cond.get(lay, {}).get("THICKNESS", 0)
            rs = rho / thk if thk else float("nan")
            ri = cond.get(lay, {}).get("RPSQ", float("nan"))
            print("%-4s %9.5f %9.5f %7.2f %9.4f" % (lay, rs, ri, 100 * (ri - rs) / rs, thk))
        print("%-4s %9s %9s %7s %9s" % ("via", "xrc", "itf", "err%", "area_um2"))
        for v, lo, hi in VIAS:
            n1 = deck.lookup1("NOM_N1", "XCALIBRATE__" + lo, 0, -1, -1, layer2="XCALIBRATE__" + hi)
            iv = via.get(v, {})
            area = iv.get("AREA", 0)
            rpv = iv.get("RPV", float("nan"))
            rx = n1 / area if area else float("nan")
            print("%-4s %9.4f %9.4f %7.2f %9.5f" % (v, rx, rpv, 100 * (rpv - rx) / rx if rx else float("nan"), area))


if __name__ == "__main__":
    main()
