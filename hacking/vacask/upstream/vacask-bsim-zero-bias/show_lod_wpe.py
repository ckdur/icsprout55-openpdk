"""Ratios of lod_wpe.sim: lod / ref must equal xlod / ref, wpe / ref must equal xwpe / ref."""
import sys
import numpy as np

raw = open(sys.argv[1] if len(sys.argv) > 1 else 'op1.raw', 'rb').read()
i = raw.index(b'Binary:\n')
names, invars = [], False
for line in raw[:i].decode().splitlines():
    if line.startswith('Variables:'):
        invars = True
    elif invars and line.strip():
        names.append(line.split()[1])
d = dict(zip(names, np.frombuffer(raw[i + 8:], dtype=np.float64, count=len(names))))
cur = {k: d['v%s:flow(br)' % k] for k in ('ref', 'lod', 'xlod', 'wpe', 'xwpe')}
rl, xl = cur['lod'] / cur['ref'], cur['xlod'] / cur['ref']
rw, xw = cur['wpe'] / cur['ref'], cur['xwpe'] / cur['ref']
print('lod/ref %.6f  expected %.6f  deviation %+.3e' % (rl, xl, rl / xl - 1))
print('wpe/ref %.6f  expected %.6f  deviation %+.3e' % (rw, xw, rw / xw - 1))
