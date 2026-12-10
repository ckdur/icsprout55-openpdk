# KLayout PCells for icsprout55

`icsprout55/libs.tech/klayout/python/ics55_pycell_lib/` is a KLayout Python PCell library
(`pya.Library` "ICS55", bound to the technology `ics55`) in the style of the gf180mcu /
sky130 / IHP sg13g2 KLayout PCell libraries. It is the KLayout counterpart of the Magic
device generators (`libs.tech/magic/ics55.tcl`, [devices.md](../magic/devices.md)): the same
devices, the same parameter names and the same geometry, plus devices Magic cannot extract.

| file | content |
|---|---|
| `tech.py` | GDS layers, the rule table `R` and the device tables (copies of the `R` / `mosdev` / `diodev` / `resdev` / `mresdev` arrays of ics55.tcl) |
| `draw.py` | the Magic generators ported line by line (`*_check` / `*_draw`, same snapping); a `Painter` collects Magic paint types and turns them into GDS layers like the Magic cifoutput |
| `extra.py` | devices without a Magic generator: diffusion and N-well resistors, MOM capacitor |
| `extra2.py` | second set: 3-terminal resistors, well / native diodes, BJTs, varactors, `mom_3t` |
| `rf.py` | RF MOS layout and the spiral inductor (adapted from Yan Lu's Apache-2.0 PCells, see below; Magic generator too) |
| `pcells.py` | one `PCellDeclarationHelper` per device (parameters, `coerce_parameters` = the Magic `*_check`) |
| `netlist.py` | SPICE / CDL instance line or `.subckt` of a device (`ics55_pycell_lib.spice(dev, params, cell, fmt)`) |
| `layout.py` | drawing -> KLayout cell (layers merged, cuts as boxes, pin labels) |
| `tech/pymacros/ics55_pcells.lym` | autorun macro of the technology folder: adds `../python` to `sys.path` and registers the library |

## Use

GUI: point KLayout at the technology folder and pick the technology `ics55` for the layout
(File > Layout Properties, or the technology selector); the library "ICS55" then shows in the
Libraries panel, and Edit > Instance offers its PCells with a parameter form.

```bash
KLAYOUT_PATH=$PDK_ROOT/$PDK/libs.tech/klayout klayout -e      # edit mode
```

The library is registered for the technology `ics55` only: a layout without that technology
does not see it (this is how KLayout scopes PDK libraries). Scripts (`klayout -b` skips autorun
macros, a standalone `python3` with the `klayout` package works the same way):

```python
import sys; sys.path.insert(0, PDK + "/libs.tech/klayout/python")
import klayout.db as db, ics55_pycell_lib as I
I.register()
ly = db.Layout(); ly.dbu = 0.001; ly.technology_name = "ics55"
top = ly.create_cell("TOP")
m = ly.create_cell("nm1p2_svt_lp", "ICS55", {"w": 2.0, "l": 0.06, "nf": 2, "doports": True})
top.insert(db.CellInstArray(m.cell_index(), db.Trans()))
print(I.spice("nm1p2_svt_lp", {"w": 2.0, "l": 0.06, "nf": 2}, "M1", "cdl"))
```

## Devices and parameters

Same names, defaults and checks as the Magic generators (devices.md has the meaning, pin order
and parameter-to-model mapping). Lengths in um; `doports` adds the pin labels (MET1/MET2
text on 81/1 / 82/1 plus the pin shape on datatype 6, as Magic writes them).

| devices | parameters |
|---|---|
| MOS `nm1p2_{svt,lvt,hvt}_lp`, `pm1p2_*`, `nnat1p2_lp`, `nm2p5_lp`, `pm2p5_lp`, `nnat2p5_lp`, `nmod3p3_lp`, `pmod3p3_lp`, `nnatod3p3_lp` | `w` (total, all fingers), `l`, `nf`, `m` (extra fingers in one ring), `gc` top / bottom, `sdconn`, `guard`, `doports` |
| diodes `dio_1p2_np_pw{,_lvt,_hvt}_lp`, `dio_1p2_pp_nw{,_lvt,_hvt}_lp`, `dio_2p5_np_pw_lp`, `dio_2p5_pp_nw_lp` | `w`, `l` (diode AA), `guard`, `doports` |
| poly resistors `re_npo_2t`, `re_ppo_2t`, `re_npo_sab_2t`, `re_ppo_sab_2t`, `re_hrpo_2t` | `w`, `l`, `guard` (SUB ring), `doports` |
| metal resistors `re_m1_2t` .. `re_m5_2t`, `re_tm2_2t` | `w`, `l`, `doports` |
| `ptap`, `ntap`, `pguard`, `nguard` | `w`, `l` (patch / inner opening), `mv` (in TGOX), `doports` |
| **new** `re_ndif_2t`, `re_pdif_2t` (silicided, ACTres) | `w`, `l` (contact edge to contact edge, AAres_R_4), `guard`, `doports` |
| **new** `re_ndif_sab_2t`, `re_pdif_sab_2t` (SAB over the body) | `w`, `l` (SAB length; SAB area >= 0.8), `guard`, `doports` |
| **new** `re_nwsti_2t` (N-well under STI, NW1res 9/4) | `w` (NW width >= 1.8), `l` (marker length), `guard`, `doports` |
| **new** `mom_2t` | `lf` (finger length), `nf` (fingers), `bm`, `tm` (bottom / top metal, 1..5), `doports` |
| **new (extra2.py)** 3-terminal resistors `re_{npo,ppo,npo_sab,ppo_sab,hrpo,ndif,pdif,ndif_sab,pdif_sab,nwsti,nwaa,alpa}_3t`, `re_m1_3t` .. `re_m5_3t`, `re_tm2_3t` | as the 2-terminal one (`w`, `l`, `guard` default on, `doports`); the third terminal is `SUB` (pickup ring) |
| **new** `re_nwaa_2t` (NW under AA, NW1res 9/4) | `w` (NW width >= 1.8), `l`, `guard`, `doports` |
| **new** `re_alpa_2t` (Al RDL, ALPADres 122/4) | `w` (>= 3), `l` (>= 3), `doports` |
| **new** `dio_1p2_np_psub_nt_lp`, `dio_2p5_np_psub_nt_lp` (native N+ / P-sub, PSUB 261/12), `dio_1p2_nw_psub_lp` (N-well / P-sub), `dio_1p2_dnw_psub_lp` (DNW / P-sub), `dio_1p2_pw_dnw_lp` (isolated P-well / DNW), `dio_1p2_np_pw_dnw_lp` (N+ / P-well in a DNW) | `w`, `l` = the area the LVS deck extracts (AA; NW; DNW >= 3 x 3; isolated PW >= 1.5 x 1.5), `guard`, `doports` |
| **new** BJTs `vnpn{1p2,2p5}_{2,5,10}x_lp`, `vpnp{1p2,2p5}_{2,5,10}x_lp` | `guard`, `doports` (the emitter 2 x 2 / 5 x 5 / 10 x 10 um is the device name); pins C B E |
| **new** varactors `var1p2_npd_nw_lp`, `var2p5_npd_nw_lp` | `wr` (gate width), `lr` (gate length >= 0.15 / 0.5), `nf`, `guard`, `doports` |
| **new** `mom_3t` | as `mom_2t` plus `shielding` 0 (none, B = substrate ring) / 1 (poly plate) / 2 (M1 plate, bm 2 tm 3); pins PLUS MINUS B |
| **new (rf.py)** RF MOS `nm1p2_{svt,lvt,hvt}_rf`, `pm1p2_{svt,lvt,hvt}_rf` | `w` (total), `l`, `nf`, `gc` top / both, `sdswap`, `guard`, `doports`; netlist and LVS as the `_lp` model |
| **new (rf.py)** spiral inductor `ind_tm2` | `nt` (turns, quarter steps 2 .. 8), `dout` (outer size, 0 = smallest), `w`, `s` (T4M2 trace), `pgs` (ground shield), `pgsw`, `pgss` (shield stripes), `doports`; pins PLUS MINUS [B] |

New devices (`extra.py`, geometry from the LVS seeds and the AAres / NWresSTI / SAB / MOM rules
of the Calibre decks; the rule names are in the code):
- Diffusion resistors: AA strip between two contact rows, NP / PP 0.18 around (AAres_EN_1); the
  silicided one has ACTres from contact edge to contact edge, the unsilicided one SAB over the
  body (0.21 past AA, contacts exactly 0.21 from it) and ACTres 0.2 past the SAB. P+ resistors
  sit in an N-well; `guard` draws a P+ ring (n) or an N+ ring in the well (p, default on, so the
  well is biased: without it the recommended rule NW1_R_1 fires).
- `re_nwsti_2t`: NW strip with one N+ tap row at each end (AA exactly 0.28 around the contacts,
  NWresSTI_EN_1, abutting the NW1res marker, NP 0.38 around), NW1res 0.2 past the NW; ring 0.5
  from the NW.
- `mom_2t`: horizontal fingers 0.1 / 0.1 between a PLUS (left) and MINUS (right) bus of 0.14 on
  every metal bm..tm, finger ends 0.1 from the other bus; adjacent metals alternate the finger
  polarity, so only the buses overlap (stacked 0.09 vias). Markers MOMLVS1 323/12 with the text
  `momcap<bm><tm>`, MOMTER 282/12, MnMOM (n/10) and Mn dmblk (n/3). LVS reads `lf` = finger
  overlap / 0.1 + 0.1 (= the drawn finger length), `nf`, `bm`, `tm` (Calibre TRACE PROPERTY).
  The thick T4M2 (M6) is not used: its minimum width is 0.4.

Netlist (`netlist.py`): MOS `X d g s b <model> w= l= nf= mr=` (ngspice) / `M ... W= L= nf= m=`
(CDL), diodes `D a c <model> area= pj=`, resistors `X PLUS MINUS <model> w= l= mr=1`, MOM
`X PLUS MINUS mom_2t lf= nf= bm= tm= mr=1`.

Second set (`extra2.py`, 2026-12-05; geometry from the Calibre LVS recognition of the seeds, markers and
TRACE PROPERTY lists plus the DRC rules, no Virtuoso code copied; no Magic generator for the
3-terminal resistors, nwaa, alpa and mom_3t: their markers RESCKTLVS 314, RES3TPOLY 329, MOMLVS1 323 are
above GDS layer 255, which Magic cannot write):
- `re_<x>_3t`: the 2-terminal layout plus the marker over the resistor body that the LVS deck uses for the
  third terminal (RESCKTLVS 314/12 for metal / diffusion / N-well / RDL, RES3TPOLY 329/12 for poly) and
  the SUB pickup ring (the `SUB` pin is the substrate under the body, `pWell(SUB)` of the DEVICE statement). High-R `re_hrpo_3t` has the ring 0.25 from the body (PP_S_1).
- `re_nwaa_2t` / `_3t`: NW strip, one N+ AA terminal block at each end (AA exactly 0.28 around the contacts in
  a SAB hole 0.28 around, hole area >= 0.8: SAB_A_2), NP 0.38, NW 0.38 around the AA, NW1res 0.2 past the NW,
  one big AA 0.9 around (NWresAA_*, ACT_L_2 / ACT_S_1 clean).
- `re_alpa_2t` / `_3t`: RDL strip with 3 um heads, ALPADres on the body (the device is RDL AND ALPADres NOT
  RESCKTLVS, terminals = RDL heads).
- Diodes: `np_psub_nt` = the N+ / P-well diode with the PSUB marker (+0.285, TG 0.47 past it for 2.5 V);
  `nw_psub` = N-well `w x l` with an N+ tap and a P+ ring (DIODE marker over the well);
  DNW diodes = N-well ring (width 1.75: DNW 0.4 into it, NW 1.0 past the DNW: DNW_EN_1 / DNW_O_1 / DNW_S_3)
  around the isolated P-well (a P+ tap inside it: DNW_R_3), DIODE marker covering the DNW (`dnw_psub`) or
  inside it (`pw_dnw`: `DIODE INSIDE DNW`).
- BJTs: pnp = the P+ diode in an N-well (emitter AA exactly 2 / 5 / 10 um square, BJT 195/12 marker; base = N+ ring
  in the NW, collector = P+ ring of the substrate); npn = the N+ diode in an isolated P-well (base = P+ ring,
  collector = the N-well ring N+ tap on the DNW). 2.5 V ones in TGOX.
- Varactors: N+ AA in an N-well (accumulation MOS cap), `nf` poly fingers (gate = PLUS, poly bar with contacts on
  top), N+ S/D contacts joined by an M1 bus below (= MINUS), NP over everything (0.16: NP_EN_3), VARAM 193/12 over
  the gates; LVS reads WR = gate width, LR = gate length, NF.
- `mom_3t`: `mom_2t` + RFTER 243/12 over the capacitor; shielding 1: poly plate + the text `mom_wips` on MOMLVS1
  (B = the poly, label B), 2: M1 plate + `mom_wims`, 0: P+ ring 0.5 around (B = substrate).

RF devices (`rf.py`, 2026-12-10; adapted from Yan Lu's Apache-2.0 KLayout PCells `ics55_rf_mos.py` /
`ics55_ind.py`, rewritten in this style; the notice and the changes are in the module header; Magic
generator in ics55.tcl, XOR identical except the INDALL / DMYBLK markers, which Magic cannot write and
`pcells_test.py` therefore skips when the Magic GDS lacks them):
- RF MOS `nm1p2_*_rf` / `pm1p2_*_rf`: the RF layout of the core MOS (gate pitch l + 0.30, S / D on M2 rails
  on via rows above and below the AA, gate bus 0.5 above, optional second bus below); netlists and LVS as the
  `_lp` model, `nf` fingers. The vendor decks have no RF MOS device (RFSDLVS / RF5TERLVS / RF6TERLVS unused).
- `ind_tm2`: square T4M2 spiral with an RDL overpass, optional quadrant P+ AA ground shield on a contacted
  ring (B), INDALL / DMYBLK. No inductor device in the vendor LVS deck: PLUS and MINUS extract as one net,
  so the library writes no netlist line for it (LVS `n/a`). Details and the deck findings in
  [devices.md](../magic/devices.md).

Still not generated: the vendor's multi-segment resistors, the 3.3 V (`3p3`) diodes / BJTs / varactors of the
decks (IO option DGOX_33 / TGOX_33 only), the parasitic devices, SRAM / memory.

## Verification

`pcells_test.py` instantiates every case through the registered library (as the GUI does) and
checks: XOR against the Magic generator for the same parameters (every GDS layer and the port
labels), full KLayout DRC deck (ICS55: IO=1825, flat, no density), KLayout LVS (IO=TGOX_25)
against the CDL the library writes, and with `--calibre` (host) Calibre DRC and LVS.

```bash
# in the container, repo root (draws the Magic reference with devices_test.py into DIR/magic)
python3 hacking/klayout_pcells/pcells_test.py --out /opt/ext/<dir> [--sweep 4] [--cases REGEX]
# on the host with Calibre, same directory
. 616cad; python3 hacking/klayout_pcells/pcells_test.py --out /opt/ext/<dir> --calibre
```

HRP_O_1 on re_hrpo_2t was a KLayout deck bug (negative edge-directed output), fixed the same day.

Results 2026-12-04 (`--sweep 4 --seed 1`: 258 cases = the 83 fixed cases of devices_test.py,
23 fixed cases of the new devices, 128 + 24 seeded random cases over the parameter ranges):

| check | result |
|---|---|
| XOR against the Magic generator (234 cases, every layer + labels) | identical |
| KLayout DRC (all 258) | 0, except NW1_R_1 on P+ diffusion resistors drawn with `guard 0` (recommended rule, well left to the user; Calibre reports it too) |
| KLayout LVS | match on all (since the deck fix of the same day with the Calibre property programs: MOM LF / NF / BM / TM, diode A / P, resistor W / L compared with Calibre's tolerances) |
| Calibre DRC (all 258) | 0 (density rules ignored), same NW1_R_1 note |
| Calibre LVS (98 fixed cases with devices) | all CORRECT, MOM with LF / NF / BM / TM traced |
| negative tests (`--negative`, rerun with the fixed deck, `--sweep 2`: 182 cases, 172 variants) | KLayout and Calibre give the same verdict on all 172: W / L / A / P / LF +5 % and +0.2 % fail, +0.05 % match, MOM NF - 1 / BM / TM / MR = 2 fail, swapped resistor and MOM pins match |

`hacking/io_gen/tools/cdl_drop_empty.py` keeps the `mom_*` device stubs (it dropped the MOM
instance from the Calibre source) and, since the second set, the `var*` / `dio_*` / `vnpn*` / `vpnp*` ones.

Second set, 2026-12-05 (`--negative`, host Calibre): see the table in hacking/magic/devices.md. The KLayout LVS
limitations found then (`mom_3t` shield text `MOMLVS1 WITH TEXT "mom_wips"` lost, unshielded `mom_3t` extracted
twice, swapped C / B of a BJT and PLUS / MINUS of a varactor matching, `shielding` not compared) were deck bugs,
fixed the same day (hacking/svrf2klayout/README.md, "Fixed 2026-12-05"): `--negative` on the BJTs, varactors,
MOMs (now also `shielding` changed, one case per shield type) and resistors gives the Calibre verdict on all 58
variants (MOM PLUS / MINUS swapped match in both). `device_vectors.py` in `hacking/svrf2klayout/tests` runs
seeded mutations of these layouts through both DRC decks (results/device_vectors.txt).
