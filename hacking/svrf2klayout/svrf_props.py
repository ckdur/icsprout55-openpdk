#!/usr/bin/env python3
"""
Calibre device property programs (DMACRO bodies with "[ PROPERTY ... ]") -> Ruby.

A DEVICE statement with `CMACRO <name> <args>` computes its properties with the program of the
DMACRO <name>:

    DMACRO MOM_PRO_2T mom_finger TMM BMM {
        [PROPERTY LF,NF,mismod_mom,tm,bm,mr
        NF= count(mom_finger)
        A = AREA(mom_finger)/NF
        LF= A/1.0E-07+1.0E-07
        ...
        ]
    }

translate() turns such a body into Ruby code for the LVS runtime (svrf_lvs_runtime.rb,
SvPropCtx): every assignment becomes `m.let("NAME") { <expr> }`, IF / ELSE IF / ELSE and the
#IFDEF switches become Ruby conditionals, `[PROPERTY a, b` sets the output property list.
Identifiers are resolved at run time (local value, macro argument, deck VARIABLE); the
measurement functions (AREA, PERIMETER, PERIM_CO, COUNT ...) take layer arguments.
A function the runtime does not implement (ENCLOSURE_VECTOR, DFM_VEC_VAL, TVF_NUM_FUN,
perimeter_inside ...: LOD / WPE / S/D area) makes the value undefined, and every value
computed from it; these properties are never traced by the deck.
"""
import re

# functions whose arguments are layers (an identifier names a layer, not a value)
LAYER_FUNCS = {'AREA', 'PERIMETER', 'PERIM_CO', 'PERIM_IN', 'PERIM_OUT', 'COUNT', 'PERIMETER_INSIDE',
               'PERIMETER_COINCIDE', 'ENCLOSURE_VECTOR', 'DFM_VEC_VAL', 'TOP', 'BOTTOM'}

TOK = re.compile(r'''
    (?P<ws>[ \t\r]+) |
    (?P<nl>\n) |
    (?P<num>(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?) |
    (?P<str>"[^"]*") |
    (?P<id>[A-Za-z_][A-Za-z_0-9]*) |
    (?P<op>==|!=|<=|>=|&&|\|\||::|[-+*/()<>,{}\[\]=!]) |
    (?P<bad>.)
''', re.X)


class PropError(Exception):
    pass


def tokenize(text):
    out = []
    for line in text.split('\n'):
        s = line.strip()
        m = re.match(r'#(IFDEF|IFNDEF|ELSE|ENDIF)\b(.*)$', s, re.I)
        if m:
            out.append(('pp', m.group(1).upper(), m.group(2).split()))
            continue
        line = re.sub(r'//.*$', '', line)
        for mm in TOK.finditer(line):
            k = mm.lastgroup
            if k == 'ws':
                continue
            if k == 'bad':
                raise PropError('bad character %r' % mm.group())
            out.append((k, mm.group(), None))
        out.append(('nl', '\n', None))
    return out


def rb_str(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


class Translator:
    def __init__(self, toks):
        self.t = toks
        self.i = 0
        self.out = []
        self.lays = []     # identifiers used as layer arguments
        self.props = []    # union of the [PROPERTY ...] lists

    def peek(self, skip_nl=True):
        j = self.i
        while skip_nl and j < len(self.t) and self.t[j][0] == 'nl':
            j += 1
        return self.t[j] if j < len(self.t) else None

    def skip_nl(self):
        while self.i < len(self.t) and self.t[self.i][0] == 'nl':
            self.i += 1

    def next(self, skip_nl=True):
        if skip_nl:
            self.skip_nl()
        if self.i >= len(self.t):
            raise PropError('unexpected end')
        tk = self.t[self.i]
        self.i += 1
        return tk

    def expect(self, v):
        tk = self.next()
        if tk[1].upper() != v.upper():
            raise PropError('expected %s, got %s' % (v, tk[1]))

    def emit(self, s, ind):
        self.out.append('  ' * ind + s)

    # --- statements ---
    def block(self, ind, stop=('}',)):
        while True:
            tk = self.peek()
            if tk is None:
                return
            if tk[0] == 'op' and tk[1] in stop:
                return
            if tk[0] == 'pp' and tk[1] in ('ELSE', 'ENDIF'):
                return
            self.statement(ind)

    def statement(self, ind):
        tk = self.next()
        k, v, a = tk
        if k == 'pp':
            if v not in ('IFDEF', 'IFNDEF'):
                raise PropError('stray #%s' % v)
            cond = 'sv_ifdef(%s, %s)' % (rb_str(a[0]), rb_str(a[1]) if len(a) > 1 else 'nil')
            self.emit('if %s%s' % ('!' if v == 'IFNDEF' else '', cond), ind)
            self.block(ind + 1, stop=())
            tk = self.next()
            if tk[0] == 'pp' and tk[1] == 'ELSE':
                self.emit('else', ind)
                self.block(ind + 1, stop=())
                tk = self.next()
            if not (tk[0] == 'pp' and tk[1] == 'ENDIF'):
                raise PropError('missing #ENDIF')
            self.emit('end', ind)
            return
        if k == 'op' and v == '[':
            nt = self.peek()
            if nt and nt[1].upper() == 'PROPERTY':
                self.next()
                names = []
                while True:
                    x = self.next(skip_nl=False)
                    if x[0] == 'nl':
                        break
                    if x[0] == 'id':
                        names.append(x[1])
                        if x[1] not in self.props:
                            self.props.append(x[1])
                self.emit('m.props(%s)' % ('[' + ', '.join(rb_str(n) for n in names) + ']'), ind)
                return
            raise PropError('[ without PROPERTY')
        if k == 'op' and v == ']':
            return
        if k == 'id' and v.upper() == 'IF':
            self.if_chain(ind)
            return
        if k == 'id':
            nt = self.peek(skip_nl=False)
            if nt and nt[1] == '=':
                self.next()
                e = self.expr()
                self.emit('m.let(%s) { %s }' % (rb_str(v), e), ind)
                return
        raise PropError('unexpected %s' % v)

    def if_chain(self, ind, first=True):
        self.expect('(')
        c = self.expr()
        self.expect(')')
        self.expect('{')
        var = '_c%d' % len(self.out)
        self.emit('%s = m.cond { %s }' % (var, c), ind)
        self.emit('if %s == true' % var, ind)
        self.block(ind + 1)
        self.expect('}')
        nt = self.peek()
        if nt and nt[1].upper() == 'ELSE':
            self.next()
            nt = self.peek()
            self.emit('elsif %s == false' % var, ind)
            if nt and nt[1].upper() == 'IF':
                self.next()
                self.if_chain(ind + 1)
            else:
                self.expect('{')
                self.block(ind + 1)
                self.expect('}')
        self.emit('end', ind)

    # --- expressions ---
    BIN = [('||',), ('&&',), ('==', '!=', '<', '>', '<=', '>='), ('+', '-'), ('*', '/')]

    def expr(self, lvl=0, layer_ctx=False):
        if lvl == len(self.BIN):
            return self.unary(layer_ctx)
        a = self.expr(lvl + 1, layer_ctx)
        while True:
            # an expression ends at a newline outside parentheses
            nt = self.peek(skip_nl=self.paren > 0)
            if nt is None or nt[0] != 'op' or nt[1] not in self.BIN[lvl]:
                return a
            self.next(skip_nl=self.paren > 0)
            b = self.expr(lvl + 1, layer_ctx)
            op = {'||': '||', '&&': '&&'}.get(nt[1], nt[1])
            if op in ('+', '-', '*', '/'):
                a = 'm.ar(%s, %s, %s)' % (rb_str(op), a, b)
            else:
                a = '(%s %s %s)' % (a, op, b)

    paren = 0

    def unary(self, layer_ctx):
        tk = self.next(skip_nl=self.paren > 0)
        k, v, _ = tk
        if k == 'op' and v == '-':
            return '(-(%s))' % self.unary(layer_ctx)
        if k == 'op' and v == '!':
            return '(!(%s))' % self.unary(layer_ctx)
        if k == 'op' and v == '(':
            self.paren += 1
            e = self.expr()
            self.expect(')')
            self.paren -= 1
            return '(%s)' % e
        if k == 'num':
            return repr(float(v))
        if k == 'str':
            return rb_str(v[1:-1])
        if k == 'id':
            nt = self.peek(skip_nl=False)
            if nt and nt[1] == '(':
                self.next()
                self.paren += 1
                args = []
                lay = v.upper() in LAYER_FUNCS
                if self.peek()[1] != ')':
                    while True:
                        args.append(self.expr(layer_ctx=lay))
                        if self.peek()[1] == ',':
                            self.next()
                            continue
                        break
                self.expect(')')
                self.paren -= 1
                return 'm.fn(%s, [%s])' % (rb_str(v.upper()), ', '.join(args))
            if layer_ctx:
                if v not in self.lays:
                    self.lays.append(v)
                return 'm.lay(%s)' % rb_str(v)
            return 'm.v(%s)' % rb_str(v)
        raise PropError('unexpected %s in expression' % v)


def translate(name, args, body):
    """Ruby code registering the property program; raises PropError if it cannot be parsed"""
    tr = Translator(tokenize(body))
    tr.block(1, stop=())
    if tr.peek() is not None:
        raise PropError('trailing %s' % tr.peek()[1])
    head = 'sv_prop_macro(%s, [%s], [%s], [%s]) do |m|' % (
        rb_str(name), ', '.join(rb_str(a) for a in args), ', '.join(rb_str(a) for a in tr.lays),
        ', '.join(rb_str(a) for a in tr.props))
    return '\n'.join([head] + tr.out + ['end'])


def is_property_program(body):
    return re.search(r'\[\s*PROPERTY\b', body, re.I) is not None
