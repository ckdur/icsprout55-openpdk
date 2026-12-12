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

2026-12-07 (uncommitted): full `demo_chip` flow with the rebuilt ics55io views (ESD arrays, power-on control,
IOPadIn array), run `demo_chip/runs/ics55io_esd`, every step on: 0 route DRC / antenna / power grid, Netgen +
KLayout LVS match, Magic DRC 0, KLayout antenna 0 (Calibre antenna runset on the final GDS 0, OpenROAD 0), KLayout
DRC 0 (deep in the flow 35.6 min / 3.5 GB; flat 37 min / 5.3 GB), density 29 (was 25: new IO cell AA, explained in
CLAUDE.md Known gaps), setup WS 8.47 ns (was 6.69: faster pad fall delay in the new liberty), hold 0.10 ns. Flat
KLayout DRC of the chip fits now: generator change in `hacking/svrf2klayout/svrf_runtime.rb` (one netter per
independent CONNECT group, `sv_split_netters`; big connectivity polygons registered as broken copies,
`sv_conn_layer`), decks regenerated (`FINAL=1 /opt/ext/claude-scratch/diffclose/regen.sh`) and copied to the fork,
regression drc_stdcell_9TSVT / lvs_stdcell_9TSVT / drc_ics55io / lvs_ics55io / ant_vehicle PASS. `demo_chip/config.yaml`
switched to flat KLayout DRC (`flat: "1"`, `jobs: "1"`), checked in LibreLane (step rerun `78-klayout-drc`:
37 min, 5.2 GB in an 8 GB container, 0 markers). Scratch: `/opt/ext/claude-scratch/chipfull`.

Open:
- Calibre full DRC deck on the new `demo_chip` GDS (`/opt/ext/claude-scratch/chipfull/chip_top.gds`) not re-run.
- Density minima at the die edge (ACT_D_1_min, 19.4 - 19.9 %): the outer strip of the new IO cells has little AA;
  fill under the bond pads or AA in the IO cells' outer strip would fix it (not done).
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

## Plan 2026-12-08 (density closure, approved by the user; one agent / one heavy job at a time; commit + push only after the user's OK)
1. ACT_D_3 agent (aab40a1cd8a59108b): filler cause check; else reduce the VDD rail clamp (stop and ask if the ESD estimate would fall below 1.5 kV) + cell-specific waiver.
2. 9-track poly density filler cells (vendor 9TSVT / 9THVT / 9TLVT and our ics55t9 / ics55t7), port of hacking/stdcell_fix/density_fill.py; install.sh, fork make openpdk, LibreLane FILL_CELLS; Calibre = KLayout, LVS no devices.
3. ics55_sealring.py flags (off by default): --poly-dummy-corner, --poly-dummy-edge, density target, --nodrc-density (draws NODRC over edge / corner windows; the vendor deck writes density markers `NOT INSIDE NODRC`; also has the global `Density_rules YES|NO`). Refuse with the fab-added-ring case (DRM 3.3.46.4); 712-rule parity on the test die must stay.
4. Deck option `-rd density_edge=skip|check` (default skip: drop windowed *_D_* markers touching SRINGBLK / corners), via the generator and LibreLane defines; parity scripts use `check`; document the Calibre deviation.
5. IO cells: wider tap gaps in IOPadVss / IOPadIOVss / Corner (more poly room, lower AA); rebuild, Calibre = KLayout, LVS 20/3, goldens.
6. One final demo_chip flow; report density with skip and check; expect only accepted edge / corner / ring markers.
   Done 2026-12-08 (run `demo_chip/runs/final_fd`, demo_counter re-run as `runs/debug_ics` with FILLDENS, scratch `/opt/ext/claude-scratch/finalfd`): all checks 0 / match, setup / hold 8.47 / 0.10 ns, placement and nets identical to `ics55io_rc` (only fillers differ); density PO_D_2_min only: 218 windows check (Calibre full deck: the same 218, nothing else) / 154 skip; 64 ring, 129 IO only, 24 IO + core ring gap, 1 core / macro (500,500 at 19.3 %, was 21 core windows). Not only edge: the IO ring windows remain -> step 5.
   Step 5 done 2026-12-10 (run `demo_chip/runs/step5_final`, scratch /opt/ext/claude-scratch/step5b, NOT committed): PO_D_2_min 218 / 154 -> 0 / 0 (check / skip), Calibre full deck on the final GDS 0, KLayout DRC 0, Magic DRC 0, Netgen + KLayout LVS match, antenna / route / power grid 0, setup / hold 8.47 / 0.10 ns. Causes: ring / bond pad / gap / core windows = the filler (AA 1x1 and PO shared one lattice, AA took ~56 %): new AA 0.467 channel lattice + capped AA plan in ics55_fill.py (alone: 218 -> 105); the 105 IO windows = the IO cells (tap strips left ~40 % free for dummy poly): thinner strips (11 / 9 / 4.5 um, patch 0018), AA dummies and guard ring tie in post.py (io_gen README Step 10), goldens drc_ics55io 56 -> 49 (density only), lvs 20/3 unchanged. Also MnDUM_S_8 keep-out 0.4 -> 0.41 in the fill (6 M1DUM_S_8 in the intermediate run `step5_dens`, Calibre confirmed). Margin is small (lowest PO window 20.1 %).
7. Docs (CLAUDE.md, HANDOFF.md), tracker SYMBI-47 (SYMBI-97 has the poly-in-ring question), commit + push both repos after the OK.
Backlog / not in this plan: SYMBI-96, 97, 98, the 28 pattern differences.

## Plan for a future session: parasitic correlation against the vendor xRC decks (SYMBI-96)
Inputs (local only, gitignored, third-party licensed, never commit or publish): `hacking/decrypted_output/calibre_xrc/<corner>_rules.{C,R}.txt` for TYP / Cbest / Cworst / RCbest / RCworst (sha256 checked against `SHA256SUMS`; made by the user's `hacking/calibre_xrc_decrypt.py`, `regenerate.sh`; the decryptor itself is not to be extended by the assistant). Our side: `generate_rcx_rules/` (OpenRCX rules from the StarRC ITF + FasterCap), `icsprout55/libs.tech/kpex` (ITF corners), tech LEFs `_max/_min/_cmax/_cmin`.
1. Read the decks: list the models (rho-based drawn resistance per layer / via, capacitance model families: area, fringe, coupling, with the layer names XCALIBRATE__*) and map their layers to ours; write `docs/xrc_deck_summary.md` (no deck text copied, parameters only).
2. Resistance first: per layer sheet R and via R of each corner from rules.R vs our ITF / tech LEF numbers (table, % error).
3. Capacitance: evaluate the deck's models analytically on a set of canonical structures (single line, parallel pair at min/2x/4x space, crossover, line over/under plane, via stacks) and compare to OpenRCX (`rcx/ics55_*.rules`), kpex and FasterCap on the same structures; error per structure and corner.
4. Calibre xRC itself: check whether the plaintext decks run in the available Calibre (earlier the encrypted ones failed on Calibre 2012.2); if yes, full-cell correlation on std cells and demo_counter nets.
5. Corner mapping: our typ / rcworst / rcbest / cworst / cbest vs the vendor's five; fix systematic scale (e.g. the 0.9 half-node shrink, z stack) in the generators, regenerate rules, rerun the OpenSTA / kpex checks.
6. Report: error tables per corner, decide which STA corners use which extraction corner, update SYMBI-96, CLAUDE.md. Keep decks and any derived text out of git.

## STATE at 2026-12-08 evening (wrap-up, tokens low) - read this first
Committed and pushed (both repos, origin/main): steps 1-4 and 6 of the plan (ACT_D_3 fix with a smaller RC capacitor in IOPadIOVdd / IOPadVdd, IO tap strips + dummy poly, density aware ics55_fill.py, FILLDENS poly density filler cells for the five 9-track / generated libraries, seal ring flags, `-rd density_edge=skip|check`, final demo_chip flow `demo_chip/runs/final_fd`: every check 0 / match, setup / hold 8.47 / 0.10 ns). Decaps may be fewer (accepted by the user).
**UPDATE 2026-12-10: PO_D_2_min closed by step 5 (see plan item 5 above, run `step5_final`, uncommitted, waiting for the user's OK). The text below is the state before.** **Only open item: PO_D_2_min** (poly density incl. dummy, 100 um windows, step 50, >= 20 %). final_fd: 218 failing windows with `check` (= Calibre, identical), 154 with the default `skip`. By location: 64 outer ring windows (touch the seal ring; accepted, waivable, poly-free ring, SYMBI-97 question), 129 over IO cells / bond pads only (10.4-20.0 % PO, mean 14.7 %), 24 at the IO inner edge + the 55 um core ring gap (PDN metal only, no poly) + first core rows (11.5-17.3 %), 1 core / macro window (500,500) at 19.3 %. Lists: /opt/ext/claude-scratch/finalfd/win_fd_po.txt (scratch, may be gone; regenerate from final_fd with the density deck, `density_edge=check`).
**Next step (step 5, stopped before any repo edit; scratch /opt/ext/claude-scratch/step5):** the bond pads, the IO edge and the 55 um gap contain no active and no poly, so the KLAYOUT dummy fill (`icsprout55/libs.tech/klayout/tech/ics55_fill.py`, step 61-klayout-filler, run with `exclude_cells=^C4MIO_`; it already places ~67 k poly dummies on the chip) should fill them but leaves them at 10-20 %: find out WHY per area. Candidates: keep-outs (DMYBLK / PODUMB / LOGO / METBLK / NW1 related, `exclude_halo` 3 um around the excluded IO cells, pad cell block layers), the core-area / free-area logic (the gap is not a row), the per 10 um bin thinning to the PO target (0.30) on the shared AA / PO lattice. Method: per window free area before / after each keep-out on the pre-fill GDS (input of 61-klayout-filler of final_fd = output of 60-klayout-sealring), then fix the filler; the user's expectation is that the filler (NOT ICS55.FillInsertion, which only fills rows) covers those areas. Only if windows remain: IO cells (hacking/io_gen, `ICS55IO_DENS`): wider tap gaps in IOPadVss / IOPadIOVss / Corner, dummy poly in `C4MIO_Bondpad` (excluded in post.py now). Then a full demo_chip flow (~60 min) and report windows per location; goal: only the 64 outer ring windows (check mode) left = 0 with skip.
**Not done / Backlog (user accepted):** SYMBI-96 parasitic correlation (plan above, plaintext xRC decks are local and gitignored), SYMBI-97 vendor seal ring / NOSHRINK / poly in the ring, SYMBI-98 ESD assumptions / TLP, the 28 Calibre-vs-KLayout pattern differences, Calibre full deck on the newest GDS only for density (done: identical), Plane SYMBI-47 status (commented 2026-12-08, update again after step 5).
**Rules for the next session:** one agent and one heavy EDA job at a time (`flock /opt/ext/claude-scratch/heavy.lock`, docker --memory), commit / push only when the user says so, never push the fork's `github` remote, never decrypt Calibre files or extend the decryptor, no decrypted / vendor material in git, deck changes only through the generator.

## Completion criterion (user decision 2026-12-08)
The PDK is released as is, with its limitations and the unanswered foundry questions (SYMBI-96..98, generated libraries, pre-layout IO liberty, Magic coverage, 28 pattern differences, IO power-on pulse, no SRAM in the kit). **It is considered COMPLETE once two items are done: (1) the filler / PO_D_2_min density in the IO ring, bond pads and 55 um gap (next step above) [done 2026-12-10, `step5_final`, committed c8cea04], and (2) the RCX / parasitic correlation against the vendor xRC decks (plan "parasitic correlation", SYMBI-96) [done 2026-12-12, see below].**

**Parasitic correlation state (2026-12-12, committed locally, not pushed, fork not synced, tracker not updated):** Calibre xRC cannot run (Calibre 2012.2 too old for the 2020.2 decks, 2022.2 binary unlicensed), so the xRC capacitance / resistance models were evaluated directly (`hacking/xrc_correlation/`, `docs/xrc_correlation.md`). Resistance identical in all corners. Capacitance: TYP total C median per layer within +-1.5 %; the four other corners were off by up to -17 / +15 % because the generators ignored the ITF `CAPACITIVE_ONLY_ETCH`. Fixed: generators apply it, Cworst / Cbest / RCbest / RCworst re-solved (OpenRCX rules, `layers_rc.tcl`, kpex; tech LEFs carry resistance only and regenerate byte-identical; TYP outputs byte-identical). Now every corner: total C median within +-1.5 %, worst +-13 % (wide lines near MAXDISTANCE). demo_counter OpenRCX total C: Cbest 0.0274, RCworst 0.0300, typ 0.0312, RCbest 0.0326, Cworst 0.0384 pF (was 0.0286 / 0.0314 / 0.0312 / 0.0312 / 0.0365). Not covered: crossover / plane / via / device capacitance, full-cell Calibre extraction, foundry silicon data; which STA corner uses which extraction corner is unchanged (no STA corner uses cmax / cmin). Open: push + fork sync (rules, `layers_rc.tcl`, kpex) after the user's OK, SYMBI-96 update.
