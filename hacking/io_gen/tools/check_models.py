"""Every device of an extracted netlist must have one of the intended model names.
python3 check_models.py EXT.cir [TGOX_25|TGOX_33]  -> prints 'models ok (...)' or the offenders"""
import re
import sys
from collections import Counter

io = sys.argv[2] if len(sys.argv) > 2 else "TGOX_25"
allowed = {"nm1p2_svt_lp", "pm1p2_svt_lp", "dio_1p2_np_pw_lp", "dio_1p2_pp_nw_lp", "re_ppo_sab_2t"}
allowed |= {"nmod3p3_lp", "pmod3p3_lp"} if io == "TGOX_25" else {"nm3p3_lp", "pm3p3_lp"}
text = open(sys.argv[1]).read().replace("\n+", " ")
seen = Counter()
for line in text.splitlines():
    t = line.split()
    if t and t[0][0] in "MDRXmdrx" and not t[0].startswith("."):
        bare = [x for x in t[1:] if "=" not in x]
        seen[bare[-1]] += 1
bad = {m: n for m, n in seen.items() if m not in allowed}
if not seen:
    print("models: no devices")
elif bad:
    print("models WRONG:", bad)
    sys.exit(1)
else:
    print("models ok", dict(seen))
