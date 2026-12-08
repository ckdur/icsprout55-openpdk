#!/bin/bash
# Regenerate every decrypted Calibre xRC deck from the vendor encrypted files.
#
#   ./regenerate.sh                 # write the decks here (repo working tree)
#   ./regenerate.sh /tmp/out        # write them to /tmp/out
#   ./regenerate.sh --check         # decrypt to a temp dir and verify SHA256SUMS
#
# The encrypted inputs are not part of this repository; they come from the
# vendor PDK drop
#
#   <repo>/../pdk/ICsprout_55LLULP1225_1P6M_5Ic_1T4Mc_RDL1_v1p11/XRC/rulefile
#
# Override with XRC_RULEFILE_DIR=/path/to/XRC/rulefile.
set -euo pipefail

HERE=$(cd -- "$(dirname -- "$0")" && pwd)
REPO=$(cd -- "$HERE/../../.." && pwd)
DECRYPT="$REPO/hacking/calibre_xrc_decrypt.py"
XRC=${XRC_RULEFILE_DIR:-"$REPO/../pdk/ICsprout_55LLULP1225_1P6M_5Ic_1T4Mc_RDL1_v1p11/XRC/rulefile"}

if [ ! -d "$XRC" ]; then
  echo "ERROR: vendor XRC rule directory not found: $XRC" >&2
  echo "Set XRC_RULEFILE_DIR=/path/to/XRC/rulefile" >&2
  exit 1
fi

CORNERS="TYP Cbest Cworst RCbest RCworst"
KINDS="R C"

run_all() {
  local out=$1
  mkdir -p "$out"
  for c in $CORNERS; do
    for k in $KINDS; do
      python3 "$DECRYPT" --verify "$XRC/$c/rules.$k" "$out/${c}_rules.${k}.txt"
    done
  done
}

if [ "${1:-}" = "--check" ]; then
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  run_all "$tmp"
  ( cd "$tmp" && sha256sum -c "$HERE/SHA256SUMS" )
  echo "OK: regenerated decks match SHA256SUMS"
else
  out=${1:-$HERE}
  run_all "$out"
  ( cd "$out" && sha256sum *_rules.R.txt *_rules.C.txt > SHA256SUMS )
  echo "wrote SHA256SUMS in $out"
fi
