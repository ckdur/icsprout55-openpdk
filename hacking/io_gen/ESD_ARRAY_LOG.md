# ESD array work log (2026-12-06/07)

Progress log of the ESD MOS array work in ics55io (task: ESD rules ESDN_* / ESDP_* / ESD_* must pass in
Calibre and KLayout; see V1_ESD_ANALYSIS.md section 4).

- 00:00 generator fetched (`./run.sh fetch`, work/ 1.4 GB); baseline library rebuilt in work/out/base.
- Design: c4m-flexio's clamp helper (`_helpers.clamp`) extended by patch 0015 instead of a separate
  block, so that every clamp user (drivers, analog clamp, RC rail clamp) gets the same ESD array.
- 00:40 patch 0015 + ics55io/esd.py: arrays build. Fits: N pad array 6 x 30 um, P 10 x 31 um,
  rail 28 x 38 um (one row each). Needed: iovdd / secondiovss tracks +5 um (N array 35 um tall +
  n diode above it), RC resistor 20 x 10 sq instead of 10 x 20 sq (same 200 sq), wider poly-to-ring
  space (NP_EN_3 / PP_EN_3), roff 9.5 um wide (SAB_EX_4_R for SAB > 10 um).
- KLayout DRC (flat, chip_level=off, OPEN_RECOMMENDED_ON=YES) on IOPadOut30mA / 4mA / IOVdd /
  Analog: no ESD*, LU*, SAB* marker; non-recommended rules only the density windows of the
  baseline; recommended rule set unchanged vs baseline (counts follow the contact count).
- Fallback `ICS55IO_ESD=0`: XOR 0 and identical CDL against the baseline on all 23 cells.
- Regression of the first full build: ACT_S_1 / MET1_S_1..3 x1 in IOPadIn / IOPadIOVss / IOPadVss
  (an iovss tap segment started 0.01 um above the left p diode after the track shift). Patch 0015
  now keeps 0.6 um between the diode and such a segment; clean.
- Functional sims (`sim/run_sim.py`, 276 runs, `sim_results_v4.md`): drive now matches the names
  (tt IOL / IOH 6.2 / 4.6, 18.5 / 18.5, 30.8 / 32.3 mA), input threshold unchanged, Hi-Z leakage
  11.6 nA worst. Liberty re-characterized (`views/mkviews.sh out/lib`), LEF cell sizes unchanged.
- ESD estimates (`sim/esd_sim.py`, ESD_ESTIMATES.md): final build identical to the first.
- Magic + netgen LVS (`hacking/magic/testing/lvs_lib.py ics55io`): 15 pad cells match, 8 empty.
- demo_chip dry run to the PDN with the new views: pad ring placed, PSM-0040 VDD / VSS connected.
- Regression (`regress.sh lib`, all cells + PadRow / PadRing): every pad cell DRC clean, fillers / corner
  NW1_R_1 as before; KLayout LVS: same 4 non-matching pad cells as the golden (iovss split, soft
  connect), negative controls fail, models ok.
- Calibre vs KLayout, whole deck flat, IO=1825, chip_level off, recommended rules on, 15 pad cells +
  PadRow: 751 rules, ESD* / LU* / SAB* = 0 in both on every cell; one difference per cell,
  V1_2a_R_2b_R (recommended) Calibre +10 markers on the frame vias at y 148 .. 167: identical on
  the baseline cells (514 / 504 on IOPadIOVss), not from the ESD work. Negative control
  (IOPadOut4mA, ESD parameters below the rules): ESDN_1/2/4/5/8/9/10/12, ESDP_9 fire, Calibre =
  KLayout marker for marker.
- Testing regression: lvs_ics55io 19 match / 4 do not (= golden); drc_ics55io 53 -> 52 markers,
  only density rules changed (ACT_D_1_max / MET1_D_1_max gone, ACT_D_3, MET1_D_1_min, MET1_D_3,
  PO_D_3); golden updated.
- Calibre LVS (calibre_lvs.sh, IO=TGOX_25): 11 pad cells CORRECT; IOPadIOVdd / IOPadVdd / IOPadVss /
  IOPadIn INCORRECT (iovss split, as before, README of testing/); standalone PadRing INCORRECT on
  port count only (8 vs 13; nets / instances equal), identical on the baseline ring.
- Not done: ERC 24-check comparison (scripts ready: /opt/ext/claude-scratch/esdarray/erc_chain.sh).
- IOPadIn arrays (patch 0017, `esd.in_arrays`, run work/out/padin): the gate-off 180 / 310 um pad arrays
  of IOPadAnalog fit the 80 x 180 um cell without floor plan changes (c4m-flexio's IOPadIn already
  joins the LevelDown pad M2 to the P clamp). Other 22 cells XOR 0 / same CDL; ESD=0 and
  in_arrays=0 reproduce the former IOPadIn (XOR 0, same CDL). KLayout DRC: density only; Calibre
  whole deck on IOPadIn and PadRow = KLayout except the known V1_2a_R_2b_R; ESD* / LU* / SAB* 0.
  LVS: IOPadIn now matches standalone (KLayout and Calibre), PadRow / PadRing match. HBM 2 kV:
  PS 10.6 -> 8.8 V, NS -2.6 -> -0.81, PD 2.6 -> 0.78, ND -10.1 -> -8.8 V (= IOPadAnalog).
  Input threshold / delay unchanged; liberty pad cap 0.61 -> 0.85 pF. Goldens: lvs_ics55io 20 / 3,
  drc_ics55io 52 -> 54 (MET1_D_3 2 -> 4).
