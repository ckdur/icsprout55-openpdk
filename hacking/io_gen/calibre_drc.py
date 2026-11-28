#!/usr/bin/env python3
"""Calibre cross check of a generated cell with the vendor DRC deck (expanded SVRF).

    . 616cad      # Calibre on PATH (site specific)
    python3 calibre_drc.py GDS TOPCELL WORKDIR [--compare KLAYOUT.lyrdb] [--io=1825|1833]

--io sets the deck switch #DEFINE IO (default 1825, the v2 overdrive IO devices; 1833 for
ICS55IO_IO=TGOX_33).

Runs the full deck flat and prints the result count per rule; with --compare also the
KLayout counts of the same rules (from ./check.sh drc) side by side. Uses the helpers of
hacking/svrf2klayout (calibre_run.py, compare.py).
"""
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
sv = os.path.join(here, "..", "svrf2klayout")
sys.path.insert(0, sv)
import calibre_run as C  # noqa: E402
import compare as P  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith("--")]
gds, top, work = args[:3]
os.makedirs(work, exist_ok=True)
db = os.path.join(work, "cal", "out.db")
io = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--io=")), "1825")
svrf = open(os.path.join(sv, "ICsprout_CalDRC_expanded.svrf"), encoding="latin-1").read()
import re  # noqa: E402
svrf, n = re.subn(r"^#DEFINE IO \S+", f"#DEFINE IO {io}", svrf, count=1, flags=re.M)
assert n == 1, "IO switch not found in the deck"
txt = P.calibre_deck(svrf, gds, top, db)
C.run_calibre(txt, gds, top, workdir=os.path.join(work, "cal"), header=False, hier=False,
              timeout=36000)
_, cal = C.parse_ascii_db(db)
kl = {}
if "--compare" in sys.argv:
    import xml.etree.ElementTree as ET
    from collections import Counter
    lyrdb = args[3]
    kl = Counter(i.findtext("category").strip("'") for i in ET.parse(lyrdb).getroot().iter("item"))
rules = sorted(set(k for k, v in cal.items() if v) | set(kl))
for k in rules:
    print(f"{k:28s} calibre={len(cal.get(k, [])):6d}" + (f" klayout={kl.get(k, 0):6d}" if kl else ""))
print(f"{len(rules)} rules with results")
