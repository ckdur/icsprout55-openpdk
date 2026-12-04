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

python3 svrf2klayout.py     ICsprout_CalDRC_expanded.svrf ../../icsprout55/libs.tech/klayout/tech/ics55.drc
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
    258). Of the 258 not fired, 103 are covered by the critical-shape tiles above; 155 rules are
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
* Seal ring (`ics55_sealring.py`, 300 x 300 um test die): identical to Calibre on all 712 rules,
  SRCK_* included (a 2.1 um outer ring is caught by SRCK_4 / SRCK_5 in both tools).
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
    PD / PS / NRD / NRS / SA / SB / SC* with DFM functions (ENCLOSURE_VECTOR, PERIMETER_INSIDE,
    DFM_VEC_VAL, UNIT_LENGTH, TVF_NUM_FUN) that are not implemented: the program stops there and
    W / L come from the fallback (gate area / half the source-drain contact length). None of those
    is traced, so the comparison is unaffected.
* Parse errors of the LVS runset: 110 (128 before the property block parser), none affects the
  extraction or the comparison:
  - 80: the DFM WPE / LOD property layers after the `#ENCRYPT` block (`DFM SPACE`, `VPROPERTY`,
    `NETPROPERTY`, `RANGE_XXY` ...), only used by MOS_PRO for SA / SB / SC*, not traced.
  - 22: ERC checks (`ERC PATHCHK`, `NET ...` layer selections); 2: the `#ENCRYPT` / `#ENDCRYPT`
    markers; 5: `HCELL var* var*` (cell correspondence for hierarchical Calibre LVS; the deck
    compares flat like Calibre's default).
  - 1: `Diff_r = (INT ... PARALLEL OPPOSITE REGION ...)` (NRD / NRS helper): the result
    `Diff_r_PO` is not used anywhere in the runset.
* ERC (decision 2026-12-04: not translated). With the default `ERC_CHECK TRUE` Calibre runs
  PATHCHK (nodes without a path to power / ground / a label), tap-to-supply checks
  (`erc_pTap_to_power`, `erc_nTap_to_ground`, `erc_ptap_outside_dnw_non_ground`), MOS gates /
  source-drain tied to supply (`erc_mp2pg`, `erc_mn2pg`, `*hvt`), `erc_nWell_not_to_power`,
  `erc_pWell_not_to_ground`; `DFM_ERC_CHECK` (off) adds 9 more. They are separate from the LVS
  comparison (the Calibre verdict CORRECT / INCORRECT does not depend on them) and depend on the
  supply net names (`LVS_POWER_NAME` / `LVS_GROUND_NAME`). Not needed for LVS equivalence; a
  design that wants them must run Calibre or add them separately.

## Notes on the demo data

* `demo_counter` was streamed with the MET1-pin cell GDS, but P&R used `*_ecos.lef` (pins on MET2):
  the signal pins are open in `counter.gds`. The matching cells are in `ics55_LLSC_H7CR_M2.gds`
  (`swapcells.py` re-streams a design with them).
* The counter has no tap cells, so its wells float; both Calibre and KLayout LVS report that.
