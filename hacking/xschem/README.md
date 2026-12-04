# xschem kit generators and checks

Generators and checks of `icsprout55/libs.tech/xschem` (user documentation there:
`libs.tech/xschem/README.md`). All run in the tools container (xschem 3.4.8, ngspice 47,
KLayout 0.30 with its Python module); `gen_xschem.py` and `gen_tests.py` need plain Python only.

| script | does |
|---|---|
| `gen_xschem.py devices` | device symbols `libs.tech/xschem/ics55_pr/*.sym`, `corner.sym`, `gallery.sch` from the KLayout PCell library (`libs.tech/klayout/python/ics55_pycell_lib`: device list, parameters, defaults, pin order, model names; imported without `pya`) and the resistor models (`libs.tech/ngspice/res/resistor.ckt`: rsh / dw / dl / ra for the R label) |
| `gen_xschem.py cells --lib libs.ref/<lib>` | cell symbols `libs.ref/<lib>/xschem/<cell>.sym` (pins / directions / USE from `lef/`, order from `spice/<lib>.spice`); run by `install.sh` for the 9-track, ics55io, ics55t9 / t7 libraries |
| `gen_tests.py` | test benches `libs.tech/xschem/ics55_tests/*.sch` (+ `inv_mos.sym`) |
| `check_symbols.py --out DIR` | symbol check (below) |
| `lvs_loop.py --out DIR` | xschem netlist -> PCell layout -> KLayout LVS (below) |

Rerun `gen_xschem.py devices` after a PCell parameter / device change and commit the symbols;
`check_symbols.py` fails while they differ.

## Conventions

Taken from the generators (`hacking/magic/devices.md`, `ics55_pycell_lib/netlist.py`) so that a
schematic netlist is accepted by LVS against a generator layout: device name = model name,
pins in the generator order (MOS D G S B, diode / resistor / MOM / varactor PLUS MINUS, 3-terminal resistor PLUS MINUS SUB, MOM_3t PLUS MINUS B, BJT C B E), parameters
`w l nf m` / `w l` / `lf nf bm tm`, minimum generator device as default. The SPICE `format`
follows the model wrappers in `libs.tech/ngspice` (MOS / resistor / MOM are subcircuits:
`X` prefix, `mr` multiplier; diodes are `.model`s); `lvs_format` writes the CDL the PCell
library writes (`M`, `D` with `AREA` / `PJ`, `X` for resistors and MOM). The graphics follow
the sg13g2 symbols (pin positions on the 10 grid, MOS bulk stub, gate bubble for p, double
gate line for the thick oxide devices).

xschem pitfalls met on the way: an `@attr` token ends only at white space (`@w*@l` or
`@prelayout]` are not substituted: keep blanks), an empty template value (`libs=""`) breaks
the template defaults that follow, `lvs_netlist 1` omits `m=1`, and the order of the pin
`B` records is the `@pinlist` order.

## Verification (2026-12-04)

`check_symbols.py` (866 checks, 0 failed):

- consistency: every PCell device has a symbol and vice versa; parameter names, defaults,
  model and pin order equal; every Magic generator device (`ics55.tcl` device arrays and
  `_dialog` parameter names) has a symbol with the same parameters;
- netlist: for every device 2 - 4 sizes (defaults, larger w / l, nf = 2, m = 3; diode and
  resistor sizes, MOM metal ranges) placed in one schematic, netlisted by xschem in SPICE and
  LVS mode, each line compared with the PCell library's SPICE / CDL line of the same
  instance (values numerically);
- simulation: the xschem netlist and the PCell reference netlist side by side in one ngspice
  run, currents equal (1e-6); MOS drain current flows the right way, gate current ~0, KCL;
  nf = 2 within 0.8 - 1.25 of nf = 1, m = 3 equals 3 x (3e-3); diode forward current, area
  x 2 gives 1.3 - 2 x the current; resistors within 0.5 % of rsh (l ra 0.9 - 2 dl) /
  (w ra 0.9 - 2 dw); MOM within 0.5 % of cf / 2 (AC); taps netlist as comments;
- a negative run with pins / w-l swapped and nf hard-coded in a symbol gave 15 failures;
- cell symbols: pin order of every symbol = its `.subckt` (6 libraries, 3022 symbols).

`ics55_tests/run_tests.sh`: 54 results within their windows (MOS IV and INVX1 at 5 corners in
order, diode, 6 resistors, MOM, 4 mA IO pad, inv_mos).

`lvs_loop.py`: `inv_mos.sch` (PMOS w=1u nf=2, NMOS w=0.5u) netlisted by xschem in LVS mode
(`.subckt inv_mos A Y VDD VSS`, `M` lines), layout from two KLayout PCells
(`doports=False`) wired on MET3 with VIA1 / VIA2 stacks, labels on MET3; KLayout `ics55.lvs`:
match (4 nets, 2 devices); with the NMOS W doubled in the netlist: no match. KLayout DRC
(flat, density off) of the layout: clean. The first wiring put the source via on a drain finger
instead of the source bar; LVS caught it (PMOS source shorted to Y).

Diode `lvs_format` writes numbers (Tcl `ics55::area` / `perim`): KLayout's SPICE reader does
not evaluate quoted expressions on `D` lines (`AREA=' 1u * 2u '` reads as 0).

## Not covered

- GUI: symbols looked at as SVG (`xschem print svg`), not used interactively; the tcleval
  permission prompt of the GUI not tried.
- Cell symbols: graphics spot checked only; ics55t9 / t7 cells (TSMC style names) get boxes
  except the gates recognised by name.
- Tap / guard symbols only write a comment. Symbols for the second device set (2026-12-05: 3-terminal
  resistors, `re_nwaa_*`, `re_alpa_*`, the well diodes, BJTs, varactors, `mom_3t`) are generated and checked like the
  others; models are the vendor `.subckt` / `.MODEL` names of `libs.tech/ngspice` as they are, no wrappers
  needed (`re_*_3t n2 n1 sub`, `var1p2_npd_nw_lp 1 2`, `var2p5_npd_nw_lp n1 n2`, `vnpn1p2_2x_lp c b e` (also the 2.5 V ones: subcircuits), `mom_3t a b p ... shielding=`).
  Two vendor ngspice model defects fixed in our copy: `re_ppo_sab_3t` had no `dw`, `var1p2_npd_nw_lp` used `C=... m=mr` (ngspice 47 cannot parse it), now `*mr` in the expression. `mom_3t` takes the model parameter `shielding`
  (0 / 1 / 2) as symbol parameter (PCell `shielding`).
- LVS loop: one inverter, KLayout only (no Netgen / Magic extraction of that layout).
- Diode `area` / `pj` and `.option scale`: ngspice does not scale them; HSPICE behaviour not
  checked.
