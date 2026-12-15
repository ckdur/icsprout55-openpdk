# Simulator bugs found with the VACASK model library

Found while translating and checking the ngspice model library for VACASK (`../`, SYMBI-99).
Each folder has a reproduction deck, the fix, and `results.txt`. Nothing here has been filed
upstream (status of 2026-12-16).

| Folder | Project | Bug | Status |
|---|---|---|---|
| `ngspice-bsim4-mobility/` | ngspice | BSIM4 4.5 - 4.8 drop the stress (`ku0`) and well proximity (`ku0we`) factors of the mobility | **Fixed upstream** in `pre-master-48` (3e8a21a, 2026-10-29), the same change as tested here; not in a release (ngspice-47 has it). Nothing to report. |
| `vacask-bsim-zero-bias/` | VACASK, VADistiller | All four BSIM models (`sp_bsim3v3`, `sp_bsim4v8`, Cogenda `bsim3`, `bsim4`) lose the drain conductance at exactly Vds = 0, three of them also the junction capacitance at zero junction bias; the shipped `sp_bsim4v8` also has ngspice-47's mobility line | Draft `report.md`; patches for the two VADistiller translators and the two Cogenda files, verified against ngspice-47 |
| `vacask-lhs/` | VACASK | Latin hypercube: samples 1 and 2 use the same bin, the last bin is never used | Draft `report.md`; one-line patch, verified on VACASK's own `MCData` code (VACASK itself not rebuilt) |

Trackers: ngspice https://sourceforge.net/p/ngspice/bugs/, VACASK
https://codeberg.org/arpadbuermen/VACASK/issues, VADistiller
https://codeberg.org/arpadbuermen/VADistiller/issues. On 2026-12-16 no VACASK (206) or
VADistiller (3) issue covered the two VACASK items.

Our VACASK library does not have the BSIM4 problems: `sp_bsim4v5` (`../bsim4v5/`) keeps the
mobility factors and the zero bias derivatives; `--bsim4 v8` (VACASK's `sp_bsim4v8`) has both.
The Latin hypercube bug affects every `mc` run with the default `lh=1`, also `../mc_stat.py`, but
at its 1000 samples one doubled bin is invisible (`../README.md`); with a few samples it is not.

Not written up, and not checked against `pre-master-48`: the other ngspice differences in
`../README.md` (hand-coded BSIM4v5 ac derivatives, `temper` parameters rounded to 6 digits,
subcircuit `m` and behavioral resistor noise, BJT ac without `gdsub` / `irb` derivative, unknown
subcircuit parameters ignored silently).

Versions: VACASK 0.3.4-148-g9ca4982 (tools container) and main 7ebc0b0 (2026-12-15); VADistiller
main 1158733 (2026-11-26) on ngspice `vadng-pre-48` 43958eb1f; ngspice-47 (a80f6e3) and
`pre-master-48` 4e224e0 (2026-12-15).
