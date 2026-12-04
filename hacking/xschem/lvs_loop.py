#!/usr/bin/env python3
"""Layout versus xschem schematic, once around the loop.

  python3 hacking/xschem/lvs_loop.py --out DIR [--sch libs.tech/xschem/ics55_tests/inv_mos.sch]

Runs in the tools container (xschem, KLayout with its Python module):

1. xschem netlists the schematic (an inverter of two generator MOS devices) in LVS mode
   (lvs_netlist 1: the symbols' lvs_format, CDL style `M.. D G S B <model> W= L= nf= m=`) with
   the top level as a .subckt (top_is_subckt 1);
2. the layout is built from that netlist with the KLayout PCells (library ICS55): one PCell
   per MOS with the netlist's model, W, L, nf, m; PMOS above NMOS; nets wired on MET3 trunks
   with VIA1 / VIA2 stacks onto the PCell terminals (gate bar M1, source bar M1, pickup ring
   M1 = bulk, drain bar M2); net labels on MET3;
3. KLayout LVS (libs.tech/klayout/tech/ics55.lvs) compares the layout with the xschem netlist;
4. negative test: the same layout against the netlist with the NMOS W changed must fail;
5. KLayout DRC of the layout (ics55.drc, flat, density rules off), reported, not failed on.

Exit status 1 if the match or the negative test fails.
"""

import argparse
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
PDK = os.path.join(REPO, 'icsprout55')
XDIR = os.path.join(PDK, 'libs.tech', 'xschem')
LVS = os.path.join(PDK, 'libs.tech', 'klayout', 'tech', 'ics55.lvs')
DRC = os.path.join(PDK, 'libs.tech', 'klayout', 'tech', 'ics55.drc')
sys.path.insert(0, os.path.join(PDK, 'libs.tech', 'klayout', 'python'))

UNITS = {'f': 1e-15, 'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'm': 1e-3}


def um(v):
    m = re.match(r'^([-+0-9.eE]+)([fpnum]?)$', v.strip().lower())
    return round(float(m.group(1)) * (UNITS[m.group(2)] if m.group(2) else 1.0) * 1e6, 4)


def run(cmd, log, cwd):
    with open(log, 'w') as fh:
        return subprocess.run(cmd, cwd=cwd, stdout=fh, stderr=subprocess.STDOUT).returncode


def netlist(sch, out):
    rc = os.path.join(out, 'xschemrc_lvs')
    with open(rc, 'w') as fh:
        fh.write('source %s\nset lvs_netlist 1\nset top_is_subckt 1\n' % os.path.join(XDIR, 'xschemrc'))
    run(['xschem', '-n', '-s', '-q', '-x', '--no_x', '--rcfile', rc, '-o', out, sch],
        os.path.join(out, 'xschem.log'), out)
    path = os.path.join(out, os.path.splitext(os.path.basename(sch))[0] + '.spice')
    if not os.path.exists(path):
        raise SystemExit('xschem wrote no netlist (%s/xschem.log)' % out)
    return path


def parse(path):
    """(subckt name, ports, [(name, D, G, S, B, model, {W L nf m})])"""
    top, ports, mos = None, [], []
    for ln in open(path):
        t = ln.split()
        if not t or t[0].startswith('*'):
            continue
        if t[0].lower() == '.subckt':
            top, ports = t[1], t[2:]
        elif t[0][0].upper() == 'M':
            p = dict(x.split('=', 1) for x in t[6:])
            p = {k.lower(): v for k, v in p.items()}
            mos.append((t[0], t[1], t[2], t[3], t[4], t[5],
                        dict(w=um(p['w']), l=um(p['l']), nf=int(p.get('nf', 1)), m=int(p.get('m', 1)))))
    return top, ports, mos


def build(top, mos, gds):
    import klayout.db as db
    import ics55_pycell_lib as I
    I.register()
    ly = db.Layout()
    ly.dbu = 0.001
    ly.technology_name = 'ics55'
    L = {k: ly.layer(*v) for k, v in I.tech.LAYERS.items() if k in ('MET1', 'MET2', 'MET3', 'VIA1', 'VIA2')}
    cell = ly.create_cell(top)
    pm = [m for m in mos if m[5].startswith('p')]
    nm = [m for m in mos if not m[5].startswith('p')]
    if len(pm) != 1 or len(nm) != 1:
        raise SystemExit('lvs_loop: expects one PMOS and one NMOS (an inverter), got %d / %d' % (len(pm), len(nm)))
    pm, nm = pm[0], nm[0]
    if pm[2] != nm[2] or pm[1] != nm[1] or pm[3] != pm[4] or nm[3] != nm[4]:
        raise SystemExit('lvs_loop: expects an inverter (common gate and drain, bulk = source)')

    def box(layer, x1, y1, x2, y2):
        cell.shapes(L[layer]).insert(db.DBox(x1, y1, x2, y2))

    def label(layer, text, x, y):
        cell.shapes(L[layer]).insert(db.DText(text, db.DTrans(db.DVector(x, y))))

    def via(x, y, v2_only=False):
        """VIA1 (unless v2_only) + M2 pad + VIA2 at (x, y): from M1 (or M2) to M3"""
        h = 0.045
        if not v2_only:
            box('VIA1', x - h, y - h, x + h, y + h)
        # M2 landing pad 0.17 x 0.31 (M2_A_1: area >= 0.052)
        box('MET2', x - 0.085, y - 0.155, x + 0.085, y + 0.155)
        box('VIA2', x - h, y - h, x + h, y + h)

    placed = {}
    y0 = 0.0
    for dev, dy in ((nm, 0.0), (pm, 2.6)):
        name, d, g, s, b, model, p = dev
        c = ly.create_cell(model, 'ICS55', dict(w=p['w'], l=p['l'], nf=p['nf'], m=p['m'], gc='top', sdconn=True,
                                                  guard=True, doports=False))
        cell.insert(db.DCellInstArray(c.cell_index(), db.DTrans(db.DVector(0, dy))))
        r = db.Region(c.begin_shapes_rec(L['MET1'])).merged()
        r2 = db.Region(c.begin_shapes_rec(L['MET2'])).merged()
        bb = c.dbbox()
        # terminals of the PCell (sdconn 1, gc top): gate bar = top M1 strip inside the ring,
        # source bar = bottom M1 strip, drain bar = M2, bulk = the ring (the M1 polygon with a hole)
        strips = []
        ring = None
        for poly in r.each():
            pb = poly.bbox().to_dtype(ly.dbu)
            if poly.holes() > 0:
                ring = pb
            else:
                strips.append(pb)
        gate = max(strips, key=lambda q: q.top)
        src = min(strips, key=lambda q: q.bottom)
        drn = max((q.bbox().to_dtype(ly.dbu) for q in r2.each()), key=lambda q: q.width())
        placed[name] = dict(dy=dy, gate=gate, src=src, drn=drn, ring=ring, bb=bb, nets=(d, g, s, b))
        y0 = dy
    # MET3 trunks: one x per net, vias onto the terminals of that net
    n, pp = placed[nm[0]], placed[pm[0]]
    # trunk x: source / bulk at the left end of the source bar (VIA1 0.04 inside the M1, V1_EN_2),
    # gate 0.2 to the right of the rightmost source trunk, drain at the right end of the drain bar
    # (M3 space 0.1 between the trunks)
    xsrc = {d[0]: placed[d[0]]['src'].left + 0.09 for d in (nm, pm)}
    xg = round(max(xsrc.values()) + 0.2, 3)
    xd = round(min(n['drn'].right, pp['drn'].right) - 0.075, 3)
    if xd - xg < 0.2 - 1e-6 or xg + 0.085 > min(n['gate'].right, pp['gate'].right):
        print('lvs_loop: devices too narrow for DRC clean trunks (LVS is not affected)')
    ys = []
    trunks = {}

    def add(net, x, y, v2_only=False):
        via(x, y, v2_only)
        trunks.setdefault(net, [x, y, y])
        t = trunks[net]
        t[1], t[2] = min(t[1], y), max(t[2], y)

    for dev in (nm, pm):
        q = placed[dev[0]]
        dy = q['dy']
        d, g, s, b = q['nets']
        add(g, xg, dy + q['gate'].center().y)
        add(d, xd, dy + q['drn'].center().y, v2_only=True)
        # source and bulk: own trunk left of the gate trunk (bulk ring bottom segment below the source bar)
        xs = xsrc[dev[0]]
        add(s, xs, dy + q['src'].bottom + 0.06)       # on the source bar (0.12 high), not the fingers
        add(b, xs, dy + q['ring'].bottom + 0.075)
        ys.append(dy)
    for net, (x, y1, y2) in trunks.items():
        y2 = max(y2, y1 + 0.5)      # M3_A_1
        box('MET3', x - 0.05, y1 - 0.065, x + 0.05, y2 + 0.065)
        label('MET3', net, x, (y1 + y2) / 2)
    ly.write(gds)
    return trunks


def lvs(gds, cdl, top, out, tag):
    rep = os.path.join(out, tag + '.lvsdb')
    log = os.path.join(out, tag + '.lvs.log')
    run(['klayout', '-b', '-r', LVS, '-rd', 'input=' + gds, '-rd', 'schematic=' + cdl, '-rd', 'topcell=' + top,
         '-rd', 'report=' + rep], log, out)
    txt = open(log, errors='replace').read()
    ok = bool(re.search(r'(?i)netlists match', txt)) and not re.search(r"(?i)don't match|do not match|mismatch", txt)
    return ok, log


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', required=True)
    ap.add_argument('--sch', default=os.path.join(XDIR, 'ics55_tests', 'inv_mos.sch'))
    args = ap.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    net = netlist(os.path.abspath(args.sch), out)
    top, ports, mos = parse(net)
    print('xschem LVS netlist %s: .subckt %s %s' % (net, top, ' '.join(ports)))
    for m in mos:
        print('  %s' % ' '.join(str(x) for x in m))
    cdl = os.path.join(out, top + '.cdl')
    with open(cdl, 'w') as fh:
        fh.write(open(net).read())
    gds = os.path.join(out, top + '.gds')
    trunks = build(top, mos, gds)
    print('layout %s (PCells + MET3 trunks of %s)' % (gds, ' '.join(sorted(trunks))))
    ok, log = lvs(gds, cdl, top, out, top)
    print('KLayout LVS layout vs xschem netlist: %s (%s)' % ('MATCH' if ok else 'FAIL', log))
    # negative test: NMOS W changed in the schematic
    bad = os.path.join(out, top + '_wrongw.cdl')
    txt = open(cdl).read()
    nmname = [m[0] for m in mos if not m[5].startswith('p')][0]
    txt2 = re.sub(r'(?im)^(%s\s.*\bW=)(\S+)' % re.escape(nmname),
                  lambda m: m.group(1) + '%gu' % (um(m.group(2)) * 2), txt)
    open(bad, 'w').write(txt2)
    nok, nlog = lvs(gds, bad, top, out, top + '_wrongw')
    print('negative test (NMOS W x 2 in the schematic): %s (%s)' % ('fails as expected' if not nok else
                                                                     'MATCHES - check broken', nlog))
    rdb = os.path.join(out, top + '_drc.lyrdb')
    run(['klayout', '-b', '-r', DRC, '-rd', 'input=' + gds, '-rd', 'topcell=' + top, '-rd', 'report=' + rdb,
         '-rd', 'flat=1', '-rd', 'densityRules=False'], os.path.join(out, top + '_drc.log'), out)
    try:
        import klayout.rdb as kr
        db_ = kr.ReportDatabase('')
        db_.load(rdb)
        cnt = {}
        for it in db_.each_item():
            k = db_.category_by_id(it.category_id()).name()
            cnt[k] = cnt.get(k, 0) + 1
        print('KLayout DRC of the layout (density off): %s' % (', '.join('%s %d' % kv for kv in sorted(cnt.items()))
                                                              or 'clean'))
    except Exception as e:
        print('KLayout DRC: no report (%s)' % e)
    sys.exit(0 if ok and not nok else 1)


if __name__ == '__main__':
    main()
