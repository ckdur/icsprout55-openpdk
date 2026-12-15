# sp_bsim4v5: ngspice's BSIM4v5 for VACASK

The ICS55 MOS cards are BSIM4.5 (`level=54 version=4.5`); VACASK ships BSIM4.8.3 only
(`sp_bsim4v8`). `bsim4v5.va` is ngspice's own BSIM4v5 code (BSIM4 v4.5.0 of UC Berkeley)
converted to Verilog-A by [VADistiller](https://codeberg.org/arpadbuermen/VADistiller), the
tool that made VACASK's `sp_bsim4v8`. `ngspice2vacask.py` (default `--bsim4 v5`) copies it with
`B4TERMS_OF_USE` into the library as `libs.tech/vacask/osdi/`, and the MOS sections `load` it:
VACASK compiles it with OpenVAF-reloaded (`openvaf-r`) into `bsim4v5.osdi` in the working
directory, 2.2 - 2.5 s, no warnings. GENERATED: do not edit, regenerate (below).

| file | |
|------|-|
| `bsim4v5.va` | module `sp_bsim4v5`, default variant (321640 bytes) |
| `B4TERMS_OF_USE` | UC Berkeley BSIM terms of use, from the converted sources; ship it with the model |
| `xlat_bsim4v5.py` | the VADistiller configuration for ngspice's `bsim4v5` (new; derived from VADistiller's `xlat_bsim4v8.py`) |
| `xlat_cfg.patch` | the changes to VADistiller's `xlat_cfg.py` for this build (entry `bsim4v5`, paths, version string) |

## Two changes against a literal translation

1. **Low field mobility of stress / well proximity** (`b4v5temp.c` line 1420). ngspice-47
   (also in its BSIM4.8 `bsim4/b4temp.c` and in VACASK's `bsim4v8.va`; fixed in ngspice's
   development branch `pre-master-48` by 3e8a21a of 2026-10-29, not released yet, see
   `../upstream/ngspice-bsim4-mobility/`) ends the per instance temperature update with
   `u0temp = pParam->u0temp * mulu0`. `mulu0` is an ngspice-only instance multiplier; the line
   overwrites the `u0temp` that the stress (LOD: `sa`, `sb`, `sd`, line 1359) and well
   proximity (WPE: `sca`, `scb`, `scc`, line 1412) code set just before it, so ngspice applies
   their threshold, k2 and vsat parts but not their mobility part. The source branch
   (`vadng-pre-48`) has `u0temp = here->u0temp * mulu0`, the Berkeley BSIM4.5 behaviour; this
   model keeps it. The effect is in `hacking/vacask/README.md` (Id at Vgs = Vdd up to 6 % with
   `sa` / `sb` set, 13 - 19 % with a strong WPE test vector, ~1e-5 at the library's default
   `sa` / `sb`). `VAD_BSIM4V5_NG47=1` builds the ngspice-47 form (`bsim4v5_ng47.va`, same
   module; `compare.py` makes it from `bsim4v5.va` by replacing that one line, set-up `vc47`).
2. **Derivatives at exactly zero bias** (new in `xlat_bsim4v5.py`; not in `xlat_bsim4v8.py`).
   At exactly `Vds == 0` BSIM4 sets `Vdseff = 0` (`b4v5ld.c` 1556) and `VdseffCV = 0` (capMod
   1 / 2, 3109 / 3368) and keeps their hand-coded derivatives; at exactly zero junction bias it
   sets `qbs = 0` / `qbd = 0` (3549 / 3599) and keeps `capbs` / `capbd`. A literal translation
   differentiates the constant: at those exact points the drain conductance, the Vdseff
   dependent capacitances and the zero bias junction capacitance vanish (a MOS switch at Vds =
   0 is open in ac; a node at 0 V loses its junction capacitance). The values are written as
   `Vds*dVdseff_dVd`, `Vds*dVdseffCV_dVd`, `vbs_jct*(czbs+czbssw+czbsswg)`,
   `vbd_jct*(czbd+czbdsw+czbdswg)`: value 0, derivative that of the C code. **VACASK's shipped
   `sp_bsim4v8` has this defect** (the `--bsim4 v8` library inherits it; `compare.py` suite
   `mos_sw`).

No hand edit of the generated Verilog-A; every transformation of `xlat_bsim4v5.py` counts its
targets and stops when it finds none or an unexpected number. Its top comment lists the
differences to `xlat_bsim4v8.py` (names, no `mult_i` / `mult_q` / `mult_fn`, no tnoiMod 2,
no mtrlMod, retargeted tree patches, BSIM4v5-only constructs, the two items above).

## Regeneration

Sources used for the shipped file:

* ngspice: branch `vadng-pre-48` of `https://git.code.sf.net/u/arpadbuermen/ngspice`,
  commit 43958eb1f (2026-11-18, `git describe` ngspice-47-240-g43958eb1f),
  `src/spicelib/devices/bsim4v5`, unmodified. VADistiller parses it with a `config.h` of a
  configured ngspice: `--enable-nobypass` (NOBYPASS 1) and `--disable-openmp` (no USE_OMP).
* VADistiller: archive of `codeberg.org/arpadbuermen/VADistiller` fetched 2026-12-15 (files
  dated 2026-11-26), its modules unchanged; `xlat_bsim4v5.py` added, `xlat_cfg.py` patched.
* pycparser's `fake_libc_include` headers; gcc's `cpp`; `openvaf-r` (tools container).

```bash
git clone -b vadng-pre-48 https://git.code.sf.net/u/arpadbuermen/ngspice ngspice-pre-48
cd ngspice-pre-48 && git checkout 43958eb1f && ./autogen.sh && mkdir build && cd build \
    && ../configure --enable-nobypass --disable-openmp && cd ../..   # only config.h is used
# VADistiller (AGPL-3.0-or-later) in ./vadistiller
cp hacking/vacask/bsim4v5/xlat_bsim4v5.py vadistiller/
patch -d vadistiller -p1 < hacking/vacask/bsim4v5/xlat_cfg.patch
#   then set the paths in vadistiller/xlat_cfg.py: "sources" (the ngspice checkout),
#   "fake_libc", the config.h include directory (default build/src/include), "vacask"
cd vadistiller && python3 xlat.py -c -f -o default bsim4v5     # -> models/bsim4v5.va, 70-90 s
openvaf-r models/bsim4v5.va -o /tmp/bsim4v5.osdi                 # must compile without warnings
cp models/bsim4v5.va ../hacking/vacask/bsim4v5/
```

Always pass `-f`: the pickle `xlat_bsim4v5_default.pck` holds the tree of the last variant.
Then regenerate the library (`ngspice2vacask.py`), `osdi_params.json` (`va_params.py`, reads
this file too) and run `compare.py`.

## Using the module outside the library

* Model card: `type=1` / `type=-1` (NMOS / PMOS); no `level`; `version` is a string and unused
  (`version="4.5"` or leave it out; `version=4.5` is rejected); parameters ngspice's bsim4v5
  ignores are rejected (ICS55: `aigs`, `wjtsswgd`, `jtsswdw` of `nm2p5_lp`).
* Instance parameters with ngspice's names: `l w nf sa sb sd sca scb scc sc ad as pd ps nrd
  nrs delvto mulu0 dtemp`; `m` is `$mfactor`; `min rbdb rbsb rbpb rbps rbpd xgw ngcon trnqsmod
  acnqsmod rbodymod rgatemod geomod rgeomod` are `instance_<name>`; `off`, `ic`, `icvds`,
  `icvgs`, `icvbs` are removed. Output variables as ngspice's, except `cgso cgdo cgbo` ->
  `c_gso c_gdo c_gbo` (the header lists these three among the `instance_` renames by mistake).
* Scale: the module multiplies `w l ps pd sa sb sd sc` by `$simparam("scale")` and `as ad` by
  its square, as ngspice's `b4v5par.c` does with `.option scale` (`sp_bsim4v8` does not scale
  `sa sb sd sc`). The library passes `0.9/$scale` times the drawn values, so it gives the same
  result for any `options scale`.
* Zero area junctions: with `as = ps = 0` BSIM4.5 uses a saturation current of 1e-14 A
  (`b4v5temp.c` 1680 / 1739); native here (BSIM4.8: none, the `--bsim4 v8` library adds it).

## Verification

Two independent checks, both against ngspice-47's built-in bsim4v5:

* On the literal model cards (13 cases: svt / lvt / 2.5 V / native, nf 1 - 4, 37 um with and
  without junction areas, sa / sb / sd, mr; -40 / 27 / 125 C; dc incl. Vds = 0, reverse Vds and
  body diode sweeps, the full 4 x 4 ac admittance on 30 bias points, noise 1 Hz - 10 GHz,
  transient; 819 runs). With the ngspice-47 form: dc within 4.4e-7 for currents >= 1 pA
  (1.1e-11 above 1 nA), noise 8e-14, the same Verilog-A in VACASK and in ngspice (OSDI) within
  1e-12 in ac. The ac differences to ngspice's built-in model are ngspice's hand-coded
  derivatives (`b4v5ld.c`): central finite differences of ngspice's own dc currents and
  charges agree with the Verilog-A to 1e-11 and not with ngspice's ac values (up to 1e-5 of
  the channel conductance, the gate tunnelling rows at the 1e-12 S level, 8e-17 F of the
  capacitances; e.g. the `dVdseffCV_dVb` term of `b4v5ld.c` 3365, `(1.0 - T5)` for
  `(T4 - T5)`).
* Through the translated library: `compare.py` (`hacking/vacask/README.md`), set-ups `vc`
  (this file) and `vc47` (ngspice-47 form).

## Licensing

* `bsim4v5.va` carries VADistiller's header ("Model generated by Verilog-A Distiller.
  (c)2026 Arpad Buermen. All rights reserved. SPDX-License-Identifier: AGPL-3.0-or-later",
  as VACASK's own `devices/spice/*.va`) followed by the copyright notices of the converted C
  sources (Regents of the University of California 2004 / 2005; Xuemei Xi, Mohan Dunga, Ali
  Niknejad, Chenming Hu). Keep the header with the file.
* `AGPL-3.0-or-later.txt`: the licence text (VADistiller's `LICENSES/`), shipped with the
  `.va`.
* `B4TERMS_OF_USE`: the UC Berkeley BSIM terms (acknowledge the BSIM Research Group in the
  documentation, reproduce the copyright notices, no charge for the code itself).
* `xlat_bsim4v5.py` keeps the AGPL-3.0-or-later header of `xlat_bsim4v8.py` it is derived
  from.
