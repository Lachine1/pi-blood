"""Drive the extracted CLI over a PTY; check model requests and durable history, not echoes."""

import json
import sys
import tempfile
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from flow import FLAGS
from terminal_compare import Terminal


def messages(root):
    log, = (root / 'sessions').glob('*.jsonl')
    records = (json.loads(line) for line in log.read_bytes().splitlines())
    return [e['message'] for e in records if e['type'] == 'message']


@contextmanager
def paused_reply():
    """Hold the first model response until the PTY has processed the input."""
    requests = []
    errors = []
    release = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                assert self.path == '/v1/chat/completions'
                request = json.loads(self.rfile.read(int(self.headers['content-length'])))
                requests.append(request)
                turn = len(requests)
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.end_headers()

                def emit(text, stop=None):
                    event = {'choices': [{'index': 0, 'delta': {'content': text}, 'finish_reason': stop}]}
                    self.wfile.write(('data: ' + json.dumps(event) + '\n\n').encode())
                    self.wfile.flush()

                if turn == 1:
                    emit('OPEN-TURN ')
                    assert release.wait(12), 'fixture timed out waiting for UI'
                emit(f'TURN-{turn}-DONE', 'stop')
                self.wfile.write(b'data: [DONE]\n\n')
            except (BrokenPipeError, ConnectionResetError):
                # Escape closes the held stream before it has emitted finish_reason.
                self.close_connection = True
            except (AssertionError, OSError, TypeError, ValueError, RecursionError) as error:
                errors.append(repr(error))
                self.close_connection = True

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}/v1', requests, release
        finally:
            release.set()
            server.shutdown()
            thread.join(3)
    assert not errors, errors


def streaming(binary, root, case, mode):
    with paused_reply() as (url, requests, release):
        args = [binary, *FLAGS, '--session-dir', root/'sessions', '--tui-mode', mode,
                '--base-url', url, '--model', 'openai/gpt-4o-mini', '--retries', '0']
        terminal = Terminal(root, root, args)
        terminal.env.update(OPENAI_BASE_URL=url, OPENAI_API_KEY='loopback-terminal-test')
        with terminal as tty:
            tty.until(lambda _, text: 'gpt-4o-mini' in text, 'model selected')
            tty.send(b'start\r')
            tty.until(lambda _, text: 'OPEN-TURN' in text, 'first reply streaming')
            if case == 'busy':
                tty.send(b'!!printf LOCAL-ONLY > marker\r!!printf LOCAL-ALT > marker\x1b[13;3u')
                tty.until(lambda _, text: text.count('Busy:') >= 2,
                          'both local commands refused while still streaming')
                release.set()
                tty.until(lambda _, text: 'TURN-1-DONE' in text and 'Working' not in text, 'model idle')
                assert not (root/'marker').exists(), 'busy shell command ran'
                assert 'LOCAL-' not in str(requests), '!! was sent to the model as steering or follow-up'
                assert 'LOCAL-' not in str(messages(root)), 'rejected !! persisted as user input'
                assert len(requests) == 1, len(requests)
            else:
                # No queue repaint between the Enter and CSI-u Escape.
                tty.send(b'later\r\x1b[27u')
                frame = tty.until(lambda _, text: 'aborted' in text.lower() and 'Steering:' not in text,
                                  'agent stopped', timeout=3)
                assert 'later' in '\n'.join(frame['rows']), 'same-read Escape dropped the new draft'
                release.set()
                tty.send(b'\r')
                tty.until(lambda _, text: 'TURN-2-DONE' in text, 'restored draft submitted')
                assert len(requests) == 2, len(requests)
                user = [m for m in requests[-1]['messages'] if m['role'] == 'user']
                assert len(user) == 2 and str(user).count('later') == 1, user
                users = [m['content'][0]['text'] for m in messages(root) if m['role'] == 'user']
                assert users == ['start', 'later'], users
            tty.send(b'\x04')


def shell(binary, root, case, mode):
    args = [binary, *FLAGS, '--model', 'portfixture/offline', '--session-dir', root/'sessions',
            '--tui-mode', mode]
    with Terminal(root, root, args) as tty:
        tty.until(lambda _, text: 'offline' in text, 'offline test model')
        if case == 'live':
            tty.send(b"!!printf 'EARLY-%s' 728; sleep 12; printf LATE > marker\r")
            try:
                tty.until(lambda _, text: 'EARLY-728' in text, 'output visible before shell exit', timeout=2)
            finally:
                tty.send(b'\x1b[27u')
            tty.until(lambda _, text: 'EARLY-728' in text and 'Working' not in text and 'Aborting' not in text
                      and 'Running Bash' not in text, 'cancelled card', timeout=3)
            msg, = messages(root)
            assert msg['cancelled'] and msg['output'] == 'EARLY-728' and not (root/'marker').exists(), msg
        else:
            tty.send(b"!!printf 'x%.0s' {1..65000}\r")
            frame = tty.until(lambda _, text: 'Full output:' in text, 'saved output location', timeout=4)
            msg, = messages(root)
            path = Path(msg['fullOutputPath'])
            assert path.name in ''.join(row.strip() for row in frame['rows']), path
            assert path.parent == root and path.read_bytes() == b'x' * 65000
            assert path.stat().st_mode & 0o777 == 0o600
        assert msg['role'] == 'bashExecution' and msg['excludeFromContext']
        tty.send(b'\x04')


if __name__ == '__main__':
    cli = Path(sys.argv[1]).resolve(strict=True)
    cases = {'busy': streaming, 'burst': streaming, 'live': shell, 'spill': shell}
    for scenario in sys.argv[2:] or cases:
        for screen in ('fullscreen', 'regular'):
            with tempfile.TemporaryDirectory(prefix='pti-') as tmp:
                cases[scenario](cli, Path(tmp), scenario, screen)
        print(f'PTY {scenario}: fullscreen and regular modes passed.')
