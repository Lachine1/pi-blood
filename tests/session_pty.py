"""A session replacement must not replace the terminal decoder or its mode ownership."""

import json
import os
import select
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path

from flow import FLAGS, env, run
from term import resize


def exercise(binary, root, mode, case):
    steps = root/'answers.json'
    steps.write_text(json.dumps([{'text': 'ONE-ANSWER'}]))
    args = [binary, *FLAGS, '--tui-mode', mode, '--session-dir', root/'logs', '--fixture', steps]
    if case == 'history':
        seed = root/'seed.json'
        seed.write_text(json.dumps([{'text': 'SEED-REPLY'}]))
        run([binary, *FLAGS, '--session-dir', root/'logs', '--fixture', seed, '-p', 'PREVIOUS-ONLY'],
            root, env(root))
        original_log, = (root/'logs').glob('*.jsonl')
        original_data = original_log.read_bytes()
        args.extend(['--session', original_log])
    master, slave = os.openpty()
    resize(slave, 96, 28)
    original = termios.tcgetattr(slave)
    settings = env(root)
    settings['TERM'] = 'xterm-256color'
    proc = subprocess.Popen(args, stdin=slave, stdout=slave, stderr=slave, cwd=root, env=settings)
    transcript = bytearray()

    def until(marker):
        end = time.monotonic() + 5
        while marker not in transcript:
            left = end - time.monotonic()
            if left <= 0 or not select.select([master], [], [], min(0.05, left))[0]:
                if proc.poll() is not None or left <= 0:
                    raise AssertionError((mode, case, marker, bytes(transcript[-350:])))
                continue
            transcript.extend(os.read(master, 65536))

    def users():
        entries = (json.loads(line) for log in (root/'logs').glob('*.jsonl') for line in log.read_bytes().splitlines())
        return [e['message']['content'][0]['text'] for e in entries if e.get('message', {}).get('role') == 'user']

    try:
        until(b'\x1b[?25l')
        if case == 'paste':
            # The first write includes BOTH the switch and a partial paste. The
            # /new OK frame proves the switch completed before we finish it.
            os.write(master, b'/new\r\x1b[200~FIRST-')
            until(b'/new OK')
            os.write(master, '猫\rSECOND-PART\x1b[201~'.encode())
            until(b'SECOND-PART')
            assert not users(), ('pasted CR sent unintended input', users())
            assert b'ONE-ANSWER' not in transcript
            os.write(master, b'\r')
            until(b'ONE-ANSWER')
            assert users() == ['FIRST-猫\nSECOND-PART'], users()
            os.write(master, b'\x04')
        elif case == 'history':
            until(b'PREVIOUS-ONLY')
            # The old decoder handled both Up keys before the host applied
            # /new. The final Return could send old history into a new run.
            os.write(master, b'/new\r\x1b[A\x1b[A\r')
            until(b'/new OK')
            assert users() == ['PREVIOUS-ONLY'], ('prior input crossed sessions', users())
            assert b'ONE-ANSWER' not in transcript
            os.write(master, b'FRESH-ONLY\r')
            until(b'ONE-ANSWER')
            assert sorted(users()) == ['FRESH-ONLY', 'PREVIOUS-ONLY'], users()
            assert original_log.read_bytes() == original_data
            other, = [log for log in (root/'logs').glob('*.jsonl') if log != original_log]
            assert b'PREVIOUS-ONLY' not in other.read_bytes()
            os.write(master, b'\x04')
        else:
            # No intervening draw is guaranteed. The session switch cannot
            # forget it owns the hidden cursor and bracketed paste modes.
            os.write(master, b'/new\r\x04')
        until(b'\x1b[?25h')
        if mode == 'fullscreen':
            until(b'\x1b[?1049l')
        assert proc.wait(timeout=3) == 0, bytes(transcript[-350:])
        for flag in (b'\x1b[?2004h', b'\x1b[?2004l', b'\x1b[?25l', b'\x1b[?25h'):
            assert transcript.count(flag) == 1, (mode, case, flag, transcript.count(flag))
        for flag in (b'\x1b[?1049h', b'\x1b[?1049l'):
            assert transcript.count(flag) == int(mode == 'fullscreen')
        assert termios.tcgetattr(slave) == original
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        os.close(master)
        os.close(slave)


if __name__ == '__main__':
    cli = Path(sys.argv[1]).resolve(strict=True)
    for scenario in sys.argv[2:] or ('paste', 'history', 'exit'):
        assert scenario in ('paste', 'history', 'exit')
        for screen in ('fullscreen', 'regular'):
            with tempfile.TemporaryDirectory(prefix='pi-switch-') as tmp:
                exercise(cli, Path(tmp), screen, scenario)
        print(f'PTY /new + {scenario}: both buffers preserved framing and released terminal modes once.')
