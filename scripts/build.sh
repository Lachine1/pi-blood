#!/usr/bin/env bash
# Build from any cwd; a pre-alpha Blood toolchain must not be silently upgraded.
set -euo pipefail
cd "$(dirname "$0")/.."
export BLOOD_JOBS=${BLOOD_JOBS:-2}
if [[ -z ${BLOOD_CC:-} ]] && command -v clang-19 >/dev/null; then export BLOOD_CC=clang-19; fi
mkdir -p out
blood build pi.main -o out/pi-blood "$@"
install -m 0644 pkg/piext/host.mjs out/pi-extension-host.mjs
