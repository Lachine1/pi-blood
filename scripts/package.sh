#!/usr/bin/env bash
# Package only explicitly allowed project files, never a working directory or a user session.
set -euo pipefail
unset PYTHONOPTIMIZE
umask 022
root=$(cd "$(dirname "$0")/.." && pwd)
output=$(realpath -m -- "${1:?Usage: bash scripts/package.sh /path/to/new-archive.tar.gz [frozen SHA256SUMS]}")
if [[ -e $output || -L $output ]]; then printf 'Use a new archive name: %s\n' "$output" >&2; exit 1; fi
review=''
if [[ -n ${2:-} ]]; then review=$(realpath -e -- "$2"); fi
: "${TMPDIR:?Set TMPDIR to a private scratch directory}"
base=$(mktemp -d "$TMPDIR/pib-package.XXXXXXXX")
base=$(realpath -e -- "$base")
mkdir -p "$base/pi-blood"
cd "$root"
[[ -x out/pi-blood ]]
if [[ -n $review ]]; then sha256sum --check --quiet "$review"; fi
cmp pkg/piext/host.mjs out/pi-extension-host.mjs
python3 -B scripts/port_map.py
files=(LICENSE NOTICE.md README.md UPSTREAM PLAN.md PORT-MAP.csv READ-CASE.json
       workspace.blood package.lock .gitignore docs/{CONTRACT,COVERAGE}.md
       examples/read-note/note.txt out/{pi-blood,pi-extension-host.mjs}
       scripts/{build,check,lane,package}.sh scripts/{freeze_catalog,port_map}.py
       pkg/*/*.blood pkg/piai/curl_host.c pkg/piext/host.mjs tests/*.py tests/oracle/*.ts)
for f in "${files[@]}"; do
  [[ -f $f && ! -L $f ]] || { printf 'Missing or linked member: %s\n' "$f" >&2; exit 2; }
  mode=0644
  if [[ $f == out/pi-blood || $f == scripts/*.sh ]]; then mode=0755; fi
  install -Dm "$mode" -- "$f" "$base/pi-blood/$f"
done
cd "$base/pi-blood"
if [[ -n $review ]]; then sha256sum --check --quiet "$review"; fi
printf '%s\n' "${files[@]}" | LC_ALL=C sort | xargs -d '\n' sha256sum -- | tee SHA256SUMS | wc -l
sha256sum --check --quiet SHA256SUMS
# Fixed archive metadata preserves reproducibility for identical build inputs.
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 --format=gnu -C "$base" -czf "$base/candidate.tar.gz" pi-blood
mkdir "$base/extracted"
tar -C "$base/extracted" -xzf "$base/candidate.tar.gz"
cd "$base/extracted/pi-blood"
sha256sum --check --quiet SHA256SUMS
diff -qr "$base/pi-blood" .
python3 -B tests/release_abi.py .
./out/pi-blood --version
sample=$(cd examples/read-note && env -i HOME="$base" PATH="$base/no-executables" TMPDIR="$base" ../../out/pi-blood --model portfixture/offline --tools read --no-mcp --no-approve --no-session -p 'Read note.txt and quote its contents.')
[[ $sample == 'The brass key hangs beside the blue door.' ]]
printf 'Extracted executable: %s\n' "$sample"
cp -n -- "$base/candidate.tar.gz" "$output"
cmp -- "$base/candidate.tar.gz" "$output"
sha256sum "$output" SHA256SUMS out/pi-blood
printf 'Clean extraction: %s\n' "$PWD"
