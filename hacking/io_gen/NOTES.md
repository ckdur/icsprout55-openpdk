# ICS55 port of c4m-flexio: decisions, guesses, findings

> **ESD devices since 2026-12-07** (README "Step 5", patch 0015, `ics55io/esd.py`): every clamp /
> driver array is drawn under ESDIOE with SAB drain ballast and ESD1 and passes ESDN_* / ESDP_* /
> ESD_*. Sections below that describe the unballasted arrays (ESD table, "ESD MOS rules on the
> clamps") are the state before, which `ICS55IO_ESD=0` still builds.
>
> **Power-on control since 2026-12-07** (README "Step 6", patch 0016, SYMBI-91): with VDD off and
> IOVDD on every output goes Hi-Z; see "Power-on control" below. The section "Supply sequencing
> requirement" describes the cells before, which `ICS55IO_POC=0` still builds.

**Nothing here is silicon proven, ESD qualified or latch-up qualified.** DRC clean and LVS
match say nothing about ESD robustness. Commands and results: README.md.

## Technology (ics55io/tech.py, ics55io/rules.py)

- Rule values: `rules.py`, one entry per value with its Calibre rule name; `check_rules.py`
  verifies that the value occurs in that rule's text (`ICsprout_CalDRC_expanded.svrf`, 104
  values). `tech.py` rounds every value up to 0.01 um: c4m-flexio / flexcell place shapes at
  half of widths and spaces, and 0.125 / 0.055 / 0.015 gave shapes off the 0.005 um grid.
- GDS numbers: vendor layer map (LAYER MAP lines of the same deck). Drawn layers datatype 1,
  pins and labels on the text datatype 6 of the metals (MET1text etc. in the LVS deck).
- Metal stack: MET1-MET5, T4V2, T4M2 (1P6M, one top metal, as the decks default to). RDL / RV
  are not used.
- IO devices, option `ICS55IO_IO` (ics55io/option.py):
  - `TGOX_25` (default, the v2 PDK = 55LLULP1225): 2.5 V TG devices in 3.3 V overdrive,
    `nmod3p3_lp` / `pmod3p3_lp`, gates covered by OD (154/12; LVS: `nio2_od_gate` = TG AND OD).
    The v2 ngspice models (nio25od33 / piood33) and the v2 vendor IO CDL (nmod3p3_lp L=0.5,
    pmod3p3_lp L=0.4) use them. DRC with `-rd IO=1825` (PO_W_2f: OD NMOS L >= 0.50, PMOS
    >= 0.40; PO_W_2c / 2e for plain 2.5 V), LVS with `-rd IO=TGOX_25`, Calibre `#DEFINE IO 1825`.
    L = 0.5 for both types: c4m-flexio stacks n and p IO gates on common poly columns
    (0.5 / 0.4 broke the level shifters). The OD model bins start at L ~0.2 um, so 0.5 is
    inside. No DRC rule checks OD itself (only PO_W_2f uses it); it is drawn with the TG gate
    enclosure. With the deck defaults (IO=TGOX_33) the OD devices are not extracted (checked:
    LVS then fails), so the switch matters.
    Negative control of the DRC switch: IOPadIn with the OD gates narrowed to L = 0.44 um
    (copy): IO=1825 reports PO_W_2f (1 marker), IO=1833 nothing.
  - `TGOX_33` (the former 1233 flavour): `nm3p3_lp` / `pm3p3_lp` (TG, L >= 0.38, PO_W_2d),
    DRC IO=1833, LVS IO=TGOX_33 (the deck defaults). Still builds DRC / LVS clean (checked on
    IOPadIn, IOPadInOut30mA); the v2 PDK has no models for it.
  `tools/check_models.py` checks that every extracted device has one of the intended model
  names for the option (column "models" of regress.txt).
  1.2 V: `nm1p2_svt_lp` / `pm1p2_svt_lp`. Diodes
  `dio_1p2_np_pw_lp` / `dio_1p2_pp_nw_lp` (the vendor IO uses 1.2 V diodes for ESD, LVT ones).
  Poly resistor `re_ppo_sab_2t` (P+ poly with SAB, 725.7 ohm/sq in the LVS deck).
- Deliberately stricter than the deck, because c4m-flexio only uses `min_space` and ignores
  space tables, and places shapes at fixed offsets (each is commented in tech.py):
  - M1 min space 0.15 (MET1_S_2) instead of 0.09; M2-M5 0.26 (the generator mostly spaces by
    2*min_space, which then gives the 0.5 of M2_S_3 next to wide metal).
  - AA min width 0.15 (ACT_L_1: narrow AA without contacts is limited to 25 um; the generator
    draws contactless min width strips along the cell edges).
  - AA well enclosure / NW space 0.31 for all AA (ACT_EN_2a / ACT_S_6, the TG values): 1.2 V
    and 3.3 V devices share n-wells in the IO cells. TG enclosure of AA 0.31 (TG_EN_1: 0.25)
    and TG to AA space 0.31 (TG_S_2: 0.25), so that TG and NW edges coincide (TG_EX_1 / TG_O_1
    allow 0 or >= 0.47 only).
  - Poly to unrelated AA 0.17 (PO_S_11 is 0.05) so that an implant enclosing field poly by
    0.15 (NP_EN_3) stays 0.02 (NP_S_3) from a tap of the other type.
  - Gate implant enclosure 0.3 on all sides (NP_EX_1_EX_1a 0.3 along S/D; at the gate ends the
    poly end 0.14 + NP_EN_3 0.15).
  - CT: AA enclosure 0.03 all around (CT_EN_2a 0.015 / 2b 0.03; AA with contact is then 0.15,
    which the frame assumes for tap rows); M1 enclosure 0 / 0.04 (CT_EN_4a_4b_4c). CT_EN_4d
    (0.04 all around in M1 wider than 1 um) is not expressed; the 1.2 V cell rails are 0.96 um
    wide so that it does not apply there.
  - V1-V4 lower metal enclosure 0.02 / 0.04 (V1_EN_2a_2b_2c needs 0 / 0.04): a pad of two vias
    then reaches the M1 area (MET1_A_1).

## Marker / recognition layers drawn

| layer | GDS | why | rules it changes |
|---|---|---|---|
| DIODE | 191/12 | junction diode recognition (nDioJunc / pDioJunc in the LVS deck) | none waived; only device recognition |
| POLYres | 41/4 | poly resistor recognition (resPOLY) | POLYres_* rules apply (they check it) |
| SUBCKTLVS | 313/12 | LVS only: the substrate of the iovss domain of IO pads, fillers and corners (y < cells_y = 148.5 um) is its own net (sub2Ring in the LVS deck), as in the vendor IO | no DRC rule reads 313/12 |
| prBoundary | 351/12 | cell boundary (CHIPBLK, the PR boundary layer of the libraries) | CHIPEDGE / CHIPEDGE_EN_* (chip border rules); not reported on any of the generated cells |

| ESDIOE | 232/12 | ESD device marker over every clamp / driver array (since 2026-12-07) | ESDN_* / ESDP_* apply inside; SAB_S_4 / SAB_S_5 / SAB_R_2 / PO_L_1 are waived inside (SAB over the gate, 0.06 um) |
| ESD1 | 55/1 | ESD implant on the NMOS drains of the arrays (DRM ESD NMOS device; foundry recipe for the OD devices not confirmed) | ESD_W/S/A_*, ESDN_9..11 |

Not drawn: NODRC, SRAMALL, LATCHUP, DEUPAD or any other waiver marker.

Why SUBCKTLVS: in a single cell the LVS deck's bulk (cell extent + 0.1 um) wraps around the
n-well rows at the cell edges and joins the iovss substrate (clamps, diodes) with the core vss
substrate (logic rows), so IOPadVss / IOPadIOVdd extracted vss|iovss as one net. In a closed pad
ring the n-well rows separate them as well. Physically both are the same p-substrate,
connected through substrate resistance (c4m-flexio's own Gallery therefore joins vss and iovss
in its schematic). The marker is drawn by ics55io/extra.py:add_substrate_marker.

## Pad: separate bond pad

c4m-flexio can draw the pad inside the IO cell (`pad_height`) or only a pin at the cell bottom
(`padpin_height`, used by the IHP port). The in-cell pad stacks M2 .. top metal as full plates
under the pad, which ICS55 forbids (M1-M5 at most 12 um wide unless under DEUPAD), and it puts
the top via inside the opening. Chosen: pin at the bottom edge (M2 .. T4M2, 3 um high), and a
separate `Bondpad` cell (ics55io/extra.py): CB opening 60 x 60 um on T4M2 (T4M2 encloses CB by
1.5, CB_EN_1_EN_2; T4M2 wider than 20 um is allowed where it touches CB, T4M2_W_1), ALPAD over
it (RDL_EN_2 asks ALPAD to enclose CB). The bond pad sits outside the cell, its T4M2 overlaps
the pad pin by 1.5 um. No COVER, no DEUPAD, no metal under the opening except T4M2. Size is a
guess (former vendor IO: 55 x 55 um CB; v2 vendor PAD_P50: 42 x 65 um COVER; the vendor user
guide asks to put the bond pad on the IO cell, CUP style, which needs DEUPAD).
The vendor bond pads (IC055L_PAD) are not used: they need DEUPAD and a COVER layer stack.
Supply bond pads must be labelled with VDD / VSS / IOVDD / IOVSS (upper case, see the finding
below) for the latch-up rules to see them as power pads.

## Floor plan / IO specification (ics55io/io.py)

- Cell 80 x 180 um and the iovss / iovdd / secondiovss track positions: IHP port values
  (GUESS; vendor ICS55 IO: 65 x 130 um + 20 um pad region).
- Tracks are split into segments of at most 11.5 um pitch (metal <= 12 um: MET1_W_1,
  M2_W_1b ...), 2.5 um apart (T4M2: 3 um), which also keeps the metal density below 80 %
  (Mn_D_1_max). The vdd/vss duotrack has only two segments in c4m-flexio, so it is 23 um high,
  centred on the vss / vdd tap rows of the 1.2 V cells (y 157 / 167).
- `pad_width` 74 um only sets the pad fingers (cell width - 2 x 3 um pin inset).
- c4m-flexio 1.2 V cells inside the IO cells: flexcell canvas with lambda 0.06 (IHP), rails 0.96.

## c4m-flexio patches (patches/, applied in order to a copy by scripts/ics55_gen.sh)

| patch | why |
|---|---|
| 0001 | n implant on the n-well tap track (IHP has no n implant, so it was never drawn; ACT_R_1) |
| 0002 | DC diode M2 connection in strips (12 um metal limit; was one rectangle and an assert) |
| 0003 | implant over the whole clamp (gaps between gate and contact column implants) |
| 0004 | join the segments of a track at the cell edges (each segment was its own net: also the reason for the LVS failure of the IHP reference IOPadAnalog) |
| 0005 | RC clamp inverter: in-pin narrower than the metal limit |
| 0006, 0008, 0011 | RC clamp M2 spacing next to wide metal (M2_S_3) |
| 0007 | wider M1 strips at the cell edges of the tap tracks (MET1_A_2 / S_2 holes) |
| 0009 | level up shifter: extra space before the input column (M2 stubs of i / i_n overlapped: short) |
| 0010 | level up shifter: 3.3 V devices used the 1.2 V contact-gate space (upstream bug; equal in IHP) |
| 0012 | IOPadIOVss pad fingers only up to the first track segment (metal density) |
| 0013 | guard ring contacts >= 0.07 um from the ring ends (rings of abutted cells merge: CT_S_1) |
| 0014 | LevelDown: IOVDD powered input stage (two OD inverters on iovdd / vss in the empty IO row of the cell, in front of the hv inverter), circuit and layout; see "IOVDD input stage" below |
| 0016 | power-on control: cell PowerOnDetect (VDD detector on IOVDD) between the two LevelUp of GateDecode / GateLevelUpInv, one forcing transistor on lvld_n in each LevelUp (LevelUpPOCN / LevelUpPOCP, LevelUpInvPOCN / LevelUpInvPOCP), M2 routing bands for vddoff / vddoff_n; see "Power-on control" below |
| 0015 | ESD device arrays (ESDIOE, SAB drain ring with silicided window, ESD1, source contact spacing, per-array finger count / width, ~2 kohm gate tie-off), plus two tap segment fixes in `draw_trackconn` for tall clamps / the moved iovdd track; parameters in `ics55io/esd.py`, see README "Step 5" |

Each patch is enabled or tuned by an attribute set on the IOSpecification in ics55io/io.py;
without it the code behaves as upstream.

## GDS post processing (ics55io/post.py)

`implant_fill`, per written top cell: (1) splits NP / PP overlaps drawn by the generator at
their middle, (2) splits the gaps between facing NP and PP edges (< 0.6 um) at the middle line,
(3) fills same-implant gaps below 0.18 um, (4) moves the NP/PP border 0.15 um away from field
poly that does not cross it (NP_EN_3 / PP_EN_3) where the other implant does not need the area,
(5) gives slivers below 0.18 um to the touching other implant. The fixed implants go flat into
the top cell, the implants of the sub cells are removed; everything else keeps its hierarchy.
Needed because c4m-flexio draws implants per transistor and contact row (PO_R_2: contacted
poly without implant, NP_S_1, PP_R_1, NP_EN_3). Checked by DRC (ACT_R_1, NP/PP rules) and LVS
on every cell.

`po_dummy` (since 2026-12-08, `ICS55IO_DENS`, README "Step 8"): PODUM squares (41;2, 0.92 then
0.381 um) in the free area of every written top cell except Bondpad, with the PODUM_* distances
(0.8 to AA / PO, 0.3 to both sides of the NW border, not on CT, 0.9 inside the cell boundary)
and kept out of ESDIOE / SAB / DIODE / POLYres. Placed flat in the top cell; KLayout picks the
lattice origin per free polygon. The chip fill (`ics55_fill.py`) treats them as existing dummies.

## Density (2026-12-08, README "Step 8")

The AA / M1 maxima and gradients of the pad ring came from the tap areas under the iovss / iovdd
tracks (full AA + contacts + M1, 83 .. 94 %), worst in IOPadVss / IOPadIOVss (81 % in a 100 um
band) and the corner (75 %), not from the ESD arrays. With `acttracksegment` 8 / 4.2 um (strips
~3.7 um, gaps 4.2 um, was 12 / 1.0) they are 48 % / 44 %; the pad cells 34 % AA. The taps stay
substrate / well pickups on every strip (latch-up rules on PadRow / PadRing unchanged, 0); the M1
of the taps carries no bus current (buses M3 .. T4M2). PO: only dummies can add it (the cells
have 0 .. 10 % drawn poly); 41;2 dummies in the tap gaps and free areas bring the supply pads to
~15 %, the pad cells to ~26 % in their best band; the pad ring windows stay below the 20 %
PO_D_2_min where AA is dense (dummy PO needs 0.8 um from every AA).

## ESD (nothing is qualified; sizes partly guessed)

The table below is the state before the ESD arrays (2026-12-07: README "Step 5", ESD_ESTIMATES.md).

Protection scheme of c4m-flexio as used here (pad at the cell bottom): every signal pad has a
dual diode (pad -> iovdd p+/n-well diode, iovss -> pad n+/p-sub diode, `DCPDiode` /
`DCNDiode`), the output pads in addition the driver transistors (their drains on the pad),
IOPadAnalog 20 off-state clamp fingers per type and a secondary protection (resistor + two
small diodes; IOPadIn has it too), and the rail clamp is the RC triggered NMOS of
IOPadIOVdd / IOPadVdd (RC: 10 x 20 sq of re_ppo_sab = 145 kohm, MOS capacitor, inverter,
NMOS 43 fingers x 4 rows x 4.4 um = 757 um). IOPadIOVss / IOPadVss have no clamp of their own
(c4m-flexio asserts on clamps in a pad-at-bottom power cell, `clampfingers` > 0), only the
dual diodes.

| item | ours | ICS55 source | status |
|---|---|---|---|
| clamp / driver L | NMOS 0.5, PMOS 0.5 um | ESDN_3 (>= 0.5), ESDP_3 (0.4 .. 0.5) guidance; vendor IO CDL nm3p3 L=0.5, pm3p3 L=0.5 .. 0.65 | from ICS55 |
| clamp finger W | 4.4 / 6.66 um | ESDN_12 / ESDP_9: unit finger 30 .. 40 um (only checked inside ESDIOE) | GUESS (IHP); smaller than the guidance. Wider fingers (`ICS55IO_CLAMP_W`, tried 6 .. 20 um) do not fit the IHP floor plan: `draw_trackconn` asserts; needs a new track / row plan |
| analog pad clamp total W | NMOS 88 um, PMOS 266 um | vendor P65_1233_PAR: nm3p3 25 um x 20 = 500 um, pm3p3 25 um x 18 = 450 um | GUESS (IHP), smaller than vendor |
| rail clamp NMOS | 757 um, RC triggered | vendor VDDIO3: 2 x nm3p3 25 um x 20 = 1000 um, gate driven by poly resistor + diode | GUESS (IHP), similar order |
| drain contact to gate | 0.51 um, no SAB | ESDN_4..8: SAB over the drain, 1.29 um SAB to poly | not applied: no SAB drain ballast (would need ESDIOE) |
| pad diodes | 2 fingers x 1.26 x 27.78 um per type (70 um2, 116 um perimeter) | vendor P65_1233_CUT: dio_3p3_pp_nw 4 x 29.6 um2; vendor ESD diodes are 1.2 V LVT types | GUESS (IHP). 4 fingers (`ICS55IO_DCDIODE_FINGERS=4`) builds, LVS clean, one M2_W_1b in the output pads (not pursued) |
| secondary protection | 726 ohm (1 sq re_ppo_sab) + 2 small diodes | vendor PAR: 303 ohm | adapted (POLYres_W_1 asks >= 1 square) |
| supply rails | iovss / iovdd 55 um, vdd/vss 11.5 um each | vendor guide table 7-2: 6M ring widths 7 .. 28 um per metal | wider than vendor |

Latch-up: guard rings come from c4m-flexio (double rings around the clamps and diodes). The
LU_* rules need the pad opening to find the IO pads, so they are only checked on PadRow and
the pad ring: no LU marker (KLayout and Calibre), with the supply pads labelled.

## Finding: KLayout deck matches power pad texts case sensitively (Calibre does not)

The latch-up rules (LU_R_2, LU_S_1a..d, LU_S_2_*) apply to AA on nets of IO pads; power pads
are excluded by text (`DEFINE_PAD_BY_TEXT 1`: `WITH TEXT <metal> ?VDD? <metal>text`, also
?VSS? / ?VCC? / ?GND?). The generated cells carry lower case pin labels (`vss`, `iovdd`, ...).
On the same GDS (`work/out/r2/C4MIO_PadRow.gds`, bond pads without labels), Calibre reports
no LU marker, KLayout reports LU_R_2 60, LU_S_1a 20, LU_S_1c 10, LU_S_1d 14: Calibre matches the
lower case labels (case insensitive names), KLayout's `sv_with_text` (svrf_runtime.rb) uses
`texts("*VDD*")`, a case sensitive glob. Not a problem of the cells: with upper case labels on
the supply bond pads (`VDD`, `VSS`, `IOVDD`, `IOVSS`, as PadRow and the pad ring now have),
both tools report no LU marker. Suggested deck fix (not done here, decks are generated): case
insensitive text patterns in `sv_with_text`.

Also seen (known approximation of the deck, svrf2klayout README): M3/M4/M5_D_3 density
gradient on the pad ring, Calibre 2 windows, KLayout 1.

## Not done / open

- Liberty / timing, LEF, abstract views (out of scope).
- Clamp and diode sizes from ICS55 sources (see ESD table); SAB drain ballasting.
- Bond pad on the IO cell (CUP, needs DEUPAD rules); the 80 x 180 um floor plan is IHP's.
- Density: minimum density windows (PO, M2, AA) need dummy fill at chip level (`ics55_fill.py`,
  checked on demo_chip); the cells carry PO dummies of their own since 2026-12-08.
- Full ESD / latch-up verification (simulation, foundry qualification): none.


## ESD MOS rules on the clamps (experiment)

`tools/esd_probe.py` adds ESDIOE (232/12) over the iovss part of a copy of a cell (never in the
library). ics55.drc (IO=1825) then reports on IOPadAnalog / IOPadOut30mA:
ESDN_1_SEDP_1 (CT on source: AA extension >= 0.15; ours 0.03) 948 / 828, ESDN_2_ESDP_2
(CT to poly on source >= 0.15; without SAB every contact counts as source, also the drain
contacts at 0.51 um ... and those placed closer) 960 / 720, ESDN_12 (NMOS unit finger
30 .. 40 um; ours 4.4) 40 / 30, ESDP_9 (PMOS finger; ours 6.66) 80 / 60. ESDN_3 / ESDP_3 (L)
pass. ESDN_4 .. 8 (SAB drain ballast) and ESDN_9 .. 11 (ESD1 implant) report nothing because
there is no SAB / ESD1 at all: the structures they describe are missing. ESDN_13_R /
ESDP_10_R (total width >= 150 / 300 um, recommended, not run with OPEN_RECOMMENDED_ON NO):
the analog clamps (88 / 266 um) and the 30 mA drivers (66 / 200 um) are below.

## Functional simulation (sim/run_sim.py, v2 models; tables: sim_results_v2.md)

248 ngspice runs on the v2 cells (`work/out/v2`): tt / ss / ff / fnsp / snfp, -40 / 25 /
125 C, supplies 1.2 / 3.3 V (ss: 1.08 / 2.97, ff: 1.32 / 3.63). All ran.

- Outputs work in every corner: VOH / VOL reach the rails (worst 5 mV, 4 mA cells at ss),
  tr / tf into 10 pF at tt 25 C 1.1 / 1.4 ns (30 mA), 1.6 / 1.9 (16 mA), 5.6 / 7.3 (4 mA);
  ss 125 C 1.7 / 2.1 ns (30 mA). The level shifters work at the low corner (ss, 1.08 / 2.97 V,
  -40 and 125 C).
- Drive (vendor test points, VOL 0.4 V / VOH 2.4 V), tt 25 C: IOL 1.8 / 7.3 / 13.7 mA,
  IOH 4.0 / 16.2 / 30.3 mA for "4mA" / "16mA" / "30mA". The names come from the IHP port; the
  NMOS side delivers about half of the name (ss 125 C: IOL 1.2 / 4.6 / 8.7 mA). Vendor IO
  (user guide 3.3 V table): IOL 3.15 .. 28.5 mA typ., IOH 4.8 .. 43 mA typ. over its 8 strengths.
- Disabled outputs (TriOut / InOut, c2p_en = 0): pad leakage <= 6.2 nA over corners.
- Input threshold (v2 run, before patch 0014): p2c switched at pad 0.53 .. 0.66 V, so 0.8 V read
  high everywhere (vendor VIL 0.8 / VIH 2.0 / VT 1.61 V). Cause: the first input inverter ran from
  the 1.2 V core supply. Fixed by patch 0014 (next section; tables: sim_results_v3.md).
- Power sequencing: see "Supply sequencing requirement" below (v3 run).


## IOVDD input stage (patch 0014, run work/out/v3; tables sim_results_v3.md)

Circuit (LevelDown, used by IOPadIn and every IOPadInOut*): pad -> secondary protection ->
`padres` -> inverter 1 on iovdd / vss (OD devices `nmod3p3_lp` / `pmod3p3_lp`, L 0.5, W n 0.6 /
p 1.2 um: sets the threshold, small to limit the current at mid input levels) -> `padres_ion` ->
inverter 2 on iovdd / vss (W 2.23 / 4.23 um, the IO row height) -> `padres_io` (0 .. IOVDD) ->
the former hv inverter (OD devices on vdd / vss, its gates now see 0 .. IOVDD) -> core inverter
-> p2c. Two inverters keep the polarity (p2c = pad). Layout: the IO row of the LevelDown cell
(y 0 .. 8.5 um, iovdd n-well at the bottom, vss tap at the top, like the LevelUp IO row) was
empty; the two transistor strings sit there above the secondary protection, the cell keeps its
width (6.61 um). Sizes via the IOSpecification (io.py: `leveldown_iostage*`, env
`ICS55IO_IOSTAGE=0` builds the old LevelDown, `ICS55IO_IOSTAGE_W=n,p` the first inverter).
Hysteresis: not added (optional; a Schmitt stage would need 4 more devices and a feedback pair).

Gate stress / sequencing of the new stage: every new gate is an OD (3.3 V) device; the 1.2 V core
inverter still only sees the hv inverter output (0 .. VDD). With VDD = 0 and IOVDD on, the input
stage works and drives the hv inverter gates to 0 / IOVDD while its source rail (vdd) is 0 V:
|Vgs|, |Vgd| <= IOVDD on OD devices only, and its output (core side) stays at ~0 V, so p2c = 0.
With IOVDD = 0 and VDD on, padres_io floats near 0 V (p2c = 0); a pad driven high then
forward biases the pad diodes into the unpowered IOVDD (as before, independent of the new stage).

Measured (ngspice, tt / ss / ff mos, fnsp / snfp, -40 / 25 / 125 C, VDD / IOVDD 1.2 / 3.3, ss
1.08 / 2.97, ff 1.32 / 3.63, and VDD / IOVDD at opposite ends 1.32 / 2.97, 1.08 / 3.63):
- Threshold (no hysteresis, so VIL ~ VIH ~ VT): VT 1.41 V (ss, IOVDD 2.97, -40 and 125 C) ..
  1.57 V (tt 25 C) .. 1.75 V (ff 125 C, IOVDD 3.63). The transition is sharp: p2c goes from 10 %
  to 90 % of VDD within 2 mV of pad voltage. So pad <= 1.41 V reads 0 and pad >= 1.75 V reads 1
  in every corner: the target VIL >= 0.8 V / VIH <= 2.0 V is met with 0.6 V / 0.25 V margin. The
  threshold follows IOVDD (VT / IOVDD 0.47 .. 0.48), not VDD.
- Static current (IOPadIn, tt 25 C; IOVDD current, VDD current, pad current): pad 0 V: 19 pA /
  0.7 nA / 10 pA; 0.8 V: 7.1 uA / 0.7 nA / 5 pA; 2.0 V: 42 uA / 2 nA / 3 pA; 3.3 V: 10 pA /
  2 nA / 13 pA. Worst over corners: 0.8 V 15.8 uA (ff 125 C), 2.0 V 116 uA (ff -40 C, IOVDD
  3.63); ss 125 C: 5.0 / 9.4 uA. Current only flows while the pad sits between the thresholds of
  inverter 1 (like any CMOS input); a floating pad (no pull resistor in these cells) can settle
  in that range (IOPadInOut4mA disabled, pad open: 81 uA from IOVDD in the latch run below).
- Input delay pad -> p2c (1 ns pad edges, 10 fF on p2c, measured from pad 50 %): tt 25 C 0.34 /
  0.56 ns (rise / fall), ss 125 C 0.49 / 0.86 ns, ff -40 C 0.26 / 0.41 ns. Before (v2, threshold
  0.6 V): fall 0.57 ns at tt (same), rise -0.10 ns (the old stage switched ~0.5 ns before the
  pad reached 50 %). The liberty pad -> p2c arcs: 0.23 .. 0.61 ns rise, 0.40 .. 1.71 ns fall at
  tt over 0.1 .. 10 ns pad slew.
- Outputs, tri-state leakage and level shifters unchanged (same tables as v2).

## Power-on control (patch 0016, 2026-12-07; SYMBI-91)

Requirement: with IOVDD on and VDD off every Out / TriOut / InOut pad must be Hi-Z (ngate = 0,
pgate = IOVDD) whatever state the LevelUp latches are in; with VDD on nothing may change.

Circuit (all new devices OD 3.3 V, `nmod3p3_lp` / `pmod3p3_lp`, L 0.5 um unless noted):
- `C4MIO_PowerOnDetect` (one per output pad, between the two LevelUp shifters, ~22 um wide in
  the LevelUp rows): `p_det` (W 0.21, **L 20 um**, gate vdd, iovdd -> vddoff) against `n_det`
  (W 2.23, gate vdd, vddoff -> vss): vddoff = IOVDD while VDD is below ~0.6 V, ~0 V with VDD on;
  inverter `p_inv` (W 0.21) / `n_inv` (W 1.0) gives vddoff_n. The long PMOS sets the static
  current with VDD on (it is on with Vgs = VDD - IOVDD): 0.69 uA at tt 25 C, 0.31 .. 1.35 uA over
  the corners (L 10 um: 1.4 uA, 15 um: 0.92 uA at tt; a PMOS with the gate on vss instead of vdd
  does not switch). n_det is the same device as the latch NMOS, so the VDD switching point
  (0.45 .. 0.71 V over the corners, DC) tracks the core inverters that drive the latch.
- ngate LevelUp (`LevelUpPOCN` / `LevelUpInvPOCN`): PMOS `p_poc` (W 0.21, gate vddoff_n) pulls
  lvld_n to IOVDD -> buffer output ngate = 0. pgate LevelUp (`LevelUpPOCP` /
  `LevelUpInvPOCP`): NMOS `n_poc` (W 2.23, gate vddoff) pulls lvld_n to vss -> pgate = IOVDD.
  Each forcing device is as strong as the latch device it overrides (the latch PMOS is 0.21, the
  NMOS 2.23), so it wins against the held state; with VDD on it is off (gate at its source
  level) and adds only its drain capacitance to lvld_n.
- Layout: forcing device right of the lvld_n contacts in the same active row (P row for p_poc,
  N row for n_poc), the output buffer moved right; the LevelUpPOC cells are ~4.3 um wide (was
  2.93). M2 routing: vddoff in a band at y 0.2 .. 0.45 (below the o pins), vddoff_n at
  8.85 .. 9.1 (above the o pins) in LevelUp coordinates; the InOut4mA gate decoder grows from
  x 17.53 .. 25.21 to 17.53 .. 48.09 (room in the cell: LevelDown starts at 59.55). Pad cell
  size, pins and the IO rows below are unchanged. Detector vdd: via1 on an M1 stub 1 um below
  the vdd rail (an M2 up to the rail top shorted the GateLevelUpInv core strap: c2p = vdd).
- Parameters on the IOSpecification (`ics55io/io.py`): `poc`, `poc_det_pl`, `poc_inv_nw`,
  `poc_xband`, `poc_yband`; `ICS55IO_POC=0` builds the cells of patch 0015 (XOR 0 and identical
  CDL on all 23 cells and PadRow).

Gate oxide: the only new gate on a core net is vdd on p_det / n_det (OD devices, 0 .. 1.32 V);
every other new gate is on vddoff / vddoff_n (0 .. IOVDD) of an OD device. No core device gets a
new connection; the core inverters of the LevelUp see VDD as before.

Simulation (`sim_results_v5.md`, run `work/out/poc`, tests `latch` and `poc` of run_sim.py):
- VDD = 0, IOVDD 3.3 V, each of the four latch states forced with .ic, pad open / 0 V / 3.3 V:
  every case ends in Hi-Z (ngate within 0.5 uV of 0 V, pgate 3.30 V).
  | state (ngate, pgate) | before (4mA / 30mA cells), pad open / 0 V / 3.3 V | with POC |
  |---|---|---|
  | crowbar (H, L) | 4.5 / 6.9 / 4.6 mA; 34 / 52 / 34.5 mA | 0.03 .. 0.3 nA |
  | drive high (L, L) | 0 / 6.9 mA / 0; 0.2 uA / 52 mA / 0 | 0.04 .. 2.4 nA |
  | drive low (H, H) | 2 uA / 2 uA / 4.6 mA sunk; 2 uA / 2 uA / 34.5 mA sunk | < 0.3 nA |
  | Hi-Z (L, H) | 1 uA | < 1.2 nA (InOut4mA open: 62 uA, IOVDD input stage at a floating pad) |
  The forced crowbar start state lasts < 9 ns (I(IOVDD) > 1 mA for 7.4 ns (4 mA) / 8.6 ns
  (30 mA)) before the forcing devices win.
- VDD ramp up from each forced state: Hi-Z before, after the ramp the gates follow c2p / c2p_en
  (drive low, then high); the forcing is released at VDD 0.65 V (ngate side) / 0.86 V (pgate
  side) at tt; peak I(IOVDD) during the ramp 0.3 .. 2.1 mA (the shoot-through of the change
  from Hi-Z to driving).
- VDD ramp down with the output driving high / low: Hi-Z at the end, released at VDD 0.58 V.
- DC per corner: outputs forced off at VDD 0.47 .. 0.86 V when VDD is swept down (below the
  1.08 V minimum everywhere); static I(IOVDD) with VDD on 0.31 .. 1.35 uA per output cell.
- Normal operation: tpd into 10 pF +0.01 .. +0.07 ns (worst +2 %, 30 mA ss 125 C rise 3.51 ->
  3.58 ns), transitions within 0.02 ns, drive / leakage / input unchanged.
- **Residual (IOVDD ramp with VDD off):** the detector works from IOVDD ~1.2 V up. Below that a
  latch that powers up in "drive high" turns the PMOS driver on for ~0.1 us of a 1 us ramp
  (IOVDD 0.85 .. 1.2 V); the pad follows IOVDD to ~1.2 V (10 pF + 100 kohm), peak I(IOVDD)
  0.25 .. 0.92 mA (before: pad held at 3.3 V until VDD came up, 23.5 mA peak in IOPadOut30mA).
  Current and voltage are limited by the low IOVDD; a board that cannot accept a ~1 V pulse on
  an output during IOVDD ramp needs VDD first.

IOVDD off, VDD on (the opposite order): vddoff and vddoff_n are 0 V; p_poc has its source on
iovdd = 0 and n_poc its gate at 0 V, so neither conducts; the LevelUp latches have no supply
and the drivers no gate drive. Nothing new is needed. The existing behaviour stays: a pad
driven high externally back-powers IOVDD through the pad diodes (item 4 below); the detector
then sees IOVDD > 0 with VDD on and keeps vddoff low, which is the normal state.

## Supply sequencing requirement (no power-on control; tracked as SYMBI-91)

> Describes the cells without power-on control (patch 0015, `ICS55IO_POC=0`). With patch 0016
> the order of the supplies is free (see "Power-on control" above).

**VDD must be up before IOVDD, and IOVDD must go down before VDD.** While IOVDD is on and VDD is
off, the output drivers are not controlled: the LevelUp level shifters (a cross coupled pair on
IOVDD, set by core inverters on VDD) have no input drive with VDD = 0 and keep whatever state
they have, which decides the output stage gates (ngate / pgate).

Exactly what was simulated for "VDD off, IOVDD on" (tt, 25 C, IOVDD 3.3 V, VDD 0 V, c2p and
c2p_en at 0 V, run v3, sim/run_sim.py tests `seq` and `latch`):
1. DC operating point (`seq_*_vddoff`, `latchop_*`): ngspice finds a non-physical, metastable
   solution for the cross coupled pair: lvld = 3.30 V / lvld_n = 1.63 V (= IOVDD / 2) in the
   LevelUpInv of the Out pads, lvld = lvld_n = 3.10 V in the ngate LevelUp of TriOut / InOut. The
   gates come out at ngate 0.54 / 0.00 V, pgate 0.54 V: the PMOS driver is partly on, the pad
   goes to 3.3 V. The resulting currents (pad held at 0 V: 5.3 .. 5.6 mA for 4mA, 38 mA for
   30mA from IOVDD) are those of an arbitrary state, not a prediction.
2. Each latch state forced with .ic and held in a 2 us transient (`latchic_*`; all four states
   hold on their own with VDD = 0). I(IOVDD) for pad open / pad at 0 V / pad at 3.3 V, and the
   current pushed into the pad source:
   | state (ngate, pgate) | IOPadOut4mA / InOut4mA | IOPadOut30mA / TriOut30mA |
   |---|---|---|
   | Hi-Z (0, IOVDD) | 1.0 uA / 1.0 uA / 1.0 uA (InOut4mA open: 81 uA, input stage at a floating 1.65 V) | 1.0 uA |
   | drive low (IOVDD, IOVDD) | 2.0 uA; a pad held at 3.3 V sinks 4.6 mA | 2.0 uA; 34.5 mA into a 3.3 V pad |
   | drive high (0, 0) | open: 0; pad at 0 V: 6.9 mA | open: 0.2 uA; pad at 0 V: 52 mA |
   | crowbar (IOVDD, 0) | 4.5 mA (open, pad at 2.25 V) / 6.9 mA / 4.6 mA into a 3.3 V pad | 34 mA / 52 mA / 34.5 mA |
   The crowbar state (both drivers on, IOVDD to IOVSS through the output stage) is a real
   possibility, because the two LevelUps are independent latches.
3. Supply ramps (`ramp_*`; 1 us linear ramps, 1 us apart, pad 10 pF + 100 kohm to IOVSS):
   - VDD first, then IOVDD (the required order): the gates follow the core inputs from the start
     (drive low for c2p = 0, Hi-Z for c2p_en = 0); peak IOVDD current 0.6 .. 4 uA.
   - IOVDD first: in the simulation both latches start low (ngate = pgate = 0, drive high): the pad
     is driven to 3.3 V until VDD comes up (33 uA into the 100 kohm; it would source 6.9 / 52 mA
     into a grounded pad); peak IOVDD current 0.37 .. 0.87 mA, 23.5 mA for IOPadOut30mA when VDD
     comes up (shoot-through while the driver changes over). Which state the latches take at
     power-up in silicon depends on mismatch and coupling; the simulation shows one of the four.
   - Power down, IOVDD first: no IOVDD left, nothing to drive (gates ~0.2 V, < 1 nA).
   - Power down, VDD first: the latches keep the last state (here drive low / Hi-Z) while IOVDD
     is on; another last state would be kept the same way, including drive high into a load.
4. IOVDD off, VDD on (`seq_*_iovddoff`): the core side draws < 10 nA; a pad driven high (through
   1 kohm in the simulation) back-powers IOVDD through the pad diodes (2.65 mA at 3.3 V for the
   output pads, 0.15 mA for IOPadIn, whose diodes sit behind the secondary protection resistor).
5. IOPadIn with VDD off: the new input stage takes the same current as with VDD on (7 / 42 uA at
   0.8 / 2.0 V) and keeps p2c at 0 V; no current into VDD.
