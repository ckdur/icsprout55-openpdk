# ngspice BSIM4: stress and well proximity mobility factors dropped (fixed upstream)

**Status (2026-12-16): fixed in ngspice's development branch, nothing to report.** Commit
3e8a21a of `pre-master-48` (2026-10-29: "This repairs commit 50bfc21 ... by applying STI
stress and WPE reduced mobility instead only size dependent mobility", from the discussion
https://sourceforge.net/p/ngspice/discussion/127605/thread/56ed12d6f3/) makes exactly the
change tested here. It is not in a release: ngspice-47 (2026-08-11, SourceForge `master`) has
the bug in all four BSIM4 versions, ngspice-48 will not. Until then ngspice and the VACASK
library (`sp_bsim4v5`, which keeps both factors) differ whenever `sa sb sd` or `sca scb scc` are
set (set-up `vc47` of `../../compare.py` emulates the ngspice-47 line).

## The bug

The temperature code first applies the stress (LOD, `ku0`) and well proximity (WPE, `ku0we`)
factors to the instance mobility and then overwrites it. ngspice-47 `b4v5temp.c`:

    1359  here->BSIM4v5u0temp = pParam->BSIM4v5u0temp * T0;            /* stress */
    1412  here->BSIM4v5u0temp *= T3;                                   /* well proximity */
    1420  here->BSIM4v5u0temp = pParam->BSIM4v5u0temp * here->BSIM4v5mulu0;

The same in `b4v6temp.c` (1578), `b4v7temp.c` (1661) and `b4temp.c` (1763). The fix
(3e8a21a, the same four lines as tested here) multiplies the instance value:
`here->BSIM4v5u0temp = here->BSIM4v5u0temp * here->BSIM4v5mulu0;`.

Affected releases (read from the source of every release, simulated with ngspice-47 only):

| BSIM4 | file | releases with the bug |
|---|---|---|
| 4.5, 4.6 | `b4v5temp.c`, `b4v6temp.c` | ngspice-39 to 47 (26e73c09b added `mulu0` there) |
| 4.7 | `b4v7temp.c` | ngspice-27 to 47 (c44f101c4) |
| 4.8 | `b4temp.c` | ngspice-27 to 44, 46, 47 (45 had no `mulu0` line, 50bfc21 restored it) |

## Reproduction

`lod_wpe_mobility.cir`, `sh run.sh` (`NGSPICE=<binary>`; run it in a folder without a
`.spiceinit`). Per BSIM4 version a plain device (w = l = 1 um, Vgs 1.5 V, Vds 50 mV), one with
sa = sb = 0.2 um (saref = sbref = 1 um) and one with sca = 10, each against a plain device
that gets the same mobility factor through `mulu0`. The cards switch on only the mobility parts
of the two models (`kvth0`, `stk2`, `kvsat`, `kvth0we`, `k2we` stay 0), so the pairs must agree.

`results.txt`: stock ngspice-47 gives lod/ref = wpe/ref = 1 (expected 1.12519 / 1.0933,
-11.1 % / -8.5 %) in all four versions; with the fix the pairs agree to 1.6e-15.

## Verification of the fix

ngspice-47 (tag a80f6e3) with the four lines of 3e8a21a, built from source (`--with-x=no
--disable-debug`, KLU). `make -k check` on that tree with and without the change: 56 PASS and
the same 2 FAIL (`regression/misc` `empty-1.cir`, `test-noise-3.cir`, unrelated) in both, the
BSIM4 QA output identical. The QA cards set neither `ku0` nor `ku0we`, so the QA cannot see the
bug.

## Effect on this PDK

At the library's default `sa` / `sb` ~1e-5 of Id; with `sa sb` from a layout extraction up to
~6 %, with a strong WPE vector 13 - 19 % (`nmod3p3_lp`, sca = 20); suite `mos_lod`, details in
`../../README.md`. ngspice-47 users who simulate extracted netlists should build with 3e8a21a
or wait for ngspice-48.
