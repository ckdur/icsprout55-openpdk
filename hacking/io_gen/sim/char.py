#!/usr/bin/env python3
"""NLDM liberty of the ics55io IO cells from ngspice characterization of their netlists.

    python3 sim/char.py SPICE OUTDIR [CORNER ...]     (SPICE: iocell_gen/ics55io/spice/ics55io.spice)

PRE-LAYOUT: the netlist is the generator's schematic (the one the layout is LVS clean against),
with no extracted parasitics: no wire R / C inside the cells; the bond pad / pad metal is one lumped
0.52 pF estimate at the pad pin (CBONDPAD).
Device models: libs.tech/ngspice (ICS55 v2 hspice library, mounted read-only, PDK_NGSPICE).

Corners (the STA_CORNERS of libs.tech/librelane/config.tcl; VDD / IOVDD):
  tt_025C_1v20  tt  1.20 / 3.30 V   25 C        ss_125C_1v08  ss  1.08 / 2.97 V  125 C
  ss_n40C_1v08  ss  1.08 / 2.97 V  -40 C        ff_n40C_1v32  ff  1.32 / 3.63 V  -40 C
  ff_125C_1v32  ff  1.32 / 3.63 V  125 C
Measurements (thresholds as the 9-track standard cells: delay 50 % / 50 %, transition 20 % - 80 %,
slew_derate 1; input ramps are linear with the 20-80 time of the index):
  c2p -> pad       (Out, TriOut / InOut enabled): delay / transition vs c2p slew x pad load
  pad -> p2c       (In, InOut disabled): delay / transition vs pad slew x p2c load
  c2p_en -> pad    three_state_enable (pad from high-Z, 100 Mohm keeper to the other level) vs
                   c2p_en slew x pad load; three_state_disable: c2p_en (50 %) to the gate of the
                   output transistor that was on crossing 50 % of IOVDD (the driver is off; with a
                   capacitive load the pad itself does not move), vs c2p_en slew only
  bond pad         0.52 pF estimate at the pad pin in every deck (CBONDPAD below)
  capacitance      charge drawn by a 0.1 ns (core pins) / 1 ns (pad) ramp over the full swing / V
                   (pad: input pads and tri-state / inout pads disabled)
No power tables, no leakage (not characterized). Results: OUTDIR/raw/*.log, OUTDIR/ics55io_<corner>.lib
"""
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

spice = os.path.abspath(sys.argv[1])
out = os.path.abspath(sys.argv[2])
want = sys.argv[3:]
pdk = os.environ.get("PDK_NGSPICE",
                     "/home/ckdur/claude-fill/openpdk-v2/icsprout55/libs.tech/ngspice")
jobs = int(os.environ.get("JOBS", "4"))
raw = os.path.join(out, "raw")
os.makedirs(raw, exist_ok=True)

CORNERS = [  # name, mos, dio/res, vdd, iovdd, temp
    ("tt_025C_1v20", "tt", "tt", 1.20, 3.30, 25),
    ("ss_125C_1v08", "ss", "ss", 1.08, 2.97, 125),
    ("ss_n40C_1v08", "ss", "ss", 1.08, 2.97, -40),
    ("ff_n40C_1v32", "ff", "ff", 1.32, 3.63, -40),
    ("ff_125C_1v32", "ff", "ff", 1.32, 3.63, 125),
]
if want:
    CORNERS = [c for c in CORNERS if c[0] in want]
SL_CORE = [0.02, 0.05, 0.1, 0.2, 0.5]     # ns, 20-80
LD_PAD = [2.0, 5.0, 10.0, 20.0, 50.0]     # pF
SL_PAD = [0.1, 0.3, 1.0, 3.0, 10.0]       # ns, 20-80
LD_CORE = [0.002, 0.005, 0.01, 0.03, 0.1]  # pF
# bond pad estimate (C4MIO_Bondpad, 63 x 63 um T4M2): area + edge capacitance of T4M2 from the tech
# LEF (CPERSQDIST 0.0001299 pF/um2, EDGECAPACITANCE 0.0000368 pF/um): 0.516 + 0.009 pF. Rough, on
# the high side (the LEF values are for routing in dense surroundings); added at the pad pin in
# every deck, so it is in the tables and in the pad pin capacitance.
CBONDPAD = 0.52
DRIVE_SS = {"4mA": 1.2e-3, "16mA": 4.6e-3, "30mA": 8.7e-3}  # A, IOL at 0.4 V ss 125 C (sim_results)

OUTS = [f"IOPad{t}{d}" for t in ("Out", "TriOut", "InOut") for d in ("4mA", "16mA", "30mA")]
CELLS = ["IOPadIn", *OUTS, "IOPadAnalog", "IOPadVdd", "IOPadVss", "IOPadIOVdd", "IOPadIOVss"]

text = open(spice).read()
import hashlib
NETHASH = hashlib.sha256(text.encode()).hexdigest()[:16]
PORTS = {m.group(1)[len("C4MIO_"):]: m.group(2).split()
         for m in re.finditer(r"(?m)^\.subckt (C4MIO_\S+) (.*)$", text)}


def header(cell, mos, dr, temp, vdd, vio):
    lib = "/pdk/ICsprout_55LLULP1225_V1p1_hsp.lib"
    return (f"* {cell} {mos} {temp}C\n.lib '{lib}' {mos}_mos\n.lib '{lib}' {dr}_dio\n"
            f".lib '{lib}' {dr}_res\n.include '/net/ics55io.spice'\n.temp {temp}\n"
            f".option method=gear reltol=1e-4\n"
            f"Vvdd vdd 0 {vdd}\nVio iovdd 0 {vio}\nVss vss 0 0\nViovss iovss 0 0\n"
            f"Xdut {' '.join(PORTS[cell])} C4MIO_{cell}\n"
            + (f"Cbondpad pad 0 {CBONDPAD}p\n" if "pad" in PORTS[cell] else ""))


def ramp(sl):
    """full 0-100 % ramp time for a 20-80 % slew"""
    return sl/0.6


def tw_of(cell, ld_pf, vio, sl):
    d = next((k for k in DRIVE_SS if cell.endswith(k)), "4mA")
    return 3e-9 + 2*ramp(sl)*1e-9 + 6*ld_pf*1e-12*vio/DRIVE_SS[d]


def loop_deck(cell, corner, arc):
    """One deck per arc: loops over the index values inside ngspice."""
    name, mos, dr, vdd, vio, temp = corner
    h = header(cell, mos, dr, temp, vdd, vio)
    ports = PORTS[cell]
    body = ""
    ctrl = ".control\nset noaskquit\n"
    if arc == "c2p_pad":
        en = f"Ven c2p_en 0 {vdd}\n" if "c2p_en" in ports else ""
        p2c = "Cp2c p2c 0 1f\n" if "p2c" in ports else ""
        body = en + p2c + f"Vin c2p 0 PULSE(0 {vdd} 1n 0.1n 0.1n 10n 20n)\nCload pad 0 1p\n"
        for sl in SL_CORE:
            for ld in LD_PAD:
                tw = tw_of(cell, ld, vio, sl)
                r = ramp(sl)*1e-9
                ctrl += (f"alter @Vin[pulse] = [ 0 {vdd} 1n {r:.4e} {r:.4e} {tw:.4e} {2*tw+2*r:.4e} ]\n"
                         f"alter Cload {ld}p\n"
                         f"tran {tw/500:.4e} {2*tw+3e-9:.4e}\n")
                ctrl += meas_pair("v(c2p)", vdd, "v(pad)", vio, f"{sl} {ld}")
    elif arc == "pad_p2c":
        en = "Ven c2p_en 0 0\nVc2p c2p 0 0\n" if "c2p_en" in ports else ""
        body = en + f"Vin pad 0 PULSE(0 {vio} 1n 1n 1n 10n 20n)\nCload p2c 0 1f\n"
        for sl in SL_PAD:
            for ld in LD_CORE:
                r = ramp(sl)*1e-9
                tw = 4e-9 + 2*r
                ctrl += (f"alter @Vin[pulse] = [ 0 {vio} 1n {r:.4e} {r:.4e} {tw:.4e} {2*tw+2*r:.4e} ]\n"
                         f"alter Cload {ld}p\n"
                         f"tran {tw/1000:.4e} {2*tw+3e-9:.4e}\n")
                ctrl += meas_pair("v(pad)", vio, "v(p2c)", vdd, f"{sl} {ld}")
    elif arc in ("en_rise", "en_fall"):
        hi = arc == "en_rise"
        body = (f"Vc2p c2p 0 {vdd if hi else 0}\nRkeep pad {'0' if hi else 'iovdd'} 1e8\n"
                + ("Cp2c p2c 0 1f\n" if "p2c" in ports else "")
                + f"Vin c2p_en 0 PULSE(0 {vdd} 1n 0.1n 0.1n 10n 20n)\nCload pad 0 1p\n")
        gate = "v(xdut.pgate)" if hi else "v(xdut.ngate)"
        for sl in SL_CORE:
            for ld in LD_PAD:
                tw = tw_of(cell, ld, vio, sl)
                r = ramp(sl)*1e-9
                ctrl += (f"alter @Vin[pulse] = [ 0 {vdd} 1n {r:.4e} {r:.4e} {tw:.4e} {2*tw+2*r:.4e} ]\n"
                         f"alter Cload {ld}p\ntran {tw/500:.4e} {2*tw+3e-9:.4e}\n")
                d = "rise" if hi else "fall"
                lo_, hi_ = (0.2*vio, 0.8*vio) if hi else (0.8*vio, 0.2*vio)
                ctrl += (f"meas tran en trig v(c2p_en) val={vdd/2} rise=1 targ v(pad) val={vio/2} {d}=1\n"
                         f"meas tran tr trig v(pad) val={lo_} {d}=1 targ v(pad) val={hi_} {d}=1\n"
                         f"meas tran dis trig v(c2p_en) val={vdd/2} fall=1 targ {gate} val={vio/2} "
                         f"{'rise' if hi else 'fall'}=1\n"
                         f'echo "RES {sl} {ld} $&en $&tr $&dis"\n')
    elif arc == "capcore":
        for pin in ("c2p", "c2p_en"):
            if pin in ports:
                body += f"V{pin} {pin} 0 PULSE(0 {vdd} 1n 0.1n 0.1n 5n 20n)\n"
        for p in ("p2c", "padres"):
            if p in ports:
                body += f"C{p} {p} 0 1f\n"
        body += "Cload pad 0 10p\n"
        ctrl += "tran 2p 12n\n"
        for pin in ("c2p", "c2p_en"):
            if pin in ports:
                ctrl += (f"meas tran q_{pin}_r integ i(V{pin}) from=0.9n to=3n\n"
                         f"meas tran q_{pin}_f integ i(V{pin}) from=6n to=8.5n\n"
                         f"let c = -q_{pin}_r/{vdd}*1e12\nlet d = q_{pin}_f/{vdd}*1e12\n"
                         f'echo "RES {pin} $&c $&d"\n')
    elif arc == "cappad":
        for pin in ("c2p", "c2p_en"):
            if pin in ports:
                body += f"V{pin} {pin} 0 0\n"
        for p in ("p2c", "padres"):
            if p in ports:
                body += f"C{p} {p} 0 1f\n"
        body += f"Vpad pad 0 PULSE(0 {vio} 1n 1n 1n 5n 20n)\n"
        ctrl += "tran 2p 12n\n"
        ctrl += (f"meas tran q_pad_r integ i(Vpad) from=0.9n to=4n\n"
                 f"meas tran q_pad_f integ i(Vpad) from=6n to=9.5n\n"
                 f"let c = -q_pad_r/{vio}*1e12\nlet d = q_pad_f/{vio}*1e12\n"
                 f'echo "RES pad $&c $&d"\n')
    ctrl += ".endc\n.end\n"
    return h + body + ctrl


def meas_pair(vin, vi, vout, vo, tag):
    s = ""
    for e, (lo, hi) in (("rise", (0.2, 0.8)), ("fall", (0.8, 0.2))):
        s += (f"meas tran d_{e} trig {vin} val={vi/2} {e}=1 targ {vout} val={vo/2} {e}=1\n"
              f"meas tran t_{e} trig {vout} val={lo*vo} {e}=1 targ {vout} val={hi*vo} {e}=1\n")
    s += f'echo "RES {tag} $&d_rise $&t_rise $&d_fall $&t_fall"\n'
    return s


def run(job):
    cell, corner, arc = job
    name = f"{cell}_{arc}_{corner[0]}"
    sp = os.path.join(raw, name + ".sp")
    deck = f"* netlist sha256 {NETHASH}\n" + loop_deck(cell, corner, arc)
    log = os.path.join(raw, name + ".log")
    # reuse a result of the same deck and netlist
    same = (os.path.exists(sp) and open(sp).read() == deck and os.path.exists(log)
            and "RES" in open(log).read() and not os.environ.get("FORCE"))
    open(sp, "w").write(deck)
    if not same:
        cmd = ["docker", "run", "--rm", "--cpu-shares", "128", "--network", "none",
               "-u", f"{os.getuid()}:{os.getgid()}", "-v", f"{pdk}:/pdk:ro",
               "-v", f"{os.path.dirname(spice)}:/net:ro", "-v", f"{raw}:/s", "-w", "/s",
               "factory.symbioticeda.com/asic-all:dev", "ngspice", "-b", f"/s/{name}.sp"]
        r = subprocess.run(cmd, capture_output=True, text=True)
        open(log, "w").write(r.stdout + r.stderr)
    res = [l.split()[1:] for l in open(log).read().splitlines() if l.startswith("RES ")]
    return job, res


def arcs_of(cell):
    a = []
    if cell.startswith(("IOPadOut", "IOPadTriOut", "IOPadInOut")):
        a.append("c2p_pad")
    if cell.startswith(("IOPadTriOut", "IOPadInOut")):
        a += ["en_rise", "en_fall"]
    if cell in ("IOPadIn",) or cell.startswith("IOPadInOut"):
        a.append("pad_p2c")
    if cell.startswith(("IOPadOut", "IOPadTriOut", "IOPadInOut")):
        a.append("capcore")
    if cell == "IOPadIn" or cell.startswith(("IOPadTriOut", "IOPadInOut")) or cell == "IOPadAnalog":
        a.append("cappad")
    return a


jobs_l = [(c, k, a) for k in CORNERS for c in CELLS for a in arcs_of(c)]
with ThreadPoolExecutor(jobs) as ex:
    results = list(ex.map(run, jobs_l))
R = {(j[0], j[1][0], j[2]): r for j, r in results}


# ---------------------------------------------------------------------------- liberty
def table(tmpl, i1, i2, vals, ind="        "):
    s = f"{ind}{tmpl} {{\n"
    if i2 is None:
        s = f"{ind}{tmpl} {{\n{ind}  index_1 (\"{', '.join(map(str, i1))}\");\n"
        s += f"{ind}  values (\"{', '.join(f'{v:.4f}' for v in vals)}\");\n{ind}}}\n"
        return s
    s += f"{ind}  index_1 (\"{', '.join(map(str, i1))}\");\n"
    s += f"{ind}  index_2 (\"{', '.join(map(str, i2))}\");\n{ind}  values ( \\\n"
    rows = [f"{ind}    \"{', '.join(f'{v:.4f}' for v in row)}\"" for row in vals]
    s += ", \\\n".join(rows) + f" \\\n{ind}  );\n{ind}}}\n"
    return s


def grid(res, i1, i2, col):
    """res rows: [sl, ld, v...] -> 2D list [i1][i2] of float(col) in ns"""
    m = {}
    for row in res:
        try:
            m[(float(row[0]), float(row[1]))] = float(row[col])*1e9
        except (ValueError, IndexError):
            m[(float(row[0]), float(row[1]))] = float("nan")
    g = [[m.get((a, b), float("nan")) for b in i2] for a in i1]
    for row in g:
        for v in row:
            if v != v or v <= 0:
                raise SystemExit(f"bad characterization value in {res[:2]}...")
    return g


def caps(cell, corner):
    res = R.get((cell, corner, "capcore"), []) + R.get((cell, corner, "cappad"), [])
    return {r[0]: max(float(r[1]), float(r[2])) for r in res}


def write_lib(corner):
    name, mos, dr, vdd, vio, temp = corner
    cn = name
    L = [f"library (ics55io_{cn}) {{",
         "  /* ics55io IO cells (c4m-flexio port to ICsprout 55 nm, hacking/io_gen/sim/char.py).",
         "     EXPERIMENTAL, PRE-LAYOUT: characterized on the schematic netlist (no extracted",
         "     parasitics, no pad metal capacitance), ngspice with the ICS55 v2 models.",
         "     No power / leakage data. Not silicon proven, not ESD / latch-up qualified.",
         "     No power-on control: VDD up before IOVDD, IOVDD down before VDD. */",
         '  delay_model : table_lookup;', '  time_unit : "1ns";', '  voltage_unit : "1V";',
         '  current_unit : "1mA";', '  pulling_resistance_unit : "1kohm";',
         '  capacitive_load_unit (1, pf);', '  leakage_power_unit : "1nW";',
         "  input_threshold_pct_rise : 50;", "  input_threshold_pct_fall : 50;",
         "  output_threshold_pct_rise : 50;", "  output_threshold_pct_fall : 50;",
         "  slew_lower_threshold_pct_rise : 20;", "  slew_lower_threshold_pct_fall : 20;",
         "  slew_upper_threshold_pct_rise : 80;", "  slew_upper_threshold_pct_fall : 80;",
         "  slew_derate_from_library : 1;",
         f"  nom_process : 1;", f"  nom_temperature : {temp};", f"  nom_voltage : {vdd};",
         f"  voltage_map (VDD, {vdd});", f"  voltage_map (VSS, 0);",
         f"  voltage_map (IOVDD, {vio});", f"  voltage_map (IOVSS, 0);",
         f"  operating_conditions ({cn}) {{", f"    process : 1;", f"    temperature : {temp};",
         f"    voltage : {vdd};", "  }", f"  default_operating_conditions : {cn};",
         "  lu_table_template (core_to_pad) {", "    variable_1 : input_net_transition;",
         "    variable_2 : total_output_net_capacitance;",
         f"    index_1 (\"{', '.join(map(str, SL_CORE))}\");",
         f"    index_2 (\"{', '.join(map(str, LD_PAD))}\");", "  }",
         "  lu_table_template (pad_to_core) {", "    variable_1 : input_net_transition;",
         "    variable_2 : total_output_net_capacitance;",
         f"    index_1 (\"{', '.join(map(str, SL_PAD))}\");",
         f"    index_2 (\"{', '.join(map(str, LD_CORE))}\");", "  }",
         "  lu_table_template (disable_1d) {", "    variable_1 : input_net_transition;",
         f"    index_1 (\"{', '.join(map(str, SL_CORE))}\");", "  }",
         ]
    pg = {"vdd": ("VDD", "primary_power"), "vss": ("VSS", "primary_ground"),
          "iovdd": ("IOVDD", "primary_power"), "iovss": ("IOVSS", "primary_ground")}
    for cell in CELLS:
        ports = PORTS[cell]
        L += [f"  cell (C4MIO_{cell}) {{", f"    area : {80*180};", "    pad_cell : true;",
              "    dont_touch : true;", "    dont_use : true;"]
        for p in ports:
            if p in pg:
                L += [f"    pg_pin ({p}) {{", f"      voltage_name : {pg[p][0]};",
                      f"      pg_type : {pg[p][1]};", "    }"]
        cp = caps(cell, name)
        core_rel = ["      related_power_pin : vdd;", "      related_ground_pin : vss;"]
        io_rel = ["      related_power_pin : iovdd;", "      related_ground_pin : iovss;"]
        for p in ("c2p", "c2p_en"):
            if p in ports:
                L += [f"    pin ({p}) {{", "      direction : input;", *core_rel,
                      f"      capacitance : {cp[p]:.5f};", f"      max_transition : {SL_CORE[-1]};",
                      "    }"]
        if "p2c" in ports:
            res = R[(cell, name, "pad_p2c")]
            L += ["    pin (p2c) {", "      direction : output;", *core_rel,
                  '      function : "pad";', f"      max_capacitance : {LD_CORE[-1]};",
                  "      timing () {", "        related_pin : \"pad\";",
                  "        timing_sense : positive_unate;", "        timing_type : combinational;"]
            L.append(table("cell_rise (pad_to_core)", SL_PAD, LD_CORE, grid(res, SL_PAD, LD_CORE, 2)))
            L.append(table("rise_transition (pad_to_core)", SL_PAD, LD_CORE, grid(res, SL_PAD, LD_CORE, 3)))
            L.append(table("cell_fall (pad_to_core)", SL_PAD, LD_CORE, grid(res, SL_PAD, LD_CORE, 4)))
            L.append(table("fall_transition (pad_to_core)", SL_PAD, LD_CORE, grid(res, SL_PAD, LD_CORE, 5)))
            L += ["      }", "    }"]
        if "pad" in ports:
            if cell == "IOPadIn":
                L += ["    pin (pad) {", "      direction : input;", "      is_pad : true;", *io_rel,
                      f"      capacitance : {cp['pad']:.4f};", f"      max_transition : {SL_PAD[-1]};",
                      "    }"]
            elif cell == "IOPadAnalog":
                L += ["    pin (pad) {", "      direction : inout;", "      is_pad : true;", *io_rel,
                      f"      capacitance : {cp['pad']:.4f};", "    }",
                      "    pin (padres) {", "      direction : inout;", *io_rel, "    }"]
            elif cell in OUTS:
                tri = "c2p_en" in ports
                d = "inout" if cell.startswith("IOPadInOut") else "output"
                L += ["    pin (pad) {", f"      direction : {d};", "      is_pad : true;", *io_rel,
                      '      function : "c2p";', f"      max_capacitance : {LD_PAD[-1]};"]
                if tri:
                    L += ['      three_state : "!c2p_en";', f"      capacitance : {cp['pad']:.4f};"]
                if cell.startswith("IOPadInOut"):
                    L.append(f"      max_transition : {SL_PAD[-1]};")
                res = R[(cell, name, "c2p_pad")]
                L += ["      timing () {", '        related_pin : "c2p";',
                      "        timing_sense : positive_unate;", "        timing_type : combinational;"]
                L.append(table("cell_rise (core_to_pad)", SL_CORE, LD_PAD, grid(res, SL_CORE, LD_PAD, 2)))
                L.append(table("rise_transition (core_to_pad)", SL_CORE, LD_PAD, grid(res, SL_CORE, LD_PAD, 3)))
                L.append(table("cell_fall (core_to_pad)", SL_CORE, LD_PAD, grid(res, SL_CORE, LD_PAD, 4)))
                L.append(table("fall_transition (core_to_pad)", SL_CORE, LD_PAD, grid(res, SL_CORE, LD_PAD, 5)))
                L.append("      }")
                if tri:
                    er, ef = R[(cell, name, "en_rise")], R[(cell, name, "en_fall")]
                    L += ["      timing () {", '        related_pin : "c2p_en";',
                          "        timing_sense : positive_unate;",
                          "        timing_type : three_state_enable;"]
                    L.append(table("cell_rise (core_to_pad)", SL_CORE, LD_PAD, grid(er, SL_CORE, LD_PAD, 2)))
                    L.append(table("rise_transition (core_to_pad)", SL_CORE, LD_PAD, grid(er, SL_CORE, LD_PAD, 3)))
                    L.append(table("cell_fall (core_to_pad)", SL_CORE, LD_PAD, grid(ef, SL_CORE, LD_PAD, 2)))
                    L.append(table("fall_transition (core_to_pad)", SL_CORE, LD_PAD, grid(ef, SL_CORE, LD_PAD, 3)))
                    L.append("      }")
                    # disable: 1D over the c2p_en slew (load independent, see header)
                    dr_ = [grid(er, SL_CORE, LD_PAD, 4)[i][0] for i in range(len(SL_CORE))]
                    df_ = [grid(ef, SL_CORE, LD_PAD, 4)[i][0] for i in range(len(SL_CORE))]
                    L += ["      timing () {", '        related_pin : "c2p_en";',
                          "        timing_sense : negative_unate;",
                          "        timing_type : three_state_disable;"]
                    # cell_rise: pad leaves the low state (driven low before) = ngate falling
                    L.append(table("cell_rise (disable_1d)", SL_CORE, None, df_))
                    L.append(table("cell_fall (disable_1d)", SL_CORE, None, dr_))
                    # the pad goes high-Z: no output transition (scalar 0, the convention of
                    # the vendor IO liberty; OpenSTA wants the groups)
                    L += ['        rise_transition (scalar) { values ("0"); }',
                          '        fall_transition (scalar) { values ("0"); }']
                    L.append("      }")
                L.append("    }")
        L.append("  }")
    L.append("}")
    p = os.path.join(out, f"ics55io_{name}.lib")
    open(p, "w").write("\n".join(L) + "\n")
    return p


for k in CORNERS:
    print("wrote", write_lib(k))
