#!/usr/bin/env bash
# Offline except for loopback transports. No caller credentials or existing sessions.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
bin="$root/out/pi-blood"
ref=''
build=0
extensions=0
while (( $# )); do
  case $1 in
    --build) build=1; extensions=1; shift ;;
    --extension) extensions=1; shift ;;
    --binary) bin=$(realpath -e -- "${2:?binary}"); shift 2 ;;
    --reference) ref=$(realpath -e -- "${2:?path to Pi v1.12.0}"); shift 2 ;;
    *) printf 'Usage: bash scripts/check.sh [--build] [--binary FILE] [--extension] [--reference PI]\n' >&2; exit 2 ;;
  esac
done
cd "$root"
export PYTHONDONTWRITEBYTECODE=1
unset PYTHONOPTIMIZE
if (( build )); then
  [[ $bin == "$root/out/pi-blood" ]] || { printf 'Do not mix --build and a non-default binary\n' >&2; exit 2; }
  export BLOOD_CC=${BLOOD_CC:-clang-19} BLOOD_JOBS=${BLOOD_JOBS:-2}
  blood --frozen check
  blood lint
  blood test
  blood test --release --engine native
  bash scripts/build.sh --release
fi
[[ -x $bin ]] || { printf 'Build first: bash scripts/build.sh --release\n' >&2; exit 1; }
"$bin" --version
sha256sum "$bin"
compare=()
if [[ -n $ref ]]; then
  compare=(--reference "$ref")
  python3 -B tests/parity.py --reference "$ref"
fi
python3 -B tests/parity.py "$bin"
python3 -B tests/flow.py "$bin" "${compare[@]}"
python3 -B tests/control.py "$bin" "${compare[@]}"
for gate in prompts models adapters transport_lifetime compact compact_abort cancel_drain export_session user_bash term interactive terminal_races session_pty terminal_scroll idle; do
  python3 -B "tests/$gate.py" "$bin"
done
if (( extensions )); then
  node --check "$(dirname "$bin")/pi-extension-host.mjs"
  cmp pkg/piext/host.mjs "$(dirname "$bin")/pi-extension-host.mjs"
  python3 -B tests/extension.py "$bin"
fi
if [[ -n $ref ]]; then
  # Keep the unlike-provider run as a diagnostic. The paired test uses one
  # loopback service and strictly compares every styled and unstyled row.
  python3 -B tests/terminal_compare.py "$bin" "${compare[@]}"
  if [[ -n ${PI_TEST_FD:-} ]] || command -v fd >/dev/null || command -v fdfind >/dev/null; then
    python3 -B tests/render_compare.py "$bin" "${compare[@]}"
    python3 -B tests/startup_compare.py "$bin" "${compare[@]}"
  else
    printf 'SKIP exact TUI comparison: set PI_TEST_FD to fd or fdfind (required by upstream Pi).\n' >&2
  fi
fi
printf 'All selected behavioral checks passed. No live provider calls.\n'
