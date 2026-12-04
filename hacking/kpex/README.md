# kpex (KLayout-PEX) for ICS55

[kpex](https://github.com/iic-jku/klayout-pex) extracts parasitic capacitances (and resistances) from a
KLayout LVS database: a 2.5D analytical engine (`--2.5D`), FasterCap (`--fastercap`) and MAGIC.
The ICS55 technology is in `icsprout55/libs.tech/kpex` (see its README).

## Why a venv

The tools container `asic-all:dev` ships klayout-pex 0.6.10. The `kpex` command of the current image
works (the `No module named klayout_pex_protobuf.kpex` error came from an earlier image whose
wheel lacked the generated protobuf modules). 0.6.10 has no technology catalog and no `--corner`,
so the ICS55 technology needs 0.11.x, installed in a venv on the host that runs inside the container
(the venv uses the container's Python 3.12 and its `klayout` module, `--system-site-packages`).
The container sets `PYTHONPATH` to its own site-packages; the scripts unset it, otherwise the old
0.6.10 is imported.

## Install

    bash hacking/kpex/install.sh            # venv in /opt/ext/kpex-venv (KPEX_VENV=..., KPEX_VERSION=0.11.1)

The image tag stays untouched; nothing is pushed.

## Run

    hacking/kpex/kpex.sh --version
    # bundled PDK test (sky130A pattern from the kpex sources)
    hacking/kpex/kpex.sh --pdk sky130A --gds sidewall_20um_length_distance_200nm_li1.gds.gz \
        --2.5D --fastercap --out-dir out --tool-version-checks warn
    # ICS55
    hacking/kpex/kpex.sh --pdk ics55 --gds <gds> --cell INVX1_9TSVT --2.5D --fastercap \
        --out-dir out --tool-version-checks warn [--corner rcworst] [--schematic cell.cdl]

`kpex.sh` runs `icsprout55/libs.tech/kpex/kpex_ics55.py` (registers `--pdk ics55`, otherwise the plain
kpex CLI) in the container with `--memory 30g` (`KPEX_MEMORY`). It mounts the repository, the venv,
the current directory, `$HOME` and `/opt/ext`. `--tool-version-checks warn`: kpex 0.11 wants KLayout
>= 0.30.13, the container has 0.30.12 (worked in every test here).
`--k-void 3.6` is added for `--pdk ics55` unless given (background permittivity x 0.9, see the tech README).

Outputs (in `--out-dir`): `*_k25d_pex_netlist.{csv,spice}` (2.5D), `*_FasterCap_Expanded_Netlist.csv`
/ `.spice` (FasterCap), the LVS database and log.

## Files

- `install.sh`, `kpex.sh` — install / run (above).
- `gen_kpex_tech.py` — generates the ICS55 technology from the ITF corners. `--solve` (with
  `FASTERCAP=<host FasterCap binary>`, e.g. `/opt/ext/claude-scratch/FasterCap`) runs the FasterCap 2D
  solutions for the 2.5D coefficients that are missing from `solutions/<corner>.csv`
  (`KPEX_SOLUTIONS=` for another directory, ~15 min per corner with `-j 1`).
- `compare_caps.py` — total capacitance per net of kpex CSVs against each other or a SPEF.
- `def2gds.py` — routing-only GDS of a LibreLane DEF with net labels (for routing-only comparisons
  with OpenRCX).
