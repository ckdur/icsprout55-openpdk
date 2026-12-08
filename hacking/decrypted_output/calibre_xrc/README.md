# Decrypted Calibre xRC rule decks (ICsprout55)

Plaintext of the vendor Calibre xRC decks `rules.C` (capacitance) and `rules.R`
(resistance) for the five extraction corners.  The encrypted originals are part
of the vendor PDK drop, **not** of this repository:

```
<repo>/../pdk/ICsprout_55LLULP1225_1P6M_5Ic_1T4Mc_RDL1_v1p11/XRC/rulefile/<corner>/
```

generated 2024-07-30 by `xCalibrate v2020.2_14.12`.

## Files

`regenerate.sh` creates the ten plaintext decks in this directory:

* `<corner>_rules.C.txt` — decrypted capacitance deck (~12 MB each)
* `<corner>_rules.R.txt` — decrypted resistance deck (~213 KB each)

Committed here are the tooling and its manifest:

* `SHA256SUMS` — hashes of the ten generated files
* `regenerate.sh` — regenerates all ten from the encrypted inputs

`<corner>` is `TYP`, `Cbest`, `Cworst`, `RCbest`, `RCworst`.

**The decrypted decks and the master table are not committed** to this public
repository: they are third-party licensed content.  Run `regenerate.sh` to
create them locally; `calibre_xrc_extract_master.py` recreates the table from a
licensed `calsvrfencrypt`.

## Reproduce

```bash
# from the repo root; writes the ten .txt files and SHA256SUMS here
hacking/decrypted_output/calibre_xrc/regenerate.sh

# point at a different vendor drop
XRC_RULEFILE_DIR=/path/to/XRC/rulefile \
  hacking/decrypted_output/calibre_xrc/regenerate.sh

# regenerate into a temp dir and verify the committed SHA256SUMS
hacking/decrypted_output/calibre_xrc/regenerate.sh --check

# one file
python3 hacking/calibre_xrc_decrypt.py --verify rules.R rules.R.txt
```

Requires Python 3 and `cryptography` (present in the `asic-all` container).
`--verify` checks every line's 25-character MD5 prefix; all ten decks decrypt
with **0 errors and 0 bad MACs**.

## Format

`#DECRYPT <token>` … `#ENDCRYPT`; one token per file, reused by every block.

```
token = V i1 i2 '~' B45 H25 F
          V    version char: '%' = v4 (Calibre 2012.2)
                            '&' = v5 (2020.2, these decks)
                            "'" = v6 (2022.2)
          i1   master-table index, stored as chr(0x21 + i1)
          i2   master-table index, stored as chr(0x21 + i2)
          ~    literal separator
          B45  base64(32 cosmetic random bytes)
          H25  base64(MD5(token[0:49]))        (integrity only)
          F    '!' or '&' (transparency flag)

key         = MD5(master[i1]) || MD5(master[i2])          # AES-256
body line   = base64(MD5(cipherfield)) + cipherfield
cipherfield = base64(AES-256-CBC(key, IV=0, PKCS#7(4 random bytes + line)))
```

The custom base64 alphabet is `chr(0x21 + v)`, v = 0..63; instead of `=` the
encoder appends `chr(0x21 + remainder)`.  Decrypt a body line by stripping the
first 25 characters, decoding the rest, decrypting AES-256-CBC with a zero IV,
removing PKCS#7 padding and dropping the first four bytes.

The master table is 32 × 256 bytes embedded in `calsvrfencrypt`; it is
**byte-identical in Calibre 2012.2, 2016.3 and 2022.2**
(md5 `e7597b795c8f4cecd7199e531a13a3d9`), so the same key material opens v4, v5
and v6 files.  It is not redistributed here; extract it from a licensed binary
into `hacking/calibre_xrc_master_table.bin` with:

```bash
python3 hacking/calibre_xrc_extract_master.py \
  /path/to/pkgs/icv/pvt/calsvrfencrypt hacking/calibre_xrc_master_table.bin
```

## Provenance

Recovered by static analysis (REA/Ghidra) of the locally copied Calibre 2022.2
`calsvrfencrypt` (sha256 `0e64de5d47c90194142013bca32c8319e82a49cdc40dee5c3915621b561e0adc`),
then validated against known-plaintext files generated with the Calibre 2012.2
encryptor:

| function | role |
|---|---|
| `FUN_00410000` | key derivation: `MD5(master[i1]) ‖ MD5(master[i2])` |
| `FUN_00410180` | token builder (version/index bytes, key wrap, MD5 trailer) |
| `FUN_0040d250` | custom base64 encoder |
| `FUN_0040d9e0` / `FUN_0040dff0` / `FUN_0040db70` | cipher setup / AES-CBC / block |
| `FUN_00410720` | per-line encrypt + MD5 prefix |

The version byte is the only format difference between v4/v5/v6; a Calibre old
enough to lack the version emits `Unsupported encryption version, please use a
more recent version of Calibre`.
