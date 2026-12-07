#!/usr/bin/env python3
"""Functional ngspice checks of the generated pad cells (ICS55 v2 models, libs.tech/ngspice).

    python3 sim/run_sim.py OUTDIR [TEST ...]       (OUTDIR: work/out/<tag> with the CDLs)

LVS only shows layout == generator netlist; this checks that the netlist works. Tests:
  drive   output pads: IOL at VOL=0.4 V, IOH at VOH=2.4 V (vendor user guide test points),
          static IO supply current, tr / tf / tpd into 10 pF, VOH / VOL reached
  hiz     tri-state / inout pads disabled: pad leakage at 0 and IOVDD
  vin     input pads (and inout disabled): DC sweep up and down, VIL / VIH = pad voltage where
          p2c crosses VDD/2; static VDD / IOVDD current at pad 0.8 and 2.0 V
  seq     power sequencing: one supply at 0 V, static currents and pad current (pad 0 / 0.8 /
          2.0 / 3.3 V; with IOVDD off the pad is driven through 1 kohm)
  latch   VDD = 0 with IOVDD on: LevelUp latch state of the DC operating point, current per
          forced latch state (.ic; with the power-on control the state must end in Hi-Z), supply
          ramps in both orders (up and down)
  poc     power-on control (patch 0016): from each forced latch state with VDD = 0 (pad open /
          0 V / 3.3 V) through a VDD ramp 0 -> VDD (gates must be Hi-Z before, follow the core
          after), VDD ramp down with the output driving, VDD threshold of the Hi-Z forcing and
          the static IOVDD current with VDD on (detector) at every corner
  vin also runs the input delay pad -> p2c (vdel_*) and extra supply combinations (VIN_EXTRA)
Corners: tt / ss / ff / fnsp / snfp mos (with matching dio / res), -40 / 25 / 125 C, supplies
nominal (1.2 / 3.3 V), low (1.08 / 2.97, with ss) and high (1.32 / 3.63, with ff).
ngspice runs in the tools container (no network); the PDK models are mounted read-only from
PDK_NGSPICE (default: the openpdk-v2 working copy). Results: OUTDIR/sim/*.log, OUTDIR/sim/results.txt.
"""
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

here = os.path.dirname(os.path.abspath(__file__))
out = os.path.abspath(sys.argv[1])
tests = sys.argv[2:] or ["drive", "hiz", "vin", "seq", "latch", "poc"]
pdk = os.environ.get("PDK_NGSPICE",
                     "/home/ckdur/claude-fill/openpdk-v2/icsprout55/libs.tech/ngspice")
jobs = int(os.environ.get("JOBS", "4"))
simdir = os.path.join(out, "sim")
os.makedirs(simdir, exist_ok=True)

OUTS = [f"IOPad{t}{d}" for t in ("Out", "TriOut", "InOut") for d in ("4mA", "16mA", "30mA")]
INS = ["IOPadIn", "IOPadInOut4mA"]
CORNERS = [  # (mos corner, dio/res corner, vdd, iovdd, temps)
    ("tt", "tt", 1.2, 3.3, (-40, 25, 125)),
    ("ss", "ss", 1.08, 2.97, (-40, 125)),
    ("ff", "ff", 1.32, 3.63, (-40, 125)),
    ("fnsp", "tt", 1.2, 3.3, (25,)),
    ("snfp", "tt", 1.2, 3.3, (25,)),
]
# input threshold / input delay only: VDD and IOVDD at opposite ends of their ranges
VIN_EXTRA = [
    ("ss", "ss", 1.32, 2.97, (-40, 125)),
    ("ff", "ff", 1.08, 3.63, (-40, 125)),
    ("tt", "tt", 1.08, 3.63, (25,)),
    ("tt", "tt", 1.32, 2.97, (25,)),
]


def spice_netlist(cell):
    """CDL of the generator -> ngspice: MOS lines become subcircuit calls (the PDK models are
    subcircuits), the empty resistor stub is dropped (the PDK has re_ppo_sab_2t)."""
    t = open(os.path.join(out, f"C4MIO_{cell}.cdl")).read()
    t = re.sub(r"(?ims)^\.subckt re_ppo_sab_2t\b.*?^\.ends[^\n]*\n", "", t)
    lines = []
    for l in t.split("\n"):
        if l[:1] == "M":
            l = "X" + l
        elif l[:1] == "X" and "re_ppo_sab_2t" in l:
            l = re.sub(r"\bL=", "l=", re.sub(r"\bW=", "w=", l))
        lines.append(l)
    path = os.path.join(simdir, f"{cell}.spice")
    open(path, "w").write("\n".join(lines))
    m = re.search(rf"^\.subckt C4MIO_{cell} (.*)$", t, re.M)
    return os.path.basename(path), m.group(1).split()


def header(cell, mos, dr, temp):
    net, ports = spice_netlist(cell)
    lib = "/pdk/ICsprout_55LLULP1225_V1p1_hsp.lib"
    return (f"* {cell} {mos} {temp}C\n.lib '{lib}' {mos}_mos\n.lib '{lib}' {dr}_dio\n"
            f".lib '{lib}' {dr}_res\n.include '{net}'\n.temp {temp}\n"), ports


def inst(cell, ports, conn):
    return f"Xdut {' '.join(conn.get(p, p) for p in ports)} C4MIO_{cell}\n"


def deck_drive(cell, mos, dr, vdd, vio, temp):
    h, ports = header(cell, mos, dr, temp)
    en = f"Ven c2p_en 0 {vdd}\n" if "c2p_en" in ports else ""
    d = h + f"Vvdd vdd 0 {vdd}\nVio iovdd 0 {vio}\nVss vss 0 0\nViovss iovss 0 0\n{en}"
    d += "Vc2p c2p 0 0\nVpad padf 0 0\nRs padf pad 1m\n" + inst(cell, ports, {}) + f"""
.control
alter Vc2p dc = 0
alter Vpad dc = 0.4
op
let iol = -i(Vpad)
echo "RES iol_0v4 $&iol"
alter Vc2p dc = {vdd}
alter Vpad dc = 2.4
op
let ioh = i(Vpad)
echo "RES ioh_2v4 $&ioh"
let iio = -i(Vio)
echo "RES iio_high_2v4 $&iio"
.endc
.end
"""
    return d


def deck_tran(cell, mos, dr, vdd, vio, temp):
    h, ports = header(cell, mos, dr, temp)
    en = f"Ven c2p_en 0 {vdd}\n" if "c2p_en" in ports else ""
    d = h + f"Vvdd vdd 0 {vdd}\nVio iovdd 0 {vio}\nVss vss 0 0\nViovss iovss 0 0\n{en}"
    d += f"Vc2p c2p 0 PULSE(0 {vdd} 5n 0.1n 0.1n 25n 50n)\nCload pad 0 10p\n" + inst(cell, ports, {})
    lo, hi, mid = 0.1*vio, 0.9*vio, 0.5*vio
    d += f"""
.tran 0.02n 110n
.control
run
meas tran tr trig v(pad) val={lo} rise=2 targ v(pad) val={hi} rise=2
meas tran tf trig v(pad) val={hi} fall=2 targ v(pad) val={lo} fall=2
meas tran tplh trig v(c2p) val={vdd/2} rise=2 targ v(pad) val={mid} rise=2
meas tran tphl trig v(c2p) val={vdd/2} fall=2 targ v(pad) val={mid} fall=2
meas tran vhigh find v(pad) at=78n
meas tran vlow find v(pad) at=103n
meas tran iio_static avg i(Vio) from=100n to=104n
echo "RES tr $&tr"
echo "RES tf $&tf"
echo "RES tplh $&tplh"
echo "RES tphl $&tphl"
echo "RES vhigh $&vhigh"
echo "RES vlow $&vlow"
.endc
.end
"""
    return d


def deck_hiz(cell, mos, dr, vdd, vio, temp):
    h, ports = header(cell, mos, dr, temp)
    d = h + f"Vvdd vdd 0 {vdd}\nVio iovdd 0 {vio}\nVss vss 0 0\nViovss iovss 0 0\nVen c2p_en 0 0\n"
    d += "Vc2p c2p 0 0\nVpad pad 0 0\n" + inst(cell, ports, {}) + f"""
.control
op
let il = -i(Vpad)
echo "RES ileak_pad0 $&il"
alter Vpad dc = {vio}
op
let il = i(Vpad)
echo "RES ileak_padvio $&il"
alter Vc2p dc = {vdd}
op
let il = i(Vpad)
echo "RES ileak_padvio_c2p1 $&il"
.endc
.end
"""
    return d


def deck_vin(cell, mos, dr, vdd, vio, temp):
    h, ports = header(cell, mos, dr, temp)
    extra = ""
    if "c2p_en" in ports:
        extra = "Ven c2p_en 0 0\nVc2p c2p 0 0\n"
    d = h + f"Vvdd vdd 0 {vdd}\nVio iovdd 0 {vio}\nVss vss 0 0\nViovss iovss 0 0\n{extra}"
    d += "Vpad pad 0 0\nCp2c p2c 0 1f\n" + inst(cell, ports, {})
    d += f"""
.control
dc Vpad 0 {vio} 0.002
meas dc vih when v(p2c)={vdd/2} cross=1
meas dc vil10 when v(p2c)={0.1*vdd} cross=1
meas dc vih90 when v(p2c)={0.9*vdd} cross=1
echo "RES vth_up $&vih"
echo "RES vil_p2c10 $&vil10"
echo "RES vih_p2c90 $&vih90"
dc Vpad {vio} 0 -0.002
meas dc vil when v(p2c)={vdd/2} cross=1
echo "RES vth_down $&vil"
"""
    for tag, v in (("0v0", 0.0), ("0v8", 0.8), ("2v0", 2.0), ("vio", vio)):
        d += f"""alter Vpad dc = {v}
op
let p = v(p2c)
let ivdd = -i(Vvdd)
let iio = -i(Vio)
let ipad = i(Vpad)
echo "RES p2c_at_{tag} $&p"
echo "RES ivdd_at_{tag} $&ivdd"
echo "RES iio_at_{tag} $&iio"
echo "RES ipad_at_{tag} $&ipad"
"""
    d += ".endc\n.end\n"
    return d


def deck_vdel(cell, mos, dr, vdd, vio, temp):
    """Input delay pad -> p2c (pad edges 1 ns, p2c load 10 fF)."""
    h, ports = header(cell, mos, dr, temp)
    extra = ""
    if "c2p_en" in ports:
        extra = "Ven c2p_en 0 0\nVc2p c2p 0 0\n"
    d = h + f"Vvdd vdd 0 {vdd}\nVio iovdd 0 {vio}\nVss vss 0 0\nViovss iovss 0 0\n{extra}"
    d += f"Vpad pad 0 PULSE(0 {vio} 5n 1n 1n 20n 50n)\nCp2c p2c 0 10f\n" + inst(cell, ports, {})
    d += f"""
.tran 0.005n 60n
.control
run
meas tran tplh trig v(pad) val={vio/2} rise=1 targ v(p2c) val={vdd/2} rise=1
meas tran tphl trig v(pad) val={vio/2} fall=1 targ v(p2c) val={vdd/2} fall=1
echo "RES in_tplh $&tplh"
echo "RES in_tphl $&tphl"
.endc
.end
"""
    return d


def deck_seq(cell, mos, dr, vdd, vio, temp, off):
    h, ports = header(cell, mos, dr, temp)
    v = {"vdd": 0.0 if off == "vdd" else vdd, "iovdd": 0.0 if off == "iovdd" else vio}
    srcs = f"Vvdd vdd 0 {v['vdd']}\nVio iovdd 0 {v['iovdd']}\nVss vss 0 0\nViovss iovss 0 0\n"
    if "c2p_en" in ports:
        srcs += f"Ven c2p_en 0 {v['vdd']}\n"
    if "c2p" in ports:
        srcs += f"Vc2p c2p 0 {v['vdd']}\n"
    if off == "iovdd":
        # pad driven through 1 kohm: with IOVDD at 0 V the pad diodes to IOVDD conduct and an
        # ideal source would give unlimited current
        srcs += "Vpad padsrc 0 0\nRpad padsrc pad 1k\n"
    else:
        srcs += "Vpad pad 0 0\n"
    d = h + srcs + inst(cell, ports, {}) + "\n.control\n"
    # ipad > 0: current flowing from the source into the pad
    for tag, vp in (("pad0", 0.0), ("pad0v8", 0.8), ("pad2v0", 2.0), ("padhigh", 3.3)):
        d += f"""alter Vpad dc = {vp}
op
let ivdd = -i(Vvdd)
let iio = -i(Vio)
let ipad = -i(Vpad)
echo "RES ivdd_{tag} $&ivdd"
echo "RES iio_{tag} $&iio"
echo "RES ipad_{tag} $&ipad"
"""
        if "p2c" in ports:
            d += f'let p = v(p2c)\necho "RES p2c_{tag} $&p"\n'
    d += ".endc\n.end\n"
    return d


LATCH_CELLS = ["IOPadOut4mA", "IOPadOut30mA", "IOPadTriOut30mA", "IOPadInOut4mA"]
# gate states of the output stage: (ngate, pgate) high = IOVDD; o = not lvld_n in LevelUp(Inv)
GSTATES = {"hiz": (0, 1), "drive_low": (1, 1), "drive_high": (0, 0), "crowbar": (1, 0)}


def lu_nodes(cell):
    g = "xdut.xgatelu" if cell.startswith("IOPadOut") else "xdut.xgatedec"
    return {k: f"{g}.x{k}_levelup" for k in ("ngate", "pgate")}


def supplies_off_vdd(ports, vio):
    s = f"Vvdd vdd 0 0\nVio iovdd 0 {vio}\nVss vss 0 0\nViovss iovss 0 0\n"
    if "c2p_en" in ports:
        s += "Ven c2p_en 0 0\n"
    if "c2p" in ports:
        s += "Vc2p c2p 0 0\n"
    return s


def deck_latchop(cell, mos, dr, vdd, vio, temp):
    """VDD = 0, IOVDD on: which LevelUp state the DC operating point picks, and the node
    voltages of the cross coupled pair (equal lvld / lvld_n = metastable solution)."""
    h, ports = header(cell, mos, dr, temp)
    d = h + supplies_off_vdd(ports, vio) + "Rpad pad 0 1e9\n" + inst(cell, ports, {})
    d += ".control\nop\n"
    for k, n in lu_nodes(cell).items():
        for node in ("lvld", "lvld_n"):
            d += f'let v = v({n}.{node})\necho "RES {k}_{node} $&v"\n'
    d += 'let v = v(xdut.ngate)\necho "RES ngate $&v"\nlet v = v(xdut.pgate)\necho "RES pgate $&v"\n'
    d += 'let v = v(pad)\necho "RES vpad_open $&v"\nlet i = -i(Vio)\necho "RES iio $&i"\n'
    d += ".endc\n.end\n"
    return d


def deck_latchic(cell, mos, dr, vdd, vio, temp, state, padv):
    """VDD = 0, IOVDD on, LevelUp latches forced into one state with .ic (transient with uic;
    without power-on control the latch keeps the state on its own, with it every state ends in
    Hi-Z); pad open (1 Gohm), at 0 V or at IOVDD. Values at 9.99 us, I(IOVDD) averaged over
    9 .. 10 us; gates also at 0.2 us."""
    h, ports = header(cell, mos, dr, temp)
    ng, pg = GSTATES[state]
    ic = []
    for k, hi in (("ngate", ng), ("pgate", pg)):
        n = lu_nodes(cell)[k]
        # o high <=> lvld_n low
        ic += [f"v({n}.lvld_n)={0 if hi else vio}", f"v({n}.lvld)={vio if hi else 0}",
               f"v(xdut.{k})={vio if hi else 0}"]
    pad = "Rpad pad 0 1e9\n" if padv is None else f"Vpad pad 0 {padv}\n"
    d = h + supplies_off_vdd(ports, vio) + pad + inst(cell, ports, {})
    d += ".ic " + " ".join(ic) + "\n"
    d += f""".tran 1n 10u uic
.control
run
meas tran iio avg i(Vio) from=9u to=10u
meas tran ng find v(xdut.ngate) at=9.99u
meas tran pg find v(xdut.pgate) at=9.99u
meas tran ng0 find v(xdut.ngate) at=0.2u
meas tran pg0 find v(xdut.pgate) at=0.2u
meas tran vp find v(pad) at=9.99u
meas tran ipk min i(Vio) from=1n to=10u
let a = -iio
let b = -ipk
echo "RES iio $&a"
echo "RES iio_peak $&b"
echo "RES ngate $&ng"
echo "RES pgate $&pg"
echo "RES ngate_0u2 $&ng0"
echo "RES pgate_0u2 $&pg0"
echo "RES vpad $&vp"
"""
    if padv is not None:
        d += 'meas tran ip avg i(Vpad) from=9u to=10u\nlet b = -ip\necho "RES ipad_into_pad $&b"\n'
    d += ".endc\n.end\n"
    return d


def deck_ramp(cell, mos, dr, vdd, vio, temp, order):
    """Supply ramps (1 us each, 1 us apart), pad with 10 pF and 100 kohm to IOVSS, c2p = 0
    and c2p_en = 0 (core outputs low; they follow VDD). order: up_vdd_first, up_iovdd_first
    (from all 0 V), down_vdd_first, down_iovdd_first (from both on; VDD back on at the end of
    down_vdd_first is not simulated). Reports the gate / pad state and the IOVDD current in
    the window where only one supply is on, and the peak IOVDD current."""
    h, ports = header(cell, mos, dr, temp)
    def pwl(v, t_on, up):
        if up:
            return f"PWL(0 0 {t_on}u 0 {t_on+1}u {v})"
        return f"PWL(0 {v} {t_on}u {v} {t_on+1}u 0)"
    first, second = (1, 3)
    up = order.startswith("up")
    vdd_first = order.split("_", 1)[1] == "vdd_first"
    tv, ti = (first, second) if vdd_first else (second, first)
    srcs = f"Vvdd vdd 0 {pwl(vdd, tv, up)}\nVio iovdd 0 {pwl(vio, ti, up)}\n"
    srcs += "Vss vss 0 0\nViovss iovss 0 0\n"
    if "c2p_en" in ports:
        srcs += "Ven c2p_en 0 0\n"
    if "c2p" in ports:
        srcs += "Vc2p c2p 0 0\n"
    d = h + srcs + "Cpad pad 0 10p\nRpad pad 0 100k\n" + inst(cell, ports, {})
    tw = 2.9  # inside the window with one supply on
    d += f"""
.tran 2n 5u{' uic' if up else ''}
.control
run
meas tran ng find v(xdut.ngate) at={tw}u
meas tran pg find v(xdut.pgate) at={tw}u
meas tran vp find v(pad) at={tw}u
meas tran iw find i(Vio) at={tw}u
meas tran imin min i(Vio) from=0.1u to=5u
meas tran vpmax max v(pad) from=0.1u to=5u
let a = -iw
let b = -imin
echo "RES window_ngate $&ng"
echo "RES window_pgate $&pg"
echo "RES window_vpad $&vp"
echo "RES window_iio $&a"
echo "RES peak_iio $&b"
echo "RES vpad_max $&vpmax"
meas tran ngf find v(xdut.ngate) at=4.9u
meas tran pgf find v(xdut.pgate) at=4.9u
echo "RES end_ngate $&ngf"
echo "RES end_pgate $&pgf"
.endc
.end
"""
    return d


def deck_pocup(cell, mos, dr, vdd, vio, temp, state, padv):
    """Power-on control: IOVDD on, VDD = 0 until 3 us with the LevelUp latches forced into one
    state (.ic), VDD (and c2p_en with it) ramps 3 -> 4 us, c2p 0 until 6 us then VDD (pad
    drives low, then high). Gates must be Hi-Z before the ramp and follow the core after it."""
    h, ports = header(cell, mos, dr, temp)
    ng, pg = GSTATES[state]
    ic = []
    for k, hi in (("ngate", ng), ("pgate", pg)):
        n = lu_nodes(cell)[k]
        ic += [f"v({n}.lvld_n)={0 if hi else vio}", f"v({n}.lvld)={vio if hi else 0}",
               f"v(xdut.{k})={vio if hi else 0}"]
    srcs = (f"Vvdd vdd 0 PWL(0 0 3u 0 4u {vdd})\nVio iovdd 0 {vio}\nVss vss 0 0\n"
            "Viovss iovss 0 0\n")
    if "c2p_en" in ports:
        srcs += f"Ven c2p_en 0 PWL(0 0 3u 0 4u {vdd})\n"
    srcs += f"Vc2p c2p 0 PWL(0 0 6u 0 6.1u {vdd})\n"
    pad = "Rpad pad 0 1e9\n" if padv is None else f"Vpad pad 0 {padv}\n"
    d = h + srcs + pad + inst(cell, ports, {}) + ".ic " + " ".join(ic) + "\n"
    d += f""".tran 2n 8u uic
.control
run
meas tran ngoff find v(xdut.ngate) at=2.9u
meas tran pgoff find v(xdut.pgate) at=2.9u
meas tran ioff avg i(Vio) from=2.5u to=2.9u
meas tran nglow find v(xdut.ngate) at=5.9u
meas tran pglow find v(xdut.pgate) at=5.9u
meas tran nghigh find v(xdut.ngate) at=7.9u
meas tran pghigh find v(xdut.pgate) at=7.9u
meas tran vrel find v(vdd) when v(xdut.ngate)={vio/2} rise=1 from=3u
meas tran ipk min i(Vio) from=3u to=5.9u
let a = -ioff
let b = -ipk
echo "RES off_ngate $&ngoff"
echo "RES off_pgate $&pgoff"
echo "RES off_iio $&a"
echo "RES low_ngate $&nglow"
echo "RES low_pgate $&pglow"
echo "RES high_ngate $&nghigh"
echo "RES high_pgate $&pghigh"
echo "RES vdd_release $&vrel"
echo "RES ramp_peak_iio $&b"
"""
    if padv is not None:
        d += 'meas tran ip avg i(Vpad) from=2.5u to=2.9u\nlet c = -ip\necho "RES off_ipad $&c"\n'
    d += ".endc\n.end\n"
    return d


def deck_pocdown(cell, mos, dr, vdd, vio, temp, drive):
    """Power-on control: both supplies on, output driving (drive = "high" / "low"), VDD (and
    the core outputs with it) ramps down 2 -> 3 us with IOVDD on; pad 10 pF + 100 kohm to
    IOVSS. The output must end in Hi-Z; VDD where the driver is released."""
    h, ports = header(cell, mos, dr, temp)
    ramp = f"PWL(0 {vdd} 2u {vdd} 3u 0)"
    srcs = f"Vvdd vdd 0 {ramp}\nVio iovdd 0 {vio}\nVss vss 0 0\nViovss iovss 0 0\n"
    if "c2p_en" in ports:
        srcs += f"Ven c2p_en 0 {ramp}\n"
    srcs += f"Vc2p c2p 0 {ramp if drive == 'high' else 0}\n"
    d = h + srcs + "Cpad pad 0 10p\nRpad pad 0 100k\n" + inst(cell, ports, {})
    g, edge = ("pgate", "rise") if drive == "high" else ("ngate", "fall")
    d += f""".tran 2n 6u
.control
run
meas tran ngon find v(xdut.ngate) at=1.9u
meas tran pgon find v(xdut.pgate) at=1.9u
meas tran ngoff find v(xdut.ngate) at=5.9u
meas tran pgoff find v(xdut.pgate) at=5.9u
meas tran vpoff find v(pad) at=5.9u
meas tran ioff avg i(Vio) from=5u to=5.9u
meas tran vrel find v(vdd) when v(xdut.{g})={vio/2} {edge}=1 from=2u
meas tran ipk min i(Vio) from=2u to=5.9u
let a = -ioff
let b = -ipk
echo "RES on_ngate $&ngon"
echo "RES on_pgate $&pgon"
echo "RES off_ngate $&ngoff"
echo "RES off_pgate $&pgoff"
echo "RES off_vpad $&vpoff"
echo "RES off_iio $&a"
echo "RES vdd_release $&vrel"
echo "RES ramp_peak_iio $&b"
.endc
.end
"""
    return d


def deck_pocthr(cell, mos, dr, vdd, vio, temp, drive):
    """Power-on control, DC: static I(IOVDD) with VDD on (pad open, output driving low / high;
    includes the VDD detector), then VDD swept down to 0 V (core inputs follow VDD): VDD where
    the driving gate is forced off (ngate for drive low, pgate for drive high)."""
    h, ports = header(cell, mos, dr, temp)
    srcs = f"Vvdd vdd 0 {vdd}\nVio iovdd 0 {vio}\nVss vss 0 0\nViovss iovss 0 0\n"
    if "c2p_en" in ports:
        srcs += "Een c2p_en 0 vdd 0 1\n"
    srcs += "Ec2p c2p 0 vdd 0 1\n" if drive == "high" else "Vc2p c2p 0 0\n"
    d = h + srcs + "Rpad pad 0 1e9\n" + inst(cell, ports, {})
    g, edge = ("pgate", "rise") if drive == "high" else ("ngate", "fall")
    d += f""".control
op
let a = -i(Vio)
let b = -i(Vvdd)
let ng = v(xdut.ngate)
let pg = v(xdut.pgate)
echo "RES on_iio $&a"
echo "RES on_ivdd $&b"
echo "RES on_ngate $&ng"
echo "RES on_pgate $&pg"
dc Vvdd {vdd} 0 -0.002
meas dc vthr when v(xdut.{g})={vio/2} {edge}=1
echo "RES vdd_thr $&vthr"
.endc
.end
"""
    return d


def run(name, deck):
    sp = os.path.join(simdir, name + ".sp")
    open(sp, "w").write(deck)
    log = os.path.join(simdir, name + ".log")
    cmd = ["docker", "run", "--rm", "--cpu-shares", "128", "--network", "none",
           "-u", f"{os.getuid()}:{os.getgid()}", "-v", f"{pdk}:/pdk:ro", "-v", f"{simdir}:/s",
           "-w", "/s", "factory.symbioticeda.com/asic-all:dev",
           "ngspice", "-b", f"/s/{name}.sp"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    open(log, "w").write(r.stdout + r.stderr)
    res = dict(re.findall(r"^RES (\S+) (\S+)", r.stdout, re.M))
    if not res or "rror" in r.stderr and not res:
        res["error"] = (r.stderr.strip().splitlines() or ["?"])[-1][:80]
    return name, res


todo = []
for mos, dr, vdd, vio, temps in CORNERS:
    for temp in temps:
        k = f"{mos}_{temp}"
        if "drive" in tests:
            for c in OUTS:
                todo.append((f"drive_{c}_{k}", deck_drive, (c, mos, dr, vdd, vio, temp)))
                todo.append((f"tran_{c}_{k}", deck_tran, (c, mos, dr, vdd, vio, temp)))
        if "hiz" in tests:
            for c in OUTS[3:]:
                todo.append((f"hiz_{c}_{k}", deck_hiz, (c, mos, dr, vdd, vio, temp)))
        if "vin" in tests:
            for c in INS:
                todo.append((f"vin_{c}_{k}", deck_vin, (c, mos, dr, vdd, vio, temp)))
                todo.append((f"vdel_{c}_{k}", deck_vdel, (c, mos, dr, vdd, vio, temp)))
for mos, dr, vdd, vio, temps in VIN_EXTRA:
    for temp in temps:
        k = f"{mos}_{temp}_v{vdd}_io{vio}"
        if "vin" in tests:
            for c in INS:
                todo.append((f"vin_{c}_{k}", deck_vin, (c, mos, dr, vdd, vio, temp)))
                todo.append((f"vdel_{c}_{k}", deck_vdel, (c, mos, dr, vdd, vio, temp)))
if "seq" in tests:
    for c in ("IOPadIn", "IOPadOut4mA", "IOPadOut30mA", "IOPadTriOut4mA", "IOPadInOut4mA",
              "IOPadInOut30mA", "IOPadAnalog", "IOPadIOVdd", "IOPadVdd"):
        for off in ("vdd", "iovdd"):
            todo.append((f"seq_{c}_{off}off", deck_seq, (c, "tt", "tt", 1.2, 3.3, 25, off)))

if "latch" in tests:
    for c in LATCH_CELLS:
        todo.append((f"latchop_{c}", deck_latchop, (c, "tt", "tt", 1.2, 3.3, 25)))
        for st in GSTATES:
            for pv, pt in ((None, "open"), (0.0, "pad0"), (3.3, "padhigh")):
                todo.append((f"latchic_{c}_{st}_{pt}", deck_latchic,
                             (c, "tt", "tt", 1.2, 3.3, 25, st, pv)))
        for order in ("up_vdd_first", "up_iovdd_first", "down_vdd_first", "down_iovdd_first"):
            todo.append((f"ramp_{c}_{order}", deck_ramp, (c, "tt", "tt", 1.2, 3.3, 25, order)))

if "poc" in tests:
    for c in LATCH_CELLS:
        for st in GSTATES:
            for pv, pt in ((None, "open"), (0.0, "pad0"), (3.3, "padhigh")):
                todo.append((f"pocup_{c}_{st}_{pt}", deck_pocup,
                             (c, "tt", "tt", 1.2, 3.3, 25, st, pv)))
        for drv in ("high", "low"):
            todo.append((f"pocdown_{c}_{drv}", deck_pocdown, (c, "tt", "tt", 1.2, 3.3, 25, drv)))
    for mos, dr, vdd, vio, temps in CORNERS:
        for temp in temps:
            for c in OUTS:
                for drv in ("high", "low"):
                    todo.append((f"pocthr_{c}_{mos}_{temp}_{drv}", deck_pocthr,
                                 (c, mos, dr, vdd, vio, temp, drv)))

flt = os.environ.get("FILTER")
if flt:
    todo = [t for t in todo if re.search(flt, t[0])]
with ThreadPoolExecutor(jobs) as ex:
    results = list(ex.map(lambda a: run(a[0], a[1](*a[2])), todo))
# results of earlier runs (other tests / FILTER subsets) are kept, the new ones replace theirs
rpath = os.path.join(simdir, "results.txt")
old = {}
if os.path.exists(rpath):
    for line in open(rpath):
        if line.strip():
            old[line.split()[0]] = line.rstrip("\n")
for name, res in results:
    old[name] = name + " " + " ".join(f"{k}={v}" for k, v in res.items())
with open(rpath, "w") as f:
    for name in sorted(old):
        f.write(old[name] + "\n")
print(f"{len(results)} simulations, results in {simdir}/results.txt")
