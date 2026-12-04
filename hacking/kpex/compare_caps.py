#!/usr/bin/env python3
"""
Compare the total capacitance per net of kpex netlist CSVs (2.5D: *_k25d_pex_netlist.csv, FasterCap:
*_FasterCap_Expanded_Netlist.csv) with each other and / or with a SPEF (OpenRCX).

    compare_caps.py A.csv [B.csv | design.spef] [--names a,b] [--min 0.01]

Total of a net = every capacitance it has (to ground and to the other nets). Net names that kpex
made unique (NAME$1, NAME$2 for the pieces of one label) are summed into NAME. Prints one row per
net, the difference of the second column against the first in %, and the median / mean absolute
difference.
"""
import argparse
import re
import statistics
from collections import defaultdict


def base(n):
    return re.sub(r'\$\d+$', '', n)


def read_csv(path):
    tot = defaultdict(float)
    cc = defaultdict(float)
    for line in open(path):
        f = line.strip().split(';')
        if len(f) < 4 or f[0].startswith('Device'):
            continue
        try:
            c = float(f[3])
        except ValueError:
            continue
        a, b = base(f[1]), base(f[2])
        tot[a] += c
        if b != a:
            tot[b] += c
            cc[tuple(sorted((a, b)))] += c
    return tot, cc


def read_spef(path):
    names, tot = {}, {}
    unit = 1.0
    mode = None
    for line in open(path):
        s = line.strip()
        if s.startswith('*C_UNIT'):
            v, u = s.split()[1:3]
            unit = float(v) * {'PF': 1e3, 'FF': 1.0, 'F': 1e15}[u.upper()]
        elif s.startswith('*NAME_MAP'):
            mode = 'map'
        elif s.startswith('*D_NET'):
            f = s.split()
            n = names.get(f[1], f[1])
            tot[n.replace('\\', '')] = float(f[2]) * unit
        elif mode == 'map' and s.startswith('*') and len(s.split()) == 2 and s[1].isdigit():
            k, v = s.split()
            names[k] = v
    return tot, {}


def read(path):
    return read_spef(path) if path.endswith('.spef') else read_csv(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('files', nargs='+')
    ap.add_argument('--names', default=None, help='column names')
    ap.add_argument('--min', type=float, default=0.0, help='skip nets below this total (fF) in the first file')
    ap.add_argument('--skip', default='VSUBS,VDD,VSS,VPW,VNW', help='nets to leave out')
    a = ap.parse_args()
    data = [read(f)[0] for f in a.files]
    names = a.names.split(',') if a.names else [f.split('/')[-1] for f in a.files]
    skip = set(a.skip.split(','))
    nets = sorted(n for n in data[0] if n not in skip and data[0][n] >= a.min)
    print('%-28s' % 'net' + ''.join('%14s' % n[:13] for n in names) + ('%10s' % 'diff %' if len(data) > 1 else ''))
    diffs = []
    for n in nets:
        vals = [d.get(n) for d in data]
        row = '%-28s' % n[:28] + ''.join('%14s' % ('-' if v is None else '%.4f' % v) for v in vals)
        if len(data) > 1 and vals[1] is not None and vals[0]:
            p = 100.0 * (vals[1] - vals[0]) / vals[0]
            diffs.append(p)
            row += '%10.1f' % p
        print(row)
    if diffs:
        print('nets %d, median diff %.1f %%, mean %.1f %%, median |diff| %.1f %%, max |diff| %.1f %%' % (
            len(diffs), statistics.median(diffs), statistics.mean(diffs),
            statistics.median(abs(d) for d in diffs), max(abs(d) for d in diffs)))


if __name__ == '__main__':
    main()
