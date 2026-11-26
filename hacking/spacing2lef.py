#!/usr/bin/env python3
"""Spacing rules of the Calibre DRC deck that the vendor tech LEF lacks, as LEF 5.7 rules for OpenROAD.
Usage: spacing2lef.py <tech.lef> [<tech.lef> ...]   (rewritten in place, can be re-run; run after
generate_rcx_rules/itf2lef.py, like hacking/svrf2klayout/ant2lef.py and cutspacing2lef.py)

1. Dense line-end spacing, MET1_S_5 (W = 0.11) and M2_S_5 .. M5_S_5 (W = 0.12): a metal line end
   narrower than W with metal of the layer closer than W in front of it (the end edge, opposite)
   while metal is also closer than W along one of its two side edges near the end ("one of the
   spaces sp1 / sp2 needs to be >= W"; a jog shorter than 0.09 / 0.10 is exempt). As LEF:

       SPACING W ENDOFLINE W WITHIN 0 PARALLELEDGE W WITHIN W ;

   (an end narrower than W needs W in front of it when a parallel edge is closer than W). Without it
   OpenROAD routes such ends: a router VIA1 pad on the end of a 0.10 pin (MET1_S_5, ics55t9 DEL005)
   and MET2 wire ends next to parallel wires (M2_S_5, ics55t7 demo_counter).

2. Via spacing between different nets, V1_S_3 .. V4_S_3: 0.13 (with run length > 0) where the
   same-net spacing V*_S_1 is 0.11. The vendor LEF has only SPACING 0.11, so the router put vias of
   two nets 0.11 apart (V1_S_3 on a 3400-cell ics55t9 test design). As LEF: SPACING 0.13 plus
   SPACING 0.11 SAMENET (the LEF rule also applies corner to corner: stricter than the deck there).
"""
import sys

EOL = {"MET1": (0.11, "MET1_S_5"), "MET2": (0.12, "M2_S_5"), "MET3": (0.12, "M3_S_5"),
       "MET4": (0.12, "M4_S_5"), "MET5": (0.12, "M5_S_5")}
CUT = {"VIA1": (0.13, 0.11, "V1_S_3"), "VIA2": (0.13, 0.11, "V2_S_3"), "VIA3": (0.13, 0.11, "V3_S_3"),
       "VIA4": (0.13, 0.11, "V4_S_3")}
TAG = "(hacking/spacing2lef.py)"
OLD_TAG = "(hacking/eol2lef.py)"


def strip(text):
    """The LEF without the rules of a previous run (the plain cut spacing put back)."""
    out = []
    for ln in text.split("\n"):
        if TAG in ln or OLD_TAG in ln:
            if "SAMENET" in ln:
                out.append("  SPACING %s ;" % ln.split()[1])
            continue
        out.append(ln)
    return out


def fix(text):
    out, layer, n = [], None, 0
    for ln in strip(text):
        t = ln.split()
        if t[:1] == ["LAYER"] and len(t) == 2:
            layer = t[1]
        elif t[:1] == ["END"]:
            layer = None
        if layer in CUT and t[:1] == ["SPACING"] and len(t) == 3 and float(t[1]) == CUT[layer][1]:
            s, same, name = CUT[layer]
            out.append(f"  SPACING {s:g} ;   # {name} different nets {TAG}")
            out.append(f"  SPACING {same:g} SAMENET ;   # V*_S_1 {TAG}")
            n += 1
            continue
        out.append(ln)
        if layer in EOL and t[:1] == ["SPACING"] and len(t) == 3:  # the plain metal spacing
            w, name = EOL[layer]
            out.append(f"  SPACING {w:g} ENDOFLINE {w:g} WITHIN 0 PARALLELEDGE {w:g} WITHIN {w:g} ;   # {name} {TAG}")
            layer = None
            n += 1
    return "\n".join(out), n


def main():
    for path in sys.argv[1:]:
        text, n = fix(open(path).read())
        open(path, "w").write(text)
        print(f"{path}: {n} rules")


if __name__ == "__main__":
    main()
