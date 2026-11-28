#!/usr/bin/env python3
"""Marker by marker comparison of two KLayout report databases (.lyrdb).

Usage: lyrdb_diff.py a.lyrdb b.lyrdb [--show N]

Every item is compared as (category, cell, its values); the values of an item are compared as a
sorted list of their text (the polygon / edge / edge pair coordinates exactly as written). The
item order in the files does not matter. Exit code 1 when the two differ.
"""
import collections
import sys
import xml.etree.ElementTree as ET


def items(path):
    root = ET.parse(path).getroot()
    c = collections.Counter()
    for it in root.iter('item'):
        cat = (it.findtext('category') or '').strip().strip("'")
        cell = (it.findtext('cell') or '').strip()
        vals = it.find('values')
        vs = tuple(sorted((v.text or '').strip() for v in vals.iter('value'))) if vals is not None else ()
        c[(cat, cell, vs)] += 1
    return c


def main():
    a, b = sys.argv[1], sys.argv[2]
    show = int(sys.argv[sys.argv.index('--show') + 1]) if '--show' in sys.argv else 5
    ia, ib = items(a), items(b)
    only_a, only_b = ia - ib, ib - ia
    per = collections.defaultdict(lambda: [0, 0, 0])
    for (cat, _, _), n in ia.items():
        per[cat][0] += n
    for (cat, _, _), n in ib.items():
        per[cat][1] += n
    for (cat, _, _), n in list(only_a.items()) + list(only_b.items()):
        per[cat][2] += n
    print('%s: %d markers, %s: %d markers, %d rules with markers' %
          (a, sum(ia.values()), b, sum(ib.values()), len(per)))
    bad = sorted(k for k, v in per.items() if v[2])
    for k in bad:
        print('  DIFF %-30s %6d %6d' % (k, per[k][0], per[k][1]))
    for tag, d in (('only in a', only_a), ('only in b', only_b)):
        for (cat, cell, vs), n in list(d.items())[:show]:
            print('  %s: %s %s x%d %s' % (tag, cat, cell, n, vs[:2]))
    print('IDENTICAL' if not bad else 'DIFFERENT (%d rules)' % len(bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
