# Magic tech file and Netgen setup for icsprout55

`icsprout55/libs.tech/magic/ics55.tech` and `icsprout55/libs.tech/netgen/ics55_setup.tcl` are
**generated** by `gen_magic_tech.py`. Do not edit them; change the generator and regenerate:

```bash
python3 hacking/magic/gen_magic_tech.py      # writes both files and hacking/magic/drc_coverage.txt
```

Nothing in them is typed in by hand:

| part of the tech file | source |
|---|---|
| GDS layer numbers | LAYER MAP of the vendor Calibre LVS runset (`icsprout55-pdk/pv/LVS`) |
| device layers (gates, diffusion, taps, diodes, poly resistors) | the layer derivations of that runset (each Magic layer names the Calibre seed it reproduces) |
| sheet / via / contact resistance, layer heights | the StarRC ITF, typical corner (`hacking/decrypted_output/kItfTyp.txt`) |
| capacitance (area, fringe, sidewall, overlap) | fitted to the FasterCap 2D solutions of WP1 (`generate_rcx_rules/solutions/TYP.csv`) |
| DRC rules | translated from the expanded Calibre DRC deck by `svrf2magic_drc.py` |
| netgen property tolerances | `TRACE PROPERTY` tolerances of the Calibre LVS deck (`mos_err` etc., 0.1 %) |

## Type model

Device layers are Magic types on the `active` plane, derived from ACT / POLY / CT and the
implant, oxide and Vt markers exactly as the Calibre deck derives its seeds (IO option
`TGOX_25`, since 2026-12-04: the TGOX devices without OD carry the 2.5 V names of the PDK models
and of the v2 libraries; the deck default `TGOX_33` calls the same gates `nm3p3_lp` ..., only
the deprecated former IO used that, and the netgen setup still knows both names):

| Magic type | model | Magic type | model |
|---|---|---|---|
| nfet / pfet | nm1p2_svt_lp / pm1p2_svt_lp | ndiode / pdiode | dio_1p2_np_pw_lp / dio_1p2_pp_nw_lp |
| nfetlvt / pfetlvt (NVT1/PVT1) | nm1p2_lvt_lp / pm1p2_lvt_lp | ndiodelvt / pdiodelvt | dio_1p2_*_lvt_lp |
| nfethvt / pfethvt (NVT3/PVT3) | nm1p2_hvt_lp / pm1p2_hvt_lp | ndiodehvt / pdiodehvt | dio_1p2_*_hvt_lp |
| nfetnat (PSUB) | nnat1p2_lp | mvndiode / mvpdiode | dio_2p5_np_pw_lp / dio_2p5_pp_nw_lp |
| mvnfet / mvpfet (TGOX) | nm2p5_lp / pm2p5_lp | rnpo, rppo, rnposab, rpposab, rhrpo | re_{n,p}po[_sab]_2t, re_hrpo_2t |
| mvnfetnat | nnat2p5_lp | mvnfetod / mvpfetod (TGOX + OD) | nmod3p3_lp / pmod3p3_lp |
| rm1 .. rm5, rm6 (METnres) | re_m1_2t .. re_m5_2t, re_tm2_2t | mvnfetodnat | nnatod3p3_lp |

The OD types are the IO devices of the generated IO library `ics55io` (KLayout deck option
`IO=1825` / `TGOX_25`); the plain TGOX types exclude OD, so both options extract with one tech
file.

MOS are extracted as subcircuit calls (`X ... nm1p2_svt_lp w= l=`, like the ngspice models and the
`libs.ref/*/spice` views), diodes as `D` elements with `area` / `pj`, resistors as two-pin
subcircuits. In addition every implant / oxide / Vt / marker layer the decks use is kept
literally as a type on a plane of its own (`nimp`, `pimp`, `nvt1`, `tgox`, `sab`, `nodrc`, ...), so
GDS output reproduces it and DRC rules can refer to it. Contacts and vias are read as the exact
cuts.

Not covered (WP7): BJTs, varactors, MOM / MIM capacitors, well / diffusion resistors (`rnwell`
is connected to the well; the diffusion resistors need their own active types), the 3-terminal
resistors (RESCKTLVS), SRAM and DGOX devices, LDMOS, ESD-specific devices.

Device generators (`ics55.tcl`, parameters and pin order in [devices.md](devices.md)) draw the
covered devices; `testing/devices_test.py` checks them.

Approximations:
- Calibre's resistor poly is `POLYres NOT INTERACT SAB` (silicided) or `POLYres AND SAB`.
  Magic's GDS input has no INTERACT, so POLYres within 5 um of SAB counts as touching it
  (`SAB_HALO` in the generator).
- DGOX (1.8 V oxide) has no devices in the vendor deck; gates there are extracted as core
  devices.

### GDS layers above 255

Magic (8.3) only accepts GDS layer / datatype numbers up to 255. The vendor marker layers above
that (CHIPBLK 351, NODRC 357, SUBCKTLVS 313, PSUB 261, HRPBLK 385, WELTXT 388 / SUBTXT 387, ...)
are read as `(layer - 256, datatype + 100)`. `magic_gds.py <in.gds> <out.gds>` converts a GDS
into that numbering (a record level rewrite, no KLayout needed; the module lives in the LibreLane
plugin, `libs.tech/librelane/librelane_plugin_ics55/magic_gds.py`, `hacking/magic/magic_gds.py`
calls it); without the conversion those layers are simply not seen. What depends on them:

- `SUBCKTLVS` cuts the substrate (Calibre `sub2Ring`): in Magic it is the isolating substrate
  type `isosub`. The IO cells need it (e.g. VSS1 and VSSIO of `P65_1233_VSS1` are separate
  substrate regions).
- `WELTXT` / `SUBTXT` carry the VNW / VPW pin labels of the 9-track cells.
- `PSUB` marks native devices, `HRPBLK` the high resistance poly, `NODRC` the DRC exemptions.

Magic writes only `PSUB` and `HRPBLK` (drawn by the device generators) in the same Magic
numbering; `magic_gds.py --to-vendor <in.gds> <out.gds>` moves every datatype >= 100 back (no
PDK layer has one). The others are never written. LibreLane's Magic.DRC / StreamOut read the unconverted GDS (or
the LEF abstracts) and do not depend on them. A GDS extraction does (well labels, and Magic
reports the unknown layers as errors, which `MAGIC_CAPTURE_ERRORS` makes fatal): the plugin step
`ICS55.SpiceExtraction` converts the GDS first (see Netgen).

## Netgen

`ics55_setup.tcl`: source / drain permutation and parallel merging of the MOS (w added, l
critical), area / perimeter merging of the diodes, series / parallel merging of the resistors,
and the physical-only cells (fillers, well taps) ignored in the layout.

The reference netlists are `libs.ref/<lib>/spice/<lib>_lvs.spice`, made by `lvs_netlist.py` from
the spice views (install.sh):

- the vendor cells call parametrised helper subcircuits (`XI0 ... INV nw=210n pw=270n`);
  netgen does not pass parameters into a subcircuit, so they are inlined;
- the empty device stubs of the CDL (`.SUBCKT re_ppo_sab_2t POS NEG`, called with parameters)
  are dropped, so that the calls are black-box devices with numbered pins on both sides and the
  setup applies to them; empty subcircuits called without parameters (the ics55io tie cell
  `C4MIO_sc_tie`, the guard rings) are kept;
- split gates are reduced (`reduce_split_gates.py`, Calibre `LVS REDUCE SPLIT GATES YES`, as in
  the KLayout deck): the vendor layouts split wide series stacks into parallel legs while the
  CDL has one stack.

Physical-only subcircuits of ics55io (`C4MIO_GuardRing_*`, empty in the CDL) are
`ignore class`ed in both netlists (`FLATTEN_CELLS` in the generator; netgen keeps an empty
subcircuit as a placeholder, `flatten class` does nothing there).

`reduce_split_gates.py` is applied to the extracted netlist by the library regression and by the
LibreLane plugin step `ICS55.SpiceExtraction` (substitute `Magic.SpiceExtraction:
ICS55.SpiceExtraction`; needed for `MAGIC_EXT_USE_GDS: true`, harmless otherwise). The step

- converts the GDS to the Magic layer numbering (`magic_gds.py`) when it extracts from GDS;
- flattens the cells matching `ICS55_MAGIC_FLATGLOB` while reading (ics55io sets its subcells:
  their implants are drawn in the parent cell, and Magic derives device types per cell);
- ties the well pins `ICS55_EXT_TIE_PINS` (9-track: `VNW=VDD VPW=VSS`, as `lvs_netlist.py
  --tie-pins` makes the reference) and reduces split gates (`ext_netlist.py`). The extracted
  netlist before this is kept as `<design>.spice.magic`.

Netgen does not check the 9-track wells (they are tied on both sides); KLayout LVS does.

## Regressions

```bash
# inside the asic-all container, from the repo root
python3 hacking/magic/testing/lvs_lib.py ICsprout55_9TSVT_basic   # or ics55io (7-track / former IO entries: deprecated)
python3 hacking/magic/testing/drc_lib.py stdcell_9TSVT            # or abut_9TSVT, ics55io
```

`lvs_lib.py` extracts every cell with Magic and compares it with netgen against the `_lvs.spice`
view (split gates reduced on both sides, `--no-reduce` to switch it off). The 9-track wells are
the VNW / VPW pins; ics55io cells are read with the subcells flattened (`gds flatglob`, as
`ICS55_MAGIC_FLATGLOB`) and rails split inside a cell (`iovss_uq0`) joined by name.
`drc_lib.py` wraps the library like the KLayout DRC regression testcases of the same name
(`stdcell_9TSVT` plain, `abut_9TSVT` abutted rows with `FILL4_9TSVT`, `ics55io` grid) and
compares the markers of every translated rule with the KLayout goldens.

Results (2026-12-03, ICS55 v2):

| check | result |
|---|---|
| LVS ICsprout55_9TSVT_basic | 711 match, 8 empty (fillers); without the reduction 677 / 34 mismatch (AND2X4, AOI21X2, DFFRNQX4, the X4 AO / OA, TBUFX6 / 8, ...) |
| LVS ics55io | 15 match (every cell with devices), 8 empty (fillers, corner, bond pad); 2026-12-07 re-run with the ESD arrays, power-on control and IOPadIn arrays: the same after adding `C4MIO_PowerOnDetect` to the flattened subcells (without it the 9 output cells mismatched: its 4 OD MOS were not extracted) |
| DRC stdcell_9TSVT / abut_9TSVT / ics55io | 0 Magic markers, KLayout 0 on the translated rules (its goldens only hold untranslated rules: LU_S_2, density, NW1_R_1) |
| demo_counter (9TSVT, Classic flow) | Magic StreamOut, Magic DRC 0, Netgen LVS match (878 devices); KLayout DRC / LVS as before |
| demo_counter, `MAGIC_EXT_USE_GDS: true` + `ICS55.SpiceExtraction` | Netgen LVS match (well pins tied in 15 subcircuits) |
| split stack test (AND2X4, AOI21X2, AOI22X2, OA22X4, DFFRNQX4, GDS extraction) | Netgen match, 7 split stacks merged; without the reduction "Netlists do not match" |

The 9-track LEF needs `hacking/lef_implants.py` (install.sh) for Magic: its LEF reader rejects
the NP / PP pin geometry, which the script removes. Magic is no longer switched off for 9-track.

Rule level checks of the translation on small test layouts (not in the regression): `V1_EN_2*`
fires on a via with 0.02 um enclosure and not on 0.04 / 0 (two sides) or 0.03 all round,
`V1_W_1` on a 0.09 x 0.18 via, `NP_S_1` (OPPOSITE) on facing edges 0.1 um apart and not corner to
corner.

The 7-track results of 2026-11-13 (744 match, 13 property, 20 topology on H7CR; the FILLTAPH7R
NP / PP tile markers next to the fillers) are not followed up: the vendor 7-track is deprecated.
On the 9-track the tap cells next to the fillers give no implant marker (abut_9TSVT,
demo_counter).

## Cell antenna data (`lef_antenna.py`)

The vendor 7-track cell LEFs have no ANTENNAGATEAREA / ANTENNADIFFAREA. Magic's `lef write`
computes them from the extracted devices (gate) and the `tiedown` diffusion types:

```bash
# in the container: Magic on every cell of the _M2 GDS (the layout of the _ecos LEF)
python3 hacking/magic/lef_antenna.py extract icsprout55/libs.ref/ics55_LLSC_H7CR/gds/ics55_LLSC_H7CR_M2.gds \
    icsprout55/libs.tech/librelane/ics55_LLSC_H7CR/antenna.pins
# install.sh: vendor _ecos LEF + table -> <lib>_ecos_openpdk.lef (CELL_LEFS)
python3 hacking/magic/lef_antenna.py merge <lib>_ecos.lef antenna.pins <lib>_ecos_openpdk.lef
```

On the 9-track library, whose vendor LEF has antenna data, the Magic values agree within 1 % on
4480 of 4508 signal pins; the 28 others are in the G* ECO cells, where the vendor counts more gate
area than the transistors Magic extracts. The 7-track tables are committed
(`libs.tech/librelane/ics55_LLSC_H7C*/antenna.pins`, 3499 signal pins each), so install needs no
Magic. The antenna diode cells ANT2 / ANT4 get a liberty from `hacking/antenna_liberty.py`
(input capacitance = zero-bias junction capacitance of their diodes).

## DRC translation

`svrf2magic_drc.py` translates the expanded Calibre deck rule by rule; `drc_coverage.txt` has
the status and reason of every rule, `libs.tech/magic/ics55_drc_waivers.json` the DRC styles to
run and the exemption regions per rule. Status:

- `ok`: every output translated with operations believed exact (checked by the differential test
  below, which is the authority: a rule is only "equal to KLayout" where the test says so);
- `partial`: translated, with the named approximation (note in `drc_coverage.txt`) or with
  outputs missing;
- `no`: not expressible in Magic's DRC, or not exactly (reason given per rule, grouped in the
  summary): a rule is never approximated silently. This includes rules on a drawn layer Magic does
  not read and rules that need two drawn layers Magic reads into one type (CTi / CTbar etc.);
- `never`: uses layers Magic does not read and that the deck defaults never draw (other metal
  stacks, SRAM, ...).

Status (`drc_coverage.txt`, 711 rules): **125 ok, 113 partial, 376 not expressible, 97 never apply**; 86 native Magic rules, 219 CIF rules on 1127 CIF layers in 5 styles.

### How the rules are built

Inspired by the SkyWater sky130A and IHP sg13g2 Magic tech files (native width / spacing /
surround rules in `(fast),(full)`, derived-layer `cifmaxwidth ... bend_illegal` error layers in
`(full)` only, density / antenna left to KLayout), but generated, and with several CIF styles:

- Drawn-layer copies. Magic's device types hold ACT / POLY / CT only where the type model puts
  them (ACT without NP / PP and a CT on neither ACT nor POLY are not read; a contact or via type
  implies its metals). The DRC therefore reads ACT, POLY, CTi, CTbar, NW1res and MET1 .. MET5,
  T4M2, RDL a second time into marker types (`drcact`, `drcpoly`, `drcct`, `drcctbar`,
  `drcnwres`, `drcm1` .. `drcm7`, one plane each, not written to GDS, not extracted); the
  translated rules use these. `drcm1` .. `drcm6` are the metal without its slot layer
  (`cifinput ... and-not MnSlot`), so `METn NOT METnslot` is exact. Only the GDS reader fills
  these copies. A design read from DEF / LEF (`MAGIC_DRC_USE_GDS: false`, abstract views) has
  routing, vias and pins as `m1` / `via1` ... only: every `Vn NOT METn` rule then fired on every
  via cut (V1_EN_* .. V4_EN_* in `drc(full2)`: 1404684 markers on demo_chip, 8596 on
  demo_counter read from DEF). `ics55_drc_all.tcl` therefore has `ics55_abstract_paint` (used by
  `ICS55.MagicDRC` in DEF / LEF mode): the design is flattened and `drcm1` .. `drcm7` are painted
  from the CIF output layers of the `gdsii` style (`cif paint MET1 drcm1` ...), i.e. exactly the
  metal a Magic stream-out would hold (LEF OBS are `obsm*` types and not written). On abstracts
  only the metal / via rules see anything (the front-end copies stay empty, cell internals
  behind OBS are not checked, no exemption regions without a GDS). Checked: demo_counter from
  DEF 8596 -> 0, with one `drcm2` patch erased over a V1 cut V1_EN_5a_5b / V2_EN fire again;
  demo_chip 1404684 -> 0 (4.5 min, 1 GB).
- LEF OBS on a cut layer (the ics55io pads list cuts inside their obstructed metal) is read as
  an obstruction (`obs obsmN VIAn` in the `lef` section), not as a via: as a via its metals
  were only the cut, the metal around it `obsmN`, and V1 / V2 enclosure, M2 width and M1 / M2
  area fired on every such cut (1158 markers on the 23 pad abstracts, 1868 on the demo_chip pad
  ring edge). PIN cuts stay vias.
- Native rules (variants `fast`, `full`): `width`, `spacing`, `surround`, `area`, `edge4way`
  (`EXT ... OPPOSITE`: corner distance 0) on unions of drawn layers that share a plane. The DRC
  runs with `drc euclidean on` (Calibre's default metric).
- CIF rules: `cifwidth`, `cifspacing`, `cifarea` and `cifmaxwidth X 0 bend_illegal` (X must be
  empty) on templayers built from `and` / `and-not` / `or` / `grow` / `shrink` /
  `bloat-all` / `close` / `squares`:
  - INTERACT / INSIDE / OUTSIDE / ENCLOSE / TOUCH (and their NOT forms): `bloat-all` from a
    seed inside the selected layer, i.e. whole connected regions are kept or dropped. Touching
    is a 1 nm grow of the other layer, outside it, with `not-square`: a corner-only contact
    (one 1 x 1 nm square) does not count, as in Calibre / KLayout. Magic 8.3.697 has region operators (`interacting`, `overlapping`, ...)
    but they never output anything (their copy loop pushes no tile; fixed upstream after
    8.3.697, commit 2c6d97b2) and the flagged ones crash the style load next to `squares`
    (CIFTechFinal takes their flag for a BloatData pointer); they are not used.
  - `AREA X < a` as a selection: the regions of X are the enclosed space of a 1 nm frame around
    X, `close` fills those below a. Magic scales the `close` argument linearly with the grid
    rescale: the value is written for the 5 nm internal grid that `ics55_drc_all.tcl` always
    sets (`scalegrid 1 2`).
  - `WITH WIDTH`: opening by the width (`shrink s`, `grow s`, s = (w - 1) / 2, exact on the
    5 nm grid), as the KLayout runtime defines it.
  - `HOLES`: `close` without a limit (HOLES INNER taken as all holes; HOLES EMPTY / with an
    area constraint is `no`); `XOR`: two `and-not` and an `or`; `NOT RECTANGLE X == a BY == a`: width a plus "X minus the a x a squares it
    holds is empty" (the squares go through a templayer: `squares` straight on the stacked
    contact types crashes 8.3.697).
- Several CIF styles: a style holds at most 255 layers; the rules are packed in deck order into
  styles of <= 250 layers (`drc`, `drc2`, ...), each checked by its own DRC variant (`drc(full)`,
  `drc(full2)`, ...). Rules whose layers grow / shrink by more than 1 um come last, so that only
  the last style carries the large halo Magic adds to every check area.
- Exemptions (`<check> NOT INSIDE NODRC`, `NOT INTERACT SRAMALL`, `NOT <marker>`, `AND <marker>`)
  cannot be applied per rule in Magic; they are stripped from the rule and applied to the
  markers afterwards from the GDS (`magic_drc.py`: a marker is dropped when it lies inside /
  touches the region). Exemptions that are not a union of drawn layers make the rule partial.
  A rule whose outputs have different exemptions gets one message per output (`... {i}`, waiver
  key `<rule>#<i>`). Magic boxes of edge rules (width, spacing, enclosure) reach past the
  violating shape by up to the rule distance, so for those the region is grown by that distance
  (`halo` in the JSON); area and region rules are not grown. The cost: a violation within the
  rule distance of the exemption region is dropped too (Magic's marker does not say which
  shape violates), so near NODRC / SRAM / marker edges Magic misses some violations KLayout
  reports (the KLayout-only windows of the `ok` width / spacing rules in the test below).
- `ENC` is a CIF rule (`cifspacing` of the inner part inside the outer layer against a ring
  just outside the outer layer), not Magic's `surround`: `surround` checks only the strip inside
  the outer edges and flags e.g. SAB crossing an ACT edge, which Calibre measures differently.
- Magic keeps only the first message of identical checks, so the translated rules are written
  before the LEF width / spacing rules.

Running all styles: `librelane_plugin_ics55/scripts/ics55_drc_all.tcl` (`ics55_drc_all <cell>
<styles> <out>`), in LibreLane the step `ICS55.MagicDRC` (substitute `Magic.DRC:
ICS55.MagicDRC`): GDS converted to the Magic layer numbering, all styles, exemptions, report
and metric as `Magic.DRC`. Plain `drc(full)` (LibreLane's `Magic.DRC`) checks the native rules
and the first CIF style only.

The script checks flat and in one DRC tile: Magic checks every cell definition on its own (a
connectivity rule such as NW1_R_1, "NW without a tap", would flag every cell whose tap is in
another cell), and it builds the derived layers per DRC tile (by default 16 x the largest rule
distance), which cuts the `bloat-all` regions at the tile edges. The cell is flattened, moved to
positive coordinates and the step size set to twice its size (Magic places the tiles at odd
multiples of half the step). Magic resets the step size to its default when it loads the CIF
style of a DRC style, at its first check, so a check of a small box comes first (without it
the default tiles, 24 .. 40 um, cut the NTAP / NW rings of the IO cells: false NW1_R_1 / CT_R_5). Memory and run time therefore grow with the design: the 23 ics55io
cells (940 x 750 um flat) take about 8 min and 4 GB, mostly the last style (openings of 6 um and
17.5 um: `M*_W_1b`, `RDL_W_1`). The filled demo_chip GDS (1.6 x 1.6 mm) takes 2 h 0 min and 17.8 GB
(drc(full2) alone 68 min); after the exemptions it has 2 markers, a LEF RV width rule at a keyhole
seam of the 45-degree seal ring polygon (status_2026-12-04.md). Larger chips would need windowing. Magic's periodic crash backup (the whole database every 10 min)
is switched off: with the flat design it wrote tens of GB during one check.

Approximations that make a rule `partial` (the test results show where they matter):

- two-layer `EXT` in CIF: shapes of the second layer touching the first are left out (Magic's
  two-layer `cifspacing` flags touching / crossing shapes, Calibre measures exterior edges);
- `ENC` in CIF: inner parts outside the outer layer are not measured near the crossing;
- `RECTANGLE ENCLOSURE ... GOOD`: `surround` with the enclosure every GOOD set implies (all
  sides >= the smallest, two opposite sides >= the largest needed), on Magic's cut types (cuts
  that Magic does not read as a contact are not checked);
- layers of the other metal stacks (MET6 .. MET8, T2M, T4M1, T8M and their vias; the deck
  default is 1P6M) are dropped from ORs / NOTs (never drawn in this stack);
- the deck defaults are translated (IO `TGOX_33`); with ics55io (`IO=1825`) KLayout evaluates a
  few TGOX / OD rules differently.

Not expressible in Magic (`no`, never approximated; KLayout signoff covers them): edge layer
operations (COIN / INSIDE / TOUCH EDGE, LENGTH, ANGLE, EXPAND EDGE, CONVEX EDGE: Magic DRC has
no edge layers), RECTANGLE / ENCLOSE RECTANGLE selections, selections with a polygon count,
EXTENT, a check result used as a layer, check options without Magic equivalent (PROJECTING,
PARALLEL, ANGLED, CORNER TO EDGE, INSIDE ALSO, CONNECTED), zero distance allowed (`> 0`) where
Magic flags touching, two-layer INT, WITH TEXT, a drawn layer Magic does not read (FUSEALL,
FUTR, DEUPAD, ...), two drawn layers Magic reads into one type (VIAn / VIAnbar) where the rule
needs only one, HOLES EMPTY / with area, DENSITY and NET AREA RATIO (antenna; KLayout only).

### Differential test against KLayout

```bash
# inside the asic-all container, from the repo root (about 1 min with 8 samples (1904 windows), Magic about 20 s of it)
python3 hacking/magic/testing/drc_diff.py --out /opt/ext/drc_diff --samples 8
python3 hacking/magic/testing/drc_gds.py <design.gds> --out DIR    # one GDS, rule by rule
```

`drc_diff.py` generates for every translated rule N random windows from the drawn layers of the
rule (rectangle sizes, gaps and enclosures around the rule's own values: value - 5 nm, value,
value + 5 nm, 2x, 3x; 5 nm grid; implant / well context), checks the whole field with KLayout
(the translated rules selected) and with Magic (all styles, exemptions applied), and compares
every window for every rule: fires in both, KLayout only, Magic only, neither.

Result (1904 windows, every translated rule tested on every window):

| status | rules | Magic == KLayout | differ | not hit by the windows |
|---|---|---|---|---|
| ok | 125 | 101 | 16 | 8 |
| partial | 113 | 30 | 42 | 41 |

No window where Magic flags and KLayout does not (no false markers). Same result when the
windows are replayed with the current tech (`--replay`, 2026-12-04 08:10). A fresh run with
the same options (other windows, 94 / 20 / 11 ok, 29 / 43 / 41 partial) found **one Magic-only
window: M4_W_1a** where MET4 NOT MET4slot leaves two pieces touching only at a corner; Magic's
width check flags the corner contact (0.1 x 0.1 box at the corner), KLayout / the deck do not.
A Magic artefact on a slot pattern that a design would not draw; not fixed.

Rules where Magic misses violations KLayout reports (windows): AADUM_S_4 partial (6), AADUM_S_6 partial (1), AAres_EX_1 partial (2), AAres_S_1_PVT3 partial (1), ACT_EN_1 partial (1), ACT_S_6 partial (1), ACT_S_8 partial (4), CHIPEDGE_EN_2 partial (1), CT_EN_2b partial (1), CT_S_1 ok (1), CT_S_3 partial (1), DG_EN_1 partial (1), DNW_EN_1 partial (35), DNW_W_1 ok (1), HRP_S_1 ok (1), HRP_W_1 ok (3), M1DUM_S_13 partial (1), M2DUM_S_13 partial (1), M3DUM_S_13 partial (2), M4DUM_S_13 partial (2), M5DUM_S_13 partial (1), NP_W_1 ok (3), NW1_W_1 ok (1), NWresSTI_EX_1 partial (2), NWresSTI_S_1 partial (1), PODUM_S_4 partial (4), PODUM_S_6 partial (1), PODUM_S_7 partial (2), POLYres_EX_2 partial (1), PP_EN_3 partial (1), PP_S_1 ok (1), PP_W_1 ok (2), PSUB_EX_1 partial (1), PSUB_S_1 ok (1), PSUB_S_3 partial (5), PSUB_W_1 ok (1), PVT3_S_4 partial (2), RV_S_2 partial (1), SAB_EX_1 partial (12), SAB_EX_2 partial (15), SAB_EX_3 partial (6), SAB_S_1 ok (2), SAB_S_3 partial (18), SAB_S_5 partial (11), SAB_S_6 partial (7), SAB_W_1 ok (4), T4M2DUM_S_13 partial (1), T4V2_EN_2_EN_3 partial (1), TG_S_1 ok (1), TG_S_2 partial (1), TG_S_5 partial (5), TG_W_1 ok (2), ULLD_EX_1 partial (4), ULLD_S_1 ok (1), ULLD_S_2 partial (2), ULLD_S_4 partial (1), ULLD_W_1 ok (1), V4_EN_5a_5b partial (1).

Every KLayout-only window of an `ok` rule has a NODRC / SRAM exemption edge next to the
violation (the halo of the exemption, see above); the `partial` ones are their named
approximations. Library and design checks (2026-12-04, `drc_lib.py` / `drc_gds.py`): 9TSVT
library grid NW1_R_1 717 == 717 (same cells), 9TSVT abutted rows: same cells apart from the
fillers (the KLayout attribution skips filler cells), ics55io: NW1_R_1 16 == 16, no other rule
in either tool, demo_counter (9TSVT): no translated rule fires in either tool. No Magic-only
marker anywhere.

KLayout stays the signoff DRC / LVS.
