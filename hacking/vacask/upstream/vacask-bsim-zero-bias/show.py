"""Print G and C of the drain from VACASK's y.raw (zero_bias.sim)."""
import sys, math
import numpy as np

def read_raw(path):
    raw = open(path, 'rb').read()
    i = raw.index(b'Binary:\n')
    names, nv, npts, cplx, invars = [], 0, 0, False, False
    for line in raw[:i].decode().splitlines():
        if line.startswith('Flags:'):
            cplx = 'complex' in line
        elif line.startswith('No. Variables:'):
            nv = int(line.split(':')[1])
        elif line.startswith('No. Points:'):
            npts = int(line.split(':')[1])
        elif line.startswith('Variables:'):
            invars = True
        elif invars and line.strip():
            names.append(line.split()[1])
    data = np.frombuffer(raw[i + 8:], dtype=np.complex128 if cplx else np.float64,
                         count=nv * npts).reshape(npts, nv)
    return {n: data[:, k] for k, n in enumerate(names)}

r = read_raw(sys.argv[1] if len(sys.argv) > 1 else 'y.raw')
i = r['vd:flow(br)']
f = 1e6
k = 0
print('vg    vd        G = -Re(i(vd)) [S]   C = -Im(i(vd))/(2 pi f) [F]')
for vg in (0.0, 1.2):
    for vd in (-1e-6, 0.0, 1e-6):
        print('%-4g  %-8g  %-20.10e  %.10e' % (vg, vd, -i[k].real, -i[k].imag / (2 * math.pi * f)))
        k += 1
