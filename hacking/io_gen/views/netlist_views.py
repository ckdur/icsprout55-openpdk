#!/usr/bin/env python3
"""CDL, ngspice netlist, Verilog models and cell list of the ics55io library.

    python3 netlist_views.py SRC OUTLIB CELL...      (SRC: work/out/<tag>, OUTLIB: iocell_gen/ics55io)

- cdl/ics55io.cdl: the per cell CDLs of the generator merged; a subcircuit used by several cells is
  written once (the copies are checked to be identical). The resistor re_ppo_sab_2t is a device of
  the LVS deck; the generator writes an empty stub subcircuit for it, which is kept (as in the CDLs
  the cells were LVS checked against).
- spice/ics55io.spice: ngspice version for simulation with libs.tech/ngspice (MOS as X instances of
  the model subcircuits, resistor with lower case w / l, stub removed).
- verilog/ics55io.v (functional, supply pins under `ifdef USE_POWER_PINS) and ics55io_bb.v
  (blackboxes); cell_list.
Cell names keep the generator prefix (C4MIO_); Corner and Bondpad have the lower left corner at the
origin in the GDS / LEF (klayout_views.py), which does not change their netlists.
"""
import os
import re
import sys

src, out, cells = sys.argv[1], sys.argv[2], sys.argv[3:]
LIB = "ics55io"
SUPPLIES = ["vss", "vdd", "iovss", "iovdd"]


def subckts(text):
    """{name: (ports, full text)} in file order."""
    res = {}
    for m in re.finditer(r"(?ims)^\.subckt\s+(\S+)([^\n]*)\n.*?^\.ends[^\n]*\n", text):
        res[m.group(1)] = (m.group(2).split(), m.group(0))
    return res


merged, order, ports_of = {}, [], {}
for c in cells:
    t = open(os.path.join(src, f"C4MIO_{c}.cdl")).read()
    for name, (ports, body) in subckts(t).items():
        if name in merged:
            if merged[name] != body:
                raise SystemExit(f"subckt {name} differs between cells ({c})")
            continue
        merged[name] = body
        order.append(name)
        ports_of[name] = ports

hdr = ("* ics55io IO cells (c4m-flexio port to ICsprout 55 nm, hacking/io_gen), LVS netlists\n"
       "* EXPERIMENTAL: not silicon proven, not ESD / latch-up qualified\n"
       "* re_ppo_sab_2t: empty stub, the resistor is a device of the LVS deck\n\n")
for d in ("cdl", "spice", "verilog"):
    os.makedirs(os.path.join(out, d), exist_ok=True)
open(os.path.join(out, "cdl", f"{LIB}.cdl"), "w").write(hdr + "\n".join(merged[n] for n in order))

# ngspice
lines = []
for n in order:
    if n == "re_ppo_sab_2t":
        continue
    for l in merged[n].split("\n"):
        if l[:1] == "M":
            l = "X" + l
        elif l[:1] == "X" and "re_ppo_sab_2t" in l:
            l = re.sub(r"\bL=", "l=", re.sub(r"\bW=", "w=", l))
        lines.append(l)
open(os.path.join(out, "spice", f"{LIB}.spice"), "w").write(
    "* ics55io IO cells, ngspice netlist (models: libs.tech/ngspice, MOS and resistor as\n"
    "* subcircuits; .option scale=0.9 is in the model library)\n\n" + "\n".join(lines))

# Verilog
FUNC = {
    "IOPadIn": ("assign p2c = pad;", {"pad": "input", "p2c": "output"}),
    "IOPadOut": ("assign pad = c2p;", {"c2p": "input", "pad": "output"}),
    "IOPadTriOut": ("assign pad = c2p_en ? c2p : 1'bz;",
                    {"c2p": "input", "c2p_en": "input", "pad": "output"}),
    "IOPadInOut": ("assign pad = c2p_en ? c2p : 1'bz;\n  assign p2c = pad;",
                   {"c2p": "input", "c2p_en": "input", "pad": "inout", "p2c": "output"}),
    "IOPadAnalog": ("", {"pad": "inout", "padres": "inout"}),
}


def kind(c):
    for k in ("IOPadInOut", "IOPadTriOut", "IOPadOut", "IOPadIn", "IOPadAnalog"):
        if c.startswith(k):
            return k
    return None


def module(c, bb):
    ports = ports_of[f"C4MIO_{c}"]
    sup = [p for p in ports if p in SUPPLIES]
    sig = [p for p in ports if p not in SUPPLIES]
    k = kind(c)
    body, dirs = FUNC.get(k, ("", {}))
    s = (f"(* blackbox *)\n" if bb else "") + f"module C4MIO_{c} (\n"
    lines = [f"  inout {p}" for p in sup] + [f"  {dirs.get(p, 'inout')} {p}" for p in sig]
    # every line but the last gets a comma; the supplies come first, so with signals after them
    # the commas do not depend on USE_POWER_PINS (a cell with supplies only ends in the block)
    lines = [l + ("," if i < len(lines) - 1 else "") for i, l in enumerate(lines)]
    if sup:
        s += "`ifdef USE_POWER_PINS\n" + "\n".join(lines[:len(sup)]) + "\n`endif\n"
    if sig:
        s += "\n".join(lines[len(sup):]) + "\n"
    s += ");\n"
    if body and not bb:
        s += "  " + body + "\n"
    s += "endmodule\n"
    return s


vhdr = ("// ics55io IO cells (c4m-flexio port to ICsprout 55 nm, hacking/io_gen)\n"
        "// EXPERIMENTAL: not silicon proven, not ESD / latch-up qualified. The pads have no\n"
        "// power-on control: VDD must be up before IOVDD, IOVDD down before VDD (README).\n"
        "`timescale 1ns/1ps\n\n")
open(os.path.join(out, "verilog", f"{LIB}.v"), "w").write(
    vhdr + "\n".join(module(c, False) for c in cells))
open(os.path.join(out, "verilog", f"{LIB}_bb.v"), "w").write(
    vhdr + "\n".join(module(c, True) for c in cells))
open(os.path.join(out, "cell_list"), "w").write("\n".join(f"C4MIO_{c}" for c in cells) + "\n")
print(f"{LIB}: {len(cells)} cells, {len(order)} subcircuits -> {out}")
