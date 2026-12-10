#!/usr/bin/env python3
"""Regression of the Magic device generators (libs.tech/magic/ics55.tcl).

Every test case is drawn with the generator (ports on), then
  - Magic extraction (ext2spice lvs) is compared with netgen against a reference netlist
    written from the case parameters (device type, total W / L, diode area / perimeter);
  - all cases are placed in one cell ALL; its GDS (converted back to the vendor layer
    numbers, magic_gds.py --to-vendor) is checked with Magic DRC (every style, exemptions,
    as ICS55.MagicDRC; drc_gds.py) and with the full KLayout DRC deck (ics55.drc, IO=1825
    as LibreLane with ics55io, no density rules); markers are attributed to the cases;
  - KLayout LVS (ics55.lvs, IO=TGOX_25) of each case GDS against a hand-written CDL.
--calibre (on the host with Calibre, after a container run into the same DIR) adds the vendor
Calibre DRC of ALL (hacking/io_gen/calibre_drc.py, IO=1825; density rules ignored) and Calibre
LVS of each case (hacking/io_gen/calibre_lvs.sh, IO=TGOX_25).

Usage (inside the asic-all container, repo root):
  python3 hacking/magic/testing/devices_test.py --out DIR [--cases REGEX] [--no-klayout]
  . 616cad; python3 hacking/magic/testing/devices_test.py --out DIR --calibre
Output: DIR/results.json and a table. Exit 1 if a case fails a check.
"""

import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
TECH = os.path.join(REPO, 'icsprout55', 'libs.tech')
RC = os.path.join(TECH, 'magic', 'ics55.magicrc')
SETUP = os.path.join(TECH, 'netgen', 'ics55_setup.tcl')
DRC = os.path.join(TECH, 'klayout', 'tech', 'ics55.drc')
LVS = os.path.join(TECH, 'klayout', 'tech', 'ics55.lvs')
sys.path.insert(0, os.path.join(HERE, '..'))
from magic_gds import convert  # noqa: E402  (shim of the plugin's magic_gds.py, no librelane)
sys.path.insert(0, os.path.join(TECH, 'librelane'))

CORE_N = ['nm1p2_svt_lp', 'nm1p2_lvt_lp', 'nm1p2_hvt_lp']
CORE_P = ['pm1p2_svt_lp', 'pm1p2_lvt_lp', 'pm1p2_hvt_lp']
MIN = {  # lmin, wmin (per finger) of ics55.tcl
    'nm1p2_svt_lp': (0.06, 0.12), 'nm1p2_lvt_lp': (0.06, 0.12), 'nm1p2_hvt_lp': (0.06, 0.12),
    'pm1p2_svt_lp': (0.06, 0.12), 'pm1p2_lvt_lp': (0.06, 0.12), 'pm1p2_hvt_lp': (0.06, 0.12),
    'nnat1p2_lp': (0.7, 0.5), 'nm2p5_lp': (0.28, 0.21), 'pm2p5_lp': (0.28, 0.21),
    'nnat2p5_lp': (2.0, 0.5), 'nmod3p3_lp': (0.5, 0.21), 'pmod3p3_lp': (0.4, 0.21),
    'nnatod3p3_lp': (2.0, 0.5)}
DIODES = ['dio_1p2_np_pw_lp', 'dio_1p2_np_pw_lvt_lp', 'dio_1p2_np_pw_hvt_lp', 'dio_1p2_pp_nw_lp',
          'dio_1p2_pp_nw_lvt_lp', 'dio_1p2_pp_nw_hvt_lp', 'dio_2p5_np_pw_lp', 'dio_2p5_pp_nw_lp']
RES = {'re_npo_2t': (0.4, 0.4), 're_ppo_2t': (0.4, 0.4), 're_npo_sab_2t': (0.4, 0.42),
       're_ppo_sab_2t': (0.4, 0.42), 're_hrpo_2t': (2.0, 1.4),
       're_m1_2t': (0.09, 0.09), 're_m2_2t': (0.1, 0.1), 're_m3_2t': (0.1, 0.1),
       're_m4_2t': (0.1, 0.1), 're_m5_2t': (0.1, 0.1), 're_tm2_2t': (0.4, 0.4)}

# second set (no Magic extraction: layout only, polygon-compared with the KLayout PCells): deep N-well /
# N-well / native diodes, vertical BJTs, varactors (min w = l of the area defining box)
DIO2 = {'dio_1p2_np_psub_nt_lp': 0.5, 'dio_2p5_np_psub_nt_lp': 0.5, 'dio_1p2_nw_psub_lp': 1.0,
        'dio_1p2_dnw_psub_lp': 3.0, 'dio_1p2_pw_dnw_lp': 1.5, 'dio_1p2_np_pw_dnw_lp': 0.5}
BJTS = ['%s%s_%dx_lp' % (t, v, e) for t in ('vnpn', 'vpnp') for v in ('1p2', '2p5') for e in (2, 5, 10)]
VARS = {'var1p2_npd_nw_lp': 0.15, 'var2p5_npd_nw_lp': 0.5}
# RF devices (rf.py of the PCell library, adapted from Yan Lu's Apache-2.0 PCells): the RF MOS layout
# extracts as the core MOS (netgen / LVS against that model), the spiral inductor is layout only (no
# inductor device in the Magic tech, the netgen setup or the vendor LVS deck)
RFMOS = {'nm1p2_svt_rf': 'nm1p2_svt_lp', 'nm1p2_lvt_rf': 'nm1p2_lvt_lp', 'nm1p2_hvt_rf': 'nm1p2_hvt_lp',
         'pm1p2_svt_rf': 'pm1p2_svt_lp', 'pm1p2_lvt_rf': 'pm1p2_lvt_lp', 'pm1p2_hvt_rf': 'pm1p2_hvt_lp'}
INDS = ['ind_tm2']
LAYOUT_ONLY = set(DIO2) | set(BJTS) | set(VARS) | set(INDS)


# KLayout DRC findings that Calibre does not report on the same layout (deck translation
# differences, checked with hacking/io_gen/calibre_drc.py): listed, not counted as failures.
KNOWN_KLAYOUT = {
    # PP into SAB exactly 0.30 (HRP_O_1 asks for 0.30, HRP_R_1 allows at most 0.30 into the
    # HRPBLK): Calibre clean, KLayout flags the 0.30 (its "<= 0.3" edge check)
    're_hrpo_2t': {'HRP_O_1'},
}


def cases():
    c = []
    for d, (lmin, wmin) in MIN.items():
        c.append(('%s_min' % d, d, dict(w=wmin, l=lmin)))
    for d in CORE_N + CORE_P:
        c.append(('%s_nf4' % d, d, dict(w=2.0, l=0.1, nf=4)))
    c += [
        ('nm1p2_svt_lp_m2', 'nm1p2_svt_lp', dict(w=1.0, l=0.06, nf=2, m=2)),
        ('nm1p2_svt_lp_bot', 'nm1p2_svt_lp', dict(w=0.6, l=0.06, nf=3, gc='bottom')),
        ('pm1p2_svt_lp_bot', 'pm1p2_svt_lp', dict(w=1.2, l=0.2, nf=2, gc='bottom')),
        ('nm1p2_svt_lp_long', 'nm1p2_svt_lp', dict(w=0.5, l=5.0)),
        ('nm1p2_svt_lp_wide', 'nm1p2_svt_lp', dict(w=20.0, l=0.5, nf=2)),
        ('nm1p2_svt_lp_nosd', 'nm1p2_svt_lp', dict(w=0.5, l=0.06, sdconn=0)),
        ('nm2p5_lp_nf2', 'nm2p5_lp', dict(w=2.0, l=0.5, nf=2)),
        ('pm2p5_lp_nf2', 'pm2p5_lp', dict(w=2.0, l=0.5, nf=2)),
        ('nmod3p3_lp_nf3', 'nmod3p3_lp', dict(w=3.0, l=0.6, nf=3)),
        ('pmod3p3_lp_nf2', 'pmod3p3_lp', dict(w=2.0, l=0.5, nf=2)),
        ('nnat1p2_lp_nf2', 'nnat1p2_lp', dict(w=2.0, l=1.0, nf=2)),
    ]
    for d in DIODES:
        c.append(('%s_min' % d, d, dict(w=0.12, l=0.32)))
        c.append(('%s_2x2' % d, d, dict(w=2.0, l=2.0)))
    for d, (wmin, lmin) in RES.items():
        c.append(('%s_min' % d, d, dict(w=wmin, l=lmin)))
        c.append(('%s_5x' % d, d, dict(w=max(1.0, wmin), l=10.0)))
        if d.startswith('re_m') or d.startswith('re_tm'):
            c.append(('%s_long' % d, d, dict(w=wmin, l=50.0)))
    c.append(('re_ppo_sab_2t_guard', 're_ppo_sab_2t', dict(w=1.0, l=4.0, guard=1)))
    for d, mn in DIO2.items():
        c.append(('%s_min' % d, d, dict(w=mn, l=mn)))
        c.append(('%s_big' % d, d, dict(w=mn + 1.5, l=mn + 3.0)))
    for d in BJTS:
        c.append(('bjt_' + d, d, {}))
    for d, lmin in VARS.items():
        c.append(('%s_min' % d, d, dict(wr=1.0, lr=lmin, nf=1)))
        c.append(('%s_nf4' % d, d, dict(wr=2.0, lr=0.5 if lmin < 0.5 else 1.0, nf=4)))
    for d in RFMOS:
        c.append(('%s_min' % d, d, dict(w=0.12, l=0.06)))
    c += [
        ('nm1p2_svt_rf_nf4', 'nm1p2_svt_rf', dict(w=8.0, l=0.06, nf=4)),
        ('pm1p2_svt_rf_nf4', 'pm1p2_svt_rf', dict(w=8.0, l=0.06, nf=4)),
        ('nm1p2_svt_rf_both', 'nm1p2_svt_rf', dict(w=3.0, l=0.1, nf=3, gc='both', sdswap=1)),
        ('pm1p2_lvt_rf_both', 'pm1p2_lvt_rf', dict(w=4.0, l=0.065, nf=2, gc='both')),
        ('nm1p2_hvt_rf_long', 'nm1p2_hvt_rf', dict(w=2.0, l=1.0, nf=2, sdswap=1)),
        ('nm1p2_svt_rf_wide', 'nm1p2_svt_rf', dict(w=40.0, l=0.12, nf=8)),
        ('ind_tm2_min', 'ind_tm2', dict()),
        ('ind_tm2_2p25', 'ind_tm2', dict(nt=2.25)),
        ('ind_tm2_2p5', 'ind_tm2', dict(nt=2.5, w=6.0, s=2.0, dout=150.0, pgsw=0.5, pgss=0.5)),
        ('ind_tm2_2p75_nopgs', 'ind_tm2', dict(nt=2.75, pgs=0)),
        ('ind_tm2_3_thin', 'ind_tm2', dict(nt=3.0, w=0.4, s=0.5, pgsw=0.3, pgss=0.3)),
        ('ind_tm2_wide', 'ind_tm2', dict(nt=2.0, w=10.0, s=3.0, dout=140.0, pgsw=2.0, pgss=1.5)),
    ]
    for d in ['ptap', 'ntap', 'pguard', 'nguard']:
        c.append(('%s' % d, d, dict(w=1.0, l=1.0)))
        c.append(('%s_mv' % d, d, dict(w=1.0, l=1.0, mv=1)))
    return c


def sweep(n, seed):
    """n random cases per device (seeded): MOS w / l / nf / m / gc / sdconn, diode and
    resistor w / l, inside the ranges the generators accept."""
    import random
    rnd = random.Random(seed)
    c = []

    def r(a, b):
        return snap(a * (b / a) ** rnd.random())  # log uniform
    for i in range(n):
        for d, (lmin, wmin) in MIN.items():
            nf = rnd.choice([1, 1, 2, 3, 4, 6, 8])
            c.append(('%s_s%d' % (d, i), d, dict(w=snap(nf * r(wmin, 5.0)), l=r(lmin, max(2.0, 3 * lmin)),
                                                 nf=nf, m=rnd.choice([1, 1, 2]),
                                                 gc=rnd.choice(['top', 'bottom']),
                                                 sdconn=rnd.choice([0, 1, 1]))))
            p = c[-1][2]
            if p['nf'] * p['m'] > 1:
                p['sdconn'] = 1  # without the bars the fingers stay separate devices
        for d in DIODES:
            c.append(('%s_s%d' % (d, i), d, dict(w=r(0.12, 10.0), l=r(0.32, 10.0))))
        for d, (wmin, lmin) in RES.items():
            c.append(('%s_s%d' % (d, i), d, dict(w=r(wmin, 5.0), l=r(lmin, 50.0))))
    return c


def snap(x):
    return round(round(x / 0.005) * 0.005, 3)


def reference(dev, p):
    """(ports, spice lines, cdl lines) or None (no device)."""
    if dev in LAYOUT_ONLY:
        return None
    if dev in MIN or dev in RFMOS:
        model = RFMOS.get(dev, dev)
        lmin, wmin = MIN[model]
        nf = int(p.get('nf', 1))
        m = int(p.get('m', 1))
        fw = max(wmin, snap(int(p['w'] / nf / 0.005 + 1e-6) * 0.005))
        w = fw * nf * m
        l = max(lmin, p['l'])
        sp = ['X0 D G S B %s w=%gu l=%gu' % (model, w, l)]
        cdl = ['M0 D G S B %s W=%gu L=%gu' % (model, w, l)]
        return ['D', 'G', 'S', 'B'], sp, cdl
    if dev in DIODES:
        w, l = p['w'], p['l']
        a, pj = w * l, 2 * (w + l)
        sp = ['D0 PLUS MINUS %s area=%gp pj=%gu' % (dev, a, pj)]
        cdl = ['D0 PLUS MINUS %s AREA=%gp PJ=%gu' % (dev, a, pj)]
        return ['PLUS', 'MINUS'], sp, cdl
    if dev in RES:
        w, l = p['w'], p['l']
        if 'sab' in dev or 'hrpo' in dev:
            # SAB_A_1: the generator lengthens the SAB to 0.8 um2
            sw = w + (0.44 if 'hrpo' in dev else 0.42)
            l = max(l, snap(-(-0.8 // (sw * 0.005)) * 0.005) if sw * l < 0.8 else l)
        sp = ['X0 PLUS MINUS %s w=%gu l=%gu' % (dev, w, l)]
        cdl = ['X0 PLUS MINUS %s W=%gu L=%gu' % (dev, w, l)]
        ports = ['PLUS', 'MINUS'] + (['SUB'] if p.get('guard') else [])
        return ports, sp, cdl
    return None


def run(cmd, log, cwd=None, check=False):
    with open(log, 'w') as lf:
        r = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, cwd=cwd)
    if check and r.returncode:
        raise SystemExit('failed: %s (see %s)' % (' '.join(cmd), log))
    return r.returncode


def tcl_dict(p):
    return ' '.join('%s %s' % (k, v) for k, v in p.items())


def calibre(out):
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
    other = {}
    for name in res:
        res[name]['calibre_drc'] = {}
    for rule, geos in cal.items():
        if re.search(r'_D_\d|_DEN', rule):  # density: no fill around single devices
            continue
        for g in geos:
            xs = [p[0] for p in g[1]] if g[0] == 'p' else [e[0] for e in g[1]]
            ys = [p[1] for p in g[1]] if g[0] == 'p' else [e[1] for e in g[1]]
            cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
            for name, (bx1, by1, bx2, by2) in bbs.items():
                if name in res and bx1 - 500 <= cx <= bx2 + 500 and by1 - 500 <= cy <= by2 + 500:
                    cd = res[name]['calibre_drc']
                    cd[rule] = cd.get(rule, 0) + 1
                    break
            else:
                other[rule] = other.get(rule, 0) + 1
    for name, r in res.items():
        if r.get('netgen') in (None, 'n/a'):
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
    print('%-30s %-7s %s' % ('case', 'cal_lvs', 'calibre_drc'))
    for name, r in res.items():
        cd = r['calibre_drc']
        bad += bool(cd) or r['calibre_lvs'] == 'FAIL'
        print('%-30s %-7s %s' % (name, r['calibre_lvs'], ','.join('%s:%d' % x for x in cd.items()) or '0'))
    if other:
        print('Calibre markers outside the cases: %s' % other)
    print('%d of %d cases with Calibre findings' % (bad, len(res)))
    sys.exit(1 if bad else 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', required=True)
    ap.add_argument('--cases')
    ap.add_argument('--no-klayout', action='store_true')
    ap.add_argument('--no-magic-drc', action='store_true')
    ap.add_argument('--calibre', action='store_true')
    ap.add_argument('--sweep', type=int, default=0, help='add N random cases per device')
    ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    if a.calibre:
        return calibre(os.path.abspath(a.out))
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    cs = cases() + sweep(a.sweep, a.seed)
    cs = [c for c in cs if not a.cases or re.search(a.cases, c[0])]

    # 1. draw, extract, place in ALL
    tcl = os.path.join(out, 'draw.tcl')
    with open(tcl, 'w') as f:
        f.write('set bbs {}\n')
        for name, dev, p in cs:
            f.write('load %s\nics55::draw %s %s doports 1\nselect top cell\n' % (name, dev, tcl_dict(p)))
            f.write('extract do local\nextract all\next2spice lvs\next2spice -o %s.spice\n' % name)
            f.write('gds write %s.mag.gds\n' % name)
        f.write('load ALL\nset x 0\nset y 0\nset rowh 0\n')
        f.write('foreach c {%s} {\n' % ' '.join(c[0] for c in cs))
        f.write('  box values ${x}um ${y}um ${x}um ${y}um\n  getcell $c\n'
                '  set b [box values]\n'
                '  lappend bbs [list $c {*}$b]\n'
                '  set w [expr {([lindex $b 2] - [lindex $b 0]) / 1000.0}]\n'
                '  set h [expr {([lindex $b 3] - [lindex $b 1]) / 1000.0}]\n'
                '  set x [expr {$x + $w + 10}]\n  set rowh [expr {max($rowh, $h)}]\n'
                '  if {$x > 300} {set x 0; set y [expr {$y + $rowh + 10}]; set rowh 0}\n}\n')
        f.write('set fo [open bboxes.txt w]\nforeach b $bbs {puts $fo $b}\nclose $fo\n')
        f.write('gds write ALL.mag.gds\nquit -noprompt\n')
    run(['magic', '-dnull', '-noconsole', '-rcfile', RC, tcl], os.path.join(out, 'draw.log'), cwd=out,
        check=True)
    bbs = {}
    for line in open(os.path.join(out, 'bboxes.txt')):
        n, x1, y1, x2, y2 = line.split()
        bbs[n] = [int(x1), int(y1), int(x2), int(y2)]  # nm
    for name, _, _ in cs:
        convert(os.path.join(out, name + '.mag.gds'), os.path.join(out, name + '.gds'), True)
    convert(os.path.join(out, 'ALL.mag.gds'), os.path.join(out, 'ALL.gds'), True)

    res = {name: {'dev': dev, 'params': p} for name, dev, p in cs}

    # 2. netgen per case
    for name, dev, p in cs:
        ref = reference(dev, p)
        r = res[name]
        if ref is None:
            r['netgen'] = 'n/a'
            continue
        ports, sp, cdl = ref
        with open(os.path.join(out, name + '.ref.spice'), 'w') as f:
            f.write('.subckt %s %s\n%s\n.ends\n' % (name, ' '.join(ports), '\n'.join(sp)))
        with open(os.path.join(out, name + '.cdl'), 'w') as f:
            if dev in RES:  # device of the LVS decks, empty stub for the CDL reader (Calibre)
                f.write('.SUBCKT %s POS NEG\n.ENDS\n' % dev)
            f.write('.SUBCKT %s %s\n%s\n.ENDS\n' % (name, ' '.join(ports), '\n'.join(cdl)))
        rep = os.path.join(out, name + '.netgen.out')
        run(['netgen', '-batch', 'lvs', '%s.spice %s' % (name, name), '%s.ref.spice %s' % (name, name),
             SETUP, rep], os.path.join(out, name + '.netgen.log'), cwd=out)
        txt = open(rep).read() if os.path.exists(rep) else ''
        r['netgen'] = 'match' if 'Circuits match uniquely' in txt and 'Property errors' not in txt \
            else 'FAIL'
        r['extracted'] = [l.strip() for l in open(os.path.join(out, name + '.spice'))
                          if re.match(r'^[XDRM]', l)]

    # 3. Magic DRC of ALL (all styles, exemptions)
    if not a.no_magic_drc:
        run([sys.executable, os.path.join(HERE, 'drc_gds.py'), os.path.join(out, 'ALL.gds'), '--out',
             os.path.join(out, 'mdrc'), '--top', 'ALL', '--no-klayout'], os.path.join(out, 'mdrc.log'))
        from librelane_plugin_ics55.magic_drc import apply_waivers, read_raw, rule_of
        sys.path.insert(0, HERE)
        import drc_diff as D
        kept, _ = apply_waivers(read_raw(os.path.join(out, 'mdrc', 'magic.raw')), D.WAIVERS,
                                os.path.join(out, 'ALL.gds'), 'ALL')
        for name in res:
            res[name]['magic_drc'] = {}
        for st, why, (x1, y1, x2, y2) in kept:
            cx, cy = (x1 + x2) * 500, (y1 + y2) * 500
            for name, (bx1, by1, bx2, by2) in bbs.items():
                if bx1 - 500 <= cx <= bx2 + 500 and by1 - 500 <= cy <= by2 + 500:
                    md = res[name]['magic_drc']
                    md[rule_of(why)] = md.get(rule_of(why), 0) + 1

    if not a.no_klayout:
        # 4. KLayout DRC of ALL
        rep = os.path.join(out, 'kl_drc.lyrdb')
        run(['klayout', '-b', '-r', DRC, '-rd', 'input=' + os.path.join(out, 'ALL.gds'), '-rd',
             'report=' + rep, '-rd', 'topcell=ALL', '-rd', 'flat=1', '-rd', 'IO=1825',
             '-rd', 'densityRules=False', '-rd', 'chip_level=off'], os.path.join(out, 'kl_drc.log'))
        import klayout.db  # noqa: F401 (binds the value types)
        import klayout.rdb as rdb
        db = rdb.ReportDatabase('')
        db.load(rep)
        for name in res:
            res[name]['klayout_drc'] = {}
        dbu = 0.001
        for item in db.each_item():
            cat = db.category_by_id(item.category_id()).name()
            for v in item.each_value():
                bb = None
                for kind in ('polygon', 'edge_pair', 'edge', 'box'):
                    if getattr(v, 'is_' + kind)():
                        bb = getattr(v, kind)().bbox()
                        break
                if bb is None:
                    continue
                cx, cy = bb.center().x * 1000, bb.center().y * 1000
                for name, (bx1, by1, bx2, by2) in bbs.items():
                    if bx1 - 500 <= cx <= bx2 + 500 and by1 - 500 <= cy <= by2 + 500:
                        kd = res[name]['klayout_drc']
                        kd[cat] = kd.get(cat, 0) + 1
                break
        # 5. KLayout LVS per case
        for name, dev, p in cs:
            if res[name]['netgen'] == 'n/a':
                res[name]['klayout_lvs'] = 'n/a'
                continue
            lvsdb = os.path.join(out, name + '.lvsdb')
            log = os.path.join(out, name + '.kl_lvs.log')
            run(['klayout', '-b', '-r', LVS, '-rd', 'input=' + os.path.join(out, name + '.gds'), '-rd',
                 'schematic=' + os.path.join(out, name + '.cdl'), '-rd', 'topcell=' + name, '-rd',
                 'report=' + lvsdb, '-rd', 'IO=TGOX_25'], log)
            txt = open(log).read()
            ok = re.search(r'(?i)netlists match|LVS[^\n]*(passed|clean|match)', txt) and \
                not re.search(r"(?i)don't match|do not match|mismatch", txt)
            res[name]['klayout_lvs'] = 'match' if ok else 'FAIL'

    json.dump(res, open(os.path.join(out, 'results.json'), 'w'), indent=1)
    bad = 0
    print('%-30s %-6s %-6s %-30s %s' % ('case', 'netgen', 'kl_lvs', 'magic_drc', 'klayout_drc'))
    for name, r in res.items():
        md = r.get('magic_drc', {})
        kd = r.get('klayout_drc', {})
        known = KNOWN_KLAYOUT.get(r['dev'], set())
        r['klayout_drc_known'] = {k: v for k, v in kd.items() if k in known}
        kd = {k: v for k, v in kd.items() if k not in known}
        fail = r.get('netgen') == 'FAIL' or r.get('klayout_lvs') == 'FAIL' or md or kd
        bad += bool(fail)
        print('%-30s %-6s %-6s %-30s %s' % (name, r.get('netgen'), r.get('klayout_lvs', '-'),
                                            ','.join('%s:%d' % x for x in md.items()) or '0',
                                            (','.join('%s:%d' % x for x in kd.items()) or '0') +
                                            ''.join(' (known %s:%d)' % x for x in r['klayout_drc_known'].items())))
    print('%d of %d cases with findings' % (bad, len(res)))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
