"""c4m-flexio IO library for ICS55: IOSpecification / IOFrameSpecification.

Dimensions marked GUESS are not taken from an ICS55 source: most of them are the values of the
IHP SG13G2 reference port (c4m-pdk-ihpsg13g2 c7628d7, c4m/pdk/ihpsg13g2/io.py) that only set the
floor plan of the cell. ESD related sizes are discussed in ../NOTES.md. Nothing here is ESD or
latch-up qualified.
"""
import os
from typing import Optional, Any, cast

from pdkmaster.technology import property_ as _prp, primitive as _prm
from pdkmaster.design import circuit as _ckt, layout as _lay, library as _lbry

from c4m.flexcell import factory as _stdfab
from c4m.flexio import (
    IOSpecification, TrackSpecification, IOFrameSpecification, IOFactory as _FlexIOFactory,
)

from . import tech as _tch
from .rules import R
from . import esd as _esd

__all__ = ["IOFactory", "iofab", "iolib", "cell_width", "cell_height"]

_prims = _tch.tech.primitives


class _IOStdCellFactory(_stdfab.StdCellFactory):
    """Small 1.2 V cells used inside the IO cells (gate decoder, level shifters)."""
    def __init__(self, *, lib: _tch.Library, name_prefix: str = ""):
        # GUESS: lambda of the IHP port; 0.06 um gives 12 um rows, 1.2 / 2.4 um devices.
        # Rails 0.96 um instead of 24 lambda (1.44): contacts at the rail edge then do not
        # fall under CT_EN_4d (0.04 enclosure all around in M1 wider than 1 um)
        dims = _stdfab.StdCellCanvas.compute_dimensions_lambda(lambda_=0.060)
        dims.update(m1_vssrail_width=0.96, m1_vddrail_width=0.96)
        canvas = _stdfab.StdCellCanvas(
            tech=lib.tech, **dims,
            nmos=cast(_prm.MOSFET, _prims["nm1p2"]), pmos=cast(_prm.MOSFET, _prims["pm1p2"]),
        )
        super().__init__(
            lib=lib, cktfab=_tch.cktfab, layoutfab=_tch.layoutfab, name_prefix=name_prefix,
            canvas=canvas,
        )


_clamp_w = tuple(float(v) for v in os.environ.get("ICS55IO_CLAMP_W", "4.4,6.66").split(","))

# density (2026-12-08): the substrate / n-well taps under the iovss / iovdd tracks are drawn as
# strips (AA + CT + M1) with wider gaps, so that AA / M1 stay below 80 % (ACT_D_1_max /
# MET1_D_1_max) and close to the pad driver cells (gradients ACT_D_3 / MET1_D_3); the gaps take
# PO dummies (post.py). ICS55IO_DENS=0 builds the former cells (12 um pitch, 1 um gaps).
# 2026-12-10 (density closure step 5, README "Step 10"): 11 um pitch, 9 um gaps, also 4.5 um
# at the outer ends of the end strips (patch 0018; else they are pitch - space / 2 wide), so ~2 um strips: a
# gap takes 5 rows of PO dummies and post.py puts AA dummies between them (was 8 / 4.2: 3.8 um
# strips, 2 rows, PO_D_2_min in the supply pad / corner windows of demo_chip).
# ICS55IO_DENS_TAP="maxpitch,space[,endspace]" for experiments ("8.0,4.2" = 2026-12-08).
dens_enabled = os.environ.get("ICS55IO_DENS", "1") != "0"
_acttap = tuple(float(v) for v in (
    os.environ.get("ICS55IO_DENS_TAP") or ("11.0,9.0,4.5" if dens_enabled else "12.0,1.0")).split(","))

# RC trigger of the rail clamp (IOPadIOVdd / IOPadVdd; README "Step 9", 2026-12-08). The MOS
# capacitor was the densest AA of the supply pad windows (ACT_D_3 against the core / edge
# windows next to the pad ring): its gate area is 2 x 7 x 4.5 x 8.8 = 554 um2 (~3.35 pF; was
# 2 x 7 x 9 x 9.5 = 1197 um2, ~7.3 pF) and the resistor 38 x 10 sq = 276 kohm (was 20 x 10 sq,
# 145 kohm), so the time constant stays (with the ~1.4 pF inverter input: 1.31 us, was 1.26 us).
# The inverter NMOS keeps its width (12 x 4.5 x 2 = 108 um; c4m-flexio puts it in the capacitor
# rows, which need the same finger width). The two capacitor rows are 5.25 um apart (was 0.25):
# the rows are 9 um lower than before, and the space puts the inverter's supply pin (via1 / via2
# stack at the top of its pmos guard ring) back on an iovdd M3 track segment instead of the 2.5 um
# gap between two segments (open supply otherwise). The rail clamp array itself is unchanged.
# ICS55IO_DENS=0 (or ICS55IO_ESD=0) keeps the former values. ICS55IO_RC="name=value,..."
# overrides them (experiments): capvdd_fingers, capvdd_w, capvdd_l, invvdd_n_w (= capvdd_w),
# invvdd_n_fingers, resvdd_fingers, resvdd_lfinger, rcmosfet_row_minspace
if dens_enabled and _esd.esd_enabled():
    _rc = dict(capvdd_fingers=7, capvdd_w=4.5, capvdd_l=8.8, invvdd_n_w=4.5, invvdd_n_fingers=12,
               resvdd_fingers=38, resvdd_lfinger=10.0, rcmosfet_row_minspace=5.25)
else:
    _rc = dict(capvdd_fingers=7, capvdd_w=9.0, capvdd_l=9.5, invvdd_n_w=9.0, invvdd_n_fingers=6,
               resvdd_fingers=(20 if _esd.esd_enabled() else 10),
               resvdd_lfinger=(10.0 if _esd.esd_enabled() else 20.0), rcmosfet_row_minspace=0.25)
for _item in filter(None, os.environ.get("ICS55IO_RC", "").split(",")):
    _k, _v = _item.split("=")
    _rc[_k] = type(_rc[_k])(float(_v)) if not isinstance(_rc[_k], int) else int(_v)

# iovdd / secondiovss track shift of the ESD arrays (see the track specification below)
_trk_y = 5.0 if _esd.esd_enabled() else 0.0

cell_width = 80.0   # GUESS (IHP port 80 um; vendor ICS55 IO pitch is 65 um)
cell_height = 180.0  # GUESS (IHP port 180 um; vendor ICS55 IO is 130 um + 20 um pad region)


class IOFactory(_FlexIOFactory):
    def __init__(self, *,
        lib: _tch.Library, cktfab: _ckt.CircuitFactory = _tch.cktfab,
        layoutfab: _lay.LayoutFactory = _tch.layoutfab,
        name_prefix: str = "", name_suffix: str = "",
    ):
        stdcellfab = _IOStdCellFactory(lib=lib, name_prefix=f"{name_prefix}sc_")
        nmos = cast(_prm.MOSFET, _prims["nm1p2"])
        pmos = cast(_prm.MOSFET, _prims["pm1p2"])
        ionmos = cast(_prm.MOSFET, _prims["nm3p3"])
        iopmos = cast(_prm.MOSFET, _prims["pm3p3"])
        rppo = cast(_prm.Resistor, _prims["rppo_sab"])
        iospec = IOSpecification(
            stdcellfab=stdcellfab,
            nmos=nmos, pmos=pmos, ionmos=ionmos, iopmos=iopmos,
            monocell_width=cell_width,
            # > MET1_S_3 / M2_S_3 (0.5 um for >= 1.5 um wide metal)
            metal_bigspace=0.6, topmetal_bigspace=4.0,
            # clamps: 3.3 V MOS, L from the ESD guidance ESDN_3 / ESDP_3 (0.5 um; the vendor IO
            # uses 0.5 / 0.5 .. 0.65 um). Finger W and counts: GUESS (IHP port), see NOTES.md
            # (experiments: ICS55IO_CLAMP_W="nmos_w,pmos_w" overrides the finger widths)
            clampnmos=None, clampnmos_w=_clamp_w[0], clampnmos_l=R("esd_n_l"), clampnmos_rows=1,
            clamppmos=None, clamppmos_w=_clamp_w[1], clamppmos_l=R("esd_p_l"),
            clamppmos_rows=(1 if _esd.esd_enabled() else 2),  # ESD arrays: one row (esd.py)
            clampfingers=int(os.environ.get("ICS55IO_CLAMPFINGERS", "0")), clampfingers_analog=20,
            clampdrive={"4mA": 2, "16mA": 8, "30mA": 15},
            rcclampdrive=43, rcclamp_rows=4,
            # contact spacings in the clamps: >= CT_S_5 (0.09); source side >= ESDN_2 (0.15)
            clampgate_gatecont_space=0.14, clampgate_sourcecont_space=0.24,
            clampgate_draincont_space=0.51,  # GUESS (IHP port); no SAB drain ballast
            add_clampsourcetap=False,
            clampdrain_layer=None, clampgate_clampdrain_overlap=None, clampdrain_active_ext=None,
            clampdrain_gatecont_space=None, clampdrain_contcolumns=1, clampdrain_via1columns=2,
            nres=rppo, pres=rppo,
            ndiode=cast(_prm.Diode, _prims["ndio"]), pdiode=cast(_prm.Diode, _prims["pdio"]),
            # secondary protection resistor: 1 sq of re_ppo_sab (725.7 ohm/sq in the LVS
            # deck; POLYres_W_1 asks >= 1 square) = 726 ohm; vendor P65_1233_PAR: W=8 L=3.34,
            # 303 ohm
            secondres_width=2.0, secondres_length=2.0, secondres_active_space=0.6,
            corerow_height=10, corerow_nwell_height=6,  # GUESS (IHP port)
            iorow_height=8.5, iorow_nwell_height=5.25,  # GUESS (IHP port)
            nwell_minspace=2.0,  # >= NW1_S_3 / NW1_S_5 (1.2 um)
            levelup_core_space=1.0,
            # RC clamp (IOVdd cell): resistor 10 fingers x 20 sq x 725.7 = 145 kohm (IHP port:
            # 135 kohm), inverter and capacitor MOS: GUESS (IHP port)
            # ESD arrays: the 38 um rail clamp leaves ~15 um above it, so the same 200 squares
            # are drawn as 20 fingers x 10 sq instead of 10 x 20 sq; since Step 9 (density)
            # 38 x 10 sq = 276 kohm with the smaller capacitor (_rc above)
            resvdd_prim=rppo, resvdd_w=1.0,
            resvdd_lfinger=_rc["resvdd_lfinger"], resvdd_fingers=_rc["resvdd_fingers"],
            resvdd_space=0.65,
            invvdd_n_mosfet=ionmos, invvdd_n_l=0.5, invvdd_n_w=_rc["invvdd_n_w"],
            invvdd_n_fingers=_rc["invvdd_n_fingers"],
            invvdd_n_rows=2,
            invvdd_p_mosfet=iopmos, invvdd_p_l=0.5, invvdd_p_w=7.0, invvdd_p_fingers=50,
            capvdd_l=_rc["capvdd_l"], capvdd_w=_rc["capvdd_w"], capvdd_fingers=_rc["capvdd_fingers"],
            capvdd_rows=2,
            rcmosfet_row_minspace=_rc["rcmosfet_row_minspace"],
            add_corem3pins=True, add_dcdiodes=True,
            # DC diodes: GUESS (IHP port), see NOTES.md
            dcdiode_actwidth=1.26, dcdiode_actspace=0.99, dcdiode_actspace_end=1.38,
            dcdiode_inneractheight=27.78, dcdiode_diodeguard_space=1.32,
            dcdiode_fingers=int(os.environ.get("ICS55IO_DCDIODE_FINGERS", "2")),
            dcdiode_impant_enclosure=0.42,
            dcdiode_indicator=cast(_prm.Marker, _prims["DIODE"]),
        )
        ioframespec = IOFrameSpecification(
            cell_height=cell_height,
            tracksegment_viapitch=2.0, trackconn_viaspace=0.3, trackconn_chspace=0.2,
            # no pad in the cell: a pin at the bottom edge (M2 .. T4M2), the bond pad is a
            # separate cell (Bondpad, extra.py); pad_width only sets the pad fingers here
            # (cell width - 2 x the 3 um pin inset)
            pad_height=None, padpin_height=3.0,
            pad_width=74.0, pad_viapitch=None, pad_viacorner_distance=23.0,
            pad_viametal_enclosure=3.0, pad_y=55.32,
            # segments of the supply tracks: the metals M1-M5 are at most 12 um wide
            # (MET1_W_1, M2_W_1b ... M5_W_1b); T4M2 at most 20 um (T4M2_W_1)
            tracksegment_maxpitch=11.5,
            # >= 0.5 (MET1_S_3 .. M5_S_3, T4M2_S_2); 2.5 um keeps the track metal density below
            # 80 % (Mn_D_1_max). T4M2 3 um: the largest space also sets
            # the inset of the pad pin (frame._padpin_shape), which keeps the T4M2 pad fingers
            # of IOPadIOVdd off the iovss T4M2 edge connections
            tracksegment_space={None: 2.5, cast(_prm.MetalWire, _prims["T4M2"]): 3.0},
            # M1 on the taps <= 12 um; strips and gaps: see _acttap above
            acttracksegment_maxpitch=_acttap[0], acttracksegment_space=_acttap[1],
            track_specs=(
                TrackSpecification(name="iovss", bottom=6.0, width=55.0),
                # ESD arrays (esd.py): the 30 um NMOS fingers plus the n diode above them need
                # the iovdd track (and the P clamp placed at its bottom) 4 um higher than the IHP
                # plan (65 / 125); ICS55IO_ESD=0 keeps the former positions
                TrackSpecification(name="iovdd", bottom=_trk_y + 65.0, width=55.0),
                TrackSpecification(name="secondiovss", bottom=_trk_y + 125.0, width=10.0),
                # two segments only (c4m-flexio duotrack; the tab of the second metal into the
                # other segment stays below the 12 um limit), centred on the vss / vdd tap rows of the core cells (y 157 / 167): the
                # trackconn via stacks of a tap must land in the segment of its own net
                TrackSpecification(name="vddvss", bottom=150.5, width=23.0),
            ),
        )
        # patch 0003: implant over the whole clamp, field poly enclosed by NP_EN_3 / PP_EN_3
        iospec.clampimplant_poly_enclosure = R("imp_po_enc")
        # patch 0004: join the segments of a track at both cell edges (2 um wide straps)
        iospec.trackbridge_width = 2.0
        # patch 0005: plates drawn by c4m-flexio are kept below the M1-M5 width limit
        iospec.metal_maxwidth = 10.0
        # patch 0007: M1 strips on the cell edges of the n-well tap track
        iospec.edge_m1_width = 0.5
        # patch 0009: extra space before the input column of the level up shifters
        iospec.levelup_icol_extra = 0.3
        # patch 0011: extra margin in the pmos guard ring of the RC clamp inverter
        iospec.rcinv_pguard_extra = 0.5
        # patch 0012: IOPadIOVss pad fingers only up to the first iovss track segment
        iospec.padfinger_segments = 1
        # patch 0013: guard ring contacts >= half the contact space from the ring ends
        iospec.guardring_ct_edge = 0.5*R("ct_s_array")
        # patch 0014: IOVDD powered input stage in LevelDown (input threshold ~IOVDD/2
        # instead of ~VDD/2); ICS55IO_IOSTAGE=0 builds the original c4m-flexio LevelDown
        iospec.leveldown_iostage = os.environ.get("ICS55IO_IOSTAGE", "1") != "0"
        iospec.leveldown_iostage_actspace = R("act_s_tg")
        # first inverter (sets the threshold; the static current at mid input levels scales
        # with it): nmos, pmos width in um, ICS55IO_IOSTAGE_W="nw,pw" for experiments
        _w = os.environ.get("ICS55IO_IOSTAGE_W", "0.6,1.2").split(",")
        iospec.leveldown_iostage_nw, iospec.leveldown_iostage_pw = (float(v) for v in _w)
        # patch 0015: ESD device arrays (ESDIOE, SAB drain ballast, ESD1) for every clamp and
        # driver, sized in esd.py; ICS55IO_ESD=0 builds the former unballasted arrays
        iospec.esd_array = _esd.esd_spec(_prims)
        # patch 0016: power-on control (SYMBI-91). A VDD detector on IOVDD between the two
        # level shifters of every output stage (GateDecode / GateLevelUpInv) forces the
        # driver gates to Hi-Z (ngate 0, pgate IOVDD) while VDD is off; ICS55IO_POC=0 builds
        # the former cells. Detector PMOS: W min, L sets the static IOVDD current with VDD on
        # (~0.7 uA at tt, 1.3 uA worst, per output pad) and the VDD threshold (0.45 .. 0.71 V)
        iospec.poc = os.environ.get("ICS55IO_POC", "1") != "0"
        iospec.poc_det_pl = 20.0
        iospec.poc_inv_nw = 1.0     # vddoff_n inverter NMOS (PMOS: minimum width)
        # M2 bands in level shifter coordinates: vddoff below the o pins, vddoff_n above
        iospec.poc_xband = (0.2, 0.45)
        iospec.poc_yband = (8.85, 9.1)
        # patch 0018: space also at the outer ends of the first / last tap strip (third value
        # of _acttap; 0 = the end strips maxpitch - space / 2 wide, as before)
        ioframespec.acttracksegment_endspace = _acttap[2] if len(_acttap) > 2 else 0.0
        # patch 0018: the n-well over the gaps between the n-tap strips stops 1 um short of the
        # dc diodes beside them (ACT_S_8 NW to p+ pickup 0.15; none with ICS55IO_DENS=0)
        iospec.acttrack_nwell_diode_space = 1.0 if dens_enabled else None
        super().__init__(
            lib=lib, cktfab=cktfab, layoutfab=layoutfab,
            spec=iospec, framespec=ioframespec,
            name_prefix=name_prefix, name_suffix=name_suffix,
        )


_iofab: Optional[IOFactory] = None
_iolib: Optional[_lbry.Library] = None


def __getattr__(name: str) -> Any:
    global _iofab, _iolib
    if name in ("iofab", "iolib"):
        if _iolib is None:
            _iolib = _tch.Library(name="ics55_c4mio")
            _iofab = IOFactory(lib=_iolib, name_prefix="C4MIO_")
        return _iofab if name == "iofab" else _iolib
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
