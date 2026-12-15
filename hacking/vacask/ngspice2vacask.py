#!/usr/bin/env python3
"""Translate the ICsprout55 ngspice model library to VACASK.

The ngspice copy (icsprout55/libs.tech/ngspice, HSPICE syntax read in ngspice
'hsa' mode) is the source of truth. This script writes a native VACASK library
with the same file names and sections (icsprout55/libs.tech/vacask), so a deck
switches with

    include "ICsprout_55LLULP1225_V1p1_hsp.lib" section=tt_mos

Beyond the syntax change it keeps the ngspice semantics (details and the
reasons in hacking/vacask/README.md):

  * the BSIM4 cards (version=4.5) run on sp_bsim4v5 (--bsim4 v5, default):
    ngspice's BSIM4v5 distilled to Verilog-A (VADistiller, hacking/vacask/
    bsim4v5/), the code ngspice and HSPICE run for these cards. The library
    ships its source (osdi/bsim4v5.va, AGPL-3.0-or-later, with the licence
    text and the BSIM terms of use, copied there by this script) and loads
    it as such: VACASK compiles it with OpenVAF into the working directory
    (2.5 s, once). --bsim4 v8 writes the former library instead: VACASK's own
    sp_bsim4v8 (BSIM4.8.3) with BSIM4.5's zero-area junctions added (JCT45);
    the rest of the 4.5 / 4.8 difference stays.
  * HSPICE .param functions (the MOS bin interpolation) are inlined; an
    argument used more than once becomes a hidden subcircuit parameter.
  * .option scale=0.9 shrinks the MOS geometry: w, l, as, ad, ps, pd and,
    in ngspice's BSIM4v5 (the code the version=4.5 cards select) and HSPICE,
    also sa, sb, sd (the default sa=sb=4.056e-7 * 0.9 = 0.36504 um, next to
    the cards' saref = sbref = 0.365 um). sp_bsim4v5 scales all of them by $scale (as, ad by its square),
    sp_bsim4v8 only the former: those get 0.9/$scale on the MOS instance lines
    (an 'options scale=...' in a VACASK deck does not shrink twice), the rest
    0.9.
  * ngspice refuses a MOS outside lmin..lmax / wmin..wmax and picks binned
    cards by scaled l and per-finger w: @if chains do the same, a geometry
    without a card stops the elaboration (missing master
    ics55_error_<subckt>_l_w_outside_the_model_cards).
  * voltage dependent R / C / G become behavioral sources with ngspice's own
    transformation: R: i = v/R(v), C: i = C(v)*ddt(v), G current=: i = expr.
    ngspice also puts 1e15 ohm across every such C (r<name>par, its guard
    against floating nodes): kept, a node between MOM caps / varactors has no
    DC solution in VACASK without it. A behavioral R with noisy=1 gets
    ngspice's thermal noise 4kT/R(v) at the operating point (white_noise).
  * VACASK evaluates dependent parameters in declaration order: subcircuit and
    section parameters are sorted by dependency.
  * model parameters ngspice ignores are left out (VACASK stops on an unknown
    parameter, and BSIM4.8 uses aigs, which ngspice's BSIM4.5 ignores).
  * subcircuit defaults that name an undefined parameter (l=lr) are required
    parameters: their absence stops the elaboration.
  * a top-level parameter defined by a random function (agauss ...) and named
    inside a subcircuit is drawn once per subcircuit instance there: a local
    copy of its definition in every such subcircuit. These are the mismatch
    variables (sigma_mis_*, the vendor Spectre library's 'mismatch' blocks;
    ngspice-47 re-draws them at every reference). Process variables are only
    named at top level and stay one draw per Monte Carlo sample.
  * global switches (SWITCHES: prelayout, set by the pre_layout section after
    <corner>_mos, HSPICE parhier=global): VACASK has no global parameters, so
    the subcircuits that use one are written once per value into variant
    sections (mos_total / mos_total_pre, the rest shared in mos_total_common),
    the sections <corner>_mos_pre include the variant, and pre_layout alone
    stops the elaboration with a message (missing master).

Usage: ngspice2vacask.py [--src DIR] [--out DIR] [--check] [--bsim4 v5|v8]
"""
import argparse
import collections
import json
import math
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))
SRC_DEFAULT = os.path.join(REPO, 'icsprout55', 'libs.tech', 'ngspice')
OUT_DEFAULT = os.path.join(REPO, 'icsprout55', 'libs.tech', 'vacask')
PARAMS_JSON = os.path.join(HERE, 'osdi_params.json')

MAIN_LIB = 'ICsprout_55LLULP1225_V1p1_hsp.lib'
SCALE = 0.9           # every '.option scale' of the library must say this

# BSIM4 module of the version=4.5 cards (--bsim4, see configure_bsim4):
# module, file the library loads (relative to its main file: osdi/ is shipped
# with the library, spice/ is VACASK's module path)
BSIM4 = {
    'v5': ('sp_bsim4v5', 'osdi/bsim4v5.va'),
    'v8': ('sp_bsim4v8', 'spice/bsim4v8.osdi'),
}
BSIM4V5_VA = os.path.join(HERE, 'bsim4v5', 'bsim4v5.va')
BSIM4_TERMS = 'B4TERMS_OF_USE'   # UC Berkeley BSIM terms, shipped with bsim4v5.va
BSIM4_LICENSE = 'AGPL-3.0-or-later.txt'   # licence of bsim4v5.va (VADistiller output)

# ngspice model type -> (family, VACASK module, OSDI file, extra parameters)
# (nmos / pmos: set by configure_bsim4)
MODEL_TYPES = {
    'nmos': ('bsim4', None, None, [('type', '1')]),
    'pmos': ('bsim4', None, None, [('type', '-1')]),
    'd':    ('diode', 'sp_diode', 'spice/diode.osdi', []),
    'npn':  ('bjt', 'sp_bjt', 'spice/bjt.osdi', [('type', '1')]),
    'pnp':  ('bjt', 'sp_bjt', 'spice/bjt.osdi', [('type', '-1')]),
}
LINEAR = {  # linear R / C elements: local model name, module, OSDI file, value parameter
    'r': ('ics55_res', 'sp_resistor', 'spice/resistor.osdi', 'r'),
    'c': ('ics55_cap', 'sp_capacitor', 'spice/capacitor.osdi', 'c'),
}
OSDI_FILES = [None, 'spice/diode.osdi', 'spice/bjt.osdi',      # [0]: configure_bsim4
              'spice/capacitor.osdi', 'spice/resistor.osdi']

# Model parameters that are not written, per family, with the reason. The
# ngspice ones are its 'unrecognized parameter ... ignored' warnings on the
# library (ngspice-47; BSIM4 cards are version=4.5 = ngspice BSIM4v5).
DROP = {
    'bsim4': {      # configure_bsim4 adds the module specific ones (DROP_BSIM4)
        'level': 'selects BSIM4 (54) in ngspice',
        'aigs': 'BSIM4.6+ parameter: ngspice BSIM4v5 ignores it, BSIM4.8 would use it',
        'wjtsswgd': 'ignored by ngspice (unknown to BSIM4v5 and BSIM4.8)',
        'jtsswdw': 'ignored by ngspice (unknown to BSIM4v5 and BSIM4.8)',
    },
    'diode': {},
    'bjt': {
        'level': 'sp_bjt is the Gummel-Poon model (level 1)',
        'cbcp': 'HSPICE BJT parameter, ignored by ngspice',
        'cbep': 'HSPICE BJT parameter, ignored by ngspice',
        'ccsp': 'HSPICE BJT parameter, ignored by ngspice',
        'bex': 'HSPICE BJT parameter, ignored by ngspice',
        'bexv': 'HSPICE BJT parameter, ignored by ngspice',
        'gap1': 'HSPICE BJT parameter, ignored by ngspice',
        'gap2': 'HSPICE BJT parameter, ignored by ngspice',
    },
}
DROP_BSIM4 = {
    'v5': {
        'version': '4.5 selects BSIM4v5 in ngspice; sp_bsim4v5 does not use it (ngspice only '
                   'checks it in BSIM4v5checkModel)',
    },
    'v8': {
        'version': '4.5 selects BSIM4v5 in ngspice; sp_bsim4v8 is BSIM4.8.3 only',
        'rgeomod': 'model level default of the instance selector: sp_bsim4v8 has only '
                   'instance_rgeomod (default 0); no effect in ngspice (checked, nf=1 and 4)',
    },
}
EXPECT = {  # the values the DROP reasons assume
    ('bsim4', 'level'): 54.0, ('bsim4', 'version'): 4.5, ('bjt', 'level'): 1.0,
}

# Global switches: a top-level parameter that subcircuit defaults name
# (prelayout=prelayout in the MOS subcircuits). The vendor library sets it in a
# section loaded after the one that defines it (pre_layout after <corner>_mos;
# HSPICE parhier=global and ngspice keep the last definition, an instance value
# still overrides). VACASK has no global parameters, no redefinition and no
# include-once: the subcircuits that use the switch are written once per value
# into variant sections that share the rest (common), the main library
# sections that set the switch include the variant instead, and a section that
# only sets it (pre_layout) stops the elaboration with a message (an instance
# of the missing master 'error').
SWITCHES = {
    'prelayout': {
        'file': 'model_wrapper1_hsp.lib', 'section': 'mos_total',
        'common': 'mos_total_common', 'variants': {1.0: 'mos_total_pre'},
        'error': 'ics55_error_vacask_has_no_pre_layout_use_section_corner_mos_pre',
    },
}

# ngspice's thermal noise of a behavioral R with noisy=1 (inpcom.c: a 1 ohm
# resistor's noise current through a 0 V source, injected as i/sqrt(R(v))):
# 4*k*T/R at the operating point, k = CONSTboltz of ngspice
K_NGSPICE = 1.38064852e-23

# per finger width of the ngspice bin selection (INPgetModBin, nf given in
# hsa mode); the operation order matters at the bin edges
BIN_W = '%(w)s/%(nf)s*%(scale)s'

# resistor ngspice puts across a voltage dependent capacitor (inpcom.c)
C_PAR_R = '1e15'

# ngspice MOS instance parameters scaled by '.option scale' (power of scale):
# the ones the module scales by $scale get 0.9/$scale, the others 0.9
# (configure_bsim4)
MOS_SCALED = {'w': 1, 'l': 1, 'as': 2, 'ad': 2, 'ps': 1, 'pd': 1}   # 0.9/$scale
MOS_SCALED_LOD = ('sa', 'sb', 'sd')                                 # 0.9
MOS_SCALED_V5 = dict(MOS_SCALED, sa=1, sb=1, sd=1, sc=1)
# BSIM4.5 (ngspice BSIM4v5, HSPICE version=4.5: the code the cards are made for)
# gives a source / drain junction without area and perimeter (Aseff <= 0 and
# Pseff <= 0, e.g. as = ps = 0, the default of every MOS subcircuit) the
# saturation current 1e-14 A, constant over temperature; BSIM4.8 (sp_bsim4v8)
# gives it none. The MOS subcircuits add it as a behavioral current (diomod 2:
# ideal diode with n = njs / njd and BSIM4's vtm, linear above ijth*fwd; the
# breakdown term, bv* >= 9 V, is left out). Instance parameter JCT45 = 0 turns
# it off (BSIM4.8 behaviour).
JCT45, JCT45_IS = 'bsim45_jct', 1e-14
CONFIG = {}     # configure_bsim4: 'bsim4' (v5 / v8), 'jct45' (emulate the junctions)


def configure_bsim4(mode):
    """Module tables for --bsim4 v5 (sp_bsim4v5, the code of the cards) or v8
    (sp_bsim4v8 with the zero-area junction emulation)."""
    global MOS_SCALED, MOS_SCALED_LOD
    module, osdi = BSIM4[mode]
    for t in ('nmos', 'pmos'):
        fam, _, _, extra = MODEL_TYPES[t]
        MODEL_TYPES[t] = (fam, module, osdi, extra)
    OSDI_FILES[0] = osdi
    for m in DROP_BSIM4.values():
        for k in m:
            DROP['bsim4'].pop(k, None)
    DROP['bsim4'].update(DROP_BSIM4[mode])
    if mode == 'v5':
        MOS_SCALED, MOS_SCALED_LOD = MOS_SCALED_V5, ()
    CONFIG.update(bsim4=mode, jct45=(mode == 'v8'))
BSIM4_KBOQ = 8.617087e-5
MOS_INSTANCE = ['w', 'l', 'sa', 'sb', 'sd', 'as', 'ad', 'ps', 'pd', 'nrd', 'nrs',
                'sca', 'scb', 'scc', 'nf', 'm']

FUNCS = {  # ngspice function -> VACASK function (also valid in behavioral sources)
    'exp': 'exp', 'sqrt': 'sqrt', 'abs': 'abs', 'min': 'min', 'max': 'max',
    'log': 'ln', 'ln': 'ln', 'log10': 'log10', 'sin': 'sin', 'cos': 'cos',
    'tan': 'tan', 'atan': 'atan', 'sinh': 'sinh', 'cosh': 'cosh', 'tanh': 'tanh',
    'agauss': 'agauss', 'gauss': 'gauss', 'aunif': 'aunif', 'unif': 'unif',
}
RANDOM_FUNCS = {'agauss', 'gauss', 'aunif', 'unif'}
IDENT_MAP = {'temper': '$temp'}

INDENT = '  '


class TranslateError(Exception):
    pass


def fail(where, msg):
    raise TranslateError('%s: %s' % (where, msg))


# ---------------------------------------------------------------------------
# Reading ngspice files

class Stmt:
    __slots__ = ('text', 'path', 'line')

    def __init__(self, text, path, line):
        self.text, self.path, self.line = text, path, line

    def where(self):
        return '%s:%d' % (self.path, self.line)


def read_statements(path, relname):
    """Logical statements: comment lines dropped, '+' continuations joined."""
    out = []
    with open(path) as f:
        for n, raw in enumerate(f, 1):
            t = raw.strip()
            if not t or t.startswith('*'):
                continue
            if t.startswith('+'):
                if not out:
                    fail('%s:%d' % (relname, n), 'continuation without a statement')
                out[-1].text += ' ' + t[1:]
                continue
            out.append(Stmt(t, relname, n))
    return out


def split_words(text, where):
    """Split a statement into words. '...' and {...} stay whole, parentheses
    group (f(a, b) is one word), a bare '=' outside them is its own word."""
    words, cur, depth, i, n = [], '', 0, 0, len(text)
    while i < n:
        c = text[i]
        if c == "'":
            j = text.find("'", i + 1)
            if j < 0:
                fail(where, 'unterminated quote')
            cur += text[i:j + 1]
            i = j + 1
            continue
        if c == '{':
            j = text.find('}', i + 1)
            if j < 0:
                fail(where, 'unterminated brace')
            cur += text[i:j + 1]
            i = j + 1
            continue
        if c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
        if depth == 0 and c.isspace():
            if cur:
                words.append(cur)
                cur = ''
            i += 1
            continue
        if (depth == 0 and c == '=' and not (cur and cur[-1] in '=<>!')
                and not (i + 1 < n and text[i + 1] == '=')):
            if cur:
                words.append(cur)
                cur = ''
            words.append('=')
            i += 1
            continue
        cur += c
        i += 1
    if depth != 0:
        fail(where, 'unbalanced parentheses')
    if cur:
        words.append(cur)
    return words


def split_assignments(words, where):
    """(positional words, [(name, value word)])."""
    pos, i = [], 0
    while i < len(words) and not (i + 1 < len(words) and words[i + 1] == '='):
        pos.append(words[i])
        i += 1
    assigns = []
    while i < len(words):
        if i + 1 >= len(words) or words[i + 1] != '=':
            fail(where, 'positional word after assignments: %s' % words[i])
        if i + 2 >= len(words):
            fail(where, 'assignment without a value: %s' % words[i])
        assigns.append((words[i], words[i + 2]))
        i += 3
    return pos, assigns


def unquote(word):
    if len(word) >= 2 and word[0] == "'" and word[-1] == "'":
        return word[1:-1]
    if len(word) >= 2 and word[0] == '{' and word[-1] == '}':
        return word[1:-1]
    return word


# ---------------------------------------------------------------------------
# Expressions.  AST nodes are tuples:
#   ('num', float) ('id', name) ('call', name, [args]) ('volt', n1, n2|None)
#   ('neg', a) ('not', a) ('bin', op, a, b) ('cond', c, a, b)

SUFFIX = [('meg', 1e6), ('mil', 25.4e-6), ('t', 1e12), ('g', 1e9), ('k', 1e3),
          ('m', 1e-3), ('u', 1e-6), ('n', 1e-9), ('p', 1e-12), ('f', 1e-15),
          ('a', 1e-18)]
TOKEN_RE = re.compile(r'''
    (?P<ws>\s+)
  | (?P<num>(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)(?P<suf>[a-zA-Z_]*)
  | (?P<id>[a-zA-Z_][a-zA-Z0-9_]*)
  | (?P<op>\*\*|==|!=|<>|<=|>=|&&|\|\||[-+*/^()?:,<>!])
''', re.X)


def spice_number(mant, suffix):
    v = float(mant)
    s = suffix.lower()
    for name, mult in SUFFIX:
        if s.startswith(name):
            return v * mult
    return v


def tokenize(text, where):
    toks, i = [], 0
    while i < len(text):
        m = TOKEN_RE.match(text, i)
        if not m:
            fail(where, 'cannot read expression at %r' % text[i:i + 20])
        i = m.end()
        if m.group('ws'):
            continue
        if m.group('num') is not None:
            toks.append(('num', spice_number(m.group('num'), m.group('suf'))))
        elif m.group('id'):
            toks.append(('id', m.group('id').lower()))
        else:
            toks.append(('op', m.group('op')))
    toks.append(('end', None))
    return toks


class ExprParser:
    """ngspice (numparam) precedence: ?: < || < && < == != < < <= > >=
    < + - < * / < unary < ** ^ (right associative)."""

    def __init__(self, text, where):
        self.toks = tokenize(text, where)
        self.i = 0
        self.where = where
        self.text = text

    def peek(self):
        return self.toks[self.i]

    def take(self):
        t = self.toks[self.i]
        self.i += 1
        return t

    def expect(self, op):
        t = self.take()
        if t != ('op', op):
            fail(self.where, 'expected %r in %r' % (op, self.text))

    def parse(self):
        e = self.ternary()
        if self.peek()[0] != 'end':
            fail(self.where, 'trailing input in %r' % self.text)
        return e

    def ternary(self):
        c = self.binary(0)
        if self.peek() == ('op', '?'):
            self.take()
            a = self.ternary()
            self.expect(':')
            b = self.ternary()
            return ('cond', c, a, b)
        return c

    LEVELS = [['||'], ['&&'], ['==', '!=', '<>'], ['<', '<=', '>', '>='],
              ['+', '-'], ['*', '/']]

    def binary(self, level):
        if level == len(self.LEVELS):
            return self.unary()
        a = self.binary(level + 1)
        while self.peek()[0] == 'op' and self.peek()[1] in self.LEVELS[level]:
            op = self.take()[1]
            if op == '<>':
                op = '!='
            b = self.binary(level + 1)
            a = ('bin', op, a, b)
        return a

    def unary(self):
        t = self.peek()
        if t == ('op', '-'):
            self.take()
            a = self.unary()
            return ('num', -a[1]) if a[0] == 'num' else ('neg', a)
        if t == ('op', '+'):
            self.take()
            return self.unary()
        if t == ('op', '!'):
            self.take()
            return ('not', self.unary())
        return self.power()

    def power(self):
        a = self.atom()
        if self.peek()[0] == 'op' and self.peek()[1] in ('**', '^'):
            self.take()
            b = self.unary()
            return ('call', 'pow', [a, b])
        return a

    def atom(self):
        t = self.take()
        if t[0] == 'num':
            return ('num', t[1])
        if t == ('op', '('):
            e = self.ternary()
            self.expect(')')
            return e
        if t[0] == 'id':
            if self.peek() == ('op', '('):
                self.take()
                if t[1] == 'v':
                    return self.voltage()
                args = []
                if self.peek() != ('op', ')'):
                    args.append(self.ternary())
                    while self.peek() == ('op', ','):
                        self.take()
                        args.append(self.ternary())
                self.expect(')')
                return ('call', t[1], args)
            return ('id', t[1])
        fail(self.where, 'unexpected %r in %r' % (t[1], self.text))

    def voltage(self):
        nodes = []
        while True:
            t = self.take()
            if t[0] == 'num':
                nodes.append(repr(int(t[1])) if t[1] == int(t[1]) else repr(t[1]))
            elif t[0] == 'id':
                nodes.append(t[1])
            else:
                fail(self.where, 'bad node in v() of %r' % self.text)
            t = self.take()
            if t == ('op', ')'):
                break
            if t != ('op', ','):
                fail(self.where, 'bad v() in %r' % self.text)
        if len(nodes) not in (1, 2):
            fail(self.where, 'v() needs one or two nodes in %r' % self.text)
        return ('volt', nodes[0], nodes[1] if len(nodes) == 2 else None)


def parse_expr(text, where):
    return ExprParser(text, where).parse()


def walk(node):
    yield node
    k = node[0]
    if k == 'call':
        for a in node[2]:
            yield from walk(a)
    elif k in ('neg', 'not'):
        yield from walk(node[1])
    elif k == 'bin':
        yield from walk(node[2])
        yield from walk(node[3])
    elif k == 'cond':
        for a in node[1:]:
            yield from walk(a)


def idents(node):
    return {n[1] for n in walk(node) if n[0] == 'id'}


def has_volt(node):
    return any(n[0] == 'volt' for n in walk(node))


def has_random(node):
    return any(n[0] == 'call' and n[1] in RANDOM_FUNCS for n in walk(node))


def is_const(node):
    return all(n[0] in ('num', 'neg', 'not', 'bin', 'cond') or
               (n[0] == 'call' and n[1] not in RANDOM_FUNCS and n[1] != 'v')
               for n in walk(node)) and not idents(node) and not has_volt(node)


def mapnode(node, f):
    """Rebuild node with f applied bottom-up."""
    k = node[0]
    if k == 'call':
        node = ('call', node[1], [mapnode(a, f) for a in node[2]])
    elif k in ('neg', 'not'):
        node = (k, mapnode(node[1], f))
    elif k == 'bin':
        node = ('bin', node[1], mapnode(node[2], f), mapnode(node[3], f))
    elif k == 'cond':
        node = ('cond',) + tuple(mapnode(a, f) for a in node[1:])
    return f(node)


def substitute(node, mapping):
    return mapnode(node, lambda n: mapping[n[1]] if n[0] == 'id' and n[1] in mapping else n)


def count_id(node, name):
    return sum(1 for n in walk(node) if n[0] == 'id' and n[1] == name)


PREC = {'||': 2, '&&': 3, '==': 7, '!=': 7, '<': 8, '<=': 8, '>': 8, '>=': 8,
        '+': 10, '-': 10, '*': 11, '/': 11}


def prec(node):
    k = node[0]
    if k == 'cond':
        return 1
    if k == 'bin':
        return PREC[node[1]]
    if k in ('neg', 'not') or (k == 'num' and node[1] < 0):
        return 13
    return 14


def fmt_num(v):
    if v != v or v in (float('inf'), float('-inf')):
        return repr(v)
    return repr(float(v))


class Emitter:
    """AST -> VACASK expression text (no spaces, minimal parentheses that keep
    ngspice's evaluation order)."""

    def __init__(self, nodemap=None, where=''):
        self.nodemap = nodemap or {}
        self.where = where

    def node(self, n):
        if n in self.nodemap:
            return self.nodemap[n]
        return 'n_' + n if n.isdigit() and n != '0' else n

    def __call__(self, e):
        k = e[0]
        if k == 'num':
            return fmt_num(e[1])
        if k == 'id':
            return IDENT_MAP.get(e[1], e[1])
        if k == 'volt':
            if e[2] is None:
                return 'v(%s)' % self.node(e[1])
            return 'v(%s,%s)' % (self.node(e[1]), self.node(e[2]))
        if k == 'call':
            name = e[1]
            if name == 'pwr':
                x, y = e[2]
                if x[0] == 'call' and x[1] == 'abs':
                    return 'pow(%s,%s)' % (self(x), self(y))
                xs, ys = self(x), self(y)
                return '(%s<0.0?-pow(-(%s),%s):pow(%s,%s))' % (xs, xs, ys, xs, ys)
            if name == 'pow':
                return 'pow(%s,%s)' % tuple(self(a) for a in e[2])
            if name not in FUNCS:
                fail(self.where, 'function %s() has no VACASK translation' % name)
            return '%s(%s)' % (FUNCS[name], ','.join(self(a) for a in e[2]))
        if k in ('neg', 'not'):
            a = self(e[1])
            if prec(e[1]) < 13:
                a = '(' + a + ')'
            return ('-' if k == 'neg' else '!') + a
        if k == 'bin':
            p = PREC[e[1]]
            a, b = self(e[2]), self(e[3])
            if prec(e[2]) < p:
                a = '(' + a + ')'
            if prec(e[3]) <= p or prec(e[3]) == 13:
                b = '(' + b + ')'
            return a + e[1] + b
        if k == 'cond':
            c, a, b = self(e[1]), self(e[2]), self(e[3])
            if prec(e[1]) <= 1:
                c = '(' + c + ')'
            if prec(e[2]) <= 1:
                a = '(' + a + ')'
            return c + '?' + a + ':' + b
        fail(self.where, 'cannot emit %r' % (e,))


# ---------------------------------------------------------------------------
# Parsed library structure

class Container:
    def __init__(self, kind, name, where=''):
        self.kind = kind            # file / section / subckt
        self.name = name
        self.where = where
        self.items = []             # (kind, ...) tuples
        self.nodes = []             # subckt terminals
        self.header = []            # subckt (name, value word)


class Library:
    def __init__(self, src):
        self.src = src
        self.files = {}             # relpath -> Container('file')
        self.order = []

    def path(self, rel):
        return os.path.join(self.src, rel)

    def resolve(self, base_rel, name):
        return os.path.normpath(os.path.join(os.path.dirname(base_rel), name))

    def load(self, rel):
        if rel in self.files:
            return self.files[rel]
        root = Container('file', rel)
        self.files[rel] = root
        self.order.append(rel)
        self.parse_into(rel, root, allow_structure=True)
        return root

    def parse_into(self, rel, root, allow_structure):
        stack = [root]
        for st in read_statements(self.path(rel), rel):
            w = st.where()
            raw = split_words(st.text, w)
            key = raw[0].lower()
            words = [x if (key in ('.lib', '.inc', '.include') and i == 1) else x.lower()
                     for i, x in enumerate(raw)]
            cur = stack[-1]
            if key == '.lib':
                if len(words) == 2:
                    if not allow_structure:
                        fail(w, '.lib section in an included file')
                    sec = Container('section', words[1], w)
                    cur.items.append(('section', sec))
                    stack.append(sec)
                elif len(words) == 3:
                    target = self.resolve(rel, unquote(words[1]))
                    cur.items.append(('include', target, words[2], st))
                else:
                    fail(w, 'bad .lib')
            elif key == '.endl':
                if cur.kind != 'section':
                    fail(w, '.endl outside a section')
                if len(words) > 1 and words[1] != cur.name:
                    fail(w, '.endl %s closes section %s' % (words[1], cur.name))
                stack.pop()
            elif key in ('.inc', '.include'):
                target = self.resolve(rel, unquote(words[1]))
                if cur.kind == 'subckt':
                    # model cards included inside a subcircuit (MOS): inline
                    cur.items.append(('comment', 'from %s' % target))
                    self.parse_into(target, cur, allow_structure=False)
                else:
                    cur.items.append(('include', target, None, st))
            elif key in ('.option', '.options', '.opt'):
                cur.items.append(('option', words[1:], st))
            elif key in ('.param', '.params'):
                pos, assigns = split_assignments(words[1:], w)
                if pos:
                    fail(w, 'unexpected words in .param: %s' % pos)
                for name, value in assigns:
                    m = re.match(r'^([a-z_][a-z0-9_]*)\((.*)\)$', name)
                    if m:
                        formals = [x.strip() for x in m.group(2).split(',')]
                        cur.items.append(('func', m.group(1), formals,
                                          parse_expr(unquote(value), w), st))
                    else:
                        cur.items.append(('param', name, parse_expr(unquote(value), w), st))
            elif key == '.model':
                rest = words[1:]
                if len(rest) < 2:
                    fail(w, 'bad .model')
                name, mtype, rest = rest[0], rest[1], rest[2:]
                if len(rest) == 1 and rest[0].startswith('(') and rest[0].endswith(')'):
                    rest = split_words(rest[0][1:-1], w)
                pos, assigns = split_assignments(rest, w)
                if pos:
                    fail(w, 'unexpected words in .model: %s' % pos)
                params = [(k, parse_expr(unquote(v), w)) for k, v in assigns]
                cur.items.append(('model', name, mtype, params, st))
            elif key == '.subckt':
                if not allow_structure:
                    fail(w, '.subckt in a file included in a subcircuit')
                pos, assigns = split_assignments(words[1:], w)
                sub = Container('subckt', pos[0], w)
                sub.nodes = pos[1:]
                sub.header = assigns
                cur.items.append(('subckt', sub))
                stack.append(sub)
            elif key == '.ends':
                if cur.kind != 'subckt':
                    fail(w, '.ends outside a subcircuit')
                stack.pop()
            elif key.startswith('.'):
                fail(w, 'directive %s not handled' % key)
            else:
                pos, assigns = split_assignments(words, w)
                cur.items.append(('inst', key[0], pos, assigns, st))
        if len(stack) != 1:
            fail(rel, 'unterminated %s %s' % (stack[-1].kind, stack[-1].name))

    def load_all(self):
        todo = [MAIN_LIB]
        while todo:
            rel = todo.pop(0)
            if rel in self.files:
                continue
            root = self.load(rel)
            for item in iter_items(root):
                if item[0] == 'include' and item[1] not in self.files:
                    todo.append(item[1])


def normalize(lib, report):
    """ngspice semantics VACASK cannot take as is: a parameter defined twice
    in one section keeps its last definition; the SWITCHES."""
    for rel in lib.order:
        conts = [lib.files[rel]] + [it[1] for it in lib.files[rel].items if it[0] == 'section']
        for cont in conts:
            last = {}
            for i, it in enumerate(cont.items):
                if it[0] == 'param':
                    last[it[1]] = i
            drop = set()
            for i, it in enumerate(cont.items):
                if it[0] != 'param' or last[it[1]] == i:
                    continue
                for jt in cont.items[i + 1:last[it[1]]]:
                    if jt[0] != 'param' or it[1] in idents(jt[2]):
                        fail(it[3].where(), '%s is defined twice and used in between' % it[1])
                drop.add(i)
                report['parameter defined twice (last definition kept, as ngspice)'].append(
                    '%s %s (%s)' % (it[1], cont.name, it[3].where()))
            cont.items = [it for i, it in enumerate(cont.items) if i not in drop]
    for name, sw in SWITCHES.items():
        split_switch(lib, name, sw, report)


def sub_refs(sub):
    """Identifiers a subcircuit's body names (parameters, functions, model
    cards, instance words)."""
    refs = set()
    for item in sub.items:
        if item[0] == 'param':
            refs |= idents(item[2])
        elif item[0] == 'func':
            refs |= idents(item[3])
        elif item[0] == 'model':
            for _, a in item[3]:
                refs |= idents(a)
        elif item[0] == 'inst':
            for w in list(item[2]) + [v for _, v in item[3]]:
                refs |= set(re.findall(r'[a-z_][a-z0-9_]*', w.lower()))
    return refs


def split_switch(lib, name, sw, report):
    """Variant sections for the global switch name (see SWITCHES)."""
    fcont = lib.files[sw['file']]
    idx = next((i for i, it in enumerate(fcont.items)
                if it[0] == 'section' and it[1].name == sw['section']), None)
    if idx is None:
        fail(sw['file'], 'section %s (switch %s) not found' % (sw['section'], name))
    sec = fcont.items[idx][1]
    defs = [it for it in sec.items if it[0] == 'param' and it[1] == name]
    if len(defs) != 1 or defs[0][2][0] != 'num':
        fail(sec.where, 'section %s: one literal definition of %s expected' % (sec.name, name))
    default, where = defs[0][2][1], defs[0][3]

    def is_switch(sub):
        return any(h == name and unquote(v).strip().lower() == name for h, v in sub.header)

    def with_default(sub, value):
        new = Container('subckt', sub.name, sub.where)
        new.nodes = list(sub.nodes)
        new.header = [(h, fmt_num(value) if h == name else v) for h, v in sub.header]
        new.items = list(sub.items)
        new.variant = True
        return new

    common = Container('section', sw['common'], sec.where)
    base = Container('section', sec.name, sec.where)
    users = []
    for it in sec.items:
        if it is defs[0]:
            continue
        if it[0] == 'subckt' and is_switch(it[1]):
            if name in sub_refs(it[1]):
                users.append(it[1])
                continue
            it = ('subckt', with_default(it[1], default))    # names it in the header only
        common.items.append(it)
    if not users:
        fail(sec.where, 'switch %s: no subcircuit uses it' % name)
    include = ('include', sw['file'], sw['common'], where)
    base.items = [include] + [('subckt', with_default(s, default)) for s in users]
    variants = []
    for value, vname in sorted(sw['variants'].items()):
        v = Container('section', vname, sec.where)
        v.items = [include] + [('subckt', with_default(s, value)) for s in users]
        variants.append(('section', v))
    fcont.items[idx:idx + 1] = [('section', common), ('section', base)] + variants
    report['global switch %s: subcircuits written once per value' % name].append(
        '%s: %s=%s, %s; common part %s' % (
            sw['file'], sw['section'], fmt_num(default),
            ', '.join('%s=%s' % (vn, fmt_num(vv)) for vv, vn in sorted(sw['variants'].items())),
            sw['common']))
    report['global switch %s: subcircuits that use it' % name].append(
        ', '.join(s.name for s in users))

    # sections that set the switch
    own = [sw['common'], sw['section']] + list(sw['variants'].values())
    handled = {id(defs[0])}
    for rel in lib.order:
        for it in lib.files[rel].items:
            if it[0] != 'section' or (rel == sw['file'] and it[1].name in own):
                continue
            s = it[1]
            sets = [x for x in s.items if x[0] == 'param' and x[1] == name]
            if not sets:
                continue
            if rel != MAIN_LIB or len(sets) != 1 or sets[0][2][0] != 'num':
                fail(s.where, 'section %s sets %s: not handled' % (s.name, name))
            value = sets[0][2][1]
            incs = [x for x in s.items if x[0] == 'include' and
                    x[1] == sw['file'] and x[2] == sw['section']]
            if len(incs) > 1:
                fail(s.where, 'section %s includes %s twice' % (s.name, sw['section']))
            items = [x for x in s.items if x is not sets[0]]
            if incs:
                if value == default:
                    target = sw['section']
                elif value in sw['variants']:
                    target = sw['variants'][value]
                else:
                    fail(s.where, 'section %s: no variant for %s=%s' % (s.name, name,
                                                                        fmt_num(value)))
                x = incs[0]
                items = [('include', x[1], target, x[3]) if y is x else y for y in items]
                report['global switch %s: section includes the variant' % name].append(
                    '%s (%s=%s): %s' % (s.name, name, fmt_num(value), target))
            else:
                items.append(('error', sw['error'], sets[0][3]))
                report['global switch %s: section stops the elaboration (no global '
                       'parameters in VACASK)' % name].append('%s (%s=%s)' % (
                           s.name, name, fmt_num(value)))
            s.items = items
            handled.add(id(sets[0]))
    for item in iter_lib(lib):
        if item[0] == 'param' and item[1] == name and id(item) not in handled:
            fail(item[3].where(), '%s set outside the handled sections' % name)
        if (item[0] == 'subckt' and not getattr(item[1], 'variant', False)
                and is_switch(item[1])):
            fail(item[1].where, '%s: default %s=%s outside %s' % (
                item[1].name, name, name, sw['section']))


def iter_lib(lib):
    for rel in lib.order:
        yield from iter_items(lib.files[rel])


def iter_items(cont):
    for item in cont.items:
        yield item
        if item[0] in ('section', 'subckt'):
            yield from iter_items(item[1])


# ---------------------------------------------------------------------------
# Dependency order

def topo_sort(params, scope_names, where):
    """params: ordered [(name, ast)]. Dependencies on names in scope_names keep
    their order; ties keep the source order."""
    names = [p[0] for p in params]
    index = {n: i for i, n in enumerate(names)}
    if len(index) != len(names):
        dup = [n for n, c in collections.Counter(names).items() if c > 1]
        fail(where, 'parameter defined twice: %s' % ', '.join(dup))
    deps = {n: sorted(index[d] for d in idents(a) if d in index and d != n)
            for n, a in params}
    out, state = [], {}

    def visit(n, chain):
        if state.get(n) == 2:
            return
        if state.get(n) == 1:
            fail(where, 'parameter cycle: %s' % ' -> '.join(chain + [n]))
        state[n] = 1
        for d in deps[n]:
            visit(names[d], chain + [n])
        state[n] = 2
        out.append(n)

    for n in names:
        visit(n, [])
    amap = dict(params)
    return [(n, amap[n]) for n in out]


# ---------------------------------------------------------------------------
# Translation

def paren(text, ast, level):
    """Parenthesize text (the emitted ast) as an operand at precedence level."""
    return '(%s)' % text if prec(ast) < level else text


class SubCtx:
    """Translation state of one subcircuit."""

    def __init__(self, sub, models, funcs):
        self.sub = sub
        self.models = models                        # card name -> model item
        self.funcs = funcs                          # name -> (formals, body)
        self.emit = Emitter(where=sub.where)
        self.hidden = collections.OrderedDict()     # emitted text -> (name, ast)
        self.extra = collections.OrderedDict()      # helper parameter -> ast
        self.top_models = []                        # cards defined at subcircuit level
        self.header_extra = collections.OrderedDict()   # added instance parameters
        self.linear = []                            # linear R / C masters used

    def hoist(self, ast):
        key = self.emit(ast)
        if key not in self.hidden:
            self.hidden[key] = ('ics55_h%d' % (len(self.hidden) + 1), ast)
        return self.hidden[key][0]

    def expand(self, ast, hoist=True, depth=0):
        """Inline the subcircuit's .param functions. A non-trivial argument of
        a formal used more than once becomes a hidden parameter (hoist=False:
        behavioral expressions, inlined completely)."""
        if depth > 50:
            fail(self.sub.where, 'function nesting too deep')

        def f(n):
            if n[0] == 'call' and n[1] in self.funcs:
                formals, body = self.funcs[n[1]]
                if len(formals) != len(n[2]):
                    fail(self.sub.where, '%s() takes %d arguments' % (n[1], len(formals)))
                mapping = {}
                for fm, a in zip(formals, n[2]):
                    if (not hoist or a[0] in ('num', 'id') or count_id(body, fm) <= 1
                            or has_volt(a)):
                        mapping[fm] = a
                    else:
                        mapping[fm] = ('id', self.hoist(a))
                return self.expand(substitute(body, mapping), hoist, depth + 1)
            return n
        return mapnode(ast, f)

    def need(self, name, ast):
        self.extra[name] = ast
        return name

    def mfactor(self, mult):
        """$mfactor of a device: the element's m times the subcircuit's."""
        if mult is None:
            return '$mfactor=$mfactor'
        return '$mfactor=%s*$mfactor' % paren(self.emit(mult), mult, 11)

    def behavioral(self, ast):
        """Behavioral expression: temperature through a subcircuit parameter."""
        if 'temper' in idents(ast):
            t = self.need('ics55_temp', ('id', '$temp'))
            ast = substitute(ast, {'temper': ('id', t)})
        return ast


class Translator:
    def __init__(self, lib, osdi):
        self.lib = lib
        self.osdi = osdi
        self.global_params = set()      # every parameter outside subcircuits
        self.global_random = {}         # name -> random function call defining it
        self.global_other = set()       # names also defined otherwise at top level
        self.global_models = {}         # model cards outside subcircuits
        self.subckt_names = set()
        self.report = collections.defaultdict(list)
        self.dropped = collections.Counter()
        self.stats = collections.Counter()
        for rel in lib.order:
            self.scan_globals(lib.files[rel])

    def scan_globals(self, cont):
        for item in cont.items:
            if item[0] == 'section':
                self.scan_globals(item[1])
            elif item[0] == 'subckt':
                if (item[1].name in self.subckt_names
                        and not getattr(item[1], 'variant', False)):
                    fail(item[1].where, 'subcircuit %s defined twice' % item[1].name)
                self.subckt_names.add(item[1].name)
            elif item[0] == 'param':
                self.global_params.add(item[1])
                a = item[2]
                if a[0] == 'call' and a[1] in RANDOM_FUNCS:
                    old = self.global_random.setdefault(item[1], a)
                    if old != a:
                        fail(item[3].where(), 'random parameter %s defined with two '
                             'distributions' % item[1])
                elif has_random(a):
                    fail(item[3].where(), 'random function inside the expression of %s: '
                         'not handled' % item[1])
                else:
                    self.global_other.add(item[1])
            elif item[0] == 'model':
                if item[1] in self.global_models:
                    fail(item[4].where(), 'model %s defined twice' % item[1])
                self.global_models[item[1]] = item

    # -- OSDI parameter names ------------------------------------------------
    def model_param(self, module, k, where):
        """VADistiller renames a model parameter that clashes with an instance
        parameter to model_<name> (diode area, pj)."""
        table = self.osdi[module]
        if 'model_' + k in table and k in table and table[k]['instance']:
            k = 'model_' + k
        if k not in table:
            fail(where, 'parameter %s is not declared by %s' % (k, module))
        return k

    def instance_param(self, module, k, where):
        """... and an instance parameter that clashes with a model parameter
        to instance_<name> (BSIM4 rgeomod ...)."""
        table = self.osdi[module]
        if k not in table and 'instance_' + k in table:
            k = 'instance_' + k
        if not table.get(k, {}).get('instance'):
            fail(where, '%s is not an instance parameter of %s' % (k, module))
        return k

    # -- model cards -----------------------------------------------------------
    def model_lines(self, name, item, emit, indent):
        mtype, params, where = item[2], item[3], item[4].where()
        if mtype not in MODEL_TYPES:
            fail(where, 'model type %s not handled' % mtype)
        family, module, _, extra = MODEL_TYPES[mtype]
        table = self.osdi[module]
        out = collections.OrderedDict(extra)
        for k, a in params:
            if k in DROP[family]:
                exp = EXPECT.get((family, k))
                if exp is not None and not (a[0] == 'num' and a[1] == exp):
                    fail(where, 'model %s: %s=%s, expected %s' % (name, k, emit(a), exp))
                self.dropped['%s %s' % (module, k)] += 1
                continue
            vk = self.model_param(module, k, where)
            if table[vk]['instance']:
                self.report['instance parameter on a model card (VACASK: default of '
                            'the instances)'].append('%s %s (%s)' % (name, vk, where))
            if vk in out:
                self.report['parameter given twice on a card (last one kept, as '
                            'ngspice)'].append('%s %s (%s)' % (name, vk, where))
            out[vk] = emit(a)
        lines = ['%smodel %s %s (' % (indent, name, module)]
        lines.extend('%s%s%s=%s' % (indent, INDENT, k, v) for k, v in out.items())
        lines.append('%s)' % indent)
        self.stats['model %s' % module] += 1
        return lines

    def local_model_name(self, card):
        name = card.replace('.', '_bin')
        if name in self.subckt_names:
            name += '_mod'
        return name

    # -- files and sections ------------------------------------------------------
    def emit_container(self, cont, rel):
        body, params, first = [], [], None
        emit = Emitter(where=cont.where or rel)
        for item in cont.items:
            kind = item[0]
            if kind == 'param':
                if first is None:
                    first = len(body)
                    body.append(None)
                params.append((item[1], item[2]))
            elif kind == 'func':
                fail(item[4].where(), 'function outside a subcircuit')
            elif kind == 'section':
                body.extend(self.emit_section(item[1], rel))
            elif kind == 'include':
                path = os.path.relpath(item[1], os.path.dirname(rel))
                body.append('include "%s"%s' % (path, ' section=%s' % item[2] if item[2] else ''))
            elif kind == 'option':
                words = item[1]
                if (len(words) != 3 or words[:2] != ['scale', '='] or
                        abs(float(words[2]) - SCALE) > 1e-12):
                    fail(item[2].where(), 'option %s not handled' % ' '.join(words))
                body.append('// .option scale=%s: applied in the MOS subcircuits' % words[2])
            elif kind == 'model':
                body.extend(self.model_lines(item[1], item, emit, ''))
            elif kind == 'subckt':
                body.append('')
                body.extend(self.emit_subckt(item[1]))
            elif kind == 'comment':
                body.append('// %s' % item[1])
            elif kind == 'error':
                body.append('ics55_error (0 0) %s' % item[1])
            elif kind == 'inst':
                fail(item[4].where(), 'instance outside a subcircuit')
            else:
                fail(cont.where, 'item %s not handled' % kind)
        if params:
            sorted_params = topo_sort(params, None, '%s %s' % (rel, cont.name))
            body[first:first + 1] = ['parameters %s=%s' % (n, emit(a)) for n, a in sorted_params]
        return body

    def modules_used(self, cont, seen=None):
        """OSDI files needed by everything a container includes."""
        seen = set() if seen is None else seen
        out = set()
        for item in cont.items:
            kind = item[0]
            if kind == 'model':
                out.add(MODEL_TYPES[item[2]][2])
            elif kind == 'subckt':
                out |= self.modules_used(item[1], seen)
            elif kind == 'inst' and item[1] in LINEAR:
                out.add(LINEAR[item[1]][2])
                if item[1] == 'c':          # C_PAR_R of a behavioral C
                    out.add(LINEAR['r'][2])
            elif kind == 'include':
                key = (item[1], item[2])
                if key in seen:
                    continue
                seen.add(key)
                target = self.lib.files[item[1]]
                if item[2] is not None:
                    target = next(it[1] for it in target.items
                                  if it[0] == 'section' and it[1].name == item[2])
                out |= self.modules_used(target, seen)
        return out

    def emit_section(self, sec, rel):
        lines = ['', 'section %s' % sec.name]
        if rel == MAIN_LIB:
            used = self.modules_used(sec)
            lines.extend('load "%s"' % f for f in OSDI_FILES if f in used)
        lines.extend(self.emit_container(sec, rel))
        lines.append('endsection')
        return lines

    # -- subcircuits -----------------------------------------------------------
    def emit_subckt(self, sub):
        where, name = sub.where, sub.name
        funcs, params, models, insts = {}, [], collections.OrderedDict(), []
        for item in sub.items:
            kind = item[0]
            if kind == 'func':
                if item[1] in funcs:
                    fail(item[4].where(), 'function %s defined twice' % item[1])
                funcs[item[1]] = (item[2], item[3])
            elif kind == 'param':
                params.append(item)
            elif kind == 'model':
                if item[1] in models:
                    fail(item[4].where(), 'model %s defined twice' % item[1])
                models[item[1]] = item
            elif kind == 'inst':
                insts.append(item)
            elif kind != 'comment':
                fail(where, '%s inside subcircuit %s not handled' % (kind, name))
        ctx = SubCtx(sub, models, funcs)
        emit = ctx.emit

        # header: constants are overridable defaults; a default that names an
        # undefined parameter (l=lr) makes a required parameter
        header, required = [], []
        header_names = [h for h, _ in sub.header]
        local = set(header_names) | {p[1] for p in params}
        for hname, value in sub.header:
            ast = parse_expr(unquote(value), where)
            if is_const(ast):
                header.append('parameters %s=%s' % (hname, emit(ast)))
                continue
            if idents(ast) & (self.global_params | local):
                fail(where, '%s: default %s=%s names a defined parameter: VACASK would '
                     'not let an instance override it' % (name, hname, value))
            header.append('parameters %s=nan' % hname)
            required.append(hname)
            self.report['required parameter (ngspice default names an undefined '
                        'parameter)'].append('%s %s=%s' % (name, hname, unquote(value)))
        header.append('parameters $mfactor=1')

        body = []
        for _, pname, ast, st in params:
            if pname in header_names:
                fail(st.where(), '%s redefines the subcircuit parameter %s' % (name, pname))
            body.append((pname, ctx.expand(ast)))
        for rname in self.mismatch_names(sub, params, models, insts, local):
            body.append((rname, self.global_random[rname]))
            self.report['top-level random parameter drawn per subcircuit instance '
                        '(mismatch)'].append('%s in %s' % (rname, name))

        inst_lines = []
        for item in insts:
            inst_lines.extend(self.emit_instance(ctx, item))
        for hname, value in ctx.header_extra.items():
            if hname in local:
                fail(where, '%s: parameter %s exists already' % (name, hname))
            header.insert(len(header) - 1, 'parameters %s=%s' % (hname, value))

        used = set(ctx.top_models) | getattr(ctx, 'binned', set())
        for m in models:
            if m not in used:
                self.report['unused model card'].append('%s in %s' % (m, name))

        ordered = topo_sort(body + list(ctx.extra.items()) + list(ctx.hidden.values()),
                            None, '%s %s' % (where, name))
        lines = ['subckt %s(%s)' % (name, ' '.join(emit.node(n) for n in sub.nodes))]
        lines.extend(INDENT + l for l in header)
        lines.extend('%sparameters %s=%s' % (INDENT, n, emit(a)) for n, a in ordered)
        if required:
            lines.append('%s@if %s' % (INDENT, '||'.join('isnan(%s)' % r for r in required)))
            lines.append('%s%serror (%s) ics55_error_%s_needs_%s' % (
                INDENT, INDENT, ' '.join(emit.node(n) for n in sub.nodes[:2]), name,
                '_'.join(required)))
            lines.append('%s@end' % INDENT)
        for mname in ctx.linear:
            lines.append('%smodel %s %s' % (INDENT, mname, next(
                v[1] for v in LINEAR.values() if v[0] == mname)))
        for m in ctx.top_models:
            lines.extend(self.model_lines(self.local_model_name(m), models[m], emit, INDENT))
        lines.extend(inst_lines)
        lines.append('ends')
        self.stats['subckt'] += 1
        return lines

    # -- instances ---------------------------------------------------------------
    def mismatch_names(self, sub, params, models, insts, local):
        """The top-level random parameters a subcircuit names (not shadowed)."""
        refs = set()
        for _, _, ast, _ in params:
            refs |= idents(ast)
        for m in models.values():
            for _, a in m[3]:
                refs |= idents(a)
        words = [v for _, v in sub.header]
        for item in insts:
            words += list(item[2]) + [v for _, v in item[3]]
        for w in words:
            refs |= set(re.findall(r'[a-z_][a-z0-9_]*', w.lower()))
        out = sorted(n for n in refs if n in self.global_random and n not in local)
        for n in out:
            if n in self.global_other:
                fail(sub.where, '%s: %s is a random parameter in one section and a plain '
                     'one in another' % (sub.name, n))
        return out

    def emit_instance(self, ctx, item):
        letter, pos, assigns, st = item[1], item[2], item[3], item[4]
        where = st.where()
        if letter == 'm':
            return self.emit_mos(ctx, pos, assigns, where)
        if letter == 'd':
            if len(pos) not in (4, 5):
                fail(where, 'diode instance not handled')
            params = list(assigns)
            if len(pos) == 5:
                params.insert(0, ('area', pos[4]))
            return [self.device_line(ctx, pos[0], pos[1:3], pos[3], params, where)]
        if letter == 'q':
            idx = next((i for i in range(4, len(pos))
                        if pos[i] in ctx.models or pos[i] in self.global_models), None)
            if idx is None or idx not in (4, 5):
                fail(where, 'BJT instance not handled')
            nodes = pos[1:idx] + (['0'] if idx == 4 else [])   # ngspice: substrate = ground
            params = list(assigns)
            if len(pos) > idx + 1:
                params.insert(0, ('area', pos[idx + 1]))
            return [self.device_line(ctx, pos[0], nodes, pos[idx], params, where)]
        if letter in LINEAR:
            return self.emit_rc(ctx, letter, pos, assigns, where)
        if letter == 'g':
            return self.emit_g(ctx, pos, assigns, where)
        fail(where, 'element %s not handled' % letter)

    def model_ref(self, ctx, card, where):
        """VACASK name and module of a model card used by an instance."""
        if card in ctx.models:
            if card not in ctx.top_models:
                ctx.top_models.append(card)
            return self.local_model_name(card), MODEL_TYPES[ctx.models[card][2]][1]
        if card in self.global_models:
            return card, MODEL_TYPES[self.global_models[card][2]][1]
        fail(where, 'model %s not found' % card)

    def device_line(self, ctx, name, nodes, card, params, where):
        mname, module = self.model_ref(ctx, card, where)
        parts, mult = [], None
        for k, v in params:
            ast = ctx.expand(parse_expr(unquote(v), where))
            if k == 'm':
                mult = ast
                continue
            parts.append('%s=%s' % (self.instance_param(module, k, where), ctx.emit(ast)))
        parts.append(ctx.mfactor(mult))
        self.stats['instance %s' % module] += 1
        return '%s%s (%s) %s %s' % (INDENT, name, ' '.join(ctx.emit.node(n) for n in nodes),
                                    mname, ' '.join(parts))

    def emit_rc(self, ctx, letter, pos, assigns, where):
        name = pos[0]
        keys = {'r': ('r', 'resistance'), 'c': ('c', 'capacitance')}[letter]
        if len(pos) == 4:
            value, rest = pos[3], list(assigns)
        elif len(pos) == 3:
            vals = [v for k, v in assigns if k in keys]
            if len(vals) != 1:
                fail(where, 'value of %s not found' % name)
            value, rest = vals[0], [(k, v) for k, v in assigns if k not in keys]
        else:
            fail(where, '%s instance not handled' % name)
        flags = [(k, v) for k, v in rest if k in ('noisy', 'noise')]
        rest = [(k, v) for k, v in rest if k not in ('noisy', 'noise')]
        if rest:
            fail(where, 'parameters %s of %s not handled' % (rest, name))
        noisy = None
        if flags:
            a = parse_expr(unquote(flags[-1][1]), where)
            if letter != 'r' or a[0] != 'num':
                fail(where, '%s=%s of %s not handled' % (flags[-1] + (name,)))
            noisy = a[1] != 0
        ast = ctx.expand(parse_expr(unquote(value), where), hoist=False)
        n1, n2 = ctx.emit.node(pos[1]), ctx.emit.node(pos[2])
        if has_volt(ast):
            # ngspice: R -> B source i = v/R(v); C -> i = C(v)*dv/dt
            mf = ctx.need('ics55_mf', ('id', '$mfactor'))
            text = ctx.emit(ctx.behavioral(ast))
            if letter == 'r':
                expr = '%s*v(%s,%s)/(%s)' % (mf, n1, n2, text)
                if noisy:
                    # ngspice noisy=1: 4kT/R(v) at the operating point
                    t = ctx.emit(ctx.behavioral(('id', 'temper')))
                    expr += '+white_noise(4.0*%s*(%s+273.15)*%s/(%s),"thermal")' % (
                        fmt_num(K_NGSPICE), t, mf, text)
                    self.stats['behavioral r with thermal noise'] += 1
            else:
                expr = '%s*(%s)*ddt(v(%s,%s))' % (mf, text, n1, n2)
            self.stats['behavioral %s' % letter] += 1
            lines = ['%s%s (%s %s) i=%s' % (INDENT, name, n1, n2, expr)]
            if letter == 'c':
                rname = LINEAR['r'][0]
                if rname not in ctx.linear:
                    ctx.linear.append(rname)
                lines.append('%sr%spar (%s %s) %s r=%s %s' % (INDENT, name, n2, n1, rname,
                                                             C_PAR_R, ctx.mfactor(None)))
                self.stats['ngspice %s ohm across a behavioral C' % C_PAR_R] += 1
            return lines
        if noisy is False:
            fail(where, 'noisy=0 on the linear %s not handled' % name)
        mname, module, _, pname = LINEAR[letter]
        if mname not in ctx.linear:
            ctx.linear.append(mname)
        self.stats['instance %s' % module] += 1
        return ['%s%s (%s %s) %s %s=%s %s' % (INDENT, name, n1, n2, mname, pname,
                                             ctx.emit(ast), ctx.mfactor(None))]

    def emit_g(self, ctx, pos, assigns, where):
        if len(pos) != 3:
            fail(where, 'only G n+ n- cur=expr is handled')
        cur, mult = None, None
        for k, v in assigns:
            if k in ('cur', 'current'):
                cur = v
            elif k == 'm':
                mult = v
            else:
                fail(where, 'G parameter %s not handled' % k)
        if cur is None:
            fail(where, 'G without cur=')
        ast = ctx.behavioral(ctx.expand(parse_expr(unquote(cur), where), hoist=False))
        mf = ctx.need('ics55_mf', ('id', '$mfactor'))
        factor = mf
        if mult is not None:
            mast = ctx.expand(parse_expr(unquote(mult), where), hoist=False)
            factor += '*' + paren(ctx.emit(mast), mast, 11)
        self.stats['behavioral g'] += 1
        n1, n2 = ctx.emit.node(pos[1]), ctx.emit.node(pos[2])
        return ['%s%s (%s %s) i=%s*(%s)' % (INDENT, pos[0], n1, n2, factor, ctx.emit(ast))]

    def emit_mos(self, ctx, pos, assigns, where):
        if len(pos) != 6:
            fail(where, 'MOS instance needs 4 nodes and a model')
        name, card = pos[0], pos[5]
        nodes = ' '.join(ctx.emit.node(n) for n in pos[1:5])
        module = MODEL_TYPES['nmos'][1]
        given = collections.OrderedDict()
        for k, v in assigns:
            if k in given:
                fail(where, 'MOS parameter %s given twice' % k)
            given[k] = ctx.expand(parse_expr(unquote(v), where))
        if 'l' not in given or 'w' not in given:
            fail(where, 'MOS instance without l / w')
        parts = []
        for k, a in given.items():
            if k == 'm':
                continue
            vk = self.instance_param(module, k, where)
            text = ctx.emit(a)
            if k in MOS_SCALED:
                s = ctx.need('ics55_scale', ('bin', '/', ('num', SCALE), ('id', '$scale')))
                text = paren(text, a, 11) + ('*' + s) * MOS_SCALED[k]
            elif k in MOS_SCALED_LOD:
                text = '%s*%s' % (paren(text, a, 11), fmt_num(SCALE))
            parts.append('%s=%s' % (vk, text))
        parts.append(ctx.mfactor(given.get('m')))
        args = ' '.join(parts)

        # model cards: <card>.<n> bins (ngspice binning) or one card
        if card in ctx.models:
            bins = [card]
        else:
            bins = sorted((m for m in ctx.models if re.fullmatch(re.escape(card) + r'\.\d+', m)),
                          key=lambda m: int(m.rsplit('.', 1)[1]))
            if not bins:
                fail(where, 'MOS model %s not found in the subcircuit' % card)
        limits = {}
        for m in bins:
            p = dict(ctx.models[m][3])
            rng = [p.get(k) for k in ('lmin', 'lmax', 'wmin', 'wmax')]
            if all(r is None for r in rng) and len(bins) == 1:
                ctx.top_models.append(m)
                self.stats['mos instance'] += 1
                return (['%s%s (%s) %s %s' % (INDENT, name, nodes, self.local_model_name(m),
                                              args)]
                        + (self.zero_area_junctions(ctx, pos, given, bins, where)
                           if CONFIG['jct45'] else []))
            if any(r is None or r[0] != 'num' for r in rng):
                fail(where, 'card %s: lmin/lmax/wmin/wmax missing or not numbers' % m)
            limits[m] = [r[1] for r in rng]
        # ngspice (INPgetModBin): l*scale and per finger w (nf given, hsa mode)
        # against min <= x < max of each card
        lx = '%s*%s' % (paren(ctx.emit(given['l']), given['l'], 11), fmt_num(SCALE))
        wx = paren(ctx.emit(given['w']), given['w'], 11)
        if 'nf' in given:
            wx = BIN_W % {'w': wx, 'nf': paren(ctx.emit(given['nf']), given['nf'], 12),
                          'scale': fmt_num(SCALE)}
        else:
            wx = '%s*%s' % (wx, fmt_num(SCALE))
        binned = len(bins) > 1
        ctx.binned = getattr(ctx, 'binned', set())
        lines = []
        for i, m in enumerate(bins):
            lmin, lmax, wmin, wmax = limits[m]
            lines.append('%s%s %s>=%s&&%s<%s&&%s>=%s&&%s<%s' % (
                INDENT, '@if' if i == 0 else '@elseif', lx, fmt_num(lmin), lx, fmt_num(lmax),
                wx, fmt_num(wmin), wx, fmt_num(wmax)))
            mname = self.local_model_name(m)
            if binned:
                lines.extend(self.model_lines(mname, ctx.models[m], ctx.emit, INDENT * 2))
                ctx.binned.add(m)
            elif m not in ctx.top_models:
                ctx.top_models.append(m)
            lines.append('%s%s (%s) %s %s' % (INDENT * 2, name, nodes, mname, args))
        lines.append('%s@else' % INDENT)
        lines.append('%s%s (%s) ics55_error_%s_l_w_outside_the_model_cards' % (
            INDENT * 2, name, nodes, ctx.sub.name))
        lines.append('%s@end' % INDENT)
        self.stats['mos instance'] += 1
        self.stats['mos bin card'] += len(bins) if binned else 0
        if CONFIG['jct45']:
            lines += self.zero_area_junctions(ctx, pos, given, bins, where)
        return lines

    def zero_area_junctions(self, ctx, pos, given, bins, where):
        """BSIM4.5's 1e-14 A junctions without area (see JCT45)."""
        cards = [ctx.models[m] for m in bins]
        if {c[2] for c in cards} - {'nmos', 'pmos'} or len({c[2] for c in cards}) != 1:
            fail(where, 'MOS cards of %s are not all nmos or all pmos' % pos[5])
        pmos = cards[0][2] == 'pmos'

        def value(key, default):
            vals = set()
            for c in cards:
                a = dict(c[3]).get(key)
                if a is not None and a[0] != 'num':
                    fail(where, 'card %s: %s is not a number' % (c[1], key))
                vals.add(default if a is None else a[1])
            if len(vals) != 1:
                fail(where, '%s differs between the cards of %s' % (key, pos[5]))
            return vals.pop()
        if value('diomod', 1) != 2 or value('rbodymod', 0) != 0:
            fail(where, '%s: the zero area junction is written for diomod 2, rbodymod 0'
                 % pos[5])
        njs, ijs = value('njs', 1.0), value('ijthsfwd', 0.1)
        d, s, b = (ctx.emit.node(n) for n in (pos[1], pos[3], pos[4]))
        ctx.header_extra[JCT45] = '1'
        mf = ctx.need('ics55_mf', ('id', '$mfactor'))
        if 'm' in given:
            mf = '%s*%s' % (paren(ctx.emit(given['m']), given['m'], 11), mf)
        lines = []
        for side, node, ka, kp, nj, ij in (
                ('s', s, 'as', 'ps', njs, ijs),
                ('d', d, 'ad', 'pd', value('njd', njs), value('ijthdfwd', ijs))):
            if ka not in given or kp not in given:
                continue            # BSIM4 takes the area from the geometry
            nvt = ctx.need('ics55_nvt' + side, ('bin', '*', ('num', nj * BSIM4_KBOQ), (
                'bin', '+', ('id', '$temp'), ('num', 273.15))))
            vj = ctx.need('ics55_vj' + side, ('bin', '*', ('id', nvt),
                                                ('num', math.log1p(ij / JCT45_IS))))
            n1, n2 = (node, b) if pmos else (b, node)
            v = 'v(%s,%s)' % (n1, n2)
            expr = '%s*(%s<=%s?%s*(exp(%s/%s)-1):%s+%s/%s*(%s-%s))' % (
                mf, v, vj, fmt_num(JCT45_IS), v, nvt, fmt_num(ij), fmt_num(ij + JCT45_IS),
                nvt, v, vj)
            lines.append('%s@if %s!=0&&%s<=0&&%s<=0' % (
                INDENT, JCT45, paren(ctx.emit(given[ka]), given[ka], 9),
                paren(ctx.emit(given[kp]), given[kp], 9)))
            lines.append('%s%sics55_j%s (%s %s) i=%s' % (INDENT, INDENT, side, n1, n2, expr))
            lines.append('%s@end' % INDENT)
            self.stats['behavioral zero area junction'] += 1
        return lines


# ---------------------------------------------------------------------------
# Checks on the section structure

class SectionChecker:
    """VACASK evaluates the top-level parameters of a netlist (all included
    sections together) literals first, then the others in order; a name
    defined twice is an error. ngspice is more lenient, so the combinations a
    user includes are checked here."""

    def __init__(self, lib):
        self.lib = lib

    def section(self, rel, name):
        for it in self.lib.files[rel].items:
            if it[0] == 'section' and it[1].name == name:
                return it[1]
        return None

    def flatten(self, cont, rel, out, stack):
        for item in cont.items:
            kind = item[0]
            if kind == 'param':
                out.append(('param', item[1], item[2], rel))
            elif kind == 'model':
                out.append(('def', 'model ' + item[1], None, rel))
            elif kind == 'subckt':
                out.append(('def', 'subckt ' + item[1].name, None, rel))
            elif kind == 'include':
                key = (item[1], item[2])
                if key in stack:
                    out.append(('error', 'recursive include %s %s' % key, None, rel))
                    continue
                target = self.lib.files.get(item[1])
                if target is not None and item[2] is not None:
                    target = self.section(item[1], item[2])
                if target is None:
                    out.append(('error', 'include %s %s not found' % key, None, rel))
                    continue
                self.flatten(target, item[1], out, stack + (key,))

    def check(self, sections):
        items = []
        for s in sections:
            sec = self.section(MAIN_LIB, s)
            if sec is None:
                return ['section %s not found' % s]
            self.flatten(sec, MAIN_LIB, items, ())
        problems = [i[1] for i in items if i[0] == 'error']
        seen = {}
        for it in items:
            if it[0] in ('param', 'def'):
                key = ('parameter ' if it[0] == 'param' else '') + it[1]
                if key in seen:
                    problems.append('%s defined twice (%s, %s)' % (key, seen[key], it[3]))
                seen[key] = it[3]
        params = [it for it in items if it[0] == 'param']
        names = {p[1] for p in params}
        literal = lambda a: a[0] == 'num' and a[1] >= 0
        done = {p[1] for p in params if literal(p[2])}
        for p in params:
            if literal(p[2]):
                continue
            for d in sorted(idents(p[2])):
                if d.startswith('$') or d in IDENT_MAP:
                    continue
                if d not in names:
                    problems.append('%s uses %s, which is not defined' % (p[1], d))
                elif d not in done:
                    problems.append('%s uses %s before its definition' % (p[1], d))
            done.add(p[1])
        return problems


# ---------------------------------------------------------------------------

HEADER = """\
// ICsprout55 (ics55) models for VACASK. GENERATED, do not edit.
// Source: libs.tech/ngspice/%s (the ngspice copy of the vendor HSPICE models)
// Generator: hacking/vacask/ngspice2vacask.py (see hacking/vacask/README.md)
"""

# section combinations a deck includes together (one corner per device group)
COMBOS = ([['%s_%s%s' % (c, d, pre if d == 'mos' else '')
            for d in ('mos', 'bjt', 'dio', 'res', 'var', 'mom')]
           for c in ('tt', 'ff', 'ss', 'mc') for pre in ('', '_pre')] +
          [['%s_mos%s' % (c, pre)] + ['tt_%s' % d for d in ('bjt', 'dio', 'res', 'var', 'mom')]
           for c in ('fnsp', 'snfp') for pre in ('', '_pre')])


def check_bsim4v5_va(path):
    """The shipped Verilog-A source: present, the module the library names."""
    for f in (path, os.path.join(os.path.dirname(path), BSIM4_TERMS),
              os.path.join(os.path.dirname(path), BSIM4_LICENSE)):
        if not os.path.exists(f):
            raise TranslateError('%s missing (--bsim4 v5; hacking/vacask/bsim4v5/README.md '
                                 'makes it)' % f)
    m = re.search(r'^\s*module\s+(\w+)', open(path).read(), re.M)
    if not m or m.group(1) != BSIM4['v5'][0]:
        raise TranslateError('%s: module %s, expected %s' % (
            path, m.group(1) if m else '?', BSIM4['v5'][0]))


def translate(src):
    osdi = json.load(open(PARAMS_JSON))
    lib = Library(src)
    lib.load_all()
    report = collections.defaultdict(list)
    normalize(lib, report)
    tr = Translator(lib, osdi)
    tr.report.update(report)
    outputs = collections.OrderedDict()
    for rel in lib.order:
        lines = [HEADER % rel] + tr.emit_container(lib.files[rel], rel)
        text = '\n'.join(lines)
        outputs[rel] = re.sub(r'\n{3,}', '\n\n', text).rstrip('\n') + '\n'
    checker = SectionChecker(lib)
    problems = collections.OrderedDict()
    sections = [it[1].name for it in lib.files[MAIN_LIB].items if it[0] == 'section']
    single = {}
    for s in sections:
        single[s] = set(checker.check([s]))
        if single[s]:
            problems[s] = sorted(single[s])
    for c in COMBOS:
        p = [x for x in checker.check(c) if not any(x in single[s] for s in c)]
        if p:
            problems[' + '.join(c)] = sorted(set(p))
    return tr, outputs, problems


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--src', default=SRC_DEFAULT)
    ap.add_argument('--out', default=OUT_DEFAULT)
    ap.add_argument('--check', action='store_true', help='translate, write nothing')
    ap.add_argument('--bsim4', choices=sorted(BSIM4), default='v5',
                    help='v5: sp_bsim4v5 (ngspice BSIM4v5, shipped as osdi/bsim4v5.va); '
                         'v8: VACASK sp_bsim4v8 + BSIM4.5 zero-area junctions')
    ap.add_argument('--bsim4v5-va', default=BSIM4V5_VA, help='Verilog-A source of sp_bsim4v5')
    ap.add_argument('--verbose', '-v', action='store_true')
    args = ap.parse_args()
    configure_bsim4(args.bsim4)
    try:
        if args.bsim4 == 'v5':
            check_bsim4v5_va(args.bsim4v5_va)
        tr, outputs, problems = translate(args.src)
    except TranslateError as e:
        print('error: %s' % e, file=sys.stderr)
        return 1
    va_out = os.path.join(args.out, os.path.dirname(MAIN_LIB), BSIM4['v5'][1])
    if not args.check:
        for rel, text in outputs.items():
            path = os.path.join(args.out, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w') as f:
                f.write(text)
        # the Verilog-A source, the BSIM terms of use (B4TERMS_OF_USE: ship
        # them with the model) and the licence of the .va next to it
        shipped = [(args.bsim4v5_va, va_out)] + [
            (os.path.join(os.path.dirname(args.bsim4v5_va), f),
             os.path.join(os.path.dirname(va_out), f)) for f in (BSIM4_TERMS, BSIM4_LICENSE)]
        for s, d in shipped:
            if args.bsim4 == 'v5':
                os.makedirs(os.path.dirname(d), exist_ok=True)
                shutil.copyfile(s, d)
            elif os.path.exists(d):
                os.remove(d)        # a v8 library does not load it
        if args.bsim4 == 'v8' and os.path.isdir(os.path.dirname(va_out)) \
                and not os.listdir(os.path.dirname(va_out)):
            os.rmdir(os.path.dirname(va_out))
    print('%d files %s (BSIM4: %s)' % (
        len(outputs), 'checked' if args.check else 'written to %s' % os.path.relpath(args.out),
        MODEL_TYPES['nmos'][1]))
    for k in sorted(tr.stats):
        print('  %-28s %d' % (k, tr.stats[k]))
    print('model parameters left out (ngspice ignores them, see DROP):')
    for k in sorted(tr.dropped):
        print('  %-28s %d cards' % (k, tr.dropped[k]))
    for k in sorted(tr.report):
        items = tr.report[k]
        print('%s: %d' % (k, len(items)))
        for x in items[:None if args.verbose else 6]:
            print('  ' + x)
        if not args.verbose and len(items) > 6:
            print('  ... (-v lists all)')
    for title, p in problems.items():
        print('PROBLEM in %s:' % title)
        for x in p:
            print('  ' + x)
    return 2 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
