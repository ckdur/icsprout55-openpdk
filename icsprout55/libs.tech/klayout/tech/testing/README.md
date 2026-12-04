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

- `--tests drc_abut_9TSVT,lvs_io` run a subset
- `--update` overwrite the golden files with the current results
- `--run-dir DIR` output directory (default `run/`, ignored by git)

A change is printed as `RULE: old -> new markers` (DRC) or
`CELL: old -> new status` (LVS) and the run exits with code 1. After adding
or fixing rules, review the differences and then rerun with `--update`.

## Testcases

| Name | Input | How |
|------|-------|-----|
| `drc_stdcell_9T{S,H,L}VT` | `ICsprout55_9T*VT_basic.gds` | the vendor container cell as is (cells apart) |
| `drc_abut_9T{S,H,L}VT` | cells of each library | `wrap_lib.py`: abutted rows, alternately mirrored, `FILL4` of the library |
| `drc_io` | `IC055L_GPIO3P3V_CDG_6M_0901.gds` | the 39 cells in a grid under `ALL` |
| `lvs_stdcell_9T{S,H,L}VT` | GDS + CDL | all cells under `ALL`, `tapless=true` |
| `lvs_io` | IO GDS + CDL | one run per cell, implicit supply nets |
| `drc_ics55io` | `ics55io/gds/ics55io.gds` (generated IO library, experimental) | the 23 cells in a grid under `ALL`, `-rd IO=1825` |
| `lvs_ics55io` | ics55io GDS + CDL | one run per cell, `-rd IO=TGOX_25`, no implicit nets |
| `ant_vehicle` | `antenna/ant_test.gds` (15 antenna cases) | `ics55_antenna.drc`; golden = what Calibre reports |
| `ant_stdcell_9TSVT` | SVT cells, abutted | `ics55_antenna.drc` (no findings) |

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

LVS IO: each cell with a schematic is run as its own top cell with
`-rd implicit_nets="VDD VSS VDDD VSSD POC"`. **The IO GDS of ICS55 v2 has no active (AA 2/1) and no
drawn gate poly (41/1) layers** (the former IO GDS had both), so no transistor can be extracted. KLayout
then reports "Netlists match" for nothing; the runner records such a cell as `no_layout_devices`, never
as a match. Only the 10 cells without devices "match". The IO cells cannot be verified by LVS (or by
the front end DRC rules) with this GDS.

## Known baseline results

### DRC

`ics55.drc` is generated from the Calibre deck (`hacking/svrf2klayout`) with the Calibre values and the
complete rule set; nothing is relaxed or waived. Markers of the goldens (KLayout deep mode):

| Testcase | Markers | Rules | Largest contributors |
|----------|---------|-------|----------------------|
| `drc_stdcell_9T{S,H,L}VT` | 24033 / 24034 / 24034 | 13 / 14 / 14 | LU_S_2_NTAP 12532, LU_S_2_PTAP 10774, NW1_R_1 717, density minima (identical to Calibre per marker, `golden/README.md`) |
| `drc_abut_9T{S,H,L}VT` | 23024 (SVT); HVT / LVT goldens still 23167 (update run stopped, see `golden/README.md`) | 8 | LU_S_2_NTAP 11794, LU_S_2_PTAP 10406, NW1_R_1 819, density minima |
| `drc_io` | 156426 | 29 | CT_EN_1 146121, CT_S_2 9793, NW1_R_1 249 |
| `drc_ics55io` | 53 | 19 | NW1_R_1 18 (wells of the standalone Corner / fillers, tapped by the ring neighbours in a pad ring), density minima / gradients (`*_D_*`) |

- Standard cells: only latch-up (`LU_S_2_*`, the wrapped cells have no taps), untapped wells
  (`NW1_R_1`) and density minima (`*_D_*_min`, not a filled chip).
- IO: `CT_EN_1` (a contact without metal 1 and AA or poly under it) is the missing front end layers
  described above; `CT_S_2` and `NW1_R_1` are presumably affected too (nets and wells without the
  front end). The rest are small shapes of the narrow filler cells and density.

Agreement with Calibre 2012.2 (2026-11-27, flat runs of both tools): on `drc_abut_9T{S,H,L}VT` and `drc_io`
every one of the 712 rules matches in the sense that each marker of one tool overlaps a marker of the
other (counts differ for `CT_EN_1`, `NW1_R_1` and `MET1_D_3` on the IO). On the `adpll_gen` layout
(routed 9-track block) the markers are identical per rule (density, `CHIPEDGE_EN_1`). The goldens are
deep mode runs; since 2026-12-04 the `drc_stdcell_9T*` and `drc_abut_9TSVT` goldens are verified per marker against Calibre (`golden/README.md`).

2026-12-04 (`results/status_2026-12-04.md`, flat, Calibre vs KLayout vs Magic / Netgen): identical on
`drc_abut_9TSVT`, `drc_ics55io`, `demo_counter`, `adpll_gen` and in LVS verdict on every 9TSVT cell. The
`drc_stdcell_9TSVT` container cell differs on `LU_S_2_PTAP`: Calibre has 10774 markers, KLayout 10734.
The cause is `SIZE ... STEP ... BEVEL` (BEVEL is ignored). Calibre LVS of 4 ics55io pad cells is INCORRECT
with the default `SOFT_CHECK TRUE`: their `iovss` is split and joined only through the substrate. The KLayout
deck makes `SCONNECT` a hard connect, so it matches. The pad ring of `demo_chip` is CORRECT in Calibre.

### LVS

9-track: all 711 cells with devices match in each of SVT / HVT / LVT (the 8 `FILL*` cells have none).
IO: see above (10 trivial matches, 29 `no_layout_devices`).
ics55io (`lvs_ics55io`, the 23 library cells of `ics55io/cell_list`): all match; the 15 IO pad cells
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
