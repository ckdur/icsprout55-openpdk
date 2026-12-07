"""ESD MOS array of the ICS55 IO cells (patch 0015 draws it, this module sets its parameters).

Every clamp / driver transistor array of c4m-flexio (`_helpers.clamp`) becomes an "ESD device" of
the ICS55 DRC deck: drawn under ESDIOE (232;12), with a salicide block (SAB, 71;1) ring over each
drain that leaves a silicided contact window (the drain ballast), the ESD implant ESD1 (55;1) in
the NMOS drains and the source contacts away from the gate and the active ends. The rule values are
the ESDN_* / ESDP_* / ESD_* rules of the Calibre deck (ICsprout_CalDRC_expanded.svrf; rules.py
carries the ones checked by check_rules.py); where we draw more than the rule, the margin is
noted. Nothing here is a qualification: no TLP data of these devices exist (ESD_ESTIMATES.md).

Switch: environment ICS55IO_ESD=0 builds the former unballasted c4m-flexio arrays (IHP sizes, no
ESDIOE); default 1. The parameters below are the only place where the array is sized.

Device types do not change (nmod3p3_lp / pmod3p3_lp); SAB, ESD1 and ESDIOE do not change the LVS
extraction (ESDIOE only removes gates from the 1.2 V SVT recognition).
"""
import os
from dataclasses import dataclass, field
from typing import Optional

from .rules import R

__all__ = ["EsdArraySpec", "esd_enabled", "esd_spec"]


def esd_enabled() -> bool:
    return os.environ.get("ICS55IO_ESD", "1") != "0"


@dataclass
class EsdArraySpec:
    # layers (PDKMaster primitives, set by io.py)
    sab: object = None
    esd_implant: object = None   # ESD1 (55;1), NMOS drains only (DRM device table)
    esdioe: object = None        # ESDIOE (232;12)
    # unit finger width (ESDN_12 / ESDP_9: 30 .. 40 um)
    w_n: float = 30.0            # pad NMOS
    w_p: float = 31.0            # pad PMOS: 10 x 31 = 310 um > 300 (ESDP_10_R, margin to the limit)
    w_rail: float = 38.0         # rail clamp NMOS: one row in the iovss region (28 x 38 = 1064 um)
    # finger counts (even: source diffusion at both array ends, DRM ESD guide 4.5)
    nfingers_pad: int = 6        # 6 x 30 = 180 um >= 150 (ESDN_13_R)
    pfingers_pad: int = 10       # 10 x 31 = 310 um >= 300 (ESDP_10_R)
    nfingers_rail: int = 28      # 28 x 38 = 1064 um (vendor v1 rail clamp: 1000 um per supply cell)
    # drive fingers per c4m-flexio drive value (spec.clampdrive: 4mA 2, 16mA 8, 30mA 15):
    # (NMOS, PMOS) fingers driven by the pre-driver, the others are gate-off (gate to the source
    # rail through roff). Before: NMOS 8.8 / 35 / 66 um, PMOS 26.6 / 106 / 200 um.
    drive: dict = field(default_factory=lambda: {2: (1, 1), 8: (3, 4), 15: (5, 7)})
    # IOPadIn: the same pad arrays as the output pads, all fingers gate-off (patch 0017; the
    # input pad had the pad diodes only). ICS55IO_ESD_SET="in_arrays=0" drops them again
    in_arrays: int = 1
    # gate tie-off resistor of the off fingers (P+ poly with SAB, re_ppo_sab_2t 725.7 ohm/sq):
    # width; the length is set by the finger height (~29 um): ~2 kohm (DRM ESD guide 4.4)
    roff_w: float = 9.5          # SAB 9.9 um wide: SAB_EX_4_R applies to SAB > 10 um
    # drain: gate .. silicided window (SAB ballast) >= 1.29 (ESDN_5); vendor v1 1.30
    ballast: float = 1.30
    # SAB over the gate on the drain side: >= 0.05 (ESDN_4) and exactly 0.06 for the SAB_S_4 waiver
    sab_gate_ovl: float = 0.06
    # drain CT inside the window >= 0.21 (ESDN_6, SAB_S_6)
    win_ct_enc: float = R("sab_ct_s")
    # window inside the drain active ends >= 1 (ESDN_8)
    win_aa_enc: float = 1.0
    # SAB past the drain active ends >= 0.21 (ESDN_7, SAB_EX_2)
    sab_aa_ext: float = R("sab_aa_enc")
    # ESD1 to gate >= 0.4 (ESDN_9), inside the drain active >= 0.4 (ESDN_10); 0.05 margin
    esd1_gate_s: float = 0.45
    esd1_aa_enc: float = 0.45
    # source CT to gate and to the source active edge >= 0.15 (ESDN_2, ESDN_1); 0.05 margin
    src_ct_s: float = 0.20
    # gate CT (poly at the finger ends) to active: SAB ext 0.21 + SAB_S_6 0.21 + margin
    gate_ct_s: float = 0.45
    # gate poly end to the inner guard ring active (the NP / PP border lies between them)
    ring_poly_s: float = 0.6
    # ESDIOE enclosure of the array (active, poly, SAB)
    esdioe_enc: float = 0.5

    def clamp_params(self, *, type_: str, n_trans: int, n_drive: int, kind: str):
        """(n_trans, n_drive, rows, w) of an array; kind is "pad" or "rail"."""
        if kind == "rail":
            assert type_ == "n"
            return self.nfingers_rail, self.nfingers_rail, 1, self.w_rail
        total = self.nfingers_pad if type_ == "n" else self.pfingers_pad
        if n_drive == 0:
            drv = 0
        else:
            nd, pd = self.drive[n_drive]
            drv = nd if type_ == "n" else pd
        return total, drv, 1, (self.w_n if type_ == "n" else self.w_p)


def esd_spec(prims) -> Optional[EsdArraySpec]:
    """The array parameters; ICS55IO_ESD_SET="name=value,..." overrides float / int fields
    (experiments and the negative controls of the ESD rules, never for the library)."""
    if not esd_enabled():
        return None
    spec = EsdArraySpec(sab=prims["SAB"], esd_implant=prims["ESD1"], esdioe=prims["ESDIOE"])
    for item in filter(None, os.environ.get("ICS55IO_ESD_SET", "").split(",")):
        name, value = item.split("=")
        old = getattr(spec, name)
        setattr(spec, name, type(old)(float(value)) if not isinstance(old, int) else int(value))
    if os.environ.get("ICS55IO_ESD_NOIMPLANT"):
        spec.esd_implant = None
    return spec
