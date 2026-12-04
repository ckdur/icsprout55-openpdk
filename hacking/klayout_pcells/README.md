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

Not generated: re_nwaa_2t (NW under AA with SAB holes: rules NWresAA_* need an AA 0.9 wider than
the NW and an NP / SAB-hole construction), the 3-terminal resistors (RESCKTLVS), mom_3t
(shielded), varactors, BJTs, the vendor's multi-segment resistors.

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
instance from the Calibre source).
