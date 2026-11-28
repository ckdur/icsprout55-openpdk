"""SPICE / CDL names of the ICS55 devices as the vendor CDL and our LVS deck use them."""
from pdkmaster.io.spice import SpicePrimsParamSpec, SpiceNetlistFactory

from .tech import tech as _tech
from . import option as _opt

__all__ = ["prims_spiceparams", "netlistfab"]

_prims = _tech.primitives
prims_spiceparams = SpicePrimsParamSpec()
for dev_name, params in (
    # LVS deck: rpposab_2T = resPOLY AND PP AND SAB; DEVICE re_ppo_sab_2t, rsh_rpposab 725.7
    ("rppo_sab", dict(model="re_ppo_sab_2t", is_subcircuit=True, sheetres=725.7,
                      subcircuit_paramalias={"width": "W", "length": "L"})),
    ("ndio", dict(model="dio_1p2_np_pw_lp", is_subcircuit=False)),
    ("pdio", dict(model="dio_1p2_pp_nw_lp", is_subcircuit=False)),
    ("nm1p2", dict(model="nm1p2_svt_lp", is_subcircuit=False)),
    ("pm1p2", dict(model="pm1p2_svt_lp", is_subcircuit=False)),
    ("nm3p3", dict(model=_opt.NMOS_IO, is_subcircuit=False)),
    ("pm3p3", dict(model=_opt.PMOS_IO, is_subcircuit=False)),
):
    prims_spiceparams.add_device_params(prim=_prims[dev_name], **params)  # type: ignore
netlistfab = SpiceNetlistFactory(params=prims_spiceparams)
