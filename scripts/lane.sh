#!/usr/bin/env bash
# Build one independent library against the shared wire contracts, not siblings in progress.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
name=${1:?lane name}; shift
[[ $name =~ ^pi[a-z]+$ && -f $root/pkg/$name/package.blood ]] || exit 2
: "${TMPDIR:?set TMPDIR to a private scratch directory}"
stage=$(mktemp -d "$TMPDIR/pi-lane-$name.XXXXXXXX")
mkdir -p "$stage/pkg"
cp "$root/workspace.blood" "$stage/"
cp -a "$root/pkg/piwire" "$stage/pkg/"
if [[ $name != piwire ]]; then cp -a "$root/pkg/$name" "$stage/pkg/"; fi
case $name in
  pianthropic|piresponses) cp -a "$root/pkg/piai" "$stage/pkg/" ;;
  pi) printf 'Use scripts/build.sh for the full application.\n' >&2; exit 2 ;;
esac
cd "$stage"
export BLOOD_CC=${BLOOD_CC:-clang-19} BLOOD_JOBS=1
# Serialize compiler work on memory-constrained machines. No global settings changed.
exec 8>"$TMPDIR/pi-blood-lane.lock"
flock -w 120 8
if (( $# )); then blood "$@"; else blood test "pkg/$name/" && blood check && blood lint; fi
