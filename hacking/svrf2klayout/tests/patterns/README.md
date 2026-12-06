# Remaining Calibre / KLayout DRC differences: minimal patterns

`patterns.gds` holds one cell per remaining difference, named by its rule. Each cell is a fuzz window
(`fuzz_drc.py`, seed 11) minimised by shape removal. A shape stays only if removing it makes the
difference go away. The source window of each cell is in `patterns.json` (`fuzz_window`); the
coordinates are in um.

```bash
make            # patterns.gds, KLayout (flat, only these rules), Calibre (". 616cad"), table
make klayout DRC=/path/to/ics55.drc
make table      # markers of the cell's rule inside each cell, both tools
make clean
```

The table counts only the markers of the cell's own rule. `same` means the same count and every
marker within 5 dbu of a marker of the other tool (`compare.match`).

## Status (2026-12-06)

The deck in this tree reports all 28 patterns as differing. The fixes of 2026-12-06 removed the
other 82 of the 110 minimised windows (see `../../README.md`, "Verification status"). Each fixed
family has a test in `../micro`: `drawn_skew`, `opp_axis`, `abut_lo`, `corner_to_edge`,
`enc_coin`, `singular`.

| rule | pattern | Calibre | KLayout | cause | fixable? / status |
|---|---|---:|---:|---|---|
| AADUM_S_4 | two ACTI and two ACTDMI boxes. The ACTDMI pieces are 0.105 um apart, with ACTI in between. | 3 | 2 | Two-layer EXT. Calibre reports the spacing ACTDMI to ACTDMI separately from the parts measured past the ACTI polygon. KLayout merges these into one region. | Open. The pair selection behind other polygons is not understood. |
| AADUM_S_5 | ACTDMI square between POLYI boxes | 1 | 2 | Calibre merges the corner pair and the side pair into one region. KLayout keeps two, one of them a pair shielded behind a perpendicular edge. | Count-only (same area). Open. |
| ACT_EN_2 | ACTI on a 20 nm NW1 sliver at the NW1 edge, with PP | 3 | 1 | Enclosure at an AA corner on a sliver. Calibre also reports the sliver and the corner piece. | Open (sliver geometry, never in real layouts). |
| CT_EN_3a_3b_3c | contact bar crossed by the edge of the enclosing layer | 6 | 4 | Calibre adds 5–10 nm corner triangles where a layer-2 edge crosses the cut edge (OVERLAP / crossing pairs). KLayout reports only the main pairs. | Count-only (same location). Not fixed: KLayout has no output for crossing pairs. |
| CT_W_2 | contact bar with 45 degree joints | 3 | 4 | Width regions at 45 degree joints. Calibre merges two of them, KLayout splits them. | Count-only. Open. |
| DNW_S_2a | two DNW polygons whose NOT CONNECTED spacing regions overlap | 1 | 2 | Calibre merges overlapping NOT CONNECTED regions of different polygon pairs into one result. `sv_conn_region` keeps one region per pair. | Count-only. Fixable by merging the per-pair regions per rule (not done: it changes many rules that agree now). |
| NW1_S_1 | 45 degree notch in NW1 | 2 | 0 | Notch spacing inside a 45 degree notch. Only Calibre reports it. | Open (pathological 45 degree geometry). |
| NW1_S_3 | NW1 pieces around a TGOX box | 1 | 2 | Calibre reports one region across the gap. KLayout reports two pieces split at the TGOX edge. | Count-only. Open. |
| NWresSTI_EX_1 | NW1RES overlapping two NW1 boxes | 2 | 1 | Calibre splits the extension region where the second NW1 starts. KLayout merges it. | Count-only. Open. |
| PO_W_2a | 45 degree poly notch | 1 | 0 | Width at a 45 degree notch. Only Calibre reports it. | Open (pathological). |
| RV_EN_1_2 | RV with a 5 nm jog of the enclosing metal | 6 | 4 | Corner and shielded pairs behind a 5 nm jog. Calibre reports two more. | Count-only. Open. |
| RV_EN_3_4 | RV crossed by a metal edge | 4 | 3 | Crossing triangle, the same cause as CT_EN_3a_3b_3c. | Count-only. Not fixed. |
| SAB_EX_1 | SAB over poly with jogs | 3 | 1 | Shielded / corner pairs behind a perpendicular edge. Calibre reports separate regions. | Count-only. Open. |
| SAB_S_5 | SAB between two POLY boxes | 2 | 1 | Calibre keeps the zero-width touch strip separate from the spacing region. KLayout merges them into one region. | Count-only. Open (the region merge differs from the cases fixed in `enc_coin`). |
| SRCK_11b | 45 degree via bar of the seal ring | 1 | 0 | 45 degree bar geometry. Only Calibre reports it. | Open (the seal ring generator draws no such bar). |
| SRCK_13b_13c | 45 degree via bar of the seal ring | 0 | 1 | The same geometry. Only KLayout reports it. | Open (as above). |
| T4M2_S_1 | 45 degree T4M2 shapes that merge | 0 | 1 | Off-grid intersection points when 45 degree shapes merge. Calibre rounds half up, e.g. (2018,2208). KLayout rounds to (2017,2207). This leaves a 1 dbu notch. | Not fixable (geometry kernel rounding). |
| T4M2_W_1 | the same | 0 | 1 | The same rounding. | Not fixable. |
| T4V2_EN_2_EN_3 | T4V2 crossed by a T4M2 edge | 4 | 2 | Crossing triangles (see CT_EN_3a_3b_3c). | Count-only. Not fixed. |
| T4V2_W_2 | T4V2 with 45 degree joints | 1 | 2 | Width regions at 45 degree joints (see CT_W_2). | Count-only. Open. |
| TG_EX_3 | PSUB octagon, TGOX strip | 2 | 1 | Calibre splits the region at the PSUB corner. KLayout keeps one region. | Count-only. Open. |
| TG_S_4 | two abutting TGOX boxes next to NW1 | 2 | 1 | Calibre reports the parts of the TGOX edge above and below the abutting box. KLayout reports one region over the whole edge. | Count-only. Open. |
| ULLD_EX_3a | chamfered ULLD over AA / poly | 3 | 2 | Calibre splits the region at the chamfer. KLayout keeps one. | Count-only. Open. |
| V1_EN_5a_5b | VIA1 bar crossed by a MET2 edge | 4 | 2 | Crossing triangles (see CT_EN_3a_3b_3c). | Count-only. Not fixed. |
| V2_EN_5a_5b | VIA2 crossed by a MET3 edge | 4 | 2 | The same cause. | Count-only. Not fixed. |
| V4_EN_5a_5b | 45 degree VIA4 bar crossed by MET5 | 4 | 2 | The same cause. | Count-only. Not fixed. |
| V4_S_1 | two 45 degree VIA4 bars | 1 | 0 | Spacing between 45 degree bar ends. Only Calibre reports it. | Open (pathological). |
| V4_S_3 | VIA4 box next to an octagonal VIA4 | 1 | 0 | Spacing to an octagon with zero-length (doubled) points. Only Calibre reports it. | Open (pathological). |

"Count-only" means both tools flag the same location, but they split or merge the result region
differently. A real layout gets a marker from both tools there.

"One tool only" (NW1_S_1, PO_W_2a, SRCK_*, T4M2_*, V4_S_1, V4_S_3) is a real difference. Every one
of them is on 45 degree geometry with 5 nm features: off-grid intersections, notches, or octagons
with doubled points.
