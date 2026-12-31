"""Check the prebuilt Linux artifact's declared ABI, including non-numeric ELF version tags."""

import os
import re
import subprocess
import sys
from pathlib import Path


def check(root):
    binary = root / 'out/pi-blood'
    docs = (root/'README.md').read_text(encoding='utf-8')
    info = subprocess.check_output(
        ['readelf', '--wide', '--dynamic', '--version-info', binary],
        text=True, env={**os.environ, 'LC_ALL': 'C'},
    )
    versions = set(re.findall(r'Name: (\S+)', info))
    numeric = [tuple(map(int, v[6:].split('.'))) for v in versions if re.fullmatch(r'GLIBC_\d+(?:\.\d+)+', v)]
    minimum = max(numeric)
    if 'GLIBC_ABI_DT_RELR' in versions or '(RELR)' in info:
        # Stock glibc introduced the DT_RELR loader contract in release 2.36.
        minimum = max(minimum, (2, 36))
        assert 'GLIBC_ABI_DT_RELR' in docs, 'missing glibc loader ABI from README'
    documented = re.search(r'glibc (\d+(?:\.\d+)+)', docs)
    assert documented and tuple(map(int, documented[1].split('.'))) >= minimum, minimum
    for name in re.findall(r'Shared library: \[(libcurl[^\]]+)\]', info):
        assert name in docs, name
    for v in versions:
        if v.startswith('CURL_'):
            assert v in docs, v
    print('Runtime ABI: documented glibc floor and libcurl versions match the packaged ELF requirements.')


if __name__ == '__main__':
    check(Path(sys.argv[1]).resolve(strict=True))
