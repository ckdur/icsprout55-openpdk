"""Bins of x (= v(a), uniform in (0, 1)) in the 10 samples of lhs.sim."""
import numpy as np

def read_op(path, name):
    raw = open(path, 'rb').read()
    i = raw.index(b'Binary:\n')
    names, invars = [], False
    for line in raw[:i].decode().splitlines():
        if line.startswith('Variables:'):
            invars = True
        elif invars and line.strip():
            names.append(line.split()[1])
    return np.frombuffer(raw[i + 8:], dtype=np.float64, count=len(names))[names.index(name)]

n = 10
x = [read_op('s.%d.op.raw' % k, 'a') for k in range(1, n + 1)]
bins = [int(v * n) for v in x]
print('x   :', ' '.join('%.6f' % v for v in x))
print('bins:', ' '.join(str(b) for b in bins))
dup = [b for b in range(n) if bins.count(b) > 1]
miss = [b for b in range(n) if bins.count(b) == 0]
print('used twice: %s, never used: %s' % (dup or '-', miss or '-'))
