# svrf2klayout — Calibre SVRF → KLayout DRC/LVS for ICS55

The KLayout decks `icsprout55/libs.tech/klayout/tech/ics55.drc` and `ics55.lvs`
are **generated** from the public Calibre decks in `icsprout55-pdk/pv/`.
Do not edit them by hand; change the translator or runtime here and regenerate.

## Regenerating

```bash
. 616cad                                   # Calibre on PATH (only needed to re-expand the TVF decks)
calibre -E ICsprout_CalDRC_expanded.svrf -drc ../../icsprout55-pdk/pv/DRC/ICsprout_CalDRC_55LLULP1233_REV1_0_OS.drc
calibre -E ICsprout_CalLVS_expanded.svrf -lvs ../../icsprout55-pdk/pv/LVS/ICsprout_CalLVS_55LLULP1233_REV1_0_OS.lvs
calibre -E ICsprout_CalANT_expanded.svrf -drc ../../icsprout55-pdk/pv/DRC/ICsprout_CalDRC_55LLULP1233_REV1_0_OS.ant
# (they stop with "cannot open *.gds" after writing the expanded file - that is fine)

python3 svrf2klayout.py     ICsprout_CalDRC_expanded.svrf ../../icsprout55/libs.tech/klayout/tech/ics55.drc --extra chip_rules.rb
python3 svrf2klayout_lvs.py ICsprout_CalLVS_expanded.svrf ../../icsprout55/libs.tech/klayout/tech/ics55.lvs
python3 svrf2klayout.py     ICsprout_CalANT_expanded.svrf ../../icsprout55/libs.tech/klayout/tech/ics55_antenna.drc --name ICS55_ANTENNA

# antenna rules into the LibreLane tech LEFs (after generate_rcx_rules/itf2lef.py rewrote them)
L=../../icsprout55/libs.tech/librelane
python3 ant2lef.py ICsprout_CalANT_expanded.svrf $L/N551P6M_ecos.lef $L/N551P6M_ecos_max.lef $L/N551P6M_ecos_min.lef
# via array spacing (V1_S_2 .. V4_S_2, CT_S_1a) as cut layer ADJACENTCUTS spacing, same files
python3 cutspacing2lef.py ICsprout_CalDRC_expanded.svrf $L/N551P6M_ecos.lef $L/N551P6M_ecos_max.lef $L/N551P6M_ecos_min.lef
```

The same files are copied to `../icsprout55-pdk/klayout/tech/` (the PDK fork).

## Pieces

| file | purpose |
|---|---|
| `svrf_parse.py` | SVRF parser (layers, derived layers, rule checks, `#IFDEF`, macros, CONNECT, DEVICE, ATTACH) |
| `svrf2klayout.py` / `svrf_runtime.rb` | DRC code generator and the Ruby runtime implementing each SVRF operation |
| `chip_rules.rb` | extra KLayout-only chip-level DRC rules (`--extra`, see "Chip-level rules") |
| `svrf2klayout_lvs.py` / `svrf_lvs_runtime.rb` | LVS generator, generic seed/pin device extractor, CDL reader, split-gate reduction |
| `svrf_props.py` | Calibre property programs (`DMACRO ... [PROPERTY]`) -> Ruby, run per device by the LVS runtime |
| `flat_markers.py` | KLayout report (deep or flat) vs Calibre ASCII db per marker in top cell coordinates (`--merge-edges`) |
| `compare.py`, `microtest.py`, `unmatched.py`, `show_rule.py`, `dbgrun.sh` | run Calibre and KLayout on one layout and compare rule by rule |
| `gen_critical.py`, `crit_report.py` | generate pass/fail critical shapes per rule and classify the result |
| `mkrow.py`, `mkrows.py`, `lvs_percell.sh`, `calibre_lvs.sh`, `runlvs.sh`, `v2cdl.py`, `swapcells.py` | LVS test vehicles and runners |
| `tests/` | micro-test inputs, critical-shape layout description, result tables |

KLayout is run through docker (`kl.sh`); set `KLAYOUT_BIN` for a native binary in `klayout_run.py`.

### Lazy operands

Derived layers inside a rule are lazy (`SvScope`), but the operands of one operation were
evaluated eagerly. For operations that are empty when one operand is empty, the generator passes
the operands as `SvLazy` (`sv_bool_lz`, `sv_esel_lz`, `sv_check_lz`), and the runtime looks at
one operand first and skips the other when the first is empty:

- `NOT` / `AND`: the first operand.
- Edge selections (`COIN`, `TOUCH`, `INSIDE`, `WITH EDGE` ...): either operand. The second one only
  without `NOT`, without a count and not for `OUTSIDE EDGE`.
- Two layer `EXT` / `INT` / `ENC`: either operand, not with `OUTSIDE ALSO` or `CONNECTED`.

The operand to look at first is one that is computed already. If neither is, the generator
decides with a static cost estimate (`Gen.cost`): checks are expensive, and through a lazy
operation the cost is that of its cheapest short-circuiting operand. Example: `M1DUM_S_7` (all
metals) computes a 0.6 um spacing on all of M1 but only uses it next to M1 >= 1.5 um wide,
which the standard cells do not have. It took 131 of 177 s on 100 abutted 7-track cells and now
takes nothing. The results are identical marker by marker (abutted and grid std cells, IO
library, antenna vehicle).

## Running the decks

DRC (`klayout -b -r ics55.drc -rd ...`): `input`, `topcell`, `report`, `thr`/`threads`,
`flat=1`, `select=<regex>`, `unselect=<regex>`, `densityRules=False`, `dump=LAYER[,RULE:LAYER]`,
`jobs=N`, `sv_verbose_flag=1` (time per rule and per slow layer), `log=<file>`, and any deck switch,
e.g. `-rd OPEN_RECOMMENDED_ON=YES`.

Chip-level rules: `chip_level=on|off|auto` (also forwarded to the `jobs=N` processes).

| value | chip-level rules |
|---|---|
| `on` (default) | run, as in Calibre |
| `off` | skipped: blocks / macros (`demo_counter`) |
| `auto` | run only if the layout (top cell and below) has shapes on the seal ring marker SRINGBLK: 354;13 (the layer the deck reads) or 354;12 (DRM table datatype, also drawn by `ics55_sealring.py`); the decision is logged (`SVRF: chip_level=auto: ...`) |

The rules (`CHIP_LEVEL_RX` in `svrf2klayout.py`, written into the deck as `$sv_chip_level_rules`):
`CHIPEDGE_EN_1..3` (layout / DNW / seal ring metal enclosed by the chip border CHIPEDGE = CHIPBLK
351;12; on a macro our PR boundary is CHIPBLK and the pins sit on it, `CHIPEDGE_EN_1` fires,
Calibre too) and the 44 seal ring construction rules `SRCK_*` (they only see shapes inside
SRINGBLK, so they are silent without a seal ring anyway). Not included: rules that use SRINGBLK /
SRBLK / GRID only as an exclusion, and the dummy fill spacing to CHIPBLK (`AADUM_S_11`,
`PODUM_S_9`, `M1DUM_S_12` .. `M8DUM_S_12`, `T4M2DUM_S_12`), which are fill rules. The vendor switch
`CHIPEDGE_CHECK=NO` still removes the `CHIPEDGE_EN_*` rules (not the `SRCK_*`). Test:
`tests/micro/chip_level_test.py [--calibre]` (on / off / auto, with and without the marker, `jobs=1`
and `2`, invalid value rejected; `--calibre`: default = Calibre).

Extra KLayout-only chip-level rules (`chip_rules.rb`, appended by `svrf2klayout.py --extra
chip_rules.rb`; every `sv_rule` of an `--extra` file is added to `$sv_chip_level_rules`, so
on / off / auto apply). They check design rule manual text that the vendor Calibre runset does not
implement, so **there is no Calibre reference for them**: they are verified only against the
expected markers of `tests/micro/chip_rules_test.py` (18 top cells, on / off / auto, `jobs=2`,
`CHIPEDGE_CHECK=NO`). They read their layers flat from the layout (CHIPBLK 351;12, SRINGBLK
354;13 and 354;12, frame 183;4; CHIPEDGE = CHIPBLK with its holes, as in the deck, but only the
CHIPBLK of the top cell: the vendor library GDS has CHIPBLK in every cell as its boundary).

| rule | DRM | flags |
|---|---|---|
| `SR_CORNER_1` | 3.3.46.4 (fab adds the seal ring) | only without any SRINGBLK (354;13 / 354;12): the parts of layout shapes (all layers but the marking layers 351..359 and 183) inside the right isosceles triangles with 35 um legs along the die edges at the 4 corners of the CHIPEDGE bounding box. A shape at (10, 10) from a corner is flagged, at (20, 20) not. With `chip_level=auto` it never runs (no marker = no ring = treated as a block): use `chip_level=on` for a chip whose ring the fab adds |
| `CHIPEDGE_R_1` | CHIPEDGE-R.1[N] (designer seal ring) | only with SRINGBLK: CHIPEDGE XOR the seal ring window (SRINGBLK with its holes filled): CHIPBLK grown, shrunk, missing, or a marker with cut outer corners. Removed by `CHIPEDGE_CHECK=NO` like `CHIPEDGE_EN_*` |
| `FRAME_R_1` | 3.2.1 / 3.3.46.1 (register frame 183;4) | frame XOR CHIPEDGE (missing frame, frame without CHIPBLK, frame grown), and the whole frame if it is not one rectangle after merging. Silent when neither CHIPBLK nor a frame exists (libraries, blocks without CHIPBLK) |

`ics55_sealring.py` draws what these rules expect: SRINGBLK with a square outer corner over d
0 - 20 (both datatypes), the frame 183;4 and, if the top cell has none, CHIPBLK, all equal to the
die.

**Density windows on the seal ring: `density_edge=skip|check` (default `skip`) — a deliberate
deviation from Calibre.** With `skip` the windowed density operations (`DENSITY ... WINDOW`:
`ACT_D_1`, `ACT_D_2`, `PO_D_2`, the `*_D_3` gradients, `Mn_D_2` ...) do not check a window whose
measured area overlaps the seal ring: the window, or with `INSIDE OF LAYER` the bound inside the
window, overlaps SRINGBLK (354;13 / 354;12, flat, top cell and below; the ring corners are part
of SRINGBLK). Such a window gives no marker and takes no part in a gradient comparison (an
interior window next to it is not compared with it). The ring has no poly and little AA, so with
Calibre every outer window row fails `PO_D_2_min` / `ACT_D_1_min` whatever the core does. The
metal `*_D_1` rules already measure inside `extent - GRID - SRINGBLK - INDALL` (Calibre too), so
their windows are kept. The whole-chip rules without WINDOW (`ACT_D_4`, `PO_D_1`, `Mn` ...) are
always checked, and without SRINGBLK (blocks, macros, libraries) nothing is skipped. `check` is the
Calibre result: `compare.py`, `fuzz_drc.py`, `klayout_run.py` (default for every `.drc` deck it
runs) and `testing/run_regression.py` pass it, so every comparison against Calibre stays valid.
With `sv_verbose_flag=1` the log gives the skipped windows per operation (`SVRF: density_edge=skip:
64 of 289 windows not checked`). Test: `tests/micro/density_edge_test.py [--calibre]` (SR / 354;12
only / no marker, skip / check / default, `jobs=2`, invalid value rejected; `--calibre`: check =
Calibre). demo_chip `ics55io_rc` final GDS, the 35 density rules flat: `check` 238 failing
`PO_D_2_min` windows (1 merged marker, = the LibreLane report), `skip` 174 (the 64 outer windows
dropped; the interior core row windows stay), 70 s each; no other density rule fires in either.
The alternative inside the vendor deck, NODRC (`ics55_sealring.py --nodrc-density`), only waives a
window marker that lies completely inside NODRC (`... NOT INSIDE NODRC` on the merged windows),
i.e. NODRC 100 um deep into the core, which also waives every NODRC-exempt rule there.

**Black-box cells: `blackbox_cells="RE1 RE2 ..."` (DRC, antenna and LVS deck; default empty = no
change).** For IO libraries whose GDS cannot be checked, e.g. the vendor ICS55 v2 IO
`IC055L_GPIO3P3V_CDG` (no AA 2;1 and no gate poly 41;1: no IO transistor can be extracted, the
front-end rules `CT_EN_1` ... fire inside every cell, Calibre too). Value: Ruby regular
expressions separated by blanks, each matched against the **whole** cell name (`\A(?:RE)\z`),
case-insensitive; the top cell is never a black box; an invalid expression stops the run. Example
for the vendor IO cells without their bond pads:
`-rd blackbox_cells='P(ANA|CUT|DBSDU|DISDU|OSCX|VDD|VSS|FILL|CLAMP|CORNER).*'` (quote it for the
shell; in a LibreLane `*_DEFINES` dict it is one value).

* DRC / antenna (`svrf_runtime.rb` `sv_blackbox_setup`): the geometry of every matching cell and of
  everything below it (all layers, shapes and texts) is removed from every rule input: the deck's
  default source is replaced by one that does not descend into these cells (KLayout
  `DRCSource#select("-<cell>")`; a sub cell that is also placed outside a black box keeps those
  placements). EXTENT (the layout bounding box), SRINGBLK for `density_edge` / `chip_level=auto`
  and the CHIPBLK of the top cell are read as before; the KLayout-only chip rules (`chip_rules.rb`)
  skip the black boxes too. Flat and deep mode, `jobs=N` (forwarded). The log names them:
  `SVRF: blackbox_cells: 5 instance(s) black-boxed (...): PCORNER x1 PDBSDU x1 ...`.
  * Windowed density rules: a window whose measured area (the window, or with `INSIDE OF LAYER` the
    bound inside it) overlaps the bounding box of a black-box placement is not checked and takes no
    part in a gradient comparison: the `density_edge=skip` mechanism, applied whatever
    `density_edge` says (`sv_verbose_flag=1` logs `blackbox_cells: n of m windows not checked`).
  * Whole-chip density rules (no WINDOW: `ACT_D_4`, `PO_D_1`): measured over the extent **minus**
    the black-box placements (layer area and window area). Counting the black-box area as it is in
    the GDS would count the IO ring as 0 % AA / PO (the vendor GDS has none) and fail `ACT_D_4_min`
    on any small chip (a 0.9 mm die with a 120 um ring: ~50 % of the area).
  * Dummy fill rules (`*DUM_S_*`) and the chip-level rules run unchanged on what is left; note
    that the vendor IO cells carry CHIPBLK 351;12 as their cell boundary, which goes with them
    (the die CHIPBLK of the top cell stays).
  * Antenna deck: the same removal. The metal of the black boxes then does not count for the
    antenna ratios of the nets connected to them (and the vendor GDS has no diffusion, i.e. no
    diode, either way): treat the antenna result of nets that enter an IO cell as unchecked.
* LVS (`svrf_lvs_runtime.rb` `sv_lvs_blackbox_prepare`), like a Calibre `LVS BOX` cell: the
  extraction runs on the interconnect of the black boxes (below), so the chip geometry connects
  to the black-box metal as drawn (rails through abutted cells, pin stubs). Then each top-most placement of a matching cell
  becomes one device of the class `<CELL>` in the top circuit, whose terminal `<TEXT>` is the net
  found under each text of the cell itself (depth 0, on the text layers of the deck's ATTACH
  statements, probed on the attach layer; texts of one placement with the same name are one
  terminal, their nets are joined). The texts of the black boxes do not name nets. In the
  schematic every instance of a matching subcircuit becomes a device of the same class (terminals
  = the `.SUBCKT` pins). The devices are compared by class and terminal nets: the content is not
  compared, but the chip-level connectivity of every pin is (a wrong or missing net on a pin is a
  mismatch). Details:
  * the terminals are the schematic pins; a pin without a layout text, or whose net leaves the
    cell nowhere, or whose net connects nothing else (no other device, no port), is an open
    terminal; the same rule opens the schematic terminals whose net connects nothing else (the
    `*_nc` nets of a netlister), so an unused IO pin compares as open on both sides;
  * a layout text that is not a pin of the schematic subcircuit fails the compare
    (`ERROR : black-box texts that are no schematic pins`);
  * before any layer is read, the cells that are only placed inside black boxes keep the
    interconnect layers only (`sv_lvs_blackbox_strip_layout`, in memory): the GDS layers the
    conductors and cuts of the CONNECTs with a cut are derived from whose conductors carry texts
    and are no seed / pin layer of a MOS, diode or BJT (nor joined to one without a cut), plus the
    ATTACH text layers; for ICS55 M1 .. M5, T4M2, the vias, RDL / pad and their texts (the log
    lists them). Front end, wells and markers of the black boxes are not read (the vendor IO
    cells: ~97 k shapes on the 0.9 mm chip, among them every contact). A black box with a pin text
    on any other conductor is kept whole, sub cells included: the standard cells have their well
    pins VNW / VPW as texts on the n-well / substrate (388;12 / 387;12), and the net of such a pin
    (tied to the supply by a tap cell of the row) exists only with the wells and taps as drawn.
    The front end of such cells is read as without the option. The SOFT devices (well tap
    connections) inside black boxes are kept when the other devices are removed;
  * after the reduction the black-box devices of both netlists are turned into instances of an
    empty circuit `<CELL>` with the same pins (`sv_lvs_bb_to_subcircuits`): the lvsdb lists black
    boxes as sub circuits, not as devices (ECC counts them that way). Not with `hier=1`;
  * the polygons of these interconnect layers with more than 512 points (`-rd break_points`) are
    broken before the connectivity (`sv_lvs_break`): the rails of the abutted IO cells merge
    into one polygon along the ring, and the net extraction tested every via against it
    (quadratic: a row of 12 / 24 / 48 vendor IO cells took 27 / 111 / > 480 s, broken 9 / 19 /
    40 s, the same netlist);
  * devices left in the black-box circuits and everything below them are removed (deep run
    mode: by hierarchy; `run_mode=flat`: the devices whose position lies inside a black-box
    placement); their nets stay;
  * ERC (`LVS EXECUTE ERC`): the black-box devices do not count as devices (their nets are
    treated as without the option, where the vendor IO cells extract nothing); otherwise the
    PATHCHK of the unlabelled ring nets flattened the whole ring metal;
  * a matching layout cell without a schematic subcircuit of that name gets no device (only its
    devices are removed); the bond pad cells are better not black-boxed (no texts, metal only);
  * `blackbox_ignore_cells="RE ..."` (LVS only, same syntax; applies only to cells that
    `blackbox_cells` matches too): those black boxes are not compared at all. Their placements
    get no device in the layout and their subcircuit instances are removed from the schematic
    (no device either); their metal stays in the extraction like that of every black box (ring
    continuity through abutted fillers / corners), and their content is removed. Meant for the IO
    fillers and corners (`P(FILL|CORNER).*`): they have no function, and a netlister may leave
    their ring pins unconnected (LibreLane writes `_unconnected_*` on POC / VDDD / VSSD of the
    vendor `PFILL*`), which with plain `blackbox_cells` (as with Calibre `LVS BOX`) is a device
    mismatch and splits the ring nets. A wrongly connected filler / corner is therefore not seen
    (by design); the pads stay compared. The log line `blackbox_ignore_cells: not compared:
    layout cells ...; schematic subcircuits ...` and the counts `N placement(s) not compared` /
    `N instance(s) not compared` show what was dropped;
  * works with the deep extraction (default) and `run_mode=flat`; with `hier=1` the black-box
    devices are created in the top circuit only (a black box placed below a hierarchical cell
    that is compared on its own will not match).
  * The vendor IO cells have texts for every pin on MET4 / MET3 / MET2 text layers (84;6 / 83;6 /
    82;6: signal pins at the core edge, the ring rails at both cell edges, PAD on the pad pin), the
    same names as the `.SUBCKT` pins of `IC055L_GPIO3P3V_CDG.cdl` (made LVS-ready by
    `hacking/cdl_convert.py --lef`, which also adds the empty physical-only subcircuits PCORNER,
    PFILL*, PAD_*). The extracted (hierarchical) circuits of these cells were no usable black boxes:
    the abutted ring rails merge into the parent cell (the cell circuit has no rail nets and no rail
    pins) and every via cluster that touches the merged rails becomes an unnamed pin (PCORNER 57527,
    PDBSDU 10432); hence the probe based devices above instead of `Circuit#blank`.

**This is signoff with a hole.** With `blackbox_cells` nothing inside the black boxes is checked:
neither their layout (DRC, antenna, density inside their area) nor their devices (LVS), nor the
interface between them and the chip: spacing / enclosure / overlap between chip shapes and
black-box shapes, chip metal touching unlabelled black-box metal (LVS sees it only if it shorts
two pins, as in the layout), density windows overlapping them, latch-up / well rules across the
boundary. It relies on the vendor's signoff of the cells and on placing them as the vendor
intends (abutment, pin access). Tests: `tests/micro/blackbox_cells_test.py [--compare-old REV]`
(DRC: plain and density rules, nested / shared cells, case, lists, top / no match, deep, jobs=2,
invalid value; unset = byte identical to the deck without the option) and
`tests/blackbox/vendorio_test.py IO.gds PAD.gds IO_LVS.cdl` (vendor IO test layout from
`mk_vendorio_test.py`: DRC / antenna / LVS with and without the option, LVS negative tests) and
`tests/blackbox/stdcell_test.py` (LVS of black-boxed 9-track cells with well pins: 12 cases, deep and
flat; tap cell compared, ignored, outside the black boxes or missing, short, open, swapped pins, wrong
well, cells in one netlist only).

Results 2026-12-21 (vendor `IC055L_GPIO3P3V_CDG_6M_0901.gds` + `IC055L_PAD_1P6M_5IM_T4M2.gds`;
test top: PCORNER, PDBSDU + bond pad, PVDD1, PVSS1, PFILL10 abutted, MET2 / MET4 wires to the
pins, one deliberate 0.05 um MET2 space at x 300; full deck, `chip_level off`, 4 threads):

| run | result |
|---|---|
| DRC flat, no option | 149 s, 177268 markers in 21 rules, 177249 inside the IO cells (CT_EN_1 161986, CT_S_2 15143, NW1_R_1 120, density) |
| DRC flat, `blackbox_cells=P(...).*` | 6 s, 5 markers: M2_S_1 1 + M2_S_2 2 (the deliberate space), ACT_D_4_min 1 + PO_D_1_min 1 (whole chip: the test die has no AA / PO outside the IO); 0 inside the IO cells; every density window over the ring skipped |
| DRC deep, same option | 467 s, the same 5 markers |
| antenna, without / with | 71 s / 2 s, 0 markers (no gate in the layout) |
| LVS, no option | no match: the layout top circuit is empty (before the fix: a false "match", see the LVS options) |
| LVS deep / flat, option | match (84 s / 18 s): 5 devices on both sides, 6 open terminals on both sides (unused PDBSDU pins: PD PU S0 S1 S2 ST) |
| LVS, A / C of the PDBSDU swapped in the schematic | no match (deep and flat) |
| LVS, ie wire missing in the layout | no match (deep and flat) |
| LVS, PFILL10 without pin POC in the schematic | no match (the POC text is no schematic pin) |
| LVS, PFILL10 wrongly connected in the schematic (`_unconnected_*`, VDD / VSS swapped) | no match |
| LVS, `blackbox_ignore_cells=P(FILL\|CORNER).*` as well (2026-12-22) | match (deep 29 s / flat 9 s): 3 devices on both sides, 2 placements / 2 instances not compared |
| the same, PFILL10 wrongly connected | match (ignored by design) |
| the same, A / C of the PDBSDU swapped | no match (the pads stay compared) |

LVS run time on a LibreLane chip with the vendor IO (2026-12-22: 0.9 mm, 255 black-boxed IO /
filler placements, ~14 k std cells, 7930 FILLDENS64, two counter macros, dummy fill, seal ring;
deep, no `threads`): before, more than 80 min without a result (the front-end derivations of the IO
cells, then the via test against the ring-long rail polygons); now 27.5 min + 3 min to write the
337 MB lvsdb, 6.0 GB peak. Phases: layers derived 498 s, devices 50 s, nets 844 s (KLayout's
hierarchical clustering 818 s), `blackbox_cells` steps 5 s, flatten 6 s, soft connections 13 s,
ERC 237 s (PATHCHK `GROUND && !POWER`: 1125 nets, 194 s), compare 1 s. The ics55io chip
(`demo_chip`, no option, the same deck and machine) spent 284 s on the layers and more than
21 min on the nets before it was stopped: what is left is the chip itself, not the black boxes.
Result there: 4237 of 4255 devices match; the 18 IO fillers `IO_FILL_IO_{NORTH,WEST}_<n>_27000`
are `_unconnected_` on POC / VDDD / VSSD in the flow's CDL while the abutted ring connects them,
so IOVDD / IOVSS / POC / VDD / VSS mismatch: a schematic (flow) problem, not a deck one. With
`blackbox_ignore_cells='P(FILL|CORNER).*'` (2026-12-22, same chip and inputs): **match**, 1590 s +
~190 s lvsdb, 6.0 GB peak; 32 pad devices compared (16 open pins on both sides, was 16 / 70),
223 filler / corner placements and instances not compared; 4032 devices and 2387 nets match
(942 more with a warning, the decap internal nets), 3 SOFTCHK conflicts logged (`$I9168 | VSS`,
not part of the verdict).

Not done: Calibre with `LVS BOX` / a DRC black box for comparison, the antenna deck with gates
connected to a black-box pin, `run_mode=flat` on the chip.

Memory: `release=0` (keep every computed layer to the end, the former behaviour, for comparisons),
`release_check=1` (check the static dependencies, see below), `mem_log=1` (resident memory and the
layers held after every rule), `trim=0` (no `malloc_trim` after the GC).

### Release of computed layers

Derived layers are computed on first use and cached (`SvScope`). The generator writes the static
dependencies next to every global layer (`$sv_G.define("X", [names]) { ... }`) and every rule
(`sv_rule(name, desc, [names])`): the names its code looks up (`s["X"]`, `$sv_G["X"]`,
`sv_lzn(s, "X")`), for a rule all of its `#IFDEF` branches, without its own layers (a local name that
is also a global one counts). Operations on the connectivity (`sv_nets`, `STAMP`, `NET AREA RATIO`,
`CONNECTED` checks) add `@CONN` (all CONNECT layers), a direct `sv_input` (`DRAWN`) `@INPUTS`.

`sv_run_rules` counts how many of the rules left in this process (after `select` / `unselect`,
`rules_file` of `jobs=N`, `densityRules`) look up each name. After each rule the global layers that
none of them can reach are dropped from the cache (`SvScope#release_unneeded`: the walk goes through
the layers that are not computed yet; a computed one needs nothing any more). With them go what the
runtime keeps for them: input layers, density window indexes, merged / broken connectivity layers (all
caches keyed by object id are pruned to live layers, a freed id can be reused), and after the last
rule with `@CONN` the connectivity (`clear_connections`). A layer that only one rule needs is
computed and freed around that rule. Nothing cached is `_destroy`ed (only the plain pairs a
CONNECTED check computes to see whether it needs the nets): a layer can be the value of several
names (`COPY`, aliases of one input); `GC.start` (when the time since the last GC is 10 x its cost)
frees what nothing refers to, local layers of the finished rule included, then `malloc_trim`.
Ruby does not see the size of the KLayout objects, so without the explicit GC they stay until a
later one.

Two quadratic copies in the runtime were the largest single transients: `sv_conn_region` (the
CONNECTED REGION merge, PO_S_14) and `sv_enc_ray` collected their result with `r += piece`, which
copies the whole region per piece, and the copies stayed until a GC (PO_S_14 on a 5000 cell
block: 2.2 GB peak, 0.6 GB in place). With `mem_log=1` such a rule shows as a jump of `peak`.

`sv_enc_ray` (ENC ... OPPOSITE against non-orthogonal layer2 edges) built the boxes of all layer1
edges and layer2 flat; on the small `demo_chip` (~1 M pad contacts) `CT_EN_4a_4b_4c` layer `Y`
(`ENC CT M1 < 0.04 OPPOSITE`) took the deep run from 2.6 to 7.3 GB (rule alone: 0.5 -> 5.5 GB,
268 s; OOM in an 8 GB LibreLane container). Since 2026-12-06 it works locally: nothing when layer2
has no non-orthogonal edge; else a set of merged layer1 polygons is grown from the ones within d of
those edges until the non-rectilinear box parts stop changing (a box part chained to such an edge
is always reached), layer2 clipped to their neighbourhood (`-rd sv_verbose_flag=1` logs polygons /
rounds / edges; after 50 rounds it falls back to the whole layer). Rule alone 89 s / 1.06 GB peak;
whole deck deep, `threads=4`: peak 7329 -> 3683 MB, 2357 -> 2151 s, report identical. Checked
identical to the former deck, deep and flat, on two random layouts of 45 degree / skewed M1 with
contacts, bars and contact chains in several cell orientations (`/opt/ext/claude-scratch/memfix/
encray/gen.py`, 3 growth rounds each), the micro tests, the regression. Deep reports can only be
compared after expanding every marker to its placements (`lyrdb_diff.py` compares per cell, and
the cell variants in a report depend on what earlier rules did).

Memory left on that chip (deep): the floor after `PO_S_14` is ~2.7 GB (its CONNECTED check builds
the connectivity of the whole chip, 470 s, kept to the last `@CONN` rule, plus ~200 cached global
layers, CT / CT_1 / CTI ~1 M shapes each); the largest transients on top are `CT_S_2` (+0.95 GB,
NOT CONNECTED space of CT) and `SAB_S_6` (+0.7 GB).

### Flat connectivity (2026-12-07)

Flat DRC of the filled small `demo_chip` ran out of 14 GB in its first net extraction (`PO_S_14`,
memory growing ~1.2 GB/min). Measured on that chip (`/opt/ext/claude-scratch/chipfull/nx`): a plain
flat netter of M1..T4M2 + CT + PO + SD takes 121 s / 1.2 GB; the deck's main CONNECT group (26 of the
62 CONNECT statements, with the via parts and the CT / CTi pair) 310 s / 4.4 GB; the deck's copy of the
front end (`CT_1`, `M1i_EMPTY5`, `PO_1` ..., another 1.33 M contacts, Calibre's separate node set) alone
3.1 GB (224 s); the ESD copy (`E*_EMPTY`) 1.3 GB (peak RSS, each with the `PO_S_14` inputs). All 62 in one netter did not finish in 14 GB. The CONNECT
statements form 34 independent layer groups; `sv_split_netters` gives each its own netter (flat only,
`-rd conn_split=0`: one netter as before), extracted when a rule first asks for its nets. Net ids
are prefixed with the group index (ids of different netters collide). An empty layer of a group
(the floating rest of a via layer whose vias all join) returns an empty result (its netlist has no top
circuit). Chip, full deck flat: 37 min, peak 5.3 GB, 0 markers.

Also in flat runs, polygons over 512 points (`-rd break_points`) of a connectivity layer are
registered as a broken copy (`sv_conn_layer`, not in place as in the antenna deck: the checks keep
the drawn polygons); `sv_layer_nets` ANDs the copy's nets with the drawn layer, which merges the pieces
per net again (`-rd conn_break=0`: off). On the chip that is ~100 polygons (pad ring guard rings,
fill blocks), it did not change the memory on its own (the netter split did). Checks: the 17 rules
with `@CONN` on the fuzz layout `fz_a1` (218 markers, 10 rules) identical to the former deck flat;
with `break_points=32` / `8` one NW1_S_2 marker moves a vertex by 1 dbu on a skew edge (the re-merged
pieces), same count; `drc_ics55io` / `drc_abut_9TSVT` flat identical (0 such markers).

A use after release (a missing dependency) computes the layer again and logs a warning;
`release_check=1` stops instead, and checks every global lookup against the dependencies of the
rule / layer making it.

`jobs=N` (as the IHP sg13g2 runner does with its rule tables): the parent reads no layout, splits the
selected rules into N groups (the density rules together, the others round-robin in deck order) and
runs each in its own KLayout process (`-rd rules_file=...`, the threads divided among them), then
merges the reports. Every process reads the layout and derives its own layers, so memory grows with
N. Identical to the single-process run (filled `demo_counter`, all 712 rules vs Calibre).

Chip-level runtime (WP5, filled `demo_chip`):
* Density windows: the merged layer goes into a box tree and each window only clips the polygons it
  overlaps; the window densities are cached per layer and window set (the `_min` / `_max` rules).
  The former `(layer & window).area` per window scanned the whole layer ~1000 times per rule: all
  density rules ~1 h -> ~15 min, results identical (the M3-M5 `_D_3` gradient differences to
  Calibre are older, see the known approximations).
* `MnDUM_S_7` / `T4M2DUM_S_7`: an exact rewrite of the rule text before parsing (`rewrite_svrf` in
  `svrf2klayout.py`). `X1 = EXT MnALL < 0.6 ...` measured every pair of neighbouring dummies (M1
  alone 443 s flat, M2 did not finish in 10 min); X3 is now taken from the pairs with a wide
  polygon and the later uses of X1 from the polygons within 2.2 um of X4_near / X4_far. Checked on
  a fill with ~10000 S_7 violations: Calibre with the original and with the rewritten rules and
  the KLayout deck give the same markers.

LVS (`klayout -b -r ics55.lvs -rd ...`): `input`, `schematic`, `report`, `target_netlist`,
`topcell`, `run_mode=deep|flat`, `hier=1` (keep hierarchy; default flattens like Calibre),
`no_compare=1`, `schematic_out=<file>` (reduced schematic as compared, for debugging).
Prints `INFO : Congratulations! Netlists match.` or `ERROR : Netlists don't match`.

* `tapless=true` — library regression of tap-less cells: compares hierarchically (each cell is its
  own circuit pair) and ties the well nets of every cell to `tapless_power` (VDD) /
  `tapless_ground` (VSS). Labelled nets of a cell become pins even if the parent leaves them open.
* `implicit_nets="VDD VSS CELL:LABEL"` — joins nets carrying the same label by name
  (KLayout `connect_implicit`, the counterpart of Calibre `VIRTUAL CONNECT NAME`), e.g. the supply
  rails of a standalone IO cell.
* `blackbox_cells="RE ..."` — black-box cells compared by their texted pins only (see "Black-box
  cells" above).
* `blackbox_ignore_cells="RE ..."` — black-box cells (also matched by `blackbox_cells`) left out of
  the comparison on both sides, their metal still in the nets (IO fillers / corners, see above).
* `sv_verbose_flag=1` — the time of every derived layer over 0.5 s and of every device extraction
  over 0.5 s. Without it the log has one line per phase (`SVRF LVS: phase <name>: <s> (total,
  rss, peak)`: layers derived, devices extracted, nets extracted, schematic read, the
  `blackbox_cells` steps, flattened, soft connections, ERC, reduced, aligned, compare). KLayout
  buffers its log when the output is no terminal: run it under `script -qefc "klayout ..."
  /dev/null` to follow it live.
* A top circuit that exists in one netlist only (the layout one is purged when it has no device,
  e.g. a layout of vendor IO cells only; or the schematic has no subcircuit of the top cell's name)
  fails the compare (`ERROR : the layout circuit TOP is empty ...` / `the schematic has no circuit
  ...`). Before 2026-12-21 `align` flattened the other top circuit away and the two empty
  netlists "matched".

## Regression suite

`icsprout55/libs.tech/klayout/tech/testing/run_regression.py` runs the installed decks on the
standard-cell and IO libraries and compares with `testing/golden/`. It needs `klayout` and its
python module; `./regress.sh [--tests a,b] [--update]` runs it inside the docker image.

## Antenna deck (`ics55_antenna.drc`)

The vendor antenna runset (`.ant`, 6 metals / 1 top metal / RDL 1.595 um) uses
`DRC INCREMENTAL CONNECT YES` and `NET AREA RATIO ... [expression] ACCUMULATE <layer>`.
The runtime (`sv_nar`, `sv_net_area`, `sv_stage`) implements it as Calibre does, settled by
running both tools on the test vehicle `tests/antenna/` (`mk_antenna_test.py` builds it,
`run_calibre.py` runs Calibre, `compare.py` compares with the KLayout report):

* every check sees only the CONNECT statements above it (the connectivity of its stage is
  set up with `clear_connections`; the deck therefore runs flat);
* the bracketed expression is evaluated per net on the areas (um2) / perimeters (um) of the
  listed layers; `!!AREA(X)` is 1 when the net has X. Nets without gate area are skipped;
* plain checks report the merged polygons of the first layer on the failing nets;
* `ACCUMULATE` works per gate (last layer): the value of a gate is the value of its net at
  this level plus its value in the `ACCUMULATE` layer (the raw ratios of the lower levels,
  `AC<n>`), so lower metal keeps counting, while the diode allowance of the expression is
  applied once; the failing gates are reported.
* the connectivity layers are broken into pieces of <= 512 points first (`sv_break_big`, flat
  runs; `-rd break_points=<n>`): an abutted IO pad ring merges its guard rings into one ACT /
  SD polygon of ~43000 points and ~10000 holes, and the net extraction against ~500000
  contacts did not finish in hours (5 s broken). Per-net areas do not change; perimeters
  (only PO and RDL are used) would, but those polygons stay far below the limit. The notched
  test vehicle gives identical markers with `break_points=32` and without breaking.

* the global `ACCUMULATE` layers (`AC1`, `AC1_18`, `AC1_V`, ... `AC5_18`) are computed together
  with the other ones of their stage (`sv_nar_stage_layer` written by the generator,
  `sv_nar_prefetch`; `-rd prefetch=0` switches it off): computed on first use, by rules of later
  stages, they sent the connectivity back (stage 9 -> 7 -> 9, 10 -> 7 -> 10 ...) and each switch
  extracted the nets of the whole chip again (2 - 7 min each on the small `demo_chip`, ~1.5 M
  contacts; e.g. `AR18_5_10_M2` 299 s -> 0 s). Only layers that a rule left to run needs (release
  bookkeeping) and whose own `ACCUMULATE` input is there are computed early. Same report on the
  test vehicle (`nar_check=1`, `release_check=1`, 14 layers computed early).
  With that alone every new stage still extracted the whole chip from scratch, 1 min (stage 4)
  growing to ~9 min (stage 18, M5): stage 19 of 22 after 60 min (peak 4.6 GB).
* fewer and smaller extractions (flat, pruned gate net path; 2026-12-06). On the small
  `demo_chip` the whole deck now takes 6.8 min (peak 3.6 GB; before: not finished in 60 min),
  each metal stage ~30 s instead of 4 - 9 min:
  * diode copies (`sv_stage`, `$sv_copy_of`; `-rd dio_alias=0` off): `M1_DIO` .. `RDL_DIO` are
    `NET AREA SD > 0`, i.e. every SD polygon, connected like SD. They were registered as layers
    of their own, up to 6 copies of SD (stage 18), each tested against all contacts again. A
    copy whose connections are a subset of those of its source in the same stage is on the same
    nets polygon by polygon: it is not registered, its nets are read from the source.
  * via stages without extraction (`sv_stage_extend`; `-rd stage_ext=0` off): `CONNECT CT1 PO`,
    `CONNECT VIA1 M1` ... `CONNECT RDV T4M2` only hang a new layer onto one layer of the stage
    before. Its polygons are assigned to the nets of the previous extraction by probing
    `V AND M`; the stage is extracted as usual when a V polygon would join two nets (or a net and
    a polygon the stage before left out) or V polygons touch at corners only. 7 of 15
    extractions saved; the gate nets and per net layer values are cached for all rules of a
    stage (`$sv_gn_cache`).
  * via arrays (`sv_via_reduce`; `-rd via_reduce=0` off): a via strictly inside (1 dbu) a polygon
    of `A AND B` (two of the layers it connects) touching none of its other layers connects
    exactly those two polygons; one per such polygon is kept for the connectivity (CT1
    1.56 M -> 80 k, VIA1..VIA4 ~1 / 50). The gate net path refuses a rule that needs the area of
    a reduced layer (falls back to the full connectivity, which has all polygons); in the deck
    the via areas are only used at the via stages, which are not extracted.
  Checks: test vehicle identical to Calibre, `nar_check=1` 0 differences (the via stages compared
  against a full extraction); per gate / per polygon ratio values of every rule identical to the
  former deck on two windows of `demo_chip` (250 x 250 um core / pad corner, 300 x 300 um pad
  side; 125 k / 15 k values, 0 / 4 markers), on its lower half (497 k values of the 28 rule blocks
  the former deck finished in 25 min; the new deck: 142 s) and on two stress variants of the
  vehicle (a VIA1 bar joining nets, corner touching VIA2: both fall back), same markers.
  LibreLane `KLayout.Antenna` on `demo_chip`: 5 min 27 s, 3 GiB, 0 errors.

All 23 rules that fire on the 15 cases of the test vehicle (poly area and perimeter, contacts,
M1-T4M2 with / without diode, cumulative M2, per gate accumulation, single and cumulative vias,
1.8 V gates, RV and RDL) report the same cases as Calibre; `demo_counter` and the H7CR
library have no findings in either tool. The regression (`testing/run_regression.py
--tests ant_vehicle,ant_stdcell_H7CR_M2`) checks the vehicle against the Calibre result.

### LEF antenna rules (`ant2lef.py`)

The same checks as LEF statements for OpenROAD (check_antennas / repair_antennas), per layer
and gate oxide (GATE -> OXIDE1, GATE18 -> OXIDE2): a check `> v` with the diode allowance
`a*A + b` becomes `ANTENNA[CUM]AREARATIO v` and `ANTENNA[CUM]DIFFAREARATIO PWL ((0 v+b) (100
v+b+100a))`; accumulated metal and via checks are the CUM forms, single via / CT / RV the plain
ones, the RDL perimeter check `ANTENNASIDEAREARATIO` with the runset's RDL thickness. POLY (a
masterslice layer) and the GATE1825 check of RV are left to the KLayout deck.

### LEF via array spacing (`cutspacing2lef.py`)

The DRC deck checks cuts in an array with a larger spacing than single cuts (`V1_S_2` ..
`V4_S_2`: 0.13 between vias closer than 0.14 to each other; `CT_S_1a`: 0.14 / 0.15). The
`SIZE BY a OVERUNDER` / `SIZE BY b UNDEROVER` / `INSIDE` / `EXT < s` form of these rules becomes
`SPACING s ADJACENTCUTS 3 WITHIN 2a` on the cut layer. Without it pdngen builds the PDN via
arrays with the single cut spacing 0.11 (it ignores the VIARULE GENERATE pitch), and every
array of 3 x 3 cuts or more fails `V*_S_2` (50 markers on `demo_counter`, 0 with the rule).
Recommended rules (`T4V2_S_2`) are not written.

## Verification status (against Calibre 2012.2)

DRC
* Critical shapes (`tests/results/drc_critical_report.md`): 346 rules have generated pass/fail tiles
  (recommended rules enabled). 255 show the clean pattern in Calibre (fail tile triggers, pass tile
  does not) and KLayout is identical; 91 more agree with Calibre on every tile; 0 disagree.
  All 368 rules that fire on that layout match Calibre.
* Real layouts (`tests/results/drc_real_layout_diffs.txt`): H7CR library 49 of 60 firing rules match,
  IO library 68 of 71. The others differ by a few markers (mostly 45-degree geometry). That file
  predates the runtime fixes of 2026-11-26 below; the current state is in the testing README.
* Known approximations: DENSITY windows (BACKUP/GRADIENT), `DRAWN ACUTE/OFFGRID` (not supported),
  projection enclosure against diagonal edges, WITH WIDTH on non-orthogonal shapes.
* Fixed 2026-12-05 (found by `tests/device_vectors.py`, mutated device PCells vs Calibre; each settled
  with a micro test in `tests/micro`, all 27 micro tests identical to Calibre):
  - The runtime fixes of 1042ed0 were not in the decks yet (regenerated now): two-layer `EXT` only
    between the edges of each layer outside the other one (`ext_inside.*`), `ENC` without layer2
    edges inside layer1 (`enc_inside.*`), `ENCLOSE` counting only polygons of b inside a
    (`enclose_cross.*`). They settle NW1_R_1, ACT_S_6 and SAB_S_5 on the device vectors.
  - `EXT polygons edges` (NP_S_2 / PP_S_2: `EXT SDN ((PACT NOT PTAP) NOT TOUCH EDGE SDN)`): only the
    edges of the edge layer outside the polygons are measured (as for two polygon layers); a P+ AA
    edge inside NP gave a corner pair to the inner corner of an NP ring (`ext_edges.*`).
  - `OUTSIDE EDGE`: edge parts on the boundary of the other layer are neither inside nor outside in
    Calibre, so `NOT OUTSIDE EDGE` keeps them (CT_S_6: the NP / PP butting edge lying on the AA edge
    was dropped; `outside_edge.*`). Used by CT_S_6, DNW_EN_1, NVT1_S_4.
  - `INT polygons edges` corner pairs (PP_O_1, `INT SDP (AA NOT TOUCH EDGE SDP)`, 26 variants:
    AA tiles inside a PP ring near its inner corners): Calibre reports a pair of parallel,
    non-projecting edges only if the edge-layer edge continuing the measured edge at its measured
    corner ends strictly inside the pair's quadrilateral (else it cuts across the measurement).
    Empirical rule, fitted and then checked on square sweeps at 0.10 / 0.12 / 0.15 and mirrored
    (`int_corner.*`, `int_corner_grid.*`: every window equal) and the 26 vectors; non-parallel pairs
    and pairs without such a continuing edge are left as KLayout computes them.
  - Two-layer `EXT` (ACT_S_1a = `EXT AA AA_TG`, both holding the same comb shaped AA): pairs whose
    shortest connection runs through polygon interior are dropped, as already for one layer
    (`ext2_interior.*`). Owner polygons of the two edges disjoint: dropped if it runs through
    either (comb guard ring of vector v0705); overlapping: only if it runs through their common
    part, a connection from a concave b corner through b alone to an a edge is measured
    (M7DUM_S_12 fuzz window 1828, `ext2_overlap.*`). Empirical, fitted on these cases.
  - LVS `WITH TEXT` without a text layer (`MOMLVS1 WITH TEXT "mom_wips"`, 170 uses): Calibre takes
    every text object of the layout (any layer and text type, mapped or not, any hierarchy level;
    `with_text.*`); it became `sv_text([])` (MOMLVS1 323/12 has no TEXTTYPE map), so the shielded
    `mom_3t` was never found. Now `sv_text_all`.
  - LVS: a device is formed only where every well (cover) pin layer reaches the seed (unshielded
    `mom_3t` was extracted twice, as the `mom_nw(B)` and the `mom_pw(B)` alternative).
  - LVS port names (`LVS CHECK PORT NAMES`): the `same_nets!(top, name, name)` calls used one
    circuit pattern for both netlists and matched no schematic circuit (the SPICE reader
    upper-cases), so top level port names were never enforced: a single BJT with swapped C / B or
    a varactor with swapped PLUS / MINUS matched. Now per-netlist circuit names, case-insensitive.
    Pins of a generic device on the same layer are interchangeable (mom_2t / mom_3t PLUS / MINUS,
    both on `mom_terminal*`; Calibre matches them swapped). The traced `shielding` of mom_3t is
    compared (0 / 1 / 2 swapped in the CDL fail, as in Calibre).
  - Result: device vectors 135 agree, 3 count-only (CT_EN_2a, CT_EN_3a_3b_3c: Calibre writes the
    OUTSIDE ALSO / RECTANGLE ENC regions in pieces; HRP_O_1: Calibre splits the negative edge output
    at vertices of the other layer; same variants and places, not reproduced), 0 differ (before 128 /
    5 / 6). `pcells_test.py --negative` on BJTs, varactors, MOMs, resistors: 0 of 58 variants differ
    from Calibre (before 3 known + the mom_3t shield cases). Targeted `fuzz_drc.py` on the 256
    rules using the changed operations (8 windows each, seed 11, 2048 windows, same Calibre run):
    differing windows 89 -> 83, rules with a differing window 56 -> 55 (DNW_EN_1 6 -> 0), no rule
    worse. `testing/run_regression.py`: all testcases equal to their goldens except `drc_io`
    MET1_D_3 2 -> 3, which the HEAD deck (before these fixes) gives as well (density gradient; the
    golden predates the deck changes since 59e4a19; not checked against Calibre, golden left as is).
* Fixed 2026-12-04 (found in `testing/results/status_2026-12-04.md`):
  - `SIZE` semantics, settled with Calibre experiments: obtuse corners mitred, 90 degree corners
    square, acute corners mitred up to 2.613 d (1 / sin 22.5) and cut there; `BEVEL n` turns only
    convex 90 degree corners into n chords on the circle of radius d; `INSIDE OF / OUTSIDE OF ... STEP s`
    = floor(d / s) steps of s plus one step of the rest, each sized (bevelled) and clipped. `sv_size`
    ignored BEVEL and stepped `d / ceil(d / s)`; it now uses a raw offset with Calibre's corners for
    BEVEL (`sv_calibre_sized`) and KLayout sizing mode 3 otherwise (mode 2 cut 45 degree acute
    corners, which Calibre keeps up to the limit). LU_S_2_PTAP: luclip 832 -> 872 (Calibre 872),
    9TSVT container 10734 -> 10774 (Calibre 10774), every marker paired; LU_S_2_NTAP equal too.
  - Negative edge-directed output `INT (layer) ...` (only HRP_O_1 uses it): the edges of `layer`
    that are NOT part of a violating pair; it was taken as plain grouping (`[layer]`). HRP_O_1 on
    `re_hrpo_2t` (PP over SAB overlap 0.29 / 0.30 / 0.31 / 0.40, rule: exactly 0.30) flagged 0.30
    and missed 0.31: now identical to Calibre (6 / 6, before 6 / 10). `(NAME)` is parsed as
    `negbracket`, `sv_check(..., :negout)` = source edges minus the check's edges
    (`tests/micro/negedge.*`, `hrp_o_1.*`; Calibre rejects REGION with it and `(expression)`).
  - `ENC edges polygons` (NP_EN_1 / NP_EN_2: `X = AA NOT COIN EDGE ...; ENC X SDN`): only the edge
    parts inside layer2 or on its boundary are measured, as for polygons; an AA edge outside NP
    that ends on the NP boundary gave a corner pair (fuzz window 1542, `tests/micro/enc_edges.*`).
  - Deep mode `SIZE ... INSIDE OF ... BEVEL`: the constraint layer was used as the unmerged,
    flattened deep pieces, which changed the bevelled growth along the cut lines (PW_MINUS_PTAP_0
    4 um2 off, after 30 um 685 um2): LU_S_2_PTAP deep 10733 vs Calibre 10774. Both layers are now
    plain flat merged regions (`sv_plain`). Deep mode edge outputs are merged (`-rd edge_merge=0`
    off): an edge marker crossing a cell boundary was written in pieces (LU_S_2_NTAP 12611 vs 12532,
    every extra one a split). 9TSVT container: deep = flat = Calibre per marker (12532 / 10774),
    checked with `flat_markers.py` (expands deep markers to the top cell, pairs by box).
  - LVS `SCONNECT` (deck default `SOFT_CHECK TRUE`) is a soft connect now: KLayout soft connections
    with diodes, resolved after extraction (`sv_resolve_soft`, flat top circuit): the lower net joins
    the upper net; a lower net soft-connected to more than one upper net is a Calibre SOFTCHK
    conflict, logged, the upper nets stay separate. A separated texted net without devices is a
    port in Calibre (port count differs, INCORRECT) but KLayout would purge it: it gets a marker
    device `SOFTCHK_SEPARATE_NET` and the compare fails. ics55io standalone: IOPadIn, IOPadIOVdd,
    IOPadVdd, IOPadVss INCORRECT as in Calibre, the other cells unchanged; 9TSVT library, demo_counter
    and adpll still match. `-rd soft_connect=hard` restores the old hard connect.
  - `EXT a b ... INSIDE ALSO` (TG_S_6): was parsed and ignored. Calibre reports every edge of
    (a AND b) as a zero distance pair, REGION output as 4 dbu strips inside the overlap
    (`tests/micro/inside_also.*`, identical now).
  - Two-layer `INT a b` (all `*_O_*` overlap rules and many more): Calibre measures only the edges of
    each layer that lie inside the other one. KLayout's overlap check also took an edge of b outside a
    when a shares an edge with b (an AA box inside NP touching its edge: NP_O_1 / DG_O_2 / TG_O_*
    false markers; also euclidean corner extensions beyond the overlap). Now
    `sv_ein(a.edges, b).overlap(sv_ein(b.edges, a))`; for polygons against an edge layer
    (PP_O_1, `AA NOT TOUCH EDGE SDP`) the edges inside the polygons (`tests/micro/int_inside.*`,
    `int_edges.*`).
  - `INT a b ... ABUT<90` (abut range including 0, not `ABUT>0<90`): Calibre reports polygons that abut
    from outside (coincident edges, interiors on opposite sides) as overlap 0, REGION as a 4 dbu
    strip centred on the edge; KLayout did not (`tests/micro/int_abut.*`). EXT already agreed.
  - Boolean with an empty operand: KLayout returns the other operand unmerged, Calibre merged
    (PODUM_W_1, M*DUM_W_1: overlapping dummy shapes reported one by one, 249 vs 398 markers).
* Differential fuzz test against Calibre (`fuzz_drc.py`, 2026-12-04): per rule, random windows from
  the rule's input layers (the drawn layers its derived layers come from) with sizes / gaps /
  enclosures around the rule values (value - 5 nm, value, + 5 nm, 2x, 3x), implant / well context and
  15 % 45 degree shapes; one GDS, both tools run the whole deck (Calibre ~10 min, KLayout flat
  `jobs=4` ~2 h 50 min for 5680 windows), every window compared per rule (marker count and pairing).
  `--show RULE:WINDOW` prints one window. Run of 8 windows x 710 rules (seed 11): 454 rules fire,
  Calibre fires 451. Before the fixes above 144 rules differed in at least one window, after the
  INT-inside / INSIDE ALSO / merge fixes 135 (the INT ABUT fix was settled on micro tests only).
  Classification of the rest:
  - marker count only, same windows and places (most of them): Calibre splits or doubles a region
    where KLayout writes one (RECTANGLE ENC of non-rectangular vias: V*_EN_*, T4V2_EN_*, CB_EN_*,
    CT_EN_*; ENC OUTSIDE ALSO pieces; regions joined at 45 degree joints, NW1_S_1 / TG_S_6), or
    the reverse. No effect on pass / fail.
  - one tool only, in pathological windows (5 nm touches, 45 degree spikes and notches, slots with
    chamfers): Calibre only: CT_EN_3a_3b_3c 2, DG_S_4 2, TG_EX_1 2, TG_EX_3 2, TG_S_4 2, V4_S_3 2,
    NW1_S_1 4 (region of a corner pair across a 45 degree spike of LVNW0, then `NOT NWRES`),
    MET1_S_2, NWresAA_S_4, PO_W_2a, RV_EN_3_4, SRCK_11b, V4_S_1 (1 window each); KLayout only:
    M2..M5_S_4 (45 degree slot edges, 1 - 3 each), ACT_D_2 4, DGR_3 / skew_edge_check 2, and
    1 - 2 windows of a few *DUM_S_* / SAB_* / TG_* rules. Not investigated further (diminishing
    returns: none occurs in the library, IO or demo layouts, where both tools agree marker by marker).
  - Per rule table: `tests/results/fuzz_rules.txt` (agree 319, count-only 88, differs 47, not fired
    258 with the deck of 2026-12-04; after the close-out of 2026-12-06, the 135 differs / count-only
    rules re-run: agree 402, count-only 40, differs 9, not fired 261; seeds 12 / 13 on the 135
    rules: differs 8 / 2). Of the 258 not fired, 103 are covered by the critical-shape tiles above; 155 rules are
    verified by neither (special context: SRAM, ESD, BJT / MOM / varactor markers, recommended rules
    off, density windows that need larger layouts, rule combinations the random windows did not hit).
  - Follow-up 2026-12-04 (evening): the one-tool windows of the 47 `differs` rules
    (`/opt/ext/claude-mom/fzcls.py`): 45 rules, about 70 windows, nearly all with 45 degree
    shapes, 5 nm touches or slots; two orthogonal ones were looked at: NP_EN_1 window 1542 was a deck
    bug (ENC of an edge layer, fixed, `tests/micro/enc_edges.*`), PP_O_1 window 1602 (AA abutting PP
    at a corner) is from the deck before the INT-inside fix and still to be re-run. The fuzz was not
    re-run with the fixed deck (host memory). Of the 157 unverified rules, 10 fire and match on real
    layouts (density on the chip, CHIPEDGE_EN_1 on adpll, LU_S_2_NTAP on the libraries) and the
    SRCK_* fire on the seal ring test die; a targeted fuzz (`fzu`, 24 windows x 154 rules, seed 23)
    makes 23 of them fire in Calibre (KLayout side not run yet). The rest need contexts the generator
    does not build (SRAM / ESD / BJT / MOM / varactor markers, recommended switches, M6+ stack options,
    pad / RDL, density windows of chip size).
* Difference close-out of 2026-12-06 (`svrf_runtime.rb`). The differing windows of the
  `differs` / `count-only` rules were minimised by shape removal (110 windows). Each fix is settled
  against Calibre on a micro test:
  - `DRAWN SKEW`: raw drawn shapes, not merged; edges that are neither orthogonal nor exactly 45
    degrees (`drawn_skew`).
  - OPPOSITE metric between an axis-parallel edge and a 45 degree edge: projection onto the axis
    edge, and the 45 degree edge clipped to the distance (`sv_opp_axis`, `opp_axis`).
  - Region output of zero-distance pairs: the triangle for touching non-parallel pairs, a strip on
    the common part for coincident edges (`sv_ep_region`).
  - `ABUT` with a lower bound: zero-distance pairs come back only if the range includes 0
    (`abut_lo`).
  - `CORNER TO EDGE` (M2..M5_S_4): only pairs whose closest point is an end point of the layer-1
    edge and lies inside the layer-2 edge (`sv_corner_to_edge`, `corner_to_edge`).
  - ENC: coincident edge parts give only zero-distance pairs; collinear end-to-end touches are no
    pair (NP_EN_2, M*DUM_S_9, `sv_drop_colli_touch`, `enc_coin`).
  - EXT / INT `SINGULAR`: pairs at points shared by two polygons (SAB_S_1, SAB_W_1, M3DUM_S_15;
    `sv_ext_singular`, `sv_int_singular`, `singular`).
  - Flat output of edge results is merged, as in deep mode.

  Fuzz on the 135 rules: seed 11 agree 83 / count-only 40 / differs 9 (HEAD deck: 25 / 86 / 23, no
  rule got worse), seed 12 100 / 13 / 8, seed 13 100 / 20 / 2. Regression goldens unchanged
  (drc_stdcell_9TSVT, ant_vehicle, lvs_stdcell_9TSVT, lvs_ics55io).
  28 minimised windows still differ. They are kept as `tests/patterns/patterns.gds`, one cell per
  rule, with a Makefile and a table of causes (`tests/patterns/README.md`). Most are region
  splitting / merging (count-only) or crossing triangles of via enclosures. The rest are one-tool
  results on 45 degree geometry with 5 nm features. T4M2_S_1 / T4M2_W_1 are Calibre's rounding of
  off-grid intersections and cannot be fixed.
* Seal ring (`ics55_sealring.py`, 300 x 300 um test die): identical to Calibre on all 712 rules,
  SRCK_* included (a 2.1 um outer ring is caught by SRCK_4 / SRCK_5 in both tools). Again after the
  generator changes of 2026-12-06 (bend at 67.70, square AA / PP / SRINGBLK corners, SRINGBLK to
  d = 20, frame, corner plate), with and without the plate: 712 identical, no SRCK / CHIPEDGE marker,
  the 3 KLayout-only rules 0. `demo_chip` with the new ring and fill: the 50 chip-level rules 0
  markers with `chip_level=auto` (Calibre identical on its 47); Calibre full deck unchanged per rule
  against the old ring.
* Small `demo_chip` (0.9 mm, `runs/ics55io` final GDS with ring and fill, 2026-12-06): Calibre full
  deck flat (`IO 1825`, `CHIPEDGE_CHECK YES`, density on; 713 checks, 32 s, LVHEAP 79 MB) gives 25
  markers, all density: ACT_D_1_max 6, ACT_D_1_min 2, ACT_D_3 1, PO_D_1_min 1, PO_D_2_min 1,
  MET1_D_1_max 4, MET1_D_3 1, M2_D_1_min 4, M2_D_3 1, M3_D_3 1, M4_D_3 1, M5_D_3 1, T4M2_D_3 1.
  The flow's KLayout.Density (flat, `select _D_.`) has the same 25 with identical boxes; KLayout
  DRC deep (`densityRules False`, `chip_level auto`) 0 markers = Calibre's 0 outside the density
  rules (SRCK_* / CHIPEDGE_* included). KLayout flat did not fit in 14 GB: OOM (exit 137) after
  832 s in the net extraction of the DRC connectivity (1.56 M contacts), 156 rules done. Since
  2026-12-07 (one netter per connectivity group, see "Flat connectivity" above) flat fits: the
  chip with the rebuilt ics55io (ESD arrays, 1.33 M contacts) runs all rules flat in 37 min, peak
  5.3 GB, 0 markers (`chip_level auto`, `densityRules False`), the same as deep (35.6 min, 3.5 GB in
  the flow) and as Calibre's 0 outside the density rules.
* Runtime fixes of 2026-11-17, each settled with Calibre on `tests/micro`:
  - `INTERACT` / `TOUCH` (no count): a contact in a single point (corner to corner, vertex on an
    edge) is no interaction in Calibre (`exp_pttouch`; NP_EN_3 was missed on XNOR2X0P5H7R, whose
    poly meets a PP notch corner and was taken for a poly crossing NP / PP).
  - `HOLES ... INNER`: holes that contain no other hole (`exp_holes`; was all holes, so SRCK_6 took
    the outer seal ring for the inner one). The micro comparison matches markers by overlapping
    boxes and had hidden this: nested rings overlap.
  - `ANGLED` constraint of dimensional checks (was ignored; SRCK_4 / 5 / 8 / 10 measured the joints of
    straight and 45 degree edges).
  - `WITH EDGE`: coincident edge parts extended 1 dbu into the polygon instead of the edge centres,
    whose quarter points on 45 degree edges rounded off the polygon (`exp_srck3`).

* Runtime fixes of 2026-11-26, settled with Calibre micro tests (`~/claude-fill/verify_efc7dfd/{ctfix,disc}`)
  and checked per flagged shape / covered area on the H7CR_M2 and IO wrappers:
  - `CONNECT l0 l1 .. ln BY v`: a via joins l0 and lk only where it overlaps both and then carries
    their net; a via on one layer only (or on lk and lm without l0) is a net of its own (CT_S_2,
    V1_S_3: contacts on M1 or poly only were taken as connected). The via layer is split into its
    joining parts and the floating rest, which take its place in the connectivity.
  - CONNECTED / NOT CONNECTED REGION: the edge pair polygons between the same two polygons are
    merged (one Calibre polygon per corner pair, CT_S_2 231 -> 155 vs Calibre 158).
  - ENC: pairs with a layer2 edge shielded by other layer2 edges (the next thin polygon behind a
    coincident edge, the far side of a slot) are dropped, a skewed pair at a jog is kept
    (RV_EN_1_2 / RV_EN_3_4 on the IO filler cells; NP_EN_3 / PP_EN_3).
  - ENC ... OPPOSITE against a non-orthogonal layer2 edge: measured along the normal of the layer1
    edge (CT_EN_4a_4b_4c missed contacts at 45 degree M1).
  - RECTANGLE ENC: a GOOD value without OPPOSITE is measured euclidean (corners count), with OPPOSITE
    in projection; a layer2 edge that only touches the rectangle in a point is no enclosure of 0
    (V1_EN_2a_2b_2c missed 7 vias at M1 notches).
  - DENSITY GRADIENT: neighbours are the next window of the same row / column only (not diagonal,
    not an overlapping BACKUP window); density output windows are merged like Calibre's.
  - Two-layer corner edge output (`INT a [b] < d ABUT==90 INTERSECTING ONLY`): only the piece of
    length d at the own corner (MET1_S_5 false markers). EXT single layer: corner pairs through
    the interior of the polygon are dropped (PO_S_1). REGION output keeps point-touching regions
    apart (PO_S_2).
  - Follow-up: the CONNECTED REGION merge also joins pieces that only share an edge, not a single
    point (PO_S_14 / PO_S_15 lost part of a real violation, also before these fixes); EXT edge
    output drops pairs whose shortest connection crosses the first edge's own polygon (MET1_S_4
    false markers).

LVS
* Per-cell runs (tap + cell + tap) of all 784 H7CR cells: same verdict as Calibre on 777
  (`tests/results/lvs_h7cr_percell.txt`); the 7 others are empty filler cells (Calibre: "nothing in layout").
* 12 IO cells: same verdict on all; total extracted MOS width per model identical to Calibre.
* Fault injection (short, swapped supplies, swapped pins, missing cell, wrong width, wrong cell):
  rejected by both tools.
* Device properties (2026-12-04): the Calibre property programs (`DMACRO ... [PROPERTY ...]`, also
  the anonymous `[ ... ]` blocks after a DEVICE line) are translated into Ruby (`svrf_props.py` ->
  `sv_prop_macro`, run per device by `SvDeviceExtractor` with the seed, pin and auxiliary layers;
  AREA, PERIMETER, PERIM_CO, COUNT, SQRT, ABS, MIN, MAX, IF / ELSE, `#IFDEF`; values in SI like
  Calibre). `TRACE PROPERTY` decides what is compared, with Calibre's tolerances (percent,
  `mos_err` / `res_err` / `dio_err` / `bjt_err` / `mom_err` = 0.1; 0 = exact); every untraced
  parameter is ignored (`sv_apply_traces`). `LVS DEVICE TYPE RESISTOR re_*` makes the resistors
  built-in (R = L / W, W / L traced); a device without a DEVICE TYPE (mom_2t, var*) is a generic
  device: pins in order, no parallel / series reduction (the MOM / VAR REDUCE statements of the
  runset are commented out). Traced in the runset: MOS W, L; diodes A, P; BJT A (= KLayout AE);
  re_* W, L; mom_2t LF (0.1 %), NF, BM, TM (exact); mom_3t also shielding; var LR, WR (0.1 %), NF.
  The CDL reader takes D `AREA` / `PJ`, Q `AREA`, the X-element parameters of generic devices and
  M / MR as multipliers (REPLICATE DEVICES). Before, only MOS W / L were compared: MOM / diode
  values were not checked at all (mom_2t matched on topology only; a diode with 5x the area
  matched).
  - MOM (`MOM_PRO_2T`): NF = COUNT(fingers), LF = AREA(fingers) / NF / 1e-7 + 1e-7, TM / BM from the
    metal range. KLayout extracts lf = 4u nf = 10 tm = 2 bm = 1 on the 12 um PCell like Calibre.
    The MOMLVS1 text (layer 323 datatype 12 -> 2233) is not needed for the full-stack PCells
    (recognised through the `mom*reg2` path in both tools).
  - PCell harness (`hacking/klayout_pcells/pcells_test.py --negative`, 182 positive cases incl.
    2 random per device, 172 negative variants): every positive matches in KLayout (Calibre LVS
    CORRECT on the 110 named cases, 0 Calibre DRC findings); the negatives (W / L / A / P / LF
    +5 % and +0.2 % fail, +0.05 % matches, NF - 1, BM, TM, MR = 2 fail, resistor / MOM pins
    swapped match) give the same verdict in KLayout and Calibre in 172 of 172.
  - Not exercised: BJT and varactor (no PCells; their programs are translated, BJT_PRO / VAR_PRO
    use only implemented functions), mom_3t, SRAM. `MOS_PRO` / `SRAM_PRO` also compute AD / AS /
    PD / PS / NRD / NRS / SA / SB / SC* with DFM functions. ENCLOSURE_VECTOR and PERIMETER_INSIDE
    are not implemented (DFM_VEC_VAL, UNIT_LENGTH and TVF_NUM_FUN are since 2026-12-06, see
    "WPE / LOD"). Where a function is missing, the program stops there and
    W / L come from the fallback (gate area / half the source-drain contact length). None of those
    is traced, so the comparison is unaffected.
* Parse errors of the LVS runset: 181 (counted per line since 2026-12-05: the error recovery used
  to skip the line after an error as well, which swallowed 67 lines of the DFM block and the
  `#ENDIF` after the HCELL lines, so that the whole ERC section ended up inside `#IFDEF IO TGOX_33`).
  None affects the extraction, the comparison or the ERC:
  - 174: the `TVF FUNCTION device_function` block and the DFM WPE / LOD property layers after it
    (`DFM SPACE`, `VPROPERTY`, `NETPROPERTY`, `RANGE_XXY` ..., up to `#ENDCRYPT`), only used by
    MOS_PRO for SA / SB / SC*, not traced; the final DFM PROPERTY layers are replaced by
    `sv_enc_meas` (see "WPE / LOD" below).
  - 1: the `#ENCRYPT` marker; 5: `HCELL var* var*` (cell correspondence for hierarchical Calibre
    LVS; the deck compares flat like Calibre's default).
  - 1: `Diff_r = (INT ... PARALLEL OPPOSITE REGION ...)` (NRD / NRS helper): the result
    `Diff_r_PO` is not used anywhere in the runset.
* ERC (translated 2026-12-05). `LVS EXECUTE ERC YES` (`ERC_CHECK TRUE`, the default) runs the
  ERC after the extraction, in the flat compare (not with `hier=1` / `tapless=true`: logged and
  skipped). Results go to their own report and never change the netlist or the LVS verdict:
  `-rd erc_report=<file>.lyrdb` (default `<report without extension>.erc.lyrdb`), the log
  (`SVRF ERC <check>: n results`) and `-rd erc_summary=<file>` (check TAB count). `-rd erc=0` or
  `-rd ERC_CHECK=FALSE` turns it off; the runset switches `GATE_FLOATING_CHECK`,
  `NWELL_FLOATING_CHECK`, `NWELL_NOT_TO_POWER_CHECK`, `PWELL_NOT_TO_GROUND_CHECK`, `DFM_ERC_CHECK`
  work as `-rd` options like every `#DEFINE`. Supply names: `-rd lvs_power_name="?VDD? ?POWER?"`,
  `lvs_ground_name`, `lvs_hv_power_name` (Calibre name syntax, `?` = any string, blank
  separated; default the runset's `LVS POWER NAME` / `LVS GROUND NAME` / `VARIABLE
  LVS_HV_POWER_NAME`). Only the checks named by `ERC SELECT CHECK` run, like Calibre.
  - Translated: the 3 `ERC PATHCHK` statements (one item per net, like Calibre's
    `svdb/<top>.pathchk.erc`), every ERC rule check of the section (`erc_pathcheck_bad`, tap /
    well / MOS to supply, the hvt and HV variants, `erc_gate_floating`, `erc_nWell_floating`,
    `erc_DNW_floating`, `erc_ipwell_floating`, `erc_DNWolSEPGND`, `erc_padmw` ...) through the
    normal rule generator plus two operations: `NET <layer> names` / `<layer> NOT NET names`
    (`sv_net_sel`, the layer's polygons on the nets with those names) and `PATHCHK cond
    [NOFLOAT] [layer]` (`sv_pathchk`).
  - Semantics, settled on the vehicle `tests/erc` against Calibre: a net is named by the labels
    of the top cell only (TEXT DEPTH PRIMARY); with several labels the name is a power name, else a
    ground name, else the smallest (case-sensitive: labels `cathode` + `iovdd` give `cathode`).
    PATHCHK's POWER / GROUND classes match that name case-sensitive (`vdd15` is no POWER net),
    `NET ... LVS_POWER_NAME` matches it case-insensitive. LABELED = labeled, neither power nor
    ground. A PATHCHK whose condition names a class without nets is aborted (Calibre: "Invalid
    PATHCHK request ..."): no result, also not inside a rule. Paths conduct through MOS
    source-drain and resistors (also 3-terminal ones, not their body), not through gates, bulk,
    diodes, MOM, BJTs; power / ground paths stop at the other supply nets, labeled nets are never
    reported, NOFLOAT drops nets without any device pin (parasitic well diodes count). The
    output is the net's polygons on all connectivity layers, without the terminal shapes the
    device extraction adds (property TERMINAL_ID). The LVS FILTERs now run after the ERC
    (parasitic diodes count for NOFLOAT); the soft-connection check ignores filtered devices, so
    the LVS netlist is unchanged.
  - Verification (`tests/erc/run_erc_compare.py`: per cell and check the result count, or net
    count for PATHCHK statements, and the XOR of the merged result polygons; Calibre's results in
    cell space are expanded to every placement, polygons Calibre cuts at cell boundaries count by
    their merged geometry):
    - the 43 cases of `mk_erc_test.py` (each its own top cell) and the hierarchical `ERCH`, all
      switches on and the defaults: identical on every check;
    - 9TSVT cells, 12 plain and 7 broken (supply label removed / renamed / swapped, no labels,
      well pins on the wrong supply, input labels removed, lower-case labels): identical;
    - `demo_counter` (`runs/debug_ics`, 9TSVT): identical (848 nets in the FILLCAP decaps on
      one supply only, for both PATHCHK supply statements; ERC 4.7 s);
    - ics55io pads as delivered: 11 of 15 identical; flattened (all labels at top): 13 of 15.
      The others (IOPadIn / IOPadVss / IOPadVdd / IOPadIOVdd, the pads whose LVS also fails in
      both tools) carry the label `iovss` on two separate nets: Calibre gives the name to one of
      them ("Same name on different nets"; which one is not determined from the data) and
      the other's pTap fires `erc_pWell_not_to_ground` / `erc_ptap_outside_dnw_non_ground`;
      KLayout names both (no result; `erc_nsdp2ptap` 1 where Calibre has 0).
    - Also different: the flat test top `ERC` with all cases on one shared substrate: Calibre
      stamps the substrate from another of the conflicting nets than `sv_resolve_soft`, so the
      substrate related PATHCHK / `erc_pathcheck_bad` results differ (each case alone is
      identical).
    - `SINGULAR` of the `erc_padmw` width checks is ignored (as in the DRC deck; the padmw case
      is identical).
  - With the flat run mode (`hier=0`, `flat=1`) KLayout reads subcell labels as top labels;
    the ERC names nets from the top circuit's net names before flattening.
* WPE / LOD (2026-12-06): with `-rd RC_EXTRACT=TRUE`, the runset's extraction switch, the MOS
  devices carry SA / SB (length of diffusion) and SCA / SCB / SCC (well proximity) as Calibre
  computes them. These are the properties of DMACRO MOS_PRO. In the default LVS mode the runset
  uses MOS_LVS, which computes W / L only, and neither tool computes these properties.
  They are annotations only. They are not traced, so they never affect the LVS verdict. They
  appear in the lvsdb and in `target_netlist`. With RC_EXTRACT, `target_netlist` is the device
  level netlist before parallel / split-gate reduction, like Calibre's `-spice` netlist.
  How it works:
  - The runset's `device::enclosure_measurements` (TVF) expands into `COINCIDENT EDGE` /
    `DFM SPACE ... BY ENC` / `DFM PROPERTY ... RANGE_XXY` / `VPROPERTY` statements.
    `svrf2klayout_lvs.py enc_measurements` recognises the 13 expansions (`lod_PROP`,
    `[n|p|dnwn]gate_wpe_{core,io1,io2}`, `ngate_wpe_nt_*`) and replaces each with
    `sv_enc_meas(name, base, measurement, sd, max_per, max_par)`.
  - `sv_enc_meas` computes, for every gate polygon, the vectors PER_1 / PER_2 and PAR_1 / PAR_2.
    PER_1 / PER_2 are the gate edges on S/D. PAR_1 / PAR_2 are the gate ends. Each vector is
    piecewise along the edge: the projection distance to the nearest enclosing edge of the
    measurement layer, or the maximum where that edge is farther. The vectors have the same form
    as Calibre's DFM RDB (`PER_1 <0 0.175> <1 0>`), checked on the test cells. The edges are
    ordered by their lower-left point.
  - The property program then calls `DFM_VEC_VAL` and `TVF_NUM_FUN`. `TVF_NUM_FUN` is a line by line
    Ruby port (`SvWpe`) of the plain text Tcl functions `calc_lod_sasb` and
    `calc_sca/scb/scc_dfm`.
  - The device extractor sees normalised geometry: identical clusters are extracted once,
    placement independent. The properties are therefore computed after the extraction
    (`sv_wpe_annotate`). Each device's gate comes from `shapes_of_terminal` in top cell
    coordinates. The gate selects the DEVICE statement and the vectors. The program runs again,
    with the extracted W / L standing in.
  - This needs the flat run mode: RC_EXTRACT makes it the default unless `run_mode` is given.
    With `run_mode=deep` or a hierarchical compare (`hier=1` / `tapless`) the properties are not
    computed, and a log line says so.
  - Verified against Calibre (`tests/wpe/wpe_test.py`): the expanded runset with
    `#DEFINE RC_EXTRACT TRUE` and `-spice`. On 14 devices in 8 cells all five values agree to 6
    digits. The cells cover single and multi finger devices, NMOS / PMOS, a turned gate,
    two-segment LOD, a stepped well, a well at the gate end, and one cell placed twice in
    different surroundings.
  - SA / SB can come out swapped versus Calibre on turned / mirrored placements (U4). Calibre
    orders the sides in the orientation of the cell, KLayout in top cell coordinates. The model
    treats SA and SB symmetrically, but the test compares them as an unordered pair.
  - Limits: only axis-parallel gate edges (otherwise the properties stay undefined). A gate edge
    that coincides with the enclosing edge (enclosure 0) gets the maximum instead of 0; for SCA
    Calibre would divide by zero there. The `*_multi` functions are unused by the runset and not
    ported. AS / AD / PS / PD of MOS_PRO (`perimeter_inside`, `ENCLOSURE_VECTOR`) stay
    unimplemented, so they are written as 0.

## Notes on the demo data

* `demo_counter` was streamed with the MET1-pin cell GDS, but P&R used `*_ecos.lef` (pins on MET2):
  the signal pins are open in `counter.gds`. The matching cells are in `ics55_LLSC_H7CR_M2.gds`
  (`swapcells.py` re-streams a design with them).
* The counter has no tap cells, so its wells float; both Calibre and KLayout LVS report that.
