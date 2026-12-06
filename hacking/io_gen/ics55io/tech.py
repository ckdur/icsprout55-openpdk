"""PDKMaster technology description of ICsprout 55 nm (ICS55, 1P6M: M1-M5 + T4M2, ALPAD pad).

Rule values come from rules.py (each one names its vendor Calibre rule, checked by
check_rules.py). GDS numbers are the ones of the vendor layer map (LAYER MAP statements of the
Calibre DRC deck, hacking/svrf2klayout/ICsprout_CalDRC_expanded.svrf).

Written for the c4m-flexio IO generator; not a complete PDK description (no MIM, no DNW, no VT
implants, no 1.8 / 2.5 V devices).
"""
from typing import cast, TypeVar, Generic

from pdkmaster.typing import GDSLayerSpecDict
from pdkmaster.technology import (
    property_ as _prp, primitive as _prm, technology_ as _tch, geometry as _geo,
)
from pdkmaster.design import (
    layout as lay, circuit as ckt, cell as _cell, library as _lbry, factory as _fab,
)

from math import ceil

from .rules import R as _R
from . import option as _opt


def R(name: str) -> float:
    """Rule value rounded up to 0.01 um: c4m-flexio / flexcell place shapes at half of
    spacings and widths; values on a 0.01 um raster keep everything on the 0.005 um grid
    (0.125, 0.055, 0.015 ... gave off-grid shapes)."""
    v = _R(name)
    return round(ceil(round(v/0.01, 6))*0.01, 3)

__all__ = [
    "tech", "layoutfab", "cktfab", "gds_layers", "textgds_layers",
    "Cell", "Library", "FactoryCell", "FactoryOnDemandCell", "CellFactory",
]

Enc = _prp.Enclosure


class _ICS55(_tch.Technology):
    @property
    def name(self):
        return "ICS55"

    @property
    def grid(self):
        return 0.005

    def __init__(self):
        prims = _prm.Primitives(_prm.Base(type_=_prm.pBase))

        metal_names = ("MET1", "MET2", "MET3", "MET4", "MET5", "T4M2")
        via_names = ("CT", "VIA1", "VIA2", "VIA3", "VIA4", "T4V2")
        pin_prims = {
            name: _prm.Marker(name=f"{name}.pin") for name in ("ACT", "POLY", *metal_names, "CB")
        }
        prims += pin_prims.values()
        obs_prims = {
            name: _prm.Marker(name=f"{name}.obs")
            for name in ("ACT", "POLY", *metal_names, *via_names)
        }
        prims += obs_prims.values()

        NW = _prm.Well(
            name="NW", type_=_prm.nImpl,
            min_width=R("nw_w"), min_space=R("nw_s"), min_space_samenet=R("nw_s_samenet"),
            min_area=R("nw_a"),
        )
        NP = _prm.Implant(
            name="NP", type_=_prm.nImpl,
            min_width=R("imp_w"), min_space=R("imp_s"), min_area=R("imp_a"),
        )
        PP = _prm.Implant(
            name="PP", type_=_prm.pImpl,
            min_width=R("imp_w"), min_space=R("imp_s"), min_area=R("imp_a"),
        )
        TG = _prm.Insulator(name="TG", min_width=R("tg_w"), min_space=R("tg_s"))
        SAB = _prm.ExtraProcess(
            name="SAB", min_width=R("sab_w"), min_space=R("sab_s"), min_area=R("sab_a"),
        )
        # device recognition markers (LVS needs them, no DRC rule is exempted by them)
        POLYres = _prm.Marker(name="POLYres")  # 41/4: poly resistor (resPOLY in the LVS deck)
        DIODE = _prm.Marker(name="DIODE")  # 191/12: junction diode (nDioJunc / pDioJunc)
        # 313/12: LVS only, the substrate inside is its own net (sub2Ring in the LVS deck);
        # no DRC rule reads it. Used for the iovss substrate of the IO cells, as the vendor IO.
        SUBCKTLVS = _prm.Auxiliary(name="SUBCKTLVS")
        # ESD devices (esd.py, patch 0015): ESD1 = ESD implant (55;1, NMOS drains; ESD_W_1 / S_1 /
        # A_1 / A_2 and ESDN_9..11), ESDIOE = ESD device marker (232;12): the ESDN_* / ESDP_*
        # rules apply inside it, SAB over the gate is allowed there (SAB_S_4 / S_5 / R_2 waivers)
        ESD1 = _prm.Auxiliary(name="ESD1")
        ESDIOE = _prm.Auxiliary(name="ESDIOE")
        prims += (NW, NP, PP, TG, SAB, POLYres, DIODE, SUBCKTLVS, ESD1, ESDIOE)

        ACT = _prm.WaferWire(
            name="ACT", pin=pin_prims["ACT"], blockage=obs_prims["ACT"],
            # min width 0.15 instead of 0.08 (ACT_W_1): c4m-flexio draws contactless active
            # strips of min width along the cell edges (ACT_L_1 limits AA < 0.15 um to 25 um
            # without contacts)
            min_width=R("act_l_narrow_w"),
            min_space=R("act_s_wide"), min_area=R("act_a"),
            allow_in_substrate=True, well=NW, implant=(NP, PP),
            min_implant_enclosure=(Enc(R("imp_aa_enc")), Enc(R("imp_aa_enc"))),
            min_implant_enclosure_same_type=(Enc(R("imp_tap_enc")), Enc(R("imp_tap_enc"))),
            implant_abut="all", allow_contactless_implant=False,
            # the TG values (ACT_EN_2a, ACT_S_6: 0.31) for all AA: in the IO cells 1.2 V and
            # 3.3 V devices share n-wells, and ACT_EN_2a applies to every P+AA in an NW that
            # interacts with TG (ACT_EN_2 / ACT_S_5 alone: 0.15)
            min_well_enclosure=Enc(R("act_nw_enc_tg")),
            min_well_enclosure4oxide={TG: Enc(R("act_nw_enc_tg"))},
            min_substrate_enclosure=Enc(R("act_nw_space_tg")),
            min_substrate_enclosure4oxide={TG: Enc(R("act_nw_space_tg"))},
            allow_well_crossing=False,
            # TG_EN_1 is 0.25; 0.31 = the NW enclosure, so that TG and NW edges around 3.3 V
            # PMOS coincide (TG_EX_1 / TG_EX_2 / TG_O_1: 0 or >= 0.47)
            oxide=TG, min_oxide_enclosure=Enc(max(R("tg_act_enc"), R("act_nw_enc_tg"))),
        )
        POLY = _prm.GateWire(
            name="POLY", pin=pin_prims["POLY"], blockage=obs_prims["POLY"],
            min_width=R("po_w"), min_space=R("po_s"),
            space_table=(((0.135, 0.185), R("po_s_wide")),),
            min_area=R("po_a"),
        )
        prims += (ACT, POLY)

        def table(s042, s15):
            return (((0.42, 0.42), s042), ((1.5, 1.5), s15))

        metals = {
            "MET1": _prm.MetalWire(
                name="MET1", pin=pin_prims["MET1"], blockage=obs_prims["MET1"],
                # min_space 0.15 (MET1_S_2) instead of 0.09 (MET1_S_1): c4m-flexio ignores
                # the space table
                min_width=R("m1_w"), min_space=R("m1_s_042"),
                space_table=table(R("m1_s_042"), R("m1_s_15")), min_area=R("m1_a"),
            ),
            **{
                m: _prm.MetalWire(
                    name=m, pin=pin_prims[m], blockage=obs_prims[m],
                    # min_space 0.26 instead of 0.10 (M2_S_1): c4m-flexio ignores the space
                    # table and mostly spaces wires by 2*min_space, which then gives the
                    # 0.5 um needed next to wide (>= 1.5 um) metal (M2_S_3 .. M5_S_3), with
                    # 0.01 margin for the shapes it puts one min_space from both cell edges
                    min_width=R("mn_w"), min_space=0.5*R("mn_s_15") + 0.01,
                    space_table=table(R("mn_s_042"), R("mn_s_15")), min_area=R("mn_a"),
                ) for m in ("MET2", "MET3", "MET4", "MET5")
            },
            "T4M2": _prm.MetalWire(
                name="T4M2", pin=pin_prims["T4M2"], blockage=obs_prims["T4M2"],
                min_width=R("t4m2_w"), min_space=R("t4m2_s"),
                space_table=(((2.0, 2.0), R("t4m2_s_2")),), min_area=R("t4m2_a"),
            ),
        }
        prims += metals.values()

        vias = {
            "CT": _prm.Via(
                name="CT", blockage=obs_prims["CT"],
                width=R("ct_w"), min_space=R("ct_s_array"),
                bottom=(ACT, POLY), top=metals["MET1"],
                min_bottom_enclosure=(
                    # 0.03 on all sides (CT_EN_2a 0.015, CT_EN_2b 0.03): AA with contact is then
                    # 0.15 = the AA min width, which the frame assumes for the tap rows
                    Enc(R("ct_aa_enc2")),
                    Enc((R("ct_po_enc"), R("ct_po_enc2"))),
                ),
                # CT_EN_4a_4b_4c: 0 / 0.04 on opposite sides (CT_EN_4d: 0.04 all around in
                # M1 wider than 1 um, not expressed here; checked by DRC)
                min_top_enclosure=Enc((0.0, R("ct_m1_enc2"))),
            ),
        }
        for n, (bot, top) in enumerate(
            (("MET1", "MET2"), ("MET2", "MET3"), ("MET3", "MET4"), ("MET4", "MET5")), 1,
        ):
            vias[f"VIA{n}"] = _prm.Via(
                name=f"VIA{n}", blockage=obs_prims[f"VIA{n}"],
                width=R("v_w"), min_space=R("v_s"),
                bottom=metals[bot], top=metals[top],
                # V1_EN_2a_2b_2c: 0 / 0.04 on opposite sides is enough; 0.02 / 0.04 so that a
                # via pad of two vias reaches the M1 area (MET1_A_1 0.042)
                min_bottom_enclosure=Enc((0.02, R("v_bot_enc2"))),
                min_top_enclosure=Enc((R("v_top_enc"), R("v_top_enc2"))),
            )
        vias["T4V2"] = _prm.Via(
            name="T4V2", blockage=obs_prims["T4V2"],
            width=R("t4v2_w"), min_space=R("t4v2_s"),
            bottom=metals["MET5"], top=metals["T4M2"],
            min_bottom_enclosure=Enc((R("t4v2_m5_enc"), R("t4v2_m5_enc2"))),
            min_top_enclosure=Enc(R("t4v2_t4m2_enc")),
        )
        prims += vias.values()

        CB = _prm.PadOpening(
            name="CB", pin=pin_prims["CB"],
            min_width=R("cb_w"), min_space=R("cb_s"),
            bottom=metals["T4M2"], min_bottom_enclosure=Enc(R("cb_t4m2_enc")),
        )
        # ALPAD (122/1): aluminium pad drawn over CB by the pad cell (RDL_EN_2: ALPAD must
        # enclose CB); not a routing layer here.
        ALPAD = _prm.Auxiliary(name="ALPAD")
        prims += (CB, ALPAD)

        CT = vias["CT"]
        prims += (
            _prm.Spacing(primitives1=ACT.in_(TG), min_space=R("act_s_tg")),  # ACT_S_1a
            # TG_S_2 is 0.25; 0.31 = the NW enclosure of a tap, so that the TG band of the IO
            # row starts on the NW edge of the tap row below it (TG_O_1: 0 or >= 0.47)
            _prm.Spacing(
                primitives1=ACT, primitives2=TG, min_space=max(R("tg_act_s"), R("act_nw_enc_tg"))),
            # PO_S_11 is 0.05; 0.17 so that an implant enclosing field poly by 0.15
            # (NP_EN_3 / PP_EN_3) stays 0.02 (NP_S_3 / PP_S_3) away from a tap of the other type
            _prm.Spacing(
                primitives1=POLY, primitives2=ACT,
                min_space=max(R("po_act_s"), R("imp_po_enc") + R("imp_tap_enc"))),
            _prm.Spacing(primitives1=CT, primitives2=ACT, min_space=R("ct_po_aa_s")),  # CT_S_3
            _prm.Spacing(primitives1=NP, primitives2=ACT, min_space=R("imp_aa_s")),  # NP_S_2
            _prm.Spacing(primitives1=PP, primitives2=ACT, min_space=R("imp_aa_s")),  # PP_S_2
            _prm.Spacing(primitives1=SAB, primitives2=(ACT, CT), min_space=R("sab_act_s")),  # SAB_S_3/6
            _prm.Spacing(primitives1=SAB, primitives2=POLY, min_space=R("sab_po_s")),  # SAB_S_5
        )

        # P+ poly resistor with salicide block: re_ppo_sab_2t (LVS: resPOLY AND PP AND SAB)
        prims += _prm.Resistor(
            name="rppo_sab", wire=POLY, min_width=R("res_w"), min_length=R("res_w"),
            contact=CT, min_contact_space=R("res_ct_sab"),
            indicator=(SAB, POLYres),
            min_indicator_extension=(
                max(R("res_sab_ext"), R("sab_po_enc")), R("res_pores_ext")),
            implant=PP, min_implant_enclosure=Enc(R("res_imp_enc")),
        )

        # junction diodes with the DIODE recognition marker; core (no oxide marker) diodes as
        # the vendor IO uses 1.2 V diodes for its ESD diodes (dio_1p2_*)
        prims += (
            _prm.Diode(
                name="ndio", wire=ACT, indicator=DIODE, min_indicator_enclosure=Enc(0.0),
                implant=NP, min_implant_enclosure=Enc(R("imp_aa_enc")),
            ),
            _prm.Diode(
                name="pdio", wire=ACT, indicator=DIODE, min_indicator_enclosure=Enc(0.0),
                implant=PP, min_implant_enclosure=Enc(R("imp_aa_enc")),
                well=NW, min_well_enclosure=Enc(R("act_nw_enc")),
            ),
        )

        lvgate = _prm.MOSFETGate(
            name="lvgate", active=ACT, poly=POLY,
            min_l=R("po_l_core"), min_w=0.12,  # ACT_W_3a
            min_sd_width=R("aa_ext_po"), min_polyactive_extension=R("po_ext_aa"),
            min_gate_space=R("po_s_aa"),
            contact=CT, min_contactgate_space=R("ct_gate_s_core"),
        )
        # IO devices (option.py): v2 / 1825 = 2.5 V TG devices in 3.3 V overdrive, recognised
        # by OD (154/12) over the gate (nio2_od_gate in the LVS deck); no DRC rule checks OD
        # itself, it is drawn with the TG gate enclosure
        od_args = {}
        if _opt.OD:
            OD = _prm.Marker(name="OD")
            prims += OD
            od_args = dict(inside=OD, min_gateinside_enclosure=Enc(R("tg_gate_enc_sd")))
        hvgate = _prm.MOSFETGate(
            name="hvgate", active=ACT, poly=POLY, oxide=TG,
            min_gateoxide_enclosure=Enc(R("tg_gate_enc_sd")), **od_args,
            min_l=R("po_l_33"), min_w=0.21,  # ACT_W_3b
            min_sd_width=R("aa_ext_po"), min_polyactive_extension=R("po_ext_aa"),
            min_gate_space=R("po_s_tg"),
            contact=CT, min_contactgate_space=R("ct_gate_s_33"),
        )
        # NP_EX_1_EX_1a (CMACRO SNP_68): 0.3 along source/drain (also NP_S_5 / PP_S_5 act on
        # the poly edges only), 0.16 past the AA edge at the gate ends; there the gate poly
        # end (PO_EX_2, 0.14) also needs NP_EN_3 (0.15): 0.29, so 0.3 on all sides
        imp_enc = Enc(max(
            R("imp_gate_enc"), R("imp_gate_po_enc"), R("po_ext_aa") + R("imp_po_enc"),
        ))
        # OD devices: PO_W_2f, NMOS L >= 0.50, PMOS L >= 0.40 (the v2 vendor IO CDL uses
        # nmod3p3_lp L=0.5, pmod3p3_lp L=0.4); 1833: PO_W_2d 0.38 for both. The primitive
        # names stay nm3p3 / pm3p3, the SPICE names follow the option (spice.py)
        # c4m-flexio stacks n and p IO gates on common poly columns and needs one L for
        # both: 0.5 (>= 0.40 for the PMOS, also inside ESDP_3's 0.4 .. 0.5)
        nl = max(R("po_l_od_n"), R("po_l_od_p")) if _opt.OD else None
        pl = nl
        trans = {
            name: _prm.MOSFET(
                name=name, gate=gate, implant=impl, well=well, min_gateimplant_enclosure=imp_enc,
                **({} if l is None else {"min_l": l}),
            ) for name, gate, impl, well, l in (
                ("nm1p2", lvgate, NP, None, None), ("pm1p2", lvgate, PP, NW, None),
                ("nm3p3", hvgate, NP, None, nl), ("pm3p3", hvgate, PP, NW, pl),
            )
        }
        prims += (lvgate, hvgate, *trans.values())
        prims += (
            _prm.Spacing(  # SAB_S_4
                primitives1=SAB, primitives2=tuple(t.gate4mosfet for t in trans.values()),
                min_space=R("sab_gate_s")),
        )

        prims += (_prm.Auxiliary(name=name) for name in ("TEXT", "prBoundary"))

        super().__init__(primitives=prims)


tech: _tch.Technology = _ICS55()
cktfab = ckt.CircuitFactory(tech=tech)
layoutfab = lay.LayoutFactory(tech=tech)

# GDS layer numbers (vendor layer map): drawn layers datatype 1, pin shapes and labels on the
# text datatype 6 of the metals (MET1text ... as TEXT LAYER in the LVS deck).
gds_layers: GDSLayerSpecDict = {
    "NW": (9, 1), "ACT": (2, 1), "TG": (28, 1), "POLY": (41, 1), "POLYres": (41, 4),
    "NP": (52, 1), "PP": (53, 1), "SAB": (71, 1), "CT": (72, 1),
    "MET1": (81, 1), "MET2": (82, 1), "MET3": (83, 1), "MET4": (84, 1), "MET5": (85, 1),
    "VIA1": (91, 1), "VIA2": (92, 1), "VIA3": (93, 1), "VIA4": (94, 1),
    "T4V2": (113, 1), "T4M2": (103, 1), "CB": (121, 1), "ALPAD": (122, 1),
    "DIODE": (191, 12), "SUBCKTLVS": (313, 12),
    "ESD1": (55, 1), "ESDIOE": (232, 12), "prBoundary": (351, 12),
    # TEXT: free text without electrical meaning, a layer no deck reads
    "TEXT": (63, 0),
}
if _opt.OD:
    gds_layers["OD"] = (154, 12)
textgds_layers: GDSLayerSpecDict = {}
for name, (layer, _) in tuple(gds_layers.items()):
    if name in ("MET1", "MET2", "MET3", "MET4", "MET5", "T4M2", "POLY", "ACT"):
        gds_layers[f"{name}.pin"] = (layer, 6)
        textgds_layers[f"{name}.pin"] = (layer, 6)
    if name in ("MET1", "MET2", "MET3", "MET4", "MET5", "T4M2", "POLY", "ACT",
                "CT", "VIA1", "VIA2", "VIA3", "VIA4", "T4V2"):
        # obstruction shapes are only used for abstract views; datatype 100 is not read by
        # the decks
        gds_layers[f"{name}.obs"] = (layer, 100)
gds_layers["CB.pin"] = (122, 6)
textgds_layers["CB.pin"] = (122, 6)


class Cell(_cell.Cell):
    def __init__(self, *, name: str):
        super().__init__(name=name, tech=tech, cktfab=cktfab, layoutfab=layoutfab)


class Library(_lbry.Library):
    def __init__(self, *, name: str):
        super().__init__(name=name, tech=tech)


class FactoryCell(_fab.FactoryCell):
    def __init__(self, *, name: str, fab: "CellFactory"):
        super().__init__(name=name, fab=fab)

    @property
    def fab(self) -> "CellFactory":
        return cast(CellFactory, super().fab)


_factorycell_type_ = TypeVar("_factorycell_type_", bound=FactoryCell)


class FactoryOnDemandCell(_fab.FactoryOnDemandCell, FactoryCell):
    def __init__(self, *, name: str, fab: "CellFactory"):
        super().__init__(name=name, fab=fab)


class CellFactory(_fab.CellFactory[FactoryCell], Generic[_factorycell_type_]):
    def __init__(self, *,
        lib: Library, cell_class: type[_factorycell_type_] = FactoryCell,
        name_prefix: str = "", name_suffix="",
    ):
        super().__init__(
            lib=lib, cktfab=cktfab, layoutfab=layoutfab, cell_class=cell_class,
            name_prefix=name_prefix, name_suffix=name_suffix,
        )
