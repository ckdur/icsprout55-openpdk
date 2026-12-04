#!/usr/bin/env python3
"""Compare the markers of a KLayout report (deep or flat) with a Calibre ASCII result database,
per rule and marker, in top cell coordinates.

  flat_markers.py LAYOUT.gds KL.lyrdb CAL.db [--top CELL] [--rules RE] [--tol DBU] [--show N] [--merge-edges]

A deep mode report holds a marker once, in the cell it was found in (cell coordinates); it is
expanded here to every placement of that cell under the top cell. Each marker is reduced to its
bounding box (nm); two markers pair when their boxes coincide within --tol. Prints per rule
Calibre / KLayout counts and the unpaired markers. Needs the klayout python module.
"""
import argparse
import collections
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import calibre_run as C  # noqa: E402


def kl_markers(gds, lyrdb, top, rules):
    import klayout.db as db
    import klayout.rdb as rdb
    ly = db.Layout()
    ly.read(gds)
    tc = ly.cell(top) if top else ly.top_cell()
    # all placements of each cell under the top cell (as transformations, in dbu)
    trans = collections.defaultdict(list)
    trans[tc.name].append(db.ICplxTrans())
    it = tc.begin_instances_rec()
    while not it.at_end():
        c = ly.cell(it.inst_cell().cell_index())
        trans[c.name].append(it.trans() * it.inst_trans())  # placement of the cell in the top cell
        it.next()
    rep = rdb.ReportDatabase('')
    rep.load(lyrdb)
    out = collections.defaultdict(list)
    dbu = ly.dbu
    for item in rep.each_item():
        cat = rep.category_by_id(item.category_id()).name()
        if rules and not re.search(rules, cat):
            continue
        cell = rep.cell_by_id(item.cell_id()).name()
        cn = cell.split(':')[0]
        for v in item.each_value():
            bb = None
            for kind in ('polygon', 'edge_pair', 'edge', 'box', 'path'):
                if getattr(v, 'is_' + kind)():
                    bb = getattr(v, kind)().bbox()
                    break
            if bb is None:
                continue
            ib = db.Box(round(bb.left / dbu), round(bb.bottom / dbu), round(bb.right / dbu), round(bb.top / dbu))
            for t in trans.get(cn, [db.ICplxTrans()]):
                b = ib.transformed(t)
                out[cat].append((b.left, b.bottom, b.right, b.top))
            break
    return out


def cal_markers(path, rules):
    _, cal = C.parse_ascii_db(path)
    out = collections.defaultdict(list)
    for rule, geos in cal.items():
        if rules and not re.search(rules, rule):
            continue
        for g in geos:
            pts = g[1] if g[0] == 'p' else [p for e in g[1] for p in ((e[0], e[1]), (e[2], e[3]))]
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            out[rule].append((min(xs), min(ys), max(xs), max(ys)))
    return out


def merge_edges(boxes):
    """joins collinear edge markers (degenerate boxes) that touch or overlap: deep mode splits an
    edge where it crosses a cell boundary, Calibre writes it in one piece"""
    out = [b for b in boxes if b[0] != b[2] and b[1] != b[3]]
    for axis in (0, 1):
        groups = collections.defaultdict(list)
        for b in boxes:
            if b[0] == b[2] and b[1] == b[3]:
                if axis == 0:
                    out.append(b)
                continue
            if axis == 0 and b[1] == b[3] and b[0] != b[2]:
                groups[b[1]].append((b[0], b[2]))
            elif axis == 1 and b[0] == b[2]:
                groups[b[0]].append((b[1], b[3]))
        for k, iv in groups.items():
            iv.sort()
            cur = list(iv[0])
            for lo, hi in iv[1:] + [(None, None)]:
                if lo is not None and lo <= cur[1]:
                    cur[1] = max(cur[1], hi)
                    continue
                out.append((cur[0], k, cur[1], k) if axis == 0 else (k, cur[0], k, cur[1]))
                if lo is not None:
                    cur = [lo, hi]
    return out


def pair(a, b, tol):
    """markers of a without a partner in b (multiset, boxes equal within tol)"""
    cb = collections.Counter(b)
    left = []
    for x in a:
        if cb[x] > 0:
            cb[x] -= 1
        else:
            left.append(x)
    if not left or tol <= 0:
        return left
    g = max(tol, 1) * 4
    grid = collections.defaultdict(list)
    for y, n in cb.items():
        for _ in range(n):
            grid[(y[0] // g, y[1] // g)].append(y)
    out = []
    for x in left:
        found = False
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                lst = grid.get((x[0] // g + dx, x[1] // g + dy), [])
                for i, y in enumerate(lst):
                    if all(abs(x[k] - y[k]) <= tol for k in range(4)):
                        del lst[i]
                        found = True
                        break
                if found:
                    break
            if found:
                break
        if not found:
            out.append(x)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('gds')
    ap.add_argument('lyrdb')
    ap.add_argument('caldb')
    ap.add_argument('--top')
    ap.add_argument('--rules')
    ap.add_argument('--tol', type=int, default=2)
    ap.add_argument('--show', type=int, default=5)
    ap.add_argument('--merge-edges', action='store_true',
                    help='join collinear touching edge markers in both reports first')
    a = ap.parse_args()
    kl = kl_markers(a.gds, a.lyrdb, a.top, a.rules)
    cal = cal_markers(a.caldb, a.rules)
    bad = 0
    for r in sorted(set(kl) | set(cal)):
        k, c = kl.get(r, []), cal.get(r, [])
        if a.merge_edges:
            k, c = merge_edges(k), merge_edges(c)
        if not k and not c:
            continue
        ko = pair(k, c, a.tol)
        co = pair(c, k, a.tol)
        print('%-24s cal=%6d kl=%6d  cal_only=%5d kl_only=%5d %s' % (r, len(c), len(k), len(co), len(ko),
                                                                   'OK' if not ko and not co else 'DIFF'))
        bad += bool(ko or co)
        for x in co[:a.show]:
            print('    cal only', x)
        for x in ko[:a.show]:
            print('    kl  only', x)
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
