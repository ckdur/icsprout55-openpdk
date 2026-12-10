# Generated IO cells for ICS55 (experimental)

> **ESD devices: rule compliant, not qualified.** Since 2026-12-07 every clamp and driver array
> is an ESD device of the DRC deck (ESDIOE, SAB drain ballast, ESD1 on the NMOS drains; section
> "Step 5"), and the ESD rules ESDN_* / ESDP_* / ESD_* pass in KLayout and Calibre. No TLP or HBM
> data exist; `ESD_ESTIMATES.md` has the netlist based estimates and their assumptions.

Goal: our own IO library for ICS55, made with [c4m-flexio](https://gitlab.com/Chips4Makers/c4m-flexio)
(Chips4Makers, PDKMaster framework). Reason: the ICS55 v2 vendor IO GDS
(`IC055L_GPIO3P3V_CDG`) has no active (2/1) and no drawn gate poly (41/1) layers, so it cannot be
checked by LVS.

**Nothing here is silicon proven. DRC and LVS say nothing about ESD or latch-up robustness.**

## Running

The generator is third party code. `run.sh` runs it in a container that sees only `work/`
(read-write, not in git: sources, packages, output) and `scripts/` (read-only).

```bash
./run.sh fetch                      # network: pinned sources + locked Python packages (~1.4 GB)
./run.sh build list                 # no network from here on
./run.sh build gds spice lef        # IHP SG13G2 reference port
```

## Step 1: the unchanged IHP SG13G2 reference port (2026-11-28)

Sources: c4m-pdk-ihpsg13g2 `c7628d7` (pins IHP-Open-PDK `5880d37`), packages from its `uv.lock`
(PyPI, plus the author's PySpice fork from GitHub): pdkmaster 0.13.0.dev2, c4m-flexio
0.4.10.dev2, c4m-flexcell 0.4.9.dev1. For reading: c4m-flexio `05ce5ae`, PDKMaster `cb829ea`.

`gds spice lef` build without network: GDS, SPICE and LEF of `sg13g2_io`, `StdCellLib`,
`StdCell3V3Lib` under `work/src/port/open_pdk/C4M.IHPSG13G2/libs.ref/`.

Checks with the decks the port itself generates (`C4M.IHPSG13G2.drc` / LVS), KLayout 0.30.12 of
the tools container (the lock file's Python `klayout` is 0.30.11):

```bash
./run.sh build -n 6 --continue lvscells:sg13g2_io:sg13g2_IOPadAnalog ... drccells:sg13g2_io:sg13g2_IOPadIn
```

| Cell | DRC | LVS |
|---|---|---|
| IOPadAnalog | 0 markers | **fails** (4 nets, 1 device) |
| IOPadIn | 1 warning (Metal1 spacetable) | **fails** (3 nets, 2 devices) |
| IOPadInOut30mA | not run | **fails** (6 nets, 52 devices) |
| IOPadIOVss | not run | match |
| IOPadVdd | not run | match |

The three LVS failures of the reference are not investigated. Only these cells were checked.

Notes on the reference port:

- Its liberty file is a placeholder (all delays `1000`), and the liberty task is disabled upstream.
- What a port consists of: the PDKMaster technology (`pdkmaster.py`, 537 lines), the IO settings
  (`io.py`: `IOSpecification` / `IOFrameSpecification`, clamp, diode, resistor and track sizes),
  process fix ups (`_io_compliance.py`), and its LEF / liberty scripts (`doitlib/`).
- c4m-flexio is licensed AGPL-3.0+ / GPL-2.0+ / CERN-OHL-S-2.0+ / Apache-2.0; its license says
  generated output is not bound by it.

## Step 2: ICS55 port (2026-11-28)

Our port lives in `ics55io/` (PDKMaster technology, IO specification, extra cells, generator
driver, GDS post processing), the changes to c4m-flexio in `patches/` (applied by
`run.sh gen` to a copy in `work/patched/`; the locked venv stays untouched). `NOTES.md` has the
decisions, the guesses, every marker layer, the ESD discussion and the deck finding; this
section lists how to run things and the results.

| file | content |
|---|---|
| `ics55io/rules.py` | rule values with their Calibre rule names (`check_rules.py` verifies them against the deck text) |
| `ics55io/tech.py` | PDKMaster technology (layers, GDS numbers, wires, vias, devices) |
| `ics55io/spice.py` | device names of the CDL (`nm3p3_lp`, `re_ppo_sab_2t`, `dio_1p2_*`, ...) |
| `ics55io/io.py` | `IOSpecification` / `IOFrameSpecification`, 1.2 V cell canvas, patch switches |
| `ics55io/extra.py` | `Bondpad`, `PadRow`, SUBCKTLVS marker |
| `ics55io/post.py` | implant clean up of the written GDS |
| `ics55io/gen.py` | driver: GDS + CDL per cell |
| `patches/*.patch` | c4m-flexio changes (13), each explained in its header and in NOTES.md |
| `run.sh`, `scripts/` | isolated container (`gen`: no network, mounts `work/`, `scripts/`, `ics55io/`, `patches/`) |
| `check.sh`, `checkall.sh`, `regress.sh` | KLayout DRC / LVS / antenna runs, regression with negative LVS control |
| `calibre_drc.py` | Calibre cross check with the expanded vendor deck |
| `tools/` | KLayout helpers: marker summary, LVS device counts, negative control, pad ring builder, debug (region, shapes, render, net shapes) |

```bash
python3 check_rules.py                     # 104 rule values vs the Calibre deck text
./run.sh gen /work/out/x IOPadIOVss IOPadAnalog Bondpad PadRow   # GDS + CDL per cell into work/out/x
./check.sh drc out/x C4MIO_IOPadAnalog     # ics55.drc (flat), marker summary
./check.sh lvs out/x C4MIO_IOPadAnalog     # ics55.lvs against the generated CDL, device counts of both
./check.sh ant out/x C4MIO_PadRow          # ics55_antenna.drc
./checkall.sh out/x IOPadIOVss IOPadAnalog # DRC + LVS, JOBS (default 4) in parallel
JOBS=3 RING=1 ./regress.sh final           # everything below, results in work/out/final/regress.txt
docker run --rm --network none -u $(id -u):$(id -g) -v $PWD/work/out/x:/o -v $PWD/tools:/tools:ro \
    factory.symbioticeda.com/asic-all:dev python3 /tools/padring.py /o   # 4 x 2 pad ring (needs the cells in /o)
. 616cad; python3 calibre_drc.py work/out/x/C4MIO_IOPadIn.gds C4MIO_IOPadIn /tmp/calx \
    --compare work/out/x/C4MIO_IOPadIn.drc.lyrdb   # Calibre vs KLayout counts per rule
```

Debug switches of `run.sh gen`: `PYOPT=-O` (skip the generator's asserts), `NOMERGE=1` (keep
the PDKMaster sub layouts as cells), `NOPOST=1` (no post processing), `PADROW=...`,
`PADROW_NOCORNER=1`, `PADROW_NOBP=1` (other pad rows), `ICS55IO_DCDIODE_FINGERS`,
`ICS55IO_CLAMP_W`, `ICS55IO_CLAMPFINGERS` (experiments, see NOTES.md).

### Results (run `final`, 2026-11-28; KLayout 0.30.12 with the decks of this tree, Calibre with the expanded vendor deck)

Cells: IOPadIOVss, IOPadIOVdd, IOPadVss, IOPadVdd, IOPadAnalog, IOPadIn, IOPadOut /
IOPadTriOut / IOPadInOut 4, 16, 30 mA (15 pad cells, 80 x 180 um), Corner (180 x 180),
Filler200 ... Filler10000 (1 .. 50 um), Bondpad (63 x 63), PadRow (10 cells between two
corners, bond pads, 1090 um long) and PadRing (4 x 2 pad cells, 4 corners, 520 um square).

- DRC (`ics55.drc`, flat): no marker on any cell except density window rules (minimum PO / M2
  / AA / metal density that dummy fill provides at chip level, a few maximum and gradient
  windows on PadRow / PadRing) and NW1_R_1 on the standalone Corner / Fillers (their n-well
  strips are tapped by the neighbouring pad cells; no NW1_R_1 on PadRow / PadRing). No
  latch-up (LU_*) marker on PadRow / PadRing, the rules that see the IO pads through the bond
  pad opening.
- Calibre: same count for every rule on every cell, PadRow and PadRing, except the known
  M3 / M4 / M5_D_3 gradient approximation of the KLayout deck on PadRing (Calibre 2 windows,
  KLayout 1).
- LVS (`ics55.lvs`): all match, layout and schematic device counts are equal and non-zero for
  every pad cell (e.g. IOPadInOut30mA: 6 diodes, 16 1.2 V MOS, 16 3.3 V MOS, 1 resistor after
  parallel merging; PadRow 127 devices / 61 nets; PadRing 88 devices / 42 nets). Negative
  control (one swapped connection) fails on every cell with devices, PadRow and PadRing.
  Corner, Fillers and Bondpad have no devices (nothing to compare).
- Antenna (`ics55_antenna.drc`): PadRow and PadRing 0 markers.


## Step 3: v2 IO devices, functional simulation (2026-11-28, run `work/out/v2`)

The IO devices are a port option (`ICS55IO_IO`, `ics55io/option.py`, read by `run.sh`,
`check.sh`, `regress.sh`; `calibre_drc.py --io=`):

| option | devices | DRC switch | LVS switch | Calibre |
|---|---|---|---|---|
| `TGOX_25` (default, v2 PDK) | `nmod3p3_lp` / `pmod3p3_lp`, OD 154/12 over the gates, L 0.5 | `-rd IO=1825` | `-rd IO=TGOX_25` | `--io=1825` |
| `TGOX_33` (former 1233 IO) | `nm3p3_lp` / `pm3p3_lp`, L 0.5 (>= 0.38) | `-rd IO=1833` | `-rd IO=TGOX_33` | `--io=1833` |

```bash
JOBS=3 ./regress.sh v2 <cells>                 # default option TGOX_25
ICS55IO_IO=TGOX_33 ./run.sh gen /work/out/t33 IOPadIn; ICS55IO_IO=TGOX_33 ./check.sh lvs out/t33 C4MIO_IOPadIn
JOBS=4 python3 sim/run_sim.py work/out/v2      # 248 ngspice runs (tools container, v2 models read-only)
python3 sim/summarize.py work/out/v2/sim/results.txt > sim_results_v2.md
```

Results (v2, all 15 pad cells, Corner, Filler200 / 2000, Bondpad, PadRow; PadRing below):
- KLayout DRC (IO=1825): no marker except density windows (and NW1_R_1 on the standalone
  Corner / Fillers), as before. Calibre (IO=1825): same count per rule on all 20 layouts.
- LVS (IO=TGOX_25): all match, every extracted device has an intended model name
  (`tools/check_models.py`: nm1p2_svt_lp, pm1p2_svt_lp, nmod3p3_lp, pmod3p3_lp, dio_1p2_*,
  re_ppo_sab_2t), negative control fails on every cell with devices and on PadRow.
- TGOX_33 still builds DRC / LVS clean (IOPadIn, IOPadInOut30mA, with IO=1833 / TGOX_33).
- Simulation (`sim_results_v2.md`, details in NOTES.md): outputs, tri-state and level shifters
  work in all corners; drive about half of the cell names on the NMOS side; **input threshold
  0.53 .. 0.66 V (vendor VIL 0.8 / VIH 2.0 V): not fixable by sizing, needs an IOVDD input
  stage**; **with VDD off the outputs are not tri-stated** (no power on control).
- PadRing (v2): LVS match (88 devices, models ok), negative control fails, DRC density only,
  Calibre equal except the known M3 / M4 / M5_D_3 gradient windows (2 vs 1), antenna 0 (also
  PadRow).

## Step 4: IOVDD input stage, PDK library ics55io, chip run (2026-11-28)

Patch 0014 adds an IOVDD powered input stage to LevelDown (IOPadIn and every IOPadInOut*):
switching point 1.41 .. 1.75 V over all corners and supplies (was 0.53 .. 0.66 V), details and
the supply sequencing analysis (no power-on control) in NOTES.md, tables in `sim_results_v3.md`.
`ics55io/extra.py` adds core supply stubs to IOPadVdd / IOPadVss (pins at the core edge for the
core ring connection of the LibreLane Chip flow).

The cells are a selectable PDK library (`--pad ics55io`), see `../../iocell_gen/README.md`:

| file | purpose |
|---|---|
| `views/cells.txt` | the library cells |
| `views/mkviews.sh` | all views from a generator run into `iocell_gen/ics55io` |
| `views/klayout_views.py` | library GDS (cells merged, identity checked by XOR), LEF (pins, OBS, antenna areas from a net extraction), `doc/cells.json` |
| `views/netlist_views.py` | CDL, ngspice netlist, Verilog models / blackboxes, cell list |
| `sim/char.py` | liberty: ngspice characterization, 5 corners (pre-layout) |
| `calibre_lvs.sh`, `tools/cdl_drop_empty.py` | Calibre LVS with `IO=TGOX_25`, source without the empty guard ring / tie instances |

```bash
./run.sh gen /work/out/lib $(cat views/cells.txt)
JOBS=2 RING=1 ./regress.sh lib $(cat views/cells.txt) PadRow
JOBS=3 python3 sim/run_sim.py work/out/v3          # 362 runs: drive hiz vin seq latch
python3 sim/summarize.py work/out/v3/sim/results.txt > sim_results_v3.md
views/mkviews.sh out/lib ../../iocell_gen/ics55io
```

Results (run `work/out/lib` = the library, `work/out/v3` = before the supply stubs; 2026-11-28):
- KLayout DRC (IO=1825), all 23 library cells, PadRow, PadRing: no marker except density
  windows and NW1_R_1 on the standalone Corner / fillers (as v2). Calibre (IO=1825) has the same
  count per rule on IOPadIn, IOPadInOut4mA / 30mA, IOPadVdd, IOPadVss, Filler10000, PadRow and
  PadRing (except the known M3 / M4 / M5_D_3 gradient windows on PadRing, 2 vs 1).
- KLayout LVS (TGOX_25): every cell matches, devices extracted (models ok: nm1p2_svt_lp,
  pm1p2_svt_lp, nmod3p3_lp, pmod3p3_lp, dio_1p2_*, re_ppo_sab_2t), the negative control fails
  on every cell with devices, PadRow and PadRing. Calibre LVS (`calibre_lvs.sh`, TGOX_25):
  IOPadInOut4mA CORRECT.
- Antenna: PadRing 0 markers.
- Library views reproduce from `work/out/lib` (`views/mkviews.sh`); a clean `install.sh` in a
  scratch clone installs a `libs.ref` identical (`diff -r`) to this tree's.
- Regression testcases `drc_ics55io` (53 markers: NW1_R_1 18 on standalone corner / fillers,
  density) and `lvs_ics55io` (23 / 23 match) in `libs.tech/klayout/tech/testing`.
- Chip (`demo_chip`): see the chip section of `../../iocell_gen/ics55io/README.md`.

## Step 5: ESD device arrays (2026-12-07; ESD_ARRAY_LOG.md, ESD_ESTIMATES.md)

Patch 0015 (`patches/0015-esd-array.patch`) extends c4m-flexio's clamp helper; the parameters are
in `ics55io/esd.py` (one dataclass, `EsdArraySpec`), nothing else sizes the arrays. Every array of
the library is drawn as an ESD device of the deck:

| item | value | rule |
|---|---|---|
| marker | ESDIOE (232;12) over the array (+0.5 um) | the ESDN / ESDP rules apply only inside it |
| unit finger | NMOS pad 30 um, PMOS pad 31 um, rail clamp 38 um | ESDN_12 / ESDP_9 (30 .. 40) |
| L | 0.5 um (N and P) | ESDN_3, ESDP_3 (0.4 .. 0.5), PO_W_2f |
| finger counts (even, source at both ends) | pad N 6 (180 um), pad P 10 (310 um), rail 28 (1064 um) | ESDN_13_R >= 150, ESDP_10_R >= 300 |
| drain | SAB ring 0.06 um over each gate, silicided window 1.30 um from the gate, 1.0 um inside the active ends, drain CT 0.21 inside the window (drain 3.11 um) | ESDN_4 (and the SAB_S_4 waiver at exactly 0.06), ESDN_5..8 |
| ESD implant | ESD1 (55;1) on the NMOS drains, 0.45 um from gate and active ends | ESDN_9..11, ESD_W/S/A |
| source | CT 0.20 um from gate and active edges | ESDN_1, ESDN_2 |
| gate poly ends | CT 0.45 um from the active, ring 0.6 um from the poly | SAB_S_6, NP_EN_3 / PP_EN_3 |
| off fingers | gate to the source rail through re_ppo_sab 9.5 um wide (~2.2 kohm) | DRM ESD guide 4.4 (2 kohm); SAB_EX_4_R (SAB <= 10 um) |

Use: the RC rail clamp of IOPadIOVdd / IOPadVdd (28 x 38 um, RC trigger and inverter
unchanged); the drivers of every IOPadOut / TriOut / InOut (one footprint for all strengths:
driven N / P fingers 1 / 1 (4 mA), 3 / 4 (16 mA), 5 / 7 (30 mA), the rest gate-off); IOPadAnalog
(all fingers gate-off, before 20 + 20 small fingers); IOPadIn (all fingers gate-off, patch 0017;
before: pad diodes only, see Step 7).
Floor plan changes: the iovdd and secondiovss tracks are 5 um higher (iovdd 70 .. 125,
secondiovss 130 .. 140; the 30 um NMOS array and the n diode above it need the room), the RC
resistor is drawn as 20 x 10 squares (was 10 x 20, same 145 kohm), cells stay 80 x 180 um.
Switch: `ICS55IO_ESD=0` builds the former unballasted arrays and track positions (layout XOR 0
and identical CDL against the 2026-11-28 build, checked on IOPadOut4mA / IOPadIOVdd);
`ICS55IO_ESD_SET="ballast=1.2,w_n=29"` overrides fields (negative controls),
`ICS55IO_ESD_NOIMPLANT=1` drops ESD1.

```bash
./run.sh gen /work/out/lib $(cat views/cells.txt) PadRow
JOBS=2 RING=1 ./regress.sh lib $(cat views/cells.txt) PadRow
python3 sim/esd_sim.py work/out/lib        # HBM / diode estimates (ESD_ESTIMATES.md)
```

Results: see `ESD_ARRAY_LOG.md` (DRC KLayout / Calibre per cell, LVS, ERC, simulation).

## Step 6: power-on control (2026-12-07; SYMBI-91, NOTES.md "Power-on control", `sim_results_v5.md`)

Patch 0016 (`patches/0016-power-on-control.patch`) adds a VDD detector on IOVDD
(`C4MIO_PowerOnDetect`, between the two LevelUp shifters of GateDecode / GateLevelUpInv) and
one forcing transistor per LevelUp (`LevelUpPOCN` / `LevelUpPOCP`, `LevelUpInvPOCN` /
`LevelUpInvPOCP`): while VDD is below 0.45 .. 0.86 V (corners) every Out / TriOut / InOut pad is
Hi-Z (ngate 0, pgate IOVDD), whatever state the latches hold. All new devices are OD 3.3 V; vdd
only drives OD gates. Same cells, same 80 x 180 um footprint and pins; the change is inside the
gate decoder (LevelUp rows), the ESD arrays are not touched. Parameters on the
IOSpecification in `ics55io/io.py` (`poc*`); switch `ICS55IO_POC=0` builds the cells of Step 5
(layout XOR 0 and identical CDL on all 23 library cells and PadRow).

| | before (Step 5) | with power-on control |
|---|---|---|
| I(IOVDD), VDD off, worst latch state (4 mA / 30 mA cells) | 6.9 / 52 mA (crowbar or drive high into 0 V) | < 2.4 nA (all states end Hi-Z within 9 ns) |
| I(IOVDD) static, VDD on, per output cell | < 0.01 uA | 0.31 .. 1.35 uA (tt 0.69 uA) |
| output tpd into 10 pF | | +0.01 .. +0.07 ns (worst +2 %) |
| supply order | VDD first, IOVDD last | free; residual: pad pulse to ~1.2 V for ~0.1 us during an IOVDD ramp below ~1.2 V |

```bash
./run.sh gen /work/out/poc $(cat views/cells.txt) PadRow
JOBS=2 RING=1 ./regress.sh poc
JOBS=2 python3 sim/run_sim.py work/out/poc      # 580 runs: drive hiz vin seq latch poc
python3 sim/summarize.py work/out/poc/sim/results.txt   # tables of sim_results_v5.md
views/mkviews.sh out/poc ../../iocell_gen/ics55io
```

Results (run `work/out/poc`):
- KLayout DRC (IO=1825): every pad cell, PadRow and PadRing clean except density windows
  (PadRow / PadRing same rules as Step 5); NW1_R_1 on the standalone corner / fillers as before.
  Calibre (full deck, IO=1825) on IOPadOut4mA / 30mA, IOPadTriOut16mA, IOPadInOut4mA / 30mA and
  PadRow: same count as KLayout on every rule (density only); ESD* / LU* / SAB* 0 in both.
- KLayout LVS (TGOX_25): same verdicts as Step 5 (19 match, IOPadIOVdd / IOPadVdd / IOPadVss /
  IOPadIn do not: iovss split, soft connect), PadRow / PadRing match, negative controls fail.
  Calibre LVS (`calibre_lvs.sh`, TGOX_25): IOPadOut4mA / 30mA, IOPadTriOut16mA, IOPadInOut4mA /
  30mA CORRECT.
- Simulation: `sim_results_v5.md` (VDD off: all four latch states, pad open / 0 V / 3.3 V; VDD
  ramps up / down; detector threshold and current at 9 corners; normal operation as v4).
- Liberty re-characterized (the c2p -> pad / c2p_en -> pad arcs change by the delay above).

## Step 7: ESD arrays on the input pad (2026-12-07; patch 0017, ESD_ESTIMATES.md)

Patch 0017 (`patches/0017-padin-esd-array.patch`) gives IOPadIn the pad arrays of Step 5 with every
finger gate-off, as IOPadAnalog: 6 x 30 um NMOS + 10 x 31 um PMOS (ESDIOE, SAB ballast, ESD1 on
the N drains), sizes from `ics55io/esd.py` (`in_arrays`; `ICS55IO_ESD_SET="in_arrays=0"` drops them).
Pad diodes, secondary protection (726 ohm + diodes), the LevelDown input stage, pins and the
80 x 180 um footprint are unchanged; nothing else in the library changes (XOR 0 and identical CDL
on the other 22 cells; `ICS55IO_ESD=0` IOPadIn XOR 0 / same CDL against `work/out/base`,
`in_arrays=0` against `work/out/poc`). IOPadInOut* already have the driver arrays on the same pad
(gate-off fingers included), so their input path needs nothing.

```bash
./run.sh gen /work/out/padin $(cat views/cells.txt) PadRow
JOBS=2 RING=1 ./regress.sh padin IOPadVss IOPadIn IOPadVdd IOPadOut4mA IOPadIOVss IOPadTriOut4mA IOPadIOVdd IOPadAnalog Corner Bondpad PadRow
python3 sim/esd_sim.py work/out/padin; JOBS=2 python3 sim/run_sim.py work/out/padin vin
views/mkviews.sh out/padin ../../iocell_gen/ics55io
```

Results (run `work/out/padin`):
- KLayout DRC (flat, IO=1825): IOPadIn density windows only (M2_D_1_min, PO_D_1_min, PO_D_2_min,
  as before); with chip_level off and the recommended rules: no ESD* / LU* / SAB* marker. PadRow
  clean except density; PadRing density windows 52 -> 55 (ACT_D_1_min, MET1_D_1_min, M2_D_3 +1).
  Antenna PadRing 0.
- Calibre (whole deck flat, IO=1825, chip_level off, recommended on): IOPadIn 751 rules, ESD* /
  LU* / SAB* 0, same count as KLayout on every rule except the known V1_2a_R_2b_R (recommended,
  frame vias, Calibre +10, as on every pad cell of Step 5). PadRow: the same (37 rules with
  markers, density windows identical, V1_2a_R_2b_R Calibre +90 as before).
- KLayout LVS: IOPadIn now **matches standalone** (the N array's p-tap ring on iovss joins the
  secondiovss return that was split before: no SOFTCHK conflict), 4 + 4 OD MOS, 3 resistors;
  PadRow / PadRing match; negative controls fail. Calibre LVS (`calibre_lvs.sh`, TGOX_25):
  IOPadIn CORRECT (was INCORRECT, same split). Library: 20 match, 3 do not (IOPadIOVdd /
  IOPadVdd / IOPadVss, iovss split as before).
- ngspice: input threshold and pad -> p2c delay (ideal pad source) unchanged in all corners
  (1.41 .. 1.75 V; tplh / tphl within 0.01 ps); pad leakage 0.01 -> 0.2 nA (tt), worst
  11.6 nA (ff 125 C, as the Hi-Z output pads). HBM estimate as IOPadAnalog (ESD_ESTIMATES.md).
- Liberty: only IOPadIn changes (pad pin capacitance 0.61 -> 0.85 pF incl. the 0.52 pF bond pad
  estimate, as the InOut / analog pads; pad -> p2c tables within 0.1 ps).
- Testing regression (libs.tech/klayout/tech/testing, goldens updated): `lvs_ics55io` 20 match /
  3 do not (IOPadIn now matches); `drc_ics55io` 52 -> 54 markers, MET1_D_3 (density gradient) 2 -> 4.
- Magic + netgen (`hacking/magic/testing/lvs_lib.py ics55io`): 15 match, 8 empty, once
  `C4MIO_PowerOnDetect` (patch 0016) is in the flattened subcells (lvs_lib.py and
  `libs.tech/librelane/ics55io/config.tcl`); Magic DRC (`drc_lib.py ics55io`): NW1_R_1 only, as before.

## Step 8: density (2026-12-08; switch `ICS55IO_DENS`, `ics55io/io.py`, `ics55io/post.py`)

Cause of the AA / M1 maximum and gradient markers on `demo_chip` (ACT_D_1_max, MET1_D_1_max,
ACT_D_3, MET1_D_3): per cell density in the densest 100 um band across the cell (the deck's
window height; the cell is 80 um wide), library before this step:

| cell | AA | M1 | PO |
|---|---|---|---|
| IOPadVss, IOPadIOVss | **81.0 %** | **81.1 %** | 0.0 % |
| Corner | 75.3 % | 75.3 % | 0.0 % |
| IOPadVdd, IOPadIOVdd | 53.1 % | 15.9 % | 27.9 % |
| Out / TriOut / InOut / In / Analog | 52.0 % | 45.7 % | 10.4 % |

The dense area is not an ESD array (the supply pads IOPadVss / IOPadIOVss have none): it is the
substrate / n-well tap under the iovss / iovdd tracks, drawn by c4m-flexio as full width AA with a
full contact array and M1 on top (`acttracksegment_*`: 12 um pitch, 1 um gaps, 83 .. 94 % AA and
M1 over 126 um of the cell height). The same taps fill the corner, the fillers and the part of the
pad cells above the arrays. The M1 there is only the contact landing of the taps: the supply buses
are M3 .. T4M2 (unchanged); V1 / V2 counts are unchanged.

Change (no c4m-flexio patch needed, both are parameters / post processing of our port):
- Tap strips: `acttracksegment_maxpitch` 8 um, `acttracksegment_space` 4.2 um (was 12 / 1.0): the
  taps become ~3.7 um strips with 4.2 um gaps (end strips wider), every strip still joined to the
  0.5 um edge strips and the n-well continuous (c4m-flexio extends it over the gaps). Contacts per
  supply pad 106248 -> 62356.
- Dummy poly (`post.py:po_dummy`, every written top cell except Bondpad): PODUM squares 0.92 um
  (then 0.381) in the free area of the cell: 0.8 from AA / PO (PODUM_S_4 / S_5), 0.3 from both
  sides of the NW border (S_6), not on CT, 0.9 inside the cell boundary, spaced 0.68 / 0.36, kept
  out of ESDIOE / SAB / DIODE / POLYres (+0.5). The 4.2 um tap gaps take two rows. 41;2 is not
  gate poly in the LVS deck (`poGate` = gpoly NOT POLYdm): no device changes, CDL identical.
- `ICS55IO_DENS=0` builds the former cells (XOR 0 and identical CDL on all 23 cells and PadRow
  against `work/out/padin`); `ICS55IO_DENS_TAP="maxpitch,space"` for experiments.

After (run `work/out/dens`), same measure:

| cell | AA | M1 | PO |
|---|---|---|---|
| IOPadVss, IOPadIOVss | 48.2 % | 48.8 % | 15.2 % |
| Corner | 43.7 % | 43.7 % | 14.7 % |
| Out4mA (pad cells alike) | 34.0 % | 28.1 % | 25.7 % |

ESD arrays, rail clamp, diodes, tracks, pins, footprint and netlists are unchanged, so
ESD_ESTIMATES.md and the liberty files stay valid (CDL identical; the liberty is characterized
from it).

```bash
./run.sh gen /work/out/dens $(cat views/cells.txt) PadRow
JOBS=3 RING=1 ./regress.sh dens $(cat views/cells.txt) PadRow
SKIP_LIB=1 views/mkviews.sh out/dens ../../iocell_gen/ics55io   # liberty unchanged (same CDL)
```

Results (run `work/out/dens`):
- KLayout DRC (flat, IO=1825): every pad cell clean except density windows; Corner / fillers NW1_R_1
  as before (Corner 5 -> 3); PadRow clean except density; PadRing density windows only, 55 -> 48
  (ACT_D_1_max 2 -> 0, MET1_D_1_max 2 -> 0, ACT_D_1_min 9 -> 2; PO_D_3 0 -> 2, ACT_D_4_min 0 -> 1).
  No PODUM_* / AADUM_* marker.
- Calibre (whole deck flat, IO=1825, chip_level off, recommended on) on the 15 pad cells, Corner,
  Filler200 / 2000 and PadRow: same count as KLayout on every rule except the known V1_2a_R_2b_R
  (Calibre +10 per pad cell, +90 on PadRow, as in Steps 5 .. 7); ESD* / LU* / SAB* / PODUM* 0.
- KLayout LVS: same verdicts as Step 7 (20 match, IOPadIOVdd / IOPadVdd / IOPadVss do not: iovss
  split), PadRow / PadRing match, negative controls fail, models ok. Calibre LVS (`calibre_lvs.sh`):
  IOPadOut4mA, IOPadIn, IOPadIOVss, IOPadInOut30mA CORRECT.
- Views: GDS and LEF (OBS rectangles only; pins and antenna areas unchanged) rebuilt; CDL, SPICE,
  Verilog and liberty unchanged.
- Testing regression: `lvs_ics55io` 20 / 3 (= golden); `drc_ics55io` 54 -> 57, density windows
  only (golden updated, see testing/README.md).
- `demo_chip` (run `ics55io_dens`, full flow on the new views, 60 min, 5.5 GB peak): density markers
  7 -> 5 (KLayout = Calibre full deck): ACT_D_1_max 1 -> 0, MET1_D_1_max 1 -> 0, MET1_D_3 3 -> 0,
  ACT_D_3 1 -> 4 merged areas (failing window pairs 64 -> 22, max step 62 -> 26 %), PO_D_2_min 1 (242
  failing windows, was 248). Drawn window maxima AA 83 -> 50 %, M1 84 -> 46 %. KLayout DRC (flat,
  chip_level auto) 0, Netgen and KLayout LVS match, route DRC / antenna / power grid 0, setup / hold WS
  8.5 / 0.10 ns. Left: ACT_D_3 at the IOVDD / IOVSS pad pairs (~48 %: rail clamp and MOS capacitor of
  IOPadIOVdd next to IOPadIOVss) against the ~23 % core / edge windows (the fill keeps AA low for PO and
  does not chase the AA gradient, 3 pairs cannot be met); PO_D_2_min (dummy PO needs 0.8 um from
  every AA: IO windows 12-27 %; the 9-track core rows ~15 % have no density filler cells with poly).

## Step 9: smaller RC trigger capacitor, ACT_D_3 on demo_chip (2026-12-08; `ics55io/io.py` `_rc`)

Left after Step 8: ACT_D_3 (AA gradient > 20 % between neighbouring 100 um windows) at the supply
pad pairs of `demo_chip`. Analysis on the pre-fill GDS of run `ics55io_dens` (density measure of
`ics55_fill.py`, `-rd map=1`; per window: drawn only / full AA fill / fill after the planner):

| pair (hi window / lo window) | cells in the hi window | drawn | full fill | step after fill |
|---|---|---|---|---|
| W (99,399) / (199,399), S (399,99) / (399,199) | IOPadIOVdd 23 % + IOPadIOVss 21 % + filler 5 % | 48.3 / 11.0 | 48.3 / 28.2 | 26.0 |
| N (399,699) / (399,599), E (699,399) / (599,399) | IOPadIOVdd + IOPadIOVss | 48.2 / 10.4 | 48.2 / 28.5 | 20.0 |
| E (699,499) / (599,499) | IOPadVdd 27 % + IOPadIOVss 18 % + filler 5 % | 49.3 / 9.7 | 49.3 / 26.0 | 25.5 |

- Not caused by the fill: the drawn layout alone fails all of them (steps 37 .. 40 %), and the
  pairs W, S and E-Vdd fail even with every legal AA dummy in the lo window (full fill 26 - 28 %:
  the lo window is the sparse inner end of the pad cells, whose free area holds the cells' own
  dummy poly, plus the core ring gap). No keep-out layer helps (fill only raises the lo side).
- Filler policy (`ics55_fill.py`, `grad_chase=AA`): AA now chases every gradient pair it can
  repair even when other pairs cannot be met (before, one unrepairable pair stopped the whole
  rule): failing ACT_D_3 windows 22 -> 10, PO_D_1 17.0 -> 16.4 %, PO_D_3 still 0. The 5 pairs
  above stay.
- Cell change: the densest AA of the hi windows is the MOS capacitor of the RC trigger
  (2 rows x 73 x 9 um, 1317 um2 of AA, 910 um2 inside the E-Vdd hi window; the rail clamp array
  is 2577 um2). Capacitor gate 2 x 7 x 9 x 9.5 = 1197 um2 (~7.3 pF) -> 2 x 7 x 4.5 x 8.8 =
  554 um2 (~3.35 pF); resistor 20 -> 38 fingers of 10 sq (145 -> 276 kohm), so the time constant
  stays (R x (C + ~1.4 pF inverter input) 1.26 -> 1.31 us; R x C alone 1.06 -> 0.92 us). The
  inverter NMOS shares the capacitor rows (c4m-flexio needs the same finger width): 12 x 4.5 um
  per row instead of 6 x 9 um, same 108 um. The two rows are 5.25 um apart (was 0.25): with the
  rows 9 um lower, the via stack of the inverter supply pin otherwise landed in the 2.5 um gap
  between two iovdd M3 track segments (supply open; the standalone IOPadIOVdd / IOPadVdd LVS
  does not match anyway (iovss split, below), only PadRow showed it: keep checking PadRow).
  The rail clamp array (28 x 38 um = 1064 um), the guard rings, the pad arrays and every other
  cell are unchanged (XOR 0, CDL identical on the 21 other cells; `ICS55IO_DENS=0` still gives
  the former cells, XOR 0). `ICS55IO_RC="name=value,..."` overrides the values (experiments).
- Result on the demo_chip pre-fill GDS with the new cells: hi windows 48.3 -> 44.5, 49.3 -> 44.7 %;
  after fill ACT_D_3 0 failing windows, worst step 18.8 % (E-Vdd, lo window at full fill 26.0 %),
  PO_D_1 16.5 %, PO_D_2 failing windows 242 -> 238, PO_D_3 / Mn_D_* unchanged (0). The margin is
  1.2 % on this chip; another ring arrangement (IOPadVdd next to IOPadIOVss as here, but with a
  sparser lo window) can still fail.
- ESD (`sim/esd_sim.py`, ESD_ESTIMATES.md): rail 2 kV peak 7.13 -> 7.04 V, clamp gate 6.85 ->
  6.46 V, same current; pad zaps within 1 % or slightly lower (IOPadIn / Analog PS 8.81 -> 8.72 V).
  Power-up false trigger (iovdd 0 -> 3.3 V in 1 us): peak clamp current 0.45 -> 0.29 A; 10 us
  ramp: 2.2 -> 1.2 uA. The ~2 kV estimate is unchanged.

```bash
JOBS=3 RING=1 ./regress.sh rc $(cat views/cells.txt) PadRow
views/mkviews.sh out/rc ../../iocell_gen/ics55io     # CDL / SPICE changed; liberty identical
python3 sim/esd_sim.py work/out/rc
```

Results (run `work/out/rc`):
- KLayout DRC (flat, IO=1825) + LVS, all 23 cells, PadRow, PadRing (`regress.txt`): same as Step 8
  on every cell (IOPadIOVdd / IOPadVdd clean; LVS 20 match, IOPadIOVdd / IOPadVdd / IOPadVss do not:
  iovss split), PadRow / PadRing match, negative controls fail, models ok.
- Calibre vs KLayout (whole deck flat, IO=1825, chip_level off, recommended on) on IOPadIOVdd,
  IOPadVdd and PadRow: same count on every rule except the known V1_2a_R_2b_R (+10 per cell, +90
  on PadRow); ESD* / LU* / SAB* / PODUM* 0. Changes against Step 8 are density minima of the
  standalone cells (no fill: ACT_D_1_min +1 per cell, PadRow PO_D_2_min 2 -> 3) and recommended
  contact / poly enclosure counts. Calibre LVS: PadRow INCORRECT on the port count only (9 vs 17,
  nets / instances equal; the same on the Step 8 PadRow), IOPadIOVdd INCORRECT as before (iovss split).
- Views: GDS, LEF (OBS only, pins unchanged), CDL and SPICE of IOPadIOVdd / IOPadVdd; liberty files
  identical after re-characterization. Testing regression: `lvs_ics55io` 20 / 3 (= golden);
  `drc_ics55io` 57 -> 56 (PO_D_3 2 -> 1, golden updated).
- `demo_chip` (run `ics55io_rc`, full flow with `grad_chase=AA`, 65 min, 5.4 GB peak): density
  markers 5 -> 1 (ACT_D_3 4 -> 0; left PO_D_2_min, 238 failing windows); KLayout DRC (flat, chip_level
  auto) 0, Magic DRC 0, Netgen and KLayout LVS match, route DRC / antenna (OpenROAD and KLayout) /
  power grid 0, IR drop 3.0 mV, setup / hold WS 8.5 / 0.10 ns. Calibre (same deck setup as Step 8,
  final GDS): PO_D_2_min 1, every other rule 0 (= KLayout).
- Magic + netgen (`hacking/magic/testing/lvs_lib.py ics55io`) on IOPadIOVdd / IOPadVdd / IOPadIOVss: match.
- No waiver: nothing of ACT_D_3 remains on demo_chip.

## Step 10: tap strips and AA dummies for PO_D_2_min (2026-12-10; density closure step 5)

`demo_chip` run `final_fd` (2026-12-08) still had 218 PO_D_2_min windows (Calibre = KLayout,
`density_edge check`). Cause per area, measured on its pre-fill GDS (output of KLayout.SealRing):

| area | free for PO dummies (keep-outs) | cause |
|---|---|---|
| seal ring edge, bond pads, 55 um core ring gap | 98 - 100 % | the chip fill (`ics55_fill.py`): AA 1x1 and PO 0.92 shared one 1.6 um lattice; AA needs ~56 % of the sites for its 20 % (+ margin) window minimum, PO got ~15 % |
| IO cells | 40 - 55 % (AA + 0.8 um, PODUM_S_4) | the cells: the tap strips under the supply tracks (3.8 um AA every 8 um, end strips up to 5.9 um) leave 2 rows of 0.92 dummies per gap; the dummy fill can add nothing (1 % free) |

No keep-out layer (DMYBLK, PODUMB, LOGO, METBLK, INDALL, NW1res) is drawn in these areas; the
`exclude_halo` is not used (`exclude_layers` empty).

Changes:
- `ics55_fill.py` (chip fill): AA 0.467 on a 0.8 um grid with 3 of 4 sites in the channels of the
  PO lattice (0.1065 um from the PO squares; no rule relates AADUM and PODUM), the AA plan capped
  at those sites (lifted only where an AA limit itself would fail), AA 1x1 on PO sites only in the
  bins that still cannot reach a limit. On the final_fd pre-fill GDS with the old IO cells:
  218 -> 105 windows (all ring, bond pad, gap and core windows cleared; 93 IO only + 12 IO / core
  left, all below the cells).
- Tap strips (`io.py` `_acttap`, default `11.0,9.0,4.5`): 11 um pitch, 9 um gaps, also 4.5 um at
  the outer ends (patch 0018, `acttracksegment_endspace`), ~2 um strips. A gap takes 5 rows of PO
  dummies. Patch 0018 also stops the n-well extension over the gaps 1 um short of the dc diodes
  (`acttrack_nwell_diode_space`): with the 11 um pitch a segment boundary falls on the top of the
  n diode of IOPadIOVss / IOPadVss, the extension reached its p+ guard ring (ACT_S_8 3 per cell,
  KLayout LVS of IOPadIOVss lost a diode).
- Guard ring tie (`post.py:ring_tie`, switch `ICS55IO_RING_TIE`, default on): c4m-flexio ends
  the iovss tap track at the bottom of the LevelDown active, and the two p+ guard rings of the
  secondary protection (IOPadIn, IOPadInOut*, IOPadAnalog; schematic iovss) were tied to iovss
  only by abutting the top strip with their AA / M1. With the end space the strip ends 4.5 um
  below them: substrate only (LVS still matched; KLayout SOFTCHK and Calibre "Stamping conflict
  in SCONNECT" 3 per cell, Calibre LVS CORRECT). The step adds an AA + M1 bridge (PP 0.12 around)
  over the ring width; the conflicts are gone, DRC unchanged.
- AA dummies in the cells (`post.py:aa_dummy`, switch `ICS55IO_DENS_AA`, default on): AADUM 0.467
  in the channel sites between the PODUM squares (1.6 um from AA / PO, 0.3 from the NW border,
  1.6 inside the cell), so the thinner strips do not cost AA density.
- Experiments (`ICS55IO_DENS_TAP`, fill per variant on the final_fd pre-fill GDS): 9.4 / 7.4: 24
  windows, + end space 3.7: 1, 12 / 9.6 + 4.8: 1, 16 / 13.4 + 6.7: 15 (too little AA, the fill took
  PO sites), 11 / 9 + 4.5: 0 (lowest IO window 21 %).

Per cell (AA / PO incl. dummies, whole cell; lowest PO in a 100 um band across the cell):

| cell | before | after |
|---|---|---|
| IOPadIOVss, IOPadVss | 38.9 / 14.1 %, band 11.4 % | 26.1 / 22.2 %, band 20.5 % |
| Corner | 40.2 / 11.4 %, band 10.6 % | 24.6 / 21.1 %, band 21.2 % |
| IOPadIOVdd, IOPadVdd | 29.8 / 30.1 % | 36.7 / 30.9 % |
| pad cells (IOPadIn, Out4mA ...) | 23.5 / 22.7 %, band 18.8 % | 26.9 / 25.3 %, band 23.1 % |
| Filler2000 (10 um) | 37.2 / 11.0 % | 18.7 / 18.0 % |

```bash
JOBS=3 RING=1 ./regress.sh dens3 $(cat views/cells.txt) PadRow
SKIP_LIB=1 views/mkviews.sh out/dens3 ../../iocell_gen/ics55io   # liberty unchanged (same CDL)
```

Results (run `work/out/dens3`; `dens2` = the same without the guard ring tie):
- CDL of every cell identical to `work/out/rc`; geometry changes only on AA / CT / M1 / NW / NP /
  PP of the tap strips, the guard ring bridges and the dummies (XOR against `rc`); Bondpad XOR 0.
- KLayout DRC (flat, IO=1825) + LVS, 23 cells, PadRow, PadRing (`regress.txt`): same verdicts,
  models and device counts as Step 9 (pad cells clean; Corner / fillers NW1_R_1 as before; LVS 20
  match, IOPadIOVdd / IOPadVdd / IOPadVss do not: iovss split; PadRow / PadRing match; negative
  controls fail). PadRing (unfilled) density markers 46 -> 39, antenna 0. Soft-connection
  conflicts (SOFTCHK) per cell as in `rc` (dens2: +3 on every cell with the secondary protection).
- Calibre (full deck flat, IO=1825) vs KLayout on IOPadIn, IOPadIOVss, IOPadInOut30mA, Corner,
  PadRow: same count on every rule (density minima of the unfilled cells, Corner NW1_R_1 3).
  Calibre LVS IOPadIn / IOPadIOVss / IOPadInOut30mA CORRECT, no SCONNECT stamping warning
  (dens2 IOPadIn: CORRECT with 3).
- Views: GDS and LEF (OBS only, pins unchanged); CDL, SPICE, Verilog, liberty unchanged. Testing
  regression: `lvs_ics55io` 20 / 3 (= golden); `drc_ics55io` 56 -> 49, density only (golden updated).
