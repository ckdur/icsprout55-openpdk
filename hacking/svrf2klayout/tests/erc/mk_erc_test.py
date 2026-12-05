#!/usr/bin/env python3
"""ERC test vehicle: one isolated structure per case (PCells of libs.tech/klayout/python, flattened,
pin labels renamed), to settle the semantics of the ERC section of the Calibre LVS runset
(ERC PATHCHK, NET / NOT NET, the erc_* rule checks) by running Calibre and the KLayout deck on the
same layout (run_erc_compare.py).

Usage (asic-all container): mk_erc_test.py out_dir   -> out_dir/erc_test.gds, erc_test.cdl, cases.json

Every case is a flat top cell of its own (own substrate: the cases with a p-tap on a non-ground
net would otherwise give soft-connection conflicts on the common substrate). Besides, the top
cell ERC holds a flat copy of all cases in one row, 30 um apart (common substrate), and ERCH
instantiates the case cells (labels one level down: Calibre TEXT DEPTH PRIMARY ignores them).
Net names are unique per case (VDD<n>, GND<n> ...): Calibre does not join nets by name.
"""

import json
import os
import sys

import klayout.db as db

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
sys.path.insert(0, os.path.join(REPO, 'icsprout55', 'libs.tech', 'klayout', 'python'))
import ics55_pycell_lib as I  # noqa: E402

L = {'DNW': (7, 1), 'NW': (9, 1), 'SUBCKTLVS': (313, 12), 'RDL': (123, 1), 'MET1': (81, 1),
     'MET2': (82, 1), 'VIA1': (91, 1), 'ACT': (2, 1), 'PP': (53, 1), 'NP': (52, 1), 'CT': (72, 1)}


def C(name, dev=None, labels=None, p=None, shapes=(), insts=(), texts=()):
    """case: one PCell (dev, p, labels) at the origin and / or more instances
    insts = [(dev, p, (rot90, dx, dy) um, labels)], manual boxes shapes = [(layer, x1, y1, x2, y2)]
    and texts = [(text, layer, x, y)] (um). labels: {pin: net | None (removed) | [nets]}."""
    il = [(dev, p or {}, (0, 0, 0), labels or {})] if dev else []
    return {'name': name, 'insts': il + list(insts), 'shapes': list(shapes), 'texts': list(texts)}


NMOS, PMOS = 'nm1p2_svt_lp', 'pm1p2_svt_lp'
# two resistors in series: R1 MINUS (bottom) - R1 PLUS (top) = R2 MINUS (top, R2 turned) - R2 PLUS (bottom)
R2_TURNED = ('re_npo_2t', {}, (2, 4.0, 5.0))
R_JOINT = [('MET1', 0.015, 4.96, 3.985, 5.13)]

CASES = [
    C('c01_nmos_ok', NMOS, {'B': 'VSS1', 'S': 'GND1', 'D': 'OUT1', 'G': 'IN1'}),
    C('c02_mn2pg', NMOS, {'B': 'VSS2', 'S': 'GND2', 'D': 'VDD2', 'G': 'IN2'}),
    C('c03_mn2pghvt', 'nm1p2_hvt_lp', {'B': 'VSS3', 'S': 'GND3', 'D': 'VDD3', 'G': 'IN3'}),
    C('c04_mp2pg', PMOS, {'B': 'VDD4', 'S': 'VDDA4', 'D': 'GND4', 'G': 'IN4'}),
    C('c05_mp2pghvt', 'pm1p2_hvt_lp', {'B': 'VDD5', 'S': 'POWER5', 'D': 'VSS5', 'G': 'IN5'}),
    C('c06_ptap_pwr', NMOS, {'B': 'VDD6', 'S': 'GND6', 'D': 'X6', 'G': 'Y6'}),
    C('c07_ntap_gnd', PMOS, {'B': 'GND7', 'S': 'VDD7', 'D': 'Z7', 'G': 'IN7'}),
    C('c08_unlabeled', NMOS, {'B': None, 'S': None, 'D': None, 'G': None}),
    C('c09_ntap_sig', PMOS, {'B': 'NW9', 'S': 'VDD9', 'D': 'OUT9', 'G': 'IN9'}),
    C('c10_nw_float', PMOS, {'S': 'VDD10', 'D': 'OUT10', 'G': 'IN10'}, {'guard': 0}),
    C('c11_res', 're_npo_2t', {'PLUS': 'VDD11', 'MINUS': None}),
    C('c12_dio', 'dio_1p2_np_pw_lp', {'PLUS': 'VSS12', 'MINUS': None}),
    C('c13_mom', 'mom_2t', {'PLUS': 'VDD13', 'MINUS': None}),
    C('c14_gate_float', NMOS, {'B': 'VSS14', 'S': 'GND14', 'D': 'OUT14', 'G': None}),
    C('c15_lower', NMOS, {'B': 'vss15', 'S': 'gnd15', 'D': 'vdd15', 'G': 'in15'}),
    C('c16_twonames', NMOS, {'B': ['AAA16', 'VSS16'], 'S': 'GND16', 'D': 'OUT16', 'G': 'IN16'}),
    C('c17_sd_open', NMOS, {'B': 'VSS17', 'S': None, 'D': None, 'G': 'IN17'}),
    C('c18_io_hvn', 'nm2p5_lp', {'B': 'VSS18', 'S': 'GND18', 'D': 'VDDH18', 'G': 'IN18'}),
    C('c19_core_hv', NMOS, {'B': 'VSS19', 'S': 'OUT19', 'D': 'VDDH19', 'G': 'IN19'}),
    C('c20_io_pgnd', 'pm2p5_lp', {'B': 'VDD20', 'S': 'GND20', 'D': 'OUT20', 'G': 'IN20'}),
    C('c21_dnw', shapes=[('DNW', 0, 0, 10, 10)]),
    C('c22_dnw_sub', shapes=[('DNW', 0, 0, 10, 10), ('SUBCKTLVS', 5, 5, 15, 15)]),
    C('c23_ipwell', shapes=[('DNW', 0, 0, 20, 20), ('NW', 2, 2, 18, 5), ('NW', 2, 15, 18, 18),
                            ('NW', 2, 5, 5, 15), ('NW', 15, 5, 18, 15)]),
    C('c24_padmw', shapes=[('RDL', 0, 0, 40, 40), ('MET1', 10, 10, 11, 30), ('MET1', 20, 10, 23, 30)]),
    C('c25_res_gnd', 're_npo_2t', {'PLUS': 'VSS25', 'MINUS': 'MID25'}),
    C('c26_pwr_only', PMOS, {'B': 'VDD26', 'S': 'VDD26S', 'D': None, 'G': 'IN26'}),
    C('c27_ntap_unl', PMOS, {'B': None, 'S': 'VDD27', 'D': 'OUT27', 'G': 'IN27'}),
    C('c28_mixed', NMOS, {'B': 'VSS28', 'S': 'Vdd28', 'D': 'xVSSx28', 'G': 'POWER'}),
    # path through a labeled net: VDD29 -R- L29 -R- (unlabeled)
    C('c29_res_chain_lab', 're_npo_2t', {'MINUS': 'VDD29', 'PLUS': 'L29'}, shapes=R_JOINT,
      insts=[R2_TURNED + ({'MINUS': None, 'PLUS': None},)]),
    C('c30_res_chain', 're_npo_2t', {'MINUS': 'VDD30', 'PLUS': None}, shapes=R_JOINT,
      insts=[R2_TURNED + ({'MINUS': None, 'PLUS': None},)]),
    # net names with several labels
    C('c31_vdd_vss', NMOS, {'B': ['VDD31', 'VSS31'], 'S': 'GND31', 'D': 'OUT31', 'G': 'IN31'}),
    C('c32_bbb_zzz', NMOS, {'B': ['ZZZ32', 'BBB32'], 'S': 'GND32', 'D': 'OUT32', 'G': 'IN32'}),
    C('c33_vss_aaa', NMOS, {'B': ['VSS33', 'AAA33'], 'S': 'GND33', 'D': 'OUT33', 'G': 'IN33'}),
    # floating metal (no device): NOFLOAT
    C('c34_float_m1', shapes=[('MET1', 0, 0, 2, 0.2)]),
    C('c35_float_m1_lab', shapes=[('MET1', 0, 0, 2, 0.2)], texts=[('FL35', 'MET1', 1, 0.1)]),
    # unlabeled S/D on a ground path only
    C('c36_gnd_only', NMOS, {'B': 'VSS36', 'S': 'GND36', 'D': None, 'G': 'IN36'}),
    C('c37_gnd_vdd_gate', NMOS, {'B': 'VSS37', 'S': 'GND37', 'D': 'OUT37', 'G': 'VDD37'}),
    # path through a supply net: VSS38 -R- VDD38 -R- (unlabeled)
    C('c38_res_chain_sup', 're_npo_2t', {'MINUS': 'VSS38', 'PLUS': 'VDD38'}, shapes=R_JOINT,
      insts=[R2_TURNED + ({'MINUS': None, 'PLUS': None},)]),
    # which devices conduct: BJT, 3-terminal resistor (SUB pin), diffusion resistor
    C('c39_pnp', 'vpnp1p2_2x_lp', {'E': 'VDD39', 'B': None, 'C': None}),
    C('c40_npn', 'vnpn1p2_2x_lp', {'E': 'GND40', 'B': None, 'C': None}),
    C('c41_res3_sub', 're_npo_3t', {'SUB': 'VDD41', 'PLUS': None, 'MINUS': None}),
    C('c42_res3', 're_npo_3t', {'SUB': 'VSS42', 'PLUS': 'VDD42', 'MINUS': None}),
    C('c43_dres', 're_ndif_2t', {'PLUS': 'VDD43', 'MINUS': None}),
]


def make_case(ly, c):
    cell = ly.create_cell(c['name'])
    for dev, p, (rot, dx, dy), labels in c['insts']:
        sub = ly.create_cell(c['name'] + '_tmp')
        pc = ly.create_cell(dev, I.LIBNAME, dict(p, doports=1))
        sub.insert(db.CellInstArray(pc.cell_index(), db.Trans()))
        sub.flatten(True)
        for li in ly.layer_indexes():
            for s in list(sub.shapes(li).each()):
                if not s.is_text() or s.text.string not in labels:
                    continue
                v = labels[s.text.string]
                if v is None:
                    sub.shapes(li).erase(s)
                    continue
                vs = v if isinstance(v, list) else [v]
                t = s.text
                s.text = db.Text(vs[0], t.trans)
                for k, extra in enumerate(vs[1:]):
                    sub.shapes(li).insert(db.Text(extra, db.Trans(t.x + 40 * (k + 1), t.y)))
        cell.insert(db.CellInstArray(sub.cell_index(), db.Trans(rot, False, int(dx * 1000), int(dy * 1000))))
        cell.flatten(True)
    for lay, x1, y1, x2, y2 in c['shapes']:
        cell.shapes(ly.layer(*L[lay])).insert(db.Box(int(round(x1 * 1000)), int(round(y1 * 1000)),
                                                     int(round(x2 * 1000)), int(round(y2 * 1000))))
    for t, lay, x, y in c['texts']:
        cell.shapes(ly.layer(*L[lay])).insert(db.Text(t, db.Trans(int(x * 1000), int(y * 1000))))
    return cell


def draw(out):
    I.register()
    ly = db.Layout()
    ly.dbu = 0.001
    ly.technology_name = I.TECHNOLOGY
    cells = [make_case(ly, c) for c in CASES]
    flat = ly.create_cell('ERC')
    hier = ly.create_cell('ERCH')
    x = 0
    cases = []
    for cell in cells:
        b = cell.bbox()
        tr = db.Trans(x - b.left, -b.bottom)
        hier.insert(db.CellInstArray(cell.cell_index(), tr))
        bb = b.transformed(tr)
        cases.append({'name': cell.name, 'bbox': [bb.left, bb.bottom, bb.right, bb.top]})
        x += b.width() + 30000
    # flat copy of ERCH (the case cells stay top cells of their own)
    tmp = ly.create_cell('ERC_tmp')
    tmp.insert(db.CellInstArray(hier.cell_index(), db.Trans()))
    tmp.flatten(-1, False)
    flat.copy_shapes(tmp)
    tmp.delete()
    os.makedirs(out, exist_ok=True)
    ly.write(os.path.join(out, 'erc_test.gds'))
    with open(os.path.join(out, 'erc_test.cdl'), 'w') as f:
        for n in ['ERC', 'ERCH'] + [c['name'] for c in cases]:
            f.write('.SUBCKT %s\n.ENDS\n' % n)
    with open(os.path.join(out, 'cases.json'), 'w') as f:
        json.dump(cases, f, indent=1)
    return cases


if __name__ == '__main__':
    for c in draw(sys.argv[1] if len(sys.argv) > 1 else HERE):
        print(c['name'], c['bbox'])
