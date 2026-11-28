"""Cells of the ICS55 port that c4m-flexio does not provide (Bondpad, PadRow), the
SUBCKTLVS marker of the IO cells (add_substrate_marker) and the core supply stubs of the supply
pads (add_core_supply_stubs).

PadRow: debug switches (environment, passed by run.sh): PADROW=cell,cell,... (other cells),
PADROW_NOCORNER=1, PADROW_NOBP=1 (no bond pads).

Bondpad: CB (121/1) opening on T4M2 (CB_EN_1_EN_2: T4M2 encloses CB by 1.5 um), covered by
ALPAD (122/1, RDL_EN_2: ALPAD must enclose CB; enclosure 1.5 um as the deck's own
ALPA = CB sized by PA_su = 1.5). Wire bond pad without COVER / DEUPAD and without metal under the
opening other than T4M2. Pad size: GUESS (60 x 60 um opening on the 80 um IO pitch; the former
vendor IO has 55 x 55 um, the v2 vendor bond pad PAD_P50 a 42 x 65 um COVER opening).
"""
from typing import cast

from pdkmaster.technology import geometry as _geo, primitive as _prm

from . import tech as _tch
from .rules import R

CELLS = ("Bondpad", "PadRow")
pad_opening = 60.0


def get_cell(fab, name: str):
    lib = fab.lib
    for cell in lib.cells:
        if cell.name == f"C4MIO_{name}":
            return cell
    if name == "Bondpad":
        return _bondpad(lib)
    if name == "PadRow":
        return _padrow(fab)
    raise ValueError(name)


def _bondpad(lib):
    prims = _tch.tech.primitives
    t4m2 = cast(_prm.MetalWire, prims["T4M2"])
    cb = cast(_prm.PadOpening, prims["CB"])
    alpad = cast(_prm.Auxiliary, prims["ALPAD"])

    cell = _tch.Cell(name="C4MIO_Bondpad")
    ckt = cell.new_circuit()
    pad = ckt.new_net(name="pad", external=True)
    layouter = cell.new_circuitlayouter()
    layout = layouter.layout

    w = pad_opening
    enc = R("cb_t4m2_enc")
    cb_r = _geo.Rect.from_size(width=w, height=w)
    m_r = _geo.Rect.from_size(width=w + 2*enc, height=w + 2*enc)
    layouter.add_wire(net=pad, wire=t4m2, pin=t4m2.pin, shape=m_r)
    layout.add_shape(layer=cb, net=pad, shape=cb_r)
    layout.add_shape(layer=alpad, net=None, shape=m_r)
    layout.boundary = m_r
    lib.cells += cell
    return cell


def add_substrate_marker(fab, cell):
    """SUBCKTLVS (313/12) over the iovss part of an IO cell: from the bottom edge up to the
    iovdd n-well tap row at cells_y. LVS only: the p-substrate under the clamps, diodes and
    guard rings becomes its own net (iovss) instead of joining the core vss substrate, which in
    a single cell happens through the 0.1 um bulk margin of the LVS deck around the cell. In a
    closed pad ring the n-well rows separate the two in the same way. No DRC rule reads 313/12.
    """
    marker = cast(_prm.Auxiliary, _tch.tech.primitives["SUBCKTLVS"])
    cells_y = fab.frame.cells_y
    if cell.name.startswith(("C4MIO_IOPad", "C4MIO_Filler")):
        bb = cell.layout.boundary
        shape = _geo.Rect(left=bb.left, bottom=0.0, right=bb.right, top=cells_y)
    elif cell.name == "C4MIO_Corner":
        # corner (-h .. 0, 0 .. h): iovss side towards both chip edges, an L shape
        h = fab.frame.cell_height
        shape = _geo.Polygon.from_floats(points=(
            (-h, 0.0), (0.0, 0.0), (0.0, cells_y), (-h + cells_y, cells_y),
            (-h + cells_y, h), (-h, h), (-h, 0.0),
        ))
    else:
        return
    cell.layout.add_shape(layer=marker, net=None, shape=shape)


def add_core_supply_stubs(fab, cell):
    """Core supply pins at the core side edge of IOPadVdd / IOPadVss, for the core ring
    connection of the LibreLane Chip flow (pdngen add_pdn_ring -connect_to_pads only connects
    pad pins that reach the cell edge facing the core). c4m-flexio ends the vdd / vss ring tracks
    at y 172.25, 7.75 um before the edge; nothing is drawn above them in these two cells. The
    upper track is vdd on MET3 and vss on MET4 / MET5, so the stubs are MET3 (IOPadVdd) and MET4 +
    MET5 (IOPadVss): 4 um wide (under the 10 um wide metal limit, and pdngen makes one strap
    per pin rectangle), 4 um apart, from the track (y 170) to the edge (y 180), as pins."""
    name = cell.name[len("C4MIO_"):]
    spec = {"IOPadVdd": ("vdd", ("MET3",)), "IOPadVss": ("vss", ("MET4", "MET5"))}
    if name not in spec:
        return
    netname, metals = spec[name]
    prims = _tch.tech.primitives
    net = cell.circuit.nets[netname]
    h = fab.frame.cell_height
    for m in metals:
        metal = cast(_prm.MetalWire, prims[m])
        for i in range(9):
            x = 6.0 + 8.0*i
            shape = _geo.Rect(left=x - 2.0, bottom=170.0, right=x + 2.0, top=h)
            cell.layout.add_shape(layer=metal, net=net, shape=shape)
            cell.layout.add_shape(layer=metal.pin, net=net, shape=shape)


# cells of the test pad row, between two corners; every IOPad gets a Bondpad below its pin
PADROW = (
    "IOPadVss", "IOPadVdd", "IOPadIOVss", "IOPadIOVdd", "IOPadIn", "IOPadOut4mA",
    "IOPadTriOut16mA", "IOPadInOut30mA", "IOPadAnalog", "Filler2000",
)


def _padrow(fab):
    """A straight pad row with a corner at both ends (like c4m-flexio's Gallery) and bond pads,
    to check the cells abutted, the bond pad connection, the latch-up rules (they need the pad
    opening CB to find the IO pads) and the antenna deck."""
    lib = fab.lib
    prims = _tch.tech.primitives
    t4m2 = cast(_prm.MetalWire, prims["T4M2"])
    frame = fab.frame
    cell = _tch.Cell(name="C4MIO_PadRow")
    ckt = cell.new_circuit()
    # upper case supply names: the deck finds power pads by text ?VDD? / ?VSS? on the pad
    # metal (DEFINE_PAD_BY_TEXT; KLayout matches the case), all other pads are IO pads for the
    # latch-up rules
    supplies = {n: ckt.new_net(name=n.upper(), external=True) for n in ("vss", "vdd", "iovss", "iovdd")}
    pad_supply = {"IOPadVss": "vss", "IOPadVdd": "vdd", "IOPadIOVss": "iovss",
                  "IOPadIOVdd": "iovdd"}
    bondpad = get_cell(fab, "Bondpad")
    insts = []
    corner = fab.get_cell("Corner")
    import os
    row = tuple(os.environ["PADROW"].split(",")) if os.environ.get("PADROW") else PADROW
    names = ("Corner", *row, "Corner2")
    if os.environ.get("PADROW_NOCORNER"):
        names = row
    for i, name in enumerate(names):
        c = corner if name.startswith("Corner") else fab.get_cell(name)
        inst = ckt.instantiate(c, name=f"i{i}_{name.lower()}")
        insts.append((name, inst))
        for n, net in supplies.items():
            net.childports += inst.ports[n]
        if name.startswith("IOPad") and os.environ.get("PADROW_NOBP"):
            if name not in pad_supply:
                for port in inst.ports:
                    if port.name in ("pad", "p2c", "c2p", "c2p_en", "padres"):
                        ckt.new_net(name=f"{port.name}{i}", external=True, childports=(port,))
        elif name.startswith("IOPad"):
            bp = ckt.instantiate(bondpad, name=f"bp{i}")
            if name in pad_supply:
                supplies[pad_supply[name]].childports += bp.ports["pad"]
            else:
                ckt.new_net(name=f"PAD{i}", external=True, childports=(
                    inst.ports["pad"], bp.ports["pad"]))
                for port in inst.ports:
                    if port.name in ("p2c", "c2p", "c2p_en", "padres"):
                        ckt.new_net(name=f"{port.name}{i}", external=True, childports=(port,))
    layouter = cell.new_circuitlayouter()
    x = 0.0
    pad_y = None
    for i, (name, inst) in enumerate(insts):
        if name == "Corner2":
            l = layouter.place(inst, x=x, y=0.0, rotation=_geo.Rotation.MY)
        else:
            l = layouter.place(inst, x=x, y=0.0)
        bnd = l.boundary
        if name.startswith("IOPad") and not os.environ.get("PADROW_NOBP"):
            bp_inst = next(ii for ii in ckt.instances if ii.name == f"bp{i}")
            bp_lay = layouter.inst_layout(inst=bp_inst)
            bb = bp_lay.boundary
            # T4M2 of the bond pad overlaps the pad pin (y 0 .. padpin_height) of the cell
            y = frame.padpin_height/2 - bb.top
            l_bp = layouter.place(bp_lay, x=(bnd.left + bnd.right)/2, y=y)
            # label the bond pad with its net (T4M2 pin)
            net = (supplies[pad_supply[name]] if name in pad_supply
                   else next(n for n in ckt.nets if n.name == f"PAD{i}"))
            layouter.add_wire(net=net, wire=t4m2, pin=t4m2.pin, shape=l_bp.bounds(mask=t4m2.mask))
        x = bnd.right
    layout = layouter.layout
    layout.boundary = layout.bounds()
    lib.cells += cell
    return cell
