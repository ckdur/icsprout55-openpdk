#!/usr/bin/env python3
"""Statistical check of the Monte Carlo sections with the real agauss draws:
ngspice (one run per rndseed) against VACASK's mc loop.

Per device family, two identical devices with mismatch on (a, b) and one
with it off (c), N samples each:

  * mean and spread (std / mean) of a and of c (c: process variation only),
  * the mismatch spread std(a - b) / sqrt(2) / mean,
  * the correlation of a and b (process shared, mismatch not: < 1).

Across families (stat_cross, mismatch off, all mc sections in one deck): the
process correlation of 1.2 V and 2.5 V BJTs and of varactors and MOM
capacitors. Each family has its own process variables since the fixes of
2026-12-15 (the vendor bjt_io25_mc used the 1.2 V BJT variables, mom_mc the
varactor's): about 0 in both simulators.

Process variables are one draw per sample; mismatch variables one draw per
device. ngspice-47 re-draws a top-level '.param x = agauss(...)' at every
reference (it becomes a .func), the VACASK library has a copy of each
mismatch variable in every subcircuit that names it (ngspice2vacask.py).

The two simulators use different random generators, so the numbers agree
only within the sampling error: a row is flagged when the difference is
outside the 99 % band (std ratio and mismatch ratio: log ratio over its
standard error sqrt(1/(N-1)); correlation: Fisher z; mean: Welch z). The
deterministic check of the same expressions is compare.py's mc suite.

Run in the tools container (like compare.py):
    python3 hacking/vacask/mc_stat.py --work /cmp/stat [-n 200] [-j 5]
"""
import argparse
import collections
import concurrent.futures
import glob
import math
import os
import re
import shutil
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import compare as C   # noqa: E402

Z99 = 2.576


def um(x):
    return x * 1e-6


def families():
    """(case, {quantity: (analysis, [a, b, c] vectors, kind)})"""
    out = []

    # MOS: core n / p and 2.5 V n, at vgs = vds = supply
    c = C.Case('stat_mos', 'stat', ['mc_mos'], 27)
    q = collections.OrderedDict()
    groups = (('n1p2', 'nm1p2_svt_lp', 1.2, 0.5, 0.06), ('p1p2', 'pm1p2_svt_lp', -1.2, 0.5, 0.06),
              ('n2p5', 'nm2p5_lp', 2.5, 1.0, 0.28))
    for tag, sub, v, w, l in groups:
        c.vsrc('d' + tag, 'd' + tag, dc=v)
        c.vsrc('g' + tag, 'g' + tag, dc=v)
        vecs = []
        for k, mis in (('a', 1), ('b', 1), ('c', 0)):
            c.vsrc('m%s%s' % (tag, k), 'd' + tag, 'd%s%s' % (tag, k))
            c.x('%s%s' % (tag, k), sub, ['d%s%s' % (tag, k), 'g' + tag, '0', '0'],
                w=um(w), l=um(l), nf=1, mismod=mis)
            vecs.append('i(vm%s%s)' % (tag, k))
        q['%s Id' % sub] = ('op', vecs, 'dc')
    c.analyses.append(C.Analysis('op', 'dc', [('dn1p2', [1.2])]))
    out.append((c, q))

    # BJT: npn with c = b at vbe 0.75 V, pnp with c = b = 0 and e at 0.75 V
    c = C.Case('stat_bjt', 'stat', ['mc_bjt'], 27)
    q = collections.OrderedDict()
    c.vsrc('b', 'b', dc=0.75)
    c.vsrc('e', 'e', dc=0.75)
    for sub, npn in (('vnpn1p2_2x_lp', True), ('vpnp2p5_5x_lp', False)):
        vecs = []
        for k, mis in (('a', 1), ('b', 1), ('c', 0)):
            n = '%s%s' % (sub[1:4], k)
            if npn:
                c.vsrc('m' + n, 'b', 'x' + n)
                nodes = ['x' + n, 'x' + n, '0']
            else:
                c.vsrc('m' + n, 'e', 'x' + n)
                nodes = ['0', '0', 'x' + n]
            c.x(n, sub, nodes, mismod_bjt=mis)
            vecs.append('i(vm%s)' % n)
        q['%s I' % sub] = ('op', vecs, 'dc')
    c.analyses.append(C.Analysis('op', 'dc', [('b', [0.75])]))
    out.append((c, q))

    # resistors with a mismatch switch, at 1 V
    c = C.Case('stat_res', 'stat', ['mc_res', 'tt_dio'], 27)
    q = collections.OrderedDict()
    c.vsrc('p', 'p', dc=1.0)
    for t in ('hrpo', 'ndif_sab'):
        w, l = C.res_size(t)
        vecs = []
        for k, mis in (('a', 1), ('b', 1), ('c', 0)):
            n = '%s%s' % (t.replace('_', ''), k)
            c.vsrc('m' + n, 'p', 'x' + n)
            c.x(n, 're_%s_2t' % t, ['x' + n, '0'], w=um(w), l=um(l), resmis_mod=mis)
            vecs.append('i(vm%s)' % n)
        q['re_%s_2t I' % t] = ('op', vecs, 'dc')
    c.analyses.append(C.Analysis('op', 'dc', [('p', [1.0])]))
    out.append((c, q))

    # varactors and MOM: capacitance at 1 MHz
    var_p = collections.OrderedDict(wr=um(2), lr=um(0.5), nf=1)
    mom_p = collections.OrderedDict(lf=um(4), nf=10, bm=1, tm=3)
    for sec, subs, flag, params in (
            ('mc_var', ('var1p2_npd_nw_lp', 'var2p5_npd_nw_lp'), 'mismod_var', var_p),
            ('mc_mom', ('mom_2t',), 'mismod_mom', mom_p)):
        c = C.Case('stat_%s' % sec[3:], 'stat', [sec], 27)
        c.vsrc('g', 'g', ac=True)
        q = collections.OrderedDict()
        for j, sub in enumerate(subs):
            vecs = []
            for k, mis in (('a', 1), ('b', 1), ('c', 0)):
                n = '%s%d' % (k, j)
                c.vsrc('m' + n, 'g', 'g' + n)
                p = collections.OrderedDict(params)
                p[flag] = mis
                c.x('c' + n, sub, ['g' + n, '0'], **p)
                vecs.append('i(vm%s)' % n)
            q['%s C' % sub] = ('cv', vecs, 'ac')
        c.analyses.append(C.Analysis('cv', 'ac', [('g', [0.0])], freq=1e6))
        out.append((c, q))

    # across families: process only (mismatch off), every mc section loaded
    c = C.Case('stat_cross', 'stat', ['mc_bjt', 'mc_var', 'mc_mom'], 27)
    c.vsrc('b', 'b', dc=0.75)
    c.vsrc('g', 'g', ac=True)
    for sub in ('vnpn1p2_2x_lp', 'vnpn2p5_2x_lp'):
        c.vsrc('m' + sub, 'b', 'x' + sub)
        c.x(sub, sub, ['x' + sub, 'x' + sub, '0'], mismod_bjt=0)
    for sub, flag, params in (('var1p2_npd_nw_lp', 'mismod_var', var_p),
                              ('var2p5_npd_nw_lp', 'mismod_var', var_p),
                              ('mom_2t', 'mismod_mom', mom_p)):
        c.vsrc('m' + sub, 'g', 'g' + sub)
        p = collections.OrderedDict(params)
        p[flag] = 0
        c.x(sub, sub, ['g' + sub, '0'], **p)
    c.analyses.append(C.Analysis('op', 'dc', [('b', [0.75])]))
    c.analyses.append(C.Analysis('cv', 'ac', [('g', [0.0])], freq=1e6))
    q = collections.OrderedDict()
    q['vnpn1p2 / vnpn2p5 I'] = ('op', ['i(vmvnpn1p2_2x_lp)', 'i(vmvnpn2p5_2x_lp)'], 'dc', 'pair')
    q['var1p2 / mom_2t C'] = ('cv', ['i(vmvar1p2_npd_nw_lp)', 'i(vmmom_2t)'], 'ac', 'pair')
    q['var2p5 / mom_2t C'] = ('cv', ['i(vmvar2p5_npd_nw_lp)', 'i(vmmom_2t)'], 'ac', 'pair')
    out.append((c, q))
    return out


def values(plots, analysis, vecs, kind, freq=1e6):
    d = C.merge_plots(plots)
    row = []
    for v in vecs:
        x = d[v][0]
        row.append(abs(x.imag) / (2 * math.pi * freq) if kind == 'ac' else abs(float(np.real(x))))
    return row


def run_ngspice(case, quantities, work, n, timeout, seed0=1):
    base = os.path.join(work, case.name, 'ng')
    rows = collections.defaultdict(list)
    for seed in range(seed0, seed0 + n):
        rundir = os.path.join(base, 's%d' % seed)
        shutil.rmtree(rundir, ignore_errors=True)
        os.makedirs(rundir)
        open(os.path.join(rundir, 'deck.sp'), 'w').write(C.ng_deck(case, C.NG_LIB, rundir))
        open(os.path.join(rundir, '.spiceinit'), 'w').write(
            C.SPICEINIT + 'set rndseed=%d\n' % seed)
        p = subprocess.run(['ngspice', '-b', 'deck.sp'], cwd=rundir, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=timeout)
        log = p.stdout.decode('latin-1')
        if p.returncode != 0 or re.search(r'(?i)\berror\b', log):
            raise RuntimeError('%s seed %d: ngspice failed, see %s' % (case.name, seed, rundir))
        plots = {a.name: C.read_raw(os.path.join(rundir, a.name + '.raw'))
                 for a in case.analyses}
        for qname, spec in quantities.items():
            an, vecs, kind = spec[:3]
            rows[qname].append(values(plots[an], an, vecs, kind))
        if seed > seed0 + 2:               # keep a few run directories
            shutil.rmtree(rundir)
    return {k: np.array(v) for k, v in rows.items()}


def run_vacask(case, quantities, work, n, timeout, seed=1):
    rundir = os.path.join(work, case.name, 'vc')
    shutil.rmtree(rundir, ignore_errors=True)
    os.makedirs(rundir)
    deck = C.vc_deck(case, C.VC_LIB, rundir).splitlines()
    # the analyses (with their sweeps) into one mc loop
    first = next(i for i, l in enumerate(deck) if l.startswith('  sweep ') or
                 l.startswith('  analysis '))
    end = deck.index('endc')
    deck = (deck[:first] + ['  mc stat samples=%d seed=%d' % (n, seed)] +
            ['  ' + l for l in deck[first:end]] + ['  endmc'] + deck[end:])
    open(os.path.join(rundir, 'deck.sim'), 'w').write('\n'.join(deck) + '\n')
    p = subprocess.run(['vacask', 'deck.sim'], cwd=rundir, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=timeout)
    log = p.stdout.decode('latin-1')
    open(os.path.join(rundir, 'log.txt'), 'w').write(log)
    if p.returncode != 0:
        raise RuntimeError('%s: VACASK failed, see %s' % (case.name, rundir))
    rows = collections.defaultdict(list)
    for i in range(1, n + 1):              # VACASK numbers the samples from 1
        plots = {}
        for a in case.analyses:
            path = os.path.join(rundir, 'stat.%d.%s.raw' % (i, a.name))
            if not os.path.exists(path):
                found = sorted(glob.glob(os.path.join(rundir, '*.raw')))[:5]
                raise RuntimeError('%s missing (have %s)' % (path, found))
            plots[a.name] = C.read_raw(path)
        for qname, spec in quantities.items():
            an, vecs, kind = spec[:3]
            rows[qname].append(values(plots[an], an, vecs, kind))
    return {k: np.array(v) for k, v in rows.items()}


def stats(x):
    a, b, c = x[:, 0], x[:, 1], x[:, 2]
    m = a.mean()
    return collections.OrderedDict([
        ('mean', m), ('sd_a', a.std(ddof=1) / m), ('sd_c', c.std(ddof=1) / c.mean()),
        ('mis', (a - b).std(ddof=1) / math.sqrt(2) / m), ('corr', np.corrcoef(a, b)[0, 1]),
        ('n', len(a)), ('sd_abs', a.std(ddof=1))])


def pair_corr(x):
    return np.corrcoef(x[:, 0], x[:, 1])[0, 1], len(x)


def check_pair(rn, rv):
    """Fisher z of each correlation against 0 and of the two against each other."""
    (cn, n1), (cv, n2) = pair_corr(rn), pair_corr(rv)
    flags = []
    for tag, c, n in (('ng', cn, n1), ('vc', cv, n2)):
        z = math.atanh(max(-0.999999, min(0.999999, c))) * math.sqrt(n - 3)
        if abs(z) > Z99:
            flags.append('%s corr %.3f not 0 (z=%.1f)' % (tag, c, z))
    z = ((math.atanh(max(-0.999999, min(0.999999, cv))) -
          math.atanh(max(-0.999999, min(0.999999, cn)))) / math.sqrt(1 / (n1 - 3) + 1 / (n2 - 3)))
    if abs(z) > Z99:
        flags.append('ng / vc z=%.1f' % z)
    return cn, cv, flags


def check(sn, sv):
    """Flags for the differences outside the 99 % sampling band."""
    n1, n2 = sn['n'], sv['n']
    flags = []
    zm = (sv['mean'] - sn['mean']) / math.sqrt(sn['sd_abs'] ** 2 / n1 + sv['sd_abs'] ** 2 / n2)
    if abs(zm) > Z99:
        flags.append('mean z=%.1f' % zm)
    se = math.sqrt(1 / (2 * (n1 - 1)) + 1 / (2 * (n2 - 1)))
    for k in ('sd_a', 'sd_c', 'mis'):
        if sn[k] > 0 and sv[k] > 0:
            z = math.log(sv[k] / sn[k]) / se
            if abs(z) > Z99:
                flags.append('%s z=%.1f' % (k, z))
        elif (sn[k] > 0) != (sv[k] > 0):
            flags.append('%s zero in one' % k)
    if abs(sn['corr']) < 1 and abs(sv['corr']) < 1:
        z = (math.atanh(sv['corr']) - math.atanh(sn['corr'])) / math.sqrt(1 / (n1 - 3) + 1 / (n2 - 3))
        if abs(z) > Z99:
            flags.append('corr z=%.1f' % z)
    elif (abs(sn['corr']) >= 1) != (abs(sv['corr']) >= 1):
        flags.append('corr 1 in one')
    return flags


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--work', required=True)
    ap.add_argument('-n', type=int, default=200, help='samples (default 200)')
    ap.add_argument('-j', type=int, default=5)
    ap.add_argument('--timeout', type=int, default=600)
    ap.add_argument('--family', nargs='*',
                    help='stat_mos stat_bjt stat_res stat_var stat_mom stat_cross')
    ap.add_argument('--seed', type=int, default=1,
                    help='VACASK mc seed; ngspice rndseed runs from it (default 1)')
    ap.add_argument('--save', action='store_true', help='samples to <work>/<family>.npz')
    args = ap.parse_args()
    os.makedirs(args.work, exist_ok=True)
    fams = [f for f in families() if not args.family or f[0].name in args.family]
    jobs = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.j) as ex:
        for case, q in fams:
            jobs[(case.name, 'ng')] = ex.submit(run_ngspice, case, q, args.work, args.n,
                                                args.timeout, args.seed)
            jobs[(case.name, 'vc')] = ex.submit(run_vacask, case, q, args.work, args.n,
                                                args.timeout * 4, args.seed)
    head = '%-22s %-3s %12s %8s %8s %8s %8s' % ('quantity', 'sim', 'mean', 'sd_a', 'sd_c',
                                                 'mis', 'corr')
    lines = ['N = %d samples per simulator (seed %d); sd_a, sd_c, mis relative to the mean'
             % (args.n, args.seed),
             head]
    nflag = 0
    for case, q in fams:
        rn, rv = jobs[(case.name, 'ng')].result(), jobs[(case.name, 'vc')].result()
        if args.save:
            np.savez(os.path.join(args.work, case.name + '.npz'),
                     **{'%s|%s' % (t, k): v for t, r in (('ng', rn), ('vc', rv)) for k, v in r.items()})
        for qname, spec in q.items():
            if len(spec) > 3 and spec[3] == 'pair':
                cn, cv, flags = check_pair(rn[qname], rv[qname])
                lines.append('%-22s ng / vc process correlation %.4f / %.4f' % (qname, cn, cv))
                nflag += bool(flags)
                lines.append('%-22s     %s' % ('', ('OUTSIDE 99 %%: %s' % ', '.join(flags))
                                                if flags else 'consistent, independent'))
                continue
            sn, sv = stats(rn[qname]), stats(rv[qname])
            for tag, s in (('ng', sn), ('vc', sv)):
                lines.append('%-22s %-3s %12.5e %8.4f %8.4f %8.4f %8.4f' % (
                    qname if tag == 'ng' else '', tag, s['mean'], s['sd_a'], s['sd_c'],
                    s['mis'], s['corr']))
            flags = check(sn, sv)
            nflag += bool(flags)
            lines.append('%-22s     %s' % ('', ('OUTSIDE 99 %%: %s' % ', '.join(flags)) if flags
                                            else 'consistent'))
    text = '\n'.join(lines) + '\n'
    open(os.path.join(args.work, 'mc_stat.txt'), 'w').write(text)
    print(text)
    return 1 if nflag else 0


if __name__ == '__main__':
    sys.exit(main())
