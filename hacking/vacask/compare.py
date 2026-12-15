#!/usr/bin/env python3
"""ngspice vs VACASK comparison of the ICsprout55 models.

The same test circuits run in up to six set-ups:

  ng45  ngspice on the delivered library (libs.tech/ngspice). Its BSIM4 cards
        say version=4.5, which ngspice simulates with its BSIM4v5 code.
  vc    VACASK on the library under test (--vc-lib, default libs.tech/vacask):
        sp_bsim4v5, ngspice's BSIM4v5 distilled to Verilog-A from a source
        that keeps the stress / well proximity factors of the low field
        mobility (as the Berkeley code and HSPICE).
  vc47  the same library with ngspice-47's line in sp_bsim4v5 (U47_FIXED ->
        U47_BUG: ngspice-47 overwrites that mobility with the one without
        them, a bug of its BSIM4v5 and BSIM4 code, fixed in its pre-master-48
        by 3e8a21a; suite mos_lod: Id at
        Vgs = Vdd up to 6 % with sa / sb set, 13 % (saturation) / 19 %
        (Vds = 50 mV) with a strong WPE vector, ~1e-5 at the library's
        default sa / sb): the same code as ng45.
  vc8   VACASK on the library ngspice2vacask.py --bsim4 v8 writes (into
        DIR/lib_vc8): VACASK's own sp_bsim4v8 (BSIM4.8.3), the MOS subcircuits
        add BSIM4.5's 1e-14 A junctions without area.
  vc48  the same with bsim45_jct=0 on every MOS instance: BSIM4.8 as is.
  ng48  ngspice on a copy of its library with version=4.8.3 and aigs removed:
        the BSIM4 code and parameter set of sp_bsim4v8. ngspice's BSIM4v5
        scales sa, sb, sd by .option scale (as HSPICE), its BSIM4 does not:
        the copy scales them on the instance lines of the MOS subcircuits,
        as the v8 translation does.

vc47 against ng45 checks the translation (the same model code: the
differences should be at the solver tolerance); vc against ng45 is the library
as a user gets it against the reference. vc8 against ng45 is the BSIM4.8
library against it, vc48 against ng48 checks that translation alone, ng48
against ng45 shows what the BSIM4 version changes. Default set-ups ng45, vc,
vc47; the set-ups other than ng45 / vc run only the cases with MOS devices
(the rest of the libraries is the same). Run it in the tools container:

  python3 hacking/vacask/compare.py --work DIR [-j 4] [--suite mos_dc ...]
          [--setups ng45 vc vc47 vc8 vc48 ng48]

Results: DIR/summary.txt, DIR/results.json; every run keeps its deck, log and
raw files in DIR/<case>/<setup>/.
"""
import argparse
import collections
import hashlib
import concurrent.futures
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))
NG_LIB = os.path.join(REPO, 'icsprout55', 'libs.tech', 'ngspice')
VC_LIB = os.path.join(REPO, 'icsprout55', 'libs.tech', 'vacask')
MAIN = 'ICsprout_55LLULP1225_V1p1_hsp.lib'
SETUPS = ('ng45', 'vc', 'vc47', 'vc8', 'vc48', 'ng48')
DEFAULT_SETUPS = ('ng45', 'vc', 'vc47')
PAIRS = (('vc47', 'ng45'), ('vc', 'ng45'), ('vc8', 'ng45'), ('vc48', 'ng48'), ('ng48', 'ng45'))
# sp_bsim4v5: the low field mobility line of the shipped source and of ngspice-47
U47_FIXED = 'BSIM4v5u0temp = BSIM4v5u0temp*mulu0;'
U47_BUG = 'BSIM4v5u0temp = sd_BSIM4v5u0temp*mulu0;'
MOS_SUBCKTS = {'nm1p2_svt_lp', 'nm1p2_lvt_lp', 'nm1p2_hvt_lp', 'pm1p2_svt_lp', 'pm1p2_lvt_lp',
               'pm1p2_hvt_lp', 'nnat1p2_lp', 'nm2p5_lp', 'pm2p5_lp', 'nnat2p5_lp', 'nmod3p3_lp',
               'pmod3p3_lp', 'nnatod3p3_lp'}

# solver settings for both simulators: tight, so that the comparison sees the
# models and not the convergence criteria
TOL = dict(reltol=1e-6, abstol=1e-15, vntol=1e-9)


def fnum(v):
    return repr(float(v))


# ---------------------------------------------------------------------------
# raw files (ngspice and VACASK write the SPICE3 binary format)

def read_raw(path):
    """[(plotname, {name: array})], one entry per plot in the file."""
    out = []
    with open(path, 'rb') as f:
        while True:
            hdr = {}
            names = []
            line = f.readline()
            if not line:
                break
            while line:
                key, _, val = line.decode('latin-1').partition(':')
                k = key.strip().lower()
                if k == 'variables':
                    nvars = int(hdr['no. variables'])
                    for _ in range(nvars):
                        names.append(f.readline().decode('latin-1').split()[1])
                elif k in ('binary', 'values'):
                    break
                else:
                    hdr[k] = val.strip()
                line = f.readline()
            if not line:
                break
            if k == 'values':
                raise RuntimeError('%s: ascii raw files are not handled' % path)
            npts = int(hdr['no. points'])
            cplx = 'complex' in hdr.get('flags', '').lower()
            data = np.fromfile(f, dtype=np.complex128 if cplx else np.float64,
                               count=npts * len(names))
            data = data.reshape((npts, len(names)))
            out.append((hdr.get('plotname', ''),
                        {canon(n): data[:, i] for i, n in enumerate(names)}))
    return out


def canon(name):
    """ngspice v(d) / i(vd) / vd#branch, VACASK d / vd:flow(br) -> v(d) / i(vd)."""
    n = name.lower()
    m = re.fullmatch(r'i\((.*)\)', n) or re.fullmatch(r'(.*)#branch', n) or \
        re.fullmatch(r'(.*):flow\(br\)', n)
    if m:
        return 'i(%s)' % m.group(1)
    m = re.fullmatch(r'v\((.*)\)', n)
    if m:
        return 'v(%s)' % m.group(1)
    if n in ('frequency', 'time', 'v-sweep', 'i-sweep') or ':' in n:
        return n
    return 'v(%s)' % n


# ---------------------------------------------------------------------------
# test circuits

class Analysis:
    """kind: dc / ac / tran / noise. sweeps: [(source, values)], outer first;
    dc: the innermost sweep is uniform (ngspice dc), others become ngspice
    foreach loops; ac: every sweep is a loop around one ac analysis at freq;
    noise: output node out, input source insrc, fstart .. fstop with ppd
    points per decade (one noise analysis per case: ngspice plot noise1)."""

    def __init__(self, name, kind, sweeps=(), freq=None, stop=None, step=None,
                 maxstep=None, probes=None, ic=None, out=None, insrc=None,
                 fstart=None, fstop=None, ppd=None):
        self.name, self.kind = name, kind
        self.out, self.insrc, self.fstart, self.fstop, self.ppd = out, insrc, fstart, fstop, ppd
        self.sweeps = [(s, [float(v) for v in vals]) for s, vals in sweeps]
        self.freq, self.stop, self.step, self.maxstep = freq, stop, step, maxstep
        self.probes = probes          # tran: node voltages to compare
        self.ic = ic or {}            # tran: initial node voltages


class Case:
    def __init__(self, name, suite, sections, temp=27.0, note=''):
        self.name, self.suite, self.sections, self.temp = name, suite, sections, temp
        self.note = note
        self.sources = collections.OrderedDict()    # name -> (p, n, dc, ac)
        self.elements = []                           # (kind, inst, master, nodes, params)
        self.analyses = []
        self.metrics = []                            # (name, func(plots)->value)
        self.pulses = {}                             # source -> (v0, v1, td, tr, tf, pw, per)
        self.isources = collections.OrderedDict()    # name -> (p, n, pulse)
        self.vc_options = {}                         # extra VACASK options (scale)
        self.tol = dict(TOL)                         # both simulators
        self.setups = SETUPS                         # setups this case runs in
        self.libs = {}                               # setup -> library dir (override)
        self.ng_expand_m = False                     # ngspice: m=N as N parallel copies
        self.vprobes = []                            # dc / ac: node voltages compared too
        self.ccvs = []                               # (name, p, n, controlling source, gain)
        self.vc_sections = None                      # VACASK sections, if not sections

    def vsrc(self, name, p, n='0', dc=0.0, ac=False):
        self.sources[name] = (p, n, float(dc), ac)

    def pulse(self, name, p, n, v0, v1, td, tr, tf, pw, per):
        self.vsrc(name, p, n, v0)
        self.pulses[name] = (v0, v1, td, tr, tf, pw, per)

    def ipulse(self, name, p, n, i0, i1, td, tr, tf, pw, per):
        """Current source, current from p through the source to n."""
        self.isources[name] = (p, n, (i0, i1, td, tr, tf, pw, per))

    def h(self, name, p, n, ctl, gain=1.0):
        """Current controlled voltage source (noiseless), controlled by the
        current of voltage source ctl."""
        self.ccvs.append((name, p, n, ctl, gain))

    def x(self, inst, master, nodes, **params):
        self.elements.append(('x', inst, master, list(nodes), params))

    def dev(self, kind, inst, master, nodes, **params):
        self.elements.append((kind, inst, master, list(nodes), params))


def pstr(v):
    return v if isinstance(v, str) else fnum(v)


def ng_deck(case, libdir, rundir):
    lib = os.path.join(libdir, MAIN)
    out = ['* %s' % case.name]
    out += [".lib '%s' %s" % (lib, s) for s in case.sections]
    out.append('.temp %s' % fnum(case.temp))
    out.append('.options %s' % ' '.join('%s=%s' % kv for kv in case.tol.items()))
    for name, (p, n, dc, ac) in case.sources.items():
        pul = ''
        if name in case.pulses:
            pul = ' pulse(%s)' % ' '.join(fnum(v) for v in case.pulses[name])
        out.append('v%s %s %s dc %s%s%s' % (name, p, n, fnum(dc), ' ac 1' if ac else '', pul))
    for name, (p, n, pul) in case.isources.items():
        out.append('i%s %s %s dc 0 pulse(%s)' % (name, p, n, ' '.join(fnum(v) for v in pul)))
    for kind, inst, master, nodes, params in case.elements:
        prefix = {'x': 'x', 'd': 'd', 'q': 'q'}[kind]
        copies = [(inst, params)]
        if case.ng_expand_m and 'm' in params:
            # ngspice 47 cannot take m on an instance of a subcircuit with a
            # nonlinear capacitor (MOM, varactor): N parallel copies instead
            n = int(params['m'])
            assert n == params['m']
            rest = collections.OrderedDict((k, v) for k, v in params.items() if k != 'm')
            copies = [('%s_%d' % (inst, k), rest) for k in range(n)]
        for name, prm in copies:
            out.append('%s%s %s %s %s' % (prefix, name, ' '.join(nodes), master,
                                          ' '.join('%s=%s' % (k, pstr(v)) for k, v in prm.items())))
    for name, p, n, ctl, gain in case.ccvs:
        out.append('h%s %s %s v%s %s' % (name, p, n, ctl, fnum(gain)))
    for a in case.analyses:
        if a.kind == 'tran' and a.ic:
            out.append('.ic %s' % ' '.join('v(%s)=%s' % (n, fnum(v)) for n, v in a.ic.items()))
    out.append('.control')
    out.append('set filetype=binary')
    for a in case.analyses:
        raw = os.path.join(rundir, a.name + '.raw')
        body = []
        if a.kind == 'dc':
            src, vals = a.sweeps[-1]
            step = vals[1] - vals[0] if len(vals) > 1 else 1.0
            body = ['dc v%s %s %s %s' % (src, fnum(vals[0]), fnum(vals[-1]), fnum(step))]
            loops = a.sweeps[:-1]
        elif a.kind == 'ac':
            body = ['ac lin 1 %s %s' % (fnum(a.freq), fnum(a.freq))]
            loops = a.sweeps
        elif a.kind == 'tran':
            # initial conditions with uic in both (VACASK icmode op + ic stops
            # with 'timestep too small' on the ff -40 C ring at reltol 1e-5)
            body = ['tran %s %s 0 %s%s' % (fnum(a.step), fnum(a.stop), fnum(a.maxstep or a.step),
                                           ' uic' if a.ic else '')]
            loops = []
        elif a.kind == 'noise':
            body = ['noise v(%s) v%s dec %d %s %s' % (a.out, a.insrc, a.ppd, fnum(a.fstart),
                                                     fnum(a.fstop)), 'setplot noise1']
            loops = []
        body.append('write %s%s' % (raw, ' onoise_spectrum inoise_spectrum'
                                    if a.kind == 'noise' else ''))
        # nested foreach loops over the outer sweeps
        lines = []
        for depth, (src, vals) in enumerate(loops):
            lines.append('foreach s%d %s' % (depth, ' '.join(fnum(v) for v in vals)))
            lines.append('alter v%s dc = $s%d' % (src, depth))
        lines += body
        lines += ['end'] * len(loops)
        out.append('set appendwrite')
        out += lines
        out.append('unset appendwrite')
    out.append('.endc')
    out.append('.end')
    return '\n'.join(out) + '\n'


def vc_deck(case, libdir, rundir, mos_params=None):
    lib = os.path.join(libdir, MAIN)
    out = [case.name]
    out += ['include "%s" section=%s' % (lib, s) for s in case.vc_sections or case.sections]
    out.append('model vsource vsource')
    for name, (p, n, dc, ac) in case.sources.items():
        pul = ''
        if name in case.pulses:
            v0, v1, td, tr, tf, pw, per = case.pulses[name]
            pul = (' type="pulse" val0=%s val1=%s delay=%s rise=%s fall=%s width=%s period=%s'
                   % tuple(fnum(v) for v in (v0, v1, td, tr, tf, pw, per)))
        out.append('v%s (%s %s) vsource dc=%s%s%s' % (name, p, n, fnum(dc), ' mag=1' if ac else '',
                                                      pul))
    if case.isources:
        out.append('model isource isource')
    for name, (p, n, pul) in case.isources.items():
        out.append('i%s (%s %s) isource dc=0 type="pulse" val0=%s val1=%s delay=%s rise=%s '
                   'fall=%s width=%s period=%s' % ((name, p, n) + tuple(fnum(v) for v in pul)))
    for kind, inst, master, nodes, params in case.elements:
        prefix = {'x': 'x', 'd': 'd', 'q': 'q'}[kind]
        if kind == 'x' and master in MOS_SUBCKTS and mos_params:
            params = collections.OrderedDict(params, **mos_params)
        # the subcircuit / device multiplier: ngspice m, VACASK $mfactor
        params = collections.OrderedDict(('$mfactor' if k == 'm' else k, v)
                                         for k, v in params.items())
        out.append('%s%s (%s) %s %s' % (prefix, inst, ' '.join(nodes), master,
                                        ' '.join('%s=%s' % (k, pstr(v)) for k, v in params.items())))
    if case.ccvs:
        out.append('model ccvs ccvs')
    for name, p, n, ctl, gain in case.ccvs:
        out.append('h%s (%s %s) ccvs ctlinst="v%s" gain=%s' % (name, p, n, ctl, fnum(gain)))
    out.append('control')
    opts = dict(case.tol, **case.vc_options)
    out.append('  options temp=%s %s' % (fnum(case.temp),
                                         ' '.join('%s=%s' % (k, pstr(v)) for k, v in opts.items())))
    out.append('  save default')
    for a in case.analyses:
        for i, (src, vals) in enumerate(a.sweeps):
            out.append('  sweep %s_s%d instance="v%s" parameter="dc" values=[%s]' % (
                a.name, i, src, ', '.join(fnum(v) for v in vals)))
        if a.kind == 'dc':
            out.append('  analysis %s op' % a.name)
        elif a.kind == 'ac':
            out.append('  analysis %s ac values=[%s]' % (a.name, fnum(a.freq)))
        elif a.kind == 'tran':
            ic = ''
            if a.ic:
                ic = ' icmode="uic" ic={%s}' % ', '.join('"%s", %s' % (n, fnum(v))
                                                         for n, v in a.ic.items())
            out.append('  analysis %s tran stop=%s step=%s maxstep=%s%s' % (
                a.name, fnum(a.stop), fnum(a.step), fnum(a.maxstep or a.step), ic))
        elif a.kind == 'noise':
            out.append('  analysis %s noise out="%s" in="v%s" from=%s to=%s mode="dec" points=%d'
                       % (a.name, a.out, a.insrc, fnum(a.fstart), fnum(a.fstop), a.ppd))
    out.append('endc')
    return '\n'.join(out) + '\n'


# ---------------------------------------------------------------------------
# running

def ng48_library(work):
    """Copy of the ngspice library with the BSIM4 cards at version 4.8.3 and
    without aigs (ngspice's BSIM4v5 ignores it, VACASK leaves it out)."""
    dst = os.path.join(work, 'lib_ng48')
    stamp = source_digest(NG_LIB)
    if os.path.isdir(dst):
        try:
            if open(os.path.join(dst, '.source_md5')).read() == stamp:
                return dst
        except OSError:
            pass
        shutil.rmtree(dst)          # made from an older ngspice library
    tmp = dst + '.tmp'
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(NG_LIB, tmp)
    nver = naigs = 0
    p = os.path.join(tmp, 'model_wrapper1_hsp.lib')
    s = open(p).read()
    s, nsa = re.subn(r'(?i)\b(sa|sb|sd) = (sa|sb|sd)\b', lambda m: "%s = '%s*0.9'" % (
        m.group(1), m.group(2)), s)
    if nsa != 39:
        raise RuntimeError('ng48 library: %d sa/sb/sd replacements' % nsa)
    open(p, 'w').write(s)
    for fn in os.listdir(os.path.join(tmp, 'mos')):
        p = os.path.join(tmp, 'mos', fn)
        s = open(p).read()
        s, n1 = re.subn(r'(?i)\bversion(\s*)=(\s*)4\.5\b', r'version\1=\g<2>4.8.3', s)
        s, n2 = re.subn(r"(?i)\baigs\s*=\s*('[^']*'|\S+)", '', s)
        nver += n1
        naigs += n2
        open(p, 'w').write(s)
    if nver != 76 or naigs != 2:
        raise RuntimeError('ng48 library: %d version and %d aigs replacements' % (nver, naigs))
    open(os.path.join(tmp, '.source_md5'), 'w').write(stamp)
    os.rename(tmp, dst)
    return dst


def v8_library(work):
    """The library ngspice2vacask.py writes with --bsim4 v8 (sp_bsim4v8 and the
    BSIM4.5 zero-area junctions), remade when the ngspice library or the
    translator change."""
    dst = os.path.join(work, 'lib_vc8')
    h = hashlib.md5(source_digest(NG_LIB).encode())
    for fn in ('ngspice2vacask.py', 'osdi_params.json'):
        h.update(open(os.path.join(HERE, fn), 'rb').read())
    stamp = h.hexdigest()
    try:
        if open(os.path.join(dst, '.source_md5')).read() == stamp:
            return dst
    except OSError:
        pass
    tmp = dst + '.tmp'
    shutil.rmtree(tmp, ignore_errors=True)
    p = subprocess.run([sys.executable, os.path.join(HERE, 'ngspice2vacask.py'), '--bsim4', 'v8',
                        '--out', tmp], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if p.returncode != 0:
        raise RuntimeError('v8 library: ngspice2vacask.py failed:\n' + p.stdout.decode())
    open(os.path.join(tmp, '.source_md5'), 'w').write(stamp)
    shutil.rmtree(dst, ignore_errors=True)
    os.rename(tmp, dst)
    return dst


def ng47_library(work, vclib):
    """The library under test with ngspice-47's mobility line in sp_bsim4v5
    (vc47: the code ngspice-47 runs)."""
    dst = os.path.join(work, 'lib_vc47')
    stamp = source_digest(vclib)
    try:
        if open(os.path.join(dst, '.source_md5')).read() == stamp:
            return dst
    except OSError:
        pass
    tmp = dst + '.tmp'
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(vclib, tmp)
    va = os.path.join(tmp, 'osdi', 'bsim4v5.va')
    text = open(va).read()
    if text.count(U47_FIXED) != 1:
        raise RuntimeError('%s: %d lines %r (want 1)' % (va, text.count(U47_FIXED), U47_FIXED))
    open(va, 'w').write(text.replace(U47_FIXED, U47_BUG))
    open(os.path.join(tmp, '.source_md5'), 'w').write(stamp)
    shutil.rmtree(dst, ignore_errors=True)
    os.rename(tmp, dst)
    return dst


def uses_mos(case):
    """A case with MOS devices (the only part the set-ups other than ng45 /
    vc change)."""
    return any(e[2] in MOS_SUBCKTS for e in case.elements)


def source_digest(root):
    """md5 over the relative paths and contents of every file under root."""
    h = hashlib.md5()
    for dirpath, dirs, files in os.walk(root):
        dirs.sort()
        for fn in sorted(files):
            path = os.path.join(dirpath, fn)
            h.update(os.path.relpath(path, root).encode() + b'\0')
            h.update(open(path, 'rb').read())
    return h.hexdigest()


SPICEINIT = '* written by compare.py\nset ngbehavior=hsa\nset num_threads=1\n'


def run_one(case, setup, work, libs, timeout):
    rundir = os.path.join(work, case.name, setup)
    shutil.rmtree(rundir, ignore_errors=True)
    os.makedirs(rundir)
    t0 = time.time()
    if setup.startswith('vc'):
        deck = os.path.join(rundir, 'deck.sim')
        open(deck, 'w').write(vc_deck(case, case.libs.get(setup, libs[setup]), rundir,
                                      {'bsim45_jct': 0} if setup == 'vc48' else None))
        cmd = ['vacask', 'deck.sim']
    else:
        deck = os.path.join(rundir, 'deck.sp')
        open(deck, 'w').write(ng_deck(case, case.libs.get(setup, libs[setup]), rundir))
        open(os.path.join(rundir, '.spiceinit'), 'w').write(SPICEINIT)
        cmd = ['ngspice', '-b', 'deck.sp']
    try:
        p = subprocess.run(cmd, cwd=rundir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout)
        log = p.stdout.decode('latin-1')
        rc = p.returncode
    except subprocess.TimeoutExpired:
        log, rc = 'timeout', -1
    open(os.path.join(rundir, 'log.txt'), 'w').write(log)
    res = {'rc': rc, 'time': time.time() - t0, 'plots': {}, 'errors': []}
    bad = [l for l in log.splitlines() if re.search(
        r'(?i)\berror\b|could not find|not found|unknown|failed|abort', l)
        and 'warning' not in l.lower()]
    if rc != 0 or bad:
        res['errors'] = bad[:10] or ['exit code %d' % rc]
    for a in case.analyses:
        path = os.path.join(rundir, a.name + '.raw')
        if os.path.exists(path):
            try:
                res['plots'][a.name] = read_raw(path)
            except Exception as e:      # noqa: BLE001
                res['errors'].append('%s: %s' % (path, e))
        else:
            res['errors'].append('%s.raw missing' % a.name)
    return res


# ---------------------------------------------------------------------------
# comparison

def merge_plots(plots):
    """Concatenate the plots of one analysis (ngspice writes one per loop)."""
    keys = None
    for _, d in plots:
        keys = set(d) if keys is None else keys & set(d)
    return {k: np.concatenate([d[k] for _, d in plots]) for k in sorted(keys or [])}


FLOORS_DC = (1e-15, 1e-12, 1e-9)
FLOORS_AC = (1e-18, 1e-15, 1e-12)
VFLOOR = 1e-6                                  # node voltages (vprobes): |dv| / (|v| + 1 uV)


def compare_vectors(a, b, floor):
    """max |a-b| / (|b| + floor) and its index."""
    a, b = np.asarray(a), np.asarray(b)
    if a.shape != b.shape:
        return None, None
    err = np.abs(a - b) / (np.abs(b) + floor)
    i = int(np.argmax(err)) if err.size else 0
    return float(err[i]) if err.size else 0.0, i


def noise_psd(d):
    """(output noise PSD, power gain): VACASK onoise / gain; ngspice
    onoise_spectrum is a density (V/sqrt(Hz)), its gain (onoise / inoise)^2,
    nan where the output noise is 0 or ngspice clamped the gain to N_MINGAIN
    (1e-20, noisean.c)."""
    if 'v(onoise)' in d:
        return d['v(onoise)'].real, d['v(gain)'].real
    on, inn = np.abs(d['v(onoise_spectrum)']), np.abs(d['v(inoise_spectrum)'])
    with np.errstate(divide='ignore', invalid='ignore'):
        g = np.where((on > 0) & (inn > 0), (on / np.where(inn > 0, inn, 1)) ** 2, np.nan)
    g = np.where(g <= 1.000001e-20, np.nan, g)
    return on ** 2, g


def compare_case(case, results, pair):
    """Every current (and tran probe voltage) of setup pair[0] against pair[1]."""
    ra, rb = results[pair[0]], results[pair[1]]
    out = collections.OrderedDict()
    for a in case.analyses:
        if a.name not in ra['plots'] or a.name not in rb['plots']:
            out[a.name] = {'error': 'missing'}
            continue
        da, db = merge_plots(ra['plots'][a.name]), merge_plots(rb['plots'][a.name])
        entry = collections.OrderedDict()
        if a.kind == 'tran':
            ta, tb = da['time'], db['time']
            for node in a.probes:
                k = 'v(%s)' % node
                if k not in da or k not in db:
                    entry[k] = {'error': 'missing'}
                    continue
                # compare on the later half of the common time span
                t = np.linspace(max(ta[0], tb[0]), min(ta[-1], tb[-1]), 2001)
                va, vb = np.interp(t, ta, da[k].real), np.interp(t, tb, db[k].real)
                e = float(np.max(np.abs(va - vb)))
                entry[k] = {'max_abs': e}
            for mname, func in case.metrics:
                try:
                    x, y = func(da), func(db)
                    entry[mname] = {'a': x, 'b': y, 'rel': abs(x - y) / abs(y) if y else None}
                except Exception as e:      # noqa: BLE001
                    entry[mname] = {'error': str(e)}
            out[a.name] = entry
            continue
        if a.kind == 'noise':
            fa, fb = da['frequency'].real, db['frequency'].real
            if fa.shape != fb.shape or np.max(np.abs(fa / fb - 1)) > 1e-9:
                entry['_freq'] = {'error': 'noise frequencies differ'}
            else:
                for k, x, y in zip(('n(onoise)', 'n(gain)'), noise_psd(da), noise_psd(db)):
                    with np.errstate(divide='ignore', invalid='ignore'):
                        err = np.where((x == y) | np.isnan(x) | np.isnan(y), 0.0,
                                       np.abs(x - y) / np.abs(y))
                    i = int(np.argmax(err))
                    r = float(err[i])
                    entry[k] = {'rel': r, 'rel_pa': r, 'rel_na': r, 'at': i, 'a': float(x[i]),
                                'b': float(y[i]), 'npts': int(x.size)}
            out[a.name] = entry
            continue
        # sweep points must line up: compare the source node voltages (dc)
        if a.kind == 'dc':
            for src, _ in a.sweeps:
                node = case.sources[src][0]
                k = 'v(%s)' % node
                if k in da and k in db and (da[k].shape != db[k].shape or
                                            np.max(np.abs(da[k] - db[k])) > 1e-9):
                    entry['_sweep'] = {'error': 'sweep points differ (%s)' % k}
        for k in sorted(set(da) & set(db)):
            if not k.startswith('i('):
                continue
            va, vb = da[k], db[k]
            # floors: strict (solver noise level), pA and nA (dc; ac 1e-3 of it)
            floors = FLOORS_DC if a.kind == 'dc' else FLOORS_AC
            rel, idx = compare_vectors(va, vb, floors[0])
            if rel is None:
                entry[k] = {'error': 'shape %s / %s' % (va.shape, vb.shape)}
                continue
            entry[k] = {'rel': rel, 'at': idx, 'a': complex(va[idx]) if np.iscomplexobj(va)
                        else float(va[idx]), 'b': complex(vb[idx]) if np.iscomplexobj(vb)
                        else float(vb[idx]), 'npts': int(va.size),
                        'rel_pa': compare_vectors(va, vb, floors[1])[0],
                        'rel_na': compare_vectors(va, vb, floors[2])[0],
                        'max_b': float(np.max(np.abs(vb))) if vb.size else 0.0}
        for node in case.vprobes:
            k = 'v(%s)' % node
            if k not in da or k not in db:
                entry[k] = {'error': 'missing'}
                continue
            rel, idx = compare_vectors(da[k], db[k], VFLOOR)
            if rel is None:
                entry[k] = {'error': 'shape %s / %s' % (da[k].shape, db[k].shape)}
                continue
            entry[k] = {'rel': rel, 'rel_pa': rel, 'rel_na': rel, 'at': idx,
                        'a': abs(complex(da[k][idx])), 'b': abs(complex(db[k][idx])),
                        'npts': int(da[k].size)}
        out[a.name] = entry
    return out


# ---------------------------------------------------------------------------
# suites

def um(x):
    return x * 1e-6


MOS = {
    # class: (polarity, vdd, [(subckt, [(w um, l um, nf), ...])])
}

SVT_GEOMS = [(0.12, 0.06, 1), (0.15, 0.08, 1), (0.3, 0.2, 1), (0.5, 0.5, 1), (1, 0.7, 1),
             (1, 1, 1), (10, 10, 1), (0.2, 0.1, 1), (2, 0.06, 1), (4, 0.06, 4), (1, 0.06, 1),
             (0.6, 0.3, 2), (0.13, 0.065, 1), (7, 3, 1)]
HVT_L_N = [0.06, 0.08, 0.2, 0.5, 0.7, 1, 10, 0.07, 0.12, 0.3, 0.6, 0.85, 5]
HVT_L_P = [0.06, 0.08, 0.1, 0.2, 0.5, 0.7, 1, 10, 0.09, 0.12, 0.3, 0.6, 0.85, 5]
HVT_W = [0.12, 0.15, 0.3, 0.5, 1, 10, 0.13, 0.2, 0.4, 0.7, 5]
HVT_NF = [(1, 2), (0.3, 2), (0.24, 2), (0.6, 2), (20, 2), (4, 4), (1.2, 4), (2, 2),
          # the per finger operation order of the bin selection matters here
          (5.25, 35), (10.5, 35), (18.5, 37), (37, 37)]


def hvt_geoms(lvals):
    g = [(1, l, 1) for l in lvals]
    g += [(w, 0.06, 1) for w in HVT_W] + [(w, 1, 1) for w in HVT_W]
    g += [(w, l, nf) for w, nf in HVT_NF for l in (0.06, 1)]
    return sorted(set(g))


# minimum sizes as in libs.tech/magic/ics55.tcl (DRC and model lmin / wmin)
IO25_GEOMS = [(0.21, 0.28, 1), (0.4, 0.3, 1), (1, 1, 1), (10, 0.28, 1), (2, 0.3, 2),
              (5, 5, 1), (20, 20, 1)]
OD33N_GEOMS = [(0.21, 0.5, 1), (0.4, 0.6, 1), (1, 1, 1), (10, 0.5, 1), (2, 0.6, 2),
               (5, 5, 1), (20, 20, 1)]
OD33P_GEOMS = [(0.21, 0.4, 1), (0.4, 0.5, 1), (1, 1, 1), (10, 0.4, 1), (2, 0.5, 2),
               (5, 5, 1), (20, 20, 1)]
# nnat1p2_lp at w = 0.82 .. 1u, l = 0.9 .. 2u had a negative vsat above 113 C (vendor
# vsat_qq table; ngspice stopped with a fatal parameter check): the ngspice copy
# floors vsat(T) at half its 25 C value since 2026-12-15 (w = 1u, l = 1u / 2u and
# w = 0.9u below)
NAT12_GEOMS = [(0.5, 0.7, 1), (1, 0.7, 1), (1.2, 1, 1), (10, 10, 1), (2, 0.7, 2), (3, 2, 1),
               (1, 1, 1), (1, 2, 1), (0.9, 1, 1)]
NAT25_GEOMS = [(0.5, 2, 1), (1, 2, 1), (10, 10, 1), (2, 2, 2), (4, 5, 1)]

MOS_CLASSES = collections.OrderedDict([
    ('core_n', (1, 1.2, [('nm1p2_svt_lp', SVT_GEOMS), ('nm1p2_lvt_lp', SVT_GEOMS),
                         ('nm1p2_hvt_lp', hvt_geoms(HVT_L_N)), ('nnat1p2_lp', NAT12_GEOMS)])),
    ('core_p', (-1, 1.2, [('pm1p2_svt_lp', SVT_GEOMS), ('pm1p2_lvt_lp', SVT_GEOMS),
                          ('pm1p2_hvt_lp', hvt_geoms(HVT_L_P))])),
    ('io25_n', (1, 2.5, [('nm2p5_lp', IO25_GEOMS), ('nnat2p5_lp', NAT25_GEOMS)])),
    ('io25_p', (-1, 2.5, [('pm2p5_lp', IO25_GEOMS)])),
    ('od33_n', (1, 3.3, [('nmod3p3_lp', OD33N_GEOMS), ('nnatod3p3_lp', NAT25_GEOMS)])),
    ('od33_p', (-1, 3.3, [('pmod3p3_lp', OD33P_GEOMS)])),
])


def mos_case(name, suite, corner, temp, cls, extra_sections=(), inst_params=None,
             geoms_filter=None, section=None, extra_geoms=None):
    pol, vdd, devs = MOS_CLASSES[cls]
    c = Case(name, suite, [section or '%s_mos' % corner] + list(extra_sections), temp)
    c.vsrc('g', 'g')
    c.vsrc('d', 'd')
    c.vsrc('b', 'b')
    i = 0
    for sub, geoms in devs:
        for w, l, nf in list(geoms) + list((extra_geoms or {}).get(sub, [])):
            if geoms_filter and not geoms_filter(sub, w, l, nf):
                continue
            i += 1
            # ammeters: drain, gate, bulk
            c.vsrc('md%d' % i, 'd', 'd%d' % i)
            c.vsrc('mg%d' % i, 'g', 'g%d' % i)
            c.vsrc('mb%d' % i, 'b', 'b%d' % i)
            params = collections.OrderedDict(w=um(w), l=um(l), nf=nf)
            params.update(inst_params or {})
            c.x('m%d' % i, sub, ['d%d' % i, 'g%d' % i, '0', 'b%d' % i], **params)
            c.note += '%d %s w=%gu l=%gu nf=%d\n' % (i, sub, w, l, nf)
    return c, pol, vdd


def suite_mos_dc(corners_temps):
    cases = []
    for corner, temp in corners_temps:
        for cls in MOS_CLASSES:
            c, pol, vdd = mos_case('mos_dc_%s_%s_%s' % (corner, fmt_t(temp), cls), 'mos_dc',
                                   corner, temp, cls)
            vg = [pol * vdd * k / 24 for k in range(25)]
            vd = [pol * vdd * k / 24 for k in range(25)]
            c.analyses.append(Analysis('idvg', 'dc', [('b', [0]), ('d', [pol * 0.05, pol * vdd]),
                                                      ('g', vg)]))
            c.analyses.append(Analysis('idvd', 'dc', [('b', [0]), ('g', [pol * vdd / 2, pol * vdd]),
                                                      ('d', vd)]))
            c.analyses.append(Analysis('body', 'dc', [('d', [pol * vdd]),
                                                      ('b', [-pol * vdd / 2, pol * 0.3]),
                                                      ('g', vg)]))
            cases.append(c)
    return cases


def suite_mos_ac(corners_temps):
    cases = []
    for corner, temp in corners_temps:
        for cls in MOS_CLASSES:
            c, pol, vdd = mos_case('mos_ac_%s_%s_%s' % (corner, fmt_t(temp), cls), 'mos_ac',
                                   corner, temp, cls)
            c.sources['g'] = ('g', '0', 0.0, True)
            vg = [pol * vdd * k / 8 for k in range(9)]
            c.analyses.append(Analysis('cv', 'ac', [('b', [0]), ('d', [0, pol * vdd]), ('g', vg)],
                                       freq=1e6))
            cases.append(c)
    return cases


def suite_mos_sw(corners_temps):
    """MOS driven from the drain (a switch / MOS resistor in ac): the channel
    conductance and Cdd at Vds = 0 and the drain junction capacitance at zero
    bias, where BSIM4 sets Vdseff, VdseffCV and the junction charges to a
    constant and hand-codes their derivatives (a Verilog-A port must keep
    them); 50 mV and a reverse biased body next to them. as = ad = 0 (the
    subcircuit default) and with drawn junctions (jct)."""
    cases = []
    for corner, temp, jct in corners_temps:
        for cls in MOS_CLASSES:
            name = 'mos_sw_%s_%s_%s%s' % (corner, fmt_t(temp), cls, '_jct' if jct else '')
            c, pol, vdd = mos_case(name, 'mos_sw', corner, temp, cls,
                                   inst_params={'ad': 0.5e-12, 'as': 0.5e-12, 'pd': 3e-6, 'ps': 3e-6}
                                   if jct else None)
            c.sources['d'] = ('d', '0', 0.0, True)
            c.analyses.append(Analysis('gds', 'ac', [('b', [0, -pol * vdd / 2]),
                                                     ('g', [0, pol * vdd / 2, pol * vdd]),
                                                     ('d', [0, pol * 0.05])], freq=1e6))
            cases.append(c)
    return cases


# devices on the stress factor floor of the ngspice copy (2026-12-15; the vendor
# Kstress_vth0 is 0 there): nnat1p2_lp w = 1u / 0.99u at l = 1u (NAT12_GEOMS has the
# first), pm2p5_lp w = 3.29u per finger
LOD_FLOOR_GEOMS = {'nnat1p2_lp': [(0.99, 1, 1)],
                   'pm2p5_lp': [(3.29, 0.28, 1), (3.5, 1, 1), (6.58, 0.28, 2)]}


def suite_mos_lod(corners_temps):
    """Stress (LOD: sa / sb / sd) and well proximity (WPE: sca / scb / scc)
    away from the subcircuit defaults. ngspice-47 drops their low field
    mobility factor (b4v5temp.c: u0temp from pParam after the stress code), so
    vc differs from ng45 here by design; vc47 (ngspice-47's form) must not.
    Includes the devices on the stress factor floor (LOD_FLOOR_GEOMS)."""
    variants = (('sa02', {'sa': 0.2e-6, 'sb': 0.2e-6}),
                ('sa2', {'sa': 2e-6, 'sb': 2e-6, 'sd': 0.3e-6}),
                ('wpe', {'sca': 20.0, 'scb': 0.05, 'scc': 0.005}))
    cases = []
    for corner, temp in corners_temps:
        for cls in MOS_CLASSES:
            for vname, params in variants:
                # the native MOS subcircuits have no sca / scb / scc (no well); ngspice-47
                # ignores an unknown subcircuit parameter, VACASK stops on it
                flt = (lambda sub, w, l, nf: 'nat' not in sub) if 'sca' in params else None
                c, pol, vdd = mos_case('mos_lod_%s_%s_%s_%s' % (corner, fmt_t(temp), cls, vname),
                                       'mos_lod', corner, temp, cls, inst_params=params,
                                       geoms_filter=flt, extra_geoms=LOD_FLOOR_GEOMS)
                vg = [pol * vdd * k / 12 for k in range(13)]
                c.analyses.append(Analysis('idvg', 'dc', [('b', [0]), ('d', [pol * 0.05, pol * vdd]),
                                                          ('g', vg)]))
                cases.append(c)
    return cases


def suite_pre():
    """Pre-layout MOS (prelayout=1: the contact to poly edge capacitance in
    cgso / cgdo / cgbo / cf of 9 of the 13 MOS cards). ngspice: <corner>_mos and
    pre_layout after it (the vendor usage, prelayout a global switch) against
    VACASK <corner>_mos_pre (no global parameters); <corner>_mos_pre in both;
    the instance parameter overriding the section in both."""
    cases = []
    for corner, temp, classes in (('tt', 27, list(MOS_CLASSES)), ('ff', 125, ['core_n', 'core_p']),
                                  ('ss', -40, ['io25_p', 'od33_n'])):
        for cls in classes:
            c, pol, vdd = mos_case('pre_ac_%s_%s_%s' % (corner, fmt_t(temp), cls), 'pre',
                                   corner, temp, cls, extra_sections=['pre_layout'])
            c.vc_sections = ['%s_mos_pre' % corner]
            c.sources['g'] = ('g', '0', 0.0, True)
            vg = [pol * vdd * k / 8 for k in range(9)]
            c.analyses.append(Analysis('cv', 'ac', [('b', [0]), ('d', [0, pol * vdd]), ('g', vg)],
                                       freq=1e6))
            cases.append(c)
    for section, value in (('tt_mos_pre', None), ('tt_mos_pre', 0), ('tt_mos', 1)):
        tag = section + ('' if value is None else '_inst%d' % value)
        c, pol, vdd = mos_case('pre_%s_core_n' % tag, 'pre', 'tt', 27, 'core_n',
                               inst_params=None if value is None else {'prelayout': value},
                               section=section)
        c.sources['g'] = ('g', '0', 0.0, True)
        c.analyses.append(Analysis('cv', 'ac', [('b', [0]), ('d', [0, 1.2]),
                                                ('g', [0, 0.6, 1.2])], freq=1e6))
        cases.append(c)
    return cases


# ---------------------------------------------------------------------------
# diodes, BJTs, resistors, varactors, MOM capacitors, transient

def lin(a, b, n):
    return [a + (b - a) * k / (n - 1) for k in range(n)]


DIODES = ['dio_1p2_np_pw_lp', 'dio_1p2_pp_nw_lp', 'dio_1p2_np_psub_nt_lp', 'dio_1p2_np_pw_hvt_lp',
          'dio_1p2_pp_nw_hvt_lp', 'dio_1p2_np_pw_lvt_lp', 'dio_1p2_pp_nw_lvt_lp',
          'dio_2p5_np_pw_lp', 'dio_2p5_pp_nw_lp', 'dio_2p5_np_psub_nt_lp', 'dio_1p2_nw_psub_lp',
          'dio_1p2_np_pw_dnw_lp', 'dio_1p2_pw_dnw_lp', 'dio_1p2_dnw_psub_lp', 'parasitic_nwd',
          'parasitic_rwd', 'parasitic_dnwd']
# area / pj as given (the xschem symbols), the model's defaults, and w / l
# (level 3: scaled by .option scale in ngspice, by $scale in VACASK, hence
# options scale=0.9 in the VACASK decks)
DIO_GEOMS = [dict(area=1e-12, pj=4e-6), dict(), dict(w=1e-6, l=2e-6), dict(area=4e-12, pj=8e-6, m=3)]


def dio_case(name, suite, corner, temp, ac=False, bigrs=False):
    """bigrs: only the native diode at its model area (3600 um2): 36 S of
    series conductance, one ulp of 2 V is 1.6e-14 A of residual, so VACASK
    cannot reach abstol 1e-15 there (that case runs at 1e-13, the others at
    1e-15: at 1e-13 VACASK keeps sweep points with ~3e-14 A of error)."""
    c = Case(name, suite, ['%s_dio' % corner], temp)
    c.vc_options['scale'] = 0.9
    if bigrs:
        c.tol['abstol'] = 1e-13
    c.vsrc('a', 'a', ac=ac)
    i = 0
    for model in DIODES:
        for g in DIO_GEOMS:
            if bigrs != (model == 'dio_1p2_np_psub_nt_lp' and not g):
                continue
            i += 1
            c.vsrc('md%d' % i, 'a', 'a%d' % i)
            c.dev('d', 'd%d' % i, model, ['a%d' % i, '0'], **g)
            c.note += '%d %s %s\n' % (i, model, g)
    return c


def suite_dio(cts):
    cases = []
    for corner, temp in cts:
        for big in (False, True):
            tag = '_bigrs' if big else ''
            c = dio_case('dio_dc_%s_%s%s' % (corner, fmt_t(temp), tag), 'dio', corner, temp,
                         bigrs=big)
            c.analyses.append(Analysis('iv', 'dc', [('a', lin(-3, 1, 81))]))
            cases.append(c)
            c = dio_case('dio_ac_%s_%s%s' % (corner, fmt_t(temp), tag), 'dio', corner, temp,
                         ac=True, bigrs=big)
            c.analyses.append(Analysis('cv', 'ac', [('a', [-3, -1, 0, 0.3, 0.6])], freq=1e6))
            cases.append(c)
    return cases


BJTS = ['v%s%s_%dx_lp' % (t, v, s) for t in ('npn', 'pnp') for v in ('1p2', '2p5') for s in (2, 5, 10)]


def bjt_case(name, corner, temp, pol, kind):
    """kind gummel: Vbc = 0, Vbe swept (npn: base and collector on source b,
    pnp: emitter on source e); output: base on source b, collector swept."""
    c = Case(name, 'bjt', ['%s_bjt' % corner], temp)
    devs = [b for b in BJTS if b[1:4] == ('npn' if pol > 0 else 'pnp')]
    c.vsrc('b', 'b', ac=(kind == 'gummel'))
    if kind == 'gummel' and pol < 0:
        c.vsrc('e', 'e', ac=False)
    if kind == 'output':
        c.vsrc('c', 'c')
    for i, d in enumerate(devs, 1):
        if kind == 'gummel' and pol > 0:
            nodes = {'c': 'b', 'b': 'b', 'e': '0'}
        elif kind == 'gummel':
            nodes = {'c': '0', 'b': '0', 'e': 'e'}
        else:
            nodes = {'c': 'c', 'b': 'b', 'e': '0'}
        for t in 'cbe':
            c.vsrc('m%s%d' % (t, i), nodes[t], '%s%d' % (t, i))
        # mismod_bjt: the default (0 since 2026-12-15; the vendor's 1 drew
        # mismatch in corner runs)
        c.x('q%d' % i, d, ['c%d' % i, 'b%d' % i, 'e%d' % i])
        c.note += '%d %s\n' % (i, d)
    return c


def suite_bjt(cts):
    cases = []
    for corner, temp in cts:
        for pol, tag in ((1, 'npn'), (-1, 'pnp')):
            c = bjt_case('bjt_gummel_%s_%s_%s' % (corner, fmt_t(temp), tag), corner, temp, pol,
                         'gummel')
            src = 'b' if pol > 0 else 'e'
            c.analyses.append(Analysis('gummel', 'dc', [(src, lin(0.2, 1.0, 33))]))
            if pol > 0:
                c.analyses.append(Analysis('ac', 'ac', [('b', [0.5, 0.7, 0.8])], freq=1e6))
            cases.append(c)
            c = bjt_case('bjt_output_%s_%s_%s' % (corner, fmt_t(temp), tag), corner, temp, pol,
                         'output')
            c.analyses.append(Analysis('output', 'dc', [('b', [pol * 0.65, pol * 0.75]),
                                                        ('c', lin(0, pol * 1.5, 31))]))
            cases.append(c)
    return cases


RES_TYPES = ['ndif', 'pdif', 'npo', 'ppo', 'hrpo', 'nwsti', 'nwaa', 'ndif_sab', 'pdif_sab',
             'npo_sab', 'ppo_sab', 'm1', 'm2', 'm3', 'm4', 'm5', 'm6', 'm7', 'm8', 'tm2', 'alpa']
RES_SIZE = {'hrpo': (2, 10), 'nwsti': (2, 10), 'nwaa': (2, 10), 'alpa': (3, 10)}   # w, l (um)


def res_size(t):
    if t in RES_SIZE:
        return RES_SIZE[t]
    return (1, 10) if t.startswith('m') or t == 'tm2' else (1, 5)


def res_case(name, corner, temp, ac=False):
    c = Case(name, 'res', ['%s_res' % corner, '%s_dio' % corner], temp)
    c.vsrc('p', 'p', ac=ac)
    i = 0
    for t in RES_TYPES:
        w, l = res_size(t)
        for term, extra in (('2t', {}), ('3t', {}), ('2t', {'mr': 2}), ('3t', {'m': 2}),
                            ('2t', {'w': 2 * w, 'l': 3 * l})):
            i += 1
            sub = 're_%s_%s' % (t, term)
            params = collections.OrderedDict(w=um(w), l=um(l))
            for k, v in extra.items():
                params[k] = um(v) if k in ('w', 'l') else v
            c.vsrc('mp%d' % i, 'p', 'p%d' % i)
            c.vsrc('mn%d' % i, 'n%d' % i, '0')
            nodes = ['p%d' % i, 'n%d' % i]
            if term == '3t':
                c.vsrc('ms%d' % i, 's%d' % i, '0')
                nodes.append('s%d' % i)
            c.x('r%d' % i, sub, nodes, **params)
            c.note += '%d %s %s\n' % (i, sub, dict(params))
    return c


def suite_res(cts):
    cases = []
    for corner, temp in cts:
        c = res_case('res_dc_%s_%s' % (corner, fmt_t(temp)), corner, temp)
        c.analyses.append(Analysis('iv', 'dc', [('p', lin(-1, 1, 21))]))
        cases.append(c)
        c = res_case('res_ac_%s_%s' % (corner, fmt_t(temp)), corner, temp, ac=True)
        c.analyses.append(Analysis('ac', 'ac', [('p', [0, 1])], freq=1e8))
        cases.append(c)
    return cases


VARS = [('var1p2_npd_nw_lp', 1.2), ('var2p5_npd_nw_lp', 2.5)]


def suite_var(cts):
    cases = []
    for corner, temp in cts:
        for ac in (False, True):
            c = Case('var_%s_%s_%s' % ('ac' if ac else 'dc', corner, fmt_t(temp)), 'var',
                     ['%s_var' % corner], temp)
            c.ng_expand_m = True
            c.vsrc('g', 'g', ac=ac)
            i = 0
            for sub, vmax in VARS:
                for extra in ({}, {'mr': 2}, {'m': 2}, {'wr': um(5), 'lr': um(1), 'nf': 4}):
                    i += 1
                    params = collections.OrderedDict(wr=um(2), lr=um(0.5), nf=1)
                    params.update(extra)
                    c.vsrc('mg%d' % i, 'g', 'g%d' % i)
                    c.vsrc('mw%d' % i, 'w%d' % i, '0')
                    c.x('v%d' % i, sub, ['g%d' % i, 'w%d' % i], **params)
                    c.note += '%d %s %s\n' % (i, sub, dict(params))
            if ac:
                c.analyses.append(Analysis('cv', 'ac', [('g', lin(-2.5, 2.5, 21))], freq=1e6))
            else:
                c.analyses.append(Analysis('iv', 'dc', [('g', lin(-2.5, 2.5, 51))]))
            cases.append(c)
    return cases


def suite_mom(cts):
    cases = []
    for corner, temp in cts:
        c = Case('mom_ac_%s_%s' % (corner, fmt_t(temp)), 'mom', ['%s_mom' % corner], temp)
        c.ng_expand_m = True
        c.vsrc('a', 'a', ac=True)
        i = 0
        geoms = [dict(lf=um(4), nf=10, bm=1, tm=3), dict(lf=um(10), nf=20, bm=2, tm=5),
                 dict(lf=um(2), nf=6, bm=1, tm=2, mr=3), dict(lf=um(4), nf=10, bm=1, tm=3, m=2)]
        for sub in ('mom_2t', 'mom_3t'):
            for g in geoms:
                for sh in ((0, 1) if sub == 'mom_3t' else (None,)):
                    i += 1
                    params = collections.OrderedDict(g)
                    if sh is not None:
                        params['shielding'] = sh
                    c.vsrc('ma%d' % i, 'a', 'a%d' % i)
                    c.vsrc('mb%d' % i, 'b%d' % i, '0')
                    nodes = ['a%d' % i, 'b%d' % i]
                    if sub == 'mom_3t':
                        c.vsrc('mp%d' % i, 'p%d' % i, '0')
                        nodes.append('p%d' % i)
                    c.x('c%d' % i, sub, nodes, **params)
                    c.note += '%d %s %s\n' % (i, sub, dict(params))
        c.analyses.append(Analysis('cv', 'ac', [('a', [0, 1])], freq=1e6))
        cases.append(c)
        # nodes reached only through MOM caps / varactors: their DC voltage
        # comes from the 1e15 ohm ngspice puts across a behavioral C
        c = Case('mom_float_%s_%s' % (corner, fmt_t(temp)), 'mom',
                 ['%s_mom' % corner, '%s_var' % corner], temp)
        c.ng_expand_m = True
        c.vsrc('a', 'a')
        c.x('c1', 'mom_2t', ['a', 'f1'], lf=um(4), nf=10, bm=1, tm=3)
        c.x('c2', 'mom_2t', ['f1', '0'], lf=um(10), nf=20, bm=2, tm=5)
        c.x('c3', 'mom_3t', ['a', 'f2', 'f3'], lf=um(4), nf=10, bm=1, tm=3, shielding=1)
        c.x('c4', 'mom_2t', ['f2', '0'], lf=um(4), nf=10, bm=1, tm=3, m=2)
        c.x('v1', 'var2p5_npd_nw_lp', ['a', 'f4'], wr=um(2), lr=um(0.5), nf=1)
        c.x('v2', 'var2p5_npd_nw_lp', ['f4', 'f5'], wr=um(2), lr=um(0.5), nf=1, mr=2)
        c.x('v3', 'var1p2_npd_nw_lp', ['f5', '0'], wr=um(2), lr=um(0.5), nf=1, m=3)
        c.vprobes = ['f1', 'f2', 'f3', 'f4', 'f5']
        c.note = 'f1..f5 connect to the source only through capacitors\n'
        c.analyses.append(Analysis('iv', 'dc', [('a', lin(-1, 1, 21))]))
        cases.append(c)
    return cases


# noise: (case tag, sections, temperatures, builder). Each device's terminal
# current flows through a 0 V source into a 1 ohm ccvs, so the output PSD is
# the device's current noise (A^2/Hz), no load adds its own noise.
NOISE_MOS = [  # subckt, w, l (um), vgs, vds, extra, temperatures
    ('nm1p2_svt_lp', 2, 0.2, 0.7, 0.6, {}, (-40, 27, 125)),
    ('pm1p2_svt_lp', 2, 0.2, -0.7, -0.6, {}, (-40, 27, 125)),
    ('nm1p2_svt_lp', 2, 0.2, 0.3, 0.6, {}, (27,)),                  # weak inversion
    ('nm1p2_svt_lp', 4, 0.2, 0.7, 0.6, {'nf': 2, 'm': 2}, (27,)),
    ('nm1p2_lvt_lp', 2, 0.2, 0.7, 0.6, {}, (27,)),
    ('pm1p2_lvt_lp', 2, 0.2, -0.7, -0.6, {}, (27,)),
    ('nm1p2_hvt_lp', 2, 0.2, 0.7, 0.6, {}, (27,)),
    ('pm1p2_hvt_lp', 2, 0.2, -0.7, -0.6, {}, (27,)),
    ('nnat1p2_lp', 2, 1.2, 0.3, 0.6, {}, (27,)),
    ('nm2p5_lp', 2, 0.5, 1.2, 1.25, {}, (27, 125)),
    ('pm2p5_lp', 2, 0.5, -1.2, -1.25, {}, (27,)),
    ('nnat2p5_lp', 2, 2, 0.5, 1.25, {}, (27,)),
    ('nmod3p3_lp', 2, 0.6, 1.5, 1.65, {}, (27,)),
    ('pmod3p3_lp', 2, 0.6, -1.5, -1.65, {}, (27,)),
]
NOISE_F = dict(fstart=1.0, fstop=1e10, ppd=2)


def suite_noise():
    cases = []
    seen = set()
    for sub, w, l, vgs, vds, extra, temps in NOISE_MOS:
        for temp in temps:
            tag = sub + ('_wi' if abs(vgs) < 0.4 and 'nat' not in sub else '') + \
                ('_nf2m2' if extra else '')
            name = 'noise_%s_%s' % (tag, fmt_t(temp))
            assert name not in seen
            seen.add(name)
            c = Case(name, 'noise', ['tt_mos'], temp)
            c.vsrc('d', 'd', dc=vds)
            c.vsrc('g', 'g', dc=vgs, ac=True)
            c.vsrc('meas', 'd', 'd1')
            c.x('m1', sub, ['d1', 'g', '0', '0'], w=um(w), l=um(l), **extra)
            c.h('o', 'o', '0', 'meas')
            c.analyses.append(Analysis('nz', 'noise', out='o', insrc='g', **NOISE_F))
            cases.append(c)
    for model, va, temp in (('dio_1p2_np_pw_lp', 0.6, 27), ('dio_1p2_pp_nw_lp', 0.6, 27),
                            ('dio_2p5_np_pw_lp', 0.6, 125), ('dio_1p2_np_pw_lp', -1.0, 125)):
        c = Case('noise_%s_%s_%s' % (model, 'f' if va > 0 else 'r', fmt_t(temp)), 'noise',
                 ['tt_dio'], temp)
        c.vc_options['scale'] = 0.9
        c.vsrc('a', 'a', dc=va, ac=True)
        c.vsrc('meas', 'a', 'a1')
        c.dev('d', 'd1', model, ['a1', '0'], area=1e-12, pj=4e-6)
        c.h('o', 'o', '0', 'meas')
        c.analyses.append(Analysis('nz', 'noise', out='o', insrc='a', **NOISE_F))
        cases.append(c)
    for sub, npn in (('vnpn1p2_2x_lp', True), ('vpnp2p5_5x_lp', False)):
        c = Case('noise_%s_27' % sub, 'noise', ['tt_bjt'], 27)
        if npn:
            c.vsrc('c', 'c', dc=1.0)
            c.vsrc('b', 'b', dc=0.75, ac=True)
            c.vsrc('meas', 'c', 'c1')
            c.x('q1', sub, ['c1', 'b', '0'])
            ins = 'b'
        else:
            c.vsrc('e', 'e', dc=0.75, ac=True)
            c.vsrc('c', 'c', dc=-0.25)
            c.vsrc('meas', 'c', 'c1')
            c.x('q1', sub, ['c1', '0', 'e'])
            ins = 'e'
        c.h('o', 'o', '0', 'meas')
        c.analyses.append(Analysis('nz', 'noise', out='o', insrc=ins, **NOISE_F))
        cases.append(c)
    # library resistors (behavioral, noisy=1 since 2026-12-15: 4kT/R(v) at the
    # operating point), MOM / varactor (only the 1e15 ohm next to the C). m=2:
    # ngspice gives the multiplier to the resistor's B source but not to its
    # noise source (half the noise of two in parallel): N copies there
    for tag, sub, sec, params, temp in (
            ('', 're_hrpo_2t', ['tt_res', 'tt_dio'], dict(w=um(1), l=um(5)), 27),
            ('', 're_npo_2t', ['tt_res', 'tt_dio'], dict(w=um(1), l=um(5)), 27),
            ('', 're_ndif_2t', ['tt_res', 'tt_dio'], dict(w=um(1), l=um(10)), 125),
            ('_mr2', 're_ppo_3t', ['tt_res', 'tt_dio'], dict(w=um(1), l=um(5), mr=2), 27),
            ('_m2', 're_m1_2t', ['tt_res', 'tt_dio'], dict(w=um(1), l=um(10), m=2), -40),
            ('', 'mom_2t', ['tt_mom'], dict(lf=um(4), nf=10, bm=1, tm=3), 27),
            ('', 'var2p5_npd_nw_lp', ['tt_var'], dict(wr=um(2), lr=um(0.5), nf=1), 27)):
        c = Case('noise_%s%s_%s' % (sub, tag, fmt_t(temp)), 'noise', sec, temp)
        c.ng_expand_m = True
        c.vsrc('p', 'p', dc=0.5, ac=True)
        c.vsrc('meas', 'p', 'p1')
        nodes = ['p1', '0'] + (['0'] if sub.endswith('_3t') else [])
        c.x('r1', sub, nodes, **params)
        c.h('o', 'o', '0', 'meas')
        # ngspice's helper network of a behavioral C has a noisy 1e-9 ohm
        # resistor: + w^2 C^2 4kT 1e-9 (9e-36 A^2/Hz at 10 GHz on this MOM, the
        # 1e15 ohm gives 1.66e-35): up to 100 MHz it is below 1e-4
        f = dict(NOISE_F, fstop=1e10 if sub.startswith('re_') else 1e8)
        c.analyses.append(Analysis('nz', 'noise', out='o', insrc='p', **f))
        cases.append(c)
    return cases


def ring_period(node, vth):
    """Mean period from the rising vth crossings in the second half."""
    def f(d):
        t, v = d['time'].real, d['v(%s)' % node].real
        half = t >= t[-1] / 2
        t, v = t[half], v[half]
        k = np.nonzero((v[:-1] < vth) & (v[1:] >= vth))[0]
        tc = t[k] + (vth - v[k]) * (t[k + 1] - t[k]) / (v[k + 1] - v[k])
        if len(tc) < 3:
            raise ValueError('fewer than 3 crossings')
        return float(np.mean(np.diff(tc)))
    return f


def delay(nin, nout, vth, edge):
    """Delay from the first rising input crossing to the next output crossing."""
    def f(d):
        t = d['time'].real
        vi, vo = d['v(%s)' % nin].real, d['v(%s)' % nout].real
        def cross(v, rising, after):
            for k in range(len(t) - 1):
                if t[k + 1] <= after:
                    continue
                if (rising and v[k] < vth <= v[k + 1]) or (not rising and v[k] > vth >= v[k + 1]):
                    return t[k] + (vth - v[k]) * (t[k + 1] - t[k]) / (v[k + 1] - v[k])
            raise ValueError('no crossing')
        t0 = cross(vi, True, 0.0)
        return cross(vo, edge == 'rise', t0) - t0
    return f


# reltol 1e-4 and stop/4000 left 1e-3 .. 9e-3 of time step error in the ring
# periods (ngspice 4000 points, VACASK 9000 .. 21000); with these both agree to
# 5e-5. VACASK stops with 'timestep too small' at reltol 1e-6.
TRAN_TOL = dict(reltol=1e-5, abstol=1e-12, vntol=1e-7)


def suite_tran():
    cases = []
    # 11 stage ring oscillators: core svt / hvt / lvt and 2.5 V devices
    rings = [('svt', 'nm1p2_svt_lp', 'pm1p2_svt_lp', 1.2, 0.06, 0.5, 1.0, 'tt', 27),
             ('svt_ss125', 'nm1p2_svt_lp', 'pm1p2_svt_lp', 1.2, 0.06, 0.5, 1.0, 'ss', 125),
             ('svt_ffm40', 'nm1p2_svt_lp', 'pm1p2_svt_lp', 1.2, 0.06, 0.5, 1.0, 'ff', -40),
             ('hvt', 'nm1p2_hvt_lp', 'pm1p2_hvt_lp', 1.2, 0.06, 0.5, 1.0, 'tt', 27),
             ('lvt', 'nm1p2_lvt_lp', 'pm1p2_lvt_lp', 1.2, 0.06, 0.5, 1.0, 'tt', 27),
             ('io25', 'nm2p5_lp', 'pm2p5_lp', 2.5, 0.28, 1.0, 2.0, 'tt', 27),
             ('od33', 'nmod3p3_lp', 'pmod3p3_lp', 3.3, 0.5, 1.0, 2.0, 'tt', 27)]
    for tag, nm, pm, vdd, l, wn, wp, corner, temp in rings:
        c = Case('tran_ring_%s' % tag, 'tran', ['%s_mos' % corner], temp)
        c.tol = dict(TRAN_TOL)
        c.vsrc('dd', 'vdd', dc=vdd)
        n = 11
        for k in range(n):
            a, y = 'n%d' % k, 'n%d' % ((k + 1) % n)
            c.x('mn%d' % k, nm, [y, a, '0', '0'], w=um(wn), l=um(l), nf=1)
            c.x('mp%d' % k, pm, [y, a, 'vdd', 'vdd'], w=um(wp), l=um(l), nf=1)
        stop = 4e-9 if vdd < 2 else 40e-9
        # start: the operating point (every node at the switching threshold),
        # then a charge pulse into n0 (initial conditions failed in VACASK:
        # icmode op on the ff -40 C ring, uic on the 2.5 / 3.3 V rings)
        kick = 50e-12 if vdd < 2 else 200e-12
        c.ipulse('kick', '0', 'n0', 0.0, 1e-4 * vdd / 1.2, kick / 5, kick / 5, kick / 5, kick, 0.0)
        c.analyses.append(Analysis('tr', 'tran', stop=stop, step=stop / 20000,
                                   maxstep=stop / 20000, probes=['n0', 'n5']))
        c.metrics.append(('period', ring_period('n0', vdd / 2)))
        cases.append(c)
    # inverter driving a load: pulse input, delays (no initial condition)
    c = Case('tran_inv_svt', 'tran', ['tt_mos', 'tt_mom'], 27)
    c.tol = dict(TRAN_TOL)
    c.vsrc('dd', 'vdd', dc=1.2)
    c.pulse('in', 'in', '0', 0, 1.2, 0.2e-9, 20e-12, 20e-12, 1e-9, 2.5e-9)
    c.x('mn', 'nm1p2_svt_lp', ['out', 'in', '0', '0'], w=um(1), l=um(0.06), nf=2, m=2)
    c.x('mp', 'pm1p2_svt_lp', ['out', 'in', 'vdd', 'vdd'], w=um(2), l=um(0.06), nf=2, m=2)
    c.x('cl', 'mom_2t', ['out', '0'], lf=um(4), nf=10, bm=1, tm=3)
    c.analyses.append(Analysis('tr', 'tran', stop=5e-9, step=2.5e-13, maxstep=2.5e-13,
                               probes=['out']))
    c.metrics.append(('tphl', delay('in', 'out', 0.6, 'fall')))
    cases.append(c)
    return cases


MC_MOS = [('nm1p2_svt_lp', 1, 1.2, 0.5, 0.06), ('nm1p2_lvt_lp', 1, 1.2, 0.5, 0.06),
          ('nm1p2_hvt_lp', 1, 1.2, 0.5, 0.06), ('nnat1p2_lp', 1, 1.2, 1.0, 0.7),
          ('pm1p2_svt_lp', -1, 1.2, 0.5, 0.06), ('pm1p2_lvt_lp', -1, 1.2, 0.5, 0.06),
          ('pm1p2_hvt_lp', -1, 1.2, 0.5, 0.06), ('nm2p5_lp', 1, 2.5, 1.0, 0.28),
          ('pm2p5_lp', -1, 2.5, 1.0, 0.28), ('nnat2p5_lp', 1, 2.5, 1.0, 2.0),
          ('nmod3p3_lp', 1, 3.3, 1.0, 0.5), ('pmod3p3_lp', -1, 3.3, 1.0, 0.4),
          ('nnatod3p3_lp', 1, 3.3, 1.0, 2.0)]


def suite_mc():
    """The mc sections with fixed stand-ins for agauss (mc_libraries), the
    mismatch switches on: process (PCA) and mismatch expressions."""
    cases = []
    for pol in (1, -1):
        for vdd in (1.2, 2.5, 3.3):
            devs = [d for d in MC_MOS if d[1] == pol and d[2] == vdd]
            if not devs:
                continue
            c = Case('mc_mos_%s_%s' % ('n' if pol > 0 else 'p', str(vdd).replace('.', 'p')),
                     'mc', ['mc_mos'], 27)
            for src in 'dgb':
                c.vsrc(src, src)
            i = 0
            for name, _, _, w, l in devs:
                for mismod, extra in ((0, {}), (1, {}), (1, {'mr': 2}), (1, {'nf': 2, 'w': 2 * w})):
                    i += 1
                    for t in 'dgb':
                        c.vsrc('vm%s%d' % (t, i), t, '%s%d' % (t, i))
                    params = collections.OrderedDict(w=um(extra.get('w', w)), l=um(l),
                                                     nf=extra.get('nf', 1), mismod=mismod)
                    if 'mr' in extra:
                        params['mr'] = extra['mr']
                    c.x('m%d' % i, name, ['d%d' % i, 'g%d' % i, '0', 'b%d' % i], **params)
                    c.note += '%d %s %s\n' % (i, name, dict(params))
            vg = [pol * vdd * k / 12 for k in range(13)]
            c.analyses.append(Analysis('idvg', 'dc', [('b', [0]), ('d', [pol * 0.05, pol * vdd]),
                                                      ('g', vg)]))
            cases.append(c)
    # bjt, resistors, varactors, MOM
    c = Case('mc_bjt', 'mc', ['mc_bjt'], 27)
    c.vsrc('b', 'b')
    c.vsrc('e', 'e')
    for i, d in enumerate(BJTS, 1):
        npn = d.startswith('vnpn')
        nodes = {'c': 'b' if npn else '0', 'b': 'b' if npn else '0', 'e': '0' if npn else 'e'}
        for t in 'cbe':
            c.vsrc('m%s%d' % (t, i), nodes[t], '%s%d' % (t, i))
        c.x('q%d' % i, d, ['c%d' % i, 'b%d' % i, 'e%d' % i], mismod_bjt=1)
    c.analyses.append(Analysis('gummel', 'dc', [('e', [0.7]), ('b', lin(0.3, 0.9, 13))]))
    cases.append(c)
    c = Case('mc_res', 'mc', ['mc_res', 'tt_dio'], 27)
    c.vsrc('p', 'p')
    i = 0
    for t in RES_TYPES:
        w, l = res_size(t)
        for term, extra in (('2t', {}), ('3t', {}), ('2t', {'mr': 2})):
            i += 1
            sub = 're_%s_%s' % (t, term)
            params = collections.OrderedDict(w=um(w), l=um(l), **extra)
            if t in ('hrpo', 'nwsti', 'nwaa') or t.endswith('_sab'):
                params['resmis_mod'] = 1
            c.vsrc('mp%d' % i, 'p', 'p%d' % i)
            c.vsrc('mn%d' % i, 'n%d' % i, '0')
            nodes = ['p%d' % i, 'n%d' % i]
            if term == '3t':
                c.vsrc('ms%d' % i, 's%d' % i, '0')
                nodes.append('s%d' % i)
            c.x('r%d' % i, sub, nodes, **params)
    c.analyses.append(Analysis('iv', 'dc', [('p', lin(-1, 1, 5))]))
    cases.append(c)
    # var1p2_npd_nw_lp in mc_var: the vendor section defined
    # ac0_var1var_p2_npd_nw_lp ... (fixed in the ngspice copy on 2026-12-15)
    for sec, sub_list, flag in (('mc_var', ['var1p2_npd_nw_lp', 'var2p5_npd_nw_lp'],
                                 'mismod_var'),
                                ('mc_mom', ['mom_2t', 'mom_3t'], 'mismod_mom')):
        c = Case(sec, 'mc', [sec], 27)
        c.vsrc('g', 'g', ac=True)
        i = 0
        for sub in sub_list:
            for mis in (0, 1):
                i += 1
                c.vsrc('mg%d' % i, 'g', 'g%d' % i)
                c.vsrc('mw%d' % i, 'w%d' % i, '0')
                nodes = ['g%d' % i, 'w%d' % i]
                if sub == 'mom_3t':
                    c.vsrc('ms%d' % i, 's%d' % i, '0')
                    nodes.append('s%d' % i)
                params = (collections.OrderedDict(wr=um(2), lr=um(0.5), nf=1) if sec == 'mc_var'
                          else collections.OrderedDict(lf=um(4), nf=10, bm=1, tm=3))
                params[flag] = mis
                c.x('c%d' % i, sub, nodes, **params)
        c.analyses.append(Analysis('cv', 'ac', [('g', [-1, 0, 1])], freq=1e6))
        cases.append(c)
    return cases


def fmt_t(t):
    return ('m%d' % -t) if t < 0 else '%d' % t


SUITES = collections.OrderedDict()


def build_suites():
    tt3 = [('tt', -40), ('tt', 27), ('tt', 125)]
    corners = [('ff', 27), ('ss', 27), ('fnsp', 27), ('snfp', 27), ('ff', -40), ('ss', 125)]
    SUITES['mos_dc'] = suite_mos_dc(tt3 + corners)
    SUITES['mos_ac'] = suite_mos_ac([('tt', 27), ('tt', 125), ('ss', -40)])
    SUITES['mos_sw'] = suite_mos_sw([('tt', 27, False), ('tt', 27, True), ('ff', 125, False),
                                     ('ss', -40, True)])
    SUITES['mos_lod'] = suite_mos_lod([('tt', 27), ('ff', 125)])
    SUITES['pre'] = suite_pre()
    t3 = [('tt', -40), ('tt', 27), ('tt', 125), ('ff', 27), ('ss', 27)]
    SUITES['dio'] = suite_dio(t3)
    SUITES['bjt'] = suite_bjt(t3)
    SUITES['res'] = suite_res(t3)
    SUITES['var'] = suite_var(t3)
    SUITES['mom'] = suite_mom(t3)
    SUITES['tran'] = suite_tran()
    SUITES['mc'] = suite_mc()
    SUITES['noise'] = suite_noise()


# ---------------------------------------------------------------------------

AGAUSS = re.compile(r'(?i)\b([a-z_][a-z0-9_]*)(\s*=\s*)agauss\(\s*([^,()]+?)\s*,\s*([^,()]+?)\s*,'
                    r'\s*([^,()]+?)\s*\)')


def agauss_stand_in(name, nom, avar, sigma):
    """A fixed draw per parameter name: nom + z * avar / sigma, z in [-2, 2]."""
    key = name.lower()
    z = int(hashlib.md5(key.encode()).hexdigest()[:8], 16) / 0xffffffff * 4 - 2
    return float(nom) + z * float(avar) / float(sigma)


def fixed_agauss_copy(src, dst):
    """Copy of a library with every name = agauss(nom, avar, sigma) replaced by
    a fixed value (the same per name in the ngspice and VACASK libraries)."""
    tmp = dst + '.tmp'
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(src, tmp)
    names = collections.Counter()
    for root, _, files in os.walk(tmp):
        for fn in files:
            if not re.search(r'\.(lib|mdl|ckt|inc)$', fn, re.I):
                continue
            path = os.path.join(root, fn)
            text = open(path, encoding='latin-1').read()

            def sub(m):
                names[m.group(1).lower()] += 1
                return '%s%s%r' % (m.group(1), m.group(2),
                                   agauss_stand_in(m.group(1), m.group(3), m.group(4), m.group(5)))
            text = AGAUSS.sub(sub, text)
            if re.search(r'(?i)agauss', text):
                raise RuntimeError('%s: agauss left after the substitution' % path)
            open(path, 'w', encoding='latin-1').write(text)
    shutil.rmtree(dst, ignore_errors=True)
    os.rename(tmp, dst)
    return names


def mc_libraries(work, libs):
    """ngspice and VACASK libraries with fixed stand-ins for agauss: the mc
    sections become deterministic, so they can be compared directly (one copy
    per library of the set-ups in libs)."""
    out, copies, names = {}, {}, {}
    for setup, src in libs.items():
        if src not in copies:
            dst = os.path.join(work, 'lib_mc_%s' % setup)
            names[src] = fixed_agauss_copy(src, dst)
            copies[src] = dst
        out[setup] = copies[src]
    ng = names[libs['ng45']]
    for src, n in names.items():
        if src in (libs.get('ng48'), libs['ng45']):
            if n != ng:
                raise RuntimeError('agauss parameters of %s differ from the ngspice library' % src)
        elif set(n) != set(ng):
            raise RuntimeError('agauss parameters differ: ngspice only %s, %s only %s'
                               % (sorted(set(ng) - set(n)), src, sorted(set(n) - set(ng))))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--work', required=True)
    ap.add_argument('--suite', nargs='*')
    ap.add_argument('--case', nargs='*', help='regular expressions on case names')
    ap.add_argument('--setups', nargs='*', default=list(DEFAULT_SETUPS), choices=SETUPS)
    ap.add_argument('--vc-lib', default=VC_LIB, help='VACASK library of set-up vc')
    ap.add_argument('-j', type=int, default=2)
    ap.add_argument('--timeout', type=float, default=1800)
    ap.add_argument('--reuse', action='store_true', help='compare the runs already in --work')
    args = ap.parse_args()
    build_suites()
    work = os.path.abspath(args.work)
    os.makedirs(work, exist_ok=True)
    if 'ng45' not in args.setups:
        args.setups.insert(0, 'ng45')          # the reference of every pair
    libs = {'ng45': NG_LIB, 'vc': os.path.abspath(args.vc_lib)}
    if 'vc47' in args.setups:
        libs['vc47'] = ng47_library(work, libs['vc'])
    if {'vc8', 'vc48'} & set(args.setups):
        libs['vc8'] = libs['vc48'] = v8_library(work)
    if 'ng48' in args.setups:
        libs['ng48'] = ng48_library(work)
    cases = [c for s, cs in SUITES.items() if not args.suite or s in args.suite for c in cs]
    if args.case:
        cases = [c for c in cases if any(re.search(p, c.name) for p in args.case)]
    if any(c.suite == 'mc' for c in cases):
        mc_libs = mc_libraries(work, libs)
        for c in cases:
            if c.suite == 'mc':
                c.libs = mc_libs
    jobs = [(c, s) for c in cases for s in args.setups
            if s in c.setups and (s in ('ng45', 'vc') or uses_mos(c))]
    results = collections.defaultdict(dict)
    t0 = time.time()
    with concurrent.futures.ThreadPoolExecutor(args.j) as ex:
        futs = {ex.submit(run_one, c, s, work, libs, args.timeout): (c, s) for c, s in jobs}
        for n, f in enumerate(concurrent.futures.as_completed(futs), 1):
            c, s = futs[f]
            r = f.result()
            results[c.name][s] = r
            print('[%d/%d %4.0fs] %-40s %-5s %6.1fs %s' % (
                n, len(jobs), time.time() - t0, c.name, s, r['time'],
                ('ERROR ' + '; '.join(r['errors'])[:200]) if r['errors'] else 'ok'), flush=True)
    report = collections.OrderedDict()
    for c in cases:
        res = results[c.name]
        entry = {'suite': c.suite, 'errors': {s: res[s]['errors'] for s in res if res[s]['errors']},
                 'time': {s: res[s]['time'] for s in res}}
        for pair in PAIRS:
            if pair[0] in res and pair[1] in res:
                entry['%s_vs_%s' % pair] = compare_case(c, res, pair)
        report[c.name] = entry
    json.dump(report, open(os.path.join(work, 'results.json'), 'w'), indent=1, default=str)
    summary = summarize(cases, report)
    open(os.path.join(work, 'summary.txt'), 'w').write(summary)
    print(summary)


def terminal(k):
    """i(vmd12) -> d: the drain / gate / bulk ammeters of the MOS suites."""
    m = re.match(r'i\(vm([dgb])\d+\)$', k)
    return m.group(1) if m else 'x'


def worst(cmp, key='rel', term=None):
    """(max error, where) over the currents of a comparison (term: d, g, b,
    x = every other current; None: all)."""
    best = (0.0, '')
    for an, entry in cmp.items():
        for k, v in entry.items():
            if not k.startswith(('i(', 'v(', 'n(')) or v.get(key) is None:
                continue
            if term is not None and terminal(k) not in term:
                continue
            if v[key] > best[0]:
                best = (v[key], '%s %s @%s a=%.6g b=%.6g' % (
                    an, k, v.get('at'), abs(v.get('a')), abs(v.get('b'))))
    return best


def summarize(cases, report):
    """MOS suites: vc47~ng45 every current at the strict floor (dc 1e-15, ac
    1e-18: the translation); vc~ng45 at the strict and pA floors (dc; ac
    1e-15) and the drain / other currents at the nA floor; vc8~ng45 (BSIM4.8
    library) at the pA / nA floors; vc48~ng48 every current at the strict
    floor (its translation). Other dc / ac suites: vc~ng45, every current at
    the strict, pA and nA floors. Transient: the metrics of vc and ng45, the
    largest probe voltage difference and the other pairs."""
    lines = []
    mos = [c for c in cases if c.suite.startswith('mos')]
    other = [c for c in cases if not c.suite.startswith('mos') and c.suite != 'tran']
    tran = [c for c in cases if c.suite == 'tran']

    def errs(e):
        return ' ERRORS %s' % {k: v[:2] for k, v in e['errors'].items()} if e['errors'] else ''

    def group(e, key, fields):
        cmp = e.get(key)
        return ' '.join('%9s' % '-' if cmp is None else '%9.2e' % worst(cmp, f, term)[0]
                        for f, term in fields)

    if mos:
        main = (('rel', None), ('rel_pa', None), ('rel_na', 'dx'), ('rel_na', 'gb'))
        v8 = (('rel_pa', None), ('rel_na', 'dx'), ('rel_na', 'gb'))
        head = ('%-32s | %9s | %9s %9s %9s %9s | %9s %9s %9s | %9s | worst vc47~ng45'
                % ('case', 'all', 'all', 'all pA', 'Id nA', 'Ig,Ib nA', 'all pA', 'Id nA',
                   'Ig,Ib nA', 'all'))
        lines += ['%-32s | %-9s | %-39s | %-29s | %-9s |' % (
            '', 'vc47~ng45', '                vc ~ ng45', '          vc8 ~ ng45', 'vc48~ng48'),
            head]
        for c in mos:
            e = report[c.name]
            w = worst(e['vc47_vs_ng45'], 'rel')[1] if 'vc47_vs_ng45' in e else ''
            lines.append('%-32s | %s | %s | %s | %s | %s%s' % (
                c.name, group(e, 'vc47_vs_ng45', (('rel', None),)), group(e, 'vc_vs_ng45', main),
                group(e, 'vc8_vs_ng45', v8), group(e, 'vc48_vs_ng48', (('rel', None),)), w[:90],
                errs(e)))
        lines.append('')
    if other:
        lines.append('%-26s | %9s %9s %9s | %9s %9s | worst vc~ng45 (pA floor)'
                     % ('case', 'strict', 'pA floor', 'nA floor', 'vc47~ng45', 'vc8~ng45'))
        for c in other:
            e = report[c.name]
            w = worst(e['vc_vs_ng45'], 'rel_pa')[1] if 'vc_vs_ng45' in e else ''
            lines.append('%-26s | %s | %s %s | %s%s' % (
                c.name, group(e, 'vc_vs_ng45', (('rel', None), ('rel_pa', None), ('rel_na', None))),
                group(e, 'vc47_vs_ng45', (('rel', None),)),
                group(e, 'vc8_vs_ng45', (('rel_pa', None),)), w[:90], errs(e)))
        lines.append('')
    if tran:
        lines.append('%-22s | %-8s %12s %12s %9s | %9s | %s'
                     % ('case', 'metric', 'vc', 'ng45', 'rel', 'max |dV|', 'other pairs (rel)'))
        for c in tran:
            e = report[c.name]
            cmp = e.get('vc_vs_ng45') or {}
            for a in c.analyses:
                ent = cmp.get(a.name, {})
                dv = max([v.get('max_abs', 0.0) for k, v in ent.items() if k.startswith('v(')
                          and isinstance(v, dict)] or [float('nan')])
                for mname, _ in c.metrics:
                    m = ent.get(mname, {})
                    if 'error' in m or not m:
                        lines.append('%-22s | %-8s %s%s' % (c.name, mname, m.get('error', 'missing'),
                                                            errs(e)))
                        continue
                    others = []
                    for key in ('vc47_vs_ng45', 'vc8_vs_ng45', 'vc48_vs_ng48', 'ng48_vs_ng45'):
                        mm = e.get(key, {}).get(a.name, {}).get(mname, {})
                        if mm.get('rel') is not None:
                            others.append('%s %.2e' % (key.replace('_vs_', '~'), mm['rel']))
                    lines.append('%-22s | %-8s %12.5e %12.5e %9.2e | %9.2e | %s%s'
                                 % (c.name, mname, m['a'], m['b'], m['rel'], dv,
                                    ', '.join(others), errs(e)))
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    main()
