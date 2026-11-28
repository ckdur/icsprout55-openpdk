"""IO device option of the port, from the environment variable ICS55IO_IO.

TGOX_25 (default, the v2 PDK, ICsprout 55LLULP1225): 3.3 V devices are 2.5 V TG devices in
overdrive, marked with OD (154/12): nmod3p3_lp / pmod3p3_lp (models nio25od33 / piood33 of
libs.tech/ngspice). DRC with -rd IO=1825, LVS with -rd IO=TGOX_25.
TGOX_33 (the former 1233 flavour): native 3.3 V TG devices nm3p3_lp / pm3p3_lp, no OD; DRC
IO=1833, LVS IO=TGOX_33 (the deck defaults). Models for these are not in the v2 PDK.
"""
import os

IO = os.environ.get("ICS55IO_IO", "TGOX_25")
if IO not in ("TGOX_25", "TGOX_33"):
    raise ValueError(f"ICS55IO_IO={IO}: TGOX_25 or TGOX_33")
OD = IO == "TGOX_25"
DRC_IO = "1825" if OD else "1833"
NMOS_IO = "nmod3p3_lp" if OD else "nm3p3_lp"
PMOS_IO = "pmod3p3_lp" if OD else "pm3p3_lp"
