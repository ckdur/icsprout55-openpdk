#!/usr/bin/env python3
"""Compare the ERC of the KLayout LVS deck with Calibre's, check by check, on the cells of a layout.

  . 616cad; run_erc_compare.py calibre DIR GDS CDL TOP[,TOP..] [NAME=VALUE ...]   (host)
  run_erc_compare.py klayout DIR GDS CDL TOP[,TOP..] [NAME=VALUE ...]            (asic-all container)
  run_erc_compare.py compare DIR TOP[,TOP..]                                    (container)

TOP may be @cases.json (every case of mk_erc_test.py). NAME=VALUE are #DEFINE switches for both
tools (e.g. GATE_FLOATING_CHECK=TRUE). Per cell and check: the result count (rule checks: results,
ERC PATHCHK statements: nets) of both tools and the XOR area of their merged result polygons.
Writes DIR/compare.json; exit 1 if a cell / check differs.
"""
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
LVS = os.path.join(REPO, 'icsprout55', 'libs.tech', 'klayout', 'tech', 'ics55.lvs')
sys.path.insert(0, os.path.join(HERE, '..', '..'))


def tops(arg):
    res = []
    for a in arg.split(','):
        res += [c['name'] for c in json.load(open(a[1:]))] if a.startswith('@') else [a]
    return res


def run_calibre(d, gds, cdl, top, defs):
    w = os.path.join(d, 'cal', top)
    cmd = [sys.executable, os.path.join(HERE, 'run_calibre_erc.py'), gds, top, cdl, w] + defs
    subprocess.run(cmd, capture_output=True, text=True)
    return top


def run_klayout(d, gds, cdl, top, defs):
    w = os.path.join(d, 'kl')
    os.makedirs(w, exist_ok=True)
    cmd = ['klayout', '-b', '-r', os.environ.get('ERC_LVS_DECK', LVS), '-rd', 'input=' + gds, '-rd', 'topcell=' + top,
           '-rd', 'report=%s/%s.lvsdb' % (w, top), '-rd', 'no_compare=1',
           '-rd', 'erc_report=%s/%s.erc.lyrdb' % (w, top), '-rd', 'erc_summary=%s/%s.erc.txt' % (w, top)]
    for x in defs:
        cmd += ['-rd', x]
    with open('%s/%s.log' % (w, top), 'w') as f:
        subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT)
    return top


def parse_db(path):
    """Calibre ASCII results database with the cell of each result: {check: [(cell, kind, pts)]}.
    Results of a hierarchical run are in the space of the cell named by the CN line."""
    lines = open(path, encoding='latin-1').read().split('\n')
    res = {}
    i = 1
    while i < len(lines):
        name = lines[i].strip()
        i += 1
        if not name or i >= len(lines):
            continue
        cnts = lines[i].split()
        i += 1 + (int(cnts[2]) if len(cnts) > 2 else 0)
        items = res.setdefault(name, [])
        cell = None   # a CN line holds for the following results of the check
        for _ in range(int(cnts[0])):
            while i < len(lines) and not re.match(r'^[pe] \d+ \d+', lines[i]):
                i += 1
            if i >= len(lines):
                break
            kind, _o, cnt = lines[i].split()[:3]
            i += 1
            while i < len(lines) and lines[i].startswith('CN'):
                w = lines[i].split()
                cell = w[1] if len(w) > 2 and w[2] == 'c' else None
                i += 1
            pts = []
            for _ in range(int(cnt)):
                v = [int(x) for x in lines[i].split()]
                i += 1
                pts.append(tuple(v[:2]) if kind == 'p' else tuple(v))
            items.append((cell, kind, pts))
    return res


_placements = {}


def placements(d, top, cell):
    """Transformations of every placement of cell in top (for results in cell space)."""
    import klayout.db as db
    key = (d, top, cell)
    if key not in _placements:
        ly = db.Layout()
        ly.read(open(os.path.join(d, 'gds.txt')).read().strip())
        t = ly.cell(top)
        c = ly.cell(cell)
        tl = []
        if c is not None and t is not None:
            it = t.begin_instances_rec()
            it.targets = [c.cell_index()]
            while not it.at_end():
                tl.append(it.trans() * it.inst_trans())
                it.next()
        _placements[key] = tl
    return _placements[key]


def expand(d, top, items):
    """Polygons of the results in top space, a result in cell space once per placement."""
    import klayout.db as db
    out = []
    for cell, kind, pts in items:
        if kind != 'p':
            continue
        p = db.Polygon([db.Point(x, y) for x, y in pts])
        if cell is None or cell == top:
            out.append(p)
        else:
            out += [p.transformed(t) for t in placements(d, top, cell)]
    return out


def cal_results(d, top):
    w = os.path.join(d, 'cal', top)
    res = {}
    if not os.path.exists(os.path.join(w, 'erc.results')):
        return None
    for k, v in parse_db(os.path.join(w, 'erc.results')).items():
        # a result in cell space counts once per placement (KLayout checks flat)
        n = sum(1 if c in (None, top) else len(placements(d, top, c)) for c, _k, _p in v)
        res[k] = (n, expand(d, top, v))
    # executed checks (NOT EXECUTED ones are absent from the database or listed as such)
    summ = open(os.path.join(w, 'erc.summary'), encoding='latin-1').read()
    for m in re.finditer(r'RULECHECK (\S+) \.+ NOT EXECUTED', summ):
        res.pop(m.group(1), None)
    pc = os.path.join(w, 'svdb', '%s.pathchk.erc' % top)
    rep = os.path.join(w, 'svdb', '%s.pathchk.rep' % top)
    if os.path.exists(pc):
        nets = {}
        cur = None
        for line in open(rep, encoding='latin-1'):
            m = re.match(r'\s+PATHCHK (.*):\s*$', line)
            if m:
                cur = norm(m.group(1))
                nets[cur] = 0
                continue
            m = re.match(r'\s+cell (\S+)( \(\S+\))?:(.*)$', line)
            if cur and m:
                k = len(m.group(3).split())
                nets[cur] += k if m.group(1) == top else k * len(placements(d, top, m.group(1)))
        for k, v in parse_db(pc).items():
            k2 = norm(k.replace('ERC PATHCHK ', ''))
            res['ERC PATHCHK ' + k2] = (nets.get(k2, 0), expand(d, top, v))
    return res


def norm(cond):
    return ' '.join(cond.replace('! ', '!').split())


def kl_results(d, top, dbu=0.001):
    import klayout.rdb as rdb
    import klayout.db as db
    f = os.path.join(d, 'kl', '%s.erc.lyrdb' % top)
    if not os.path.exists(f):
        return None
    r = rdb.ReportDatabase('')
    r.load(f)
    res = {}
    for cat in r.each_category():
        polys = []
        n = 0
        for it in r.each_item_per_category(cat.rdb_id()):
            n += 1
            for v in it.each_value():
                if v.is_polygon():
                    polys.append(v.polygon().to_itype(dbu))
                elif v.is_edge_pair():
                    polys.append(v.edge_pair().to_itype(dbu).polygon(0))
        name = cat.name()
        if name.startswith('ERC PATHCHK '):
            name = 'ERC PATHCHK ' + norm(name[len('ERC PATHCHK '):])
        res[name] = (n, polys)
    return res


def compare(d, tl):
    import klayout.db as db

    def reg(polys, cal):
        r = db.Region()
        for p in polys:
            r.insert(p)
        return r.merged()
    out = {}
    bad = 0
    for top in tl:
        c = cal_results(d, top)
        k = kl_results(d, top)
        if c is None or k is None:
            print('%-22s missing %s' % (top, 'calibre' if c is None else 'klayout'))
            bad += 1
            continue
        rows = {}
        for chk in sorted(set(c) | set(k)):
            cn, cp = c.get(chk, (None, []))
            kn, kp = k.get(chk, (None, []))
            rc, rk = reg(cp, True), reg(kp, False)
            xa = (rc ^ rk).area() / 1e6
            ok = cn == kn and xa < 1e-6
            if not ok and xa < 1e-6 and cn is not None and kn is not None and \
                    not chk.startswith('ERC PATHCHK') and rc.count() == rk.count():
                # hierarchical Calibre: a result polygon is cut where it crosses cell boundaries
                # (one result per piece); same geometry and same merged polygons count as equal
                ok = True
            rows[chk] = {'calibre': cn, 'klayout': kn, 'xor_um2': round(xa, 6), 'ok': ok,
                         'merged': [rc.count(), rk.count()]}
            if not ok:
                bad += 1
        out[top] = rows
        fired = ['%s=%s' % (k2, v['calibre']) for k2, v in rows.items() if v['calibre']]
        diff = ['%s cal=%s kl=%s xor=%g' % (k2, v['calibre'], v['klayout'], v['xor_um2']) for k2, v in rows.items()
                if not v['ok']]
        print('%-22s %-5s %s' % (top, 'ok' if not diff else 'DIFF', '; '.join(diff) if diff else ' '.join(fired)))
    json.dump(out, open(os.path.join(d, 'compare.json'), 'w'), indent=1, sort_keys=True)
    print('%d cells, %d differing checks' % (len(tl), bad))
    return bad


def main():
    mode, d = sys.argv[1], os.path.abspath(sys.argv[2])
    if mode == 'compare':
        sys.exit(1 if compare(d, tops(sys.argv[3])) else 0)
    gds, cdl = os.path.abspath(sys.argv[3]), os.path.abspath(sys.argv[4])
    tl = tops(sys.argv[5])
    defs = sys.argv[6:]
    fn = run_calibre if mode == 'calibre' else run_klayout
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, 'gds.txt'), 'w').write(gds + '\n')
    with ThreadPoolExecutor(int(os.environ.get('ERC_JOBS', '4'))) as ex:
        for t in ex.map(lambda t: fn(d, gds, cdl, t, defs), tl):
            print(mode, t, flush=True)


if __name__ == '__main__':
    main()
