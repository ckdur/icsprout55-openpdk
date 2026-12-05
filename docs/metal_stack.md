# ICS55 metal stack (ICsprout 55LLULP 1P6M, 5 thin metals + 1 top metal + RDL)

Fixed to the Calibre runset default: **6 metals, 1 top metal** (M1-M5, T4V2, T4M2) plus the aluminium RDL.
Source of the numbers: tech LEF `N551P6M_ecos.lef` (routing), StarRC ITF `TYP` (thickness, sheet resistance,
via resistance), `hacking/layermap` (GDS layers).

| LEF layer | ITF name | Dir | Pitch (um) | Min width (um) | Thickness (um, typ) | R_sheet (ohm/sq) | GDS layer/datatype |
|---|---|---|---|---|---|---|---|
| MET1 | M1 | H | 0.2 | 0.09 | 0.18 | 0.1122 | 81/1 |
| MET2 | M2 | V | 0.2 | 0.10 | 0.21 | 0.0914 | 82/1 |
| MET3 | M3 | H | 0.2 | 0.10 | 0.21 | 0.0914 | 83/1 |
| MET4 | M4 | V | 0.2 | 0.10 | 0.21 | 0.0914 | 84/1 |
| MET5 | M5 | H | 0.2 | 0.10 | 0.21 | 0.0914 | 85/1 |
| T4M2 | TM | V | 0.8 | 0.40 | 0.90 | 0.0239 | 103/1 (T4V2 cut 113/1) |
| RDL | RDL | H | 5.0 | 3.0 | 1.45 (LEF antenna value 1.595) | 0.0151 | 123/1 (RV cut 120/1) |

Cuts: CT (poly / diffusion to MET1, 0.09), VIA1..VIA4 (0.09, 2 ohm per cut in the ITF), T4V2 (MET5 to T4M2, 0.36,
0.25 ohm), RV (T4M2 to RDL, 3.0, 0.08 ohm). Contacts to poly / diffusion are 29-37 ohm per cut.

Notes
- The names differ per tool: the LEF / GDS use MET1..MET5 / VIA1..VIA4 / T4V2 / T4M2 / RV / RDL, the ITF and the
  xRC rule files use M1..M5, V1..V4, TV, TM, RV, RDL. `generate_rcx_rules/` and `hacking/kpex/` map between them.
- The default LibreLane flow routes MET1..MET4 (`RT_MIN_LAYER` / `RT_MAX_LAYER`); MET5 carries the PDN
  (horizontal), MET4 the vertical PDN stripes, MET1 the std cell rails. T4M2 / RDL are used by the pad ring only.
- Wire R / C corners: ITF `TYP`, `RCworst`, `RCbest`, `Cworst`, `Cbest` (see `generate_rcx_rules/README.md` and
  `hacking/kpex/README.md`). All geometry is scaled by the ITF half node shrink (0.9 on drawn dimensions).
- Metal density, fill and the antenna rules are in the Calibre runset (`pv/DRC`), see CLAUDE.md WP4 / WP2.
