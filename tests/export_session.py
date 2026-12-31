"""Exercise export through the public RPC boundary and decode the Pi-compatible session envelope."""

import base64
import json
from pathlib import Path
import re
import sys
import tempfile

from control import Rpc
from flow import env, FLAGS


def exercise(binary):
    with tempfile.TemporaryDirectory(prefix='pib-export-') as scratch:
        root = Path(scratch)
        target = root/'review.html'
        fixture = root/'turns.json'
        text = 'Café <script>not_markup()</script> & 風'
        fixture.write_text(json.dumps([{'text':text}]))
        with Rpc([binary,*FLAGS,'--fixture',str(fixture),'--no-session'],root,env(root)) as rpc:
            rpc.command('prompt', message='Review these notes')
            rpc.wait('agent_settled')
            entries = rpc.command('get_entries')
            path = rpc.command('export_html', outputPath=str(target))['path']
            assert Path(path) == target
            doc = target.read_text(encoding='utf-8')
            assert '<script>not_markup()' not in doc and '&lt;script&gt;' in doc
            tag = re.search(r'<script id="session-data" type="application/json">([^<]+)</script>',doc)
            assert tag and len(re.findall(r'<script\b', doc)) == 1
            meta = json.loads(base64.b64decode(tag[1],validate=True))
            assert meta['entries'] == entries['entries'] and meta['leafId']==entries['leafId']
            assert meta['header']['version']==3
            assert meta['entries'][-1]['message']['content'][0]['text']==text
            assert not target.stat().st_mode & 0o077
            rpc.command('export_html', outputPath=str(target), success=False)
            assert target.read_text(encoding='utf-8') == doc
        print('Export: inert standalone transcript; Pi JSON payload round-trip, restricted permissions, no overwrite OK.')


if __name__=='__main__':
    exercise(Path(sys.argv[1]).resolve(strict=True))
