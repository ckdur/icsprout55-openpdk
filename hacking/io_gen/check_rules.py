#!/usr/bin/env python3
"""Check the rule values of ics55io/rules.py against the vendor Calibre deck text.

For every entry the named RULE CHECK block must exist and the value must occur as a number in
it (description or check text). Usage: check_rules.py [path to ICsprout_CalDRC_expanded.svrf]
"""
import re
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
from ics55io.rules import RULES  # noqa: E402

svrf = Path(sys.argv[1]) if len(sys.argv) > 1 else here.parent / "svrf2klayout" / "ICsprout_CalDRC_expanded.svrf"
lines = svrf.read_text(errors="replace").splitlines()
blocks: dict[str, list[str]] = {}
i = 0
while i < len(lines):
    m = re.match(r"^([A-Za-z0-9_]+) *\{", lines[i])
    if m:
        depth, j, body = 1, i + 1, []
        while j < len(lines) and depth > 0:
            depth += lines[j].count("{") - lines[j].count("}")
            body.append(lines[j])
            j += 1
        blocks.setdefault(m.group(1), []).extend(body)
        i = j
    else:
        i += 1

bad = 0
for key, (value, rule, note) in RULES.items():
    if rule not in blocks:
        print(f"MISSING  {key}: rule {rule} not in deck")
        bad += 1
        continue
    nums = {float(x) for x in re.findall(r"(?<![A-Za-z_\d.])(\d+\.\d+|\d+)(?![\d.])", "\n".join(blocks[rule]))}
    if not any(abs(n - value) < 1e-9 for n in nums):
        print(f"MISMATCH {key}: {value} not found in {rule} ({sorted(nums)[:12]})")
        bad += 1
print(f"{len(RULES)} values checked, {bad} problems")
sys.exit(1 if bad else 0)
