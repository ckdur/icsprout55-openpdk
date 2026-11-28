248 simulations, 0 without result: []

## Output drive (IOL at pad 0.4 V output low, IOH at pad 2.4 V output high; mA)
| cell | tt 25C | tt -40C | tt 125C | ss 125C (1.08/2.97 V) | ff -40C (1.32/3.63 V) | fnsp | snfp |
|---|---|---|---|---|---|---|---|
| IOPadInOut4mA | 1.8 / 4.0 | 2.2 / 4.8 | 1.5 / 3.2 | 1.2 / 1.8 | 2.5 / 7.2 | 2.0 / 3.7 | 1.6 / 4.4 |
| IOPadInOut16mA | 7.3 / 16.2 | 8.8 / 19.3 | 5.9 / 12.9 | 4.6 / 7.1 | 10.2 / 28.6 | 8.1 / 14.7 | 6.4 / 17.6 |
| IOPadInOut30mA | 13.7 / 30.3 | 16.5 / 36.1 | 11.1 / 24.1 | 8.7 / 13.2 | 19.1 / 53.7 | 15.3 / 27.5 | 12.1 / 33.0 |
| IOPadOut4mA | 1.8 / 4.0 | 2.2 / 4.8 | 1.5 / 3.2 | 1.2 / 1.8 | 2.5 / 7.2 | 2.0 / 3.7 | 1.6 / 4.4 |
| IOPadOut16mA | 7.3 / 16.2 | 8.8 / 19.3 | 5.9 / 12.9 | 4.6 / 7.1 | 10.2 / 28.6 | 8.1 / 14.7 | 6.4 / 17.6 |
| IOPadOut30mA | 13.7 / 30.3 | 16.5 / 36.1 | 11.1 / 24.1 | 8.7 / 13.2 | 19.1 / 53.7 | 15.3 / 27.5 | 12.1 / 33.0 |
| IOPadTriOut4mA | 1.8 / 4.0 | 2.2 / 4.8 | 1.5 / 3.2 | 1.2 / 1.8 | 2.5 / 7.2 | 2.0 / 3.7 | 1.6 / 4.4 |
| IOPadTriOut16mA | 7.3 / 16.2 | 8.8 / 19.3 | 5.9 / 12.9 | 4.6 / 7.1 | 10.2 / 28.6 | 8.1 / 14.7 | 6.4 / 17.6 |
| IOPadTriOut30mA | 13.7 / 30.3 | 16.5 / 36.1 | 11.1 / 24.1 | 8.7 / 13.2 | 19.1 / 53.7 | 15.3 / 27.5 | 12.1 / 33.0 |

## Transient into 10 pF (tr / tf 10-90 %, tpd rise / fall; ns), VOH / VOL reached
| cell | tt 25C | ss 125C | ff -40C | worst VOH / VOL over all corners |
|---|---|---|---|---|
| IOPadInOut4mA | 5.65 / 7.31, 3.44 / 4.32 | 8.73 / 11.06, 5.53 / 6.75 | 4.11 / 5.43, 2.49 / 3.13 | VIO-0.005 / 0.014 V |
| IOPadInOut16mA | 1.55 / 1.92, 1.95 / 1.78 | 2.42 / 2.90, 3.31 / 2.99 | 1.12 / 1.44, 1.36 / 1.22 | VIO+0.000 / 0.000 V |
| IOPadInOut30mA | 1.11 / 1.40, 1.99 / 1.72 | 1.74 / 2.05, 3.38 / 2.86 | 0.80 / 1.10, 1.37 / 1.21 | VIO+0.000 / 0.000 V |
| IOPadOut4mA | 5.64 / 7.30, 3.43 / 4.27 | 8.72 / 11.04, 5.48 / 6.68 | 4.10 / 5.42, 2.50 / 3.11 | VIO-0.005 / 0.013 V |
| IOPadOut16mA | 1.55 / 1.92, 1.94 / 1.75 | 2.42 / 2.91, 3.26 / 2.94 | 1.12 / 1.44, 1.36 / 1.20 | VIO+0.000 / 0.000 V |
| IOPadOut30mA | 1.11 / 1.41, 1.97 / 1.69 | 1.74 / 2.06, 3.33 / 2.82 | 0.80 / 1.10, 1.37 / 1.20 | VIO+0.000 / 0.000 V |
| IOPadTriOut4mA | 5.64 / 7.30, 3.44 / 4.31 | 8.72 / 11.04, 5.52 / 6.74 | 4.10 / 5.42, 2.49 / 3.13 | VIO-0.005 / 0.014 V |
| IOPadTriOut16mA | 1.55 / 1.92, 1.95 / 1.77 | 2.42 / 2.90, 3.31 / 2.98 | 1.12 / 1.44, 1.36 / 1.22 | VIO+0.000 / 0.000 V |
| IOPadTriOut30mA | 1.11 / 1.40, 1.99 / 1.72 | 1.74 / 2.04, 3.37 / 2.86 | 0.80 / 1.10, 1.37 / 1.21 | VIO+0.000 / 0.000 V |

## Disabled output leakage (pad at 0 V / at IOVDD; worst over corners)
- IOPadInOut16mA: 3.33 nA
- IOPadInOut30mA: 6.22 nA
- IOPadInOut4mA: 0.844 nA
- IOPadTriOut16mA: 3.32 nA
- IOPadTriOut30mA: 6.22 nA
- IOPadTriOut4mA: 0.84 nA

## Input threshold (pad voltage where p2c crosses VDD/2; V)
| cell | corner | up | down | p2c at pad 0.8 V | p2c at 2.0 V |
|---|---|---|---|---|---|
| IOPadInOut4mA | ff_-40 | 0.657402 | 0.657402 | 1.32 | 1.32 |
| IOPadInOut4mA | ff_125 | 0.647272 | 0.647272 | 1.31987 | 1.3199 |
| IOPadInOut4mA | fnsp_25 | 0.542514 | 0.542514 | 1.2 | 1.2 |
| IOPadInOut4mA | snfp_25 | 0.647509 | 0.647509 | 1.2 | 1.2 |
| IOPadInOut4mA | ss_-40 | 0.532632 | 0.532632 | 1.08 | 1.08 |
| IOPadInOut4mA | ss_125 | 0.542448 | 0.542448 | 1.08 | 1.08 |
| IOPadInOut4mA | tt_-40 | 0.592487 | 0.592487 | 1.2 | 1.2 |
| IOPadInOut4mA | tt_125 | 0.593669 | 0.593669 | 1.19998 | 1.19998 |
| IOPadInOut4mA | tt_25 | 0.596203 | 0.596203 | 1.2 | 1.2 |
| IOPadIn | ff_-40 | 0.657402 | 0.657402 | 1.32 | 1.32 |
| IOPadIn | ff_125 | 0.647272 | 0.647272 | 1.31987 | 1.3199 |
| IOPadIn | fnsp_25 | 0.542514 | 0.542514 | 1.2 | 1.2 |
| IOPadIn | snfp_25 | 0.647509 | 0.647509 | 1.2 | 1.2 |
| IOPadIn | ss_-40 | 0.532632 | 0.532632 | 1.08 | 1.08 |
| IOPadIn | ss_125 | 0.542448 | 0.542448 | 1.08 | 1.08 |
| IOPadIn | tt_-40 | 0.592487 | 0.592487 | 1.2 | 1.2 |
| IOPadIn | tt_125 | 0.593669 | 0.593669 | 1.19998 | 1.19998 |
| IOPadIn | tt_25 | 0.596203 | 0.596203 | 1.2 | 1.2 |

## Power sequencing (tt 25C; one supply at 0 V; currents in uA, pad at 0 V / at the remaining IO level)
| cell | off | I(vdd) pad0 | I(iovdd) pad0 | I(pad) pad0 | I(vdd) padhigh | I(iovdd) padhigh | I(pad) padhigh |
|---|---|---|---|---|---|---|---|
| IOPadAnalog | iovddoff | -0 | -2.5e-23 | 1.24e-23 | -0 | -2.5e-23 | 1.24e-23 |
| IOPadAnalog | vddoff | -0 | 0.000294 | -0.000294 | -0 | 8.4e-13 | 0.000103 |
| IOPadIOVdd | iovddoff | -0 | 3.28e-21 | -0 | -0 | 3.28e-21 | -0 |
| IOPadIOVdd | vddoff | -0 | 0.00114 | -0 | -0 | 0.00114 | -0 |
| IOPadInOut4mA | iovddoff | 0.00716 | 5.79e-19 | 1.25e-24 | 0.00716 | 5.79e-19 | 1.25e-24 |
| IOPadInOut4mA | vddoff | -1.33e-15 | 5.31e+03 | -5.04e+03 | -7.92e-16 | 270 | 2.23e-05 |
| IOPadIn | iovddoff | 0.000678 | 1.15e-29 | -4.4e-26 | 0.000678 | 1.15e-29 | -4.4e-26 |
| IOPadIn | vddoff | -1.77e-16 | 9.9e-06 | -9.9e-06 | -4.45e-17 | 2.58e-15 | 1.33e-05 |
| IOPadOut30mA | iovddoff | 0.00123 | 3.29e-22 | 9.37e-24 | 0.00123 | 3.29e-22 | 9.37e-24 |
| IOPadOut30mA | vddoff | -9.94e-17 | 3.84e+04 | -3.78e+04 | -9.94e-17 | 539 | 10.3 |
| IOPadOut4mA | iovddoff | 0.00123 | 3.45e-22 | 1.25e-24 | 0.00123 | 3.45e-22 | 1.25e-24 |
| IOPadOut4mA | vddoff | -9.94e-17 | 5.58e+03 | -5.04e+03 | -9.94e-17 | 539 | 1.38 |
| IOPadVdd | iovddoff | 0.000301 | -0 | -0 | 0.000301 | -0 | -0 |
| IOPadVdd | vddoff | 3.28e-21 | -0 | -0 | 3.28e-21 | -0 | -0 |
