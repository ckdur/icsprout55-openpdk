"""Device and net counts of an extracted netlist and a schematic (SPICE/CDL), to make sure an
LVS "match" did not compare empty netlists."""
import re
import sys
from collections import Counter


def count(path):
    subckts, cur = {}, None
    text = open(path).read().replace("\n+", " ")
    for line in text.splitlines():
        t = line.strip().split()
        if not t or t[0].startswith("*"):
            continue
        k = t[0].lower()
        if k == ".subckt":
            cur = t[1]
            subckts[cur] = Counter()
        elif k.startswith(".ends"):
            cur = None
        elif cur is not None:
            c = t[0][0].upper()
            if c in "MDRCQ":
                model = next((x for x in t[1:] if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", x)
                              and "=" not in x and x.lower() not in ()), "?")
                # model is the token after the nodes: last bare word before params
                bare = [x for x in t[1:] if "=" not in x]
                subckts[cur][(c, bare[-1] if bare else "?")] += 1
            elif c == "X":
                bare = [x for x in t[1:] if "=" not in x]
                subckts[cur][("X", bare[-1])] += 1
    return subckts


for p in sys.argv[1:]:
    try:
        s = count(p)
    except FileNotFoundError:
        print(f"{p}: missing")
        continue
    print(f"{p.split('/')[-1]}:")
    for name, c in s.items():
        dev = {f"{k[0]}:{k[1]}": v for k, v in c.items()}
        print(f"  {name}: {sum(c.values())} elements {dev}")
