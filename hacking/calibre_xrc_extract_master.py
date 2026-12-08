#!/usr/bin/env python3
"""Extract the Calibre SVRF master-key table from a ``calsvrfencrypt`` binary.

The table is 32 records x 256 bytes and is byte-identical in Calibre 2012.2,
2016.3 and 2022.2 (md5 e7597b795c8f4cecd7199e531a13a3d9).  This tool finds it by
its 16-byte signature and verifies the digest, so ``calibre_xrc_master_table.bin``
can be rebuilt from any of those binaries if desired.

Usage::

    python3 calibre_xrc_extract_master.py <path/to/calsvrfencrypt> [out.bin]
"""

from __future__ import annotations

import hashlib
import os
import sys

EXPECTED_MD5 = "e7597b795c8f4cecd7199e531a13a3d9"
TABLE_SIZE = 32 * 256
# first 16 bytes of the table (identical in every known Calibre release)
SIGNATURE = bytes.fromhex("0210010705124027a7338006f401d613")


def extract(binary: str) -> bytes:
    with open(binary, "rb") as fh:
        data = fh.read()
    start = 0
    while True:
        offset = data.find(SIGNATURE, start)
        if offset < 0:
            break
        candidate = data[offset : offset + TABLE_SIZE]
        if len(candidate) == TABLE_SIZE and hashlib.md5(candidate).hexdigest() == EXPECTED_MD5:
            print("%s: table at file offset 0x%x (%d bytes), md5 %s"
                  % (binary, offset, TABLE_SIZE, EXPECTED_MD5))
            return candidate
        start = offset + 1
    raise SystemExit(
        "%s: no 32x256 master table with md5 %s found.\n"
        "If a future Calibre version changed the table, locate it via the\n"
        "Drc_key_manager accessors (REA/Ghidra) and update EXPECTED_MD5."
        % (binary, EXPECTED_MD5)
    )


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        return int(bool(sys.stderr.write(__doc__ or "")))
    binary = argv[1]
    out = argv[2] if len(argv) == 3 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "calibre_xrc_master_table.bin"
    )
    table = extract(binary)
    with open(out, "wb") as fh:
        fh.write(table)
    print("wrote %s" % out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
