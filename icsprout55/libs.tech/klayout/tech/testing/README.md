# ICS55 KLayout DRC / LVS regression

Runs `tech/ics55.drc`, `tech/ics55_antenna.drc` and `tech/ics55.lvs` on the vendor 9-track standard cells
(ICS55 v2) and the IO library and compares the results against the baselines in `golden/`:

- DRC: markers per rule and per cell
- LVS: match status per cell

The GDS and CDL files come from `icsprout55/libs.ref`, which is not tracked in git (`install.sh`).
The former testcases of the deprecated 7-track libraries and the former IO library were removed on
2026-11-27 (git history).

## Running

Inside the tools container (KLayout 0.30), about one hour for everything (the DRC
deck is the complete Calibre rule set; `hacking/svrf2klayout/regress.sh` is a
wrapper for the command below):

```
docker run --rm -v "$PWD":/work -w /work factory.symbioticeda.com/asic-all:dev \
    bash -lc 'cd icsprout55/libs.tech/klayout/tech/testing && python3 run_regression.py'
```

Options:

- `--tests drc_abut_9TSVT,lvs_ics55io` run a subset
- `--update` overwrite the golden files with the current results
- `--run-dir DIR` output directory (default `run/`, ignored by git)

Every DRC / antenna run passes `-rd density_edge=check` (Calibre semantics; the deck default
`skip` leaves out the density windows on a seal ring, a deliberate deviation; the testcases have
no SRINGBLK, so the results are the same either way).

A change is printed as `RULE: old -> new markers` (DRC) or
`CELL: old -> new status` (LVS) and the run exits with code 1. After adding
or fixing rules, review the differences and then rerun with `--update`.

## Testcases

| Name | Input | How |
|------|-------|-----|
| `drc_stdcell_9T{S,H,L}VT` | `ICsprout55_9T*VT_basic.gds` | the vendor container cell as is (cells apart) |
| `drc_abut_9T{S,H,L}VT` | cells of each library | `wrap_lib.py`: abutted rows, alternately mirrored, `FILL4` of the library |
| `lvs_stdcell_9T{S,H,L}VT` | GDS + CDL | all cells under `ALL`, `tapless=true` |
| `drc_ics55io` | `ics55io/gds/ics55io.gds` (generated IO library, experimental) | the 23 cells in a grid under `ALL`, `-rd IO=1825` |
| `lvs_ics55io` | ics55io GDS + CDL | one run per cell, `-rd IO=TGOX_25`, no implicit nets |
| `ant_vehicle` | `antenna/ant_test.gds` (15 antenna cases) | `ics55_antenna.drc`; golden = what Calibre reports |
| `ant_stdcell_9TSVT` | SVT cells, abutted | `ics55_antenna.drc` (no findings) |
| `drc_filldens_{9TSVT,9THVT,9TLVT,ics55t9,ics55t7}` | library GDS + `<lib>_filldens.gds` | `filldens_wrap.py`: every cell between `FILLDENS4`, as is and mirrored, `FILLDENS64/16/4` rows above / below |
| `lvs_filldens_*` | `<lib>_filldens.gds` + `.cdl` | one run per FILLDENS cell (no devices on either side) |

The antenna test layout is made by `hacking/svrf2klayout/tests/antenna/mk_antenna_test.py`
(also `run_calibre.py` / `compare.py` there to re-check it against Calibre).

The 9-track GDS holds its 719 cells in one container cell without shapes of its own;
`wrap_lib.unpack_container` removes it so the cells can be placed. `drc_abut_9TSVT` packs them into rows
that abut like a placed design (every other row mirrored so that rows share rail and implant edge, a
`FILL4` at each row end, a filler row below and above, every other cell mirrored left / right). KLayout
markers that depend on a neighbour are assigned by `summary.py` to the cell, or the pair `A|B`, they
overlap; `ALL` holds the rest. `wrap_lib.py --order reverse|shuffle=N` and `--no-flip` change the neighbours.

LVS standard cells: `lvs_wrap.py` places the cells in a grid (not touching) under `ALL` and writes a
matching schematic `.SUBCKT ALL` with one instance per cell. The cells have no taps, hence
`-rd tapless=true` (the extracted wells are tied to VSS / VDD); the separate well pins `VNW` / `VPW`
of the CDL are tied the same way (`tie_well_pins`). A placed design with tap cells is compared with
the pins as they are (the LibreLane `ICS55.KLayoutLVS` step).

The vendor ICS55 v2 IO library `IC055L_GPIO3P3V_CDG` is excluded from the PDK (decision of 2026-12-06)
and has no testcase any more (`drc_io` / `lvs_io` removed): its GDS has no active (AA 2/1) and no drawn gate
poly (41/1) layers, so no transistor can be extracted (KLayout reported "Netlists match" for nothing, the
runner records such a cell as `no_layout_devices`, never as a match) and the front-end DRC rules fire on
every contact (`CT_EN_1`, Calibre too). The only IO library is `ics55io`.

## Known baseline results

### DRC

`ics55.drc` is generated from the Calibre deck (`hacking/svrf2klayout`) with the Calibre values and the
complete rule set; nothing is relaxed or waived. Markers of the goldens (KLayout deep mode):

| Testcase | Markers | Rules | Largest contributors |
|----------|---------|-------|----------------------|
| `drc_stdcell_9T{S,H,L}VT` | 24033 / 24034 / 24034 | 13 / 14 / 14 | LU_S_2_NTAP 12532, LU_S_2_PTAP 10774, NW1_R_1 717, density minima (identical to Calibre per marker, `golden/README.md`) |
| `drc_abut_9T{S,H,L}VT` | 23024 (SVT); HVT / LVT goldens still 23167 (update run stopped, see `golden/README.md`) | 8 | LU_S_2_NTAP 11794, LU_S_2_PTAP 10406, NW1_R_1 819, density minima |
| `drc_filldens_9T{S,H,L}VT` / `_ics55t9` / `_ics55t7` | 50045 / 18609 / 14577 | 8 / 8 / 9 | LU_S_2_* and NW1_R_1 (no taps in the test layout), metal density minima (no metal); `ics55t7` also ACT_D_4_min (global AA of its cells). Exactly the markers of the same layout with the plain fillers (`--baseline`) minus its AA / PO density minima; Calibre the same rule set (2026-12-08, `hacking/stdcell_fix/README.md`) |
| `lvs_filldens_*` | 5 / 5 match | | no devices on either side |
| `drc_ics55io` | 49 | 18 | NW1_R_1 18 (wells of the standalone Corner / fillers, tapped by the ring neighbours in a pad ring), density minima / gradients (`*_D_*`; 2026-12-07: the ESD arrays changed the AA / M1 / PO density windows only; IOPadIn arrays, patch 0017: MET1_D_3 2 -> 4; 2026-12-08 tap strips + dummy poly, io_gen README Step 8: 54 -> 57, ACT_D_1_min 5 -> 4, ACT_D_3 2 -> 3, ACT_D_4_min 0 -> 1, MET1_D_1_min 3 -> 5, MET1_D_3 4 -> 3, PO_D_3 1 -> 2: the cells sit apart in the grid without fill; 2026-12-08 smaller RC trigger capacitor in IOPadIOVdd / IOPadVdd, io_gen README Step 9: 57 -> 56, PO_D_3 2 -> 1; 2026-12-10 thinner tap strips + AA dummies in the cells, io_gen README Step 10: 56 -> 49, MET1_D_1_min 5 -> 1, MET1_D_3 3 -> 0, PO_D_1_min 1 -> 0, PO_D_3 1 -> 0, PO_D_2_min 1 -> 3 (the unfilled cells apart in the grid), ACT_D_3 3 (other cell pairs)) |

- Standard cells: only latch-up (`LU_S_2_*`, the wrapped cells have no taps), untapped wells
  (`NW1_R_1`) and density minima (`*_D_*_min`, not a filled chip).

Agreement with Calibre 2012.2 (2026-11-27, flat runs of both tools): on `drc_abut_9T{S,H,L}VT` (and the
former vendor IO testcase) every one of the 712 rules matches in the sense that each marker of one tool
overlaps a marker of the other. On the `adpll_gen` layout
(routed 9-track block) the markers are identical per rule (density, `CHIPEDGE_EN_1`). The goldens are
deep mode runs; since 2026-12-04 the `drc_stdcell_9T*` and `drc_abut_9TSVT` goldens are verified per marker against Calibre (`golden/README.md`).

2026-12-04 (`results/status_2026-12-04.md`, flat, Calibre vs KLayout vs Magic / Netgen): identical on
`drc_abut_9TSVT`, `drc_ics55io`, `demo_counter`, `adpll_gen` and in LVS verdict on every 9TSVT cell. The
`drc_stdcell_9TSVT` container cell differs on `LU_S_2_PTAP`: Calibre has 10774 markers, KLayout 10734.
The cause is `SIZE ... STEP ... BEVEL` (BEVEL is ignored). Calibre LVS of 4 ics55io pad cells (3 since the IOPadIn ESD arrays of 2026-12-07) is INCORRECT
with the default `SOFT_CHECK TRUE`: their `iovss` is split and joined only through the substrate. The KLayout
deck makes `SCONNECT` a hard connect, so it matches. The pad ring of `demo_chip` is CORRECT in Calibre.

### LVS

9-track: all 711 cells with devices match in each of SVT / HVT / LVT (the 8 `FILL*` cells have none).
ics55io (`lvs_ics55io`, the 23 library cells of `ics55io/cell_list`): 20 match, IOPadIOVdd / IOPadVdd /
IOPadVss do not (split `iovss`, soft connection, as Calibre; IOPadIn matches since its ESD arrays, 2026-12-07); the 15 IO pad cells
with devices extracted (the 8 corner / filler / bond pad cells have none). The subcells are not run
alone: the generator's implant fix is drawn flat in each library cell, so a subcell by itself has no
NP / PP and no devices. Calibre (DRC, the same `IO=1825`) gives the same counts per rule on the cells
(`hacking/io_gen/README.md`).

## Tools

- `run_regression.py` the regression runner
- `wrap_lib.py <lib.gds> <out.gds> [FILLER] [--grid]` build the DRC wrapper layout
- `check_cells.py <lib.gds> CELL1,CELL2|all [--cdl lib.cdl] [--items N]` DRC (and LVS
  with `--cdl`) of a few cells in seconds, same abutted wrapper as the
  regression; for iterating on cell fixes
- `abut_check.py <lib.gds> [--tests half,nw,cross,verify]` every left / right side
  pair of a library (profiles of the shapes near each side, the real deck on
  the pairs, confirmed by placing real cells)
- `rowend_check.py <lib.gds> [cells|all] [--endcap CELL|none] [--cover both|above|below|none]
  [--exclude unusable.cells]` every cell alone at the edge of a row block: between two
  endcaps (default `FILLER1`) and with a filler row above / below, as the PDK closes the
  rows (LibreLane `ENDCAP_CELL`, `ENDCAP_HORIZONTAL_CELLS`); exit 1 on markers
- `summary.py <report.lyrdb>` DRC markers per rule and the cells they fall in
- `items.py <report.lyrdb> RULE1,RULE2 [n]` print DRC marker geometries of some rules
- `lvs_wrap.py <lib.gds> <lib.cdl> <out.gds> <out.cdl>` build the LVS wrapper layout + schematic
- `lvs_summary.py <report.lvsdb> [--all]` LVS match status per circuit
