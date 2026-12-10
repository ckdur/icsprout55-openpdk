#!/usr/bin/env python3
"""
Generate the ICS55 technology of kpex (KLayout-PEX, klayout-pex 0.11) from the StarRC ITF and the
Calibre xRC / LVS setup of the vendor kit.

Writes into icsprout55/libs.tech/kpex (see the README there):

    ics55_tech.pb.json              the whole technology of the default corner (typ)
    tech/ics55/catalog.pb.json      technology catalog: the corners (kpex --corner)
    tech/ics55/shared.pb.json       layers, LVS layer names, device models, substrate
    tech/ics55/{resistance,capacitance,process_stack}/<corner>.pb.json

Sources:
  * the ITF (default hacking/decrypted_output/kItf<corner>.txt, the same data as the vendor
    StarRC/ITF/ICsprout_55LLULP_StarRC_1P6M_5Ic_V1p1_<corner>.itf), read by generate_rcx_rules/itf.py;
  * the conductor / via mapping of the Calibre xRC rule file (XRC/rulefile/<corner>/rules.S,
    "PEX MAP <itf conductor> <lvs layers>"), restated in LVS_MAP below with the layer names of the
    generated KLayout LVS deck (icsprout55/libs.tech/klayout/tech/ics55.lvs, which keeps the Calibre
    layer names; ics55_kpex.lvs names them in upper case in the LVS database);
  * the 2.5D coefficients (area, fringe, sidewall) are fitted to FasterCap 2D solutions of the ITF
    cross-section (generate_rcx_rules/patterns.py), kept in hacking/kpex/solutions/<corner>.csv
    (`--solve` computes the missing ones, FASTERCAP=<binary>).

Half node: the ITF (HALF_NODE_SCALE_FACTOR 0.9) and the xRC deck (PEX MAGNIFY 0.9) shrink the drawn
layout by 0.9. kpex has no such option, so
  * the process stack (for the field solver engines) is the ITF cross-section scaled by 1/0.9 in z
    with every permittivity times 0.9: a uniform 1/0.9 scaling of the shrunk geometry is the drawn
    layout with that stack, and the capacitance of a structure scales with its size (C/0.9) and its
    permittivity (x 0.9), so the field solver returns the capacitance of the shrunk layout;
  * the 2.5D coefficients are per drawn um / um^2 (fitted at shrunk dimensions);
  * sheet resistance is per square and via resistance per cut: no change.

Etch: the ITF CAPACITIVE_ONLY_ETCH of a line (0 in TYP, +-0.0081 .. 0.036 um per side in the other
corners) narrows it for the capacitance only; the FasterCap solutions behind the 2.5D coefficients
apply it (generate_rcx_rules/patterns.py: width - 2 * etch, spacing + 2 * etch). The process stack
for kpex's own field solver engines cannot express it (kpex has no etch / bias), they see the drawn
widths. Solutions made before the etch (until 2026-12-11) are not valid for the non-TYP corners.

Usage:  python3 hacking/kpex/gen_kpex_tech.py [--solve] [--corners typ,rcworst,rcbest,cworst,cbest]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'generate_rcx_rules'))
import itf  # noqa: E402

OUT = os.path.join(ROOT, 'icsprout55', 'libs.tech', 'kpex')
SOLUTIONS = os.environ.get('KPEX_SOLUTIONS', os.path.join(HERE, 'solutions'))
TECH = 'ics55'
SHRINK = 0.9

# corner id -> (ITF file name in hacking/decrypted_output, vendor ITF corner, temperature for R)
CORNERS = {
    'typ': ('kItfTyp.txt', 'TYP', 25.0),
    'rcworst': ('kItfRcworst.txt', 'RCworst', 125.0),
    'rcbest': ('kItfRcbest.txt', 'RCbest', -40.0),
    'cworst': ('kItfCworst.txt', 'Cworst', 25.0),
    'cbest': ('kItfCbest.txt', 'Cbest', 25.0),
}
VENDOR_ITF = os.path.join(os.path.dirname(ROOT), 'pdk', 'ICsprout_55LLULP1225_1P6M_5Ic_1T4Mc_RDL1_v1p11',
                          'StarRC', 'ITF', 'ICsprout_55LLULP_StarRC_1P6M_5Ic_V1p1_%s.itf')

# ---------------------------------------------------------------------------------------------
# Layers
# ---------------------------------------------------------------------------------------------

# drawn layers (canonical names, they key the parasitic tables): purpose, name, drw, label, description
DRAWN = [
    ('PURPOSE_DNWELL', 'dnw', (7, 1), None, 'DNW deep n-well'),
    ('PURPOSE_NWELL', 'nwell', (9, 1), None, 'NW n-well'),
    ('PURPOSE_PWELL', 'pwell', (9, 100), None, 'p-well / substrate (no drawn layer: bulk outside NW, LVS pWell)'),
    ('PURPOSE_DIFF', 'active', (2, 1), None, 'ACT active area'),
    ('PURPOSE_N_IMPLANT', 'nplus', (52, 1), None, 'NP n+ implant'),
    ('PURPOSE_P_IMPLANT', 'pplus', (53, 1), None, 'PP p+ implant'),
    ('PURPOSE_METAL', 'poly', (41, 1), (41, 6), 'POLY'),
    ('PURPOSE_CONTACT', 'contact', (72, 1), None, 'CT contact'),
    ('PURPOSE_METAL', 'met1', (81, 1), (81, 6), 'MET1'),
    ('PURPOSE_VIA', 'via1', (91, 1), None, 'VIA1'),
    ('PURPOSE_METAL', 'met2', (82, 1), (82, 6), 'MET2'),
    ('PURPOSE_VIA', 'via2', (92, 1), None, 'VIA2'),
    ('PURPOSE_METAL', 'met3', (83, 1), (83, 6), 'MET3'),
    ('PURPOSE_VIA', 'via3', (93, 1), None, 'VIA3'),
    ('PURPOSE_METAL', 'met4', (84, 1), (84, 6), 'MET4'),
    ('PURPOSE_VIA', 'via4', (94, 1), None, 'VIA4'),
    ('PURPOSE_METAL', 'met5', (85, 1), (85, 6), 'MET5'),
    ('PURPOSE_VIA', 't4v2', (113, 1), None, 'T4V2 top via (ITF TV)'),
    ('PURPOSE_METAL', 't4m2', (103, 1), (103, 6), 'T4M2 top metal (ITF TM)'),
    ('PURPOSE_VIA', 'rv', (120, 1), None, 'RV redistribution via (ITF RV)'),
    ('PURPOSE_METAL', 'rdl', (123, 1), (123, 6), 'RDL redistribution layer / ALPAD'),
]

# conductors: process layer, ITF conductor, LVS layers (names in the LVS database), drawn layer
# Calibre xRC rules.S: PEX MAP M1 M1s ..., M2 M2s ..., TM M6s, RDL APs, NPOLY npoly, PPOLY ppoly,
# NDIFF nTap, nsd nSD, PDIFF pTap, psd pSD (MOM terminals and metal resistor bodies are not in
# the KLayout LVS netlist as conductors of their own: they are devices there).
METALS = [
    # process, ITF, LVS layers, drawn, contact_above (name, LVS layers, drawn, ITF via, cut w, cut s)
    ('poly', 'NPOLY', ['NPOLY', 'PPOLY', 'NGPOLY', 'PGPOLY'], 'poly', ('NPOCT', ['NPOCT', 'PPOCT'], 'contact', 'CT_NP', 0.09, 0.11)),
    ('met1', 'M1', ['M1S'], 'met1', ('VA1', ['VA1'], 'via1', 'V1', 0.09, 0.11)),
    ('met2', 'M2', ['M2S'], 'met2', ('VA2', ['VA2'], 'via2', 'V2', 0.09, 0.11)),
    ('met3', 'M3', ['M3S'], 'met3', ('VA3', ['VA3'], 'via3', 'V3', 0.09, 0.11)),
    ('met4', 'M4', ['M4S'], 'met4', ('VA4', ['VA4'], 'via4', 'V4', 0.09, 0.11)),
    ('met5', 'M5', ['M5S'], 'met5', ('VA5', ['VA5'], 't4v2', 'TV', 0.36, 0.34)),
    ('t4m2', 'TM', ['M6S'], 't4m2', ('PAS', ['PAS'], 'rv', 'RV', 3.0, 3.0)),
    ('rdl', 'RDL', ['APS'], 'rdl', None),
]
# diffusion: process layer (= LVS layer), ITF conductor, contact (name, ITF via) or None
DIFFUSIONS = [
    ('NSD', 'NDIFF', ('NDFCT', 'CT_ND')),
    ('PSD', 'PDIFF', ('PDFCT', 'CT_PD')),
    ('NTAP', 'NDIFF', None),
    ('PTAP', 'PDIFF', None),
]
# virtual GDS pairs of the LVS layers without a drawn layer of their own
DIFF_GDS = {'NSD': (2, 101), 'PSD': (2, 102), 'NTAP': (2, 103), 'PTAP': (2, 104)}
CONTACT_GDS = {'NPOCT': (72, 102), 'PPOCT': (72, 102), 'NDFCT': (72, 103), 'PDFCT': (72, 104)}

# gates (cut out of the poly, connected to it): their capacitances are those of the devices
GATES = ['NCORE_SVT_GATE', 'NCORE_HVT_GATE', 'NCORE_LVT_GATE', 'NCORE_NT_GATE', 'PCORE_SVT_GATE',
         'PCORE_HVT_GATE', 'PCORE_LVT_GATE', 'NPD_HDSRAM_GATE', 'NPG_HDSRAM_GATE', 'PCORE_HDSRAM_GATE',
         'NPD_DPHDSRAM_GATE', 'NPG_DPHDSRAM_GATE', 'PCORE_DPHDSRAM_GATE', 'NIO1_GATE', 'NIO1_NT_GATE',
         'NIO1_OD_GATE', 'NIO1_OD_NT_GATE', 'PIO1_GATE', 'PIO1_OD_GATE', 'NIO2_GATE', 'NIO2_NT_GATE',
         'NIO2_OD_GATE', 'NIO2_OD_NT_GATE', 'PIO2_GATE', 'PIO2_OD_GATE',
         'NWVARCORE_VAR', 'NWVARIO1_VAR', 'NWVARIO2_VAR']

# MOS device classes of the LVS deck (X subcircuits of libs.tech/ngspice, W / L in m)
MOS = ['nm1p2_svt_lp', 'pm1p2_svt_lp', 'nm1p2_hvt_lp', 'pm1p2_hvt_lp', 'nm1p2_lvt_lp', 'pm1p2_lvt_lp',
       'nnat1p2_lp', 'nm2p5_lp', 'pm2p5_lp', 'nnat2p5_lp', 'nm3p3_lp', 'pm3p3_lp', 'nnat3p3_lp',
       'nmod3p3_lp', 'pmod3p3_lp', 'nnatod3p3_lp']

# ---------------------------------------------------------------------------------------------
# FasterCap 2D solutions for the 2.5D coefficients
# ---------------------------------------------------------------------------------------------

TOPS = ['NPOLY', 'M1', 'M2', 'M3', 'M4', 'M5', 'TM', 'RDL']
BELOW = {'NPOLY': [None], 'M1': [None, 'NDIFF', 'NPOLY']}
for i, t in enumerate(TOPS[2:], 2):
    BELOW[t] = [None, 'NDIFF'] + TOPS[:i]
PROCESS_OF_ITF = {'NPOLY': 'poly', 'M1': 'met1', 'M2': 'met2', 'M3': 'met3', 'M4': 'met4', 'M5': 'met5',
                  'TM': 't4m2', 'RDL': 'rdl', 'NDIFF': 'active'}
# minimum drawn width / spacing (tech LEF, Calibre rules), wide-line width for the area fit
WDRAWN = {'NPOLY': (0.06, 0.12, 0.6), 'M1': (0.09, 0.09, 0.9), 'M2': (0.1, 0.1, 1.0), 'M3': (0.1, 0.1, 1.0),
          'M4': (0.1, 0.1, 1.0), 'M5': (0.1, 0.1, 1.0), 'TM': (0.4, 0.4, 4.0), 'RDL': (3.0, 2.0, 15.0)}


def jobs_for():
    """(kind, top, plane below, plane above, w drawn, s drawn)"""
    jobs = []
    for t in TOPS:
        w0, s0, w1 = WDRAWN[t]
        for b in BELOW[t]:
            for w in (w0, w1):
                jobs.append(('iso', t, b, None, w, None))
        for k in (1, 2, 4):
            jobs.append(('cc', t, None, None, w0, k * s0))
    for i, b in enumerate(TOPS[:-1]):
        w0, s0, w1 = WDRAWN[b]
        for t in TOPS[i + 1:]:
            for w in (w0, w1):
                jobs.append(('up', b, None, t, w, None))
    return jobs


def key(j):
    return '%s|%s|%s|%s|%g|%s' % (j[0], j[1], j[2] or '', j[3] or '', j[4], '' if j[5] is None else '%g' % j[5])


_ST = None


def _init(path):
    global _ST
    _ST = itf.read_itf(path)


def _solve(j):
    import patterns
    kind, t, b, o, w, s = j
    st = _ST
    zt = st.conductors[o or t].zt
    half = 4.0 if o else min(16.0, max(4.0, 3 * zt))
    half = max(half, 2 * w * SHRINK)
    r = patterns.pattern_caps(st, t, w * SHRINK, None if s is None else s * SHRINK,
                              under=b, over=o, half_width=half)
    return j, r


def load_solutions(corner, itf_path, solve, jobs_n):
    path = os.path.join(SOLUTIONS, corner + '.csv')
    have = {}
    if os.path.exists(path):
        for r in csv.DictReader(open(path)):
            have[r['key']] = (float(r['ctot']), float(r['cc']), float(r['cg']))
    missing = [j for j in jobs_for() if key(j) not in have]
    if missing:
        if not solve:
            sys.exit(f"{path}: {len(missing)} solutions missing, run with --solve (FASTERCAP=...)")
        os.makedirs(SOLUTIONS, exist_ok=True)
        new = not os.path.exists(path)
        with open(path, 'a', newline='') as f, \
                ProcessPoolExecutor(jobs_n, initializer=_init, initargs=(itf_path,)) as ex:
            wr = csv.writer(f)
            if new:
                wr.writerow(['key', 'ctot', 'cc', 'cg'])
            for n, (j, r) in enumerate(ex.map(_solve, missing), 1):
                have[key(j)] = r
                wr.writerow([key(j), '%.6g' % r[0], '%.6g' % r[1], '%.6g' % r[2]])
                f.flush()
                print(f"  {corner} {n}/{len(missing)} {key(j)} ctot={r[0]:.5f} fF/um", file=sys.stderr)
    return have


def coefficients(have):
    """2.5D coefficients per drawn um (aF/um^2, aF/um, sidewall aF and um)."""
    def cd(j):  # (ctot, cc, cg) in fF per drawn um of a drawn width line
        return [v * SHRINK for v in have[key(j)]]

    sub, ovl, side, sov = {}, {}, {}, {}
    for t in TOPS:
        w0, s0, w1 = WDRAWN[t]
        for b in BELOW[t]:
            c0 = cd(('iso', t, b, None, w0, None))[0]
            c1 = cd(('iso', t, b, None, w1, None))[0]
            area = (c1 - c0) / (w1 - w0)
            perim = (c0 - area * w0) / 2
            if b is None:
                sub[t] = (area * 1e3, perim * 1e3)
            else:
                ovl[(t, b)] = area * 1e3
                sov[(t, b)] = perim * 1e3
        # coupling: cc = K / (s + off), least squares of 1/cc = (s + off) / K
        pts = [(k * s0, cd(('cc', t, None, None, w0, k * s0))[1]) for k in (1, 2, 4)]
        xs = [p[0] for p in pts]
        ys = [1.0 / p[1] for p in pts]
        n = len(xs)
        mx, my = sum(xs) / n, sum(ys) / n
        slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
        K = 1.0 / slope
        off = my * K - mx
        side[t] = (K * 1e3, off)
    # fringe upwards: line on b under a plane t (the substrate below), minus the substrate share
    for i, b in enumerate(TOPS[:-1]):
        w0, s0, w1 = WDRAWN[b]
        for t in TOPS[i + 1:]:
            c0 = cd(('up', b, None, t, w0, None))[0]
            c1 = cd(('up', b, None, t, w1, None))[0]
            area = (c1 - c0) / (w1 - w0)
            perim = (c0 - area * w0) / 2
            sov[(b, t)] = max(0.0, perim * 1e3 - sub[b][1])
    return sub, ovl, side, sov


# ---------------------------------------------------------------------------------------------
# Technology
# ---------------------------------------------------------------------------------------------

def gds(p):
    return {'layer': p[0], 'datatype': p[1]}


def layer_info(purpose, name, drw, label=None, description=''):
    d = {'purpose': purpose, 'name': name, 'description': description, 'drw_gds_pair': gds(drw)}
    if label:
        d['label_gds_pair'] = gds(label)
    return d


def shared_tech():
    layers = [layer_info(p, n, d, l, desc) for p, n, d, l, desc in DRAWN]
    drawn_gds = {n: d for p, n, d, l, desc in DRAWN}
    drawn_purpose = {n: p for p, n, d, l, desc in DRAWN}
    comp = []

    def add(kind, purpose, name, gds_pair, original, process, description):
        e = {'kind': kind, 'layer_info': layer_info(purpose, name, gds_pair, description=description),
             'original_layer_name': original}
        if process:
            e['process_layer_name'] = process
        comp.append(e)

    add('KIND_REGULAR', 'PURPOSE_DNWELL', 'DNW', drawn_gds['dnw'], 'dnw', None, 'deep n-well (dnw)')
    add('KIND_REGULAR', 'PURPOSE_NWELL', 'NWELL', drawn_gds['nwell'], 'nwell', None, 'n-well (nWell)')
    add('KIND_REGULAR', 'PURPOSE_PWELL', 'PWELL', drawn_gds['pwell'], 'pwell', None, 'p-well / substrate (pWell)')
    add('KIND_REGULAR', 'PURPOSE_PWELL', 'BPWELL', drawn_gds['pwell'], 'pwell', None, 'p-well in DNW (bpWell)')
    for n, itfc, ct in DIFFUSIONS:
        purpose = {'NSD': 'PURPOSE_N_IMPLANT', 'PSD': 'PURPOSE_P_IMPLANT',
                   'NTAP': 'PURPOSE_NTAP', 'PTAP': 'PURPOSE_PTAP'}[n]
        add('KIND_REGULAR', purpose, n, DIFF_GDS[n], 'active', n, f'{n} diffusion (xRC {itfc})')
    for proc, itfc, lvs, drawn, ct in METALS:
        for n in lvs:
            add('KIND_REGULAR', 'PURPOSE_METAL', n, drawn_gds[drawn], drawn, proc, f'{n} (xRC {itfc})')
        if ct:
            cname, clvs, cdrawn, cvia, w, s = ct
            for n in clvs:
                g = CONTACT_GDS.get(n, drawn_gds[cdrawn])
                add('KIND_REGULAR', drawn_purpose[cdrawn], n, g, cdrawn, cname, f'{n} (xRC {cvia})')
    for n, itfc, ct in DIFFUSIONS:
        if ct:
            add('KIND_REGULAR', 'PURPOSE_CONTACT', ct[0], CONTACT_GDS[ct[0]], 'contact', ct[0],
                f'{ct[0]} contact on {n} / taps (xRC {ct[1]})')
    for n in GATES:
        add('KIND_DEVICE_INTERNAL', 'PURPOSE_METAL', n, (41, 201), 'poly', None,
            'gate (cut out of the poly): the capacitances of the device model')
    mos_params = [{'name': 'w', 'lvs_parameter_name': 'W', 'lvs_parameter_factor': 1e-6},
                  {'name': 'l', 'lvs_parameter_name': 'L', 'lvs_parameter_factor': 1e-6}]
    # AS / AD / PS / PD: the LVS deck measures W / L only (its own MOS extractor), they stay 0 there
    models = [{'lvs_device_class_name': m, 'spice_prefix': 'X', 'model_name': m,
               'terminal_names': ['D', 'G', 'S', 'B'], 'parameters': mos_params} for m in MOS]
    return {
        'name': TECH,
        'layers': layers,
        'lvs_computed_layers': comp,
        'device_models': {'device_model_mappings': models},
        'substrate': {'net_names': ['VSUBS'], 'lvs_layer_names': ['PWELL', 'PTAP'],
                      'well_lvs_layer_names': ['NWELL']},
    }


def process_stack(st):
    """ITF cross-section, z from 0.09 below the diffusion top (kpex: diffusion profile 0 .. 0.1),
    scaled by 1/0.9 with permittivities x 0.9 (half node, see the module doc)."""
    c = st.conductors
    z0 = c['NDIFF'].zt - 0.1 * SHRINK
    S = 1.0 / SHRINK

    # kpex places the stack on a 1e-4 um grid
    def z(v):
        return round((v - z0) * S, 4)

    def t(v):
        return round(v * S, 4)

    def k(v):
        return round(v * SHRINK, 6)

    L = []
    L.append({'name': 'subs', 'layer_type': 'LAYER_TYPE_SUBSTRATE',
              'substrate_layer': {'height': round(z0 * S, 4), 'thickness': 0.33, 'reference': 'fox'}})
    L.append({'name': 'nwell', 'layer_type': 'LAYER_TYPE_NWELL',
              'nwell_layer': {'z': 0.0, 'reference': 'fox'}})
    m1z = z(c['M1'].zb)
    for n, itfc, ct in DIFFUSIONS:
        d = {'z': 0.0, 'reference': 'fox'}
        if ct:
            d['contact_above'] = {'name': ct[0], 'layer_below': n, 'metal_above': 'met1',
                                  'thickness': m1z, 'width': 0.09, 'spacing': 0.11}
        L.append({'name': n, 'layer_type': 'LAYER_TYPE_DIFFUSION', 'diffusion_layer': d})
    # FOXB / GOX between the diffusion top and the poly (both er 4)
    fox = [d for d in st.dielectrics if d.name in ('FOXB', 'GOX')]
    L.append({'name': 'fox', 'layer_type': 'LAYER_TYPE_FIELD_OXIDE',
              'field_oxide_layer': {'dielectric_k': k(fox[-1].er)}})
    diel = {d.name: d for d in st.dielectrics}
    metals = [m for m in METALS]
    for i, (proc, itfc, lvs, drawn, ct) in enumerate(metals):
        cond = c[itfc]
        ml = {'z': z(cond.zb), 'thickness': t(cond.t)}
        if ct:
            nxt = c[metals[i + 1][1]]
            ml['contact_above'] = {'name': ct[0], 'layer_below': proc, 'metal_above': metals[i + 1][0],
                                   'thickness': t(nxt.zb - cond.zt), 'width': ct[4], 'spacing': ct[5]}
        L.append({'name': proc, 'layer_type': 'LAYER_TYPE_METAL', 'metal_layer': ml})
        # dielectrics from this conductor's bottom to the next conductor's bottom
        top = c[metals[i + 1][1]].zb if i + 1 < len(metals) else None
        films = []
        if itfc == 'NPOLY':
            # conformal coatings of the poly (ITF TW_T / SW_T): spacers PO_SP1..3, ILD1a
            films += [('po_sp1', 4.0, 0.0, 0.0, 0.004), ('po_sp2', 7.0, 0.0, 0.0, 0.009),
                      ('po_sp3', 7.0, 0.0, 0.0, 0.027),
                      ('ild1a', diel['ILD1a'].er, 0.027, diel['ILD1a'].zt - cond.zb, 0.021)]
            band = diel['ILD1b1']
        elif itfc == 'RDL':
            # PASS5 / PASS6: conformal (TW_T = SW_T = THICKNESS) over RDL
            films += [('pass5', 4.0, 0.4, 0.4, 0.4), ('pass6', 7.0, 0.6, 1.0, 0.6)]
            band = None
        else:
            inside = [d for d in st.dielectrics if d.zb >= cond.zb - 1e-9 and d.zt <= top + 1e-9]
            band = inside[-1]
            for d in inside[:-1]:
                over = max(0.0, d.zt - max(d.zb, cond.zt))
                films.append((d.name.lower(), d.er, over, d.zt - cond.zb, 0.0))
        ref = proc
        for name, er, over, field, side in films:
            L.append({'name': name, 'layer_type': 'LAYER_TYPE_CONFORMAL_DIELECTRIC',
                      'conformal_dielectric_layer': {'dielectric_k': k(er), 'thickness_over_metal': t(over),
                                                     'thickness_where_no_metal': t(field),
                                                     'thickness_sidewall': t(side), 'reference': ref}})
            ref = name
        if band is not None:
            L.append({'name': band.name.lower(), 'layer_type': 'LAYER_TYPE_SIMPLE_DIELECTRIC',
                      'simple_dielectric_layer': {'dielectric_k': k(band.er), 'reference': ref}})
    # air above the passivation: kpex wants k >= 1, so 1.0 instead of 0.9 (above RDL + PASS6, no
    # measurable effect on the lower layers)
    L.append({'name': 'air', 'layer_type': 'LAYER_TYPE_SIMPLE_DIELECTRIC',
              'simple_dielectric_layer': {'dielectric_k': 1.0, 'reference': ref}})
    return {'layers': L}


def resistance(st, temp):
    def r(cond):
        dt = temp - st.temperature
        return cond.rpsq * (1 + cond.crt1 * dt + cond.crt2 * dt * dt) * 1e3

    c = st.conductors
    layers = [{'layer_name': drawn, 'resistance': round(r(c[itfc]), 3)} for proc, itfc, lvs, drawn, ct in METALS]
    contacts = [{'contact_name': 'NPOCT', 'device_layer_name': 'poly', 'layer_above': 'met1',
                 'resistance': st.vias['CT_NP'].rpv * 1e3},
                {'contact_name': 'NDFCT', 'device_layer_name': 'active', 'layer_above': 'met1',
                 'resistance': st.vias['CT_ND'].rpv * 1e3},
                {'contact_name': 'PDFCT', 'device_layer_name': 'active', 'layer_above': 'met1',
                 'resistance': st.vias['CT_PD'].rpv * 1e3}]
    vias = [{'via_name': ct[2], 'resistance': st.vias[ct[3]].rpv * 1e3}
            for proc, itfc, lvs, drawn, ct in METALS if ct and ct[2] != 'contact']
    return {'layers': layers, 'contacts': contacts, 'vias': vias}


def capacitance(coef):
    sub, ovl, side, sov = coef
    P = PROCESS_OF_ITF
    cap = {'substrates': [], 'overlaps': [], 'sidewalls': [], 'sideoverlaps': []}
    for t in TOPS:
        a, p = sub[t]
        cap['substrates'].append({'layer_name': P[t], 'area_capacitance': round(a, 4),
                                  'perimeter_capacitance': round(p, 4)})
        for well in ('nwell', 'pwell'):
            cap['overlaps'].append({'top_layer_name': P[t], 'bottom_layer_name': well, 'capacitance': round(a, 4)})
            cap['sideoverlaps'].append({'in_layer_name': P[t], 'out_layer_name': well,
                                        'capacitance': round(p, 4)})
        K, off = side[t]
        cap['sidewalls'].append({'layer_name': P[t], 'capacitance': round(K, 4), 'offset': round(off, 5)})
    for (t, b), a in ovl.items():
        cap['overlaps'].append({'top_layer_name': P[t], 'bottom_layer_name': P[b], 'capacitance': round(a, 4)})
    for (i, o), v in sov.items():
        cap['sideoverlaps'].append({'in_layer_name': P[i], 'out_layer_name': P[o], 'capacitance': round(v, 4)})
    return cap


# ---------------------------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------------------------

def sha_file(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()


def dumps(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + '\n').encode('utf-8')


def provenance(sources, summary, date='2026-12-05', etch=False):
    extra = []
    if etch:   # only the corners with a non-zero etch (TYP output unchanged)
        extra.append({'id': 'capacitive-etch', 'description': 'ITF CAPACITIVE_ONLY_ETCH applied in the FasterCap '
                      'solutions of the 2.5D coefficients (line width - 2 x etch, spacing + 2 x etch), not in '
                      'the process stack (no etch in kpex) nor in the resistance',
                      'reason': 'corner capacitance as in the vendor extraction decks', 'source_ids': ['itf']})
    return {'data_revision': 'ics55-kpex-1',
            'sources': sources,
            'assumptions': extra + [
                {'id': 'half-node', 'description': 'Drawn layout shrunk by 0.9 (ITF HALF_NODE_SCALE_FACTOR, xRC PEX '
                 'MAGNIFY): stack z / thicknesses / films x 1/0.9 and permittivities x 0.9; 2.5D coefficients '
                 'per drawn um', 'reason': 'kpex has no magnification option', 'source_ids': ['itf']},
                {'id': 'planar-coefficients', 'description': '2.5D coefficients fitted to FasterCap 2D solutions '
                 'of the planar ITF cross-section (poly coatings not in the fit)',
                 'reason': 'no vendor coefficient tables for the analytical model', 'source_ids': ['itf']}],
            'history': [{'revision': 'ics55-kpex-1', 'date': date, 'summary': summary,
                         'reason': 'first ICS55 kpex technology', 'source_ids': [s['id'] for s in sources]}]}


def write(out, corners, solve, jobs_n):
    tdir = os.path.join(out, 'tech', TECH)
    os.makedirs(tdir, exist_ok=True)
    shared = shared_tech()
    rules_s = os.path.join(os.path.dirname(ROOT), 'pdk', 'ICsprout_55LLULP1225_1P6M_5Ic_1T4Mc_RDL1_v1p11',
                           'XRC', 'rulefile', 'TYP', 'rules.S')
    files = {}

    def put(rel, obj):
        data = dumps(obj)
        path = os.path.join(tdir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, 'wb').write(data)
        files[rel] = hashlib.sha256(data).hexdigest()
        return {'path': rel, 'sha256': files[rel]}

    datasets, scenarios, full = [], [], None
    lvs = os.path.join(ROOT, 'icsprout55', 'libs.tech', 'klayout', 'tech', 'ics55.lvs')
    for corner in corners:
        fn, vendor, temp = CORNERS[corner]
        path = os.path.join(ROOT, 'hacking', 'decrypted_output', fn)
        if not os.path.exists(path):          # no copy of this corner: read the vendor ITF itself
            path = VENDOR_ITF % vendor
        st = itf.read_itf(path)
        src = [{'id': 'itf', 'description': f'StarRC ITF {vendor} (vendor StarRC/ITF/'
                f'ICsprout_55LLULP_StarRC_1P6M_5Ic_V1p1_{vendor}.itf)', 'uri': 'file://' + os.path.abspath(path),
                'sha256': sha_file(path)}]
        if os.path.exists(rules_s):
            src.append({'id': 'xrc-map', 'description': 'Calibre xRC PEX MAP (XRC/rulefile/TYP/rules.S)',
                        'uri': 'file://' + rules_s, 'sha256': sha_file(rules_s)})
        coef = coefficients(load_solutions(corner, path, solve, jobs_n))
        res = resistance(st, temp)
        cap = capacitance(coef)
        stack = process_stack(st)
        etched = any(st.conductors[m[1]].etch for m in METALS)
        prov = provenance(src, f'{vendor} corner, R at {temp:g} C', etch=etched)
        for kind, payload, name in (('RESISTANCE', res, 'resistance'), ('CAPACITANCE', None, 'capacitance'),
                                    ('PROCESS_STACK', stack, 'process_stack')):
            ds = {'id': corner, 'description': f'ICS55 {name.replace("_", " ")}, ITF {vendor}',
                  'provenance': prov}
            if kind == 'CAPACITANCE':
                ds['capacitance'] = {'side_halo': 8.0, 'capacitance': cap}
            else:
                ds[name] = payload
            datasets.append({'id': corner, 'kind': kind, 'file': put(f'{name}/{corner}.pb.json', ds)})
        scenarios.append({'id': corner, 'description': f'ITF {vendor}, resistance at {temp:g} C',
                          'resistance': corner, 'capacitance': corner, 'process_stack': corner,
                          'physical_stack_matches': True})
        if full is None:
            full = dict(shared)
            full['process_stack'] = stack
            full['process_parasitics'] = {'side_halo': 8.0, 'resistance': res, 'capacitance': cap}
    cat_src = [{'id': 'itf', 'description': 'StarRC ITF of the ICsprout 55LLULP 1P6M kit (hacking/decrypted_output)',
                'uri': 'file://' + os.path.join(ROOT, 'hacking', 'decrypted_output'), 'revision': 'V1p1'},
               {'id': 'lvs', 'description': 'generated KLayout LVS deck (layer names)', 'uri': 'file://' + lvs,
                'sha256': sha_file(lvs)}]
    catalog = {'schema_version': 1, 'technology_id': TECH,
               'description': 'ICsprout 55LLULP 1P6M (ICS55), from the StarRC ITF and the Calibre xRC layer map',
               'provenance': provenance(cat_src, 'ICS55 corners ' + ', '.join(corners)),
               'default_scenario': corners[0], 'shared': put('shared.pb.json', shared),
               'datasets': datasets, 'scenarios': scenarios}
    open(os.path.join(tdir, 'catalog.pb.json'), 'wb').write(dumps(catalog))
    open(os.path.join(out, f'{TECH}_tech.pb.json'), 'wb').write(dumps(full))
    print(f"wrote {out}/{TECH}_tech.pb.json and {tdir} ({', '.join(corners)})")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--out', default=OUT)
    ap.add_argument('--corners', default='typ,rcworst,rcbest,cworst,cbest')
    ap.add_argument('--solve', action='store_true', help='run FasterCap for missing solutions')
    ap.add_argument('-j', type=int, default=4, help='parallel FasterCap runs (each uses 8 threads)')
    a = ap.parse_args()
    write(a.out, a.corners.split(','), a.solve, a.j)


if __name__ == '__main__':
    main()
