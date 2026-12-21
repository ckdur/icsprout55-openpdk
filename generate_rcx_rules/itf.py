"""Minimal StarRC ITF reader for the ICsprout 55LLULP stacks.

Turns the top-down DIELECTRIC / CONDUCTOR / VIA list of an ITF into a bottom-up
planar cross-section:

* dielectrics stack from the substrate (z = 0) upwards, each starting on top of the
  previous one; ``MEASURED_FROM = <diel>`` makes the dielectric end ``THICKNESS``
  above the top of ``<diel>`` (ILD1b1 above GOX), ``MEASURED_FROM = TOP_OF_CHIP``
  on a conformal dielectric is taken as its planar (field) thickness;
* a conductor sits on the top of the dielectric listed right below it and is
  embedded in the dielectrics listed above it.

Every conductor keeps its lateral ``CAPACITIVE_ONLY_ETCH`` (``etch``, um per side of
the physical line; positive = narrower line, wider space).  It applies to the
capacitance geometry only: the field solutions use width - 2 * etch and
spacing + 2 * etch, resistance stays per drawn square.

Conformal coatings (TW_T / SW_T) are not modelled: they only appear around poly,
which is not an OpenRCX layer, and around RDL (passivation), where the planar field
thickness is used instead.
"""

import re
from dataclasses import dataclass, field


@dataclass
class Dielectric:
    name: str
    zb: float
    zt: float
    er: float


@dataclass
class Conductor:
    name: str
    zb: float
    t: float
    wmin: float
    smin: float
    rpsq: float
    crt1: float = 0.0
    crt2: float = 0.0
    layer_type: str = ""
    etch: float = 0.0  # CAPACITIVE_ONLY_ETCH per side (um, physical); capacitance only

    @property
    def zt(self):
        return self.zb + self.t


@dataclass
class Via:
    name: str
    frm: str
    to: str
    rpv: float
    area: float = 0.0


@dataclass
class Stack:
    technology: str
    temperature: float
    half_node: float
    dielectrics: list = field(default_factory=list)
    conductors: dict = field(default_factory=dict)
    vias: dict = field(default_factory=dict)

    @property
    def top(self):
        return self.dielectrics[-1].zt

    def er_at(self, z):
        """Relative permittivity at height z (air above the stack)."""
        for d in self.dielectrics:
            if d.zb <= z < d.zt:
                return d.er
        return 1.0


_ITEM = re.compile(r"\b(DIELECTRIC|CONDUCTOR|VIA)\s+(\S+)\s*\{([^}]*)\}", re.S)
_KV = re.compile(r"([A-Z_0-9]+)\s*=\s*([^\s]+)")


def _num(v):
    return float(v)


# names of the upstream .tech layers / vias -> the ITF ones used by the generators
_TECH_NAMES = {"MET1": "M1", "MET2": "M2", "MET3": "M3", "MET4": "M4", "MET5": "M5", "T4M2": "TM",
               "VIA1": "V1", "VIA2": "V2", "VIA3": "V3", "VIA4": "V4", "T4V2": "TV"}
_TECH_BLOCK = re.compile(r"^(dielectric|metal|via)\s+(\S+)\s*\{(.*?)^\}", re.M | re.S)


def read_tech(path):
    """The corner technology files of upstream icsprout55-pdk (techfile/tech/ICsprout55_<corner>.tech):
    the same cross-section as the ITF without the front end conductors and contacts. Every block
    names the one below it (``above``); a metal sits on that one and does not raise the stack."""
    text = open(path, encoding="latin-1").read().replace("\r", "")
    name = re.search(r"^#\s*technology\s*:\s*(\S+)", text, re.M)
    scale = re.search(r"^HALF_NODE_SCALE_FACTOR\s+(\S+)", text, re.M)
    blocks = [(k, n, dict(l.split(None, 1) for l in b.split("\n") if len(l.split()) > 1))
              for k, n, b in _TECH_BLOCK.findall(text)]
    layered = {n: (k, p) for k, n, p in blocks if k != "via"}
    temps = {float(p["Tnom"]) for k, p in layered.values() if k == "metal"}
    if len(temps) != 1:
        raise ValueError("metals with different Tnom: %s" % temps)
    st = Stack(technology=name.group(1) if name else "?", temperature=temps.pop(),
               half_node=float(scale.group(1)) if scale else 1.0)

    def base(n):
        """Height of the bottom of block n."""
        below = layered[n][1].get("above")
        if below is None:
            return 0.0
        k, p = layered[below]
        return base(below) + (float(p["thickness"]) if k == "dielectric" else 0.0)

    for n, (kind, p) in sorted(layered.items(), key=lambda it: base(it[0])):
        z = round(base(n), 6)
        if kind == "metal":
            m = _TECH_NAMES.get(n, n)
            st.conductors[m] = Conductor(
                name=m, zb=z, t=float(p["THICKNESS"]), wmin=float(p.get("MINWIDTH", 0)),
                smin=float(p.get("MINSPACE", 0)), rpsq=float(p.get("Resistance", 0)),
                crt1=float(p.get("Coeff_RT1", 0)), crt2=float(p.get("Coeff_RT2", 0)),
                etch=float(p.get("CAPACITIVE_ONLY_ETCH", 0)))
        elif float(p["thickness"]) > 0:
            st.dielectrics.append(Dielectric(n, z, round(z + float(p["thickness"]), 6), float(p["constant"])))
    for kind, n, p in blocks:
        if kind == "via":
            v = _TECH_NAMES.get(n, n)
            lo, up = (_TECH_NAMES.get(p[k], p[k]) for k in ("LowerLayer", "UpperLayer"))
            st.vias[v] = Via(v, lo, up, float(p["Resistance"]), float(p.get("Area", 0)))
    return st


def read_itf(path):
    if str(path).endswith(".tech"):
        return read_tech(path)
    text = open(path, encoding="latin-1").read().replace("\r", "")
    text = re.sub(r"\$.*", "", text)  # ITF comments
    head = dict(_KV.findall(text.split("DIELECTRIC", 1)[0]))
    st = Stack(
        technology=head.get("TECHNOLOGY", "?"),
        temperature=float(head.get("GLOBAL_TEMPERATURE", 25)),
        half_node=float(head.get("HALF_NODE_SCALE_FACTOR", 1.0)),
    )
    items = [(k, n, dict(_KV.findall(b))) for k, n, b in _ITEM.findall(text)]

    layered = [it for it in items if it[0] != "VIA"]
    z = 0.0
    tops = {}
    pending = []  # conductors placed on the current z
    for kind, name, p in reversed(layered):
        if kind == "CONDUCTOR":
            c = Conductor(
                name=name,
                zb=z,
                t=_num(p["THICKNESS"]),
                wmin=_num(p.get("WMIN", 0)),
                smin=_num(p.get("SMIN", 0)),
                rpsq=_num(p.get("RPSQ", 0)),
                crt1=_num(p.get("CRT1", 0)),
                crt2=_num(p.get("CRT2", 0)),
                layer_type=p.get("LAYER_TYPE", ""),
                etch=_num(p.get("CAPACITIVE_ONLY_ETCH", 0)),
            )
            st.conductors[name] = c
            continue
        t = _num(p["THICKNESS"])
        mf = p.get("MEASURED_FROM")
        if mf and mf != "TOP_OF_CHIP":
            zt = tops[mf] + t
        else:
            zt = z + t
        if zt <= z:  # zero-thickness side wall spacers
            tops[name] = z
            continue
        st.dielectrics.append(Dielectric(name, z, zt, _num(p["ER"])))
        tops[name] = zt
        z = zt

    for kind, name, p in items:
        if kind == "VIA":
            st.vias[name] = Via(name, p["FROM"], p["TO"], _num(p["RPV"]), _num(p.get("AREA", 0)))
    return st


if __name__ == "__main__":
    import sys

    s = read_itf(sys.argv[1])
    print(s.technology, "T =", s.temperature, "half node =", s.half_node)
    for d in s.dielectrics:
        print(f"  D {d.name:8s} {d.zb:7.4f} .. {d.zt:7.4f}  er {d.er}")
    for c in s.conductors.values():
        print(f"  C {c.name:8s} {c.zb:7.4f} .. {c.zt:7.4f}  wmin {c.wmin} smin {c.smin} rpsq {c.rpsq} etch {c.etch}")
    for v in s.vias.values():
        print(f"  V {v.name:8s} {v.frm}->{v.to} rpv {v.rpv}")
