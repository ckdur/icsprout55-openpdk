# Vendor v1 IO (ICsprout_55LLULP1233_IO_251013): ESD structure and ESD rules (2026-12-06)

**Status 2026-12-07:** the proposal of section 4 is implemented in ics55io (patch 0015,
`ics55io/esd.py`, README "Step 5"; with ESD1, which the user chose as the closest available
implant without foundry confirmation; rail clamp 28 x 38 um in one row instead of 2 x 18 x 30 um,
which did not fit the cell height; pad arrays 6 x 30 / 10 x 31 um). Results: `ESD_ARRAY_LOG.md`,
estimates: `ESD_ESTIMATES.md`. The text below is the analysis of 2026-12-06.

**Analysis only, nothing changed in the PDK or in ics55io.** The vendor v1 IO library
(`ICSIOA_N55_3P3_1P6M1TM.gds`, cells `P65_1233_*`, from `icsprout55-pdk/ICsprout_55LLULP1233_IO_251013_gds.tar.bz2`)
is the only foundry IO with front-end layers. It was used here as a reference for the ESD devices of
`ics55io` (see `ESD_LATCHUP_REVIEW.md` for the review of ics55io itself).

**Licensing:** the vendor GDS is not copied into this repository. This report contains only measured
dimensions and counts (and the netlist values of the vendor CDL), no geometry. A design derived from it
must be redrawn from these parameters and the DRM rules; the parameters marked "vendor measurement"
below are not rules and carry no foundry guarantee.

Scratch, scripts and reports: `/opt/ext/claude-scratch/v1esd` (scripts also in `hacking/io_gen/esd_v1/`:
`measure.py` measures finger / SAB / implant / ring parameters, `probe.py` writes the ESDIOE probe copies,
`xsect.py` prints a cross-section of one window).

## Summary

| question | answer |
|---|---|
| Which layer makes the ESD MOS rules apply? | **ESDIOE (232;12) only.** Every ESDN_* / ESDP_* rule works on layers ANDed with ESDIOE (`EGATE = AA AND PO AND ESDIOE`, `ENACT = NACT AND ESDIOE`, `ESAB = SAB AND ESDIOE`, `ECT = CT AND ESDIOE`). The ESD implant ESD1 (55;1) does **not** define a device; it is only checked against the ESDIOE gates (ESDN_9..11) and by its own width / space / area rules (ESD_W_1, ESD_S_1, ESD_A_1/2), which apply everywhere. SAB on the drain is how the deck finds the drain (`ESAB_HO_RAW` holes, `ENMOS_D`). `ESD_CHECK` (default YES) gates the ESDN/ESDP block, `OPEN_RECOMMENDED_ON` (default NO) the totals ESDN_13_R / ESDP_10_R. |
| Does the v1 IO draw ESDIOE? | **No.** ESD1 and SAB ballast are drawn, ESDIOE is not, so as delivered the ESD MOS rules never run (0 markers, both tools). |
| v1 cells as drawn, whole deck flat, `chip_level=off`, recommended rules on | 70 rules with markers, KLayout = Calibre on 67; 3 differ (CT_EN_2_R / CT_EN_2a: KLayout 60 extra, 6 per clamp cell + 12 in CUT; RV_EN_1_2: KLayout 2 extra), none ESD related. ESD_* and LU_* rules: 0. The ESD-relevant findings are **SAB_S_4 360** and **SAB_S_5 720** (waived only inside ESDIOE) and SAB_R_1 398 (recommended) |
| With ESDIOE added (probe) | SAB_S_5 goes to 0 (waived), SAB_S_4 stays (its EXT part is not waived). The vendor ESD devices **fail** the ESD rules: ESDN_4 (SAB abuts the gate, no 0.05 overlap), ESDN_8 (silicided window < 1 um from the AA end), ESDN_10 (ESD1 0.355 um from the AA end, rule 0.4), ESDN_12 / ESDP_9 (fingers 20 .. 26 um, rule 30 .. 40), plus cell-specific ESDN_5 / ESDN_9 / ESDP_3 / ESDN_1 / ESDN_2. ESDN_3, ESDN_6, ESDN_7, ESDN_11, ESDN_13_R, ESDP_10_R, ESD_W/S/A pass. KLayout = Calibre on every ESD rule (0 mismatches, both probes) |
| Vendor ESD concept | snapback devices, not diodes + active clamp: grounded-gate / gate-coupled NMOS (gate to the source rail through 5 .. 22 kohm poly) with SAB drain ballast and ESD implant, gate-to-rail PMOS, 25 um fingers, **1000 um NMOS per supply pad cell**, ~320 um NMOS + 320 um PMOS on a digital pad, 500 N + 450 P on an analog pad. No dedicated pad diodes in the digital pad (drain junctions of the big devices act as diodes). |

## 1. How the DRC deck uses the ESD layers

Source: `hacking/svrf2klayout/ICsprout_CalDRC_expanded.svrf` (lines ~6261 .. 6480, plain text part of
`icsprout55-pdk/pv/DRC/ICsprout_CalDRC_55LLULP1233_REV1_0_OS.drc`, `#IFDEF ESD_CHECK YES` at line 8581 there).

Layers: ESD1 = `LAYER MAP 55 DATATYPE 1` ("ESD implant layer for I/O buffer", DRM mask ESD 228),
ESDIOE = 232;12 ("dummy layer for external ESD devices and protection circuits"), ESDIOT = 231;12 (5 V tolerant
cascoded IO; only used for `EGATE_CASCODED`).

Derivation (all inside ESDIOE):

```
ESD   = ESD1 AND ESDIOE                    (defined, not used by a rule)
ENACT = NACT AND ESDIOE ; EPACT = PACT AND ESDIOE
EGATE = (AA AND PO) AND ESDIOE ; EGATEHV = (EGATE NOT DG) AND TG
ECT   = CT AND ESDIOE ; ESAB = SAB AND ESDIOE ; ESAB_HO_RAW = HOLES ESAB INNER EMPTY
ECT_S = ECT OUTSIDE ESAB_HO ; ECT_D = ECT INSIDE ESAB_HO      (source / drain contacts by SAB hole)
ENMOS = ENACT ENCLOSE EGATE ; ENMOS_D = (ENMOS NOT EGATE NOT ESAB) NOT TOUCH EGATE   (drain = silicided window)
NESDCLP_SAB = (NACT AND ESDIOE) INTERACT SAB                  (ESDN_13_R / ESDP_10_R only count devices with SAB)
```

| rule | checks | layers | applies without ESDIOE? |
|---|---|---|---|
| ESDN_1 / ESDP_1 (`ESDN_1_SEDP_1`) | source CT enclosure by AA >= 0.15 | ECT_S, EMOS_S | no |
| ESDN_2 / ESDP_2 | source CT to gate >= 0.15 | ECT_S, EGATE | no |
| ESDN_3 / ESDP_3 | L >= 0.5 (N), 0.4 .. 0.5 (P); same values for IO=1833 and IO=1825 | EGATEHV | no |
| ESDN_4 | SAB overlap of the gate poly >= 0.05 | ESAB, EGATE | no |
| ESDN_5 | SAB hole (silicided drain window) to gate >= 1.29 | ESAB_HO_RAW, EGATE | no |
| ESDN_6 / 7 / 8 | CT to SAB hole edge >= 0.21; SAB to AA >= 0.21; drain AA encloses the SAB hole >= 1 | ESAB, ECT_D, ENMOS_DRAIN | no |
| ESDN_9 / 10 / 11 | ESD1 to gate >= 0.4; drain AA encloses ESD1 >= 0.4; ESD1 not over gate poly | **ESD1** vs EGATE / ENMOS_DRAIN | no (ESD1 alone is not enough) |
| ESDN_12 / ESDP_9 | unit finger W 30 .. 40 um | EGATE_W | no |
| ESDN_13_R / ESDP_10_R | total W per drain net >= 150 / 300 um (only devices with SAB) | NET AREA RATIO on the drain connectivity | no; also needs OPEN_RECOMMENDED_ON |
| ESD_W_1 / ESD_S_1 / ESD_A_1 / ESD_A_2 | ESD1 width / space >= 0.47, area / hole >= 0.6 | ESD1 | **yes** |
| AAres_S_1_ESD, POLYres_S_1:ESD, NWres rules | resistors keep >= 0.18 / 0.6 from ESD1, no overlap | ESD1 | yes |
| SAB_S_4 (2nd part), SAB_S_5, SAB_R_2, PO_L_1 | waived inside ESDIOE (SAB over gate allowed only there; SAB_S_4 additionally waives exactly 0.06 um SAB-over-gate) | ESDIOE | they fire **because** ESDIOE is missing |

The LVS runset has no ESD device: ESDIOE only removes gates from the SVT recognition (`nonSVT`), the ESD
gate layers are commented out; an ESD MOS is extracted as the plain IO MOS (`nm3p3_lp` in the v1 CDL).
DRM device table (3.3 V ESD NMOS): ACT + TGOX + POLY + NP + **ESD** + **SAB** + **ESDIOE**; ESD PMOS: ACT + NW +
TGOX + POLY + PP + SAB + ESDIOE (no ESD implant). So the DRM expects ESDIOE on every ESD device, ESD1 on the
NMOS drain and SAB on both.

## 2. DRC of the v1 cells (KLayout vs Calibre)

Setup: top `P65_1233_1P6M` (the vendor's placement of all 23 cells in one row, 1136 x 131 um), flat, KLayout
`-rd chip_level=off -rd OPEN_RECOMMENDED_ON=YES` (default `IO=1833`, the v1 TG device set), Calibre with the
expanded runset, `CHIPEDGE_CHECK NO`, `OPEN_RECOMMENDED_ON YES` (`esd_v1/run_asdrawn.sh`,
`hacking/svrf2klayout/compare.py`); markers attributed to the cell by x position (`esd_v1/attr.py`). Whole run
4 min 47 s, 150 MB.

### 2a. As drawn (no ESDIOE): ESD-relevant rules, markers KLayout = Calibre per cell

| rule | PAR | PAR_5 | PBMUX | PWE | VDD1A | VDD1 | VDD3 | VDDIO3 | VSSIO3 | VSS1A | other |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ESD_* (ESD1 W/S/A), ESDN_*, ESDP_* | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| LU_* | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SAB_S_4 (SAB to gate >= 0.36) | 20 | 20 | 0 | 84 | 40 | 38 | 38 | 40 | 40 | 40 | |
| SAB_S_5 (SAB to field poly >= 0.3, waived in ESDIOE) | 40 | 40 | 0 | 168 | 80 | 76 | 76 | 80 | 80 | 80 | |
| SAB_R_1 (rec., SAB butting AA / poly) | 22 | 22 | 2 | 86 | 42 | 40 | 40 | 42 | 42 | 42 | 21 |
| SAB_S_6 | 68 | 84 | 10 | 4 | 32 | 64 | 64 | 32 | 32 | 32 | |

Other (not ESD) findings, all equal in both tools except the 3 rules above: CT_EN_4a_R_4b_R 19147 (recommended),
CT_S_1a 5832 (CUT), CT_EN_3_R 808, PO_S_11 290 (PWE), POLYres_S_2 222, NP_EN_3 172, PP_EN_3 151, PO_EN_2/3_R,
V1..V4 recommended via rules, RDL / RV / T4V2 1 per pad, metal width / area slivers in the fillers. The v1 cells
are not DRC clean against this deck (reason unknown; the library may predate the deck revision).

### 2b. With ESDIOE added (scratch copies, `esd_v1/probe.py`)

Two probes, both run with `select ^(ESD|LU|SAB|PO_L)`: **dev** = ESDIOE over each MOS active block with gate
W >= 15 um and SAB on a drain (+0.5 um; 2 blocks per pad cell, 4 in PWE); **cell** = ESDIOE over the whole
bbox of every cell with ESD1. KLayout = Calibre on all 45 rules in both probes (0 mismatches).

Markers per cell, probe **dev** (probe **cell** in brackets where it differs: the small pre-driver devices of
PBMUX / PWE then also count as ESD devices):

| rule (value) | PAR | PAR_5 | PBMUX | PWE | VDD1A | VDD1 | VDD3 | VDDIO3 | VSSIO3 | VSS1A |
|---|---|---|---|---|---|---|---|---|---|---|
| ESDN_1_SEDP_1 (src CT in AA >= 0.15) | 6498 | 6498 | 0 (6890) | 0 (1129) | 0 | 0 | 0 | 0 | 0 | 0 |
| ESDN_2_ESDP_2 (src CT to gate >= 0.15) | 6498 | 6498 | 0 (1895) | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| ESDN_3 (L >= 0.5) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| ESDP_3 (L 0.4 .. 0.5) | 72 | 72 | 0 (8) | 176 | - | 0 | 0 | - | - | - |
| ESDN_4_ESDP_4 (SAB over gate >= 0.05) | 20 | 20 | 0 | 84 | 40 | 38 | 38 | 40 | 40 | 40 |
| ESDN_5_ESDP_5 (window to gate >= 1.29) | 0 | 0 | 64 | 176 | 0 | 152 | 152 | 0 | 0 | 0 |
| ESDN_6 / ESDN_7 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| ESDN_8_ESDP_8 (AA encloses window >= 1) | 152 | 152 | 128 | 336 | 160 | 152 | 152 | 160 | 160 | 160 |
| ESDN_9 (ESD1 to gate >= 0.4) | 0 | 0 | 0 | 0 | 0 | 80 | 80 | 0 | 0 | 0 |
| ESDN_10 (AA encloses ESD1 >= 0.4) | 80 | 80 | 64 | 160 | 160 | 160 | 160 | 160 | 160 | 160 |
| ESDN_11 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| ESDN_12 (N finger 30 .. 40) | 40 | 40 | 48 (234) | 80 (226) | 80 | 40 | 40 | 80 | 80 | 80 |
| ESDP_9 (P finger 30 .. 40) | 36 | 36 | 64 (346) | 88 (246) | - | 36 | 36 | - | - | - |
| ESDN_13_R / ESDP_10_R (totals) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SAB_S_4 / SAB_S_6 | unchanged | | | | | | | | | |
| SAB_S_5 | 0 (was 40 .. 168 per cell) | | | | | | | | | |

Reading: the vendor devices meet the electrically important dimensions (L, 1.3 um ballast in the clamps,
ESD1 spacing to gate except VDD1 / VDD3, totals) but not the "drawing" rules ESDN_4 / 8 / 10 / 12. With
SAB_S_4 still firing on the abutting SAB in any case, the v1 cells were evidently not drawn for the current
ESD rule set (or the foundry waives them); for our own cells the rules, not the vendor geometry, decide.
ESDN_1 / 2 in PAR / PAR_5 come from the gate-to-rail PMOS (paired gates 0.27 um apart, contact 0.09 um from
the gate).

## 3. Structure of the vendor ESD devices (measured) and ics55io

Measured with `esd_v1/measure.py` (gate = AA AND PO; drain = diffusion with ESD1 or SAB; distances along the
channel), totals and the circuit from the vendor CDL (`ICSIOA_N55_3P3.cdl`). Poly resistor values from
`re_ppo_sab_2t` (725.7 ohm/sq). The gate L of all big devices is the drawn poly width.

### 3a. Vendor v1, per device type

| parameter | rail clamp NMOS (VDDIO3, VSSIO3, VDD1A, VSS1A) | VDD1 / VDD3 NMOS | pad / analog NMOS (PAR, PAR_5) | XIN / XOUT NMOS (PWE) | digital pad NMOS (PBMUX) |
|---|---|---|---|---|---|
| function | 2 x NMOS VDDIO->VSSIO (VDDA->VSSA), gate via 8.4 kohm to VSSIO, 200 um2 p+/nw diode on the gate node | VDD->VSSIO, gate 8.8 kohm to VSSIO | PAD->VSSA, gate 5.4 kohm to VSSA | PAD->VSSIO, gate held low by a tie-off NMOS | 160 um GGNMOS (gate 21.8 kohm to VSSIO) + 8 stacked driver legs of 20 um on PAD |
| fingers x W | 2 blocks x 20 x 25 um | 20 x 25 um | 20 x 25 um | 2 x 20 x 26 um | 24 x 20 um in one block (16 on PAD) |
| total W | **1000 um** per cell | 500 um | 500 um | 520 um per pad | 320 um on PAD (480 drawn) |
| L | 0.5 (VSSIO3 0.6) | 0.5 | 0.5 | 0.5 | 0.5 |
| drain length (gate to gate) | 3.29 | 3.25 | 3.29 | 3.29 | 4.01 (legs) / 5.81 (GGNMOS) |
| SAB on drain | abuts the gate (0 overlap), 1.3 um, window 0.69 | abuts, 1.28 | abuts, 1.3 | abuts, 1.3 | 0.36 silicide next to gate, then 1.3 / 2.2 um SAB; window 0.69 |
| silicided window to gate (ballast) | **1.30** | 1.28 | 1.30 | 1.30 | 1.66 / 2.56 |
| drain CT to gate | 1.60 | 1.58 | 1.60 | 1.60 | 1.96 / 2.86 |
| ESD1 on drain | 2.19 wide, 0.55 from gate, 0.355 from AA end | 2.57 wide, 0.34 from gate | 2.19, 0.55 | 2.19, 0.55 | 2.19 / 3.99 wide, 0.91 from gate |
| source length / CT to gate / CT to AA end | 1.24 .. 1.29 / 0.55 .. 0.6 / 0.555 | 1.26 .. 1.33 / 0.55 / 0.555 | 1.24 .. 1.29 / 0.55 / 0.555 | same / 0.765 | 0.3 .. 0.98 / 0.24 .. 0.34 / 0.655 |
| edge diffusions | source / source | source | source | source | source |
| guard ring (AA edge to ring) | P+ ring 2.0 um | P+ 3.0 um | P+ 2.0 um | P+ 1.0 um | P+ 1.0 um |

| parameter | VDD1 / VDD3 PMOS | PAR / PAR_5 PMOS | PWE PMOS | PBMUX PMOS |
|---|---|---|---|---|
| function | VDD->VDDIO, gate = source = VDDIO | PAD->VDDA, gate = VDDA | PAD->VDDIO, gate held high | 16 stacked driver legs of 20 um on PAD |
| fingers x W, total | 18 x 25 = 450 um | 18 x 25 = 450 um | 2 x 22 x 20 = 440 um per pad | 32 x 20 = 640 drawn, 320 on PAD |
| L | 0.5 | 0.65 | 0.65 | 0.4 |
| ballast (window to gate) / drain CT to gate | 1.255 / 1.555 | 1.66 / 1.96 (0.36 silicide + 1.3 SAB) | 0.45 / 0.75 (SAB 0.45 on one side only) | 0.91 / 1.21 (0.36 + 0.55 SAB) |
| ESD1 | none (as the DRM) | none | none | none |
| ring | N+ ring 0.8 um, P+ 4.6 um | N+ 0.8, P+ 4.6 | N+ 1.68, P+ 5.48 | N+ 1.0, P+ 4.6 |

Diodes and resistors (CDL; stripes measured 2 um wide under the DIODE marker):

| cell | element | size |
|---|---|---|
| VDDIO3 / VSSIO3 / VDD1A / VSS1A | gate-node diode p+/nw 1.2 V lvt, 2 per cell | 10 x 20 um2 (2 x 10 um stripes), PJ 24 um each |
| VDD1 / VDD3 | same, 1 per cell | 10 x 20 um2 |
| VSS1 / VSS3 (no MOS) | back-to-back VSS<->VSSIO (1.2 V lvt p+/nw): 10 x 37.6 um2 and 10 x 22.7 um2; n+/pw to VDDIO 10 x 54.6 um2, to VDD 10 x 35.1 um2 | stripes 2 x 10.3 / 17.1 / 15.9 / 24.8 um |
| CUT | domain cut, 8 x (4 x 29.6 um2, PJ 42.45) 3.3 V p+/nw diodes, back-to-back VSSA<->VSSIO, VDDA<->VDDIO | |
| PAR / PAR_5 | PAD->A series poly: 0.42 sq = 303 ohm (PAR), 0.005 sq = 3.7 ohm (PAR_5) | |
| PBMUX | PAD->A 1 sq = 726 ohm (input), no pad diodes | |
| gate resistors | 8.4 / 10.6 kohm (rail clamps), 8.8 / 11 kohm (VDD1/3), 5.4 / 10.9 kohm (PAR), 21.8 kohm (PBMUX GGNMOS); DRM 4.4 recommends 2 kohm | |

Clamps per pad cell: VDDIO3, VSSIO3, VDD1A, VSS1A: 2 NMOS blocks (1000 um); VDD1 / VDD3: 500 um N + 450 um P;
PAR: 500 N + 450 P; PWE: 520 N + 440 P per pad (2 pads); PBMUX: 320 N + 320 P on the pad; VSS1 / VSS3:
diodes only. Every supply pad of the ring carries its own clamp (distributed clamping, DRM 4.11).

### 3b. Side by side with ics55io (`ESD_LATCHUP_REVIEW.md`, measured with the same script)

| parameter | vendor v1 | ics55io | DRM rule |
|---|---|---|---|
| rail clamp type | snapback NMOS (gate to rail via ~8 kohm) with ESD implant + SAB ballast | RC-triggered active NMOS (tau ~1.1 us), no ballast | none (guide 4.4: gate via 2 kohm) |
| rail clamp width per supply cell | 1000 um (2 x 20 x 25) | 757 um (4 x 43 x 4.4) | ESDN_13_R >= 150 |
| unit finger W | 20 .. 26 um | 4.4 (N) / 6.66 (P) | 30 .. 40 (ESDN_12 / ESDP_9) |
| L | 0.5 (N), 0.4 .. 0.65 (P) | 0.5 | N >= 0.5, P 0.4 .. 0.5 |
| drain CT to gate | 1.6 (clamp) .. 2.86 | 0.51 | (window >= 1.29 + 0.21) |
| silicided window to gate (SAB ballast) | 1.3 (N clamp), 0.45 .. 1.66 (P) | none | >= 1.29 (ESDN_5) |
| SAB over gate | 0 (abuts) or -0.36 (gap) | none | >= 0.05 (ESDN_4); 0.06 exactly for the SAB_S_4 waiver |
| ESD implant | NMOS drains, 2.19 wide, 0.55 from gate, 0.355 inside AA | none | >= 0.4 to gate and inside AA |
| source CT to gate / to AA end | 0.55 / 0.555 | 0.03 .. 0.24 / 0.03 .. 0.085 | >= 0.15 / >= 0.15 |
| edge diffusion | source everywhere | drain on 43 / 15 finger arrays | source (guide 4.5) |
| guard ring distance NMOS (P+) | 1.0 .. 3.0 um | 0.63 um inner P+, N+ 2.06 | ring required (4.7) |
| guard ring distance PMOS (N+) | 0.8 .. 1.68 um | 0.61 .. 0.63 um | ring required |
| pad NMOS / PMOS on a digital pad | 320 / 320 um (20 um fingers, part gate-off GGNMOS) | 8.8 / 26.6 (4 mA) .. 66 / 200 (30 mA) | >= 150 / >= 300 (ESDN_13_R / ESDP_10_R) |
| analog pad | 500 N + 450 P, 303 ohm series | 88 N + 266 P, 726 ohm + secondary diodes | |
| pad diodes | none in PBMUX (drain junctions) | 70 um2 / 116 um perimeter per direction | |
| VSS <-> VSSIO | back-to-back 376 / 227 um2 | one direction only | |

## 4. Conclusions and proposal for ics55io

**What the deck requires:** nothing is checked unless ESDIOE is drawn. Drawing ESDIOE over a device makes it
an "ESD device" and the full ESDN / ESDP set applies; it is also the only way to put SAB on or next to a gate
legally (SAB_S_4 / SAB_S_5 / SAB_R_2 waivers). So any SAB-ballasted device in ics55io **must** carry ESDIOE, and
then must meet all ESDN / ESDP rules; unballasted devices (today's) can stay without ESDIOE and remain
rule-neutral.

**Rule-derived (usable without restriction):** finger W 30 .. 40 um; L 0.5 (N), 0.4 .. 0.5 (P); SAB over the
gate exactly 0.06 um (ESDN_4 >= 0.05 and the SAB_S_4 waiver at 0.06); silicided drain window >= 1.29 from the
gate; drain CT >= 0.21 inside the window; window >= 1 um inside the drain AA ends (ESDN_8); SAB >= 0.21 from
AA; ESD1 >= 0.4 from gate and >= 0.4 inside the drain AA, never over poly, W / S >= 0.47, area >= 0.6; source
CT >= 0.15 to gate and AA edge; totals >= 150 um N / 300 um P per drain net; source or bulk at the array edges;
P+ ring around ESD NMOS, N+ ring around ESD PMOS; gate tie ~2 kohm (guide). Minimum drain from these:
2 x 1.29 + 0.09 + 2 x 0.21 = 3.09 um.

**Vendor measurements (parameters only; licensing caution):** the v1 GDS is vendor IP. Using a few
dimensions as a sanity reference is fine, copying the layout or its exact topology is not; we draw from the
rules and keep only numbers that the rules also allow. Reference values: 1.3 um ballast, 0.69 um window,
3.29 um drain, ESD1 2.19 um at 0.55 um, 1.24 .. 1.29 um source, P+ ring 2 um, 1000 um NMOS per supply cell,
~320 / 320 um on a digital pad, every supply pad with its own clamp. The vendor's own 25 um fingers, abutting
SAB and 0.355 um ESD1 inset violate the current rules: do **not** copy them.

**Needs foundry data:** whether ESD1 (and the ESD rules) apply to the v2 OD devices `nmod3p3_lp` /
`pmod3p3_lp` that ics55io uses (the v1 cells use the TG `nm3p3_lp` devices; the deck uses the same ESDN values
for IO=1833 and 1825, but the implant recipe is process specific); TLP data (Vt1, Vh, It2 per um) of the ballasted
ESD NMOS with and without ESD1, and of the 1.2 V diodes; whether ESDIOE is mandatory at sign-off and whether
the v1 violations (ESDN_4 / 8 / 10 / 12) are waived; CDM guidance; the clamp width needed for 2 kV HBM.

**Proposal (keeps the blocks swappable):**

1. One parametrised ESD MOS array in the generator (`ics55io/io.py`): `EsdMosArray(type N|P, nfingers (even),
   W=30, L=0.5|0.45, ballast=1.3, window=0.69, esd_implant=True|False, ring=P+|N+ @ 2.0 um)`, drawn
   with ESDIOE over the array and its ring, source diffusions at both ends, SAB overlapping each gate by 0.06,
   ESD1 (NMOS only) 0.55 from the gate and >= 0.4 inside the AA ends (e.g. 2.19 x (W - 0.8)), window ending
   1 um before the AA ends (W 30 -> window 28 um). Ports: `d`, `s`, `g`, `bulk`; one subcircuit per variant in the
   CDL, device `nmod3p3_lp` / `pmod3p3_lp` (no LVS change). Pitch ~2.8 um per finger (drain 3.29, source 1.24
   with CT 0.55 from gate, L 0.5).
2. Rail clamp block `Clamp_ESD_N(nf)`: keep the existing RC trigger (tau 1.1 us, inverter) as a separate block
   and drive the gate of an `EsdMosArray N` with 2 x 18 fingers x 30 um = **1080 um** (>= the vendor's 1000 um,
   about 54 x 72 um with rings); the same footprint can be built as a plain unballasted array (today's design)
   by a switch, so the clamp choice stays one parameter. Place one per IOVDD and VDD supply cell and in the
   IOVSS / VSS cells too (the vendor clamps in every supply cell).
3. Output drivers: pull-down = `EsdMosArray N` with >= 6 fingers x 30 um = 180 um on the pad (ESDN_13_R
   >= 150), pull-up = `EsdMosArray P` with 10 fingers x 30 um = 300 um (ESDP_10_R >= 300); drive strength is set
   by how many fingers the pre-driver drives, the rest are gate-tied off (NMOS gate to IOVSS, PMOS gate to IOVDD,
   ~2 kohm poly), as in the vendor PBMUX (160 um GGNMOS + 160 um driver). Then the 4 mA and 30 mA cells have the
   same ESD footprint, and the input / analog cells can reuse the gate-off array as their pad clamp.
4. Keep the pad diodes and the secondary 726 ohm / diode stage (rule-neutral) until TLP data say otherwise;
   add the missing VSS -> IOVSS diode (vendor: back-to-back 376 / 227 um2).
5. Cell height: 30 um fingers do not fit the current 4.4 / 6.66 um rows (`draw_trackconn` asserts above
   6 um); this needs a new row plan in the generator (clamp region ~75 um high instead of ~20 um), so it is a
   generator project, not a patch. Until foundry data confirm ESD1 for the OD devices, build with
   `esd_implant=False` and ESDIOE + SAB ballast (rules still apply, ESDN_9..11 then vacuous), and keep the
   current unballasted variant as the fallback.

## How to reproduce

```bash
S=/opt/ext/claude-scratch/v1esd   # GDS unpacked from icsprout55-pdk/ICsprout_55LLULP1233_IO_251013_gds.tar.bz2
flock /opt/ext/claude-scratch/heavy.lock hacking/io_gen/esd_v1/run_asdrawn.sh   # whole deck, both tools
python3 hacking/io_gen/esd_v1/probe.py $S/v1.gds $S/probe_dev.gds dev           # in the tools container
flock /opt/ext/claude-scratch/heavy.lock hacking/io_gen/esd_v1/run_probes.sh    # ESD / LU / SAB / PO_L rules
python3 hacking/io_gen/esd_v1/attr.py $S/asdrawn                                # per-cell counts
python3 hacking/io_gen/esd_v1/measure.py $S/v1.gds P65_1233_VDDIO3,P65_1233_PBMUX 8   # tools container
```
The run scripts use `scripts/cal_chipoff_rec.svrf` = the expanded runset with `CHIPEDGE_CHECK NO` and
`OPEN_RECOMMENDED_ON YES`.
