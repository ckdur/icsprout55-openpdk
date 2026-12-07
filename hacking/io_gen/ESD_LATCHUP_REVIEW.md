# ics55io: ESD and latch-up review (2026-12-06)

> **Update 2026-12-07:** fixes 5 (even finger counts, source edges) and 7 (ESD compliant clamps
> and drivers: ESDIOE, SAB ballast, ESD1, 30 .. 40 um fingers, >= 150 / 300 um totals) and the
> clamp width of fix 3 (1064 um per IOVDD / VDD cell) are implemented (patch 0015,
> `ics55io/esd.py`, README "Step 5", results in `ESD_ARRAY_LOG.md`, estimates in
> `ESD_ESTIMATES.md`). Findings D1..D8, S2, S5, S6 below describe the cells of 2026-12-06; their
> status after the change is in the "Status 2026-12-07" column of the fixes table. Fix 2
> (power-on control, SYMBI-91) is implemented as well (patch 0016, README "Step 6", NOTES.md
> "Power-on control"). Open: fixes 1, 4, 6, 8, 9.

**Review only. Nothing here is a qualification.** The generated IO library `ics55io`
(`iocell_gen/ics55io`, cells `C4MIO_*`) was checked with the ERC of the KLayout LVS deck, the ESD
and latch-up rules of the DRC deck (KLayout and Calibre), and a static review of the protection
network against the ZJCX / ICsprout 55 nm DRM V1.1 (3.3.49 ESD guide, 3.3.50 latch-up guide). No
layout or generator change was made (see "Fixes"); the regression testcases `drc_ics55io` /
`lvs_ics55io` are therefore unchanged.

Inputs: library GDS / CDL as installed (`icsprout55/libs.ref/ics55io`, identical to
`iocell_gen/ics55io`, commit 305ff57); the pad ring of `demo_chip` = every `C4MIO_*` instance and
the top labels of `demo_chip/runs/ics55io/final/gds/chip_top.gds` (2026-12-04; 32 pads, 32 bond
pads, 4 corners, 115 fillers; no core, no fill). Scratch and reports:
`/opt/ext/claude-scratch/esd_eval` (scripts in `scripts/`).

## Summary

| | result |
|---|---|
| ERC, pad ring of demo_chip (24 checks, all switches on) | KLayout = Calibre on every check (merged result XOR 0). Real findings: `erc_nsdp2ptap` 2 (DFM, rail clamps), `erc_padmw` 64 (DFM, pad pin stack). Everything else is 0 or an artefact of removing the core. |
| ERC, single pads | 1 finding per pad (`erc_nWell_not_to_power`): the n-well guard belt under the iovss track is not tied to iovdd inside the cell, only in the ring through IOPadIOVdd. LVS cannot see it (guard ring subcircuits are empty). |
| ESD MOS rules (ESDN_* / ESDP_*) | **Never apply**: ESDIOE (232;12), ESD1 implant (55;1) and drain SAB are not drawn. With ESDIOE drawn as a probe, every clamp and driver fails ESDN_1 / ESDN_2 / ESDN_12 / ESDP_9 (KLayout = Calibre). |
| Latch-up rules (LU_*) on the ring | 0 markers (Calibre, full ring; KLayout, north side clip). Also with CONNECT_ALL_RESISTOR=1. |
| HBM estimate | 0.5 .. 1 kV plausible, **2 kV (the DRM target) not supported** by the sizes; assumptions below. |
| Power-on control (SYMBI-91) | done 2026-12-07 (patch 0016): with VDD off every output is Hi-Z; residual ~1.2 V pulse during an IOVDD ramp below ~1.2 V (see below). |

## Findings

Status: **pass**, **fail**, **n/c** (not checkable without foundry data / silicon), **artefact**
(caused by the check setup, not by the cells), **info**.

### ERC (KLayout LVS deck `ics55.lvs`, ERC section; Calibre with the expanded vendor LVS runset)

Switches: `IO=TGOX_25` and every optional ERC switch on (`GATE_FLOATING_CHECK`,
`NWELL_FLOATING_CHECK`, `PARASI_DIO_CHECK_{DNW,NW}`, `PARASI_DIO_PROPERTY_CHECK_{DNW,NW}`,
`DFM_ERC_CHECK` = TRUE): 24 checks. Comparison with
`hacking/svrf2klayout/tests/erc/run_erc_compare.py` (count and XOR of merged results).

| # | item | rule / ref | status | evidence |
|---|---|---|---|---|
| E1 | Pad ring: wells / taps to supplies | erc_nWell_not_to_power, erc_pWell_not_to_ground, erc_nTap_to_ground, erc_pTap_to_power, erc_ptap_outside_dnw_non_ground, erc_nWell_floating | pass | 0 in KLayout and Calibre |
| E2 | Pad ring: MOS S/D across supplies, core devices on IO supply | erc_mn2pg*, erc_mp2pg*, erc_lv2hvp, erc_hvnsd2hvp, erc_hvpsd2gnd, erc_psdg2ntap | pass | 0 / 0. With `lvs_hv_power_name=?IOVDD?` (flattened pads, KLayout): erc_lv2hvp 0, i.e. no 1.2 V device terminal on IOVDD; erc_hvnsd2hvp 88 on IOPadIOVdd only = the drains of the RC clamp NMOS on IOVDD (by design; the rule is meant for a `?VDDH?` domain above the IO supply) |
| E3 | Rail clamp drain near grounded p-tap | erc_nsdp2ptap (DFM, "power S/D of NMOS to grounded substrate >= 1 um") | fail (DFM, off by default) | 2 in the ring = 1 per IOPadIOVdd / IOPadVdd (KLayout = Calibre): the iovss p+ guard ring of `Clamp_N43N43D4R` (y 7.4 .. 27.9 um) lies within 1 um of gates whose drain is on iovdd / vdd |
| E4 | Width of metal connected to signal pads | erc_padmw (DFM, >= 2 um except supplies) | fail (DFM), probably check-window slivers | 64 in the ring (KLayout = Calibre): IOPadIn 3 / Out16mA 4 / InOut4mA 1 per pad, 0.33 .. 0.5 um pieces at y ~3.2 um, where the pad pin stack (M3 .. T4M2, 3 um high, full pad width) and the M2 pad fingers start. The current path itself is >= 3 um wide; the markers come from `metal AND (pad sized by 17 then 2 um)`. Not settled |
| E5 | RC clamp nodes | ERC PATHCHK POWER && !GROUND | info (by design) | 20 nets = 10 per clamp cell: the 9 inner nodes of the 10-finger RC resistor and `res_cap` (only resistively tied to the supply, the other end is a MOS capacitor gate) |
| E6 | Core side pins of the pads | ERC PATHCHK !LABELED 24, erc_pathcheck_bad 8, erc_gate_floating 224 (Calibre 256, same polygons) | artefact | `c2p` / `c2p_en` of the 8 Out16mA and 8 InOut4mA pads are open because the core was removed from the ring |
| E7 | Single pads (as delivered, labels of the top cell only) | erc_nWell_not_to_power | info / weakness | 1 per pad cell in KLayout (Calibre 2 .. 4 results, same geometry). It is the n-well "belt" under the iovss track (y 5.7 .. 61.3 um, n+ tap 0..80 x 6..61 um, 42 k contacts, M1): c4m-flexio's guard of the pad region, well net iovdd by design. Inside a cell it reaches no iovdd metal except in IOPadIOVdd; in the ring it is tied to IOVDD only through the IOPadIOVdd cell(s) (abutting M1 / n+ / n-well; the Corner has n+ and M1 there but no contacts). In demo_chip one IOPadIOVdd biases the belt of all 32 pads |
| E8 | Guard ring connections in LVS | CDL `C4MIO_GuardRing_*` are empty subcircuits | n/c by LVS | LVS (KLayout and Calibre, `cdl_drop_empty.py`) never checks to which net a guard ring is tied; E7 was found by the ERC only |
| E9 | iovss split in single pads | soft connection | info (known) | IOPadIn / IOPadVdd / IOPadIOVdd / IOPadVss: the secondary protection diode, RC inverter pull-down and MOS capacitor return to the `secondiovss` track, which is metal-connected to iovss only in IOPadIOVss (checked in the ring: same metal net). Standalone LVS fails in both tools for that reason; Calibre and KLayout name the split net differently, hence the only E-differences between the tools (`erc_nsdp2ptap` 0/1, `erc_pWell_not_to_ground` 1/0 on those 4 cells) |
| E10 | Fillers, Corner standalone | erc_nWell_floating, erc_pWell_not_to_ground | artefact | no labels in these cells; 0 in the ring |

### DRC: ESD rules (`ics55.drc` IO=1825, `select=^(ESD|LU)`, OPEN_RECOMMENDED_ON=YES; Calibre with the same rule selection)

| # | item | rule / ref | status | evidence |
|---|---|---|---|---|
| D1 | ESD MOS rules apply at all? | ESDN_1..13, ESDP_1..10 act only inside ESDIOE (232;12) | **n/c: never applied** | ESDIOE is not drawn on any cell; 0 markers on the library and the ring are meaningless |
| D2 | ESD implant | ESD_W_1, ESD_S_1, ESD_A_1/2, ESDN_9..11 (ESD1 = 55;1) | n/c | no ESD1 layer drawn; the rules cannot fire. The DRM ESD NMOS has an ESD implant under the drain; ours has none |
| D3 | Clamps / drivers declared as ESD devices (probe: ESDIOE over y < 148.5 um, `scripts/esdprobe.py`) | ESDN_1_SEDP_1 (source CT to AA edge >= 0.15) | fail | IOPadIOVdd / IOPadVdd 17730, IOPadAnalog 948, Out30mA 828, Out4mA 516 (Calibre = KLayout on Out30mA and IOPadIOVdd); ours 0.03 |
| D4 | same | ESDN_2_ESDP_2 (source CT to gate >= 0.15) | fail | 17988 / 960 / 720 / 96. Without SAB every contact counts as source, so the drain contacts at 0.51 um and the gate side contacts fire too |
| D5 | same | ESDN_12 / ESDP_9 (unit finger 30 .. 40 um) | fail | NMOS 4.4 um, PMOS 6.66 um: ESDN_12 396 / 40 / 30 / 4, ESDP_9 100 / 80 / 60 / 8 |
| D6 | same | ESDN_3 / ESDP_3 (L >= 0.5 / 0.4 .. 0.5) | pass | L = 0.5 um everywhere |
| D7 | same | ESDN_4..8 (SAB over drain, 1.29 um SAB to gate, 1 um SAB on AA) | fail by construction (cannot fire) | no SAB on the drains: drain contact to gate 0.51 um, unballasted, silicided |
| D8 | same | ESDN_13_R / ESDP_10_R (total W >= 150 / 300 um) | n/c | the rules only count devices with SAB drains, so 0 markers. By hand: rail clamp NMOS 757 um passes 150; analog clamps 88 / 266 um and 30 mA drivers 66 / 200 um are below; 4 mA drivers 8.8 / 26.6 um |
| D9 | IOPadIn / IOPadIOVss probes | all ESD rules | info | 0 (no MOS in the iovss region of these cells) |

### DRC: latch-up rules

| # | item | rule / ref | status | evidence |
|---|---|---|---|---|
| L1 | Guard ring around pad-connected MOS S/D | LU_R_2 (N+ injector in P+ ring, P+ injector in N+ ring) | pass | demo_chip ring, Calibre: 0; pads are found (MD = CB over the Bondpad, 32 IO pads before the text filter; NMOS_IO_PAD 16, i.e. the output drivers). KLayout on the north side (10 pads, 2 corners): 0. Drivers have double rings (NMOS: inner P+ iovss, outer N+ iovdd; PMOS: inner N+ iovdd, outer P+ iovss) |
| L2 | Guard ring width | LU_W_1 (>= 0.12) | pass | 0 |
| L3 | NMOS-PMOS spacing with one on a pad | LU_S_1a..d (2 / 2.3 / 3.2 / 5 um) | pass | 0 (accurate mode, the default) |
| L4 | Tap distance | LU_S_2_NTAP / LU_S_2_PTAP (<= 35 um) | pass | 0 on the ring; also 0 on every cell in the `drc_ics55io` golden |
| L5 | Resistors cut the injector path | CONNECT_ALL_RESISTOR=1 | pass | 0 (Calibre full ring, KLayout north side): the secondary protection and input stage behind the 726 ohm resistor also pass |
| L6 | Diodes as injectors | DRM 3.3.50.1 (any AA on an IO pad is an injector) vs deck (LU_R_2 only takes AA touching poly) | n/c by the deck | the pad diodes (n+ / p+ fingers on the pad) are not checked by LU_R_2. Structurally the n+ diode sits in a hole of the iovdd n+ belt (E7) and the p+ diode in an iovdd n-well, inside the c4m-flexio rings; see E7 for the bias of that ring |
| L7 | Power pad recognition by text | DEFINE_PAD_BY_TEXT | info (deck finding, known) | the KLayout deck matches `?VDD?` etc. case-sensitively (`sv_with_text`), Calibre does not; demo_chip labels are upper case, so both agree. Lower case supply labels on bond pads would give false LU markers in KLayout only (NOTES.md) |
| L8 | LATCHUP / NODRC waivers | DRM 3.3.50.2 | pass | not drawn |

### Static review of the ESD network (from the CDL and the extracted netlists)

| # | item | ours | DRM / vendor reference | status |
|---|---|---|---|---|
| S1 | Primary pad diodes | `DCPDiode` pad -> iovdd (p+ / n-well) and `DCNDiode` iovss -> pad (n+ / p-sub), 1.2 V types, 2 fingers each: 70 um2, **116 um perimeter** per direction | vendor ESD diodes are 1.2 V LVT types too; size of the vendor diodes not known for v2 (former IO 4 x 29.6 um2) | n/c (no It2 data per um of perimeter) |
| S2 | Rail clamp IOVDD -> IOVSS | IOPadIOVdd: RC triggered NMOS `nmod3p3_lp` L 0.5, 43 fingers x 4 rows x 4.4 um = **757 um**, RC = 145 kohm x MOS cap 1197 um2 (W 126 x L 9.5, Cox 6.07 fF/um2 from toxe 5.69 nm) ~7.3 pF, **tau ~1.1 us**; inverter P 350 um / N 108 um | DRM 4.10 / 4.11; vendor VDDIO3: 2 x 25 um x 20 = 1000 um per cell | tau ok (> 150 ns HBM decay, << supply ramps); width per cell below the vendor's |
| S3 | Rail clamp VDD | IOPadVdd: the same clamp between **vdd and iovss** | | info: there is no clamp VDD -> VSS; VDD discharge goes to IOVSS, then through the iovss -> vss diode |
| S4 | VSS / IOVSS | IOPadVss: n+ diode iovss -> vss and p+ diode vss -> iovdd; IOPadIOVss: p+ diode iovss -> iovdd | usual: back-to-back diodes between the ground domains | weakness: **one direction only** between VSS and IOVSS (vss -> iovss only via iovdd diode + IOVDD clamp, 1 diode + clamp); the shared p-substrate helps but is resistive |
| S5 | Clamp / driver MOS construction | fingers 4.4 / 6.66 um, drain contact to gate 0.51 um, no SAB ballast, silicided, no ESD implant, source contact 0.03 from AA edge | DRM ESDN / ESDP 1..12, 4.2 / 4.3 | fail vs. the guidance (D3..D7). Unballasted silicided fingers turn on non-uniformly in snapback: the drivers and the analog clamps must not be the main ESD path |
| S6 | Edge diffusion of the clamp arrays | odd finger counts: `Clamp_N43N43D4R` (43), `Clamp_N15N15D` / `Clamp_P15N15D` (30 mA, 15) end with a **drain** diffusion next to the guard ring; 2 / 8 / 20 finger arrays end with source | DRM 4.5: edge diffusion should be source or bulk | fail (guideline, no deck rule); related to E3 |
| S7 | Gate of off clamps | analog NMOS gate to iovss via 6.9 kohm (9.45 sq), PMOS gate to iovdd via 23.7 kohm (32.7 sq) | DRM 4.4: 2 kohm | info (larger R = stronger gate coupling, earlier trigger, also more leakage risk at fast edges) |
| S8 | Secondary protection (IOPadIn, IOPadInOut*, IOPadAnalog) | 726 ohm (1 sq re_ppo_sab) + n+ diode 1.16 um2 / 6.8 um, p+ diode 1.99 um2 / 11.2 um, returned to `secondiovss` | vendor 303 ohm; DRM 4.8 poly resistor: ok | pass (structure), sizes n/c |
| S9 | Bus resistance | iovdd / iovss tracks: 5 segments x 9 um = 45 um on M3, M4, M5 (0.0914 ohm/sq) + T4M2 (0.0239) in parallel: ~0.30 ohm/mm per rail. demo_chip ring ~5 mm with **one** IOVDD and one IOVSS pad (north side): farthest pad ~2.5 mm either way, ~0.37 ohm per rail, ~0.75 ohm pad -> clamp -> pad (vias ignored) | DRM 4.10: <= 1 ohm, "preferably" | pass, small margin; 1.0 V drop at 1.33 A |
| S10 | Clamp count / placement | demo_chip: 1 IOVDD clamp (757 um) for 28 signal pads, + the VDD clamp | DRM 4.11: split clamps, place near the pads | weakness |
| S11 | Guard rings (latch-up) | drivers and analog clamps: double rings (E/L1); pad diodes inside the iovdd n+ belt; belt biased only from IOPadIOVdd, through M1 (~55 um wide, 0.112 ohm/sq: ~2 ohm/mm) and through n+ / n-well in the corners | DRM LU-R.1: guard rings tied to the supply with low resistance | weakness (E7): far from the IOVDD pad and across corners the belt is weakly biased |
| S12 | CDM | not analysed (no package / chip capacitance data) | | n/c |

### HBM estimate (not a qualification)

Assumptions: HBM 2 kV = 1.33 A peak (1.5 kohm), 1 kV = 0.67 A; diode on resistance ~150 ohm um
/ perimeter -> ~1.3 ohm for 116 um, Vf 0.7 V; bus 0.75 ohm (S9, demo_chip worst pad); clamp NMOS
757 um fully on (gate driven to the rail) carries ~0.5 mA/um at Vds ~ 5 V, i.e. ~0.4 A before
it has to snap back; snapback trigger of the unballasted OD NMOS ~7 .. 8 V (typical for 3.3 V
devices; no ICS55 TLP data); It2 of unballasted silicided fingers ~1 .. 2 mA/um (non-uniform).
No TLP or foundry ESD data were available for any of these numbers.

- Pad positive to IOVSS at 1.33 A: 0.7 + 1.7 (diode) + 1.0 (bus) + clamp. The clamp alone does
  not hold 1.33 A below its snapback voltage, so the pad goes towards 10 V, above the trigger
  voltage of the pad-connected driver NMOS (4.4 um fingers, 8.8 .. 66 um total, no ballast):
  the drivers then share the current non-uniformly. 2 kV is not supported.
- At 0.67 A (1 kV) the clamp is still near its on-state limit; the pad stays around 6 .. 8 V.
  Inputs (no driver on the pad, input gates behind 726 ohm and the secondary diodes) are the most
  robust; outputs the least.
- Plausible: **0.5 .. 1 kV HBM** on the IO pads of demo_chip, input pads at the upper end. The
  DRM guide is written for > 2 kV with ESD-rule compliant devices (ESDIOE, SAB ballast, 30 .. 40 um
  fingers, ESD implant, >= 150 / 300 um totals), none of which the generated cells use.

### Power-on control (SYMBI-91)

**Status 2026-12-07: implemented** (patch 0016, NOTES.md "Power-on control", `sim_results_v5.md`).
A VDD detector on IOVDD per output pad forces both LevelUp shifters to Hi-Z while VDD is below
0.45 .. 0.86 V (corners): I(IOVDD) with VDD off 0.03 .. 2.4 nA per cell from every latch state
(was up to 6.9 / 52 mA), < 9 ns to clear a crowbar start state; cost with VDD on 0.31 .. 1.35 uA
IOVDD per output cell and +0.01 .. 0.07 ns output delay. Residual: during an IOVDD ramp below
~1.2 V a latch can drive the pad high for ~0.1 us (pad up to ~1.2 V, < 1 mA). The ESD arrays are
not touched (the change is in the LevelUp rows of the gate decoder; ESD* / LU* rule results in
README "Step 6"). The paragraph below is the state before:

Unchanged (NOTES.md "Supply sequencing requirement"): VDD must rise before IOVDD and fall after
it. With IOVDD on and VDD off the LevelUp latches keep an arbitrary state: drive high / low into
the board (up to 52 mA for 30 mA cells into a grounded pad) or crowbar IOVDD -> IOVSS (34 mA per
30 mA cell, 4.5 mA per 4 mA cell). ESD relevance: during an unpowered ESD event this is
irrelevant, but a crowbar or a driven pad during system power-up stresses the drivers and can
trigger the latch-up paths that LU_* only checks geometrically. With IOVDD off and VDD on, a pad
driven high back-powers IOVDD through the pad diodes (2.65 mA at 3.3 V through 1 kohm,
simulated).

## Fixes, ranked by value

| rank | fix | class | status 2026-12-07 |
|---|---|---|---|
| 1 | Chip level (demo_chip and docs): more IOVDD / IOVSS pad pairs, at least one pair per side and one per ~8 signal pads, so that the clamp current, bus resistance (S9) and the belt bias (E7) stay local | rule-neutral, can implement now (chip config only) | open (chip config) |
| 2 | Power-on control (SYMBI-91): a POC cell on IOVDD that forces ngate low / pgate high (Hi-Z) while VDD is low; until then document the sequencing requirement in the library README (done in NOTES.md) | rule-neutral, can implement now (design work) | done (patch 0016): VDD detector per output pad, Hi-Z with VDD off from every latch state; residual pulse below IOVDD ~1.2 V |
| 3 | Rail clamp: wider clamp (>= 1000 um per supply cell like the vendor, or extra RC clamps in the corner / wide fillers sharing one trigger) | rule-neutral, can implement now (floor plan work in the generator); target width needs foundry data | done in part: 1064 um ballasted rail clamp per IOVDD / VDD cell (was 757 um); no extra clamps in corners / fillers |
| 4 | Back-to-back diodes between VSS and IOVSS in IOPadVss (add the vss -> iovss direction) | rule-neutral, can implement now | open (needs a p+ / n-well diode with the well on iovss or vss; not cheap in c4m-flexio) |
| 5 | Even finger counts so that every clamp / driver array ends with a source (rcclampdrive 43 -> 42 or 44, 30 mA clampdrive 15 -> 14 or 16) in `ics55io/io.py`; also check the guard ring to drain distance for erc_nsdp2ptap (E3) | rule-neutral, can implement now (needs a generator run: `./run.sh fetch`, ~1.4 GB, then `regress.sh`, `views/mkviews.sh`) | done: every array has an even finger count and source diffusions at both ends |
| 6 | Real guard ring subcircuits in the CDL (one terminal tied to the ring net) so that LVS checks the guard ring bias, and an iovdd contact to the belt in every pad cell (or the Corner contacts) | rule-neutral, can implement now | open |
| 7 | ESD compliant clamps and drivers: ESDIOE marker, SAB drain ballast (1.29 um SAB to gate, ESDN_4..8), ESD1 implant, source contact rules (ESDN_1/2), 30 .. 40 um unit fingers, >= 150 / 300 um totals; needs a new track / row plan (fingers > 6 um assert in `draw_trackconn`) | needs foundry data (the ESD implant / SAB recipe, TLP data, which devices the foundry wants under ESDIOE) | done: ESD rules pass in KLayout and Calibre (ESD_ARRAY_LOG.md); robustness estimated only |
| 8 | Diode sizing from TLP data (It2 per um perimeter of dio_1p2_*), CDM review | needs foundry data | open (no TLP data) |
| 9 | KLayout deck: case-insensitive pad text match in `sv_with_text` (translator, not the generated deck) | rule-neutral, deck fix (not in this review's scope) | open |

Not implemented here: no finding is a failure of a default-on DRC rule (the ESD rules do not apply
without ESDIOE, the latch-up rules pass, E3 / E4 are DFM ERC checks that are off by default), and
the generator work tree (`hacking/io_gen/work`) is not present, so a rebuild needs the 1.4 GB
fetch; fixes 5 and 6 are left for a generator run.

## How to reproduce

```bash
S=hacking/svrf2klayout/tests/erc/run_erc_compare.py
ALL="IO=TGOX_25 GATE_FLOATING_CHECK=TRUE NWELL_FLOATING_CHECK=TRUE PARASI_DIO_CHECK_DNW=TRUE \
     PARASI_DIO_CHECK_NW=TRUE PARASI_DIO_PROPERTY_CHECK_DNW=TRUE PARASI_DIO_PROPERTY_CHECK_NW=TRUE DFM_ERC_CHECK=TRUE"
python3 $S klayout DIR GDS CDL TOP[,TOP..] $ALL          # tools container (--memory 4g, ERC_JOBS=1)
. 616cad; python3 $S calibre DIR GDS CDL TOP[,TOP..] $ALL  # host
python3 $S compare DIR TOP[,TOP..]
klayout -b -r icsprout55/libs.tech/klayout/tech/ics55.drc -rd flat=1 -rd IO=1825 \
    -rd 'select=^(ESD|LU)' -rd OPEN_RECOMMENDED_ON=YES [-rd CONNECT_ALL_RESISTOR=1] \
    -rd input=GDS -rd topcell=TOP -rd report=OUT.lyrdb
```

The flat KLayout DRC of the whole 1.6 mm ring with the ESD / LU rules does not fit in 4 GB
(killed); the ring was checked with Calibre (2 s) and with KLayout on the north side (10 pads,
2 corners). The ring ERC (flat LVS extraction) takes 7.5 min in KLayout.

## ERC re-run on the ESD array cells (2026-12-07)

24 checks, all switches on, KLayout vs Calibre (`run_erc_compare.py`), new cells (`lib`) and the
2026-11-28 cells without arrays (`base`): C4MIO_PadRing, IOPadIOVdd, IOPadOut30mA, IOPadAnalog.

| cell | new (ESD arrays) | before |
|---|---|---|
| PadRing | KLayout = Calibre. erc_nsdp2ptap **0** (E3 fixed by the even finger counts), erc_padmw 17 (was 14, more pad metal pieces), erc_gate_floating 32 / erc_pathcheck_bad 1 (core removed, artefact), PATHCHK POWER && !GROUND 43 (was 21: more inner RC / clamp nodes, by design) | same, nsdp2ptap 2 |
| IOPadIOVdd (single) | only difference: `erc_pWell_not_to_ground` / `erc_ptap_outside_dnw_non_ground` 1 (Calibre) / 0 (KLayout), the known split-iovss net naming (E9) | the same plus nsdp2ptap 0 / 1 |
| IOPadOut30mA, IOPadAnalog | identical, only `erc_nWell_not_to_power` 4 (E7, n-well belt) | identical |

So the arrays add no new ERC class; E3 is closed, E7 / E9 / E4 stay.

### Decision 2026-12-07: IOVDD ramp residual accepted

The pulse while IOVDD ramps with VDD off (pad up to ~1.2 V for ~0.1 us, < 1 mA) is accepted: below the 2.0 V input-high level of a
3.3 V receiver, no fix planned. The ics55io cells are considered usable as they are; open points are foundry data (SYMBI-97 seal ring,
SYMBI-98 ESD assumptions) and SYMBI-96 (parasitics), all in Backlog. SYMBI-91 is Done.

### Update 2026-12-07: IOPadIn has ESD arrays (patch 0017)

IOPadIn now carries the pad arrays of the other pads (6 x 30 um N, 10 x 31 um P, ESDIOE / SAB / ESD1). Rows E9 and D9 above describe the
earlier IOPadIn: it now matches standalone LVS in both tools (the array's p-tap ring joins the split iovss), and D9 no longer applies (it
has MOS in the iovss region, ESD rules 0). Standalone non-matching cells: IOPadIOVdd, IOPadVdd, IOPadVss (goldens 20 match / 3 do not).
IOPadIn HBM estimate ~2 kV like the analog pad (`ESD_ESTIMATES.md`), not qualified; "IOPadIn weakest" is closed.
