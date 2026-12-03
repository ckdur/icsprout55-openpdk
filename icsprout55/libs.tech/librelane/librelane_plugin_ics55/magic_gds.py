#!/usr/bin/env python3
"""Copy a GDS file into the layer numbering of the Magic tech file (ics55.tech).

Usage:
  magic_gds.py <in.gds> <out.gds>

Magic only accepts GDS layer / datatype numbers up to 255. Every shape or text on a layer
above that (the icsprout55 marker layers CHIPBLK 351/12, NODRC 357/12, SUBCKTLVS 313/12,
PSUB 261/12, WELTXT 388/12, ...) is moved to (layer - 256, datatype + 100), which is where
ics55.tech reads it. Everything else is copied unchanged: the stream is rewritten record by
record (no layout database, any size, no dependencies).
"""

import struct
import sys

LAYER, DATATYPE, TEXTTYPE, BOXTYPE = 0x0D, 0x0E, 0x16, 0x2E


def magic_ld(layer, datatype):
    if layer > 255 or datatype > 255:
        return (layer - 256 if layer > 255 else layer, datatype + 100)
    return (layer, datatype)


def _records(f):
    while True:
        head = f.read(4)
        if len(head) < 4:
            return
        size, rtype, dtype = struct.unpack('>HBB', head)
        if size == 0:
            # zero padding after ENDLIB
            yield None, None, head + f.read()
            return
        if size < 4:
            raise ValueError('corrupt GDS record (size %d)' % size)
        yield rtype, dtype, head + f.read(size - 4)


def convert(src, dst):
    """Returns the number of renumbered (layer, datatype) pairs."""
    moved = set()
    with open(src, 'rb') as fi, open(dst, 'wb') as fo:
        layer_rec = None
        for rtype, dtype, rec in _records(fi):
            if rtype == LAYER:
                layer_rec = rec
                continue
            if layer_rec is not None:
                if rtype in (DATATYPE, TEXTTYPE, BOXTYPE):
                    l = struct.unpack('>h', layer_rec[4:6])[0]
                    d = struct.unpack('>h', rec[4:6])[0]
                    nl, nd = magic_ld(l, d)
                    if (nl, nd) != (l, d):
                        moved.add((l, d))
                        layer_rec = layer_rec[:4] + struct.pack('>h', nl)
                        rec = rec[:4] + struct.pack('>h', nd)
                fo.write(layer_rec)
                layer_rec = None
            fo.write(rec)
        if layer_rec is not None:
            fo.write(layer_rec)
    return len(moved)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    n = convert(sys.argv[1], sys.argv[2])
    print('magic_gds: %d layers renumbered -> %s' % (n, sys.argv[2]), file=sys.stderr)


if __name__ == '__main__':
    main()
