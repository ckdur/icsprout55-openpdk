#!/usr/bin/env python3
"""Check whether the ITF CAPACITIVE_ONLY_ETCH (ignored by generate_rcx_rules until
2026-12-11, applied since) explains the corner gap between our FasterCap solutions
and the vendor xRC decks.

For a few line-over-substrate points, solve with FasterCap with and without the etch
(physical width - 2*etch, spacing + 2*etch) and compare both with the xRC deck model.
Usage (FASTERCAP=/path/FasterCap): etch_check.py CORNER [ITF_DIR]
"""

import multiprocessing as mp
import os
import re
import sys

H = os.path.dirname(os.path.abspath(__file__))
R = os.path.abspath(os.path.join(H, "..", ".."))
sys.path.insert(0, H)
sys.path.insert(0, os.path.join(R, "generate_rcx_rules"))
import corr_cap  # noqa: E402
import itf  # noqa: E402
import patterns  # noqa: E402
import xrcdeck  # noqa: E402

POINTS = [("M1", 1, 0.09, 0.09), ("M1", 1, 0.09, 0.18), ("M1", 1, 0.09, 0.36),
          ("M3", 3, 0.10, 0.10), ("M3", 3, 0.10, 0.20), ("M3", 3, 0.10, 0.40)]


def etch_of(itf_path, lay):
    for line in open(itf_path):
        m = re.match(r"\s*CONDUCTOR\s+(\S+)\s*\{(.*)", line)
        if m and m.group(1) == lay:
            e = re.search(r"CAPACITIVE_ONLY_ETCH\s*=\s*([-0-9.eE]+)", m.group(2))
            return float(e.group(1)) if e else 0.0
    return 0.0


def job(a):
    itf_path, lay, w, s, etch = a
    st = itf.read_itf(itf_path)
    sh = st.half_node
    zt = st.conductors[lay].zt
    half = min(16.0, max(4.0, 3 * zt))
    ct, cc, cg = patterns.pattern_caps(st, lay, w * sh, s * sh, half_width=half, etch=etch)
    return a, (ct * sh, cc * sh, cg * sh)


def main():
    corner = sys.argv[1]
    d = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
        R, "..", "pdk", "ICsprout_55LLULP1225_1P6M_5Ic_1T4Mc_RDL1_v1p11", "StarRC", "ITF")
    p = os.path.join(d, "ICsprout_55LLULP_StarRC_1P6M_5Ic_V1p1_%s.itf" % corner)
    deck = xrcdeck.Deck(os.path.join(R, "hacking/decrypted_output/calibre_xrc", corner + "_rules.C.txt"))
    jobs = []
    for lay, m, w, s in POINTS:
        e = etch_of(p, lay)
        jobs += [(p, lay, w, s, 0.0), (p, lay, w, s, e)]
    with mp.Pool(min(6, len(jobs))) as pool:
        res = dict(pool.map(job, jobs))
    print("# %s: fF per drawn um; err = FasterCap vs xRC deck (%%), without / with CAPACITIVE_ONLY_ETCH" % corner)
    print("%-3s %5s %5s %7s | %8s %7s %7s | %8s %7s %7s" % (
        "lay", "w", "s", "etch", "Cc_xrc", "err0", "errE", "Ct_xrc", "err0", "errE"))
    for lay, m, w, s in POINTS:
        e = etch_of(p, lay)
        x = corr_cap.deck_point(deck, corr_cap.models_for(deck, lay), lay, w, s)
        xt = x["cg"] + 2 * x["cc"]
        a0 = res[(p, lay, w, s, 0.0)]
        a1 = res[(p, lay, w, s, e)]
        print("%-3s %5.2f %5.2f %7.4f | %8.5f %7.1f %7.1f | %8.5f %7.1f %7.1f" % (
            lay, w, s, e, x["cc"], corr_cap.pct(a0[1], x["cc"]), corr_cap.pct(a1[1], x["cc"]),
            xt, corr_cap.pct(a0[0], xt), corr_cap.pct(a1[0], xt)))


if __name__ == "__main__":
    main()
