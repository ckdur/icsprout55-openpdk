#!/usr/bin/env python3
"""Reader and evaluator for Calibre xRC (xCalibrate xACT) plaintext rule decks.

Used only to evaluate the vendor capacitance / resistance models on canonical
geometries for the parasitic correlation (docs/xrc_correlation.md).  The decks
themselves are local, third-party licensed and never committed; this module
copies no deck text anywhere, it only computes numbers from them.

Supported subset (what the ICsprout55 decks use):
  * preprocessor: #IFDEF/#IFNDEF/#ELSE/#ENDIF (SVRF, with $vars) and
    #ifdef/#ifndef/#else/#endif/#define (lower case); nothing is defined unless
    passed in ``defines``;
  * VARIABLE name value;
  * PEX TABLE {PIECEWISE|STEPWISE} NAME layer [layer2] [ CORNERS/WIDTHS/SPACINGS/VALUE ];
  * DFM FUNCTION [ name (number x1[, number x2]) MATRIX TRUNCATE {..}{..} :: {..}.. ];
  * CAPACITANCE ... / RESISTANCE ... model bodies [ ... ] with C like code
    (assignments, arrays ``x(1) = {..}``, if / else if / else, function calls).

The geometric functions (width(), distance(), radius_up() ...) come from a
dict given per evaluation, so a caller builds a canonical structure by hand.
"""

import math
import re

# ---------------------------------------------------------------- preprocess


def preprocess(text, defines=None):
    """Return the active lines of an xRC deck (both SVRF and C style directives)."""
    defs = dict(defines or {})
    out = []
    stack = []  # (parent_active, this_branch_taken, active)
    active = True
    for line in text.split("\n"):
        s = line.strip()
        m = re.match(r"#(IFDEF|IFNDEF|ifdef|ifndef)\s+(\S+)(?:\s+(\S+))?", s)
        if m:
            kind, name, val = m.group(1).lower(), m.group(2), m.group(3)
            name = name.lstrip("$")
            if val is not None and not val.startswith("//"):
                cond = defs.get(name) == val
            else:
                cond = name in defs
            if kind == "ifndef":
                cond = not cond
            stack.append((active, cond))
            active = active and cond
            continue
        if re.match(r"#(ELSE|else)\b", s):
            parent, cond = stack[-1]
            stack[-1] = (parent, not cond)
            active = parent and not cond
            continue
        if re.match(r"#(ENDIF|endif)\b", s):
            active = stack.pop()[0]
            continue
        m = re.match(r"#(define|DEFINE)\s+(\S+)(?:\s+(\S+))?", s)
        if m:
            if active:
                v = m.group(3)
                defs[m.group(2).lstrip("$")] = None if (v is None or v.startswith("//")) else v
            continue
        if active:
            out.append(line)
    return out


def strip_comment(line):
    i = line.find("//")
    return line if i < 0 else line[:i]


# ---------------------------------------------------------------- expression engine

TOK = re.compile(r"\s*(?:(\d+\.\d*(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?|\d+(?:[eE][-+]?\d+)?)"
                 r"|(\"[^\"]*\")|([A-Za-z_][A-Za-z_0-9]*)|(&&|\|\||==|!=|<=|>=|[-+*/(){}<>=!,;:]))")


def tokenize(src):
    toks = []
    pos = 0
    src = src.rstrip()
    while pos < len(src):
        m = TOK.match(src, pos)
        if not m:
            if src[pos:].strip() == "":
                break
            raise SyntaxError("bad token near %r" % src[pos:pos + 30])
        pos = m.end()
        num, st, ident, op = m.groups()
        if num is not None:
            toks.append(("n", float(num)))
        elif st is not None:
            toks.append(("s", st[1:-1]))
        elif ident is not None:
            toks.append(("i", ident.lower() if ident.lower() in ("if", "else") else ident))
        else:
            toks.append(("o", op))
    return toks


class Parser:
    def __init__(self, toks):
        self.t = toks
        self.p = 0

    def peek(self, k=0):
        return self.t[self.p + k] if self.p + k < len(self.t) else ("e", None)

    def take(self):
        tok = self.peek()
        self.p += 1
        return tok

    def expect(self, val):
        tok = self.take()
        if tok[1] != val:
            raise SyntaxError("expected %r got %r at %d" % (val, tok, self.p))
        return tok

    # statements
    def block(self):
        self.expect("{")
        body = []
        while self.peek()[1] != "}":
            st = self.stmt()
            if st is not None:
                body.append(st)
        self.expect("}")
        return body

    def stmts(self):
        out = []
        while self.peek()[0] != "e":
            st = self.stmt()
            if st is not None:
                out.append(st)
        return out

    def stmt(self):
        tok = self.peek()
        if tok == ("o", ";"):
            self.take()
            return None
        if tok[0] == "i" and tok[1] == "PROPERTY":
            self.take()
            names = []
            while self.peek()[0] == "i" and self.peek(1)[1] not in ("=", "("):
                names.append(self.take()[1])
                if self.peek()[0] != "i":
                    break
            return ("prop", names)
        if tok[0] == "i" and tok[1] == "if":
            self.take()
            self.expect("(")
            cond = self.expr()
            self.expect(")")
            then = self.block() if self.peek()[1] == "{" else [self.stmt()]
            els = []
            if self.peek() == ("i", "else"):
                self.take()
                if self.peek() == ("i", "if"):
                    els = [self.stmt()]
                else:
                    els = self.block() if self.peek()[1] == "{" else [self.stmt()]
            return ("if", cond, then, els)
        if tok[0] == "i" and self.peek(1)[1] == "(" and self.peek(2)[0] == "n" and self.peek(3)[1] == ")" \
                and self.peek(4)[1] == "=" and self.peek(5)[1] == "{":
            name = self.take()[1]
            self.take(); self.take(); self.take(); self.take(); self.take()
            vals = []
            while self.peek()[1] != "}":
                t = self.take()
                if t[0] == "n":
                    vals.append(t[1])
                elif t[1] == "-":
                    vals.append(-self.take()[1])
            self.expect("}")
            return ("arr", name, vals)
        if tok[0] == "i" and self.peek(1)[1] == "=":
            name = self.take()[1]
            self.take()
            return ("set", name, self.expr())
        raise SyntaxError("statement at %r" % (self.t[self.p:self.p + 8],))

    # expressions (C precedence)
    def expr(self):
        return self.orx()

    def orx(self):
        a = self.andx()
        while self.peek()[1] == "||":
            self.take()
            a = ("||", a, self.andx())
        return a

    def andx(self):
        a = self.cmp()
        while self.peek()[1] == "&&":
            self.take()
            a = ("&&", a, self.cmp())
        return a

    def cmp(self):
        a = self.add()
        while self.peek()[1] in ("<", ">", "<=", ">=", "==", "!="):
            op = self.take()[1]
            a = (op, a, self.add())
        return a

    def add(self):
        a = self.mul()
        while self.peek()[1] in ("+", "-"):
            op = self.take()[1]
            a = (op, a, self.mul())
        return a

    def mul(self):
        a = self.unary()
        while self.peek()[1] in ("*", "/"):
            op = self.take()[1]
            a = (op, a, self.unary())
        return a

    def unary(self):
        if self.peek()[1] == "-":
            self.take()
            return ("neg", self.unary())
        if self.peek()[1] == "+":
            self.take()
            return self.unary()
        if self.peek()[1] == "!":
            self.take()
            return ("not", self.unary())
        return self.atom()

    def atom(self):
        tok = self.take()
        if tok[0] == "n":
            return ("num", tok[1])
        if tok[0] == "s":
            return ("str", tok[1])
        if tok[1] == "(":
            e = self.expr()
            self.expect(")")
            return e
        if tok[0] == "i":
            if self.peek()[1] == "(":
                self.take()
                args = []
                while self.peek()[1] != ")":
                    args.append(self.expr())
                    if self.peek()[1] == ",":
                        self.take()
                self.expect(")")
                return ("call", tok[1], args)
            return ("var", tok[1])
        raise SyntaxError("atom %r" % (tok,))


# ---------------------------------------------------------------- deck


def interp1(xs, ys, x):
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]:
            t = (x - xs[i]) / (xs[i + 1] - xs[i]) if xs[i + 1] != xs[i] else 0
            return ys[i] + t * (ys[i + 1] - ys[i])
    return ys[-1]


def interp2(xs, ys, z, x, y):
    """z[iy][ix]; bilinear, clamped (MATRIX TRUNCATE)."""
    col = [interp1(xs, row, x) for row in z]
    return interp1(ys, col, y)


class Deck:
    def __init__(self, path, defines=None):
        text = open(path, errors="replace").read()
        self.lines = preprocess(text, defines)
        self.vars = {}
        self.tables = {}   # (NAME, layer1[, layer2]) -> dict
        self.funcs = {}    # name -> (grids, values)
        self.models = []   # dicts: kind (list of header words), layers, body (AST), header comment
        self._parse()

    def _parse(self):
        L = self.lines
        i = 0
        last_comment = ""
        n = len(L)
        while i < n:
            raw = L[i]
            s = raw.strip()
            if s.startswith("//  model:") or s.startswith("// model"):
                last_comment = s
            code = strip_comment(raw).strip()
            if not code:
                i += 1
                continue
            w = code.split()
            if w[0] == "VARIABLE" and len(w) >= 3:
                try:
                    self.vars[w[1]] = float(w[2])
                except ValueError:
                    self.vars[w[1]] = w[2]
                i += 1
                continue
            if code.startswith("PEX TABLE"):
                j, body = self._bracket(i)
                hdr = code.split("[")[0].split()
                kind, name, layers = hdr[2], hdr[3], tuple(hdr[4:])
                self.tables[(name,) + layers] = self._table(kind, body)
                i = j
                continue
            if code.startswith("DFM FUNCTION"):
                j, body = self._bracket(i, first_inline=True)
                m = re.match(r"DFM FUNCTION\s*\[\s*(\w+)", code)
                self.funcs[m.group(1)] = self._func(body)
                i = j
                continue
            if w[0] in ("CAPACITANCE", "RESISTANCE"):
                hdr = code.split("[")[0].split()
                j, body = self._bracket(i)
                self.models.append({"hdr": hdr, "comment": last_comment, "src": body, "ast": None})
                last_comment = ""
                i = j
                continue
            i += 1

    def _bracket(self, i, first_inline=False):
        """Text between the first '[' at or after line i and its matching ']'."""
        L = self.lines
        buf = []
        depth = 0
        started = False
        j = i
        while j < len(L):
            code = strip_comment(L[j])
            for k, ch in enumerate(code):
                if ch == "[":
                    depth += 1
                    if not started:
                        started = True
                        start_k = k + 1
                        continue
                elif ch == "]" and started:
                    depth -= 1
                    if depth == 0:
                        buf.append(code[start_k if not buf else 0:k] if not buf else code[:k])
                        return j + 1, "\n".join(buf)
            if started:
                buf.append(code[start_k:] if not buf else code)
            j += 1
        return j, "\n".join(buf)

    @staticmethod
    def _table(kind, body):
        d = {"kind": kind}
        for m in re.finditer(r"(\w+)\(\s*\d+\s*\)\s*=\s*\{([^}]*)\}", body):
            vals = []
            for v in m.group(2).split():
                try:
                    vals.append(float(v))
                except ValueError:
                    vals.append(v)
            d[m.group(1)] = vals
        return d

    @staticmethod
    def _func(body):
        head, _, vals = body.partition("::")
        grids = [[float(x) for x in g.split()] for g in re.findall(r"\{([^}]*)\}", head)]
        rows = [[float(x) for x in g.split()] for g in re.findall(r"\{([^}]*)\}", vals)]
        return grids, rows

    # ------------------------------------------------------------ lookups
    def lookup1(self, name, layer1, corner, x, y, layer2=None):
        t = self.tables.get((name, layer1)) if layer2 is None else self.tables.get((name, layer1, layer2))
        if t is None:
            t = self.tables.get((name, layer1))
        if t is None:
            return 0.0  # missing table = no correction (Calibre returns 0 / -1 for absent tables)
        vals = t.get("VALUE", [0.0])
        if "WIDTHS" in t and "SPACINGS" in t and len(vals) > 1:
            ws, ss = t["WIDTHS"], t["SPACINGS"]
            z = [vals[k * len(ss):(k + 1) * len(ss)] for k in range(len(ws))]  # z[iw][is]
            col = [interp1(ss, row, y) for row in z] if t["kind"] == "PIECEWISE" else \
                [row[max(0, sum(1 for s in ss if s <= y) - 1)] for row in z]
            if t["kind"] == "PIECEWISE":
                return interp1(ws, col, x)
            return col[max(0, sum(1 for w in ws if w <= x) - 1)]
        if "THICKNESS" in t and len(vals) > 1:
            return interp1(t["THICKNESS"], vals, x)
        return vals[0] if vals else 0.0

    def dfm_eval(self, name, *args):
        grids, rows = self.funcs[name]
        if len(grids) == 1:
            return interp1(grids[0], rows[0], args[0])
        return interp2(grids[0], grids[1], rows, args[0], args[1])

    # ------------------------------------------------------------ models
    def find(self, pred):
        return [m for m in self.models if pred(m)]

    def compile(self, model):
        if model["ast"] is None:
            model["ast"] = Parser(tokenize(model["src"])).stmts()
        return model["ast"]

    def evaluate(self, model, geom, prop="C"):
        ast = self.compile(model)
        layers = [w for w in model["hdr"] if w.startswith("XCALIBRATE__")]
        env = Env(self, geom, layers)
        env.run(ast)
        return env.local.get(prop, 0.0), env.local


TABLE_FUNCS = {
    "delta_tbl": "DELTA", "bias1_tbl": "BIAS1", "bias2_tbl": "BIAS2",
    "bias1_r_tbl": "BIAS1_R", "bias2_r_tbl": "BIAS2_R",
    "delta_r_right_tbl": "DELTA_R", "delta_r_left_tbl": "DELTA_R",
}


class Env:
    def __init__(self, deck, geom, layers):
        self.d = deck
        self.g = geom
        self.layers = layers
        self.local = {}
        self.arrays = {}

    def run(self, stmts):
        for st in stmts:
            k = st[0]
            if k == "set":
                self.local[st[1]] = self.ev(st[2])
            elif k == "if":
                if self.truth(self.ev(st[1])):
                    self.run(st[2])
                else:
                    self.run(st[3])
            elif k == "arr":
                self.arrays[st[1]] = st[2]

    @staticmethod
    def truth(v):
        return bool(v) and v != 0

    def var(self, name):
        if name in self.local:
            return self.local[name]
        if name in self.d.vars:
            return self.d.vars[name]
        if name in self.g:
            return self.g[name]
        raise NameError(name)

    def ev(self, e):
        k = e[0]
        if k == "num":
            return e[1]
        if k == "str":
            return e[1]
        if k == "var":
            return self.var(e[1])
        if k == "neg":
            return -self.ev(e[1])
        if k == "not":
            return 0.0 if self.truth(self.ev(e[1])) else 1.0
        if k == "call":
            return self.call(e[1], e[2])
        a = self.ev(e[1])
        if k == "&&":
            return 1.0 if (self.truth(a) and self.truth(self.ev(e[2]))) else 0.0
        if k == "||":
            return 1.0 if (self.truth(a) or self.truth(self.ev(e[2]))) else 0.0
        b = self.ev(e[2])
        if k == "+":
            return a + b
        if k == "-":
            return a - b
        if k == "*":
            return a * b
        if k == "/":
            return a / b if b != 0 else 0.0
        if k == "<":
            return float(a < b)
        if k == ">":
            return float(a > b)
        if k == "<=":
            return float(a <= b)
        if k == ">=":
            return float(a >= b)
        if k == "==":
            return float(a == b)
        if k == "!=":
            return float(a != b)
        raise ValueError(k)

    def call(self, name, args):
        if name in TABLE_FUNCS:
            return TABLE_FUNCS[name]
        if name == "layer1":
            return self.layers[0] if self.layers else ""
        if name == "layer2":
            return self.layers[1] if len(self.layers) > 1 else ""
        if name == "layer3":
            return self.layers[2] if len(self.layers) > 2 else ""
        if name.endswith("_layer"):  # delta_r_right_layer() etc.
            return self.layers[0]
        v = [self.ev(a) for a in args]
        if name == "lookup1":
            return self.d.lookup1(v[0], v[1], v[2], v[3], v[4])
        if name == "lookup2":
            return self.d.lookup1(v[0], v[1], v[3], v[4], v[5], layer2=v[2])
        if name == "DFM_EVAL":
            return self.d.dfm_eval(v[0], *v[1:])
        if name == "get_value":
            arr = self.arrays.get(v[0], [0.0])
            idx = int(v[1])
            return arr[idx] if idx < len(arr) else arr[-1]
        if name == "exp":
            return math.exp(max(-700.0, min(700.0, v[0])))
        if name == "pow":
            if v[0] <= 0:
                return 0.0 if v[0] == 0 else math.copysign(abs(v[0]) ** v[1], v[0])
            return v[0] ** v[1]
        if name == "abs":
            return abs(v[0])
        if name == "sqrt":
            return math.sqrt(max(0.0, v[0]))
        if name == "log":
            return math.log(v[0]) if v[0] > 0 else -1e30
        if name == "max":
            return max(v)
        if name == "min":
            return min(v)
        if name == "atan":
            return math.atan(v[0])
        if name in self.g:
            g = self.g[name]
            return g(*v) if callable(g) else g
        raise NameError("function %s()" % name)
