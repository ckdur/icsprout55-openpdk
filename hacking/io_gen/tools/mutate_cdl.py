"""Negative LVS control: write a copy of a generated CDL with one wrong connection.
The first instance line of the top (last) subcircuit that has two different nets gets those
two nets swapped. python3 mutate_cdl.py IN.cdl OUT.cdl"""
import sys

lines = open(sys.argv[1]).read().splitlines()
top = max(i for i, l in enumerate(lines) if l.lower().startswith(".subckt"))
cand = list(range(top + 1, len(lines)))
# prefer instances of IO pad cells (corners / fillers / bond pads have no devices, a swapped
# connection there does not change the device netlist)
cand.sort(key=lambda i: 0 if "IOPad" in lines[i] else 1)
for i in cand:
    t = lines[i].split()
    if not t or t[0].startswith("*") or t[0].lower().startswith(".ends"):
        continue
    nets = [x for x in t[1:-1] if "=" not in x] if t[0][0] in "Xx" else t[1:3]
    idx = [j for j in range(len(nets)) if nets[j] != nets[0]]
    if not idx:
        continue
    a, b = 0, idx[0]
    nets[a], nets[b] = nets[b], nets[a]
    t[1:1 + len(nets)] = nets
    print(f"mutated line {i + 1}: {lines[i]!r} -> {' '.join(t)!r}")
    lines[i] = " ".join(t)
    break
open(sys.argv[2], "w").write("\n".join(lines) + "\n")
