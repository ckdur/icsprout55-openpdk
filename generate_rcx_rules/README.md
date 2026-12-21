# OpenRCX rules from the vendor StarRC ITF

The OpenRCX rules in `icsprout55/libs.tech/librelane/rcx/`, the per corner tech LEFs
`icsprout55/libs.tech/librelane/N551P6M_ecos{,_max,_min}.lef` and `rcx/layers_rc.tcl` (`LAYERS_RC`,
`VIAS_R`) are generated here from the StarRC ITF files of the public `icsprout55-pdk` (ICS55 v2, since `70ca233`):

    ../icsprout55-pdk/techfile/itf/ICsprout55_<corner>.itf

(byte identical to the vendor kit's `StarRC/ITF/ICsprout_55LLULP_StarRC_1P6M_5Ic_V1p1_<corner>.itf` except for the
`TECHNOLOGY` line, which has `_StarRC` removed)

(TYP, Cbest, Cworst, RCbest, RCworst). An ITF is the process cross-section that StarRC's field solver
takes as input: every dielectric (thickness, ER), every conductor (thickness, WMIN/SMIN, RPSQ, CRT1/CRT2)
and every via (RPV). `hacking/decrypted_output/kItf*.txt` (recovered from the ECOS `libircx_ics55.so`) are
the same files. The vendor's own `itf_to_ict.pl` conversion (`innovus/captbl/ict/*.ict` in the 9-track
kit) gives exactly the layer heights that `itf.py` computes.

## Public source: upstream `techfile/*.tech`

Upstream icsprout55-pdk (ICS55 v2, `techfile/tech/ICsprout55_<corner>.tech`) publishes the same cross-section
for the five corners, without the poly / diffusion conductors and the contacts, which OpenRCX does not use.
`itf.py` reads both formats (by the `.tech` suffix), so every command below also works with
`ITF=../icsprout55-pdk/techfile/itf/ICsprout55` and `<corner>.tech` (the submodule has the files once it is
moved to ICS55 v2). Checked 2026-11-27: metals, vias and the permittivity profile are identical to the ITF in
all five corners (ILD1b1 is written 0.035 um thinner only because the ITF measures it from the gate oxide
and so includes ILD1a), and the shipped rules, `layers_rc.tcl` and tech LEF resistances come out the same
(only the technology name in the headers changed). They were rewritten from the stored FasterCap
solutions, not solved again. Upstream's `.captab` capacitance tables are not an input (one width per layer);
as a cross check, our TYP solutions at those widths agree with them: vendor total capacitance 2 % higher in
the median (574 points with two equal neighbour spacings, 84 isolated lines).

## Files

- `itf.py` — ITF reader; builds the bottom-up planar stack (conductors sit on the dielectric below them,
  `MEASURED_FROM` handled, conformal coatings taken at their field thickness).
- `patterns.py` — writes a FasterCap 2D input for one cross-section (three parallel lines on a layer,
  optional ground planes on the layers below/above, substrate at z = 0, every dielectric interface), runs
  FasterCap and reads the last (converged) capacitance matrix.
- `itf2rcx.py` — solves every OpenRCX context (OVER u, UNDER o, OVER u UNDER o; widths 1–20× min,
  spacings 1–20× min up to 8 um, plus the isolated line) and writes the rules file; `--csv` keeps the
  solutions, `--from-csv` rewrites rules / Tcl without solving, `--tcl` writes `LAYERS_RC` / `VIAS_R`.
  Results are cached in `<csv>.cache` as they come, so an interrupted run resumes.
- `itf2lef.py` — copy of the vendor tech LEF with RPERSQ / cut / via resistances from the ITF at a
  temperature (OpenRCX runs with `-lef_res` in LibreLane, so SPEF resistance comes from the LEF).
- `solutions/<corner>.csv` — the FasterCap solutions used for the shipped rules (fF/um of physical length,
  drawn width/spacing).

The older `Makefile` / `do.sh` / `data/process` / `scripts/` flow (OpenRCX v2 pattern generation with a
guessed stack) is superseded and kept for reference.

## Commands

FasterCap 6.0.7 (`FastFieldSolvers`, `FasterCap_v2`), headless build; the CMake project does not pass the
wxWidgets flags to its sub-libraries, so give them globally (needs `libwxgtk3.2-dev`):

```bash
CXXFLAGS="$(wx-config --version=3.2 --cxxflags base)" cmake <FasterCap_v2>/FasterCap \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -DFASTFIELDSOLVERS_HEADLESS=ON \
    -DCMAKE_EXE_LINKER_FLAGS="$(wx-config --version=3.2 --libs base)" \
    -DCMAKE_CXX_STANDARD_LIBRARIES="$(wx-config --version=3.2 --libs base)"
make
```

```bash
export FASTERCAP=/path/to/FasterCap
ITF=../icsprout55-pdk/techfile/itf/ICsprout55
LT=../icsprout55/libs.tech/librelane
# rules (~4 h per corner on 32 cores; FasterCap uses 8 OpenMP threads per run, so -j = cores / 8)
python3 itf2rcx.py ${ITF}_TYP.itf     $LT/rcx/ics55_typ.rules     --csv solutions/TYP.csv     -j 4
python3 itf2rcx.py ${ITF}_RCworst.itf $LT/rcx/ics55_rcworst.rules --csv solutions/RCworst.csv -j 4
python3 itf2rcx.py ${ITF}_RCbest.itf  $LT/rcx/ics55_rcbest.rules  --csv solutions/RCbest.csv  -j 4
# Cworst / Cbest (2026-12-05; no STA corner uses them: LibreLane corner patterns cmax_* / cmin_*, 25 C)
python3 itf2rcx.py ${ITF}_Cworst.itf  $LT/rcx/ics55_cworst.rules  --csv solutions/Cworst.csv  -j 1   # -j 1: one FasterCap, 8 threads
python3 itf2rcx.py ${ITF}_Cbest.itf   $LT/rcx/ics55_cbest.rules   --csv solutions/Cbest.csv   -j 1
# LAYERS_RC / VIAS_R from the stored solutions
for c in "TYP nom 25" "RCworst max 125" "RCbest min -40"; do set -- $c
  python3 itf2rcx.py ${ITF}_$1.itf /dev/null --from-csv solutions/$1.csv --tcl /tmp/$1.tcl --glob "$2_*" --temp $3
done
for c in "Cworst cmax" "Cbest cmin"; do set -- $c
  python3 itf2rcx.py ${ITF}_$1.itf /dev/null --from-csv solutions/$1.csv --tcl /tmp/$1.tcl --glob "$2_*" --temp 25
done; cat /tmp/TYP.tcl /tmp/RCworst.tcl /tmp/RCbest.tcl /tmp/Cworst.tcl /tmp/Cbest.tcl > $LT/rcx/layers_rc.tcl
# tech LEFs
B=../icsprout55-pdk/prtech/techLEF/N551P6M_ecos.lef
python3 itf2lef.py $B ${ITF}_TYP.itf     25  $LT/N551P6M_ecos.lef
python3 itf2lef.py $B ${ITF}_RCworst.itf 125 $LT/N551P6M_ecos_max.lef
python3 itf2lef.py $B ${ITF}_RCbest.itf  -40 $LT/N551P6M_ecos_min.lef
python3 itf2lef.py $B ${ITF}_Cworst.itf  25  $LT/N551P6M_ecos_cmax.lef
python3 itf2lef.py $B ${ITF}_Cbest.itf   25  $LT/N551P6M_ecos_cmin.lef
# then the rules added on top (each re-runnable, in place): antenna and via array spacing
# (hacking/svrf2klayout/ant2lef.py, cutspacing2lef.py, see its README; pass the _cmax / _cmin LEFs as well), and last (it replaces the
# plain cut SPACING that cutspacing2lef.py looks for) the dense line-end spacing MET1_S_5 /
# M2_S_5..M5_S_5 and the different-net via spacing V1_S_3..V4_S_3
python3 ../hacking/spacing2lef.py $LT/N551P6M_ecos.lef $LT/N551P6M_ecos_max.lef $LT/N551P6M_ecos_min.lef \
    $LT/N551P6M_ecos_cmax.lef $LT/N551P6M_ecos_cmin.lef
```

The shipped files were written with `--from-csv` (rules and `--tcl`); TYP / RCworst / RCbest (rules, Tcl, tech LEFs)
from the upstream `techfile/tech/ICsprout55_<corner>.tech`, Cworst / Cbest from the vendor `.itf` (the header line names
the source; the values differ by at most 1e-5 relative, rounding in the last printed digit). With these sources
every output reproduces byte-identically (checked 2026-12-12).

## Method

- **Half node shrink.** The ITF has `HALF_NODE_SCALE_FACTOR = 0.9` (the xRC deck `PEX MAGNIFY 0.9`): layouts are
  drawn at 65 nm style dimensions (LEF MET2 width 0.1) and shrunk by 0.9 for extraction (ITF WMIN 0.09).
  The cross-sections are solved at drawn × 0.9; the rules are indexed by drawn width / spacing and give
  capacitance per drawn length (× 0.9). Sheet resistance is per square and unchanged.
- **Capacitive etch.** Every ITF conductor has a lateral `CAPACITIVE_ONLY_ETCH` per side (0 in TYP; M1
  +-0.0081, M2-M5 +-0.009, TM +-0.036 um physical; negative in Cworst / RCbest = wider lines, narrower spaces,
  positive in Cbest / RCworst). The capacitance is solved at physical width - 2 x etch and spacing + 2 x etch
  (same pitch); resistance stays per drawn square without it. Applied since 2026-12-12: the four non-TYP
  corners were re-solved then (solutions made before must not be reused, the CSV keys are drawn geometry
  only); TYP is unchanged.
- **Patterns.** Three lines of width w, spacing s; the middle one is excited. `cc` is its coupling to one
  neighbour, `fringe` half of the rest (substrate, planes, far lines), which is what OpenRCX adds per side
  (`extRCModel::readRCvalues`, `extMeasureRC::OverUnder`). The last row of every table is the isolated line
  (OpenRCX uses it for wires without neighbours). Neighbour layers are full ground planes. DIAGUNDER tables
  are not generated (DIAGMODEL off).
- **FasterCap.** Automatic mode (`-a`) is not used: on these inputs (long planes, 35–75 nm thin dielectric
  layers) it stops on under-refined meshes and was off by up to 40%. A fixed mesh `-m` scaled to the domain
  keeps the panel size at 0.04 um (× min width / 0.09 on TM / RDL); against a 5× finer mesh this is within
  0.5%. The lateral half extent is 4 um with a plane above, otherwise 3 × the line height (4 … 16 um), plus
  the pattern itself; an isolated TM line still changes by 2% from 8 to 16 um. `-f0.05` keeps the solver in
  core (FasterCap underestimates the free memory and its out-of-core mode fails on these inputs).

## Validation

- **Vendor Innovus cap table** (`ICsprout55_pr_techfile/innovus/captbl/captbl/*TYP.captbl`, BASIC table: line
  between full planes on the adjacent layers, physical units). FasterCap on the same geometry:

  | layer (environment) | w / s (um) | vendor Ctot / Cc (fF/um) | FasterCap Ctot / Cc |
  |---|---|---|---|
  | M2 (M1 / M3)  | 0.09 / 0.09 | 0.2422 / 0.0751 | 0.2425 / 0.0763 (converged mesh) |
  | TM (M5 / RDL) | 0.36 / 0.36 | 0.3019 / 0.1173 | 0.2991 / 0.1141 |
  | TM (M5 / RDL) | 0.36 / 1.08 | 0.1816 / 0.0310 | 0.1812 / 0.0309 |
  | TM (M5 / RDL) | 0.36 / iso  | 0.1667          | 0.1668          |

  The vendor table itself scatters by about 3% (e.g. M2 0.090 / 0.81: 0.1758 between two rows of 0.1696).
- **OpenRCX round trip.** 100 um MET2 lines, drawn 0.1 / 0.1, extracted with the TYP rules: middle line
  18.98 fF total, 8.78 fF to each neighbour, 1.42 fF ground; isolated line 5.48 fF; 91.5 Ω. Expected from the
  solutions (× 0.9 × 100 um): 18.97, 8.77, 1.42, 5.47 fF; 91.4 Ω. Same pattern on the other corners: RCworst
  (`_max` LEF, 125 C) 17.84 fF vs 17.82, 157 Ω; RCbest (`_min` LEF, −40 C) 20.13 fF vs 20.11, 52.7 Ω.

## Limitations

- 2D: line ends, vias and crossing wires are only seen through OpenRCX's own context handling.
- Conformal dielectrics (ILD1a over poly, PASS5/6 over RDL) are planar at their field thickness; RDL is only
  used for pad routes.
- OpenRCX picks the next lower table width (no interpolation across widths); widths beyond 20× min use
  the 20× table.
- Resistance: the tech LEF holds one value per layer per RC corner at the corner temperature (TYP 25 C,
  RCworst 125 C, RCbest −40 C), so e.g. a `max_*` corner at another temperature still uses 125 C.
- Calibre xRC itself cannot run here (the local Calibre 2012.2 is older than the decks). Its capacitance
  models were evaluated directly on the same line patterns instead: `docs/xrc_correlation.md` (all five
  corners: total C median within +-1.5 %, coupling 2 - 6 % below xRC at 1.5 - 6x minimum spacing).

## Cworst / Cbest (2026-12-05)

Rules `rcx/ics55_cworst.rules` / `ics55_cbest.rules`, tech LEFs `N551P6M_ecos_cmax.lef` / `_cmin.lef` (resistance at
25 C) and the `cmax_*` / `cmin_*` entries of `layers_rc.tcl`, `TECH_LEFS` and `RCX_RULESETS` in `config.tcl`. No STA
corner uses them (the corner patterns are for user defined corners). Solutions in `solutions/{Cworst,Cbest}.csv`.
Check on `demo_counter` (routed, 9TSVT, OpenRCX `-lef_res`, 31 signal nets), total over all nets, with the
capacitive etch (2026-12-12; before it in brackets): capacitance Cbest 0.0274 pF (0.0286), RCworst 0.0300 (0.0314),
typ 0.0312 (0.0312, identical SPEF), RCbest 0.0326 (0.0312), Cworst 0.0384 (0.0365); resistance unchanged: Cbest
747 ohm, typ 637, Cworst 527, RCbest 448, RCworst 945 (the C corners trade R against C, Cworst has the thick low
resistance wires). Derived from the ITF only, not correlated to a foundry extraction; the vendor xRC capacitance
models agree within +-1.5 % median total C per layer in every corner (`docs/xrc_correlation.md`).
