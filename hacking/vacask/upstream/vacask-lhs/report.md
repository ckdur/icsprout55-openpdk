# Monte Carlo: Latin hypercube samples 1 and 2 share a bin, the last bin is never used

Draft for https://codeberg.org/arpadbuermen/VACASK/issues. Not filed. Attach the files of this
folder.

**Versions:** VACASK 0.3.4-148-g9ca4982 (binary used); `lib/rpnevalctx.cpp`,
`include/rpnevalctx.h` and `simulator/cmd.cpp` are unchanged in main 7ebc0b0 (2026-12-15).

## Summary

With Latin hypercube sampling (`mc ... lh=1`, the default) every generator draws samples 1 and 2
from the same bin, and the bin the permutation assigns to the last sample is never used. N samples
cover only N - 1 of the N strata, one of them twice, in every generator: the variance reduction
the sampling is meant for is partly lost, worst for small N, the case it is used for. The
`debug=2` dump prints the intended bins, a perfect permutation, so it hides the problem.

## Reproduction

`lhs.sim` (`sh run.sh`): `x = aunif(0.5, 0.5)` (the raw uniform number), `mc s samples=10
seed=1`, one op per sample; `show.py` reads `x` from the ten raw files:

    x   : 0.691136 0.647075 0.907443 0.456985 0.863523 0.108945 0.355618 0.278965 0.522163 0.041867
    bins: 6 6 9 4 8 1 3 2 5 0
    used twice: [6], never used: [7]

With `debug=2` VACASK prints `bin=6, 9, 4, 8, 1, 3, 2, 5, 0, 7` for samples 1 to 10, next to the
values above (sample 2: `bin=9 : unif=0.647075`).

## Cause

`gen()` (`include/rpnevalctx.h:86`) takes the bin `lhPerm[sourceNdx][sample_]`. The first sample
creates the generators in `retrieveOrAdd()` with `sample_ = 0`; every later sample calls
`advance()` (`simulator/cmd.cpp:972`, for `atSam > 0`), which draws all generators and only then
increments `sample_` (`lib/rpnevalctx.cpp:48`). So sample 2 draws with `sample_ = 0` again, sample
k with k - 2, and `lhPerm[...][N - 1]` is never used. `dump()` runs after `advance()` and prints
`lhPerm[ndx][sample_]`, the bin of the next sample.

## Fix

`rpnevalctx_lhs.patch`: increment `sample_` at the start of `advance()`. Sample k then uses
`lhPerm[...][k - 1]`, the dump prints the bin actually used, and `sample_` stays below N
(`advance()` is called N - 1 times). A generator first seen in a later sample takes the bins of
the remaining samples. Ordinary sampling (`lh=0`) does not use `sample_`, and nothing else reads
`sample()`.

## Verification

VACASK could not be rebuilt here (no Boost.Process library). `lhs_check.cpp` compiles the real
`lib/rpnevalctx.cpp` (with `identifier.cpp`, `pool.cpp`) and drives `MCData` as `cmd.cpp` does
(seed, `setLHSamples(N)`, `retrieveOrAdd()` in sample 1, `advance()` before every later sample).
Unchanged, it reproduces the VACASK run above digit for digit; with the patch (`results.txt`):

    x0 values: 0.691136 0.947075 0.407443 0.856985 0.163523 0.308945 0.255618 0.578965 0.022163 0.741867
    x0 bins  : 6 9 4 8 1 3 2 5 0 7  -> each bin once

and with 5 generators and 40 samples every generator uses each bin once (unchanged: one bin twice
and one never, in each of the 5).

## Files

`lhs.sim`, `run.sh`, `show.py`; `lhs_check.cpp`; `rpnevalctx_lhs.patch`; `results.txt`.
