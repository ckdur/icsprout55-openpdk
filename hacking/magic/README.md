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
`TGOX_33`: 3.3 V devices are TGOX):

| Magic type | model | Magic type | model |
|---|---|---|---|
| nfet / pfet | nm1p2_svt_lp / pm1p2_svt_lp | ndiode / pdiode | dio_1p2_np_pw_lp / dio_1p2_pp_nw_lp |
| nfetlvt / pfetlvt (NVT1/PVT1) | nm1p2_lvt_lp / pm1p2_lvt_lp | ndiodelvt / pdiodelvt | dio_1p2_*_lvt_lp |
| nfethvt / pfethvt (NVT3/PVT3) | nm1p2_hvt_lp / pm1p2_hvt_lp | ndiodehvt / pdiodehvt | dio_1p2_*_hvt_lp |
| nfetnat (PSUB) | nnat1p2_lp | mvndiode / mvpdiode | dio_3p3_np_pw_lp / dio_3p3_pp_nw_lp |
| mvnfet / mvpfet (TGOX) | nm3p3_lp / pm3p3_lp | rnpo, rppo, rnposab, rpposab, rhrpo | re_{n,p}po[_sab]_2t, re_hrpo_2t |
| mvnfetnat | nnat3p3_lp | mvnfetod / mvpfetod (TGOX + OD) | nmod3p3_lp / pmod3p3_lp |
| | | mvnfetodnat | nnatod3p3_lp |

The OD types are the IO devices of the generated IO library `ics55io` (KLayout deck option
`IO=1825` / `TGOX_25`); the plain TGOX types exclude OD, so both options extract with one tech
file.

MOS are extracted as subcircuit calls (`X ... nm1p2_svt_lp w= l=`, like the ngspice models and the
`libs.ref/*/spice` views), diodes as `D` elements with `area` / `pj`, resistors as two-pin
subcircuits. In addition every implant / oxide / Vt / marker layer the decks use is kept
literally as a type on a plane of its own (`nimp`, `pimp`, `nvt1`, `tgox`, `sab`, `nodrc`, ...), so
GDS output reproduces it and DRC rules can refer to it. Contacts and vias are read as the exact
cuts.

Not covered (WP7): BJTs, varactors, MOM / MIM capacitors, well / diffusion / metal resistors,
SRAM and 2.5 V DGOX devices, LDMOS, ESD-specific devices.

Approximations:
- Calibre's resistor poly is `POLYres NOT INTERACT SAB` (silicided) or `POLYres AND SAB`.
  Magic's GDS input has no INTERACT, so POLYres within 5 um of SAB counts as touching it
  (`SAB_HALO` in the generator).
- DGOX (2.5 V oxide) has no devices in the vendor deck with `IO = TGOX_33`; gates there are
  extracted as core devices.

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

Magic never writes these layers. LibreLane's Magic.DRC / StreamOut read the unconverted GDS (or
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
| LVS ics55io | 15 match (every cell with devices), 8 empty (fillers, corner, bond pad) |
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

`svrf2magic_drc.py` (coverage per rule in `drc_coverage.txt`): of 711 Calibre rules 151 are
translated fully and 13 partly (sound: no false markers, some violations missed), 446 skipped, 101
never apply (other metal options, SRAM, ...); 107 native and 88 CIF rules, 250 of 255 CIF layers.
(2026-11-13: 142 / 20, of which some were unsound, see the fixes below.)

- native rules (variants `fast`, `full`): width / spacing / surround / area on layers that are
  unions of drawn layers (also `X NOT <layer Magic does not have>`, e.g. `MET1o NOT MET1sloti`).
  `EXT ... OPPOSITE` becomes `edge4way` with corner distance 0 (Magic's `spacing` always checks
  corner to corner).
- CIF rules (variant `full`): `cifwidth`, `cifspacing`, `cifarea`, and `cifmaxwidth ... 0
  bend_illegal` (layer must be empty) on derived layers. Derived layers are templayers of the CIF
  output style `drc`, built with and / and-not / or / grow / shrink / `bloat-all` (INTERACT,
  INSIDE, OUTSIDE, ENCLOSE; seeded from inside the flooded layer, which is a CIF layer so that
  stacked contact types are included) / `close` (HOLES) / `squares`.
- `NOT RECTANGLE X == a BY == a` (fixed cut size, `V1_W_1` ...): `width a` plus "X minus the
  a x a squares it holds is empty" (Magic's `maxwidth` only bounds the narrow side).
- `RECTANGLE ENCLOSURE ... GOOD` (`V*_EN_2*`, `CT_EN_4*`): partial, `surround` with the smallest
  enclosure of all GOOD sets on every side plus the largest needed on two opposite sides
  (`directional`). Enclosures that pass only through a specific GOOD combination are missed.
- `ENC` in CIF: the error region next to the parts of the inner layer outside the outer one is
  dropped (where poly leaves SAB its edges are perpendicular to the SAB edge, Calibre does not
  measure them). Two-layer `EXT` in CIF: shapes of the second layer that touch or cross the first
  are left out (Calibre measures exterior edges only). Both partial near such crossings.
- Lower bound `> 0` (zero allowed, `TG_EX_*`, `DG_*`): skipped for `ENC` and two-layer CIF `EXT`
  (Magic flags coincident edges / touching shapes there).
- Exemption wrappers (`... NOT INSIDE NODRC`, `NOT INTERACT SRAMALL`, `NOT <waiver marker>`, also
  through named intermediate layers) are stripped: Magic cannot exempt regions per rule. Waiver
  markers: NODRC, SRAMALL, SRINGBLK, INDALL, LATCHUP, SRBLK, GRID, EFUSEALL, ESDIOE, LDMOS.
- CIF budget: whole rules only, greedily by the layers they still need after sharing; recommended
  rules (`_R_`) and the special resistors (`NWres*`, `AAres*`, `HRP*`) last. 58 rules do not fit
  (among them `NP_EN_3` / `PP_EN_3`, `DNW_S_5`, the resistor rules); a second style would be needed
  for them, LibreLane runs `drc(full)` only.
- skipped: edge operations, WITH WIDTH, LENGTH, ANGLE, DENSITY, NET AREA RATIO (antenna), WITH
  TEXT, AREA as a selection, constrained INTERACT counts, CONNECTED spacing, PROJECTING / PARALLEL
  / ANGLED filters.
- Magic contact and via types always carry their metal, so "cut not enclosed by metal" cannot
  be seen directly (the enclosure rules above check it through `surround`).
- The translation uses the deck defaults (IO `TGOX_33`); with ics55io (`IO=1825`) KLayout
  evaluates a few TGOX / OD edge rules differently.
- `ALPAD` (aluminium pad of the bond pad cells) is a marker type, for `RDL_EN_2`.

KLayout stays the signoff DRC / LVS.
