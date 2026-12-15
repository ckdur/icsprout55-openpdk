# VACASK models: translation and verification

`icsprout55/libs.tech/vacask` is a native [VACASK](https://codeberg.org/arpadbuermen/VACASK)
copy of the ngspice model library (`icsprout55/libs.tech/ngspice`, the vendor HSPICE models
read by ngspice in `ngbehavior=hsa` mode). It is GENERATED: change the translator, not the
library. The user side (how to include it) is in `icsprout55/libs.tech/vacask/README.md`.

| File | Purpose |
|------|---------|
| `ngspice2vacask.py` | the translator (ngspice library -> VACASK library); `--bsim4 v5` (default) or `v8` |
| `bsim4v5/` | `sp_bsim4v5`: ngspice's BSIM4v5 converted to Verilog-A by VADistiller, its recipe and licence (`bsim4v5/README.md`); copied into the library as `osdi/` |
| `va_params.py` -> `osdi_params.json` | parameter tables of the VACASK device modules (`/usr/local/src/vacask/devices/spice/*.va`) and of `bsim4v5/bsim4v5.va`; every translated model parameter is checked against them |
| `compare.py` | ngspice vs VACASK regression on test circuits (DC, AC, noise, transient, Monte Carlo expressions) |
| `mc_stat.py` | statistical Monte Carlo check with the real random draws |

Everything runs in the tools container (VACASK 0.3.4 and ngspice-47 there):

```bash
docker run --rm -u $(id -u):$(id -g) -v $PWD:/work -w /work factory.symbioticeda.com/asic-all:dev \
    bash -lc 'python3 hacking/vacask/ngspice2vacask.py'           # regenerate (--check: write nothing, -v: full report)
docker run --rm -u $(id -u):$(id -g) --memory 12g -v $PWD:/work:ro -v /opt/ext/vacask:/cmp -w /work \
    factory.symbioticeda.com/asic-all:dev bash -lc 'python3 hacking/vacask/compare.py --work /cmp/run -j 6 \
    --setups ng45 vc vc47 vc8 vc48 ng48'
docker run ... bash -lc 'python3 hacking/vacask/mc_stat.py --work /cmp/stat -n 1000 --seed 1'
```

`compare.py` runs 265 cases (1242 simulations in all six set-ups) in about 7 minutes with
`-j 6`; `mc_stat.py` 1000 samples in a few minutes. Both write `summary.txt` / `mc_stat.txt`
into the work directory and keep every deck, log and raw file.

## What the translation keeps

The library has the same file names and sections as the ngspice one, so a deck switches with
`include "ICsprout_55LLULP1225_V1p1_hsp.lib" section=tt_mos`. Beyond the syntax change:

* **Device models**: the BSIM4 cards (`version=4.5`) run on `sp_bsim4v5`, ngspice's own BSIM4v5
  code as Verilog-A (`bsim4v5/`): the library ships `osdi/bsim4v5.va` and `load`s it, VACASK
  compiles it with OpenVAF into the working directory (2.5 s, once). `--bsim4 v8` writes a
  library on VACASK's shipped `sp_bsim4v8` (BSIM4.8.3) instead, see "BSIM4.8 alternative".
  Diodes `sp_diode`, BJTs `sp_bjt` (Gummel-Poon), linear R / C `sp_resistor` /
  `sp_capacitor`. Model parameters ngspice ignores are left out (VACASK stops on an unknown
  one; `DROP` in the translator lists them with the reason).
* **`.option scale=0.9`**: ngspice shrinks MOS `w l as ad ps pd` and, in its BSIM4v5 (as
  HSPICE), also `sa sb sd sc`. `sp_bsim4v5` scales all of them by `$scale` (`as ad` by its
  square), so the MOS instance lines get `0.9/$scale` times the drawn values: MOS results do
  not depend on an `options scale` in the deck. Only diodes given by `w` / `l` or at the model's
  default size do (23 % more current without `scale=0.9`); diodes given by `area` / `pj`, BJTs,
  resistors, varactors and MOM capacitors give bit-identical results with and without it.
* **Bin selection**: `@if` chains pick the binned card as ngspice's `INPgetModBin` does (scaled
  `l`, per finger `w`); a geometry without a card stops the elaboration with a missing master
  `ics55_error_<subckt>_l_w_outside_the_model_cards` (ngspice refuses it as well).
* **Voltage dependent R / C / G** become behavioral sources with ngspice's own transformation:
  R: `i = v/R(v)`, C: `i = C(v)*ddt(v)`, G: `i = expr`. ngspice also puts 1e15 ohm across every
  such C (its `r<name>par`, against floating nodes); the translation keeps it: without it a node
  reached only through MOM capacitors or varactors has no DC solution in VACASK ("zero pivot").
  A resistor with `noisy=1` (all 60 library resistors since 2026-12-15) gets ngspice's thermal
  noise, `white_noise(4kT/R(v))` at the operating point.
* **Parameters**: HSPICE `.param` functions are inlined (an argument used more than once becomes
  a hidden subcircuit parameter), subcircuit and section parameters are sorted by dependency
  (VACASK evaluates in declaration order), a default that names an undefined parameter
  (`l=lr`) is a required parameter. A parameter defined twice in a section keeps its last
  definition (`sigma_mis_mom`, `dmom_mnx` in `mom_mc`), as in ngspice. VACASK stops on an
  instance parameter the subcircuit does not declare (`sca` on a native MOS, which has no
  well); ngspice-47 ignores it without a message.
* **Global switches**: `pre_layout` sets a global `prelayout=1` after `<corner>_mos` (HSPICE
  `parhier=global`; in the ngspice copy `mos_total` defines `prelayout=0` and the MOS
  subcircuits default to it). VACASK has no global parameters: the subcircuits that use it are
  written once per value into variant sections (`mos_total` / `mos_total_pre`, the rest in
  `mos_total_common`), the sections `<corner>_mos_pre` (also in the ngspice copy) include the
  variant, and `pre_layout` alone stops the elaboration with a missing master
  `ics55_error_vacask_has_no_pre_layout_use_section_corner_mos_pre`.
* **Monte Carlo** (`mc_*` sections): `agauss`, `gauss`, `aunif`, `unif` map to VACASK's
  functions, which return the nominal value outside an `mc` loop. Process variables (`rnd0..4`,
  `sigma_core_mos_mc`, `bjt*_rnd*`, `res_rnd*`, `var_rnd*`, `mom_rnd*`, `sigma_mom`) are drawn
  once per sample. The mismatch variables (`sigma_mis_*`, named inside subcircuits) get a copy of
  their definition in every subcircuit that names them (107), so they are drawn once per device
  instance: ngspice-47 turns a top-level `.param x = agauss(...)` into a function and re-draws
  it at every reference, and the vendor Spectre library declares exactly these variables in
  its `statistics { mismatch { ... } }` blocks. Same statistics as ngspice-47 despite its
  re-drawing: every random top-level parameter of the library is named at most once at top
  level (`rnd0` only by `par0 = rnd0*p0`, which the 403 card offsets then share) and never both
  there and inside a subcircuit (checked over every section).
* **Outside Monte Carlo** VACASK's random functions return their nominal value (as HSPICE);
  ngspice-47 always draws. The corner sections define the mismatch variables too, so a device
  with its mismatch switch on (`mismod=1` ...) gets a random mismatch in every ngspice corner
  run, a nominal one in VACASK. Every switch defaults to 0 (BJTs since 2026-12-15). The `mc_*`
  sections also set the switches globally to 0, which the subcircuit defaults shadow in ngspice
  and VACASK alike (only HSPICE's `parhier=global` would apply them).

## BSIM4

**sp_bsim4v5 (default).** The model the cards are made for. Against ngspice-47 it differs by
two deliberate changes of the conversion (`bsim4v5/README.md`):

* **Stress / well proximity mobility.** ngspice-47 (the latest release; fixed in its
  `pre-master-48` by 3e8a21a of 2026-10-29, `upstream/ngspice-bsim4-mobility/`) drops the
  low field mobility factor of the LOD (`sa sb sd`) and WPE (`sca scb scc`) models
  (`b4v5temp.c`: `u0temp = pParam->u0temp * mulu0` after the stress code; the same in its BSIM4
  `b4temp.c` and in VACASK's `bsim4v8.va`); `sp_bsim4v5` keeps it, as the Berkeley code. At the
  core devices' default `sa = sb = 0.4056 um` (x 0.9 next to the cards' `saref = 0.365 um`) and
  `sca = scb = scc = 0` this is ~1e-5 of Id. Set them (a layout extraction does) and ngspice-47
  is off (suite `mos_lod`, Id at Vgs = Vdd against ngspice-47, saturation / Vds = 50 mV, largest
  and median over 444 devices): `sa = sb = 0.2 um` 4.2 / 5.6 % (`nm1p2_hvt_lp`), median 0.2 %;
  `sa = sb = 2 um` 5.6 / 6.6 % (`nnat2p5_lp`), median 0.7 %; WPE (`sca = 20, scb = 0.05, scc =
  0.005`, a strong test vector: the missing factor is 1 + ku0we sceff, linear in sca) 13 / 19 %
  (`nmod3p3_lp`), median 3.4 %. Near threshold, where Id is proportional to the mobility, up
  to 20 %; substrate (impact ionization) currents more. With the ngspice-47 line (set-up
  `vc47`) the same cases agree to 5e-7.
* **Zero bias derivatives.** At exactly Vds = 0 and at exactly zero junction bias BSIM4 sets a
  value to 0 and keeps its hand-coded derivative; written as a product (value 0, the same
  derivative) so the drain conductance of a switch at Vds = 0 and the junction capacitance of a
  node at 0 V stay (suite `mos_sw`: without it 100 % off). VACASK's `sp_bsim4v8` lacks this,
  as do its other BSIM models (`upstream/vacask-bsim-zero-bias/`: draft report, patches).

**BSIM4.8 alternative (`--bsim4 v8`).** VACASK's shipped `sp_bsim4v8`, no Verilog-A compile.
The MOS subcircuits then add BSIM4.5's zero-area junctions: BSIM4.5 gives a source / drain
junction without area and perimeter (`as = ps = 0`, the default of every MOS subcircuit and what
xschem netlists) a saturation current of 1e-14 A, BSIM4.8 none; the translation adds it as a
behavioral ideal junction (diomod 2, n = njs / njd, linear above ijth), `bsim45_jct=0` on an
instance turns it off. `sp_bsim4v8` scales only `w l as ad ps pd`: `sa sb sd` get `0.9`. The
rest of the version change remains: core Id 1e-4 .. 2e-4 in strong inversion; gate tunneling
1 - 3 %; with `ps = pd = 0` BSIM4.5 uses a negative effective perimeter, `-Weff*nf` (perMod
1), in the sidewall tunneling current and capacitance, BSIM4.8 sets it to 0 (`b4v5temp.c` /
`b4temp.c`): body currents grow apart with the total width, 12.5 pA against 2.4 pA on a 37 um
device (ss, 125 C); C-V 3.3e-3; thermal noise of multi-finger devices +1.1 % above 100 MHz;
plus the zero bias derivative defect above (`mos_sw`: 100 %).

## Fixes of the ngspice copy (2026-12-15)

Found while translating; fixed in `icsprout55/libs.tech/ngspice` (each change marked `* ics55
(2026-12-15)`, change log in its `readme.txt`), so ngspice and VACASK agree on them. The vendor
HSPICE copy (`hspice/`, the fork's reference) is left as delivered.

| finding | effect before | fix | check |
|---------|---------------|-----|-------|
| `pre_layout` sets `.param prelayout=1`, every MOS subcircuit shadows it with its own default 0 | no contact to poly edge capacitance in pre-layout runs (HSPICE `parhier=global` applies it) | `mos_total` defines `prelayout=0`, the 13 subcircuits default to it; new sections `<corner>_mos_pre` | cgg of nm1p2_svt_lp (1 um / 60 nm, nf 2) 7.43e-16 -> 9.93e-16 F with `pre_layout` after `tt_mos` = `tt_mos_pre` = instance `prelayout=1`; instance `prelayout=0` still overrides |
| `var_mc` names the var1p2 variables `ac0_var1var_p2_npd_nw_lp` ... (a `p2` -> `var_p2` replacement, also in the vendor HSPICE / Spectre files) | `var1p2_npd_nw_lp` fails in `mc_var` | the five names | runs, statistics below |
| `bjt_io25_mc` uses the 1.2 V variables `bjt12_par0..2` (its own `bjt25_par*` unused) | 1.2 V and 2.5 V BJT process variation fully correlated; `bjt_io25_mc` needs `bjt_core12_mc` | `bjt25_par0..2` (90 references) | correlation vnpn1p2 / vnpn2p5 -0.007 (ngspice) / -0.018 (VACASK) |
| `vnpn2p5_2x_lp` ss: `dis = -1.54299e-18` | `is` = -2.0e-19 A, no operating point | `-6.71533e-19` (= -ff, as every other BJT parameter of the ss / ff pair; its mc coefficient the same) | Ic at Vbe 0.7 V ss / tt / ff 1.90e-7 / 4.55e-7 / 8.50e-7 A; compare.py runs it in ss again |
| `mom_mc` reuses the varactor's `var_rnd0..2`, `var_p*`, `var_par*` | MOM and varactor process variation fully correlated with `mc_var` + `mc_mom` loaded; VACASK could not share them (no redefinition, no include-once) | own `mom_rnd*` / `mom_p*` / `mom_par*` | correlation var / MOM -0.04 / -0.02 |
| BJT subcircuits default `mismod_bjt=1` (every other family 0) | ngspice-47 draws a new mismatch in every BJT corner run (0.1 % in Ic) | default 0 | corner runs deterministic over seeds |
| the 60 voltage dependent resistors are B sources in ngspice, noiseless unless `noisy=1` | no thermal noise from any library resistor | `noisy=1` | inoise^2 = 4kT/R exactly (1.41286e-22 A^2/Hz at 117.3 ohm), VACASK within 6e-16 |
| `nnat1p2_lp`: vsat(T) = vsat - at (T/tnom - 1) with the binned `at` reaches 0 below 125 C for w per finger 0.94 - 1.02 um, l 0.92 - 1.92 um, first at 112.8 C (all corners: the vsat table is the same in each) | ngspice: fatal parameter check; Idsat 0.02x at 112 C | `at` lowered above the temperature where vsat(T) would fall below half its 25 C value (`nnat_at_cut`, from the card's own binning: Leff / Weff with lint / ll / wint / ww) | no failure up to 125 C; bit-identical where inactive (below 68.9 C; up to 125 C it acts only on w per finger 0.50 - 1.38 um); Idsat(85 C) / Idsat(25 C) at l = 1 um, w 0.7 .. 1.0 um 0.67 .. 0.51 -> 0.69 .. 0.67 (neighbours 0.71) |
| `nnat1p2_lp`, `pm2p5_lp`: BSIM4's stress threshold factor Kstress_vth0 = 1 + lkvth0/L + wkvth0/W + pkvth0/(L W) is 0 inside the legal geometry range (`nnat1p2_lp`: (L + 0.85 um)(W + 0.8 um) = 2.98 um^2, e.g. w = 0.99 um at l = 1 um; `pm2p5_lp`: w = 3.29 um per finger at any l); BSIM4 divides the threshold and DIBL shifts kvth0 OD_offset and steta0 OD_offset by sqrt(K^2 + 1e-9) | with sa / sb from a layout (the vendor Calibre LVS extracts them) threshold shifts of volts: `pm2p5_lp` l = 0.28 um, w = 3.29 um, sa = sb = 0.2 um -19 V (Idsat x13.6, eta0 down to -440), `nnat1p2_lp` l = 1 um, w = 0.99 um +15.6 V; at the default sa (4e-5 um from saref) still -13.5 mV there | kvth0 and steta0 scaled so that the divisor is max(sqrt(K^2 + 1e-9), 0.2) (`nnat_lod_fix`, `pm2p5_lod_fix`): unchanged wherever \|K\| >= 0.2; every other MOS card has \|K\| >= 0.196 in its legal range (nm2p5_lp at l = 0.28 um), so no device is more stress sensitive than a valid card | width sweeps: in the band at most 5 kvth0 OD_offset (`pm2p5_lp` -19.7 mV at sa = 0.2 um, `nnat1p2_lp` +162 mV), outside it and at the default sa / sb bit-identical; `mos_lod` runs both (`LOD_FLOOR_GEOMS`) |

Not changed: `mom_mc` defines `sigma_mom`, `sigma_mis_mom` and `dmom_mnx` twice (the last
definition wins, as in ngspice and HSPICE); `mismod_bjt=0` stays on the xschem BJT symbols
(now the default). Not fixable in the library: the ngspice-47 BSIM4 mobility bug above (noted
in `readme.txt`).

## Verification

`compare.py` runs every test circuit in up to six set-ups:

| set-up | simulator and library |
|--------|-----------------------|
| `ng45` | ngspice-47 on the ngspice copy (BSIM4 cards `version=4.5`: ngspice's BSIM4v5 code); the reference |
| `vc` | VACASK on the translated library, as delivered (`sp_bsim4v5`) |
| `vc47` | the same with ngspice-47's mobility line in `bsim4v5.va` (one line replaced): the same model code as `ng45` |
| `vc8` | VACASK on the `--bsim4 v8` library (`sp_bsim4v8` + BSIM4.5 zero-area junctions) |
| `vc48` | the same with `bsim45_jct=0` on every MOS instance (plain BSIM4.8) |
| `ng48` | ngspice on a copy with `version=4.8.3` (and `aigs` removed, `sa sb sd` scaled as in the v8 translation) |

`vc47` against `ng45` checks the translation; `vc` against `ng45` is what a user sees; `vc8` /
`vc48` / `ng48` cover the BSIM4.8 alternative (`vc48` against `ng48` checks that translation,
`ng48` against `ng45` shows what the BSIM4 version changes). The set-ups other than `ng45` /
`vc` run only the cases with MOS devices. Errors are `max |a - b| / (|b| + floor)` over every
terminal current (and node voltages / noise where named) with three floors: dc 1e-15 (strict),
1e-12 (pA), 1e-9 A (nA); ac 1e-18, 1e-15, 1e-12 A. Tolerances: reltol 1e-6, abstol 1e-15, vntol
1e-9 (transient 1e-5 / 1e-12 / 1e-7).

Suites: `mos_dc` / `mos_ac` (all 13 MOS types; dc: tt / ff / ss / fnsp / snfp at 27 C, tt at
-40 and 125 C, ff at -40 C, ss at 125 C; ac: tt at 27 and 125 C, ss at -40 C; Id-Vg / Id-Vd /
body sweeps and gate driven C-V, geometries from minimum to 37 um, nf up to 37, m),
`mos_sw` (ac driven from the drain at Vds = 0 and 50 mV, gate off / half / on, body at 0 V and
reverse biased, with and without junction area: the channel conductance and junction
capacitance a switch sees), `mos_lod` (sa / sb / sd and sca / scb / scc away from the
defaults), `pre` (pre-layout sections and switches), `dio` (17 diodes x 4 geometries), `bjt`
(12 BJTs, Gummel and output), `res` (21 resistor types x 2 / 3 terminals, mr, m), `var`, `mom`
(incl. `mom_float`: nodes reached only through capacitors), `tran` (11-stage ring
oscillators: svt tt / ss 125 C / ff -40 C, hvt, lvt, 2.5 V, 3.3 V; an inverter with a MOM load),
`mc` (the `mc_*` sections with every random function replaced by the same fixed value in both
libraries: checks the process and mismatch expressions), `noise` (drain / collector / diode /
resistor current noise 1 Hz - 10 GHz through a noiseless 1 ohm ccvs).

### Results (2026-12-15, 265 cases)

| suite | vc ~ ng45 | vc47 ~ ng45 (translation) | vc8 ~ ng45 (BSIM4.8) |
|-------|-----------|---------------------------|----------------------|
| MOS dc, IO (2.5 / 3.3 V) | Id 1.4e-9 (nA floor), all currents 1.7e-6 (pA floor) | same | Id 2.3e-9, all 3.5e-6 |
| MOS dc, core | Id 9.8e-6 (nA floor), all 2.6e-5; body currents at their zero crossing 6.7e-3 at the pA floor (1.7e-14 A) | 8.1e-7 (nA floor), 1.0e-6 (pA floor) | Id 2.4e-2, all 5.5e-2 (nA floor), 3.0 (pA floor) |
| MOS ac, gate driven (C-V), IO / core | 1.7e-13 / 1.1e-5 | 1.7e-13 / 6.7e-7 | 1.7e-13 / 3.3e-3 |
| MOS ac, drain driven (`mos_sw`), IO / core | 2.5e-14 / 5.8e-5 | same | 1.0 (zero bias derivatives) |
| MOS stress / WPE (`mos_lod`) | Id up to 20 %, gate / body more: the ngspice-47 mobility bug | Id 5.4e-7, gate / body 3.7e-6 | core 2.3e-2; IO 5e-7 (`sp_bsim4v8` drops the same factor as ngspice) |
| pre-layout, IO / core | 1.7e-13 / 1.5e-5 | 1.7e-13 / 4.2e-7 | 1.7e-13 / 4.4e-3 |
| mc expressions, MOS IO / core | 5.4e-8 / 2.8e-5 | 5.4e-8 / 3.4e-9 | 4.3e-8 / 2.0e-2 |
| noise, MOS IO / core | 2.6e-14 / 9.9e-6 | 2.6e-14 / 5.8e-15 | 2.6e-14 / 4.3e-4; 1.1e-2 (nf = 2, > 100 MHz) |
| transient (periods) | 2.6e-6 .. 2.6e-4 | 9.2e-7 .. 2.6e-4 | 1.0e-5 .. 2.2e-4 |
| diodes | ac 5.3e-7, dc 8.8e-7 (nA floor); native diode at its model area 7.0e-5 | | |
| BJTs | dc 9.9e-7 (nA floor); ac 6.7e-2 at high bias, 1e-12 A offset at -40 C | | |
| resistors | ac 1.3e-8, dc 4.7e-5 (nA floor; the 0 V point, see below) | | |
| varactors / MOM | ac 6.3e-9, dc 2.2e-13, floating nodes within 3.2e-11 V | | |
| mc expressions, bjt / res / var / mom | 7.0e-7 (nA floor) / 1.2e-9 / 6.3e-9 / 6.3e-9 | | |
| noise, diode / BJT / resistor / varactor / MOM | 5.6e-9 / 1.4e-4 / 6.3e-16 / 1.3e-5 / 5.6e-5 | | |

`vc48 ~ ng48` (the v8 translation alone): 8.1e-7 on the core MOS (nA floor), 7.4e-7 on the IO
MOS, ac 6.7e-7; `mos_sw` 1.0 (ngspice's BSIM4.8 keeps the zero bias derivatives, `sp_bsim4v8`
does not). The translation is exact to the solver tolerance wherever both simulators run
the same model code (`vc47 ~ ng45`, `vc48 ~ ng48`). Every larger number has a cause outside
the translation:

* **vc against ng45, core MOS**: the mobility line (~1e-5 of Id at the default `sa` / `sb`;
  `mos_lod` above) and ngspice's hand-coded small-signal derivatives (next item). The pA floor
  numbers are body currents near their zero crossing (1.7e-14 A).
* **ngspice-47 BSIM4v5 small-signal derivatives**: its ac conductances are hand-coded in
  `b4v5ld.c` and differ from the derivative of its own dc currents; VACASK differentiates
  exactly. nm1p2_svt_lp 1 um / 60 nm, Vd = 50 mV, Vg = 0.6 V, Vb = -0.6 V, 27 C: dId/dVd by
  central difference of ngspice's dc current 5.92392e-5 S (VACASK the same), VACASK ac
  5.92392e-5 S, ngspice ac 5.92388e-5 S; nm1p2_hvt_lp 1 um / 70 nm, same bias: dIg/dVd
  -5.283e-14 S by difference in both simulators and in VACASK's ac, +1.04e-14 S in ngspice's
  ac. Up to 5.8e-5 of a drain driven ac current (`mos_sw`), 1e-5 in the gate driven C-V; also
  the `dVdseffCV_dVb` term of `b4v5ld.c` 3365 (`bsim4v5/README.md`).
* **ngspice-47: temperature dependent parameters have 6 digits.** `inp_evaluate_temper()`
  writes every model / instance parameter whose expression names `temper` back with `%g`
  (numparam itself keeps 15). Of the library only `nnat1p2_lp`'s `at` (above ~70 C, where its
  cut is active) is such a parameter (resistors, MOM and varactors use `temper` inside
  behavioral expressions, which keep full precision): up to 2e-4 on pA gate currents of the
  native devices at 125 C (`vc47 ~ ng45` strict floor 7.2e-5); with the rounding emulated in
  VACASK the difference is 1e-13. The VACASK library keeps full precision.
* **ngspice-47 BJT small-signal**: its AC load leaves out the substrate junction conductance
  (`gdsub`, here just gmin: 1 pS less collector current; a newer ngspice branch adds it) and the
  derivative of the current-modulated base resistance (`irb` / `rbm`, both BJT families;
  6.1e-3 at 27 C, 6.7e-2 at 125 C, high bias). VACASK's model linearizes the full DC equations.
* **ngspice helpers**: the network ngspice builds for a voltage dependent C (1e9 S, 1e-9 ohm,
  1 uF) has a relative AC error of w x 1e-15 s (6.3e-9 at 1 MHz) and adds the noise of its
  1e-9 ohm resistor, w^2 C^2 4kT 1e-9 (9e-36 A^2/Hz at 10 GHz on a 12 fF MOM: the varactor / MOM
  noise numbers). The dc sweep accumulates its step: the "0 V" point of the resistor case is
  -1.9e-16 V, which with 171 S of metal resistors is 3.3e-14 A. ngspice clamps the noise power
  gain at 1e-20 (`N_MINGAIN`); `compare.py` skips those points.
* **ngspice-47: subcircuit `m` and resistor noise.** For a noisy behavioral resistor in a
  subcircuit instantiated with `m=2`, ngspice multiplies the resistor current but not its noise
  source: half the noise of two resistors. Use the library's `mr` (correct in both) or two
  instances; VACASK's `$mfactor` is correct. ngspice-47 also cannot take `m=N` on an instance
  of a subcircuit with a voltage dependent C (MOM, varactor: "unknown parameter (e9)"):
  `compare.py` writes N parallel copies for ngspice.
* **Solver**: the native diode at its model area (3600 um2, 36 S series conductance) cannot
  meet abstol 1e-15 in double precision (one ulp of 2 V x 36 S = 1.6e-14 A); that case runs at
  1e-13. Points at 0 V or of a few 1e-18 A show residuals of either simulator (the strict floor
  numbers of the IO MOS).
* **Transient**: within the integration error; VACASK against ngspice differs as much with the
  same model code (`vc47`, `vc48`) as with different code.

### Monte Carlo statistics (`mc_stat.py`)

Per family two identical devices with mismatch on and one with it off, 1000 samples per
simulator (2026-12-15, seed 1, `sp_bsim4v5` library); spreads relative to the mean, `mis` =
std(a - b) / sqrt(2):

| quantity | ngspice sd / mis / corr | VACASK sd / mis / corr |
|----------|-------------------------|------------------------|
| nm1p2_svt_lp Id | 0.0805 / 0.0392 / 0.762 | 0.0822 / 0.0395 / 0.777 |
| pm1p2_svt_lp Id | 0.0776 / 0.0350 / 0.795 | 0.0803 / 0.0356 / 0.805 |
| nm2p5_lp Id | 0.0528 / 0.0074 / 0.981 | 0.0530 / 0.0076 / 0.980 |
| vnpn1p2_2x_lp I | 0.1052 / 0.0016 | 0.1050 / 0.0017 |
| vpnp2p5_5x_lp I | 0.1240 / 0.0030 | 0.1274 / 0.0030 |
| re_hrpo_2t I | 0.1011 / 0.0021 | 0.1030 / 0.0020 |
| re_ndif_sab_2t I | 0.0619 / 0.0011 | 0.0626 / 0.0011 |
| var1p2_npd_nw_lp C | 0.0188 / 0.0169 / 0.25 | 0.0189 / 0.0171 / 0.22 |
| var2p5_npd_nw_lp C | 0.0227 / 0.0144 / 0.60 | 0.0224 / 0.0142 / 0.61 |
| mom_2t C | 0.0332 / 0.0035 / 0.989 | 0.0335 / 0.0034 / 0.990 |

Cross correlations (process variables of different families): vnpn1p2 / vnpn2p5 -0.013 /
-0.018, varactor / MOM 0.016 / -0.020: independent in both. All within the 99 % sampling
band. var1p2 and var2p5 depend almost only on `var_par0`, hence their similar correlations.
The process variables themselves (1000 runs): standard deviation 1/3 (agauss 3 sigma),
uncorrelated, in both. VACASK's `mc` uses Latin hypercube sampling per call site by default
(`lh=1`; `lh=0` = independent draws): its sample spreads are within 0.2 % of 1/3 and its means
within 0.001 (ngspice -1.7 .. +3.1 % and 0.005, as independent draws give), so its spread
estimates scatter less than ngspice's. Use 1000 samples: with 200 one quantity of nine fell
outside the band once (z = 3.2).

**VACASK 0.3.4 Latin hypercube off by one** (also its main branch of 2026-12-15):
`MCData::advance()` (`lib/rpnevalctx.cpp`) draws the new sample before it increments the
sample counter, so samples 1 and 2 use the same bin of every random variable and the last bin
is never used (10 samples, seed 1: bins 6 6 9 4 8 1 3 2 5 0). Invisible at 1000 samples; with
few samples one bin is doubled and one missing. The fix is to increment `sample_` before the
loop (`upstream/vacask-lhs/`: draft report, patch).

## Open points

* `bsim4v5/bsim4v5.va` is AGPL-3.0-or-later (VADistiller output, as VACASK's own device
  models) in an Apache-2.0 repository, shipped with its licence text
  (`osdi/AGPL-3.0-or-later.txt`) since 2026-12-15. For a library without it: `--bsim4 v8`.
* Upstream (`upstream/README.md`): the ngspice BSIM4 mobility line is fixed in its
  `pre-master-48` (3e8a21a), nothing to report; draft reports with verified patches, not filed:
  VACASK's Latin hypercube offset and the zero bias derivatives of all four VACASK BSIM models.
  Not written up: ngspice's hand-coded BSIM4v5 derivatives, `inp_evaluate_temper()`'s 6 digits,
  the subcircuit `m` noise.
* With the vendor HSPICE / Spectre files themselves MOM and varactor process variation stay
  correlated (their `mom_mc` bug); the ngspice and VACASK copies are fixed.
* The stress factor floor of `nnat1p2_lp` / `pm2p5_lp` is a stopgap: the foundry should refit
  their LOD cards. `nm2p5_lp` / `nmod3p3_lp` have the same zero of Kstress_vth0 just below
  their minimum length (l ~ 0.225 um; legal 0.28 / 0.5 um): not floored.
