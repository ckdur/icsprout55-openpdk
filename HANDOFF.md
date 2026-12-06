## Goal
Build out the ICS55 (icsprout55) OpenPDK so LibreLane + KLayout + Magic + Netgen + xschem/ngspice can replace the
vendor ECOS/Calibre flow, with KLayout as DRC/LVS signoff and Calibre as the validation reference. Session arc:
cancelled 7-track, made `ics55io` the default IO, rebuilt Magic DRC/netgen, fixed several real KLayout deck bugs
found by fuzzing against Calibre, built Magic+KLayout device generators (PCells) and an xschem analog kit, started
kpex (parasitic extraction) and RCX Cbest/Cworst corners, and added devices derived from the vendor Virtuoso PDK's
*readable* SKILL/CDF/DRC data (never copying vendor files into the repo).

## Current state
End of 2026-12-06. Committed and pushed earlier today (main repo up to `203408c`): KLayout deck `chip_level=on|off|auto`
switch for the 47 chip border / seal ring rules plus the new chip rules (SR_CORNER_1, CHIPEDGE_R_1, FRAME_R_1); seal
ring generator `ics55_sealring.py` with the vendor corner geometry, register frame and corner plate (identical to
Calibre on all 712 rules on a test die); `demo_counter` with `chip_level off` (a macro has no chip edge); ics55io ESD
and latch-up review (`hacking/io_gen/ESD_LATCHUP_REVIEW.md`). Fork `../icsprout55-pdk` synced with the v2 Makefile
(`make openpdk`) and pushed to `origin` as `8946a5b`.

Uncommitted in the main repo (working tree):
- Calibre-vs-KLayout gap closing in the generator (`svrf_runtime.rb`, new micro tests `tests/micro/*`, minimised
  difference windows in `tests/patterns/`): fuzz `tests/results/fuzz_rules.txt` now agree 402 / count-only 40 /
  differ 9 / not fired 261; 28 patterns still differ, mostly count-only region splitting (causes in
  `tests/patterns/README.md`; T4M2_S_1 / T4M2_W_1 are Calibre rounding, not fixable).
- WPE / LOD in the LVS deck: `-rd RC_EXTRACT=TRUE` gives SA / SB / SCA / SCB / SCC like Calibre's MOS_PRO
  (annotations, never in the verdict; flat only), verified on 14 devices with `tests/wpe/wpe_test.py`.
- Smaller `demo_chip` (0.9 x 0.9 mm, 16 ics55io pads, two counter macros, seal ring + fill): Netgen and full-chip
  KLayout LVS match (8.5 min, ~2.1 GB deep); KLayout DRC deep standalone 0 markers (39 min, `chip_level auto`) but
  7.3 GB peak in `CT_EN_4a_4b_4c`, OOM-killed inside the 8 GB LibreLane container; flat does not fit in 8 GB;
  KLayout antenna (flat) on the chip too slow (still running after 75 min, skipped).
- Vendor v2 IO `IC055L_GPIO3P3V_CDG` excluded from the PDK (decision below): removed from `install.sh`, the
  LibreLane config (`config.tcl` errors on any other `PAD_CELL_LIBRARY`), `libs.tech/librelane/IC055L_GPIO3P3V_CDG/`,
  `hacking/gds_order.py`, `hacking/io_verilog.py`, the `drc_io` / `lvs_io` testcases and goldens. Same in the fork
  (Makefile `install-io` / IO archive in `open-unzip`, `librelane/`, `scripts/gds_order.py`, `scripts/io_verilog.py`,
  README), uncommitted there too; upstream's own `make unzip` still fetches the IO GDS into `IP/IO`.
- SYMBI-96 (parasitic extraction correlation against foundry data) parked in Backlog by decision: accepted risk.

Open:
- `CT_EN_4a_4b_4c` memory on the pad contacts (ENC CT M1 OPPOSITE: 0.5 -> 5.5 GB alone) so the chip DRC fits the
  8 GB flow; KLayout antenna runtime on a full chip.
- ESD review fixes for ics55io (`ESD_LATCHUP_REVIEW.md`): SYMBI-91 power-on control, more rail clamps.
- Ask the foundry for the reference seal ring GDS (`SealRing_55nm_20231030_v1.1.gds`) and the NOSHRINK handling.
- 28 remaining Calibre-vs-KLayout patterns (mostly count-only).
- Commit the working tree in topic commits; sync the fork's klayout / docs after that; Plane tracker (SYMBI-47).

## Decisions
- Vendor 7-track std cells + old IO: deprecated, cancelled (SYMBI-27..33). Only 9-track (`ICsprout55_9TSVT_basic`,
  default) and generated libs (`ics55t9`/`ics55t7`) are tested going forward.
- `ics55io` (generated IO) is the **only** IO library (2026-12-06): the vendor v2 IO `IC055L_GPIO3P3V_CDG` is
  excluded from our PDK — its GDS has no active/poly layers, so neither LVS nor DRC is usable (SYMBI-94). The v1 IO
  `ICsprout_55LLULP1233_IO_251013` stays deprecated, untouched.
- SYMBI-96 parasitic correlation: parked in Backlog, accepted risk (no foundry correlation data).
- Magic DRC: 125 exact + 113 partial of 711 Calibre rules is accepted as "good enough" — **do not try to make Magic
  DRC fully Calibre-complete**, diminishing returns, KLayout stays signoff.
- All KLayout DRC/LVS deck fixes go in the *generator* (`hacking/svrf2klayout/*.py`, `*.rb`) and get regenerated —
  never hand-edit `ics55.drc`/`ics55.lvs`/`ics55_antenna.drc`.
- Device geometry/rules are derived from the Calibre DRC/LVS decks (which we can read), not from the vendor
  Virtuoso PDK's binary OA files (can't parse) — SKILL/CDF text in the vendor tree may be *read* for drawing method
  and parameter semantics only; nothing from the vendor PDK is ever copied into this repo.
- Calibre `#DECRYPT`/`#ENCRYPT` rule file encryption: **not to be reverse-engineered**, even with a licensed Calibre
  and licensed PDK access — this is an access-control circumvention question, not an interoperability one. Rejected
  explicitly by the user's own request and by me. Use StarRC ITF (plain text) as the independent RC reference instead.
- One heavy EDA job (KLayout/Magic/Calibre) at a time, with a container `--memory` limit — a past multi-job KLayout
  run got the user's other apps OOM-killed.

## Files
- `CLAUDE.md` — architecture/status doc for this repo; keep it in sync with major changes (uncommitted edits pending).
- `hacking/svrf2klayout/tests/patterns/`, `tests/wpe/` — remaining Calibre differences, WPE / LOD check (new).
- `hacking/io_gen/ESD_LATCHUP_REVIEW.md` — ics55io ESD / latch-up review and its open fixes.
- `hacking/svrf2klayout/` — KLayout DRC/LVS deck *generator*; `fuzz_drc.py` + `tests/micro/*`, `tests/device_vectors.py`
  are the verification harness; `tests/results/{fuzz_rules.txt,device_vectors.txt}` list remaining Calibre-vs-KLayout
  differences.
- `hacking/magic/`, `icsprout55/libs.tech/magic/ics55.tcl` — Magic device generators + DRC tech (generated by
  `gen_magic_tech.py`, don't hand-edit `ics55.tech`).
- `icsprout55/libs.tech/klayout/python/ics55_pycell_lib/` — KLayout PCell library.
- `icsprout55/libs.tech/xschem/`, `hacking/xschem/` — analog kit (symbols, testbenches, generators).
- `hacking/kpex/`, `icsprout55/libs.tech/kpex/` — kpex parasitic-extraction tech for ics55.
- `~/.claude/projects/.../memory/MEMORY.md` — prior session notes.

## Commands
```bash
cd /home/ckdur/Documents/SymbioticEDA/ics55/icsprout55-openpdk
git log --oneline -3; git status --short       # 203408c is HEAD (pushed); today's later work is uncommitted
cd ../icsprout55-pdk && git log --oneline -3    # 8946a5b is HEAD, pushed to origin (never push `github`)
make -n openpdk                                 # dry run of the fork install (no vendor IO)
# regression (in the asic-all container, one heavy job at a time):
cd /home/ckdur/Documents/SymbioticEDA/ics55/icsprout55-openpdk/icsprout55/libs.tech/klayout/tech/testing && python3 run_regression.py --tests drc_abut_9TSVT,lvs_ics55io
```
No failing command. The open items are the chip DRC memory and the antenna runtime, not a broken build.

## Constraints
- Never attempt to find/implement the Calibre `#DECRYPT` algorithm or decrypt `rules.C`/`rules.R` — refused twice
  already in this session, user and subagent both stopped on their own.
- Never push the sibling fork's `github` remote (`openecos-projects/icsprout55-pdk`) — that's upstream, read-only for us.
- Never hand-edit generated files: `ics55.drc`, `ics55.lvs`, `ics55_antenna.drc`, `icsprout55/libs.tech/magic/ics55.tech`.
- Don't run more than one heavy KLayout/Magic/Calibre job concurrently; use container `--memory` limits.
- Don't commit anything under `/opt/ext/claude-*` scratch dirs or decrypted vendor material into the repo.
