"""Marker count per rule of a KLayout report database (.lyrdb)."""
import sys
import xml.etree.ElementTree as ET
from collections import Counter

verbose = "-v" in sys.argv
for p in [a for a in sys.argv[1:] if a != "-v"]:
    root = ET.parse(p).getroot()
    cnt = Counter()
    for item in root.iter("item"):
        cat = item.findtext("category", "").strip("'")
        cnt[cat] += 1
    total = sum(cnt.values())
    print(f"{p.split('/')[-1]}: {total} markers, {len(cnt)} rules")
    for k, v in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"  {k:24s} {v}")
        if verbose:
            for item in root.iter("item"):
                if item.findtext("category", "").strip("'") == k:
                    for val in list(item.iter("value"))[:1]:
                        print("      ", (val.text or "")[:160])
