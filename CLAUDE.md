# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

An OpenPDK-style packaging of the ICsprout 55nm PDK (`icsprout55`, "ICsprout 55LLULP 1P6M") so it can be used with the
open LibreLane flow instead of the ECOS toolchain. The vendor data comes from the `icsprout55-pdk` git submodule;
this repo adds the missing open-tool views (KLayout DRC/LVS, Magic, netgen, LibreLane config, ngspice models)
and the scripts used to derive them.

## ICS55 v2 (moved 2026-11-27)

The `icsprout55-pdk` submodule is upstream's ICS55 v2: **default std cells `ICsprout55_9TSVT_basic`** (public vendor
9-track, also HVT / LVT) and IO `IC055L_GPIO3P3V_CDG` with separate bond pad cells, **usable only with black-box signoff**
(see below). The vendor 7-track is
deprecated: no more tests or work on it, and `install.sh` no longer installs it or the former IO (its LibreLane
configs, `stdcell_fixed/` and `hacking/stdcell_fix/` are still in the tree). Where the text below says 7-track default, "private" 9-track or the
`ICsprout_55LLULP1233` IO, it describes the state before this move. `adpll_gen` is a submodule (larger 9-track
test design, own OpenROAD flow: `cd adpll_gen && make PDK=ics55`).

- `install.sh` fetches only the archives it needs (checksums of the submodule; `ASSET_DIR=`, `STD_LIBERTY=all`).
  It prepares the views for the open tools: `hacking/lef_implants.py` (implant geometry of the
  VNW / VPW pins removed from the 9-track LEF; Magic cannot take it), `cdl_convert.py`, `lvs_netlist.py --tie-pins
  VNW=VDD,VPW=VSS` (netgen does not check the 9-track wells; KLayout LVS does). The vendor v2 IO preparation
  (`hacking/gds_order.py`, `hacking/io_verilog.py`, `hacking/pad_lef.py`) is back since 2026-12-21 (black-box signoff, below).
- The tools container's entrypoint replaces `PDK` from the contents of `PDK_ROOT`: set it after the entrypoint
  (`docker run ... <image> env PDK=...`) or inside the shell.
- 9-track timing: 9 STA corners (ss / ff at -40 and 125 C), synthesis excludes delay, clock and scan cells.
- Scan: plugin step `ICS55.ScanInsertion` (`"+OpenROAD.Floorplan"`, demo_counter `config_scan.json`). OpenROAD's
  `scan_replace` alone turns the asynchronous set flop `DFFSNQ` into the **synchronous** set `SDFFKSNQ` and ignores
  `set_dont_use`; `scripts/scan_replace.tcl` swaps every flop to `S<its own name>` (checked by simulation against
  the netlist before insertion; LVS / DRC cannot see this). Chains are per clock edge, not placement ordered.
  No ATPG / fault coverage flow.
- `hacking/lef_implants.py` also renames the `BENC*` LEF pins `MET1` / `MET2` to `M1` / `M2` (vendor LEF bug,
  all three libraries and the former private kit).
  Timing derate, uncertainty and output load are not validated.
- State: `demo_counter` passes (Netgen + KLayout LVS, KLayout DRC only `CHIPEDGE_EN_1` unless `chip_level off`, see below); `adpll_gen` routes with
  0 violations, both LVS match, KLayout DRC = Calibre (density, CHIPEDGE), setup timing not met in its 1 GHz
  digital paths. `demo_antenna` (4 mm die) and `demo_sim` use 9-track cells. `demo_chip` (since 2026-12-06): small `ics55io` chip, 0.9 x 0.9 mm, 16 pads (one IOVDD / IOVSS pair per side), seal ring + fill; Netgen and full-chip KLayout LVS match, KLayout DRC (flat and deep, `chip_level auto`) 0 markers, KLayout / Calibre / OpenROAD antenna 0, density 5 since the ics55io density change of 2026-12-08 (run `ics55io_dens`, full flow 60 min, 5.5 GB: KLayout DRC flat 0, Netgen + KLayout LVS match, Calibre full deck = KLayout: ACT_D_3 4 + PO_D_2_min 1, nothing else; 7 in `ics55io_fill`, 29 before the density aware fill; see WP4); 2026-12-08 final run `final_fd` (FILLDENS fillers in the chip rows and in the re-run demo_counter macro, 54.6 min, 5.0 GB): every check 0 / match as before, density 1 marker (PO_D_2_min: 218 windows with `density_edge check` = Calibre, identical window set; 154 with the deck default skip; the only core window left is (500,500) at 19.3 %), see Known gaps; 2026-12-10 run `step5_final` (density closure step 5: AA / PO lattice of `ics55_fill.py`, thinner ics55io tap strips + AA dummies + guard ring tie, io_gen README Step 10; 67.7 min, 4.9 GB): **density 0 markers with `density_edge` skip and check** (no PO window below 20 %, lowest 20.1 %), KLayout DRC (flat, chip_level auto) 0, Calibre full deck on the final GDS 0 (713 rules), Magic DRC 0, Netgen + KLayout LVS match (no SOFTCHK conflict), route DRC / OpenROAD + KLayout antenna / power grid 0, IR drop 3.0 mV, setup / hold WS 8.47 / 0.10 ns; Calibre full deck of the 2026-12-06 chip: the same 25 density markers it had then (identical boxes), 0 else. The former 1.6 mm run is kept as `demo_chip/runs/ics55io_1p6mm`. The regression (`testing/`) has 9-track and new IO testcases only.
- **IO libraries: the generated `ics55io` is the default** (since 2026-12-03); **the vendor v2 IO
  `IC055L_GPIO3P3V_CDG` is selectable again (`--pad IC055L_GPIO3P3V_CDG`, 2026-12-21) with BLACK-BOX SIGNOFF** (SYMBI-94):
  its GDS has no active (2/1) and no drawn gate poly (41/1) layers, so no IO transistor can be extracted (LVS gave
  `no_layout_devices`, never a pass) and the front-end DRC rules (`CT_EN_1` etc.) fire on it (Calibre too). Place and
  route works (LEF / liberty); the PDK `config.tcl` (`io_blackbox`) passes the deck option `blackbox_cells` (blank
  separated Ruby regexps, whole cell name, `hacking/svrf2klayout/README.md`) to the DRC / density / antenna / LVS
  decks: the IO cells (`P(ANA|CUT|DBSDU|DISDU|OSCX|VDD|VSS|FILL|CLAMP|CORNER).*`; the bond pads `PAD_P*` stay checked)
  are removed from every DRC rule input (density windows over them skipped), and LVS (like Calibre's `LVS BOX`) compares
  instances, pins and their connections of the IO cells, not their devices (a wrong pad connection still fails). LVS option `blackbox_ignore_cells` (`P(FILL|CORNER).*`, only cells that are also black boxes): fillers / corners are not compared at all (the flow's CDL leaves their pins open, the abutted ring joins them in the layout); a wrongly wired filler is not seen. Full chip LVS 27 min / 6 GB (`demo_chip_vendor_io`: match; KLayout DRC 9 MET4 interface markers + 1 density, reported not failed).
  **The IO cell internals and the IO / chip interface (spacing, enclosure, latch-up across the boundary) are not
  verified**; the flow logs `SVRF: blackbox_cells: N instance(s) black-boxed`. Install: `install.sh` (`libs.ref/IC055L_GPIO3P3V_CDG`; the
  bond pad LEF made CLASS COVER with a T4M2 pin for `place_bondpad`, `hacking/pad_lef.py`), the fork's `make openpdk`
  (`install-vendor-io`). `demo_chip_vendor_io` (fork: `demo/`) is the example; its terminals are made on the MET4 pad pins
  by `ics55_pad_supply_terminals` (no `PAD_PLACE_IO_TERMINALS`), pad nets are special nets (no routing), IR drop report
  off and `ERROR_ON_PDN_VIOLATIONS: false` (PSM stops on the ring strips of the vendor LEF abstract; the core grid is
  connected). The `drc_io` / `lvs_io` regression testcases stay gone; the option has micro tests
  (`hacking/svrf2klayout/tests/micro/blackbox_cells_test.py`, `tests/blackbox/vendorio_test.py`).
  The v1 IO `ICsprout_55LLULP1233_IO_251013` stays deprecated as it was.
  The 7-track tickets SYMBI-27..33 are cancelled.

**KLayout DRC memory:** flat DRC of a filled chip is very large (4 jobs: ~54 GB, 2026-11-28; the system closed
other programs). The PDK uses `jobs 2`; run one big job at a time with a container memory limit. Since 2026-11-29 the
decks release every derived layer after its last use (`release=0` off, `release_check=1`, `mem_log=1`, see
`hacking/svrf2klayout/README.md`) and two quadratic region copies are fixed (`sv_conn_region`, `sv_enc_ray`; PO_S_14
alone peaked at 2.2 GB on the PLL). Peak per process on 4000 cell designs and the PLL 2.0 - 2.3 GB -> 0.7 - 0.8 GB,
mostly from the copy fix; the layer cache held 0.2 - 0.5 GB there. Filled small `demo_chip` (2026-12-07): flat 5.3 GB peak with one netter per independent CONNECT group (`sv_split_netters`; one flat netter for all 62 CONNECTs went past 14 GB), deep 3.5 GB. Compare
reports with `hacking/svrf2klayout/lyrdb_diff.py`.

## Environment

All EDA tools (KLayout 0.30, OpenROAD, LibreLane 3.0, Magic, ngspice) are used from the container
`factory.symbioticeda.com/asic-all:dev`. Typical invocation from the repo root:

```bash
docker run --rm -v "$PWD":/work -w /work factory.symbioticeda.com/asic-all:dev bash -lc '<command>'
```

## Commands

```bash
bash ./install.sh                     # init submodule, download vendor IP, populate icsprout55/libs.ref
export PDK_ROOT=$(pwd) PDK=icsprout55

# LibreLane: default 9-track ICsprout55_9TSVT_basic (also 9THVT / 9TLVT) and IO ics55io (default; --pad IC055L_GPIO3P3V_CDG = vendor v2 IO, black-box signoff)
librelane --pdk icsprout55 --manual-pdk config.json
# ... with the generated standard cells (stdcell_gen/)
librelane --pdk icsprout55 --scl ics55t9 --manual-pdk config.json
# demo designs need the plugin steps (ICS55.*): their run.sh sets PYTHONPATH=$PDK_ROOT/$PDK/libs.tech/librelane

# KLayout DRC / LVS regression on the std cells and IO (≈1 h, run in the container; hacking/svrf2klayout/regress.sh wraps it)
cd icsprout55/libs.tech/klayout/tech/testing
python3 run_regression.py                         # all testcases, exit 1 on any change vs golden/
python3 run_regression.py --tests drc_abut_9TSVT,lvs_ics55io   # subset
python3 run_regression.py --tests ant_vehicle,ant_stdcell_9TSVT   # antenna deck
python3 run_regression.py --update                # accept current results as the new golden files

# Single DRC / LVS run
klayout -b -r icsprout55/libs.tech/klayout/tech/ics55.drc -rd input=<gds> [-rd topcell=X] -rd report=<lyrdb>
klayout -b -r icsprout55/libs.tech/klayout/tech/ics55.lvs -rd input=<gds> -rd schematic=<cdl> [-rd topcell=X] \
        [-rd report=<lvsdb>] [-rd tapless=true] [-rd implicit_nets="VDDIO VSSIO"]

# LibreLane demos (demo_chip uses demo_counter's final views as a macro, run counter first)
cd demo_counter && bash run.sh
cd demo_chip && bash run.sh

# Antenna check / repair (OpenROAD vs KLayout): bash run.sh [norepair]
cd demo_antenna && bash run.sh

# ngspice model demos
cd demo_sim && ./run.sh

```

`icsprout55/libs.ref` is gitignored and only exists after `install.sh`; the regression and demos need it.

## Relationship to icsprout55-pdk

`icsprout55-pdk` is both the vendor data submodule here and, as a fork, the repository that ships the PDK. The open
tool views are kept in sync between the two. Fork layout (2026-12-21, restructured): `icsprout55/libs.tech/<tool>` here is
`tech/<tool>/` there (klayout, librelane, magic, netgen, kpex, xschem), `hacking/{cdl_convert,cdl_to_spice,
calibre_layers_to_klayout_drc,layermap*}.py` and `hacking/layermap` are `tech/scripts/`, `libs.tech/{ngspice,vacask}` are
`model/{ngspice,vacask}`, the three demos are `demo/<demo>/` (copied verbatim except `run.sh`: `PDK_ROOT` = the fork, `PDK` = ics55), `stdcell_gen/<lib>` is `IP/STD_cell/<lib>`, `iocell_gen/ics55io` is `IP/IO/ics55io`,
and `stdcell_fixed/<lib>/filldens` is `IP/STD_cell/<vendor lib dir or generated lib>/filldens` (vendor dirs
`ICsprout55_SC9T_BASIC_{S,H,L}VT`). The 7-track `ics55_LLSC_H7C*` libraries (`stdcell_fixed`, `librelane/ics55_LLSC_H7C*`) are
not in the fork at all. The fork's `make openpdk` does there what `install.sh` does here (9-track, generated libraries,
`ics55io`, vendor v2 IO `IC055L_GPIO3P3V_CDG` as `libs.ref/IC055L_GPIO3P3V_CDG`) and installs into `ics55/` (`PDK_NAME`) the OpenPDK layout as before: `libs.ref/<lib>` (cell libraries from
`IP/STD_cell/*`, `IP/IO/ics55io` and the vendor `IP/IO` views, filldens files inside gds / lef / cdl / spice, plus `prtech`) and `libs.tech/` (`tech/<tool>` and
`model/{ngspice,vacask}`; the vendor `model/hspice` is not installed), so `PDK_ROOT=<fork> PDK=ics55`. The demos and `tech/scripts` are not installed (run from the repository).
The fork's README keeps upstream's "Contents" tree unchanged and only adds to it; the generated libraries are described as made by a standard cell generator (no `stdcell-gen` name in the fork).
The KLayout DRC/LVS regression (`libs.tech/klayout/tech/testing`) stays in this repository only.

**Rebased onto upstream's v2 rewrite (2026-12-21):** the ECOS team force-pushed `openecos-projects/icsprout55-pdk` `main` (18 commits,
`e288cdc`, old history only on their `backup` / `ics55-v1` branches). The fork's `main` is now those 18 commits + 5 of ours
(open tool views, models, cell libraries, generators + demos, `make openpdk` / README); the old fork history is
`legacy/main-2026-12-21` (+ a bundle in `/opt/ext/ics55-backup/`). Upstream owns `IP`, `pv`, `techfile` (`itf/`, `tech/`,
`preRoute/`, `signoff/`), `model` (incl. `model/hspice`, not installed by the fork's `make openpdk`), `sha256/`, `docs`; the fork no longer
has `hspice/` or `release-*.sha256` at the top. The submodule here is pinned to `e288cdc`; **`install.sh` runs
`git submodule update --init`, which resets the submodule to the commit in the index: stage a bump (`git add icsprout55-pdk`)
before installing**. pv decks differ from the old base by whitespace only (decks not regenerated); installed views identical
(liberty / LEF / GDS / CDL), demo_counter and the 4-testcase regression unchanged.

## Architecture

- `icsprout55/libs.tech/librelane/config.tcl` — LibreLane PDK config (std cell lib `ics55_LLSC_H7C{R,H,L}`, IO lib
  `ICsprout_55LLULP1233_IO_251013`). Important pairing: `CELL_LEFS` uses the `_ecos` cell LEF whose signal pins are on
  MET2 (installed as `_ecos_openpdk.lef`: plus the per-pin antenna data from Magic, `hacking/magic/lef_antenna.py`
  and `libs.tech/librelane/<lib>/antenna.pins`), so `CELL_GDS` must be the matching `*_M2.gds` (the plain GDS only has MET1 pins → every routed pin is open).
  The cell LEF/GDS pair and the liberty file names are picked per standard cell family (`regexp` on
  `STD_CELL_LIBRARY`); the technology LEF (`N551P6M_ecos.lef`) is the same for both families.
- Standard cell families:
  - `ics55_LLSC_H7C{R,H,L}` — 7-track, public, from the `icsprout55-pdk` submodule. Default (`H7CR`).
    **Experimental: for flow testing, not for tapeout** (liberty not regenerated for the fixed layouts, see below).
    No further work on the unusable cells (decision of 2026-11-27); std cell work goes to the generated
    libraries, and the default is to be revisited once their latches and hold timing work. Shared
    configuration in `libs.tech/librelane/ics55_LLSC_H7C_common.tcl`, sourced by each library's `config.tcl`;
    the three Vt flavours differ only in the cell name suffix (`H7R`/`H7H`/`H7L`). The installed GDS and cell
    LEFs are the DRC fixed ones from `stdcell_fixed/` (made by `hacking/stdcell_fix/make_fixed.py`, see its
    README; liberty and CDL stay the vendor ones): 606 of 785 cells per library are DRC clean (Calibre checked), the
    other 179 are unusable (176 keep the vendor layout; XNOR2X0P5/X0P7/X1 have a Calibre-only NP_EN_3).
    `synth_exclude.cells` / `pnr_exclude.cells` (209) are those 179 plus the cells whose layout does not match
    their CDL (the 18 vendor mismatches and the 14 with a swapped series stack, found by per-cell LVS of every
    usable cell). Async reset flops map to the set flops with `QN` (no `DFFR*` is usable),
    `latch_map.v` builds the negative enable reset latches from `LATHR*` / `LATHSR*`, the decap is
    `FILLCAP4` only (`ICS55_DECAP_CELLS`, routing aware step `ICS55.FillInsertion`, with edge keep-outs and the
    density check, see the plugin below). `FILL_CELLS` = `FILLDENS{4..64}` (density filler cells: floating well-type AA + field
    poly, no devices, `hacking/stdcell_fix/density_fill.py`, own GDS / LEF / CDL added to the `CELL_*` lists)
    plus `FILLER1` / `FILLER2` for gaps below 4 sites (OpenROAD fills largest first, so the bigger plain
    fillers are left out): dummy fill cannot enter the rows, the AA / PO density of the core comes from them.
    No vendor endcap cells: the rows are closed with the plain fillers, `ENDCAP_CELL` =
    `FILLER1` at the row ends and `ENDCAP_HORIZONTAL_CELLS` (the `FILLER*` family) filling the top / bottom row
    of every row block, which needs the plugin step `ICS55.TapEndcapInsertion` (all demos substitute it).
    NP / PP of the cells extend past the cell edge and are only complete with neighbours on all four sides;
    `testing/rowend_check.py` checks every cell at a row end / outer row (clean with both, 12410 markers
    without).
  - `ICsprout55_9T{S,H,L}VT_basic` — vendor 9-track, public (ICS55 v2 submodule), **the default** (SVT). A design
    uses these or the generated libraries below (`--scl`), never both. Site `SC9T_site` (0.2 × 1.8, same geometry as the
    tech LEF's `core9`), signal pins on MET1 so no `_ecos` / `_M2` split, and every cell carries the well bias pins
    `VNW` / `VPW` besides the rails. Shared configuration in
    `libs.tech/librelane/ICsprout55_SC9T_common.tcl`, sourced by each library's `config.tcl`; the three Vt flavours
    have the same 719 cells and differ only in the cell name suffix.
    Pin access (scan of 2026-12-05, `hacking/pin_access_scan.tcl`): only `XNOR4X2_9T{S,H,L}VT` has no detailed
    routing access point (pin `D`, DRT-0073, both row orientations). It is in `synth_exclude.cells` and in the new
    `pnr_exclude.cells` of each library (`PNR_EXCLUDED_CELL_FILE`), so the resizer does not swap it in either.
    The generated libraries: the scan finds only cells that are already excluded (`stdcell_gen/README.md`).
  - Density filler cells `FILLDENS{4,8,16,32,64}` (2026-12-08, `hacking/stdcell_fix/density_fill9.py`) for the
    three 9-track libraries (`FILLDENS4_9TSVT` ...) and `ics55t9` / `ics55t7` (`FILLDENS4` ...): the library's `FILL1`
    stretched plus field poly (an H of two vertical lines and a bar on the NW edge, 0.14 from any neighbour poly) and
    floating well-type AA, no devices. PO 33.8 % / AA 21.4 % (`ics55t7` 28.0 % / 25.5 %); the vendor `FILL4..32` have
    11 - 14 % PO, the generated `FILL*` none. Committed in `stdcell_fixed/<lib>/filldens/` (gds / lef / cdl / spice,
    ~30 kB each), installed by install.sh and the fork's `make openpdk` (`install-filldens`), added to the `CELL_*`
    views by the PDK config.tcl; `FILL_CELLS` = `FILLDENS*`, `FILL2`, `FILL1`; in synth / pnr exclude. Verified
    (`testing/filldens_wrap.py`: every cell between `FILLDENS4`, both orientations, FILLDENS rows above / below,
    against the same layout with the plain fillers): KLayout and Calibre report only the baseline markers minus the
    density minima (untapped test layout: LU_S_2 / NW1_R_1 / metal density); Calibre LVS "nothing in layout", KLayout
    LVS match. demo_counter (9TSVT, ics55t9, ics55t7): DRC / LVS clean.
  - `ics55t9` / `ics55t7` — generated by stdcell-gen (9 / 7 tracks, SVT only, TSMC style names `ND2D1`, pins
    `VDD` / `VSS`, site `obssite`), committed in `stdcell_gen/<lib>` (GDS and liberty gzipped; its README has the
    views and the integration). `install.sh` copies them to libs.ref as delivered (the LEF has the per pin
    antenna areas and units 1000, the liberty the max capacitance limits and the ANTENNA diode) and adds the
    netgen spice. Shared configuration `libs.tech/librelane/ics55t_common.tcl`. `synth_exclude.cells` (also PnR)
    includes every cell with a pin the detailed router cannot reach (`hacking/pin_access_scan.tcl`).
- `icsprout55/libs.tech/librelane/librelane_plugin_ics55/` — LibreLane plugin (discovered via `PYTHONPATH`, set in the
  demo `run.sh`). Provides step `ICS55.KLayoutLVS`, because upstream `KLayout.LVS` only runs for IHP PDKs. Either in
  place of Netgen (`"-Netgen.LVS": OpenROAD.WriteCDL` + `Netgen.LVS: ICS55.KLayoutLVS`) or next to it
  (`"+Netgen.LVS": ICS55.KLayoutLVS`, demo_counter): it then adds its error count to Netgen's, so one Checker.LVS
  covers both, and keeps the Magic extracted SPICE view. Step `ICS55.MagicDRC` (substitutes `Magic.DRC`): every Magic
  DRC style plus the rule exemptions (see the Magic DRC item below). Step `ICS55.TapEndcapInsertion` (substitutes
  `OpenROAD.TapEndcapInsertion`): `place_endcaps` with `ENDCAP_CELL` at the row ends and
  `ENDCAP_HORIZONTAL_CELLS` in the top / bottom row of every row block, then `place_tapcells`
  (`scripts/tapcell_boundary.tcl`); without `ENDCAP_HORIZONTAL_CELLS` it is the upstream step.
  Step `ICS55.FillInsertion` (substitutes `OpenROAD.FillInsertion`, demo_counter / demo_antenna,
  `scripts/decap_fill.tcl`): routing aware decaps. Upstream `filler_placement` runs after detailed routing and does
  not look at the routing, so decaps with internal MET1 short to routed MET1; every PDK library therefore keeps
  `DECAP_CELLS` empty and lists its decaps in `ICS55_DECAP_CELLS` (7-track `FILLCAP4`, 9-track `FILLCAP4..32`,
  `ics55t7` `DCAP*`, `ics55t9` none). The step places them widest first where none of their MET1 (OBS, supply
  stubs) comes within `ICS55_DECAP_MET1_MARGIN` (0.15, MET1_S_2) of routed MET1 / vias / PDN vias, checks the
  result with `drt::check_drc`, removes decaps at new markers and retries narrower ones, then places
  `FILL_CELLS`. `ICS55_DECAP_EDGE_KEEPOUT` (7-track `FILLCAP4`: poly and VSS stub too close to the top / bottom
  edge, PO_S_2 / MET1_S_2 against the row across) keeps the facing x range of the next row filler only;
  `ICS55_DECAP_DENSITY_LAYERS` (7-track: AA / PO 20 %; 9-track and ics55t7 since 2026-12-08: AA 20 % / PO 25 %, a
  chip window also covers sparser areas) refuses decaps that would bring a 100 um window of the row
  area below the minimum (`FILLCAP4` has less AA / PO than `FILLDENS`; per cell layer areas from `CELL_GDS`,
  `scripts/cell_layer_area.py`). Metrics `design__instance__count__decap`, `design__instance__area__decap` /
  `__filler`.
  `scripts/pad_supply_terminals.tcl` (`ics55_pad_supply_terminals`, called from a chip's `PDN_CFG`, see
  `demo_chip/pdn_cfg.tcl`): BTerms for `VDD_NETS` / `GND_NETS` on the bond pads of the power pads. The Chip flow
  gives only netlist ports (`IOVDD`, `IOVSS`) a bond pad terminal; without one PSM has no source on VDD / VSS
  (`PSM-0025`, counted by `Checker.PowerGridViolations`). No `VSRC_LOC_FILES` needed.
- WP4 (Chip flow): `KLAYOUT_FILLER_SCRIPT` = `libs.tech/klayout/tech/ics55_fill.py` (dummy AA / PO / MET1-5 /
  T4M2 per the AADUM / PODUM / MnDUM / T4M2DUM rules incl. 0.4 from 45 degree metal). Density aware since
  2026-12-07: measures every layer on the deck's density windows (D_1 / D_2 / D_3 gradient / global, same window
  construction) before and after, generates all legal dummies, then thins them per 10 um bin to a per layer
  `target` (AA 0.05 = only its minimum, PO all it can get, M1 0.40, M2 0.45, M3-T4M2 0.50) corrected window by window
  (`max_margin` 0.03, `min_margin` 0.02, `grad_margin` 0.03; gradient pairs the drawn layout breaks beyond repair are
  left alone, for PO the whole gradient rule then; AA chases every repairable pair, `grad_chase=AA`, 2026-12-08). AA / PO
  lattices (2026-12-10): PO 0.92 on a 1.6 um lattice, AA 0.467 in the channels between the PO squares (0.1065 from
  them; no rule relates AADUM and PODUM), the AA plan capped at those sites per 10 um bin (lifted only where an AA
  limit itself would fail), AA 1x1 on PO sites only in bins that still miss a limit; before, AA 1x1 took ~56 % of the
  shared lattice and left PO ~15 % in the empty ring / bond pad / core ring gap areas. MnDUM_S_8 keep-out 0.41 (45
  degree edges: the rounded box corner gave 6 M1DUM_S_8 at 0.4, Calibre confirmed). IO cells are no longer kept out (fill in
  the top cell, never in their hierarchy; under the bond pads and in the free parts of the pad ring; `exclude_layers`
  restores the blanket keep-out). Ideas (not code) from the IHP SG13G2 filler, Apache-2.0. `demo_chip`: density
  markers 29 -> 7, KLayout = Calibre (identical boxes), all IO / std cell intrinsic: ACT_D_1_max / MET1_D_1_max (drawn
  AA 83 % / M1 84 % in the IOPadIOVss / IOPadVss / Corner window, the solid tap strips under the tracks), ACT_D_3 /
  MET1_D_3 (IO cells 67-83 % next to windows that reach 45-62 % with full fill), PO_D_2_min (IO cells 6 % PO between
  60 % AA, core rows 10-19 % without dummies or poly in the 9-track fillers, edge windows with 20 um of PO-free seal
  ring); 7 -> 5 with the ics55io tap strips + cell dummy poly of 2026-12-08 (run `ics55io_dens`: ACT_D_1_max,
  MET1_D_1_max, MET1_D_3 gone; left ACT_D_3 4 merged areas (22 failing window pairs, was 64: IOVDD / IOVSS pad pairs
  ~48 % next to 23 % core / edge windows; the fill does not chase the AA gradient because 3 pairs cannot be met) and
  PO_D_2_min 1 (242 windows; IO cell windows 12-27 %, core rows ~15 %)); 5 -> 1 with `grad_chase=AA` + the halved
  RC trigger capacitor of IOPadIOVdd / IOPadVdd (2026-12-08, io_gen README Step 9, run `ics55io_rc`: ACT_D_3 0, worst
  step 18.8 %; the 5 pairs left after the fill change failed even with full fill, so a cell change was needed; the
  1064 um rail clamp is unchanged, ESD estimate unchanged; left PO_D_2_min 1, 238 windows); ~110 s instead of 21 s. An earlier
  fill of the top cell is removed first (`--from KLayout.Filler` resumes refill cleanly). `KLAYOUT_DENSITY_RUNSET` =
  `ics55.drc` with `select _D_[0-9]` (the DRC step runs with `densityRules False`; the former `densityRules 0`
  had no effect) and `density_edge skip`: **deliberate deviation from Calibre** (deck default, 2026-12-08): the
  windows of the windowed density rules whose measured area overlaps SRINGBLK are not checked (no marker, no
  gradient comparison); whole-chip rules and chips / blocks without SRINGBLK unchanged; `density_edge check` =
  Calibre, used by compare.py / fuzz / klayout_run.py / run_regression.py (`hacking/svrf2klayout/README.md`,
  `tests/micro/density_edge_test.py`). demo_chip `ics55io_rc`: PO_D_2_min 238 failing windows with check, 174
  with skip (the interior core row windows stay); `final_fd` (FILLDENS, 2026-12-08): 218 / 154 (Calibre 218, same
  windows): 64 outer ring windows (11.2-18.9 %), 129 over IO cells / bond pads only (10.4-20.0 %), 24 straddling the
  inner IO edge, the PO-free core ring gap and the first core rows (11.5-17.3 %), 1 core / macro window (19.3 %; core
  windows 21 -> 1); `step5_final` (2026-12-10, new lattices + ics55io Step 10): 0 / 0, Calibre 0 (the filler alone on
  the final_fd pre-fill GDS with the old IO cells: 105, all over IO cells: their tap strips left 40 % free area for
  PO dummies), `KLAYOUT_SEALRING_SCRIPT` = `ics55_sealring.py` (DRM 3.3.46 / SRCK_*, drawn on the die edge,
  `PAD_EDGE_SPACING 20`; the deck reads SRINGBLK from 354;13, the DRM table says 354;12, both drawn). All three
  verified with Calibre (fill on demo_chip, filler cells next to every usable cell, ring on a test die: KLayout
  and Calibre identical on all 712 rules). LibreLane's Tcl config only sees `set` / `dict set` on `::env`,
  never `lappend`.
- WP5 (KLayout runtime on chips): density windows through a box tree with a cache, an exact rewrite of the
  `*DUM_S_7` rules (`rewrite_svrf`), and `-rd jobs=N` (rules in N KLayout processes, reports merged, IHP
  style; LibreLane uses `jobs 4`, every process reads the layout). All verified identical against Calibre /
  the single-process run, details in `hacking/svrf2klayout/README.md`.
- KLayout DRC in LibreLane runs the deck flat (`KLAYOUT_DRC_DEFINES flat 1`), the mode it is verified in against
  Calibre (`compare.py` forces `flat=1`). Flat is single threaded (KLayout only uses `threads` when tiled):
  3 h 34 min on `demo_chip`. Deep mode used to report `LU_S_2_*` inside placed cells (`BUFX10/16H7R`) and lose
  some enclosure / spacing markers: KLayout 0.30 `Edges#inside_part` / `#outside_part` drop child cell edges that
  are covered by a parent cell polygon only (`hacking/svrf2klayout/tests/deep_edge_parts.rb`). The runtime uses
  the equivalent boolean operators in deep mode (`sv_ein` / `sv_eout`); deep and flat now agree on
  `demo_counter` and the library goldens are deep results that match flat. The antenna deck runs flat as well
  (`KLAYOUT_ANTENNA_DEFINES flat 1`): the guard rings of the abutted pad ring merge into one polygon of ~43000
  points, which made the net extraction of the first stage take hours (deep too); the runtime breaks polygons over
  512 points before the connectivity (`sv_break_big`, flat only; results identical, checked on the antenna test
  layout with notched plates and `-rd break_points=32`).
- `icsprout55/libs.tech/magic/ics55.tech` and `libs.tech/netgen/ics55_setup.tcl` — GENERATED by
  `hacking/magic/gen_magic_tech.py` (layer numbers and device recognition from the Calibre LVS runset, R/C from the ITF
  and the WP1 FasterCap solutions, DRC rules translated from the Calibre DRC deck by `svrf2magic_drc.py`). Don't
  hand-edit; `hacking/magic/README.md` has the type model, the approximations and the regression results.
  - Devices: core svt/lvt/hvt/native MOS, TGOX MOS under the 2.5 V names (`nm2p5_lp`, deck `IO=TGOX_25`, since
    2026-12-04; netgen also knows the `nm3p3_lp` names), the ics55io OD devices (`nmod3p3_lp` / `pmod3p3_lp`),
    junction diodes, poly and metal resistors (no BJT/MOM/varactor/diffusion or well resistor/SRAM).
  - Device generators (analog layout, 2026-12-04): `libs.tech/magic/ics55.tcl` draws all of the above plus taps /
    guard rings (`magic::gencell` / "Devices" menu; batch `ics55::gencell` / `ics55::draw`), values from the
    Calibre rules (vendor pcell rule values are encrypted). `hacking/magic/devices.md` has parameters, pin order
    and results; `hacking/magic/testing/devices_test.py` (netgen, Magic / KLayout DRC, KLayout LVS, `--calibre`)
    is clean on every case. Magic writes PSUB / HRPBLK as (L-256, D+100): `magic_gds.py --to-vendor` after
    `gds write`. The tech file has wiring / maze router / plowing sections.
  - KLayout PCells (2026-12-04): `libs.tech/klayout/python/ics55_pycell_lib` (library "ICS55" for technology
    `ics55`, registered by the autorun `libs.tech/klayout/tech/pymacros/ics55_pcells.lym`; `KLAYOUT_PATH=
    libs.tech/klayout`). `draw.py` is a line by line port of ics55.tcl (same parameters, XOR-identical): change
    both together. `extra.py` adds `re_{n,p}dif[_sab]_2t`, `re_nwsti_2t`, `mom_2t` (Calibre LVS checks LF/NF/BM/TM;
    the KLayout deck compares MOM topology only). Regression `hacking/klayout_pcells/pcells_test.py` (README there).
    `extra2.py` (2026-12-05) adds the 3-terminal resistors `re_*_3t`, `re_nwaa_2t/3t`, `re_alpa_2t/3t`, well / native
    diodes (`np_psub_nt`, `nw_psub`, `dnw_psub`, `pw_dnw`, `np_pw_dnw`), BJTs `vnpn/vpnp{1p2,2p5}_{2,5,10}x_lp`,
    varactors `var{1p2,2p5}_npd_nw_lp`, `mom_3t` (Calibre LVS CORRECT on all). Magic: layout only for diodes / BJTs /
    varactors (no extraction); none for the RESCKTLVS / RES3TPOLY / MOMLVS1 devices (layers > 255). The KLayout
    deck gaps found on them (MOMLVS1 shield text, BJT / varactor swaps, 6 DRC rules) are fixed (2026-12-05);
    `hacking/svrf2klayout/tests/results/device_vectors.txt`: 135 rules agree, 3 count-only, 0 differ.
    `rf.py` (2026-12-10, adapted from Yan Lu's Apache-2.0 PCells, also in ics55.tcl): RF MOS `nm1p2_*_rf` /
    `pm1p2_*_rf` (extract as the `_lp` MOS) and the spiral inductor `ind_tm2` (T4M2 + RDL overpass, quadrant
    P+ shield, INDALL / DMYBLK; layout only: the vendor LVS deck has no inductor, PLUS / MINUS are one net).
  - Magic only reads GDS layers <= 255: markers above (NODRC, SUBCKTLVS, PSUB, CHIPBLK, WELTXT/SUBTXT, ...) are read
    as `(L-256, D+100)` from a GDS converted with `magic_gds.py` (in the LibreLane plugin, `hacking/magic/magic_gds.py`
    calls it), ignored otherwise, never written.
  - DRC (`svrf2magic_drc.py`, per rule status and reason in `hacking/magic/drc_coverage.txt`): of the 711
    Calibre rules 125 ok, 113 partial, 376 not expressible (reason listed per rule), 97 never apply.
    The drawn front-end / metal layers are read a second time into DRC types (`drcact` .. `drcm7`, metal without
    its slots, `drcnwres`, `drcctbar`); the CIF rules are split into several styles (`drc(full)`,
    `drc(full2)` ...; at most 255 CIF layers each). **Run them all** with
    `librelane_plugin_ics55/scripts/ics55_drc_all.tcl` (flat, one DRC tile, 5 nm grid) or in LibreLane with
    `Magic.DRC: ICS55.MagicDRC` (plugin; also applies the per rule exemptions from
    `libs.tech/magic/ics55_drc_waivers.json`). Plain `Magic.DRC` checks the native rules and the first style only.
    Only the GDS reader fills the `drc*` copies: on DEF / LEF abstracts (`MAGIC_DRC_USE_GDS: false`)
    `ICS55.MagicDRC` flattens and paints `drcm1` .. `drcm7` from the stream-out metal (`ics55_abstract_paint`;
    without it every via cut gave a V*_EN marker, 1.4 M on demo_chip), so there only metal / via rules apply.
    LEF OBS on cut layers is read as an obstruction, not a via (false markers on the ics55io pad abstracts).
    Magic 8.3.697: the cifoutput region operators (`interacting`, `overlapping` ...) output nothing and crash next
    to `squares`; selections use `bloat-all`. Differential test against KLayout:
    `hacking/magic/testing/drc_diff.py` (random windows per rule, `--replay` to re-test old windows);
    `drc_gds.py` compares one GDS rule by rule. 2026-12-04: no Magic-only marker in 1904 test windows (a fresh
    window set found one: M4_W_1a at a corner contact left by slot subtraction), on the
    9TSVT / ics55io libraries (NW1_R_1 equal), demo_counter or demo_chip (abstracts: 0); Magic misses some violations (`partial`
    approximations, and next to NODRC / SRAM edges: exemptions are applied to the markers with a halo). KLayout
    stays signoff.
  - Netgen compares against `libs.ref/<lib>/spice/<lib>_lvs.spice` (`CELL_SPICE_MODELS`), made by
    `hacking/magic/lvs_netlist.py` in install.sh: parametrised helper subckts inlined, CDL device stubs dropped,
    split gates reduced (`reduce_split_gates.py`). For `MAGIC_EXT_USE_GDS: true` substitute
    `Magic.SpiceExtraction: ICS55.SpiceExtraction` (plugin): converts the GDS, flattens `ICS55_MAGIC_FLATGLOB`
    (ics55io subcells), ties `ICS55_EXT_TIE_PINS` (9-track `VNW=VDD VPW=VSS`) and reduces split gates.
  - Library regressions: `hacking/magic/testing/lvs_lib.py` (Magic extraction + netgen per cell) and `drc_lib.py`
    (Magic DRC, all styles and exemptions, vs. the KLayout goldens).
- `icsprout55/libs.tech/klayout/tech/` — KLayout DRC (`ics55.drc`) and LVS (`ics55.lvs`) decks. Both are GENERATED
  from the vendor Calibre runsets in `icsprout55-pdk/pv/{DRC,LVS}/` by `hacking/svrf2klayout/` (SVRF parser, code
  generators and the Ruby runtimes that get embedded in the decks). Don't hand-edit the decks: change the translator
  or runtime and regenerate (`hacking/svrf2klayout/README.md` has the commands, deck options and the verification
  status against Calibre).
  - Rule names and values are the Calibre ones, nothing is relaxed. The regression goldens therefore carry what
    Calibre also reports on the libraries: latch-up (`LU_S_2_*`, the wrapped cells have no taps), density minima and,
    for the 7-track libraries, the cell-intrinsic contact/poly/metal findings.
  - Density windows on the seal ring (2026-12-08): `-rd density_edge=skip|check`, default **skip = deliberate
    deviation from Calibre** (see WP4 above and `hacking/svrf2klayout/README.md`); parity runs use `check`.
  - Chip-level rules (2026-12-06): `-rd chip_level=on|off|auto` (`KLAYOUT_DRC_DEFINES`) gates the 47 rules about the chip
    border and the seal ring itself (`CHIPEDGE_EN_1..3`, all `SRCK_*`). `on` (default) = Calibre; `off` for blocks /
    macros (a macro has no chip edge: `demo_counter` sets it, its pins on the die edge gave 2 `CHIPEDGE_EN_1` markers);
    `auto` = run them only if SRINGBLK (354;12 / 354;13) has shapes. The vendor `-rd CHIPEDGE_CHECK=NO` (the three
    CHIPEDGE rules only) still works. Dummy fill spacing to CHIPBLK (`*DUM_S_9/11/12`) is not gated. Three more
    chip-level rules, KLayout only (DRM text the vendor runset does not check, so no Calibre reference; tested by expected
    markers, `hacking/svrf2klayout/chip_rules.rb` via `svrf2klayout.py --extra`, `tests/micro/chip_rules_test.py`):
    `SR_CORNER_1` (DRM 3.3.46.4: without SRINGBLK = fab-added ring, no layout in the 35 um corner triangles; never runs
    with `auto`, use `on` for such a chip), `CHIPEDGE_R_1` (CHIPEDGE = seal ring window incl. holes), `FRAME_R_1`
    (register frame 183;4 = one rectangle = die). Neither IO library (`ics55io`, vendor v2 IO / pad GDS) contains a seal
    ring; DRM 3.3.46: every circuit needs one, drawn by the designer or added by the fab.
  - Seal ring generator `ics55_sealring.py` (2026-12-06, rule-neutral changes from a comparison with the ring slices of
    the former vendor IO GDS): 45 degree bend line X + Y = `--corner` (default 67.70, was 50) + 1.414 d; AA / PP /
    SRINGBLK square outer corner; SRINGBLK over d 0 - `--sringblk-depth` (default 20 = ring + isolation; vendor 22.22),
    354;12 and 354;13; frame 183;4 = die, CHIPBLK = die if the top cell has none; corner plate (default on,
    `--no-corner-plate`: 4 x 4 um metal / via islands between die corner and outer ring, M1-T4M2, no stacked vias).
    Kept: our DRM cross section (not the vendor's SAB / NODRC, datatype 1 or 45 degree bars, 0.28 um T4V2 bars, stacked
    vias). 300 um test die (with and without plate): all 712 rules identical to Calibre, 0 SRCK / CHIPEDGE markers (only
    density minima of the empty die and `ACT_D_3`, the AA corner triangles; same in Calibre). 1.6 mm `demo_chip` (`runs/ics55io_1p6mm`
    streamout + new ring with plate + `ics55_fill.py`): KLayout `chip_level=auto` runs all 50 chip-level rules, 0
    markers, Calibre identical on the 47 it has; Calibre full deck: per rule the same counts as the old ring (26 density
    markers in both). KLayout full deck on that chip not run. The vendor ring GDS
    (`SealRing_55nm_20231030_v1.1.gds`, listed in the DRM) is still not obtained; the foundry is to be asked which
    ring they use (the IO ring we compared with may be an old version).
    Optional flags (2026-12-08, all off; default output unchanged, checked by LayoutDiff): `--poly-dummy-edge` /
    `--poly-dummy-corner` (PODUM 41;2 = part of PO_all, 0.92 / 0.381 squares on a lattice from the die origin in the
    isolation band d 10 - 20 inside SRINGBLK, straight sides / corner squares; 0.8 from every AA / PO incl. the ring AA
    and the input's core, PODUM_S_* / R_1 keep-outs), `--poly-dummy-density` (default 0.30 of the band, full lattice
    ~0.30), `--nodrc-density` (NODRC 357;12 over ring + isolation + corners, `--nodrc-depth`), `--fab-ring` (only
    CHIPBLK / frame; refuses the poly / NODRC flags, DRM 3.3.46.4). The DRM ring has no poly (SYMBI-97). Results:
    each flag alone and all combined, 300 and 900 um ring dies: all 712 rules identical to Calibre, 0 SRCK / CHIPEDGE
    markers; demo_chip (ics55io_rc streamout + ring with all three flags + fill): the 111 PODUM / AADUM / density /
    SRCK / CHIPEDGE rules identical to Calibre (only PO_D_2_min, 1 merged marker in both), KLayout LVS match.
    NODRC does not waive any window density marker (Calibre and KLayout: the merged window marker must lie
    completely inside NODRC; only a NODRC over the whole window, i.e. 100 um into the core, does). Poly dummies raise
    the PO of the 64 outer 100 um windows of the unfilled demo_chip from 1.8 to 4.9 %, but after `ics55_fill.py`
    nothing is gained (16.37 -> 16.32 %: the fill already puts PO dummies into the isolation band, ~17 %), so the
    flags stay off in the flow.
  - Metal stack is fixed to the Calibre default: 6 metals, 1 top metal (M1–M5, T4V2, T4M2); table in `docs/metal_stack.md`.
  - LVS flattens by default like Calibre; `tapless=true` compares per cell and ties the wells to the rails,
    `implicit_nets=` joins same-named labels (Calibre `VIRTUAL CONNECT NAME`).
  - LVS device properties (2026-12-04): the Calibre property programs (`svrf_props.py`) and `TRACE PROPERTY`
    with its tolerances decide what is compared (MOS W/L, diode A/P, re_* W/L, mom_2t LF/NF/BM/TM, BJT A,
    var LR/WR/NF); before, only MOS W/L were. PCell harness `--negative`: 172 of 172 variants same verdict as
    Calibre. ERC checks of the runset are not translated (not part of the LVS verdict).
  - Since 2026-12-04 `SCONNECT` is a soft connection resolved like Calibre (SOFTCHK conflicts logged, a
    split texted net fails; `-rd soft_connect=hard` = former behaviour): the standalone ics55io pads
    IOPadIOVdd / IOPadVdd / IOPadVss do not match, as in Calibre (split `iovss`; IOPadIn matches since its ESD arrays, patch 0017). SIZE follows
    Calibre's corner / BEVEL / STEP rules (LU_S_2_* = Calibre in flat mode; deep mode still differs on the
    9T container cell). `hacking/svrf2klayout/fuzz_drc.py` compares random windows per rule with
    Calibre (`tests/results/fuzz_rules.txt`: 319 agree, 88 count-only, 47 differ in a few pathological
    windows, 258 not fired).
  - Antenna (WP2): the tech LEFs carry the runset's antenna rules (`hacking/svrf2klayout/ant2lef.py`, re-run after
    `itf2lef.py`); 7-track `DIODE_CELL` = `ANT2H7*` with a generated liberty (`hacking/antenna_liberty.py`,
    `<lib>_antenna.lib` added to LIB); `demo_antenna` checks OpenROAD vs KLayout with and without repair.
  - `ics55_antenna.drc`: the vendor antenna runset (`pv/DRC/*.ant`) through the same generator (incremental
    connectivity, per gate `ACCUMULATE`, diode allowance; runs flat). LibreLane `KLAYOUT_ANTENNA_RUNSET`.
    Semantics settled on `hacking/svrf2klayout/tests/antenna` (identical to Calibre on all 23 firing rules).
    demo_chip (0.9 mm, flat): 4 min 50 s, 2 GB, 0 markers on 2026-12-07 (Calibre antenna runset on the same GDS: 0, 4 s; OpenROAD 0) since 2026-12-06 (via stages without extraction, via arrays, diode copies; KLayout.Antenna enabled there).
  - Via array spacing (`V1_S_2`..`V4_S_2`, `CT_S_1a`): `hacking/svrf2klayout/cutspacing2lef.py` writes them into the
    tech LEFs as cut layer `SPACING s ADJACENTCUTS 3 WITHIN d` (also re-run after `itf2lef.py`); pdngen honours it
    (4 x 4 arrays at 0.13) but ignores the VIARULE GENERATE pitch.
  - Dense line-end spacing (`MET1_S_5`, `M2_S_5`..`M5_S_5`) as `SPACING W ENDOFLINE W WITHIN 0 PARALLELEDGE W
    WITHIN W` and the different-net via spacing (`V1_S_3`..`V4_S_3`, `SPACING 0.13` + `SPACING 0.11 SAMENET`):
    `hacking/spacing2lef.py`, run last (after `cutspacing2lef.py`). Without them OpenROAD routed `MET1_S_5` /
    `M2_S_5` / `V1_S_3` (generated libraries); pin access of the vendor libraries is unchanged by them.
  - `rule_decks/` holds the earlier hand translation; it is no longer included by the decks.
- `icsprout55/libs.tech/kpex/` — kpex (KLayout-PEX 0.11) technology `--pdk ics55` (experimental, 2026-12-05):
  GENERATED by `hacking/kpex/gen_kpex_tech.py` from the ITF corners (typ / rcworst / rcbest, stack x 1/0.9
  in z and k x 0.9 for the half node, 2.5D coefficients from FasterCap 2D, `hacking/kpex/solutions/`, with the
  ITF capacitive etch in the non-typ corners since 2026-12-12; also cworst / cbest) and
  the xRC `PEX MAP`. Run with `hacking/kpex/kpex.sh extract --pdk ics55 ...` (venv from `hacking/kpex/
  install.sh`; the image's kpex 0.6.10 has no catalog). `ics55_kpex.lvs` wraps the LVS deck (names its
  layers, keeps unpurged nets). The vendor Calibre xRC decks are decrypted (xCalibrate v2020.2 format; the
  32 x 256-byte master-key table is identical in Calibre 2012.2 - 2022.2) by `hacking/calibre_xrc_decrypt.py`;
  the plaintext `rules.C` / `rules.R` for all five corners are in `hacking/decrypted_output/calibre_xrc/`.
- `testing/` — regression: `wrap_lib.py`/`lvs_wrap.py` place a whole library under a top cell `ALL` (DRC: abutted,
  alternately mirrored rows like a placed design, FILLER4 at the row ends and a filler row below / above; LVS: grid +
  matching `.SUBCKT ALL`); `check_cells.py` runs the same DRC (+ LVS with `--cdl`) on a few cells in seconds, IO LVS runs per cell. Results are compared against
  `golden/*.json`; known remaining findings are explained in `testing/README.md`.
- `ics55io` — generated IO library (c4m-flexio port, `hacking/io_gen`; views committed in
  `iocell_gen/ics55io`, installed by install.sh; the default IO library, the vendor IO is the black-box alternative).
  **Experimental: not silicon proven, not ESD / latch-up qualified, power-on control since 2026-12-07 (patch 0016, forces Hi-Z while VDD is off; residual pulse while IOVDD ramps with VDD off accepted, bring VDD up first; the cells are usable, open points are foundry data, SYMBI-96..98).**
  IO devices `nmod3p3_lp` / `pmod3p3_lp` (v2 OD): deck switches `IO=1825` / `TGOX_25`, set by the
  PDK config.tcl when `PAD_CELL_LIBRARY` is ics55io. Cells `C4MIO_*` 80 x 180 um, separate bond
  pad cell (`place_bondpad`, `PAD_EDGE_SPACING` 85), corner, fillers 1 .. 50 um (site 1 um: chip
  configs need `PAD_SPACING_MULTIPLE 2`). ESD arrays (2026-12-07, patch 0015, `hacking/io_gen/ics55io/esd.py`,
  switch `ICS55IO_ESD=0`): every clamp / driver under ESDIOE with SAB drain ballast and ESD1, rail clamp
  28 x 38 um, pads 6 x 30 N / 10 x 31 P (one footprint for all drive strengths; IOPadIn gate-off since
  patch 0017, pad cap 0.61 -> 0.85 pF incl. bond pad); ESDN_* / ESDP_* / ESD_*
  pass in KLayout and Calibre; iovdd track 5 um higher; HBM only estimated (`ESD_ESTIMATES.md`, ~2 kV
  under stated assumptions, not qualified). Density (2026-12-08, `ICS55IO_DENS=0` = before, io_gen
  README Step 8): the solid substrate / n-well taps under the iovss / iovdd tracks are 8 / 4.2 um
  strips (`acttracksegment_*`) and `post.py` puts PODUM squares in the free area of every cell
  (not Bondpad): AA / M1 <= ~49 % in a 100 um band (IOPadVss / IOPadIOVss were 81 %, the source of
  ACT_D_1_max / MET1_D_1_max on demo_chip, not the ESD arrays), PO 15 .. 26 %; CDL / pins / liberty
  unchanged. RC trigger of IOPadIOVdd / IOPadVdd (Step 9, same switch, `ICS55IO_RC=` for experiments): MOS
  capacitor 1197 -> 554 um2 gate (~3.35 pF), resistor 145 -> 276 kohm (same time constant), cap rows 5.25 um apart
  (else the inverter supply via lands in an iovdd M3 track gap: open supply that only PadRow LVS shows, the
  standalone cell LVS does not match anyway); rail 2 kV 7.13 -> 7.04 V, 1 us power-up false trigger 0.45 -> 0.29 A. Tap strips + AA dummies (2026-12-10, io_gen README Step 10, PO_D_2_min on demo_chip): strips 11 um
  pitch / 9 um gap, also 4.5 um at the track ends (patch 0018, `ICS55IO_DENS_TAP`), AADUM 0.467 between the PODUM
  squares (`post.py:aa_dummy`, `ICS55IO_DENS_AA`), the secondary protection guard rings tied to the shortened iovss
  track by an AA + M1 bridge (`post.py:ring_tie`, `ICS55IO_RING_TIE`; without it 3 SOFTCHK / SCONNECT warnings per
  input cell); lowest PO in a 100 um band of a cell 20.5 % (IOPadIOVss, was 11.4 %); CDL / pins / liberty unchanged,
  KLayout = Calibre DRC on the cells, LVS as before. Input stage on IOVDD (patch 0014): threshold 1.41 ..
  1.75 V. Liberty: ngspice characterization of the schematic (pre-layout, `sim/char.py`), 5
  corners. Ring settings `libs.tech/librelane/ics55io/config.tcl`; views rebuilt by
  `hacking/io_gen/views/mkviews.sh`; regression testcases `drc_ics55io` / `lvs_ics55io`.
- `hacking/` — reverse-engineering and generator scripts that feed the PDK:
  - `ICSIOA_N55_3P3_1P6M1TM_openpdk.lef` is the vendor IO `_ecos` LEF with the pad terminals moved to RDL;
    `PAD_LEFS` points at it (installed next to the vendor LEFs, not over them). `io_lef_openpdk.py` (in place,
    idempotent) applies two OpenROAD fixes to it: the MET5 shapes of the signal pins become MET5 OBS (OpenROAD 26Q4
    detailed routing builds access points on pin shapes above `RT_MAX_LAYER` and aborts, `initMazeIdx_ap no idx`),
    and the 49 um core edge supply stubs of the power pads on MET4 / MET5 are split into overlapping 4 um
    rectangles (pdngen `-connect_to_pads` makes one ring-wide strap per pin rectangle and drops it when a stripe
    of the other supply crosses it, which left the VDD pad of `demo_chip` unconnected).
  - `cdl_convert.py` produces the installed (LVS-ready) CDLs from the vendor CDLs (strips CDL `/` and `$` annotations,
    dedups helper subckts, declares `nw/pw/nl/pl` params, prefixes private helper subckts per library so std cell
    `NAND2` and IO `nand2` don't collide; `--lef` adds empty subckts for physical-only IO cells needed by
    OpenROAD `write_cdl`). `install.sh` runs it instead of copying.
  - `cdl_to_spice.py` makes the ngspice netlists; `layermap*_to_lyp.py` generate the `.lyp` from `hacking/layermap`.
  - `NOTES.md` documents how RCX parameters were recovered from the ECOS binaries.
  - `calibre_xrc_decrypt.py` (+ `calibre_xrc_master_table.bin`) decrypts the vendor Calibre SVRF
    `#DECRYPT` decks (xCalibrate v2020.2; v4/v5/v6 differ only in the version byte). The 32 x 256-byte
    master table is identical in Calibre 2012.2 / 2016.3 / 2022.2 (md5 e7597b795c8f4cecd7199e531a13a3d9)
    and can be re-extracted with `calibre_xrc_extract_master.py`. The plaintext decks, the format note and
    `regenerate.sh` (with `--check` against `SHA256SUMS`) are in `hacking/decrypted_output/calibre_xrc/`.
  - `stdcell_fix/` fixes the DRC violations of the 7-track cells: polygon legalization per layer against the
    Calibre rules (`legalize.py`, up to three sites of growth), NP/PP boundary solver (`implant.py`), DRC/LVS
    feedback rounds and the Vt variants (`make_fixed.py`, ~1.5 h with 16 jobs; outputs are GBs, use `/opt/ext` or
    the home folder, not `/tmp`). The result is committed gzipped in `stdcell_fixed/<lib>/{gds,lef}` with
    `unusable.cells` and `report.json`; `install.sh` unpacks it over libs.ref. Liberty files are not regenerated.
- `icsprout55/libs.tech/ngspice` / `hspice` — device models (ngspice copies adapted from hspice). The ngspice copy is
  fixed since 2026-12-15 (marked `* ics55 (2026-12-15)`, change log in its `readme.txt`; `hspice/` stays as delivered):
  `var1p2` mc names, `bjt_io25_mc` on its own variables, `vnpn2p5_2x_lp` ss `dis`, `mom_mc` own variables,
  `mismod_bjt` default 0, all 60 resistors `noisy=1`, `prelayout` works (+ sections `<corner>_mos_pre`), `nnat1p2_lp`
  vsat(T) floor above 69 C (vendor vsat reached 0 below 125 C at w ~ 1 um), BSIM4 stress threshold factor
  Kstress_vth0 floored at 0.2 in `nnat1p2_lp` / `pm2p5_lp` (vendor K = 0 inside the legal range, w ~ 1 / l ~ 1 um and
  w = 3.29 um per finger: with sa / sb from a layout, which the vendor LVS extracts, the threshold moved by volts;
  bit-identical where |K| >= 0.2, every other card has |K| >= 0.196; `nm2p5_lp` / `nmod3p3_lp` reach 0 just below
  their minimum length, not floored).
- `icsprout55/libs.tech/vacask` (2026-12-15, SYMBI-99) — VACASK 0.3.4 copy of the ngspice models, GENERATED by
  `hacking/vacask/ngspice2vacask.py` (same sections; don't hand-edit). BSIM4.5 cards -> `sp_bsim4v5`: ngspice's BSIM4v5
  converted by VADistiller (`hacking/vacask/bsim4v5/`, recipe in its README; shipped as `osdi/bsim4v5.va` +
  `B4TERMS_OF_USE`, VACASK compiles it on `load`, 2.5 s). **The .va is AGPL-3.0-or-later (VADistiller output), shipped
  in the Apache-2.0 PDK with its licence text (`osdi/AGPL-3.0-or-later.txt`, 2026-12-15); `--bsim4 v8` = without it.** Two deliberate differences to ngspice-47: the LOD / WPE
  low field mobility factor (ngspice-47 drops it, `u0temp = pParam->u0temp * mulu0`, fixed in its `pre-master-48` by 3e8a21a; Id ~1e-5 at the default
  sa / sb, up to 6 % with sa / sb set, 13 - 19 % with a strong WPE vector) and exact zero bias derivatives (Vdseff /
  qbs / qbd constants at Vds = 0 / zero junction bias; VACASK's own `sp_bsim4v8` lacks them). `--bsim4 v8` = former
  library (`sp_bsim4v8` + BSIM4.5 zero-area junctions, `bsim45_jct=0`). ngspice's `sa sb sd` scaling, bin selection,
  voltage dependent R / C (incl. its 1e15 ohm across every C, noisy R as `white_noise`), `sigma_mis_*` copied into each
  subcircuit (one draw per instance). Checks: `hacking/vacask/compare.py` (265 cases, set-ups ng45 / vc / vc47 / vc8 /
  vc48 / ng48; vc47 = the ngspice-47 line: exact to the solver tolerance) and `mc_stat.py` (1000 samples, all
  consistent); results and every explained difference in `hacking/vacask/README.md`. Found, not ours (`hacking/vacask/upstream/`,
  2026-12-16): ngspice-47 BSIM4 mobility line (fixed upstream, nothing to report); VACASK Latin hypercube off by one
  (samples 1 and 2 share a bin) and zero bias derivatives of all four VACASK BSIM models (`sp_bsim3v3`, `sp_bsim4v8`,
  Cogenda `bsim3`, `bsim4`; the shipped `sp_bsim4v8` also has ngspice-47's mobility line): draft reports with
  verified patches, not filed. Not written up: ngspice's hand-coded BSIM4v5 ac derivatives (up to 6e-5), `temper`
  parameters rounded to 6 digits, subcircuit `m` halves behavioral R noise, BJT AC without `gdsub` / `irb`
  derivative, unknown subcircuit parameters ignored silently.
- `icsprout55/libs.tech/xschem` (SYMBI-45) — xschemrc, device symbols `ics55_pr/` (one per PCell / Magic
  generator device: same names, parameters, pin order, minimum defaults; MOS `w` = total width, `m` -> model
  `mr`; `corner.sym` emits the `.lib` sections and `.include`s of libs.ref netlists), test benches
  `ics55_tests/` (`run_tests.sh`, batch xschem + ngspice). Cell symbols `libs.ref/<lib>/xschem` come from
  install.sh. All GENERATED by `hacking/xschem/gen_xschem.py` / `gen_tests.py`; checks `check_symbols.py`
  (symbols vs PCells / Magic / models by simulation) and `lvs_loop.py` (xschem netlist vs PCell layout,
  KLayout LVS). Not in the kit: varactor, BJT, 3-terminal resistor, mom_3t symbols.
- `generate_rcx_rules/` — OpenRCX rules from the vendor StarRC ITF (`icsprout55-pdk/techfile/itf/ICsprout55_<corner>.itf`, same data as the former private kit `StarRC/ITF`, and as
  `hacking/decrypted_output/kItf*`): `itf2rcx.py` field solves every OpenRCX context with FasterCap 2D
  (drawn dimensions × the ITF 0.9 half node shrink; capacitance at the ITF `CAPACITIVE_ONLY_ETCH`, width - 2 x etch,
  spacing + 2 x etch, since 2026-12-12) into `libs.tech/librelane/rcx/ics55_{typ,rcworst,rcbest,cworst,cbest}.rules`
  (`nom_*` / `max_*` / `min_*` / `cmax_*` / `cmin_*`) and `rcx/layers_rc.tcl`; `itf2lef.py` writes the per corner tech LEFs
  `N551P6M_ecos{,_max,_min,_cmax,_cmin}.lef` (resistance only, since LibreLane extracts with `-lef_res`). Solutions are kept in
  `solutions/*.csv` (`--from-csv` regenerates without solving, a full solve is ~4 h per corner).
  Method and validation in `generate_rcx_rules/README.md`. The old `Makefile` flow is superseded.
  Correlation against the vendor Calibre xRC decks (SYMBI-96, `docs/xrc_correlation.md`, `hacking/xrc_correlation/`;
  xRC itself cannot run on the local Calibre 2012.2, so its capacitance models are evaluated directly on the
  OpenRCX line patterns): total C median per layer within +-1.5 % in all five corners (worst +-13 % at wide lines
  near MAXDISTANCE), coupling 2 - 6 % low at 1.5 - 6x min spacing; resistance identical. Before the etch the
  Cworst / RCbest totals were up to 17 % low and Cbest / RCworst up to 15 % high at minimum spacing.

## Known gaps

- LibreLane's Tcl bridge loses `dict set` on a dict made by `dict create` with values (TypeError in
  `py_dict`): put every key of a `*_DEFINES` dict into one `dict create`, without brackets. (Fixed
  2026-11-28 for `KLAYOUT_DENSITY_DEFINES select`: it never reached KLayout.Density, which then ran the
  whole deck, ~4 h on the 1.6 mm ics55io chip. The run time with the filter is not measured yet.)
- `ics55_fill.py`: `exclude_cells` (PDK config `^C4MIO_`) only matters with `exclude_layers` (empty by default
  since the density control, 2026-12-07); the one remaining `demo_chip` density marker (2026-12-08, run
  `ics55io_rc`) is PO_D_2_min (dummy PO needs 0.8 um from every AA; the 9-track FILL cells have 6-9 % poly), see
  WP4. Closed 2026-12-10 (run `step5_final`: 0 density markers with skip and check, Calibre 0); PO_D_2 lowest
  window 20.1 % (below 21 %: the four seal ring corner windows 20.1 - 20.6 % and one IO window 20.75 %), little margin: another pad ring or a larger
  die may bring windows back. ACT_D_3 is clear with 1.2 % margin (supply pad windows ~44.7 % AA next to the inner pad / core ring window at
  full fill 26 %); another pad ring arrangement can bring it back. The dummy block
  rules `*_D_2` are not modelled (no L;3 blocks in the flow).

Open work is tracked in the SymbioticEDA Plane tracker (bugs.ckdur.dev, workspace `symbioticeda`, label
`icsprout55`, titles `[ICS55] ...`; SYMBI-47 is the umbrella ticket). Keep it in sync with this list.

- Small `demo_chip` (0.9 mm, 16 ics55io pads, two counter macros, fill and seal ring), full flow with every step
  on, rebuilt ics55io (ESD arrays, power-on control, IOPadIn array; run `runs/ics55io_esd`, 2026-12-07): 52.7 min
  in a 16 GB container, peak 3.5 GB. Route DRC / OpenROAD antenna / power grid 0, Netgen + full-chip KLayout LVS
  match (7 min 48 s), Magic DRC (abstracts) 0, KLayout antenna 0 (4 min 50 s, 2 GB; Calibre antenna runset on the
  final GDS 0 as well), KLayout DRC 0 markers with `chip_level auto` (deep 35.6 min in the flow; flat, now the
  demo_chip setting: 37 min, 5.2 GB peak in an 8 GB LibreLane container, 681 rules), IR drop 2.97 mV, setup / hold WS 8.47 / 0.10 ns, density 29
  window markers. Against the 2026-12-06 run (old IO cells): setup WS 6.69 -> 8.47 ns (the worst path ends in
  the 4 mA pad; its c2p -> pad fall delay at 10 pF, ss 125 C, went 7.14 -> 3.30 ns with the new driver
  arrays, the path is now the rising edge, 5.48 ns); density 25 -> 29: ACT_D_1_max 6 -> 1 / MET1_D_1_max 4 -> 1
  (the IO cell windows are below 80 % AA now) but ACT_D_1_min 2 -> 5 (the outer 15 um of the IO cells has 23 %
  instead of 56 % AA, the edge windows over seal ring + bond pad + that strip drop to 19.4 - 19.9 %), and the
  M3 / M5 / T4M2 D_3 gradient markers split from one ring-wide region into four (count only). Same instance count,
  wire length, hold WS. Calibre full DRC deck not re-run on the new chip (the 2026-12-06 chip: 25 density, 0
  else). Flat KLayout DRC used to OOM at 14 GB on this chip: the deck put all 62 CONNECT statements (main front
  end, a second front-end copy `CT_1` / `*_EMPTY5`, the ESD copy `E*_EMPTY`, the seal ring) into one flat
  netter; one netter per independent group (34) fixes it (`hacking/svrf2klayout/README.md`, "Flat
  connectivity"). 9-track row pieces next to a macro halo shorter than a tap cell get no tap (counter_2 at x 468:
  132 `NW1_R_1`; at 452 clean).
- With the container's LibreLane 3.0.16, `Odb.CustomIOPlacement` makes the IO pins span the whole die (default pin
  length from the layer min AREA comes out ~10^6 too long when `IO_PIN_H_LENGTH` / `IO_PIN_V_LENGTH` are unset):
  `OpenROAD.IRDropReport` then fails with `PSM-0069` and `KLayout.Render` writes a zero-height image.
  `demo_counter` sets both lengths to 1 um and completes (2026-11-13, Netgen and KLayout LVS clean).
- RCX: Cbest / Cworst are generated since 2026-12-05 (OpenRCX rules, tech LEFs `_cmax` / `_cmin`, kpex `--corner cworst|cbest`); no STA corner uses them.
  Correlated only against the vendor xRC capacitance models on 2D line patterns (no Calibre xRC run, no crossover /
  plane / via / device level capacitance, no foundry silicon data). demo_counter total C with the etch: Cbest 0.0274,
  RCworst 0.0300, typ 0.0312, RCbest 0.0326, Cworst 0.0384 pF.
- Generated libraries `ics55t9` / `ics55t7` (post-layout views of stdcell-gen `cb9ee49`, 2026-11-28): latches
  synthesize (`SYNTH_LATCH_MAP`), flip-flop hold no longer grows with the data slew. **Not ready for a production
  tapeout; risk accepted**: timing ~8 % faster than the vendor methodology, setup / hold tables with one clock
  slew, 3 corners, not rebuilt from the committed generator sources, nothing silicon proven. ics55t9 may need a
  100 % hold buffer budget; ics55t7 has no usable set+reset flip-flop. See `stdcell_gen/README.md` and
  stdcell-gen `docs/ics55_pdk_feedback_2026-11-28.md`.
- Former 1.6 mm `demo_chip` (vendor IO, before the 2026-12-06 small chip) with OpenROAD 26Q4: the detailed routing crash (pad MET5 pins), the unconnected VDD pad and
  `PSM-0025` are fixed (`io_lef_openpdk.py`, `pad_supply_terminals.tcl`; PDN checked alone: both nets connected,
  no unconnected shapes). Full run 2026-11-15 (`runs/debug_ics`): route DRC 0, power grid 0, OpenROAD and KLayout
  antenna 0, setup / hold WS 12.0 / 0.06 ns, IR drop worst 39 mV, Netgen LVS clean, Magic DRC 21 (one sliver on
  M2-M4 where the pad ring corner meets the next filler, abstract views), KLayout DRC 8422: 6990 in the IO pads
  (vendor layout, identical per instance to the former `drc_io` golden / a lone pad; RV_W_1 splits per pad seam on the
  ring), 1379 density minima (no fill), 49 M5 at the VDD3 / VSS3 pad connections (pdngen cuts the pad strap 0.1um
  from the core stripes, pieces 12.8um wide: M5_S_2/S_3/W_1b; the tech LEF has no wide metal SPACINGTABLE),
  2 PO_S_9 between rows (SYMBI-29), 2 recommended rules (NW1_R_1 untapped top filler row, RV_R_1). The core has no
  other marker. `Magic.StreamOut` is disabled in `demo_chip`: Magic
  takes the macro size from the PR boundary in the GDS, which is on layer 351/12, and reads no layer above 255.
- KLayout DRC on the demos reports vendor-intrinsic findings (IO pads, see above) and the density minima, so the
  demo configs set `ERROR_ON_KLAYOUT_DRC: false`; LVS errors still fail the flow. demo_counter (2026-11-15):
  KLayout DRC 12, Magic DRC 1094 (not classified).
- 18 std cells per Vt library differ between vendor CDL and layout (listed in `testing/README.md`). Per cell, 15
  more have a series stack in another order than the CDL (NAND2X0P5 ...; KLayout per cell, netgen and Calibre
  agree, the KLayout library-wrapper regression misses them, list in `hacking/magic/README.md`). All usable ones
  are excluded since 2026-11-17 (AOI22X4 already was).
- Magic: GDS layers > 255 need `magic_gds.py`; `MAGIC_EXT_USE_GDS: true` needs the step `ICS55.SpiceExtraction`
  (split gates, well pins; upstream `Magic.SpiceExtraction` fails on split stacks); netgen does not check the 9-track
  wells; Magic DRC: 125 + 113 partial Calibre rules, no antenna, no density, no edge operations, needs GDS
  input for the front-end rules (abstracts: metal / via rules only) and `ICS55.MagicDRC` for all styles (flat: memory grows with the design; filled demo_chip GDS 2 h, 17.8 GB, 2 LEF RV width markers on the seal ring seam); `MAGIC_GDS_FLATGLOB` for
  Magic.DRC on an ics55io chip is not set / tested.
- The standard cell libraries have no endcap cells (7-track: fillers instead, see Architecture; a design that does
  not substitute `ICS55.TapEndcapInsertion` only gets the row end `FILLER1`, and the cells in its top / bottom
  rows report `NP_EN_3` / `PP_EN_3`; 9-track: not checked). OpenROAD `tapcell` inserts no taps in rows shorter
  than `FP_TAPCELL_DIST` (15 µm), so tiny dies need absolute sizing.
- Decaps (SYMBI-34) only with `ICS55.FillInsertion` substituted (a design without it gets no decaps, `DECAP_CELLS`
  is empty in every library). Verified 2026-11-27 on a MET1 congested 140 um test design (`mix`, ~3500 cells):
  upstream insertion gave ics55t7 144 KLayout / 142 Calibre MET1 markers + 31 Netgen LVS errors, 9TSVT 1626
  MET1 markers + KLayout LVS fail, H7CR 25 markers (PO_S_2 / MET1_S_2 of FILLCAP4 against the row across); the
  step: no decap related KLayout or Calibre marker, Netgen / KLayout LVS clean, decap share of the filled area
  ics55t7 82 % (3221 DCAP*), 9TSVT 76 % (1752 FILLCAP*), H7CR 33 % (1830 FILLCAP4, limited by the edge keep-outs;
  without them 4925 FILLCAP4 gave 3344 PO_S_2 + 116 MET1_S_2 + 1 ACT_S_2, Calibre confirmed). demo_counter
  (H7CR): 1303 FILLCAP4, 44 %, flow complete, KLayout / Calibre DRC only CHIPEDGE_EN_1 and density minima.
  Limits: the router's checker and the margin cover MET1 only (the decaps have no other routing layer); cell to
  cell interactions are only handled through `ICS55_DECAP_EDGE_KEEPOUT` (needed for 7-track `FILLCAP4`; the
  `DCAP*` / 9-track `FILLCAP*` were clean stacked and abutted on the test design, not proven for every
  neighbour); on the 140 um die the die level AA / PO density of H7CR drops by ~1 % (19.4 -> 18.2 % AA, the row
  area stays >= 24 % AA / 22 % PO); `demo_chip` (Chip flow) does not substitute the step yet (not run); KLayout DRC takes longer with many decaps (ics55t7 test: 1.5 -> 7.5 min). 9-track runs
  needed Magic off at the time (its LEF reader rejected the `NP` / `PP` pin layers of the 9-track LEF, removed by
  `hacking/lef_implants.py` since), so Netgen LVS was not run there. Inserting the decaps before detailed routing instead (all free sites, the router sees the OBS) was
  also clean on ics55t7 (3389 DCAP*, detailed routing 7.9 instead of 5.9 min, routed MET1 150 instead of 967 um)
  but costs routability and is blind to MET1 rules missing from the tech LEF; not used.
- 7-track DRC fix (`stdcell_fixed/`): 179 cells per library still fail DRC and are excluded, among them every
  asynchronous reset / set+reset flop, the scan flops, most XOR / XNOR and `FILLCAP8/16/32`. Only left / right
  abutment is checked (`testing/abut_check.py`); poly ends of vertically adjacent rows can still meet `PO_S_9`
  (SYMBI-29). The per pin antenna areas (`antenna.pins`) were extracted from the vendor layout.
