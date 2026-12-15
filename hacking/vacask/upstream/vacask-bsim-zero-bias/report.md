# BSIM3 / BSIM4: drain conductance lost at exactly Vds = 0 (all four models)

Draft for https://codeberg.org/arpadbuermen/VACASK/issues (the translator part could also go to
https://codeberg.org/arpadbuermen/VADistiller/issues). Not filed. Attach the files of this folder.

**Versions:** VACASK 0.3.4-148-g9ca4982 (binaries used); line numbers are of main 7ebc0b0
(2026-12-15), which has the same statements (`devices/spice/bsim3v3.va` was regenerated since
9ca4982, the rest is unchanged apart from a header). VADistiller main 1158733 on ngspice
`vadng-pre-48` 43958eb1f. OpenVAF `openvaf-r` as installed with VACASK.

## Summary

At exactly Vds = 0 the ac drain conductance of every BSIM model shipped with VACASK is gmin
instead of the channel conductance: `sp_bsim4v8`, `sp_bsim3v3` (`devices/spice`, VADistiller)
and the Cogenda `bsim4` (`devices/bsim4v8.va`), `bsim3` (`devices/bsim3v3.va`). Part of the drain
capacitance is missing as well, and in all but the Cogenda `bsim3` the junction capacitance at
exactly zero junction bias. Vds = 0 is the normal operating point of a pass gate, a
transmission gate or a sampling switch without dc current, so ac, noise and pole-zero analyses
see an open switch there. A step of 1 uV either side gives the right values, which makes it
easy to miss.

## Reproduction

`zero_bias.sim`: NMOS with the default card (BSIM3: `vth0=0.5 tox=4e-9`, its default card does not
conduct at l = 0.1 um, in ngspice either), w = 1 um, l = 0.1 um, ad = as = 0.5 um2, pd = ps =
2 um, ac source on the drain, Vgs = 0 / 1.2 V, Vds = -1 uV / 0 / +1 uV, 1 MHz.
`sh run.sh MODEL MODULE [PARAMS]` prints G = -Re(i(vd)) and C = -Im(i(vd)) / (2 pi f).
`zero_bias.cir` is the ngspice reference. Everything in `results.txt`; at Vgs = 1.2 V:

| model | G at -1 uV | G at 0 | G at +1 uV | C at 0 (fF) | C at +1 uV (fF) |
|---|---|---|---|---|---|
| `sp_bsim4v8` | 2.62807e-3 | **1.0e-12** | 2.62807e-3 | **1.137** | 3.103 |
| `bsim4` (Cogenda) | 2.60450e-3 | **1.0e-12** | 2.60449e-3 | **1.137** | 3.103 |
| `sp_bsim3v3` | 1.57873e-3 | **1.0e-12** | 1.57872e-3 | **0.856** | 2.658 |
| `bsim3` (Cogenda) | 1.55602e-3 | **1.0e-12** | 1.55602e-3 | **2.107** | 3.330 |
| ngspice-47 BSIM4 4.8 | 2.62807e-3 | 2.62808e-3 | 2.62807e-3 | 3.10323 | 3.10323 |
| ngspice-47 BSIM3 3.3.0 | 1.57873e-3 | 1.57873e-3 | 1.57872e-3 | 2.65779 | 2.65779 |

With the gate off (Vgs = 0) the drain junction capacitance czbd + czbdsw + czbdswg = 1.25 fF is
missing at Vds = 0: `sp_bsim4v8` and `bsim4` 1.144 instead of 2.394 fF, `sp_bsim3v3` 0.878
instead of 2.128 fF (`bsim3` keeps it). The step between -1 uV and +1 uV at Vgs = 1.2 V is BSIM's charge partition
(xpart = 0) flipping with the source / drain swap, the same in ngspice.

## Cause

At exactly zero bias the C code (BSIM4 `b4ld.c`, BSIM3 `b3ld.c`) sets a value to 0 to remove
round-off and keeps the hand-coded derivative, which is the limit from both sides:

    if (Vds == 0.0) { Vdseff = 0.0; dVdseff_dVg = 0.0; dVdseff_dVb = 0.0; }   /* dVdseff_dVd kept */
    if (vbs_jct == 0.0) { qbs = 0.0; capbs = czbs + czbssw + czbsswg; }

Verilog-A differentiates the assignment instead, and the derivative of a constant 0 is 0, so
gds (through Vdseff), the capacitances that depend on VdseffCV and the junction capacitance
vanish at that one point. The statements in VACASK main:

* `devices/spice/bsim4v8.va`: `Vdseff = 0.0` 7053, `VdseffCV = 0.0` 8512 and 8715,
  `BSIM4qbs = 0.0` 8852, `BSIM4qbd = 0.0` 8895
* `devices/spice/bsim3v3.va`: 3085; 3747, 3964; `BSIM3qbs` 4079, `BSIM3qbd` 4122
* `devices/bsim4v8.va`: 10186; 11916, 12054; `BSIM4qbs` 12121, `BSIM4qbd` 12161
* `devices/bsim3v3.va`: 6039; 6843, 6977 (its junction charges keep their slope)

## Fix

**VADistiller** (`vadistiller_zero_bias.patch`, `xlat_bsim4v8.py` and `xlat_bsim3v3.py`): a
transformation in `customize()` writes each value as zero times the derivative the C code
keeps, `Vdseff = Vds*dVdseff_dVd`, `VdseffCV = Vds*dVdseffCV_dVd`, `qbs = vbs*(czbs+czbssw+
czbsswg)`, `qbd = vbd*(czbd+czbdsw+czbdswg)`: the same value, and the automatic derivative is
now the C code's. It counts the blocks it rewrites and stops if the C code changes. BSIM4's
`Vdseff = 0.0` without derivatives (the `tnoiMod = 0` noise code, line 8113) is left alone. Regenerated
from 43958eb1f, the models differ from VACASK main in these lines only
(`regenerated_models.diff`; `bsim4v8.va` also in the mobility line below).

**Cogenda models** (`vacask_cogenda_zero_bias.patch`, `devices/bsim4v8.va` and
`devices/bsim3v3.va`): they compute no derivative there, so the slope is written out. With
T1 = Vdsat - Vds - delta, Vdseff = Vdsat - (T1 + sqrt(T1^2 + 4 delta Vdsat)) / 2 has at Vds = 0
the slope Vdsat / (Vdsat + delta) in Vds and 0 in Vdsat (its only other input); the `else` forms
in the code are the same function. So at Vds = 0

    Vdseff = Vds * Vdsat / (Vdsat + BSIM4delta);            // BSIM3: BSIM3delta
    VdseffCV = Vds * VdsatCV / (VdsatCV + `DELTA_4);

is exactly 0 with the C code's derivatives. `bsim4` gets the junction charges as above; the noise
`Vdseff = 0.0` of `bsim4` (11677) is left alone.

## Verification

* All four patched models compile with `openvaf-r` without warnings; `results.txt`: every model
  is continuous at Vds = 0, the VADistiller ones agree with ngspice-47 to the six digits it
  prints (BSIM4 2.62808e-3 S, 3.10323 fF; BSIM3 1.57873e-3 S, 2.65779 fF; gate off 2.39367 /
  2.12841 fF). The unchanged Cogenda sources recompiled, and `sp_bsim4v8` regenerated with the
  unchanged translator, give the shipped models' results digit for digit.
* 24 switch cases of a 55 nm foundry library (BSIM4 cards run as BSIM4.8.3; core, 2.5 V and
  3.3 V devices, n / p, three corners, ac at Vds = 0 and 50 mV, with and without junctions):
  `sp_bsim4v8` against ngspice-47's BSIM4 differs by up to 107 % (largest |a - b| / (|b| +
  1e-18 A) over all ac currents); with the patched translator (and ngspice-47's mobility line,
  to compare like with like) 8.7e-7 in one case and at most 5.3e-13 in the others.

## Also in `devices/spice/bsim4v8.va`: ngspice-47's mobility line

Line 5489 `BSIM4u0temp = sd_BSIM4u0temp*mulu0;` is ngspice-47's BSIM4 bug: the stress (`ku0`)
and well proximity (`ku0we`) factors of the mobility are dropped (fixed in ngspice `pre-master-48`
by 3e8a21a, 2026-10-29). The header names ngspice-47-240-g43958eb1f, which has the fix, but
the line is the old one; the body is the one of 9ca4982 (generated from 6476dc598), and 72d7cd5
changed only the header. VADistiller main on 43958eb1f writes `BSIM4u0temp =
BSIM4u0temp*mulu0;`. `lod_wpe.sim` (`sh run_lod_wpe.sh MODEL`; plain device against sa = sb =
0.2 um and against sca = 10, each checked with the same factor through `mulu0`): the shipped
model gives lod/ref = wpe/ref = 1.000000 (expected 1.125187 / 1.093303), the regenerated one
the expected values exactly. The Cogenda `bsim4` applies the stress factor (1.125282) and has no
`sca scb scc`. `sp_bsim3v3` is not affected (BSIM3 has no such factors).

Regenerating both `devices/spice` files with the patched VADistiller from 43958eb1f or newer
fixes both points.

## Files

`zero_bias.sim`, `run.sh`, `show.py`, `zero_bias.cir`; `lod_wpe.sim`, `run_lod_wpe.sh`,
`show_lod_wpe.py`; `vadistiller_zero_bias.patch`, `vacask_cogenda_zero_bias.patch`,
`regenerated_models.diff`; `results.txt`.
