#!/usr/bin/env python3
"""Regression of the KLayout PCell library (libs.tech/klayout/python/ics55_pycell_lib).

Every case is instantiated through the registered library "ICS55" (pya PCell, technology
ics55, pin labels on) and flattened into a top cell <case>, then
  - XOR against the Magic generator (libs.tech/magic/ics55.tcl) for the same parameters,
    drawn by hacking/magic/testing/devices_test.py into DIR/magic (every GDS layer and the
    port labels; devices without a Magic generator: n/a);
  - all cases placed in one cell ALL, checked with the full KLayout DRC deck (ics55.drc,
    IO=1825, flat, no density rules); markers are attributed to the cases;
  - KLayout LVS (ics55.lvs, IO=TGOX_25) of each case against the CDL written by the library
    (ics55_pycell_lib.netlist), so the netlist the PCell emits is checked too.
--calibre (host with Calibre, after a container run into the same DIR) adds Calibre DRC of
ALL and Calibre LVS of each case (hacking/io_gen/calibre_drc.py / calibre_lvs.sh).

Usage (asic-all container, repo root):
  python3 hacking/klayout_pcells/pcells_test.py --out DIR [--sweep N] [--seed S] [--cases RE]
          [--no-magic] [--no-klayout]
  . 616cad; python3 hacking/klayout_pcells/pcells_test.py --out DIR --calibre [--calibre-all]
(Calibre LVS runs on the fixed cases only, the sweep cases with --calibre-all.)
--negative adds negative / tolerance tests: the CDL of the first fixed case of each device with
one value changed (MOS W / L, diode AREA / PJ, resistor W / L, MOM lf / nf / bm / tm / mr, pins
swapped), each run through KLayout LVS (and Calibre LVS with --calibre); a 5 % change must fail, a
0.05 % change is within the 0.1 % TRACE PROPERTY tolerance and must match, 0.2 % must fail.
Output: DIR/results.json and a table; exit 1 if a case fails a check.
"""

import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))
TECH = os.path.join(REPO, 'icsprout55', 'libs.tech')
DRC = os.path.join(TECH, 'klayout', 'tech', 'ics55.drc')
LVS = os.path.join(TECH, 'klayout', 'tech', 'ics55.lvs')
sys.path.insert(0, os.path.join(TECH, 'klayout', 'python'))
sys.path.insert(0, os.path.join(REPO, 'hacking', 'magic', 'testing'))

import devices_test as DT  # noqa: E402  (Magic case list, sweep, Calibre helpers)

# KLayout DRC findings Calibre does not report (deck translation, see devices_test.py)
KNOWN_KLAYOUT = dict(DT.KNOWN_KLAYOUT)
# recommended rule NW1_R_1 (N-well without a tap): P+ diffusion resistors drawn without their
# N+ ring (guard 0) leave the well to the user
KNOWN_PARAM = {('re_pdif_2t', 'guard', 0): {'NW1_R_1'}, ('re_pdif_sab_2t', 'guard', 0): {'NW1_R_1'}}


def known_param(dev, p):
    k = set()
    for (d, key, v), rules in KNOWN_PARAM.items():
        if d == dev and int(p.get(key, 0)) == v:
            k |= rules
    return k


# KLayout LVS limitations of the generated deck that Calibre does not have: none since 2026-12-05
# (the mom_3t shield text `MOMLVS1 with text "mom_wips"`, the unshielded mom_3t made twice and the
# swapped BJT / varactor terminals that matched were deck bugs, fixed in hacking/svrf2klayout)
KNOWN_LVS = set()


def known_lvs(dev, p):
    return any(d == dev and p.get(k) == v for d, k, v in KNOWN_LVS)


def known_neg(vn):
    """negative variants where the generated KLayout deck differs from Calibre: none known"""
    return False


def known(dev, p):
    return set(KNOWN_KLAYOUT.get(dev, set())) | known_param(dev, p)


NUM = r'([0-9.]+(?:[eE][-+]?[0-9]+)?)([a-zA-Z]*)'


def _scale(line, key, f):
    """multiply the value of parameter key (keeps the unit suffix)"""
    def rep(m):
        return '%s=%.6g%s' % (m.group(1), float(m.group(2)) * f, m.group(3))
    return re.sub(r'(?i)\b(%s)=%s' % (key, NUM), rep, line)


def _set(line, key, v):
    if re.search(r'(?i)\b%s=' % key, line):
        return re.sub(r'(?i)\b(%s)=\S+' % key, lambda m: '%s=%s' % (m.group(1), v), line)
    return line + ' %s=%s' % (key, v)


def _swap(line):
    t = line.split()
    t[1], t[2] = t[2], t[1]
    return ' '.join(t)


def negative_variants(dev, line, p):
    """[(suffix, new instance line, expected 'match' / 'FAIL')] for one device"""
    from ics55_pycell_lib.tech import MOSDEV, DIODEV
    from ics55_pycell_lib import extra2, rf
    v = []
    if dev in extra2.BJT:
        v += [('a5', _scale(line, 'AREA', 1.05), 'FAIL'), ('a005', _scale(line, 'AREA', 1.0005), 'match'),
              ('a02', _scale(line, 'AREA', 1.002), 'FAIL'), ('swap', _swap(line), 'FAIL')]
    elif dev in extra2.VARDEV:
        v += [('wr5', _scale(line, 'wr', 1.05), 'FAIL'), ('lr5', _scale(line, 'lr', 1.05), 'FAIL'),
              ('wr005', _scale(line, 'wr', 1.0005), 'match'), ('lr005', _scale(line, 'lr', 1.0005), 'match'),
              ('nf1', _set(line, 'nf', int(p['nf']) + 1), 'FAIL'), ('swap', _swap(line), 'FAIL')]
    elif dev in MOSDEV or dev in rf.RFMOS:
        v += [('w5', _scale(line, 'W', 1.05), 'FAIL'), ('l5', _scale(line, 'L', 1.05), 'FAIL'),
              ('w005', _scale(line, 'W', 1.0005), 'match'), ('w02', _scale(line, 'W', 1.002), 'FAIL')]
    elif dev in DIODEV or dev in extra2.DIO2:
        v += [('a5', _scale(line, 'AREA', 1.05), 'FAIL'), ('p5', _scale(line, 'PJ', 1.05), 'FAIL'),
              ('a005', _scale(line, 'AREA', 1.0005), 'match'), ('a02', _scale(line, 'AREA', 1.002), 'FAIL')]
    elif dev.startswith('mom'):
        bm, tm = int(p['bm']), int(p['tm'])
        v += [('lf5', _scale(line, 'lf', 1.05), 'FAIL'), ('lf005', _scale(line, 'lf', 1.0005), 'match'),
              ('lf02', _scale(line, 'lf', 1.002), 'FAIL'), ('nf1', _set(line, 'nf', int(p['nf']) + 1), 'FAIL'),
              ('bm', _set(line, 'bm', bm + 1 if bm + 1 < tm else bm - 1), 'FAIL'),
              ('tm', _set(line, 'tm', tm + 1 if tm < 5 else tm - 1), 'FAIL'),
              ('mr2', _set(line, 'mr', 2), 'FAIL'),
              ('swap', _swap(line), 'match')]   # PLUS / MINUS on one layer: interchangeable
        if dev == 'mom_3t':
            # TRACE PROPERTY mom_3t shielding (exact): the other two shield types
            for s in (0, 1, 2):
                if s != int(p['shielding']):
                    v.append(('shd%d' % s, _set(line, 'shielding', s), 'FAIL'))
    elif re.match(r're_', dev):
        v += [('w5', _scale(line, 'W', 1.05), 'FAIL'), ('l5', _scale(line, 'L', 1.05), 'FAIL'),
              ('l005', _scale(line, 'L', 1.0005), 'match'), ('l02', _scale(line, 'L', 1.002), 'FAIL'),
              ('swap', _swap(line), 'match')]
    return v


def write_negatives(out, cs, res):
    """CDLs of the negative variants; returns {variant: (case, expect)}"""
    neg = {}
    seen = set()
    for name, dev, p in cs:
        cdl = os.path.join(out, name + '.cdl')
        key = (dev, p.get('shielding'))     # mom_3t: one case per shield type
        if key in seen or re.search(r'_s\d+$', name) or res[name].get('cdl') is None or not os.path.exists(cdl):
            continue
        seen.add(key)
        txt = open(cdl).read()
        line = res[name]['cdl']
        for suf, nl, exp in negative_variants(dev, line, p):
            vn = '%s__neg_%s' % (name, suf)
            open(os.path.join(out, vn + '.cdl'), 'w').write(txt.replace(line, nl))
            neg[vn] = {'case': name, 'expect': exp, 'line': nl}
    return neg


def lvs_ok(log):
    txt = open(log).read()
    return bool(re.search(r'(?i)netlists match|LVS[^\n]*(passed|clean|match)', txt) and
                not re.search(r"(?i)don't match|do not match|mismatch", txt))


def run(cmd, log, cwd=None):
    with open(log, 'w') as lf:
        return subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, cwd=cwd).returncode


def all_cases(a):
    import ics55_pycell_lib.extra as E
    import ics55_pycell_lib.extra2 as E2
    import ics55_pycell_lib.rf as RF
    cs = DT.cases() + DT.sweep(a.sweep, a.seed)
    cs += E.test_cases() + E.test_sweep(a.sweep, a.seed)
    cs += E2.test_cases() + E2.test_sweep(a.sweep, a.seed)
    cs += RF.test_cases() + RF.test_sweep(a.sweep, a.seed)
    return [c for c in cs if not a.cases or re.search(a.cases, c[0])]


def draw(out, cs):
    """instantiate every case through the library; returns {case: bbox nm} of ALL"""
    import klayout.db as db
    import ics55_pycell_lib as I
    I.register()
    bbs = {}
    full = db.Layout()
    full.dbu = 0.001
    full.technology_name = I.TECHNOLOGY
    alltop = full.create_cell('ALL')
    x = y = rowh = 0
    for name, dev, p in cs:
        ly = db.Layout()
        ly.dbu = 0.001
        ly.technology_name = I.TECHNOLOGY
        top = ly.create_cell(name)
        pc = ly.create_cell(dev, I.LIBNAME, dict(p, doports=1))
        if pc is None:
            raise SystemExit('%s: PCell %s not found in library %s' % (name, dev, I.LIBNAME))
        top.insert(db.CellInstArray(pc.cell_index(), db.Trans()))
        top.flatten(True)
        ly.write(os.path.join(out, name + '.gds'))
        # the same flat cell into ALL
        c = full.create_cell(name)
        c.copy_tree(top)
        b = c.bbox()
        t = db.Trans(x * 1000 - b.left, y * 1000 - b.bottom)
        alltop.insert(db.CellInstArray(c.cell_index(), t))
        bb = b.transformed(t)
        bbs[name] = [bb.left, bb.bottom, bb.right, bb.top]
        w, h = b.width() / 1000.0, b.height() / 1000.0
        x += w + 10
        rowh = max(rowh, h)
        if x > 300:
            x, y, rowh = 0, y + rowh + 10, 0
    full.write(os.path.join(out, 'ALL.gds'))
    with open(os.path.join(out, 'bboxes.txt'), 'w') as f:
        for n, b in bbs.items():
            f.write('%s %d %d %d %d\n' % (n, *b))
    return bbs


# markers above GDS layer 255 that the Magic generators cannot write (ics55.tech has no type for
# them; PSUB / HRPBLK are written remapped and converted back): not compared when the Magic GDS
# lacks them (the spiral inductor's INDALL and DMYBLK)
MAGIC_UNWRITTEN = {(302, 12), (359, 12)}


def xor(out, name):
    """'identical' or a list of differences against the Magic GDS; None if no reference"""
    import klayout.db as db
    ref = os.path.join(out, 'magic', name + '.gds')
    if not os.path.exists(ref):
        return None
    a, b = db.Layout(), db.Layout()
    a.read(os.path.join(out, name + '.gds'))
    b.read(ref)
    ta, tb = a.top_cell(), b.top_cell()
    infos = set()
    for ly in (a, b):
        for li in ly.layer_indexes():
            infos.add((ly.get_info(li).layer, ly.get_info(li).datatype))
    inb = set((b.get_info(li).layer, b.get_info(li).datatype) for li in b.layer_indexes())
    diff = []
    for L, d in sorted(infos):
        if (L, d) in MAGIC_UNWRITTEN and (L, d) not in inb:
            continue
        ra = db.Region(ta.begin_shapes_rec(a.layer(L, d)))
        rb = db.Region(tb.begin_shapes_rec(b.layer(L, d)))
        x = ra ^ rb
        if not x.is_empty():
            diff.append('%d/%d:%d' % (L, d, x.area()))

    def texts(ly, t):
        return sorted((s.text.string, ly.get_info(li).layer, ly.get_info(li).datatype, s.text.x, s.text.y)
                      for li in ly.layer_indexes() for s in t.shapes(li).each() if s.is_text())
    la, lb = texts(a, ta), texts(b, tb)
    if la != lb:
        diff.append('labels %s != %s' % (la, lb))
    return diff or 'identical'


def write_cdl(out, name, dev, p):
    import ics55_pycell_lib as I
    from ics55_pycell_lib import netlist as N
    from ics55_pycell_lib.pcells import all_devices
    from ics55_pycell_lib import extra2
    kind, dflt, check, _ = all_devices()[dev]
    q = check(dev, dict(dflt(dev), **dict(p, doports=1)))
    line = N.instance(dev, q, '0', None, 'cdl')
    if line is None:
        return None
    ports = N.pins(dev, q)
    with open(os.path.join(out, name + '.cdl'), 'w') as f:
        if line.startswith("X"):  # device of the LVS decks, empty stub for the CDL readers
            sub = dev if dev in extra2.DEVICES else line.split()[3]
            f.write('.SUBCKT %s %s\n.ENDS\n' % (sub, extra2.stub(dev) if dev in extra2.DEVICES
                                                  else ('PLUS MINUS' if sub.startswith('mom') else 'POS NEG')))
        f.write(N.subckt(dev, q, name, 'cdl'))
    return line


def attribute(markers, bbs, res, key):
    for name in res:
        res[name][key] = {}
    other = {}
    for rule, cx, cy in markers:
        for name, (bx1, by1, bx2, by2) in bbs.items():
            if name in res and bx1 - 500 <= cx <= bx2 + 500 and by1 - 500 <= cy <= by2 + 500:
                d = res[name][key]
                d[rule] = d.get(rule, 0) + 1
                break
        else:
            other[rule] = other.get(rule, 0) + 1
    return other


def calibre_negative(out):
    """Calibre LVS of the negative variants written by the container run"""
    io = os.path.join(REPO, 'hacking', 'io_gen')
    neg = json.load(open(os.path.join(out, 'negative.json')))
    print('%-44s %-6s %-6s %-6s %s' % ('negative variant', 'expect', 'kl', 'cal', 'instance'))
    bad = 0
    for vn, d in neg.items():
        dd = os.path.join(out, 'callvs', vn)
        run(['bash', os.path.join(io, 'calibre_lvs.sh'), os.path.join(out, d['case'] + '.gds'), d['case'],
             os.path.join(out, vn + '.cdl'), dd], os.path.join(out, vn + '.cal_lvs.log'))
        rep = os.path.join(dd, 'lvs.rep')
        txt = open(rep, errors='replace').read() if os.path.exists(rep) else ''
        m = re.search(r'OVERALL COMPARISON RESULTS(.{0,600})', txt, re.S)
        d['calibre'] = 'match' if m and ' CORRECT ' in m.group(1) else 'FAIL'
        subprocess.run(['rm', '-rf', os.path.join(dd, 'svdb')])
        kn = known_neg(vn)
        bad += d.get('klayout') != d['calibre'] and not kn
        print('%-44s %-6s %-6s %-6s %s%s' % (vn, d['expect'], d.get('klayout', '-'), d['calibre'], d['line'],
                                             '  (known: KLayout deck)' if kn and d.get('klayout') != d['calibre'] else ''))
    json.dump(neg, open(os.path.join(out, 'negative.json'), 'w'), indent=1)
    print('%d of %d negative variants where KLayout and Calibre differ' % (bad, len(neg)))
    return bad


def calibre(out, lvs_all=False, negative=False):
    res = json.load(open(os.path.join(out, 'results.json')))
    io = os.path.join(REPO, 'hacking', 'io_gen')
    sys.path.insert(0, os.path.join(REPO, 'hacking', 'svrf2klayout'))
    import calibre_run as C
    bbs = {}
    for line in open(os.path.join(out, 'bboxes.txt')):
        n, x1, y1, x2, y2 = line.split()
        bbs[n] = [int(x1), int(y1), int(x2), int(y2)]
    run([sys.executable, os.path.join(io, 'calibre_drc.py'), os.path.join(out, 'ALL.gds'), 'ALL',
         os.path.join(out, 'caldrc')], os.path.join(out, 'caldrc.log'))
    _, cal = C.parse_ascii_db(os.path.join(out, 'caldrc', 'cal', 'out.db'))
    markers = []
    for rule, geos in cal.items():
        if re.search(r'_D_\d|_DEN', rule):  # density: no fill around single devices
            continue
        for g in geos:
            xs = [p[0] for p in g[1]] if g[0] == 'p' else [e[0] for e in g[1]]
            ys = [p[1] for p in g[1]] if g[0] == 'p' else [e[1] for e in g[1]]
            markers.append((rule, sum(xs) / len(xs), sum(ys) / len(ys)))
    other = attribute(markers, bbs, res, 'calibre_drc')
    for name, r in res.items():
        if r.get('klayout_lvs') in (None, 'n/a') or (not lvs_all and re.search(r'_s\d+$', name)):
            r['calibre_lvs'] = 'n/a'
            continue
        d = os.path.join(out, 'callvs', name)
        run(['bash', os.path.join(io, 'calibre_lvs.sh'), os.path.join(out, name + '.gds'), name,
             os.path.join(out, name + '.cdl'), d], os.path.join(out, name + '.cal_lvs.log'))
        rep = os.path.join(d, 'lvs.rep')
        txt = open(rep, errors='replace').read() if os.path.exists(rep) else ''
        m = re.search(r'OVERALL COMPARISON RESULTS(.{0,600})', txt, re.S)
        r['calibre_lvs'] = 'match' if m and ' CORRECT ' in m.group(1) else 'FAIL'
        subprocess.run(['rm', '-rf', os.path.join(d, 'svdb')])
    json.dump(res, open(os.path.join(out, 'results.json'), 'w'), indent=1)
    bad = 0
    print('%-32s %-7s %s' % ('case', 'cal_lvs', 'calibre_drc'))
    for name, r in res.items():
        kn = known_param(r['dev'], r['params'])
        cd = {k: v for k, v in r['calibre_drc'].items() if k not in kn}
        r['calibre_drc_known'] = {k: v for k, v in r['calibre_drc'].items() if k in kn}
        fail = bool(cd) or r['calibre_lvs'] == 'FAIL'
        bad += fail
        print('%-32s %-7s %s' % (name, r['calibre_lvs'], (','.join('%s:%d' % x for x in cd.items()) or '0') +
                                 ''.join(' (known %s:%d)' % x for x in r['calibre_drc_known'].items())))
    json.dump(res, open(os.path.join(out, 'results.json'), 'w'), indent=1)
    if other:
        print('Calibre markers outside the cases: %s' % other)
    print('%d of %d cases with Calibre findings' % (bad, len(res)))
    if negative:
        bad += calibre_negative(out)
    sys.exit(1 if bad else 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', required=True)
    ap.add_argument('--cases')
    ap.add_argument('--sweep', type=int, default=0, help='add N random cases per device')
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--no-magic', action='store_true', help='skip the Magic reference (no XOR)')
    ap.add_argument('--no-klayout', action='store_true', help='skip KLayout DRC / LVS')
    ap.add_argument('--calibre', action='store_true')
    ap.add_argument('--calibre-all', action='store_true', help='Calibre LVS of the sweep cases too')
    ap.add_argument('--negative', action='store_true', help='negative / tolerance LVS tests (see above)')
    ap.add_argument('--lvs', default=LVS, help='KLayout LVS deck (default: the installed ics55.lvs)')
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    if a.calibre:
        return calibre(out, a.calibre_all, a.negative)
    os.makedirs(out, exist_ok=True)
    cs = all_cases(a)

    # 1. Magic reference drawings (only devices the Magic generators have)
    if not a.no_magic:
        cmd = [sys.executable, os.path.join(REPO, 'hacking', 'magic', 'testing', 'devices_test.py'),
               '--out', os.path.join(out, 'magic'), '--no-klayout', '--no-magic-drc',
               '--sweep', str(a.sweep), '--seed', str(a.seed)]
        if a.cases:
            cmd += ['--cases', a.cases]
        run(cmd, os.path.join(out, 'magic.log'))

    # 2. PCells through the library
    bbs = draw(out, cs)
    res = {name: {'dev': dev, 'params': p} for name, dev, p in cs}
    for name, dev, p in cs:
        res[name]['xor_magic'] = xor(out, name)
        res[name]['cdl'] = write_cdl(out, name, dev, p)

    if not a.no_klayout:
        # 3. KLayout DRC of ALL
        rep = os.path.join(out, 'kl_drc.lyrdb')
        run(['klayout', '-b', '-r', DRC, '-rd', 'input=' + os.path.join(out, 'ALL.gds'), '-rd',
             'report=' + rep, '-rd', 'topcell=ALL', '-rd', 'flat=1', '-rd', 'IO=1825',
             '-rd', 'densityRules=False', '-rd', 'chip_level=off'], os.path.join(out, 'kl_drc.log'))
        import klayout.db  # noqa: F401
        import klayout.rdb as rdb
        db = rdb.ReportDatabase('')
        db.load(rep)
        markers = []
        for item in db.each_item():
            cat = db.category_by_id(item.category_id()).name()
            for v in item.each_value():
                bb = None
                for kind in ('polygon', 'edge_pair', 'edge', 'box'):
                    if getattr(v, 'is_' + kind)():
                        bb = getattr(v, kind)().bbox()
                        break
                if bb is not None:
                    markers.append((cat, bb.center().x * 1000, bb.center().y * 1000))
                break
        other = attribute(markers, bbs, res, 'klayout_drc')
        if other:
            print('KLayout markers outside the cases: %s' % other)
        # 4. KLayout LVS per case
        for name, dev, p in cs:
            if res[name]['cdl'] is None:
                res[name]['klayout_lvs'] = 'n/a'
                continue
            lvsdb = os.path.join(out, name + '.lvsdb')
            log = os.path.join(out, name + '.kl_lvs.log')
            run(['klayout', '-b', '-r', a.lvs, '-rd', 'input=' + os.path.join(out, name + '.gds'), '-rd',
                 'schematic=' + os.path.join(out, name + '.cdl'), '-rd', 'topcell=' + name, '-rd',
                 'report=' + lvsdb, '-rd', 'IO=TGOX_25'], log)
            res[name]['klayout_lvs'] = 'match' if lvs_ok(log) else 'FAIL'
            if res[name]['klayout_lvs'] == 'FAIL' and known_lvs(res[name]['dev'], res[name]['params']):
                res[name]['klayout_lvs'] = 'known'   # deck limitation, Calibre matches (see KNOWN_LVS)
        if a.negative:
            neg = write_negatives(out, cs, res)
            for vn, d in neg.items():
                log = os.path.join(out, vn + '.kl_lvs.log')
                run(['klayout', '-b', '-r', a.lvs, '-rd', 'input=' + os.path.join(out, d['case'] + '.gds'), '-rd',
                     'schematic=' + os.path.join(out, vn + '.cdl'), '-rd', 'topcell=' + d['case'], '-rd',
                     'report=' + os.path.join(out, vn + '.lvsdb'), '-rd', 'IO=TGOX_25'], log)
                d['klayout'] = 'match' if lvs_ok(log) else 'FAIL'
            json.dump(neg, open(os.path.join(out, 'negative.json'), 'w'), indent=1)
            print('%-44s %-6s %-6s %s' % ('negative variant', 'expect', 'kl', 'instance'))
            for vn, d in neg.items():
                print('%-44s %-6s %-6s %s' % (vn, d['expect'], d['klayout'], d['line']))

    json.dump(res, open(os.path.join(out, 'results.json'), 'w'), indent=1)
    bad = 0
    print('%-32s %-9s %-6s %s' % ('case', 'xor', 'kl_lvs', 'klayout_drc'))
    for name, r in res.items():
        kd = r.get('klayout_drc', {})
        known = globals()['known'](r['dev'], r['params'])
        r['klayout_drc_known'] = {k: v for k, v in kd.items() if k in known}
        kd = {k: v for k, v in kd.items() if k not in known}
        x = r['xor_magic']
        xs = 'n/a' if x is None else ('same' if x == 'identical' else 'DIFF')
        fail = xs == 'DIFF' or r.get('klayout_lvs') == 'FAIL' or kd
        bad += bool(fail)
        print('%-32s %-9s %-6s %s' % (name, xs, r.get('klayout_lvs', '-'),
                                      (','.join('%s:%d' % y for y in kd.items()) or '0') +
                                      ''.join(' (known %s:%d)' % y for y in r['klayout_drc_known'].items())))
        if xs == 'DIFF':
            print('    %s' % '; '.join(x)[:400])
    json.dump(res, open(os.path.join(out, 'results.json'), 'w'), indent=1)
    print('%d of %d cases with findings' % (bad, len(res)))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
