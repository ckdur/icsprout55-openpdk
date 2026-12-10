# Parasitic correlation against the vendor Calibre xRC decks (SYMBI-96)

State of 2026-12-10. This file has numbers only: no deck text and no vendor tables. The plaintext xRC
decks (`hacking/decrypted_output/calibre_xrc/<corner>_rules.{C,R}.txt`) are local only and gitignored.
Scripts are in `hacking/xrc_correlation/`.

## 1. Running Calibre xRC: blocked

Flow tried (`hacking/xrc_correlation/run_xrc.sh GDS TOP CDL CORNER OUT`): the vendor LVS deck (expanded,
`RC_EXTRACT FALSE`, `MASK SVDB ... XRC`), then `INCLUDE` of `rules.C`, `rules.R` and the vendor
`XRC/rulefile/<corner>/rules.S` (the `PEX MAP` part, plain text in the kit), then `calibre -lvs -hier`,
`calibre -xrc -pdb`, `calibre -xrc -fmt`. The cell was `INVX1_9TSVT`.

| Tool | Result |
|---|---|
| Calibre 2012.2 (`. 616cad`), plain LVS | runs (license server `lmgrd` was down after the reboot and had to be restarted), INVX1_9TSVT CORRECT |
| same, LVS with `RC_EXTRACT TRUE` | `SYN1` in the TVF generated WPE / LOD `DFM PROPERTY ... VPROPERTY` statements at the end of the deck. Workaround: keep `RC_EXTRACT FALSE` and drop that block, which only the RC_EXTRACT TRUE device statements use |
| same, with the xRC decks | **`INP1 ... superfluous or invalid input object: XACT`** on line 6 of `rules.C`: 2012.2 does not know the xACT / ITF2MIPT2 version header of decks from xCalibrate v2020.2 |
| header changed to `SC v2020.2_14.12` (scratch copy, deleted afterwards) | `Rules file version "v2020.2_14.12" is not supported by this version of xRC "v2012.2_26.20"` |
| header changed to `SC v2011.4_7.0007` | `INP1 ... invalid input object: pex` at the first `PEX PROFILE` statement: the body syntax is newer than the tool too |
| `rules.S` before `rules.C` | `PEX68 specification not supported with this calibrated rules version: pex map` (order must be C, R, S) |
| Calibre 2022.2 binary (partial tree `/opt/ext/xrc2022/tree`, string tables taken from the 2017.1 install) | gets through the deck compilation, but cannot be licensed (`MGLS220: FLEXlm version of vendor daemon is too old`) and segfaults in xRC mode |

So Calibre xRC needs Calibre 2020.2 or newer with a working license for it. The 2016.3 / 2017.1 installs
on the NAS are older than the decks as well. No cell or demo_counter extraction was done with Calibre;
the plan fallback was used instead (steps 1-3).

## 2. Method used: the vendor models evaluated directly

`hacking/xrc_correlation/xrcdeck.py` reads an xRC deck (preprocessor, `VARIABLE`, `PEX TABLE`,
`DFM FUNCTION` tables, model bodies) and evaluates its capacitance / resistance models on a geometry
given by hand. `corr_cap.py` builds the OpenRCX "OVER 0" structure: three parallel lines (drawn width w,
spacing s) on one metal, only the substrate below, nothing above. It evaluates the centre line with the
deck's INTRINSIC PLATE + 2 x INTRINSIC FRINGE (ground) and NEARBODY (coupling to one neighbour) models
at the geometry after `PEX MAGNIFY 0.9`. It then compares the result with our FasterCap solutions
(`generate_rcx_rules/solutions/<corner>.csv`, the source of the OpenRCX rules) in fF per drawn um.

Check of the evaluator: on TYP the isolated line (plate + fringe, no tables) agrees with FasterCap
within 0.3 - 2.7 % on every layer. Coupling and ground agree within a few % (table below). A wrong
reading of the deck would not give that.

The deck lumps coupling to ground beyond `MAXDISTANCE` (default mode; drawn 0.65 um on M1, 1.35 um on M2,
2.1 - 2.8 um on M3-M5, 4.9 um on TM). Past that distance the xRC coupling is 0 and only the total C is
comparable. The summaries count spacings up to that distance only.

kpex (`hacking/kpex/gen_kpex_tech.py`) uses the same ITF stack and FasterCap 2D solutions, so the findings
on the corners apply to it as well. It was not run separately.

## 3. Results

### TYP, minimum width, fF per drawn um (ours = FasterCap = OpenRCX rules; err = ours vs xRC)

| Layer | s (um) | Cc ours | Cc xRC | err % | Cg ours | Cg xRC | err % | Ctot err % |
|---|---|---|---|---|---|---|---|---|
| M1 | 0.09 | 0.0952 | 0.0963 | -1.2 | 0.0172 | 0.0166 | +3.9 | -0.8 |
| M1 | 0.18 | 0.0555 | 0.0577 | -3.8 | 0.0215 | 0.0204 | +5.6 | -2.4 |
| M1 | 0.54 | 0.0223 | 0.0235 | -5.3 | 0.0349 | 0.0330 | +5.7 | -0.8 |
| M1 | iso | | | | 0.0644 | 0.0647 | -0.5 | -0.5 |
| M2 | 0.10 | 0.0877 | 0.0881 | -0.5 | 0.0142 | 0.0142 | +0.4 | -0.4 |
| M2 | 0.20 | 0.0515 | 0.0533 | -3.5 | 0.0176 | 0.0169 | +4.0 | -2.5 |
| M2 | 1.00 | 0.0137 | 0.0147 | -6.8 | 0.0345 | 0.0331 | +4.4 | -0.9 |
| M2 | iso | | | | 0.0548 | 0.0553 | -0.9 | -0.9 |
| M3 | 0.10 | 0.0884 | 0.0886 | -0.2 | 0.0123 | 0.0125 | -1.9 | -0.3 |
| M3 | 0.40 | 0.0315 | 0.0326 | -3.6 | 0.0193 | 0.0181 | +6.5 | -1.4 |
| M3 | iso | | | | 0.0493 | 0.0500 | -1.5 | -1.5 |
| M4 | 0.10 | 0.0890 | 0.0891 | -0.1 | 0.0110 | 0.0120 | -8.1 | -0.6 |
| M4 | 0.40 | 0.0322 | 0.0344 | -6.2 | 0.0175 | 0.0163 | +7.8 | -3.5 |
| M4 | iso | | | | 0.0464 | 0.0471 | -1.5 | -1.5 |
| M5 | 0.10 | 0.0986 | 0.0996 | -1.0 | 0.0108 | 0.0118 | -8.8 | -1.5 |
| M5 | 0.40 | 0.0381 | 0.0406 | -6.3 | 0.0161 | 0.0152 | +5.9 | -4.4 |
| M5 | iso | | | | 0.0468 | 0.0477 | -2.1 | -2.1 |
| TM | 0.40 | 0.1191 | 0.1209 | -1.5 | 0.0152 | 0.0142 | +7.5 | -1.0 |
| TM | 1.60 | 0.0409 | 0.0400 | +2.1 | 0.0246 | 0.0234 | +5.3 | +2.8 |
| TM | iso | | | | 0.0628 | 0.0638 | -1.5 | -1.5 |

### All corners: ours vs xRC of the same corner, median / worst % over all widths (1-20x min) and spacings up to MAXDISTANCE

| Corner | Layer | Cc med / worst | Cg med / worst | Ctot med / worst | isolated med |
|---|---|---|---|---|---|
| TYP | M1 | -2.5 / +13.0 | +1.4 / +6.5 | -1.5 / -6.0 | -0.3 |
| TYP | M2 | -1.9 / +24.7 | +0.2 / +6.5 | -1.1 / +7.3 | -0.9 |
| TYP | M3 | -1.9 / +35.3 | -1.5 / +6.5 | -1.3 / +8.4 | -1.5 |
| TYP | M4 | -0.3 / +41.0 | -2.3 / +8.8 | -0.3 / +11.4 | -1.5 |
| TYP | M5 | -0.6 / +31.7 | -3.6 / -9.7 | -0.9 / +10.1 | -2.1 |
| TYP | TM | +0.3 / -10.4 | -0.5 / +7.5 | +0.3 / -9.0 | -1.3 |
| Cbest | M1 | +6.3 / +16.6 | +0.6 / +7.5 | +4.6 / +15.3 | +2.0 |
| Cbest | M2-M5 | +6.6 .. +8.9 / up to +44 | -4.8 .. -1.0 | +4.6 .. +5.9 / +15.5 | -0.3 .. +1.2 |
| Cbest | TM | +9.8 / +16.0 | -1.1 / -9.4 | +7.6 / +15.0 | 0.0 |
| Cworst | M1 | -11.2 / -20.5 | +1.7 / +5.7 | -8.3 / -17.1 | -2.0 |
| Cworst | M2-M5 | -10.2 .. -8.5 | -2.0 .. +0.7 | -7.8 .. -6.6 / -18.7 | -3.5 .. -2.4 |
| Cworst | TM | -7.4 / -22.6 | +0.2 / +9.5 | -5.1 / -18.6 | -2.5 |
| RCbest | M1 | -11.3 / -20.7 | +1.5 / +6.4 | -8.6 / -17.3 | -1.8 |
| RCbest | M2-M5 | -9.9 .. -8.5 | -2.1 .. +0.4 | -7.3 .. -6.5 / -18.8 | -3.1 .. -2.5 |
| RCbest | TM | -6.7 / -21.9 | +0.2 / +9.8 | -5.6 / -19.1 | -2.4 |
| RCworst | M1 | +6.4 / +17.0 | +1.1 / +7.9 | +4.8 / +15.0 | +2.2 |
| RCworst | M2-M5 | +6.6 .. +7.3 / up to +38 | -4.2 .. -0.2 | +4.6 .. +4.9 / +15.7 | -0.2 .. +1.3 |
| RCworst | TM | +10.7 / +16.1 | -0.2 / -7.7 | +8.0 / +15.3 | +0.3 |

The large positive worst Cc values (+25 .. +44 %) are wide lines at the largest spacing just below
MAXDISTANCE, where Cc is a few % of the total (the deck's fit tails off there). Total C stays within +-11 %.

The vendor StarRC CAPTAB (`hacking/decrypted_output/kCaptab*.txt`, minimum width, "over substrate") has
5 - 12 % less coupling than xRC on TYP M1-M5 (-1 % on TM) at the spacings xRC models. The vendor's two
extraction decks differ from each other by more than ours differs from xRC.

### Root cause of the corner errors: CAPACITIVE_ONLY_ETCH

Each corner deck has its own fitted coefficients (thickness +-10 % as in the ITF). The ITF also gives
every metal a lateral `CAPACITIVE_ONLY_ETCH` (M1 +-0.0081, M2-M5 +-0.009, TM +-0.036 um physical; 0 in TYP;
Cworst / RCbest negative = wider lines, narrower spaces; Cbest / RCworst positive). `generate_rcx_rules/
itf.py` / `patterns.py` (and `hacking/kpex/gen_kpex_tech.py`) ignore it. FasterCap re-solved on a few
points with physical width - 2 x etch and spacing + 2 x etch (`etch_check.py`):

| Corner | Layer | s (drawn) | Cc err % without / with etch | Ctot err % without / with etch |
|---|---|---|---|---|
| Cworst | M1 | 0.09 / 0.18 / 0.36 | -18.5 / -13.3 / -10.7 -> -0.9 / -3.9 / -4.8 | -17.1 / -10.8 / -6.0 -> -0.8 / -2.8 / -1.7 |
| Cworst | M3 | 0.10 / 0.20 / 0.40 | -18.1 / -12.5 / -11.6 -> -0.6 / -3.3 / -6.0 | -17.2 / -10.9 / -8.1 -> -0.9 / -2.8 / -3.7 |
| Cbest | M1 | 0.09 / 0.18 / 0.36 | +16.6 / +7.0 / +3.3 -> -0.7 / -3.3 / -3.8 | +15.3 / +6.7 / +4.5 -> -0.1 / -1.6 / -0.9 |
| Cbest | M3 | 0.10 / 0.20 / 0.40 | +17.1 / +6.7 / +3.3 -> -0.1 / -2.9 / -3.7 | +15.4 / +6.2 / +4.1 -> -0.3 / -1.9 / -1.0 |
| RCbest | M1 | 0.09 / 0.18 / 0.36 | -18.5 / -13.4 / -10.5 -> -1.2 / -4.3 / -4.9 | -17.3 / -11.1 / -6.3 -> -1.0 / -3.2 / -2.0 |
| RCbest | M3 | 0.10 / 0.20 / 0.40 | -18.0 / -12.3 / -11.8 -> -0.6 / -3.1 / -6.3 | -17.2 / -10.8 / -8.4 -> -0.8 / -2.7 / -4.0 |
| RCworst | M1 | 0.09 / 0.18 / 0.36 | +16.3 / +6.8 / +3.0 -> -1.0 / -3.3 / -4.3 | +15.0 / +6.8 / +4.6 -> -0.3 / -1.5 / -0.8 |
| RCworst | M3 | 0.10 / 0.20 / 0.40 | +17.3 / +7.2 / +3.6 -> +0.1 / -2.4 / -3.1 | +15.6 / +6.6 / +4.3 -> -0.1 / -1.5 / -0.7 |

With the etch, every corner has the same residual profile as TYP: coupling 1 - 6 % low, total within
+-4 %. Our corner spread is currently about half of the vendor's: our Cworst / RCbest are too
optimistic (less C) and our Cbest / RCworst too pessimistic (more C), by up to 17 % at minimum spacing.

### Resistance (`corr_res.py`, 25 C)

The xRC sheet resistance (rho / nominal thickness, all metals incl. RDL) and via resistance (per minimum
cut) equal the ITF RPSQ / RPV that our tech LEFs and OpenRCX rules use, in all five corners (0.00 %).
Etch is capacitive only in both. Example TYP: M1 0.1122, M2-M5 0.0914, TM 0.0239, RDL 0.0151 ohm/sq;
V1-V4 2.0, TV 0.25, RV 0.08 ohm (RCworst / RCbest V1-V4 2.2 ohm). The temperature coefficients
(xRC tc1 / tc2 = ITF CRT1 / CRT2) match as well.

## 4. What the generators need

1. `generate_rcx_rules/itf.py` + `patterns.py` / `itf2rcx.py`: read `CAPACITIVE_ONLY_ETCH` per conductor
   and solve the capacitance at physical width - 2 x etch, spacing + 2 x etch (resistance unchanged).
   Then re-solve Cbest / Cworst / RCbest / RCworst (TYP is unchanged, its etch is 0; ~4 h per corner), and
   rewrite the rules, `layers_rc.tcl` and the `_cmax` / `_cmin` tech LEFs from the new CSVs.
2. `hacking/kpex/gen_kpex_tech.py`: the same etch for the kpex corners.
3. No scale error found: the 0.9 half node shrink, the z stack and the isolated line agree with xRC
   within 0.3 - 2.7 %. TYP needs no change. The remaining systematic part (our Cc 2 - 6 % below xRC at
   1.5 - 6x minimum spacing, Cg 4 - 8 % above, total within +-2.5 % median) is within the usual spread
   between field solvers, and smaller than the 5 - 12 % between the vendor's own StarRC CAPTAB and xRC.
4. Resistance: nothing to change.

Not covered: lines over / under a metal plane (crossover models), via and contact capacitance, device
level (poly / diffusion), and full cell / demo_counter nets with Calibre. Those need a Calibre release
that runs the decks.

## Commands

```bash
python3 hacking/xrc_correlation/corr_cap.py --corner TYP            # per point tables + summary
python3 hacking/xrc_correlation/corr_cap.py --corner Cworst --summary
python3 hacking/xrc_correlation/corr_res.py
FASTERCAP=/path/FasterCap python3 hacking/xrc_correlation/etch_check.py Cworst
. 616cad; hacking/xrc_correlation/run_xrc.sh GDS TOP CDL TYP OUTDIR  # reproduces the Calibre blocker
```
