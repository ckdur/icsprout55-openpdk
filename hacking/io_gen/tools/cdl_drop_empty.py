#!/usr/bin/env python3
"""Copy of a CDL without the instances of empty subcircuits (guard rings, sc_tie: layout only,
no devices). KLayout LVS removes such cells itself; Calibre keeps them as instances that the
layout cannot have. Device stubs (re_* resistors, mom_* capacitors: devices of the deck) are kept.
    cdl_drop_empty.py IN OUT"""
import re
import sys

text = open(sys.argv[1], encoding="latin-1").read()
lines = text.splitlines()
body, cur = {}, None
for l in lines:
    t = l.split()
    if not t:
        continue
    if t[0].upper() == ".SUBCKT":
        cur = t[1]
        body[cur] = 0
    elif t[0].upper() == ".ENDS":
        cur = None
    elif cur and t[0][0] in "MDRCQXmdrcqx" and t[0][0] not in "*":
        body[cur] += 1
empty = {n for n, k in body.items() if k == 0 and not n.startswith(("re_", "mom_", "var", "dio_", "vnpn", "vpnp"))}
changed = True
while changed:  # cells that only hold empty cells are empty too
    changed = False
    cur = None
    cnt = {}
    for l in lines:
        t = l.split()
        if not t:
            continue
        if t[0].upper() == ".SUBCKT":
            cur = t[1]; cnt[cur] = 0
        elif t[0].upper() == ".ENDS":
            cur = None
        elif cur and t[0][0] in "MDRCQXmdrcqx":
            sub = t[-1] if t[0][0] in "Xx" else None
            sub = next((x for x in reversed(t[1:]) if "=" not in x), None) if t[0][0] in "Xx" else None
            if sub not in empty:
                cnt[cur] += 1
    new = {n for n, k in cnt.items() if k == 0 and not n.startswith(("re_", "mom_", "var", "dio_", "vnpn", "vpnp"))} - empty
    if new:
        empty |= new
        changed = True
out = []
for l in lines:
    t = l.split()
    if t and t[0][0] in "Xx":
        sub = next((x for x in reversed(t[1:]) if "=" not in x), None)
        if sub in empty:
            continue
    out.append(l)
open(sys.argv[2], "w").write("\n".join(out) + "\n")
print(f"dropped instances of {len(empty)} empty subcircuits", file=sys.stderr)
