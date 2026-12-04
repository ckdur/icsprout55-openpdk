# Regression goldens

Written by `run_regression.py --update`. DRC / antenna goldens are KLayout **deep mode** results
(the regression runs the decks without `flat`), per rule: marker count and the count per cell or
neighbour pair of the wrapper (`summary.py`). LVS goldens: status per cell.

## How the DRC goldens were verified (2026-12-04)

Each marker of the deep run was expanded to the top cell and paired with the Calibre 2012.2 markers
of the same layout (`hacking/svrf2klayout/flat_markers.py LAYOUT KL.lyrdb CAL.db`, boxes equal
within 2 nm). Calibre ran the expanded vendor deck (`ICsprout_CalDRC_expanded.svrf`, defaults).

| golden | markers | per marker vs Calibre |
|---|---|---|
| `drc_stdcell_9TSVT` | LU_S_2_NTAP 12532, LU_S_2_PTAP 10774, NW1_R_1 717, 10 density minima | every rule identical |
| `drc_stdcell_9THVT` | as SVT + NVT3_A_1 1 | every rule identical |
| `drc_stdcell_9TLVT` | as SVT + NVT1_A_1 1 | every rule identical |
| `drc_abut_9TSVT` | LU_S_2_NTAP 11794, LU_S_2_PTAP 10406, NW1_R_1, 5 density minima | identical except NW1_R_1 (819 in the golden): deep mode writes the untapped wells of the outer filler rows per cell (924 pieces), Calibre one polygon per row (20); the flat run agrees with Calibre |
| `drc_abut_9T{H,L}VT` | **not yet updated**: still LU_S_2_NTAP 11860 / PTAP 10483 (deep, before the fixes). The `--update` run was stopped (host out of memory, another job); expected as SVT (11794 / 10406). Rerun `run_regression.py --tests drc_abut_9THVT,drc_abut_9TLVT --update` | not compared with Calibre |
| `drc_ics55io`, `drc_io` | see `../README.md` | flat runs compared with Calibre (status report) |
| `ant_*` | | `ant_vehicle`: what Calibre reports |

What the numbers are: `LU_S_2_*` = the source / drain edges farther than 35 um from a tap (the
library cells have no taps), `NW1_R_1` = untapped N-wells (recommended rule), `*_D_*_min` = density
minima (no fill). Calibre reports the same.

History of the stdcell / abut LU numbers: 10820 / 12611 (before 2026-12-04), 10819 / 12611 (BEVEL
sizing, deep), 10774 / 12532 now. The extra NTAP markers were edges split at cell boundaries (deep
edge outputs are merged now), the missing PTAP markers came from the deep constraint layer in the
bevelled `SIZE ... INSIDE OF` (`hacking/svrf2klayout/README.md`).
