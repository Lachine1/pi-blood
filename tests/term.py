"""Run the real native TUI in both buffers, including editing, resize, paste and raw mode cleanup."""

import fcntl
import os
from pathlib import Path
import select
import struct
import subprocess
import sys
import tempfile
import termios
import time

from flow import env, FLAGS


def resize(fd, w, h):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack('HHHH',h,w,0,0))


def exercise(binary, mode):
    with tempfile.TemporaryDirectory(prefix='pi-pty-') as directory:
        work = Path(directory)
        (work/'note.txt').write_text('THE-FILE-MARKER\n', encoding='utf-8')
        envs = env(work)
        envs['TERM'] = 'xterm-256color'
        master, slave = os.openpty()
        resize(slave,96,28)
        original = termios.tcgetattr(slave)
        p = subprocess.Popen([binary,*FLAGS,'--tui-mode',mode,'--model','portfixture/offline',
                              '--tools','read','--no-session'], cwd=work, env=envs, stdin=slave, stdout=slave, stderr=slave)
        transcript = bytearray()

        def until(pattern, seconds=6):
            deadline = time.monotonic() + seconds
            while pattern not in transcript:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([master],[],[],remaining)[0]:
                    raise AssertionError((mode, pattern, p.poll(), bytes(transcript[-750:])))
                transcript.extend(os.read(master,65536))

        try:
            until(b'\x1b[?2004h')
            assert (b'\x1b[?1049h' in transcript) == (mode=='fullscreen')
            assert not termios.tcgetattr(slave)[3] & termios.ICANON
            os.write(master,b'\x1b[200~read\nnote.txt\x1b[201~')
            until(b'note.txt')
            resize(slave,64,19)
            os.write(master,b'\r')
            until(b'THE-FILE-MARKER')
            os.write(master,b'/session\r')
            until(b'messages')
            os.write(master,b'\x04')
            until(b'\x1b[?2004l')
            if mode=='fullscreen':
                until(b'\x1b[?1049l')
            assert p.wait(timeout=6) == 0
            assert termios.tcgetattr(slave) == original
            print(f'PTY {mode}: paste, resize, real read, /session, Ctrl-D, cursor/buffer and termios restoration OK')
        finally:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
            os.close(master)
            os.close(slave)


if __name__ == '__main__':
    for ui in ('fullscreen','regular'):
        exercise(Path(sys.argv[1]).resolve(strict=True),ui)
