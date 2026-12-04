#!/usr/bin/env python3
"""Device test vectors for the DRC decks: the layouts of the generated devices (PCell library
icsprout55/libs.tech/klayout/python/ics55_pycell_lib, extra2.py: 3-terminal resistors, re_nwaa, re_alpa,
well / native diodes, BJTs, varactors, mom_3t; the older devices of draw.py / extra.py too) with
seeded random mutations of their drawn rectangles (shrink, grow, shift, delete a layer type), run
through the KLayout deck and the vendor Calibre deck. The nominal devices are DRC clean, the mutated
ones fire the device specific rules (DNW_*, NWresAA_*, ALPAD*, BJT / VARAM / RFTER related, SAB, ...).
For every rule the two tools are compared per variant and the result is written next to
fuzz_rules.txt as results/device_vectors.txt (rules "not fired" in fuzz_rules.txt are flagged).

  1. container (KLayout):   python3 hacking/svrf2klayout/tests/device_vectors.py build --out DIR [--n 30]
                            python3 hacking/svrf2klayout/tests/device_vectors.py kl --out DIR
  2. host (. 616cad):       python3 hacking/svrf2klayout/tests/device_vectors.py cal --out DIR
                            python3 hacking/svrf2klayout/tests/device_vectors.py report --out DIR

build:  DIR/ALL.gds, DIR/variants.json (variant -> device, parameters, mutation, bbox in nm)
kl:     KLayout DRC (ics55.drc, flat, IO=1825, no density rules) -> DIR/kl_drc.lyrdb
cal:    Calibre DRC (hacking/io_gen/calibre_drc.py) -> DIR/caldrc
report: attribute the markers to the variants, write DIR/device_vectors.txt
"""

import argparse
import json
import os
import random
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
PYLIB = os.path.join(REPO, 'icsprout55', 'libs.tech', 'klayout', 'python')
DECK = os.path.join(REPO, 'icsprout55', 'libs.tech', 'klayout', 'tech', 'ics55.drc')
FUZZ = os.path.join(HERE, 'results', 'fuzz_rules.txt')
sys.path.insert(0, PYLIB)

# nominal parameters of the devices (the names of extra2.test_cases / the older generators)
NOMINAL = [
    ('re_npo_3t', dict(w=1.0, l=5.0)), ('re_ppo_sab_3t', dict(w=1.0, l=5.0)), ('re_hrpo_3t', dict(w=2.0, l=5.0)),
    ('re_ndif_3t', dict(w=1.0, l=5.0)), ('re_pdif_sab_3t', dict(w=1.0, l=5.0)), ('re_nwsti_3t', dict(w=2.0, l=10.0)),
    ('re_m1_3t', dict(w=1.0, l=10.0)), ('re_m3_3t', dict(w=1.0, l=10.0)), ('re_tm2_3t', dict(w=1.0, l=10.0)),
    ('re_nwaa_2t', dict(w=2.0, l=10.0)), ('re_nwaa_3t', dict(w=2.0, l=10.0)),
    ('re_alpa_2t', dict(w=5.0, l=10.0)), ('re_alpa_3t', dict(w=5.0, l=10.0)),
    ('dio_1p2_np_psub_nt_lp', dict(w=1.0, l=2.0)), ('dio_2p5_np_psub_nt_lp', dict(w=1.0, l=2.0)),
    ('dio_1p2_nw_psub_lp', dict(w=2.0, l=3.0)), ('dio_1p2_dnw_psub_lp', dict(w=4.0, l=5.0)),
    ('dio_1p2_pw_dnw_lp', dict(w=2.0, l=3.0)), ('dio_1p2_np_pw_dnw_lp', dict(w=1.0, l=2.0)),
    ('vnpn1p2_2x_lp', {}), ('vpnp1p2_2x_lp', {}), ('vnpn2p5_5x_lp', {}), ('vpnp2p5_5x_lp', {}),
    ('var1p2_npd_nw_lp', dict(wr=2.0, lr=0.5, nf=2)), ('var2p5_npd_nw_lp', dict(wr=2.0, lr=1.0, nf=2)),
    ('mom_3t', dict(lf=4.0, nf=10, bm=1, tm=3, shielding=1)), ('mom_3t', dict(lf=4.0, nf=10, bm=2, tm=3, shielding=2)),
    ('mom_3t', dict(lf=4.0, nf=10, bm=1, tm=3, shielding=0)),
    # older devices: the same mutations reach rules of the plain MOS / diode / resistor geometry
    ('nm1p2_svt_lp', dict(w=1.0, l=0.1, nf=2)), ('pm2p5_lp', dict(w=2.0, l=0.5, nf=2)),
    ('dio_1p2_pp_nw_lp', dict(w=1.0, l=2.0)), ('re_hrpo_2t', dict(w=2.0, l=5.0)), ('mom_2t', dict(lf=4.0, nf=10, bm=1, tm=3)),
]

# rectangle types that are never mutated (single contact / via cuts keep the net structure readable)
KEEP = {'nsc', 'psc', 'mvnsc', 'mvpsc', 'ndic', 'pdic', 'mvndic', 'mvpdic', 'pc', 'ndc', 'pdc'}
OPS = ['shrink05', 'shrink2', 'grow05', 'grow3', 'shiftx', 'shifty', 'delete']


def all_devices():
    from ics55_pycell_lib.pcells import all_devices as ad
    return ad()


def mutate(rects, typ, op, rnd):
    """new rect list: the rects of type typ changed by op"""
    out = []
    dx = rnd.choice([-1, 1]) * rnd.choice([0.03, 0.1, 0.25])
    for t, x1, y1, x2, y2 in rects:
        if t != typ:
            out.append((t, x1, y1, x2, y2))
            continue
        if op == 'delete':
            continue
        if op.startswith('shrink') or op.startswith('grow'):
            d = {'shrink05': -0.05, 'shrink2': -0.2, 'grow05': 0.05, 'grow3': 0.3}[op]
            x1, y1, x2, y2 = x1 - d, y1 - d, x2 + d, y2 + d
        elif op == 'shiftx':
            x1, x2 = x1 + dx, x2 + dx
        elif op == 'shifty':
            y1, y2 = y1 + dx, y2 + dx
        if x2 > x1 and y2 > y1:
            out.append((t, x1, y1, x2, y2))
    return out


def build(a):
    import klayout.db as db
    from ics55_pycell_lib import layout as L
    devs = all_devices()
    rnd = random.Random(a.seed)
    out = a.out
    os.makedirs(out, exist_ok=True)
    ly = db.Layout()
    ly.dbu = 0.001
    top = ly.create_cell('ALL')
    variants = {}
    x = y = rowh = 0.0
    n = 0
    for dev, p in NOMINAL:
        kind, dflt, check, draw = devs[dev]
        q = check(dev, dict(dflt(dev), **dict(p, doports=1)))
        base = draw(dev, q)
        types = sorted({r[0] for r in base.rects} - KEEP)
        jobs = [(None, None)]
        for _ in range(a.n):
            jobs.append((rnd.choice(types), rnd.choice(OPS)))
        seen = set()
        for typ, op in jobs:
            if (typ, op) in seen:
                continue
            seen.add((typ, op))
            P = draw(dev, q)
            if typ:
                P.rects = mutate(P.rects, typ, op, rnd)
            n += 1
            name = 'v%04d' % n
            c = ly.create_cell(name)
            L.insert(P, ly, c)
            bb = c.bbox()
            if bb.empty():
                continue
            w, h = bb.width() / 1000.0, bb.height() / 1000.0
            if x + w > 1500:
                x, y, rowh = 0.0, y + rowh + 15, 0.0
            top.insert(db.CellInstArray(c.cell_index(), db.Trans(int(x * 1000) - bb.left, int(y * 1000) - bb.bottom)))
            variants[name] = dict(dev=dev, params=p, mut=('%s %s' % (typ, op)) if typ else 'nominal',
                                  bbox=[int(x * 1000), int(y * 1000), int(x * 1000) + bb.width(),
                                        int(y * 1000) + bb.height()])
            x += w + 15
            rowh = max(rowh, h)
    ly.write(os.path.join(out, 'ALL.gds'))
    json.dump(variants, open(os.path.join(out, 'variants.json'), 'w'), indent=0)
    print('%d variants of %d devices -> %s/ALL.gds' % (len(variants), len(NOMINAL), out))


def run(cmd, log):
    with open(log, 'w') as f:
        subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT)


def kl(a):
    run(['klayout', '-b', '-r', DECK, '-rd', 'input=' + os.path.join(a.out, 'ALL.gds'), '-rd',
         'report=' + os.path.join(a.out, 'kl_drc.lyrdb'), '-rd', 'topcell=ALL', '-rd', 'flat=1', '-rd', 'IO=1825',
         '-rd', 'densityRules=False'], os.path.join(a.out, 'kl_drc.log'))


def cal(a):
    run([sys.executable, os.path.join(REPO, 'hacking', 'io_gen', 'calibre_drc.py'), os.path.join(a.out, 'ALL.gds'),
         'ALL', os.path.join(a.out, 'caldrc')], os.path.join(a.out, 'caldrc.log'))


def kl_markers(out):
    import klayout.db  # noqa: F401
    import klayout.rdb as rdb
    d = rdb.ReportDatabase('')
    d.load(os.path.join(out, 'kl_drc.lyrdb'))
    m = []
    for item in d.each_item():
        cat = d.category_by_id(item.category_id()).name()
        for v in item.each_value():
            bb = None
            for kind in ('polygon', 'edge_pair', 'edge', 'box'):
                if getattr(v, 'is_' + kind)():
                    bb = getattr(v, kind)().bbox()
                    break
            if bb is not None:
                m.append((cat, bb.center().x * 1000, bb.center().y * 1000))
            break
    return m


def cal_markers(out):
    sys.path.insert(0, os.path.join(REPO, 'hacking', 'svrf2klayout'))
    import calibre_run as C
    _, cal = C.parse_ascii_db(os.path.join(out, 'caldrc', 'cal', 'out.db'))
    m = []
    for rule, geos in cal.items():
        for g in geos:
            xs = [p[0] for p in g[1]] if g[0] == 'p' else [e[0] for e in g[1]]
            ys = [p[1] for p in g[1]] if g[0] == 'p' else [e[1] for e in g[1]]
            m.append((rule, sum(xs) / len(xs), sum(ys) / len(ys)))
    return m


def attribute(markers, variants):
    """{rule: {variant: count}}, markers outside every variant"""
    res, other = {}, {}
    boxes = [(n, v['bbox']) for n, v in variants.items()]
    for rule, cx, cy in markers:
        if re.search(r'_D_\d|_DEN', rule):
            continue
        for n, (x1, y1, x2, y2) in boxes:
            if x1 - 1000 <= cx <= x2 + 1000 and y1 - 1000 <= cy <= y2 + 1000:
                d = res.setdefault(rule, {})
                d[n] = d.get(n, 0) + 1
                break
        else:
            other[rule] = other.get(rule, 0) + 1
    return res, other


def fuzz_status():
    st = {}
    if os.path.exists(FUZZ):
        for ln in open(FUZZ):
            m = re.match(r'^(\S+)\s+(agree|count-only|differs|not fired)\b', ln)
            if m:
                st[m.group(1)] = m.group(2)
    return st


def report(a):
    variants = json.load(open(os.path.join(a.out, 'variants.json')))
    kc, ko = attribute(kl_markers(a.out), variants)
    cc, co = attribute(cal_markers(a.out), variants)
    fz = fuzz_status()
    rules = sorted(set(kc) | set(cc))
    lines = []
    cnt = {'agree': 0, 'count-only': 0, 'differs': 0}
    newly = {'agree': 0, 'count-only': 0, 'differs': 0}
    rows = []
    for r in rules:
        k, c = kc.get(r, {}), cc.get(r, {})
        if set(k) == set(c) and k == c:
            st = 'agree'
        elif set(k) == set(c):
            st = 'count-only'
        else:
            st = 'differs'
        was = fz.get(r, '?')
        cnt[st] += 1
        if was == 'not fired':
            newly[st] += 1
        diff = sorted(set(k) ^ set(c))[:6]
        devs = sorted({variants[v]['dev'] for v in set(k) | set(c)})
        rows.append('%-26s %-10s cal=%-4d kl=%-4d variants cal/kl=%d/%d differing=%d  fuzz:%-10s  %s%s' % (
            r, st, sum(c.values()), sum(k.values()), len(c), len(k), len(set(k) ^ set(c)) +
            sum(1 for v in set(k) & set(c) if k[v] != c[v]), was, ','.join(devs[:5]) + ('...' if len(devs) > 5 else ''),
            ('  e.g. ' + ' '.join('%s[%s]' % (v, variants[v]['mut']) for v in diff[:3])) if diff else ''))
    unfired = sorted(r for r, s in fz.items() if s == 'not fired')
    now = [r for r in unfired if r in kc or r in cc]
    lines.append('# device_vectors.py: %d variants of %d device parameter sets (seeded mutations of the PCell layouts)' %
                 (len(variants), len(NOMINAL)))
    lines.append('# agree: same variants fire with the same marker counts; count-only: same variants, counts differ;')
    lines.append('# differs: a variant fires in one tool only. fuzz: the status in fuzz_rules.txt (not fired = no test fired it)')
    lines.append('# rules fired here: %d (agree %d, count-only %d, differs %d)' % (len(rules), cnt['agree'],
                                                                                  cnt['count-only'], cnt['differs']))
    lines.append('# of the %d rules "not fired" in fuzz_rules.txt, %d fire now: agree %d, count-only %d, differs %d' % (
        len(unfired), len(now), newly['agree'], newly['count-only'], newly['differs']))
    lines.append('# markers outside every variant: calibre %s, klayout %s' % (co or 0, ko or 0))
    lines.append('')
    lines += rows
    lines.append('')
    lines.append('# still not fired (neither tool, any variant): %d rules' % len([r for r in unfired if r not in now]))
    open(os.path.join(a.out, 'device_vectors.txt'), 'w').write('\n'.join(lines) + '\n')
    print('\n'.join(lines[:6]))
    print('-> %s' % os.path.join(a.out, 'device_vectors.txt'))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['build', 'kl', 'cal', 'report'])
    ap.add_argument('--out', required=True)
    ap.add_argument('--n', type=int, default=30, help='mutations per device')
    ap.add_argument('--seed', type=int, default=7)
    a = ap.parse_args()
    a.out = os.path.abspath(a.out)
    {'build': build, 'kl': kl, 'cal': cal, 'report': report}[a.cmd](a)


if __name__ == '__main__':
    main()
