#!/usr/bin/env python3
"""Removes the implant layer geometry from a standard cell LEF (in place or to a new file).
Usage: lef_implants.py <in.lef> <out.lef>

The vendor 9-track LEFs give the well bias pins VNW / VPW their shapes on the implant layers
(PP / NP, plus PVT / NVT). The pins stay, their PORT (and any OBS part) on those layers goes: no
wire ever connects there, and Magic cannot take it. Without the layers in its tech file LEF read
fails ("Don't know how to parse layer", fatal in LibreLane); with them it paints the shapes, each
one an unnamed node in the extraction (898081 errors and hours of run time on demo_antenna).
"""
import re
import sys

IMPLANTS = {"NP", "PP", "NVT1", "PVT1", "NVT3", "PVT3"}


def strip(text):
    """(new text, number of LAYER sections removed)"""
    out, block, removed = [], None, 0
    skipping = False
    for line in text.split("\n"):
        t = line.split()
        if block is None:
            if t in (["PORT"], ["OBS"]):
                block, kept, skipping = [line], 0, False
            else:
                out.append(line)
            continue
        if t == ["END"]:
            if kept:
                out += block + [line]
            block = None
            continue
        if t[:1] == ["LAYER"]:
            skipping = t[1] in IMPLANTS
            removed += skipping
            kept += not skipping
        if not skipping:
            block.append(line)
    if block is not None:
        sys.exit("unterminated PORT / OBS block")
    return "\n".join(out), removed


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="latin-1") as f:
        text, n = strip(f.read())
    with open(sys.argv[2], "w", encoding="latin-1") as f:
        f.write(text)
    print("lef_implants: removed %d implant layer sections -> %s" % (n, sys.argv[2]))


if __name__ == "__main__":
    main()
