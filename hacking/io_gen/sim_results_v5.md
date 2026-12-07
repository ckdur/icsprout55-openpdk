# ics55io simulation results v5: power-on control (patch 0016, 2026-12-07)

Run `work/out/poc` (library cells with ESD arrays (patch 0015) and power-on control (patch 0016)),
`JOBS=2 python3 sim/run_sim.py work/out/poc` (tests drive hiz vin seq latch poc),
`python3 sim/summarize.py work/out/poc/sim/results.txt`. Pre-layout netlists (no extracted
parasitics), ICS55 v2 ngspice models. Compare with `sim_results_v4.md` (same cells without
power-on control) and NOTES.md "Supply sequencing" (the latch table before).

Summary of the change (details in NOTES.md "Power-on control"):
- VDD off, IOVDD on: every Out / TriOut / InOut pad ends in Hi-Z (ngate 0 V, pgate IOVDD) from
  all four latch states, with the pad open, at 0 V and at 3.3 V. I(IOVDD) per cell
  0.04 .. 2.4 nA (before: crowbar 4.5 / 6.9 mA (4 mA cells), 34 / 52 mA (30 mA cells)). The
  forced crowbar start state is cleared in < 9 ns. InOut4mA "hiz, open" 57 .. 62 uA is the
  IOVDD input stage at a floating pad (as before, 81 uA in v3).
- VDD on: the VDD detector draws 0.31 .. 1.35 uA from IOVDD per output cell (tt 25 C 0.69 uA);
  the outputs are released at VDD 0.47 .. 0.86 V (VDD ramp down / sweep), below the 1.08 V
  minimum at every corner.
- Output delay into 10 pF +0.01 .. +0.07 ns (tpd, +2 % worst: 30 mA ss 125 C 3.51 -> 3.58 ns
  rise), transition times unchanged within 0.02 ns; drive, Hi-Z leakage, input threshold and
  input delay unchanged.
- Residual: during an IOVDD ramp with VDD off, the detector needs IOVDD above ~1.2 V. Below that a
  latch that starts in "drive high" can turn the PMOS driver on for ~0.1 us (1 us ramp): the pad
  follows IOVDD up to ~1.2 V (10 pF + 100 kohm load), peak I(IOVDD) 0.25 .. 0.92 mA (before:
  pad driven to 3.3 V until VDD came up, 23.5 mA peak in IOPadOut30mA).

580 simulations, 0 without result: []

## Output drive (IOL at pad 0.4 V output low, IOH at pad 2.4 V output high; mA)
| cell | tt 25C | tt -40C | tt 125C | ss 125C (1.08/2.97 V) | ff -40C (1.32/3.63 V) | fnsp | snfp |
|---|---|---|---|---|---|---|---|
| IOPadInOut4mA | 6.2 / 4.6 | 7.4 / 5.5 | 5.0 / 3.7 | 3.9 / 2.0 | 8.6 / 8.1 | 6.9 / 4.2 | 5.5 / 5.0 |
| IOPadInOut16mA | 18.5 / 18.5 | 22.2 / 22.0 | 15.0 / 14.7 | 11.8 / 8.1 | 25.7 / 32.6 | 20.6 / 16.8 | 16.4 / 20.1 |
| IOPadInOut30mA | 30.8 / 32.3 | 37.0 / 38.5 | 24.9 / 25.8 | 19.7 / 14.2 | 42.8 / 57.0 | 34.3 / 29.4 | 27.3 / 35.1 |
| IOPadOut4mA | 6.2 / 4.6 | 7.4 / 5.5 | 5.0 / 3.7 | 3.9 / 2.0 | 8.6 / 8.1 | 6.9 / 4.2 | 5.5 / 5.0 |
| IOPadOut16mA | 18.5 / 18.5 | 22.2 / 22.0 | 15.0 / 14.7 | 11.8 / 8.1 | 25.7 / 32.6 | 20.6 / 16.8 | 16.4 / 20.1 |
| IOPadOut30mA | 30.8 / 32.3 | 37.0 / 38.5 | 24.9 / 25.8 | 19.7 / 14.2 | 42.8 / 57.0 | 34.3 / 29.4 | 27.3 / 35.1 |
| IOPadTriOut4mA | 6.2 / 4.6 | 7.4 / 5.5 | 5.0 / 3.7 | 3.9 / 2.0 | 8.6 / 8.1 | 6.9 / 4.2 | 5.5 / 5.0 |
| IOPadTriOut16mA | 18.5 / 18.5 | 22.2 / 22.0 | 15.0 / 14.7 | 11.8 / 8.1 | 25.7 / 32.6 | 20.6 / 16.8 | 16.4 / 20.1 |
| IOPadTriOut30mA | 30.8 / 32.3 | 37.0 / 38.5 | 24.9 / 25.8 | 19.7 / 14.2 | 42.8 / 57.0 | 34.3 / 29.4 | 27.3 / 35.1 |

## Transient into 10 pF (tr / tf 10-90 %, tpd rise / fall; ns), VOH / VOL reached
| cell | tt 25C | ss 125C | ff -40C | worst VOH / VOL over all corners |
|---|---|---|---|---|
| IOPadInOut4mA | 5.05 / 2.23, 3.24 / 1.84 | 7.78 / 3.38, 5.23 / 3.10 | 3.69 / 1.66, 2.34 / 1.25 | VIO-0.002 / 0.000 V |
| IOPadInOut16mA | 1.42 / 0.93, 2.02 / 1.42 | 2.21 / 1.43, 3.41 / 2.49 | 1.02 / 0.70, 1.41 / 0.94 | VIO+0.000 / 0.000 V |
| IOPadInOut30mA | 1.05 / 0.93, 2.14 / 1.56 | 1.65 / 1.38, 3.58 / 2.70 | 0.75 / 0.72, 1.51 / 1.05 | VIO+0.000 / 0.000 V |
| IOPadOut4mA | 5.05 / 2.23, 3.23 / 1.80 | 7.77 / 3.37, 5.18 / 3.04 | 3.69 / 1.66, 2.35 / 1.23 | VIO-0.002 / 0.000 V |
| IOPadOut16mA | 1.42 / 0.94, 2.01 / 1.39 | 2.21 / 1.44, 3.37 / 2.44 | 1.02 / 0.70, 1.42 / 0.92 | VIO+0.000 / 0.000 V |
| IOPadOut30mA | 1.05 / 0.94, 2.13 / 1.53 | 1.65 / 1.40, 3.54 / 2.65 | 0.75 / 0.73, 1.51 / 1.03 | VIO+0.000 / 0.000 V |
| IOPadTriOut4mA | 5.05 / 2.23, 3.24 / 1.84 | 7.77 / 3.37, 5.23 / 3.10 | 3.69 / 1.66, 2.34 / 1.25 | VIO-0.002 / 0.000 V |
| IOPadTriOut16mA | 1.42 / 0.93, 2.02 / 1.42 | 2.21 / 1.43, 3.41 / 2.49 | 1.02 / 0.70, 1.41 / 0.94 | VIO+0.000 / 0.000 V |
| IOPadTriOut30mA | 1.05 / 0.93, 2.14 / 1.56 | 1.65 / 1.38, 3.58 / 2.70 | 0.75 / 0.72, 1.51 / 1.05 | VIO+0.000 / 0.000 V |

## Disabled output leakage (pad at 0 V / at IOVDD; worst over corners)
- IOPadInOut16mA: 11.6 nA
- IOPadInOut30mA: 11.6 nA
- IOPadInOut4mA: 11.6 nA
- IOPadTriOut16mA: 11.6 nA
- IOPadTriOut30mA: 11.6 nA
- IOPadTriOut4mA: 11.6 nA

## Input threshold (DC sweep; V): VT = pad voltage where p2c crosses VDD/2 (up / down); VIL / VIH = pad voltage where p2c reaches 10 % / 90 % of VDD (rising pad)
| cell | corner | VT up | VT down | VIL (10 %) | VIH (90 %) |
|---|---|---|---|---|---|
| IOPadInOut4mA | ff_-40 | 1.731 | 1.731 | 1.7302 | 1.7318 |
| IOPadInOut4mA | ff_-40_v1.08_io3.63 | 1.729 | 1.729 | 1.7282 | 1.7298 |
| IOPadInOut4mA | ff_125 | 1.747 | 1.747 | 1.7462 | 1.7478 |
| IOPadInOut4mA | ff_125_v1.08_io3.63 | 1.745 | 1.745 | 1.7442 | 1.7458 |
| IOPadInOut4mA | fnsp_25 | 1.439 | 1.439 | 1.4382 | 1.4398 |
| IOPadInOut4mA | snfp_25 | 1.713 | 1.713 | 1.7122 | 1.7138 |
| IOPadInOut4mA | ss_-40 | 1.411 | 1.411 | 1.4102 | 1.4118 |
| IOPadInOut4mA | ss_-40_v1.32_io2.97 | 1.411 | 1.411 | 1.4102 | 1.4118 |
| IOPadInOut4mA | ss_125 | 1.417 | 1.417 | 1.4162 | 1.4178 |
| IOPadInOut4mA | ss_125_v1.32_io2.97 | 1.417 | 1.417 | 1.4162 | 1.4178 |
| IOPadInOut4mA | tt_-40 | 1.569 | 1.569 | 1.5682 | 1.5698 |
| IOPadInOut4mA | tt_125 | 1.581 | 1.581 | 1.5802 | 1.5818 |
| IOPadInOut4mA | tt_25 | 1.573 | 1.573 | 1.5722 | 1.5738 |
| IOPadInOut4mA | tt_25_v1.08_io3.63 | 1.731 | 1.731 | 1.7302 | 1.7318 |
| IOPadInOut4mA | tt_25_v1.32_io2.97 | 1.419 | 1.419 | 1.4182 | 1.4198 |
| IOPadIn | ff_-40 | 1.731 | 1.731 | 1.7302 | 1.7318 |
| IOPadIn | ff_-40_v1.08_io3.63 | 1.729 | 1.729 | 1.7282 | 1.7298 |
| IOPadIn | ff_125 | 1.747 | 1.747 | 1.7462 | 1.7478 |
| IOPadIn | ff_125_v1.08_io3.63 | 1.745 | 1.745 | 1.7442 | 1.7458 |
| IOPadIn | fnsp_25 | 1.439 | 1.439 | 1.4382 | 1.4398 |
| IOPadIn | snfp_25 | 1.713 | 1.713 | 1.7122 | 1.7138 |
| IOPadIn | ss_-40 | 1.411 | 1.411 | 1.4102 | 1.4118 |
| IOPadIn | ss_-40_v1.32_io2.97 | 1.411 | 1.411 | 1.4102 | 1.4118 |
| IOPadIn | ss_125 | 1.417 | 1.417 | 1.4162 | 1.4178 |
| IOPadIn | ss_125_v1.32_io2.97 | 1.417 | 1.417 | 1.4162 | 1.4178 |
| IOPadIn | tt_-40 | 1.569 | 1.569 | 1.5682 | 1.5698 |
| IOPadIn | tt_125 | 1.581 | 1.581 | 1.5802 | 1.5818 |
| IOPadIn | tt_25 | 1.573 | 1.573 | 1.5722 | 1.5738 |
| IOPadIn | tt_25_v1.08_io3.63 | 1.731 | 1.731 | 1.7302 | 1.7318 |
| IOPadIn | tt_25_v1.32_io2.97 | 1.419 | 1.419 | 1.4182 | 1.4198 |

## Input static currents (uA) at pad 0 / 0.8 / 2.0 V / IOVDD: I(IOVDD), I(VDD), I(pad)
| cell | corner | I(IOVDD) | I(VDD) | I(pad) |
|---|---|---|---|---|
| IOPadInOut4mA | ff_-40 | 1.34 / 13.2 / 117 / 1.34 | 0.00565 / 0.00565 / 0.00709 / 0.00709 | 0.000242 / 0.000109 / 1.7e-05 / -0.000181 |
| IOPadInOut4mA | ff_-40_v1.08_io3.63 | 1.69 / 13.6 / 118 / 1.69 | 0.00225 / 0.00225 / 0.00287 / 0.00287 | 0.000242 / 0.000109 / 1.7e-05 / -0.000181 |
| IOPadInOut4mA | ff_125 | 0.786 / 16.5 / 91.8 / 0.777 | 1.49 / 1.49 / 1.71 / 1.71 | 0.0088 / 0.000897 / -0.00175 / -0.0116 |
| IOPadInOut4mA | ff_125_v1.08_io3.63 | 0.981 / 16.7 / 92 / 0.972 | 0.916 / 0.916 / 1.04 / 1.04 | 0.0088 / 0.000897 / -0.00175 / -0.0116 |
| IOPadInOut4mA | fnsp_25 | 0.571 / 12.3 / 32.5 / 0.571 | 0.0344 / 0.0344 / 0.0472 / 0.0472 | 0.000217 / 7.68e-05 / -1.07e-05 / -0.000106 |
| IOPadInOut4mA | snfp_25 | 0.798 / 4.76 / 55.5 / 0.798 | 0.00818 / 0.00818 / 0.00613 / 0.00613 | 0.00023 / 0.000104 / 1.87e-05 / -7.25e-05 |
| IOPadInOut4mA | ss_-40 | 0.519 / 2.45 / 8.58 / 0.519 | 9.19e-05 / 9.19e-05 / 8.54e-05 / 8.54e-05 | 0.000132 / 5.5e-05 / -2.19e-06 / -4.42e-05 |
| IOPadInOut4mA | ss_-40_v1.32_io2.97 | 0.344 / 2.28 / 8.4 / 0.344 | 0.000293 / 0.000293 / 0.000253 / 0.000253 | 0.000132 / 5.5e-05 / -2.19e-06 / -4.42e-05 |
| IOPadInOut4mA | ss_125 | 0.31 / 5.35 / 9.69 / 0.31 | 0.0439 / 0.0439 / 0.0429 / 0.0429 | 0.000674 / 0.00013 / -8.79e-05 / -0.000596 |
| IOPadInOut4mA | ss_125_v1.32_io2.97 | 0.214 / 5.25 / 9.59 / 0.213 | 0.0723 / 0.0723 / 0.071 / 0.071 | 0.000674 / 0.00013 / -8.79e-05 / -0.000596 |
| IOPadInOut4mA | tt_-40 | 0.884 / 6.2 / 46.9 / 0.884 | 0.000474 / 0.000474 / 0.000484 / 0.000484 | 0.000179 / 7.78e-05 / 6.25e-06 / -8.15e-05 |
| IOPadInOut4mA | tt_125 | 0.519 / 9.85 / 38.8 / 0.517 | 0.256 / 0.256 / 0.274 / 0.274 | 0.00228 / 0.000315 / -0.000379 / -0.00257 |
| IOPadInOut4mA | tt_25 | 0.69 / 7.83 / 42.9 / 0.69 | 0.00768 / 0.00768 / 0.00915 / 0.00915 | 0.000219 / 9.16e-05 / 7.21e-06 / -8.11e-05 |
| IOPadInOut4mA | tt_25_v1.08_io3.63 | 1.11 / 8.6 / 80.5 / 1.11 | 0.00543 / 0.00543 / 0.00647 / 0.00647 | 0.000298 / 0.00013 / 1.99e-05 / -0.00016 |
| IOPadInOut4mA | tt_25_v1.32_io2.97 | 0.359 / 7.25 / 14.9 / 0.359 | 0.0109 / 0.0109 / 0.0129 / 0.0129 | 0.000161 / 6.36e-05 / -2.49e-06 / -4.75e-05 |
| IOPadIn | ff_-40 | 2.13e-05 / 11.9 / 116 / 1.73e-05 | 0.000325 / 0.000325 / 0.00176 / 0.00176 | 1.09e-05 / 5.95e-06 / -2.44e-06 / -3.14e-05 |
| IOPadIn | ff_-40_v1.08_io3.63 | 2.13e-05 / 11.9 / 116 / 1.73e-05 | 0.000106 / 0.000106 / 0.000724 / 0.000724 | 1.09e-05 / 5.95e-06 / -2.44e-06 / -3.14e-05 |
| IOPadIn | ff_125 | 0.000258 / 15.8 / 91 / 0.00025 | 0.167 / 0.167 / 0.385 / 0.385 | 1.62e-05 / 8.27e-06 / 8.72e-07 / -1.53e-05 |
| IOPadIn | ff_125_v1.08_io3.63 | 0.000258 / 15.8 / 91 / 0.00025 | 0.103 / 0.103 / 0.23 / 0.23 | 1.62e-05 / 8.27e-06 / 8.72e-07 / -1.53e-05 |
| IOPadIn | fnsp_25 | 1.93e-05 / 11.7 / 31.9 / 9.67e-06 | 0.000282 / 0.000282 / 0.013 / 0.013 | 9.9e-06 / 5.01e-06 / -2.69e-06 / -1.33e-05 |
| IOPadIn | snfp_25 | 1.93e-05 / 3.96 / 54.7 / 9.84e-06 | 0.00241 / 0.00241 / 0.000358 / 0.000358 | 9.9e-06 / 5.01e-06 / -2.69e-06 / -1.33e-05 |
| IOPadIn | ss_-40 | 1.62e-05 / 1.93 / 8.06 / 6.7e-06 | 1.68e-05 / 1.68e-05 / 1.04e-05 / 1.04e-05 | 8.91e-06 / 3.97e-06 / -4.42e-06 / -1.57e-05 |
| IOPadIn | ss_-40_v1.32_io2.97 | 1.62e-05 / 1.93 / 8.06 / 6.7e-06 | 6.22e-05 / 6.22e-05 / 2.23e-05 / 2.23e-05 | 8.91e-06 / 3.97e-06 / -4.42e-06 / -1.57e-05 |
| IOPadIn | ss_125 | 3.09e-05 / 5.04 / 9.37 / 1.72e-05 | 0.00827 / 0.00827 / 0.0072 / 0.0072 | 1.25e-05 / 5.15e-06 / -2.25e-06 / -1.21e-05 |
| IOPadIn | ss_125_v1.32_io2.97 | 3.09e-05 / 5.04 / 9.37 / 1.72e-05 | 0.0135 / 0.0135 / 0.0122 / 0.0122 | 1.25e-05 / 5.15e-06 / -2.25e-06 / -1.21e-05 |
| IOPadIn | tt_-40 | 1.85e-05 / 5.32 / 46 / 9.27e-06 | 7.02e-05 / 7.02e-05 / 7.99e-05 / 7.99e-05 | 9.9e-06 / 4.96e-06 / -3.43e-06 / -2.17e-05 |
| IOPadIn | tt_125 | 7.23e-05 / 9.33 / 38.3 / 5.81e-05 | 0.0375 / 0.0375 / 0.0549 / 0.0549 | 1.43e-05 / 6.68e-06 / -7.17e-07 / -1.36e-05 |
| IOPadIn | tt_25 | 1.91e-05 / 7.14 / 42.2 / 9.56e-06 | 0.000678 / 0.000678 / 0.00215 / 0.00215 | 9.9e-06 / 5.01e-06 / -2.69e-06 / -1.33e-05 |
| IOPadIn | tt_25_v1.08_io3.63 | 2.21e-05 / 7.49 / 79.4 / 1.6e-05 | 0.000477 / 0.000477 / 0.00152 / 0.00152 | 1.09e-05 / 6e-06 / -1.7e-06 / -1.62e-05 |
| IOPadIn | tt_25_v1.32_io2.97 | 1.66e-05 / 6.89 / 14.5 / 7.01e-06 | 0.000968 / 0.000968 / 0.00305 / 0.00305 | 8.91e-06 / 4.02e-06 / -3.68e-06 / -1.11e-05 |

## Input delay pad -> p2c (pad edges 1 ns, 10 fF on p2c; ns, rise / fall)
| cell | corner | tpd rise | tpd fall |
|---|---|---|---|
| IOPadInOut4mA | ff_-40 | 0.258 | 0.412 |
| IOPadInOut4mA | ff_-40_v1.08_io3.63 | 0.260 | 0.471 |
| IOPadInOut4mA | ff_125 | 0.328 | 0.508 |
| IOPadInOut4mA | ff_125_v1.08_io3.63 | 0.329 | 0.562 |
| IOPadInOut4mA | fnsp_25 | 0.301 | 0.616 |
| IOPadInOut4mA | snfp_25 | 0.374 | 0.508 |
| IOPadInOut4mA | ss_-40 | 0.373 | 0.733 |
| IOPadInOut4mA | ss_-40_v1.32_io2.97 | 0.369 | 0.584 |
| IOPadInOut4mA | ss_125 | 0.485 | 0.863 |
| IOPadInOut4mA | ss_125_v1.32_io2.97 | 0.481 | 0.730 |
| IOPadInOut4mA | tt_-40 | 0.300 | 0.510 |
| IOPadInOut4mA | tt_125 | 0.388 | 0.626 |
| IOPadInOut4mA | tt_25 | 0.336 | 0.558 |
| IOPadInOut4mA | tt_25_v1.08_io3.63 | 0.322 | 0.601 |
| IOPadInOut4mA | tt_25_v1.32_io2.97 | 0.358 | 0.542 |
| IOPadIn | ff_-40 | 0.258 | 0.412 |
| IOPadIn | ff_-40_v1.08_io3.63 | 0.260 | 0.471 |
| IOPadIn | ff_125 | 0.328 | 0.508 |
| IOPadIn | ff_125_v1.08_io3.63 | 0.329 | 0.562 |
| IOPadIn | fnsp_25 | 0.301 | 0.616 |
| IOPadIn | snfp_25 | 0.374 | 0.508 |
| IOPadIn | ss_-40 | 0.373 | 0.733 |
| IOPadIn | ss_-40_v1.32_io2.97 | 0.369 | 0.584 |
| IOPadIn | ss_125 | 0.485 | 0.863 |
| IOPadIn | ss_125_v1.32_io2.97 | 0.481 | 0.730 |
| IOPadIn | tt_-40 | 0.300 | 0.510 |
| IOPadIn | tt_125 | 0.388 | 0.626 |
| IOPadIn | tt_25 | 0.336 | 0.558 |
| IOPadIn | tt_25_v1.08_io3.63 | 0.322 | 0.601 |
| IOPadIn | tt_25_v1.32_io2.97 | 0.358 | 0.542 |

## Power sequencing (tt 25C, DC operating point; one supply at 0 V; currents in uA (I(pad) > 0: into the pad from the source), pad at 0 / 0.8 / 2.0 / 3.3 V)
| cell | off | I(vdd) | I(iovdd) | I(pad) | p2c (V) |
|---|---|---|---|---|---|
| IOPadAnalog | iovddoff | -0 / -0 / -0 / -0 | -2.03e-22 / -282 / -1.41e+03 / -2.69e+03 | 4.74e-22 / 282 / 1.41e+03 / 2.69e+03 | - |
| IOPadAnalog | vddoff | -0 / -0 / -0 / -0 | 0.000219 / 0.000103 / 3.11e-05 / -4.34e-13 | -0.000219 / -9.16e-05 / -7.21e-06 / 8.11e-05 | - |
| IOPadIOVdd | iovddoff | -0 / -0 / -0 / -0 | 3.37e-21 / 3.37e-21 / 3.37e-21 / 3.37e-21 | -0 / -0 / -0 / -0 | - |
| IOPadIOVdd | vddoff | -0 / -0 / -0 / -0 | 0.000741 / 0.000741 / 0.000741 / 0.000741 | -0 / -0 / -0 / -0 | - |
| IOPadInOut30mA | iovddoff | 0.00716 / 0.00716 / 0.00716 / 0.00716 | 1.94e-17 / -282 / -1.41e+03 / -2.69e+03 | 2.5e-24 / 282 / 1.41e+03 / 2.69e+03 | 0.00 / 0.00 / 0.00 / 0.00 |
| IOPadInOut30mA | vddoff | -1.33e-15 / -1.33e-15 / -7.92e-16 / -7.92e-16 | 0.000265 / 7.14 / 42.2 / 4.61e-05 | -0.000219 / -9.16e-05 / -7.21e-06 / 8.11e-05 | -0.00 / -0.00 / -0.00 / -0.00 |
| IOPadInOut4mA | iovddoff | 0.00716 / 0.00716 / 0.00716 / 0.00716 | -1.36e-23 / -282 / -1.41e+03 / -2.69e+03 | 2.5e-24 / 282 / 1.41e+03 / 2.69e+03 | 0.00 / 0.00 / 0.00 / 0.00 |
| IOPadInOut4mA | vddoff | -1.33e-15 / -1.33e-15 / -7.92e-16 / -7.92e-16 | 0.000265 / 7.14 / 42.2 / 4.61e-05 | -0.000219 / -9.16e-05 / -7.21e-06 / 8.11e-05 | -0.00 / -0.00 / -0.00 / -0.00 |
| IOPadIn | iovddoff | 0.000678 / 0.000678 / 0.000678 / 0.000678 | -1.26e-24 / -6.61 / -72.6 / -147 | -5.43e-25 / 6.61 / 72.6 / 147 | 0.00 / 0.00 / 0.00 / 0.00 |
| IOPadIn | vddoff | -5.9e-16 / -5.89e-16 / -4.86e-17 / -4.61e-17 | 1.91e-05 / 7.14 / 42.2 / 9.56e-06 | -9.9e-06 / -5.01e-06 / 2.69e-06 / 1.33e-05 | -0.00 / -0.00 / -0.00 / -0.00 |
| IOPadOut30mA | iovddoff | 0.00123 / 0.00123 / 0.00123 / 0.00123 | -1.27e-23 / -282 / -1.41e+03 / -2.69e+03 | 2.5e-24 / 282 / 1.41e+03 / 2.69e+03 | - |
| IOPadOut30mA | vddoff | -9.94e-17 / -9.94e-17 / -9.94e-17 / -9.94e-17 | 0.000253 / 0.000137 / 6.64e-05 / 3.66e-05 | -0.000216 / -8.99e-05 / -7.93e-06 / 7.77e-05 | - |
| IOPadOut4mA | iovddoff | 0.00123 / 0.00123 / 0.00123 / 0.00123 | -1.27e-23 / -282 / -1.41e+03 / -2.69e+03 | 2.5e-24 / 282 / 1.41e+03 / 2.69e+03 | - |
| IOPadOut4mA | vddoff | -9.94e-17 / -9.94e-17 / -9.94e-17 / -9.94e-17 | 0.000253 / 0.000137 / 6.64e-05 / 3.66e-05 | -0.000216 / -8.99e-05 / -7.93e-06 / 7.77e-05 | - |
| IOPadTriOut4mA | iovddoff | 0.00648 / 0.00648 / 0.00648 / 0.00648 | 1.94e-17 / -282 / -1.41e+03 / -2.69e+03 | 2.5e-24 / 282 / 1.41e+03 / 2.69e+03 | - |
| IOPadTriOut4mA | vddoff | -7.43e-16 / -7.43e-16 / -7.43e-16 / -7.43e-16 | 0.000253 / 0.000137 / 6.64e-05 / 3.66e-05 | -0.000216 / -8.99e-05 / -7.93e-06 / 7.77e-05 | - |
| IOPadVdd | iovddoff | 0.000132 / 0.000132 / 0.000132 / 0.000132 | -0 / -0 / -0 / -0 | -0 / -0 / -0 / -0 | - |
| IOPadVdd | vddoff | 3.37e-21 / 3.37e-21 / 3.37e-21 / 3.37e-21 | -0 / -0 / -0 / -0 | -0 / -0 / -0 / -0 | - |

## LevelUp latches with VDD = 0, IOVDD = 3.3 V (tt 25C)
DC operating point (no initial condition): node voltages of the cross coupled pair
| cell | ngate LU lvld / lvld_n | pgate LU lvld / lvld_n | ngate / pgate | pad open | I(IOVDD) uA |
|---|---|---|---|---|---|
| IOPadInOut4mA | 1.63 / 3.30 | 3.30 / 0.00 | 0.00 / 3.30 | 0.18 | 0.00024 |
| IOPadOut30mA | 1.63 / 3.30 | 3.30 / 0.00 | 0.00 / 3.30 | 0.18 | 0.000219 |
| IOPadOut4mA | 1.63 / 3.30 | 3.30 / 0.00 | 0.00 / 3.30 | 0.18 | 0.000219 |
| IOPadTriOut30mA | 1.63 / 3.30 | 3.30 / 0.00 | 0.00 / 3.30 | 0.18 | 0.000219 |

Forced latch states (.ic, 10 us transient; I(IOVDD) averaged over 9 .. 10 us): I(IOVDD) in uA for pad open / pad at 0 V / pad at 3.3 V; pad voltage when open
(held: the forced state is still there at the end (no power-on control); with the power-on control every state must end in Hi-Z: end ngate / pgate, worst over the three pad cases; peak: largest I(IOVDD) while the forced state decays)
| cell | state (ngate, pgate) | I(IOVDD) open / 0 V / 3.3 V | I into pad 0 V / 3.3 V | pad open (V) | held | end ngate / pgate (V) | peak I(IOVDD) mA |
|---|---|---|---|---|---|---|---|
| IOPadInOut4mA | crowbar (H, L) | 0.00013 / 0.000268 / 4.93e-05 | -0.000219 / 8.11e-05 | -0.05 | NO | 0.00 / 3.30 | 8.03 |
| IOPadInOut4mA | drive_high (L, L) | 0.00239 / 0.000267 / 4.75e-05 | -0.000219 / 8.11e-05 | 3.37 | NO | 0.00 / 3.30 | 8.02 |
| IOPadInOut4mA | drive_low (H, H) | 0.000173 / 0.000268 / 4.86e-05 | -0.000219 / 8.11e-05 | 0.03 | NO | 0.00 / 3.30 | 0.24 |
| IOPadInOut4mA | hiz (L, H) | 61.5 / 0.000266 / 4.68e-05 | -0.000219 / 8.11e-05 | 1.82 | yes | 0.00 / 3.30 | 0.12 |
| IOPadOut30mA | crowbar (H, L) | 2.45e-05 / 0.000253 / 3.68e-05 | -0.000216 / 7.77e-05 | -0.11 | NO | 0.00 / 3.30 | 55.58 |
| IOPadOut30mA | drive_high (L, L) | 0.00238 / 0.000253 / 3.71e-05 | -0.000216 / 7.77e-05 | 3.36 | NO | 0.00 / 3.30 | 55.59 |
| IOPadOut30mA | drive_low (H, H) | -7.79e-05 / 0.000253 / 3.73e-05 | -0.000216 / 7.77e-05 | -0.13 | NO | 0.00 / 3.30 | 0.21 |
| IOPadOut30mA | hiz (L, H) | 0.00075 / 0.000253 / 3.71e-05 | -0.000216 / 7.77e-05 | 1.21 | yes | 0.00 / 3.30 | 0.23 |
| IOPadOut4mA | crowbar (H, L) | 0.000117 / 0.000253 / 3.65e-05 | -0.000216 / 7.77e-05 | -0.05 | NO | 0.00 / 3.30 | 8.02 |
| IOPadOut4mA | drive_high (L, L) | 0.00225 / 0.000253 / 3.71e-05 | -0.000216 / 7.77e-05 | 3.21 | NO | 0.00 / 3.30 | 8.02 |
| IOPadOut4mA | drive_low (H, H) | 0.000172 / 0.000253 / 3.67e-05 | -0.000216 / 7.77e-05 | 0.06 | NO | 0.00 / 3.30 | 0.22 |
| IOPadOut4mA | hiz (L, H) | 0.00112 / 0.000253 / 3.71e-05 | -0.000216 / 7.77e-05 | 1.81 | yes | 0.00 / 3.30 | 0.09 |
| IOPadTriOut30mA | crowbar (H, L) | -8.24e-05 / 0.000256 / 3.98e-05 | -0.000216 / 7.77e-05 | -0.13 | NO | 0.00 / 3.30 | 55.60 |
| IOPadTriOut30mA | drive_high (L, L) | 0.00238 / 0.000254 / 3.8e-05 | -0.000216 / 7.77e-05 | 3.35 | NO | 0.00 / 3.30 | 55.59 |
| IOPadTriOut30mA | drive_low (H, H) | -8.17e-05 / 0.000255 / 3.94e-05 | -0.000216 / 7.77e-05 | -0.13 | NO | 0.00 / 3.30 | 0.21 |
| IOPadTriOut30mA | hiz (L, H) | 0.00075 / 0.000253 / 3.73e-05 | -0.000216 / 7.77e-05 | 1.21 | yes | 0.00 / 3.30 | 0.23 |

Supply ramps (1 us ramps, 1 us apart; pad 10 pF + 100 kohm to IOVSS, c2p = c2p_en = 0): gates / pad / I(IOVDD) at 2.9 us (only the first supply on, or only the second left), peak I(IOVDD), gates at the end
| cell | order | ngate / pgate (V) | pad (V) | I(IOVDD) uA | peak I(IOVDD) uA | end ngate / pgate |
|---|---|---|---|---|---|---|
| IOPadInOut4mA | down_iovdd_first | -0.02 / 0.17 | -0.02 | -0.00471 | 0.69 | -0.01 / 0.17 |
| IOPadInOut4mA | down_vdd_first | 0.00 / 3.30 | 0.00 | 0.00027 | 40 | -0.03 / 0.17 |
| IOPadInOut4mA | up_iovdd_first | -0.00 / 3.30 | 0.28 | 0.0458 | 249 | -0.00 / 3.30 |
| IOPadInOut4mA | up_vdd_first | 0.00 / 0.00 | 0.00 | -0.000538 | 1.4 | -0.00 / 3.30 |
| IOPadOut30mA | down_iovdd_first | 0.31 / 0.17 | -0.00 | -0.00753 | 0.69 | 0.27 / 0.17 |
| IOPadOut30mA | down_vdd_first | 0.00 / 3.30 | -0.00 | -2.15e-05 | 74.7 | -0.00 / 0.17 |
| IOPadOut30mA | up_iovdd_first | -0.00 / 3.30 | 0.29 | 0.0458 | 851 | 3.30 / 3.30 |
| IOPadOut30mA | up_vdd_first | -0.00 / -0.00 | -0.00 | -4.37e-08 | 6.96 | 3.30 / 3.30 |
| IOPadOut4mA | down_iovdd_first | 0.27 / 0.17 | -0.01 | -0.00286 | 0.69 | 0.23 / 0.16 |
| IOPadOut4mA | down_vdd_first | 0.00 / 3.30 | -0.00 | -0.000188 | 94.7 | -0.02 / 0.17 |
| IOPadOut4mA | up_iovdd_first | -0.00 / 3.30 | 0.28 | 0.0443 | 316 | 3.30 / 3.30 |
| IOPadOut4mA | up_vdd_first | -0.00 / -0.00 | -0.00 | -4.53e-08 | 2.41 | 3.30 / 3.30 |
| IOPadTriOut30mA | down_iovdd_first | -0.00 / 0.17 | -0.02 | -0.00391 | 0.69 | 0.00 / 0.18 |
| IOPadTriOut30mA | down_vdd_first | 0.00 / 3.30 | 0.00 | 0.000258 | 40 | -0.00 / 0.17 |
| IOPadTriOut30mA | up_iovdd_first | -0.00 / 3.30 | 0.29 | 0.0458 | 923 | -0.00 / 3.30 |
| IOPadTriOut30mA | up_vdd_first | -0.00 / -0.00 | -0.00 | -3.07e-08 | 1.36 | -0.00 / 3.30 |

## Power-on control (patch 0016)

VDD ramp up from each forced latch state (tt 25C; IOVDD 3.3 V, VDD = 0 until 3 us, ramp 3 .. 4 us, c2p = 0 then VDD at 6 us): gates before the ramp (worst of pad open / 0 V / 3.3 V), I(IOVDD) before the ramp, gates with c2p = 0 / c2p = 1 after it, VDD where the forcing is released (ngate rises), peak I(IOVDD) during the ramp
| cell | state | before: ngate / pgate (V) | I(IOVDD) uA open / 0 V / 3.3 V | after, c2p 0: ngate / pgate | c2p 1: ngate / pgate | release VDD (V) | peak I(IOVDD) uA |
|---|---|---|---|---|---|---|---|
| IOPadInOut4mA | crowbar | 0.00 / 3.30 | 0.00018 / 0.00029 / 6.9e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.65 | 312 |
| IOPadInOut4mA | drive_high | 0.00 / 3.30 | 0.0023 / 0.00027 / 5.2e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.86 | 987 |
| IOPadInOut4mA | drive_low | 0.00 / 3.30 | 1.6e-05 / 0.00029 / 6.8e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.65 | 322 |
| IOPadInOut4mA | hiz | 0.00 / 3.30 | 57 / 0.00027 / 5.1e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.86 | 690 |
| IOPadOut30mA | crowbar | 0.00 / 3.30 | -8.5e-05 / 0.00026 / 4.5e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.65 | 419 |
| IOPadOut30mA | drive_high | 0.00 / 3.30 | 0.0019 / 0.00025 / 3.7e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.86 | 1926 |
| IOPadOut30mA | drive_low | 0.00 / 3.30 | -0.0013 / 0.00027 / 5e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.65 | 422 |
| IOPadOut30mA | hiz | 0.00 / 3.30 | 0.00076 / 0.00025 / 3.7e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.85 | 773 |
| IOPadOut4mA | crowbar | 0.00 / 3.30 | 0.00016 / 0.00027 / 5e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.65 | 312 |
| IOPadOut4mA | drive_high | 0.00 / 3.30 | 0.0023 / 0.00025 / 3.7e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.86 | 2123 |
| IOPadOut4mA | drive_low | 0.00 / 3.30 | -0.00043 / 0.00027 / 5e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.65 | 320 |
| IOPadOut4mA | hiz | 0.00 / 3.30 | 0.0012 / 0.00025 / 3.7e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.85 | 605 |
| IOPadTriOut30mA | crowbar | 0.00 / 3.30 | -0.00012 / 0.00027 / 5.8e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.65 | 418 |
| IOPadTriOut30mA | drive_high | 0.00 / 3.30 | 0.0019 / 0.00026 / 4.3e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.86 | 849 |
| IOPadTriOut30mA | drive_low | 0.00 / 3.30 | -0.0013 / 0.00027 / 5.8e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.65 | 421 |
| IOPadTriOut30mA | hiz | 0.00 / 3.30 | 0.00077 / 0.00026 / 4.1e-05 | 3.30 / 3.30 | 0.00 / 0.00 | 0.86 | 632 |

VDD ramp down with the output driving (tt 25C; VDD 2 -> 3 us, IOVDD on; pad 10 pF + 100 kohm): gates driving, gates at the end, pad at the end, I(IOVDD) at the end, VDD where the driving gate is released
| cell | drive | on: ngate / pgate | end: ngate / pgate | pad end (V) | I(IOVDD) end uA | release VDD (V) | peak I(IOVDD) uA |
|---|---|---|---|---|---|---|---|
| IOPadInOut4mA | high | 0.00 / 0.00 | -0.00 / 3.30 | 0.12 | 0.033 | 0.58 | 371 |
| IOPadInOut4mA | low | 3.30 / 3.30 | 0.00 / 3.30 | -0.00 | 0.00017 | 0.58 | 95 |
| IOPadOut30mA | high | 0.00 / 0.00 | -0.00 / 3.30 | 0.13 | 0.032 | 0.58 | 246 |
| IOPadOut30mA | low | 3.30 / 3.30 | 0.00 / 3.30 | -0.00 | 0.0002 | 0.58 | 75 |
| IOPadOut4mA | high | 0.00 / 0.00 | -0.00 / 3.30 | 0.12 | 0.032 | 0.58 | 327 |
| IOPadOut4mA | low | 3.30 / 3.30 | 0.00 / 3.30 | -0.00 | 0.00016 | 0.58 | 95 |
| IOPadTriOut30mA | high | 0.00 / 0.00 | -0.00 / 3.30 | 0.13 | 0.032 | 0.58 | 246 |
| IOPadTriOut30mA | low | 3.30 / 3.30 | 0.00 / 3.30 | -0.00 | 0.0002 | 0.58 | 75 |

DC per corner (pad open): static I(IOVDD) with VDD on, output driving low / high (includes the VDD detector; the cell without power-on control: < 0.01 uA); VDD threshold where the output is forced off when VDD is swept down (drive low / drive high)
| cell | corner | I(IOVDD) uA low / high | I(VDD) uA low / high | VDD threshold low / high (V) |
|---|---|---|---|---|
| IOPadInOut16mA | ff_-40 | 1.34 / 1.35 | 0.00776 / 0.0056 | 0.63 / 0.69 |
| IOPadInOut16mA | ff_125 | 0.786 / 0.792 | 2.18 / 1.75 | 0.47 / 0.53 |
| IOPadInOut16mA | fnsp_25 | 0.571 / 0.574 | 0.0522 / 0.0396 | 0.55 / 0.64 |
| IOPadInOut16mA | snfp_25 | 0.798 / 0.801 | 0.011 / 0.00948 | 0.67 / 0.67 |
| IOPadInOut16mA | ss_-40 | 0.519 / 0.522 | 8.22e-05 / 3.85e-05 | 0.72 / 0.86 |
| IOPadInOut16mA | ss_125 | 0.31 / 0.313 | 0.0623 / 0.0514 | 0.55 / 0.65 |
| IOPadInOut16mA | tt_-40 | 0.884 / 0.887 | 0.000515 / 0.000275 | 0.76 / 0.79 |
| IOPadInOut16mA | tt_125 | 0.519 / 0.523 | 0.369 / 0.299 | 0.51 / 0.60 |
| IOPadInOut16mA | tt_25 | 0.69 / 0.693 | 0.0112 / 0.00864 | 0.61 / 0.68 |
| IOPadInOut30mA | ff_-40 | 1.34 / 1.35 | 0.00776 / 0.0056 | 0.63 / 0.69 |
| IOPadInOut30mA | ff_125 | 0.786 / 0.792 | 2.18 / 1.75 | 0.47 / 0.53 |
| IOPadInOut30mA | fnsp_25 | 0.571 / 0.574 | 0.0522 / 0.0396 | 0.55 / 0.64 |
| IOPadInOut30mA | snfp_25 | 0.798 / 0.801 | 0.011 / 0.00948 | 0.67 / 0.67 |
| IOPadInOut30mA | ss_-40 | 0.519 / 0.522 | 8.22e-05 / 3.85e-05 | 0.72 / 0.86 |
| IOPadInOut30mA | ss_125 | 0.31 / 0.313 | 0.0623 / 0.0514 | 0.55 / 0.65 |
| IOPadInOut30mA | tt_-40 | 0.884 / 0.887 | 0.000515 / 0.000275 | 0.76 / 0.79 |
| IOPadInOut30mA | tt_125 | 0.519 / 0.523 | 0.369 / 0.299 | 0.51 / 0.60 |
| IOPadInOut30mA | tt_25 | 0.69 / 0.693 | 0.0112 / 0.00864 | 0.61 / 0.68 |
| IOPadInOut4mA | ff_-40 | 1.34 / 1.35 | 0.00776 / 0.0056 | 0.63 / 0.69 |
| IOPadInOut4mA | ff_125 | 0.786 / 0.792 | 2.18 / 1.75 | 0.47 / 0.53 |
| IOPadInOut4mA | fnsp_25 | 0.571 / 0.574 | 0.0522 / 0.0396 | 0.55 / 0.64 |
| IOPadInOut4mA | snfp_25 | 0.798 / 0.801 | 0.011 / 0.00948 | 0.67 / 0.67 |
| IOPadInOut4mA | ss_-40 | 0.519 / 0.522 | 8.22e-05 / 3.85e-05 | 0.72 / 0.86 |
| IOPadInOut4mA | ss_125 | 0.31 / 0.313 | 0.0623 / 0.0514 | 0.55 / 0.65 |
| IOPadInOut4mA | tt_-40 | 0.884 / 0.887 | 0.000515 / 0.000275 | 0.76 / 0.79 |
| IOPadInOut4mA | tt_125 | 0.519 / 0.523 | 0.369 / 0.299 | 0.51 / 0.60 |
| IOPadInOut4mA | tt_25 | 0.69 / 0.693 | 0.0112 / 0.00864 | 0.61 / 0.68 |
| IOPadOut16mA | ff_-40 | 1.34 / 1.35 | 0.00351 / 0.000188 | 0.63 / 0.71 |
| IOPadOut16mA | ff_125 | 0.786 / 0.792 | 0.769 / 0.334 | 0.47 / 0.53 |
| IOPadOut16mA | fnsp_25 | 0.571 / 0.574 | 0.026 / 0.000329 | 0.55 / 0.64 |
| IOPadOut16mA | snfp_25 | 0.798 / 0.801 | 0.000714 / 0.00474 | 0.67 / 0.67 |
| IOPadOut16mA | ss_-40 | 0.519 / 0.522 | 1.84e-05 / 4.46e-06 | 0.72 / 0.86 |
| IOPadOut16mA | ss_125 | 0.31 / 0.313 | 0.0144 / 0.0165 | 0.55 / 0.66 |
| IOPadOut16mA | tt_-40 | 0.884 / 0.887 | 0.000157 / 2.09e-05 | 0.68 / 0.80 |
| IOPadOut16mA | tt_125 | 0.519 / 0.522 | 0.11 / 0.0748 | 0.51 / 0.60 |
| IOPadOut16mA | tt_25 | 0.69 / 0.693 | 0.00431 / 0.00123 | 0.61 / 0.68 |
| IOPadOut30mA | ff_-40 | 1.34 / 1.35 | 0.00351 / 0.000188 | 0.63 / 0.71 |
| IOPadOut30mA | ff_125 | 0.786 / 0.792 | 0.769 / 0.334 | 0.47 / 0.53 |
| IOPadOut30mA | fnsp_25 | 0.571 / 0.574 | 0.026 / 0.000329 | 0.55 / 0.64 |
| IOPadOut30mA | snfp_25 | 0.798 / 0.801 | 0.000714 / 0.00474 | 0.67 / 0.67 |
| IOPadOut30mA | ss_-40 | 0.519 / 0.522 | 1.84e-05 / 4.46e-06 | 0.72 / 0.86 |
| IOPadOut30mA | ss_125 | 0.31 / 0.313 | 0.0144 / 0.0165 | 0.55 / 0.66 |
| IOPadOut30mA | tt_-40 | 0.884 / 0.887 | 0.000157 / 2.09e-05 | 0.68 / 0.80 |
| IOPadOut30mA | tt_125 | 0.519 / 0.522 | 0.11 / 0.0748 | 0.51 / 0.60 |
| IOPadOut30mA | tt_25 | 0.69 / 0.693 | 0.00431 / 0.00123 | 0.61 / 0.68 |
| IOPadOut4mA | ff_-40 | 1.34 / 1.35 | 0.00351 / 0.000188 | 0.63 / 0.71 |
| IOPadOut4mA | ff_125 | 0.786 / 0.792 | 0.769 / 0.334 | 0.47 / 0.53 |
| IOPadOut4mA | fnsp_25 | 0.571 / 0.574 | 0.026 / 0.000329 | 0.55 / 0.64 |
| IOPadOut4mA | snfp_25 | 0.798 / 0.801 | 0.000714 / 0.00474 | 0.67 / 0.67 |
| IOPadOut4mA | ss_-40 | 0.519 / 0.522 | 1.84e-05 / 4.46e-06 | 0.72 / 0.86 |
| IOPadOut4mA | ss_125 | 0.31 / 0.313 | 0.0144 / 0.0165 | 0.55 / 0.66 |
| IOPadOut4mA | tt_-40 | 0.884 / 0.887 | 0.000157 / 2.09e-05 | 0.68 / 0.80 |
| IOPadOut4mA | tt_125 | 0.519 / 0.522 | 0.11 / 0.0748 | 0.51 / 0.60 |
| IOPadOut4mA | tt_25 | 0.69 / 0.693 | 0.00431 / 0.00123 | 0.61 / 0.68 |
| IOPadTriOut16mA | ff_-40 | 1.34 / 1.35 | 0.00743 / 0.00384 | 0.63 / 0.69 |
| IOPadTriOut16mA | ff_125 | 0.786 / 0.792 | 2.01 / 1.37 | 0.47 / 0.53 |
| IOPadTriOut16mA | fnsp_25 | 0.571 / 0.574 | 0.0519 / 0.0266 | 0.55 / 0.64 |
| IOPadTriOut16mA | snfp_25 | 0.798 / 0.801 | 0.00855 / 0.00912 | 0.67 / 0.67 |
| IOPadTriOut16mA | ss_-40 | 0.519 / 0.522 | 6.54e-05 / 2.81e-05 | 0.72 / 0.86 |
| IOPadTriOut16mA | ss_125 | 0.31 / 0.313 | 0.0541 / 0.0442 | 0.55 / 0.65 |
| IOPadTriOut16mA | tt_-40 | 0.884 / 0.887 | 0.000445 / 0.000195 | 0.76 / 0.79 |
| IOPadTriOut16mA | tt_125 | 0.519 / 0.522 | 0.332 / 0.245 | 0.51 / 0.60 |
| IOPadTriOut16mA | tt_25 | 0.69 / 0.693 | 0.0105 / 0.00648 | 0.61 / 0.68 |
| IOPadTriOut30mA | ff_-40 | 1.34 / 1.35 | 0.00743 / 0.00384 | 0.63 / 0.69 |
| IOPadTriOut30mA | ff_125 | 0.786 / 0.792 | 2.01 / 1.37 | 0.47 / 0.53 |
| IOPadTriOut30mA | fnsp_25 | 0.571 / 0.574 | 0.0519 / 0.0266 | 0.55 / 0.64 |
| IOPadTriOut30mA | snfp_25 | 0.798 / 0.801 | 0.00855 / 0.00912 | 0.67 / 0.67 |
| IOPadTriOut30mA | ss_-40 | 0.519 / 0.522 | 6.54e-05 / 2.81e-05 | 0.72 / 0.86 |
| IOPadTriOut30mA | ss_125 | 0.31 / 0.313 | 0.0541 / 0.0442 | 0.55 / 0.65 |
| IOPadTriOut30mA | tt_-40 | 0.884 / 0.887 | 0.000445 / 0.000195 | 0.76 / 0.79 |
| IOPadTriOut30mA | tt_125 | 0.519 / 0.522 | 0.332 / 0.245 | 0.51 / 0.60 |
| IOPadTriOut30mA | tt_25 | 0.69 / 0.693 | 0.0105 / 0.00648 | 0.61 / 0.68 |
| IOPadTriOut4mA | ff_-40 | 1.34 / 1.35 | 0.00743 / 0.00384 | 0.63 / 0.69 |
| IOPadTriOut4mA | ff_125 | 0.786 / 0.792 | 2.01 / 1.37 | 0.47 / 0.53 |
| IOPadTriOut4mA | fnsp_25 | 0.571 / 0.574 | 0.0519 / 0.0266 | 0.55 / 0.64 |
| IOPadTriOut4mA | snfp_25 | 0.798 / 0.801 | 0.00855 / 0.00912 | 0.67 / 0.67 |
| IOPadTriOut4mA | ss_-40 | 0.519 / 0.522 | 6.54e-05 / 2.81e-05 | 0.72 / 0.86 |
| IOPadTriOut4mA | ss_125 | 0.31 / 0.313 | 0.0541 / 0.0442 | 0.55 / 0.65 |
| IOPadTriOut4mA | tt_-40 | 0.884 / 0.887 | 0.000445 / 0.000195 | 0.76 / 0.79 |
| IOPadTriOut4mA | tt_125 | 0.519 / 0.522 | 0.332 / 0.245 | 0.51 / 0.60 |
| IOPadTriOut4mA | tt_25 | 0.69 / 0.693 | 0.0105 / 0.00648 | 0.61 / 0.68 |
