#!/usr/bin/env python3
"""ngspice estimates of the ESD paths of the generated pad cells (ESD_ESTIMATES.md).

    python3 sim/esd_sim.py OUTDIR            (OUTDIR: work/out/<tag> with the CDLs)

NOT a qualification and not a TLP substitute: the device models (ICS55 v2 BSIM, libs.tech/ngspice)
have no snapback, no avalanche breakdown of the drain junctions and no self heating, so a MOS
"clamp" here only conducts as an active transistor (gate driven) or through its forward biased
drain junction. Snapback (Vt1, Vh, It2) is not simulated; ESD_ESTIMATES.md compares the
simulated pad voltages with an assumed trigger voltage instead.

Tests (tt models, 25 C, unpowered chip: vdd / vss / iovdd only connected through the cells,
1 Gohm to ground for the DC operating point):
  diode   DC forward IV of the pad diodes (DCPDiode pad -> iovdd, DCNDiode iovss -> pad) and of the
          ESD array drain junctions, from the pad cell netlist (IOPadIn: diodes only;
          IOPadOut30mA: diodes + driver arrays)
  clamp   rail clamp (IOPadIOVdd) DC: iovdd forced, iovss 0, gate driven by its RC inverter
          (DC = steady clamp off; the transient below shows the triggered state)
  ramp    power-up of iovdd 0 -> 3.3 V in 1 / 10 / 100 us: peak clamp current (false trigger)
  hbm     HBM 100 pF / 1.5 kohm (+7.5 uH series, ~10 ns rise) from a charged capacitor, 1 / 2 /
          4 kV: rail zap IOVDD+ vs IOVSS on IOPadIOVdd; pad zaps PS (pad+ vs IOVSS), PD (pad+
          vs IOVDD), NS (pad- vs IOVSS), ND (pad- vs IOVDD) on IOPadOut30mA / IOPadIn /
          IOPadAnalog together with one IOPadIOVdd as the rail clamp, the two connected by the bus
          resistance RBUS per rail (default 0.37 ohm, ESD_LATCHUP_REVIEW.md S9, demo_chip
          worst pad). Peak pad voltage, peak clamp current, clamp gate voltage, diode current.
Results: OUTDIR/esd/*.log and OUTDIR/esd/results.txt.
"""
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

out = os.path.abspath(sys.argv[1])
pdk = os.environ.get("PDK_NGSPICE", os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "../../../icsprout55/libs.tech/ngspice"))
pdk = os.path.abspath(pdk)
jobs = int(os.environ.get("JOBS", "3"))
rbus = float(os.environ.get("RBUS", "0.37"))
# pad diode series resistance per um of junction perimeter (ASSUMPTION, see below)
rdio = float(os.environ.get("RDIO_OHM_UM", "150"))
# The PDK diode models (dio_core.mdl) are HSPICE LEVEL=3 diodes; ngspice reads their rs
# (1.5e-6 / 1.17e-6) as an area-scaled value: ~43 kohm for one 35 um2 pad diode finger, i.e. the
# diode never conducts more than ~50 uA at 1.5 V. That is not physical, so the estimates replace
# every diode by its model's saturation current (jsw * pj, no area term in the model) and
# emission coefficient, its breakdown (bv, ibv) and a series resistance rdio / pj[um].
DIO = {  # model: (jsw A/m, n, bv V)
    "dio_1p2_np_pw_lp": (5.2e-14, 1.005, 10.8),
    "dio_1p2_pp_nw_lp": (8.0e-14, 1.013, 9.8),
}
simdir = os.path.join(out, "esd")
os.makedirs(simdir, exist_ok=True)
LIB = "/pdk/ICsprout_55LLULP1225_V1p1_hsp.lib"


def netlist(cell):
    """CDL -> ngspice (as sim/run_sim.py): MOS lines become subcircuit calls."""
    t = open(os.path.join(out, f"C4MIO_{cell}.cdl")).read()
    t = re.sub(r"(?ims)^\.subckt re_ppo_sab_2t\b.*?^\.ends[^\n]*\n", "", t)
    lines = []
    models = {}
    for l in t.split("\n"):
        m = re.match(r"^(D\S+) (\S+) (\S+) (\S+) area=(\S+) pj=(\S+)", l)
        if m:
            name, a, c, model, area, pj = m.groups()
            jsw, n, bv = DIO[model]
            pj_um = float(pj)*1e6
            key = f"desd_{model}_{len(models)}"
            models[key] = (f".model {key} d is={jsw*float(pj):.4g} n={n} bv={bv} ibv=1e-6 "
                           f"rs={rdio/pj_um:.4g}")
            l = f"{name} {a} {c} {key}"
        if l[:1] == "M":
            l = "X" + l
        elif l[:1] == "X" and "re_ppo_sab_2t" in l:
            l = re.sub(r"\bL=", "l=", re.sub(r"\bW=", "w=", l))
        lines.append(l)
    path = os.path.join(simdir, f"{cell}.spice")
    open(path, "w").write("\n".join(list(models.values()) + lines))
    m = re.search(rf"^\.subckt C4MIO_{cell} (.*)$", t, re.M)
    return f"{cell}.spice", m.group(1).split()


def head(cells):
    h = f".lib '{LIB}' tt_mos\n.lib '{LIB}' tt_dio\n.lib '{LIB}' tt_res\n.temp 25\n"
    ports = {}
    for c in cells:
        n, p = netlist(c)
        h += f".include '{n}'\n"
        ports[c] = p
    return h, ports


def inst(name, cell, ports, conn):
    return f"X{name} {' '.join(conn.get(p, p) for p in ports)} C4MIO_{cell}\n"


def floating(nodes):
    return "".join(f"Rflt_{n} {n} 0 1G\n" for n in nodes)


def deck_diode(cell):
    h, P = head([cell])
    p = P[cell]
    conn = {}
    d = h + inst("dut", cell, p, conn)
    # pad -> iovdd (iovss / vdd / vss floating except iovdd) and iovss -> pad
    d += "Vpad pad 0 0\nViovdd iovdd 0 0\nViovss iovss 0 0\n" + floating(["vdd", "vss"])
    for n in ("c2p", "c2p_en"):
        if n in p:
            d += f"V{n} {n} 0 0\n"
    d += """
.control
set noaskquit
dc Vpad 0 2.5 0.01
let ip = -i(Vpad)
meas dc vf_1ma find v(pad) when ip=1m
meas dc vf_10ma find v(pad) when ip=10m
meas dc vf_100ma find v(pad) when ip=100m
meas dc i_1v5 find ip at=1.5
meas dc i_2v find ip at=2
echo "RES up_vf_1ma $&vf_1ma"
echo "RES up_vf_10ma $&vf_10ma"
echo "RES up_vf_100ma $&vf_100ma"
echo "RES up_i_1v5 $&i_1v5"
echo "RES up_i_2v $&i_2v"
dc Vpad 0 -2.5 -0.01
let in = i(Vpad)
meas dc vn_10ma find v(pad) when in=10m
meas dc vn_100ma find v(pad) when in=100m
meas dc in_1v5 find in at=-1.5
meas dc in_2v find in at=-2
echo "RES dn_vf_10ma $&vn_10ma"
echo "RES dn_vf_100ma $&vn_100ma"
echo "RES dn_i_1v5 $&in_1v5"
echo "RES dn_i_2v $&in_2v"
.endc
.end
"""
    return d


def deck_clampdc():
    h, P = head(["IOPadIOVdd"])
    p = P["IOPadIOVdd"]
    d = h + inst("clamp", "IOPadIOVdd", p, {}) + "Vio iovdd 0 0\nViovss iovss 0 0\n" + floating(["vdd", "vss"])
    # the clamp MOS alone at full gate drive: Id(Vds) with gate = drain (diode connected), an
    # upper bound of the triggered clamp (the inverter output follows iovdd)
    d += """
.control
set noaskquit
dc Vio 0 3.6 0.05
let i = -i(Vio)
meas dc i_3v3 find i at=3.3
echo "RES leak_3v3 $&i_3v3"
.endc
.end
"""
    return d


def deck_ramp(t_us):
    """power-up of iovdd 0 -> 3.3 V in t_us (iovss 0): peak clamp current = false trigger of the
    RC clamp (README Step 9)"""
    h, P = head(["IOPadIOVdd"])
    p = P["IOPadIOVdd"]
    d = h + inst("clamp", "IOPadIOVdd", p, {}) + floating(["vdd", "vss"])
    d += f"Vio iovdd 0 PWL(0 0 {t_us}u 3.3)\nViovss iovss 0 0\n.tran 1n {3*t_us}u\n"
    d += """.control
set noaskquit
run
let i = i(Viovss)
meas tran ipk max i
meas tran gpk max v(xclamp.ngate)
echo "RES ipk $&ipk"
echo "RES gate_max $&gpk"
.endc
.end
"""
    return d


def hbm_src(kv, pos, neg, polarity):
    """Charged 100 pF through 1.5 kohm and 7.5 uH; polarity +1 / -1 at pos (neg is the ground
    reference of the zap)."""
    v = 1000.0*kv*polarity
    return (f"Chbm hbm {neg} 100p IC={v}\nRhbm hbm hbml 1.5k\nLhbm hbml {pos} 7.5u\n")


def deck_hbm_rail(kv):
    h, P = head(["IOPadIOVdd"])
    p = P["IOPadIOVdd"]
    d = h + inst("clamp", "IOPadIOVdd", p, {})
    d += hbm_src(kv, "iovdd", "0", +1) + "Viovss iovss 0 0\n" + floating(["vdd", "vss"])
    d += tran_meas(["v(iovdd)"], ["i(Viovss)"], "xclamp.ngate")
    return d


def deck_hbm_pad(cell, mode, kv):
    """mode: PS / NS (reference iovss) or PD / ND (reference iovdd); P = positive pulse."""
    h, P = head([cell, "IOPadIOVdd"])
    pc, pr = P[cell], P["IOPadIOVdd"]
    # pad cell and clamp cell on separate bus nodes joined by rbus per rail
    conn_c = {"iovdd": "iovdd_c", "iovss": "iovss_c", "vdd": "vdd", "vss": "vss"}
    d = h + inst("dut", cell, pc, {}) + inst("clamp", "IOPadIOVdd", pr, conn_c)
    d += f"Rbus_dd iovdd iovdd_c {rbus}\nRbus_ss iovss iovss_c {rbus}\n"
    for n in ("c2p", "c2p_en"):
        if n in pc:  # core side undriven (unpowered chip): tie to vss
            d += f"R{n} {n} vss 1k\n"
    if "padres" in pc:
        d += "Rpadres padres 0 1G\n"
    ref = "iovss" if mode[1] == "S" else "iovdd"
    other = "iovdd" if ref == "iovss" else "iovss"
    pol = +1 if mode[0] == "P" else -1
    d += f"Vref {ref} 0 0\n" + floating([other, "vdd", "vss"])
    d += hbm_src(kv, "pad", "0", pol)
    d += tran_meas(["v(pad)", f"v({other})"], ["i(Vref)"], "xclamp.ngate", pad=True)
    return d


def tran_meas(volts, currs, gate, pad=False):
    s = "\n.tran 0.05n 400n uic\n.control\nset noaskquit\nrun\n"
    for v in volts:
        n = re.sub(r"\W", "", v)
        s += f"meas tran {n}_max max {v}\nmeas tran {n}_min min {v}\n"
        s += f'echo "RES {n}_max $&{n}_max"\necho "RES {n}_min $&{n}_min"\n'
    for c in currs:
        n = re.sub(r"\W", "", c)
        s += f"meas tran {n}_max max {c}\nmeas tran {n}_min min {c}\n"
        s += f'echo "RES {n}_max $&{n}_max"\necho "RES {n}_min $&{n}_min"\n'
    s += f"meas tran gate_max max v({gate})\n" + 'echo "RES gate_max $&gate_max"\n'
    s += f"meas tran gate_at20n find v({gate}) at=20n\n" + 'echo "RES gate_at20n $&gate_at20n"\n'
    # gate still on at the end of the pulse (RC trigger time constant, README Step 9)
    s += f"meas tran gate_at300n find v({gate}) at=300n\n" + 'echo "RES gate_at300n $&gate_at300n"\n'
    s += "meas tran ihbm_max max i(Lhbm)\nmeas tran ihbm_min min i(Lhbm)\n"
    s += 'echo "RES ihbm_max $&ihbm_max"\necho "RES ihbm_min $&ihbm_min"\n'
    s += ".endc\n.end\n"
    return s


def run(name, deck):
    sp = os.path.join(simdir, name + ".sp")
    open(sp, "w").write(deck)
    cmd = ["docker", "run", "--rm", "--cpu-shares", "128", "--network", "none", "--memory", "4g",
           "-u", f"{os.getuid()}:{os.getgid()}", "-v", f"{pdk}:/pdk:ro", "-v", f"{simdir}:/s",
           "-w", "/s", "factory.symbioticeda.com/asic-all:dev", "ngspice", "-b", f"/s/{name}.sp"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    open(os.path.join(simdir, name + ".log"), "w").write(r.stdout + r.stderr)
    res = dict(re.findall(r"^RES (\S+) (\S+)", r.stdout, re.M))
    if not res:
        res["error"] = (r.stderr.strip().splitlines() or ["?"])[-1][:80]
    return name, res


todo = []
for c in ("IOPadIn", "IOPadOut30mA", "IOPadAnalog"):
    todo.append((f"diode_{c}", deck_diode(c)))
todo.append(("clampdc", deck_clampdc()))
for t_us in (1, 10, 100):
    todo.append((f"ramp_{t_us}us", deck_ramp(t_us)))
for kv in (1, 2, 4):
    todo.append((f"hbm_rail_{kv}kV", deck_hbm_rail(kv)))
    for c in ("IOPadOut30mA", "IOPadIn", "IOPadAnalog"):
        for mode in ("PS", "NS", "PD", "ND"):
            if kv != 2 and c != "IOPadOut30mA":
                continue
            todo.append((f"hbm_{c}_{mode}_{kv}kV", deck_hbm_pad(c, mode, kv)))
with ThreadPoolExecutor(jobs) as ex:
    results = list(ex.map(lambda t: run(*t), todo))
with open(os.path.join(simdir, "results.txt"), "w") as f:
    for name, res in results:
        line = name + " " + " ".join(f"{k}={v}" for k, v in res.items())
        print(line)
        f.write(line + "\n")
