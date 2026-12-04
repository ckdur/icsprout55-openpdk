#!/usr/bin/env python3
"""Check the ICS55 xschem device symbols (libs.tech/xschem/ics55_pr) against the layout
generators and the ngspice models.

  python3 hacking/xschem/check_symbols.py --out DIR [--keep-going]

Runs in the tools container (xschem, ngspice). Checks:

1. consistency: every KLayout PCell device (and every Magic generator device) has a symbol;
   the symbol parameters are the PCell parameters without the layout-only ones (gc, sdconn,
   guard, doports, mv), with the same defaults; the symbol pins are the PCell / Magic ports in
   the same order (MOS D G S B, PLUS MINUS, SUB / WELL); the Magic parameter dialogs ask for
   the same parameters.
2. netlist mapping: for several parameter sets per device, the instance line xschem writes
   (format and lvs_format) equals the one of ics55_pycell_lib.netlist (the netlist the PCells
   are verified with in KLayout / Calibre LVS), model, parameter names and values.
3. simulation: the xschem netlist and the reference netlist simulated side by side in one
   ngspice run must give identical terminal currents; plus physical checks against the model:
   MOS drain current sign (pin order), no gate current, m scales the current (x3), w is the
   total width (nf=2 at the same w gives about the same current, not twice); diodes conduct
   from PLUS to MINUS and scale with area; resistors R = V/I equals the model's
   rsh * (l*ra*0.9 - 2 dl) / (w*ra*0.9 - 2 dw); mom_2t C (AC) equals the model's cf / 2.

Exit status 1 on any failure. A report is written to DIR/report.txt.
"""

import argparse
import math
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_xschem as G  # noqa: E402

REPO = G.REPO
PDK = G.PDK_DEFAULT
XDIR = os.path.join(PDK, 'libs.tech', 'xschem')
SYMDIR = os.path.join(XDIR, 'ics55_pr')
RC = os.path.join(XDIR, 'xschemrc')
MODELS = os.path.join(PDK, 'libs.tech', 'ngspice', 'ICsprout_55LLULP1225_V1p1_hsp.lib')

UNITS = {'a': 1e-18, 'f': 1e-15, 'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'm': 1e-3, 'k': 1e3, 'meg': 1e6, 'g': 1e9}


def spice_num(v):
    v = v.strip().lower()
    m = re.match(r'^([-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?)(meg|[afpnumkg])?$', v)
    if not m:
        raise ValueError(v)
    return float(m.group(1)) * (UNITS[m.group(2)] if m.group(2) else 1.0)


def spice_eval(expr):
    """value of a numeric SPICE expression such as ' 1u * 2u ' or 2.5u"""
    e = expr.strip().strip("'").strip('{}')
    e = re.sub(r'(?<![\w.])((?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)(meg|[afpnumkgAFPNUMKG])?(?![\w.])',
               lambda m: repr(float(m.group(1)) * (UNITS[m.group(2).lower()] if m.group(2) else 1.0)), e)
    return float(eval(e, {'__builtins__': {}}, {}))


# ---------------------------------------------------------------------------------------
# symbol parsing
# ---------------------------------------------------------------------------------------

def read_symbol(path):
    txt = open(path).read()
    k = re.search(r'^K \{(.*?)\n\}\n', txt, re.M | re.S).group(1)

    def prop(name):
        m = re.search(r'(?:^|\n)%s="((?:[^"\\]|\\.)*)"' % name, k, re.S)
        return m.group(1).replace('\\"', '"') if m else None
    tpl = {}
    for t in (prop('template') or '').split():
        if '=' in t:
            a, b = t.split('=', 1)
            tpl[a] = b
    pins = []
    for m in re.finditer(r'^B 5 (\S+) (\S+) (\S+) (\S+) \{name=(\S+)', txt, re.M):
        x1, y1, x2, y2 = (float(m.group(i)) for i in range(1, 5))
        pins.append((m.group(5), (x1 + x2) / 2.0, (y1 + y2) / 2.0))
    return {'template': tpl, 'pins': pins, 'format': prop('format'), 'lvs_format': prop('lvs_format'),
            'type': re.search(r'type=(\S+)', k).group(1)}


def magic_devices():
    """{device: kind} and {kind: [dialog parameter names]} of libs.tech/magic/ics55.tcl"""
    tcl = open(os.path.join(PDK, 'libs.tech', 'magic', 'ics55.tcl')).read()
    devs = {}
    for arr, kind in (('mosdev', 'mos'), ('diodev', 'dio'), ('resdev', 'res'), ('mresdev', 'mres')):
        body = re.search(r'array set %s \{(.*?)\n\s*\}' % arr, tcl, re.S).group(1)
        for m in re.finditer(r'^\s*(\w+)\s+\{', body, re.M):
            devs[m.group(1)] = kind
    for d in ('ptap', 'ntap', 'pguard', 'nguard'):
        devs[d] = 'tap'
    dialogs = {}
    for m in re.finditer(r'proc ics55::(\w+)_dialog \{[^}]*\} \{(.*?)\n\}', tcl, re.S):
        names = re.findall(r'magic::add_(?:entry|checkbox|selectlist)\s+(\w+)', m.group(2))
        dialogs[m.group(1)] = [x for i, x in enumerate(names) if x not in names[:i]]
    return devs, dialogs


# ---------------------------------------------------------------------------------------
# test cases
# ---------------------------------------------------------------------------------------

def checked(lib, dev, kw):
    """PCell parameters of dev with kw applied, through the PCell check (um)"""
    devs = dict(lib.draw.DEVICES)
    devs.update(lib.extra.DEVICES)
    devs.update(lib.extra2.DEVICES)
    kind, dflt, chk, _ = devs[dev]
    p = dflt(dev)
    p.update(kw)
    return kind, chk(dev, p)


def cases(lib, dev, kind):
    t = lib.tech
    if kind == 'mos':
        d = t.MOSDEV[dev]
        w8, l2 = round(8 * d['wmin'], 3), round(2 * d['lmin'], 3)
        return [{}, dict(w=w8, l=l2, nf=1, m=1), dict(w=w8, l=l2, nf=2, m=1), dict(w=w8, l=l2, nf=2, m=3)]
    if kind == 'diode':
        mn = {'dio_1p2_dnw_psub_lp': 3.0, 'dio_1p2_pw_dnw_lp': 1.5}.get(dev, 1.0)   # minimum w / l
        return [{}, dict(w=mn, l=2 * mn), dict(w=2 * mn, l=2 * mn)]
    if kind in ('res', 'dres', 'nwres', 'mres', 'res3', 'alpa'):
        return [{}, dict(w=3.0, l=12.0)]
    if kind == 'var':
        return [{}, dict(wr=4.0, lr=1.0, nf=3)]
    if kind == 'mom3':
        return [{}, dict(lf=8.0, nf=20, bm=2, tm=3, shielding=2), dict(lf=8.0, nf=20, bm=1, tm=3, shielding=0)]
    if kind == 'mom':
        return [{}, dict(lf=8.0, nf=20, bm=2, tm=4)]
    return [{}]


def sym_values(kind, p):
    """symbol attribute values (SPICE units) of PCell parameters p"""
    out = {}
    for k, v in p.items():
        if k in G.LAYOUT_ONLY:
            continue
        if k in ('nf', 'm', 'bm', 'tm', 'shielding'):
            out[k] = '%d' % int(v)
        else:
            out[k] = '%gu' % float(v)
    return out


VNOM = {'core': 1.2, 'mv': 2.5}


# ---------------------------------------------------------------------------------------
# netlist line comparison
# ---------------------------------------------------------------------------------------

def parse_line(line):
    """(element letter, model, {param: value}) of an instance line; nets dropped"""
    toks = re.findall(r"\S+='[^']*'|\S+", line)
    el = toks[0][0].upper()
    params = {}
    pos = []
    for t in toks[1:]:
        if '=' in t:
            a, b = t.split('=', 1)
            params[a.lower()] = spice_eval(b)
        else:
            pos.append(t)
    return el, pos[-1].lower(), params, pos[:-1]


def same_line(a, b):
    ea, ma, pa, _ = parse_line(a)
    eb, mb, pb, _ = parse_line(b)
    if ea == 'M':       # xschem leaves out m=1 (lvs_format)
        pa.setdefault('m', 1.0)
        pb.setdefault('m', 1.0)
    if ea != eb or ma != mb or set(pa) != set(pb):
        return False
    return all(abs(pa[k] - pb[k]) <= 1e-9 * max(abs(pa[k]), abs(pb[k]), 1e-30) for k in pa)


# ---------------------------------------------------------------------------------------
# model formulas (independent of xschem: the check of the simulated value)
# ---------------------------------------------------------------------------------------

def mom_cap(lf, nf, bm, tm):
    nm = tm - bm + 1
    L = lf
    if bm == 1:
        cf = (((0.207291 * nm - 4.85047E-2) * L + (1.05962E-2 * nm - 4.827941E-4)) * nf
              - ((9.935717E-3 * nm + 7.69893E-2) * L + (1.65152E-3 * nm - 8.03382E-2)))
    else:
        cf = (((0.199407 * nm - 3.597274E-3) * L + (1.34357E-2 * nm - 0.018116)) * nf
              - ((1.965032E-3 * nm + 0.169599) * L + (2.51922E-2 * nm - 0.306621)))
    return max(cf * 1.04e-15, 1e-18) / 2.0


def res_nominal(rmod, w, l):
    rsh, dw, dl, ra = rmod
    w, l = w * 1e-6, l * 1e-6
    return rsh * (l * ra * 0.9 - 2 * dl) / (w * ra * 0.9 - 2 * dw)


# ---------------------------------------------------------------------------------------

def run(cmd, log, cwd, errlog=None):
    with open(log, 'w') as fh:
        if errlog:      # ngspice: warnings on stderr would interleave with the printed values
            with open(errlog, 'w') as fe:
                r = subprocess.run(cmd, cwd=cwd, stdout=fh, stderr=fe)
        else:
            r = subprocess.run(cmd, cwd=cwd, stdout=fh, stderr=subprocess.STDOUT)
    return r.returncode


def xschem_netlist(sch, outdir, lvs=False):
    os.makedirs(outdir, exist_ok=True)
    rc = RC
    if lvs:     # lvs_format lines (CDL style, as the KLayout LVS reads them)
        rc = os.path.join(outdir, 'xschemrc_lvs')
        with open(rc, 'w') as fh:
            fh.write('source %s\nset lvs_netlist 1\n' % RC)
    cmd = ['xschem', '-n', '-s', '-q', '-x', '--no_x', '--rcfile', rc, '-o', outdir]
    cmd.append(sch)
    run(cmd, os.path.join(outdir, 'xschem.log'), os.path.dirname(sch))
    path = os.path.join(outdir, os.path.splitext(os.path.basename(sch))[0] + '.spice')
    if not os.path.exists(path):
        raise SystemExit('xschem wrote no netlist for %s (see %s/xschem.log)' % (sch, outdir))
    return open(path).read()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    lib = G.load_pcell_lib(PDK)
    rmods = G.resistor_models(PDK)
    pdevs = G.pcell_devices(lib)
    fails = []
    rep = []

    def check(ok, what):
        rep.append(('ok   ' if ok else 'FAIL ') + what)
        if not ok:
            fails.append(what)

    # ---- 1. consistency ---------------------------------------------------------------
    syms = {os.path.splitext(f)[0]: read_symbol(os.path.join(SYMDIR, f))
            for f in sorted(os.listdir(SYMDIR)) if f.endswith('.sym') and f != 'corner.sym'}
    mdevs, dialogs = magic_devices()
    for dev in sorted(pdevs):
        kind, dflt = pdevs[dev]
        if dev not in syms:
            check(False, '%s: no symbol' % dev)
            continue
        s = syms[dev]
        want = G.symbol_params(lib, dev, kind, dflt)
        got = [(k, v) for k, v in s['template'].items() if k not in ('name', 'model', 'spiceprefix')]
        check([k for k, _ in want] == [k for k, _ in got],
              '%s: parameters %s (PCell %s)' % (dev, ' '.join(k for k, _ in got), ' '.join(k for k, _ in want)))
        okd = all(abs(G_val(a) - G_val(b)) < 1e-12 for (_, a), (_, b) in zip(want, got)) and len(want) == len(got)
        check(okd, '%s: defaults %s' % (dev, ' '.join('%s=%s' % kv for kv in got)))
        if kind != 'tap':
            check(s['template'].get('model') == dev, '%s: model %s' % (dev, s['template'].get('model')))
        pins = [p[0] for p in s['pins']]
        ppins = lib.netlist.pins(dev, {'guard': 0})
        check(pins == ppins, '%s: pins %s (PCell ports %s)' % (dev, ' '.join(pins), ' '.join(ppins)))
        if dev in mdevs:
            mk = mdevs[dev]
            mpar = [k for k in dialogs.get(mk, []) if k not in G.LAYOUT_ONLY]
            check(mpar == [k for k, _ in got], '%s: Magic dialog parameters %s' % (dev, ' '.join(mpar)))
    for dev in sorted(mdevs):
        check(dev in syms, '%s: Magic generator device has a symbol' % dev)
    for dev in sorted(syms):
        check(dev in pdevs, '%s: symbol is a PCell device' % dev)

    # ---- 2./3. schematic with all cases ------------------------------------------------
    sch = ['v {xschem version=3.4.5 file_version=1.2}', 'G {}', 'K {}', 'V {}', 'S {}', 'E {}']
    insts = []      # (iname, dev, kind, p, nets)
    n = 0
    for row, dev in enumerate(sorted(pdevs)):
        kind = pdevs[dev][0]
        for col, kw in enumerate(cases(lib, dev, kind)):
            n += 1
            k, p = checked(lib, dev, kw)
            pfx = {'mos': 'M', 'diode': 'D', 'mom': 'C', 'mom3': 'C', 'var': 'C', 'bjt': 'Q', 'tap': 'T'}.get(kind, 'R')
            iname = '%s%d' % (pfx, n)
            x, y = 220 * col, 160 * row
            attrs = ' '.join('%s=%s' % kv for kv in sym_values(kind, p).items())
            sch.append('C {ics55_pr/%s.sym} %d %d 0 0 {name=%s %s}' % (dev, x, y, iname, attrs))
            nets = []
            for j, (pn, px, py) in enumerate(syms[dev]['pins']):
                net = ('%s_%s' % (iname, pn)).lower()
                nets.append(net)
                sch.append('C {lab_pin.sym} %s %s 0 0 {name=l%d_%d lab=%s}' % (G.f(x + px), G.f(y + py), n, j, net))
            insts.append((iname, dev, kind, p, nets))
    sch.append('C {ics55_pr/corner.sym} -400 0 0 0 {name=CORNER only_toplevel=true corner=tt prelayout=0 libs=none}')
    schf = os.path.join(out, 'symbols_check.sch')
    with open(schf, 'w') as fh:
        fh.write('\n'.join(sch) + '\n')
    net_sp = xschem_netlist(schf, os.path.join(out, 'spice'))
    net_lvs = xschem_netlist(schf, os.path.join(out, 'lvs'), lvs=True)

    def find(netlist, iname, prefix):
        for ln in netlist.splitlines():
            t = ln.split()
            if t and t[0].upper() in (iname.upper(), prefix + iname.upper()):
                return ln
        return None

    deck = ['* ICS55 xschem symbol check (generated by hacking/xschem/check_symbols.py)',
            '.temp 25']
    body = [ln for ln in net_sp.splitlines() if not ln.startswith('**') and ln.strip() not in ('.end',)]
    deck += body
    probes = []     # (iname, dev, kind, p, [(pin, source name)], [(pin, ref source name)])
    for iname, dev, kind, p, nets in insts:
        if kind == 'tap':
            sl = [x for x in net_sp.splitlines() if x.startswith('* ' + iname + ' ')]
            check(len(sl) == 1, '%s (%s): tap netlists as a comment only' % (iname, dev))
            continue
        sline = find(net_sp, iname, 'X')
        lline = find(net_lvs, iname, 'X') or find(net_lvs, iname, 'M')
        rline = lib.netlist.instance(dev, p, '0', ['n%d' % i for i in range(len(nets))], 'spice')
        cline = lib.netlist.instance(dev, p, '0', ['n%d' % i for i in range(len(nets))], 'cdl')
        check(sline is not None and same_line(sline, rline),
              '%s (%s) spice: %s == %s' % (iname, dev, sline, rline))
        check(lline is not None and same_line(lline, cline),
              '%s (%s) lvs:   %s == %s' % (iname, dev, lline, cline))
        # reference instance of the PCell netlister on the nets <net>_r
        rnets = [x + '_r' for x in nets]
        deck.append(lib.netlist.instance(dev, p, 'ref_' + iname, rnets, 'spice'))
        # bias
        if kind == 'mos':
            d = lib.tech.MOSDEV[dev]
            v = 3.3 if d['od'] else VNOM[d['ox']]
            sg = 1 if d['pol'] == 'n' else -1
            bias = {'D': sg * v, 'G': sg * v, 'S': 0.0, 'B': 0.0}
        elif kind == 'diode':
            bias = {'PLUS': 0.6, 'MINUS': 0.0}
        elif kind in ('mom', 'mom3', 'var'):
            bias = {'PLUS': 0.0, 'MINUS': 0.0, 'B': 0.0}
        elif kind == 'bjt':
            npn = lib.extra2.BJT[dev]['pol'] == 'n'
            bias = {'C': 1.0, 'B': 0.7, 'E': 0.0} if npn else {'C': 0.0, 'B': 0.0, 'E': 0.7}
        elif kind == 'res3':
            bias = {'PLUS': 0.01, 'MINUS': 0.0, 'SUB': 0.0}
        else:
            bias = {'PLUS': 0.01, 'MINUS': 0.0}
        src, rsrc = [], []
        for (pn, _, _), net, rnet in zip(syms[dev]['pins'], nets, rnets):
            for nn, lst in ((net, src), (rnet, rsrc)):
                vn = 'v_' + nn
                if kind in ('mom', 'mom3', 'var') and pn == 'PLUS':
                    deck.append('%s %s 0 dc 0 ac 1' % (vn, nn))
                else:
                    deck.append('%s %s 0 %g' % (vn, nn, bias[pn]))
                lst.append((pn, vn))
        probes.append((iname, dev, kind, p, src, rsrc))
    deck.append('.control')
    deck.append('set numdgt=12')
    deck.append('op')
    deck.append('print all')
    moms = [pr for pr in probes if pr[2] in ('mom', 'mom3', 'var')]
    if moms:
        deck.append('ac lin 1 1meg 1meg')
        for iname, dev, kind, p, src, rsrc in moms:
            for tag, vn in (('cap_' + iname.lower(), src[0][1]), ('cap_ref_' + iname.lower(), rsrc[0][1])):
                deck.append('let %s = imag(i(%s))/(2*pi*1e6)' % (tag, vn))
                deck.append('print %s' % tag)
    deck.append('.endc')
    deck.append('.end')
    # models: the corner symbol lines are in the xschem netlist already
    spf = os.path.join(out, 'symbols_check.sp')
    with open(spf, 'w') as fh:
        fh.write('\n'.join(deck) + '\n')
    log = os.path.join(out, 'ngspice.log')
    run(['ngspice', '-D', 'ngbehavior=hsa', '-b', spf], log, out, os.path.join(out, 'ngspice.err'))
    vals = {}
    for ln in open(log, errors='replace'):
        m = re.match(r'^\s*(\S+?)(?:#branch)?\s*=\s*([-+0-9.eE]+)\s*$', ln)
        if m:
            vals[m.group(1).lower()] = float(m.group(2))
    if not vals:
        check(False, 'ngspice produced no values (%s)' % log)

    def cur(vn):
        """current into the device pin driven by source vn"""
        v = vals.get(vn.lower())
        return None if v is None else -v

    res = {}
    for iname, dev, kind, p, src, rsrc in probes:
        if kind in ('mom', 'mom3', 'var'):
            c = -vals.get('cap_' + iname.lower(), float('nan'))
            cr = -vals.get('cap_ref_' + iname.lower(), float('nan'))
            check(abs(c - cr) <= 1e-6 * abs(cr), '%s (%s): C = %.4g F, reference netlist %.4g F' % (iname, dev, c, cr))
            if kind == 'mom':
                cm = mom_cap(p['lf'], p['nf'], p['bm'], p['tm'])
                check(abs(c / cm - 1) < 5e-3, '%s (%s): C = %.4g F, model formula %.4g F (lf=%g nf=%d bm=%d tm=%d)'
                      % (iname, dev, c, cm, p['lf'], p['nf'], p['bm'], p['tm']))
            else:
                check(c > 0, '%s (%s): C = %.4g F > 0' % (iname, dev, c))
            continue
        i = {pn: cur(vn) for pn, vn in src}
        ir = {pn: cur(vn) for pn, vn in rsrc}
        if any(v is None for v in list(i.values()) + list(ir.values())):
            check(False, '%s (%s): currents missing in the ngspice output' % (iname, dev))
            continue
        main_pin = 'D' if kind == 'mos' else ('C' if kind == 'bjt' else 'PLUS')
        ok = all(abs(i[k] - ir[k]) <= 1e-6 * max(abs(ir[main_pin]), 1e-15) for k in i)
        check(ok, '%s (%s): I(%s) = %.6g A, reference netlist %.6g A' % (iname, dev, main_pin, i[main_pin],
                                                                          ir[main_pin]))
        res[iname] = (dev, kind, p, i)
        if kind == 'mos':
            d = lib.tech.MOSDEV[dev]
            sg = 1 if d['pol'] == 'n' else -1
            check(sg * i['D'] > 0, '%s (%s): drain current %.4g A has the %s sign (pin order D G S B)'
                  % (iname, dev, i['D'], 'nmos' if sg > 0 else 'pmos'))
            check(abs(i['G']) < 1e-6 * abs(i['D']), '%s (%s): gate current %.3g A' % (iname, dev, i['G']))
            check(abs(i['D'] + i['S'] + i['G'] + i['B']) < 1e-6 * abs(i['D']) + 1e-15,
                  '%s (%s): currents sum to 0' % (iname, dev))
        elif kind == 'diode':
            check(i['PLUS'] > 0, '%s (%s): forward current %.4g A at V(PLUS, MINUS) = 0.6 V' % (iname, dev, i['PLUS']))
        elif kind == 'bjt':
            check(abs(i['C']) > 1e-9, '%s (%s): collector current %.4g A (forward biased)' % (iname, dev, i['C']))
            check(abs(i['C'] + i['B'] + i['E']) < 1e-3 * abs(i['C']) + 1e-12, '%s (%s): currents sum to 0' % (iname, dev))
        else:
            r = 0.01 / i['PLUS']
            rn = res_nominal(rmods[dev.replace('_3t', '_2t')], p['w'], p['l'])
            check(abs(r / rn - 1) < 5e-3, '%s (%s): R = %.6g ohm, model rsh formula %.6g ohm (w=%g l=%g)'
                  % (iname, dev, r, rn, p['w'], p['l']))
    # scaling checks between the cases of a device
    bydev = {}
    for iname, (dev, kind, p, i) in sorted(res.items(), key=lambda x: int(re.sub(r'\D', '', x[0]))):
        bydev.setdefault(dev, []).append((p, i))
    for dev, lst in sorted(bydev.items()):
        kind = pdevs[dev][0]
        if kind == 'mos' and len(lst) == 4:
            i1, i2, i3 = lst[1][1]['D'], lst[2][1]['D'], lst[3][1]['D']
            check(0.8 < i2 / i1 < 1.25, '%s: w total: I(w, nf=2) / I(w, nf=1) = %.3f (per-finger w would be 2)'
                  % (dev, i2 / i1))
            check(abs(i3 / i2 - 3) < 3e-3, '%s: m=3 / m=1 current ratio %.5f' % (dev, i3 / i2))
            w0 = lst[0][0]['w']
            rep.append('     %s: Id at |Vgs| = |Vds| = Vnom, w=%gu l=%gu: %.1f uA/um' % (
                dev, w0, lst[0][0]['l'], abs(lst[0][1]['D']) / w0 * 1e6))
        if kind == 'diode' and len(lst) == 3:
            r = lst[2][1]['PLUS'] / lst[1][1]['PLUS']
            check(1.3 < r < 2.0, '%s: 2 x area (perimeter x 1.33) current ratio %.3f' % (dev, r))
    # ---- 4. cell library symbols (libs.ref/<lib>/xschem, install.sh) ----------------------
    libref = os.path.join(PDK, 'libs.ref')
    for libname in sorted(os.listdir(libref)):
        sdir = os.path.join(libref, libname, 'xschem')
        spice = os.path.join(libref, libname, 'spice', libname + '.spice')
        if not os.path.isdir(sdir) or not os.path.exists(spice):
            continue
        subs = G.parse_subckts(spice)
        bad = []
        nsym = 0
        for fn in sorted(os.listdir(sdir)):
            if not fn.endswith('.sym'):
                continue
            nsym += 1
            cell = fn[:-4]
            s = read_symbol(os.path.join(sdir, fn))
            toks = s['format'].split()
            pins = [t.lstrip('@') for t in toks[1:-1]]
            sympins = [p[0] for p in s['pins']]
            extra = [t[1:] for t in toks[1:-1] if not t.startswith('@@')]
            if (toks[0] != '@name' or toks[-1] != cell or pins != subs.get(cell)
                    or sorted(sympins + extra) != sorted(subs.get(cell) or [])
                    or s['lvs_format'] != s['format']):
                bad.append(cell)
        check(not bad and nsym > 0, '%s: %d cell symbols, pin order = .subckt of %s%s' % (
            libname, nsym, os.path.relpath(spice, PDK), (' (wrong: %s)' % ' '.join(bad[:10])) if bad else ''))

    with open(os.path.join(out, 'report.txt'), 'w') as fh:
        fh.write('\n'.join(rep) + '\n')
    nok = sum(1 for r in rep if r.startswith('ok'))
    for r in rep:
        if not r.startswith('ok'):
            print(r)
    print('%d checks ok, %d failed (%s/report.txt)' % (nok, len(fails), out))
    sys.exit(1 if fails else 0)


def G_val(v):
    try:
        return spice_num(v)
    except ValueError:
        return float('nan')


if __name__ == '__main__':
    main()
