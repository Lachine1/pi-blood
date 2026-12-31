"""Idle Linux applications should wait for events, not poll every millisecond."""

import json
import os
import select
import signal
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path

from control import Rpc
from flow import FLAGS, env
from term import resize


# /proc/<pid>/stat counts CPU for the process, whereas context switches in
# status cover the main thread. Check both to catch a cheap but frequent timer.
def counters(pid):
    proc = Path(f"/proc/{pid}")
    stat = (proc / "stat").read_text().rsplit(") ", 1)[1].split()
    status = dict(line.split(":", 1) for line in (proc / "status").read_text().splitlines())
    return time.monotonic_ns(), int(stat[11]) + int(stat[12]), int(status["voluntary_ctxt_switches"])


def idle(proc, duration, wait=time.sleep):
    tick_hz = os.sysconf("SC_CLK_TCK")
    start, ticks, switches = counters(proc.pid)
    wait(duration)
    assert proc.poll() is None, ("process exited while idle", proc.returncode)
    end, after, count = counters(proc.pid)
    return {
        "elapsed_ns": end - start,
        "tick_hz": tick_hz,
        "cpu_ticks": after - ticks,
        "voluntary_switches": count - switches,
    }


def quiet(proc, phase):
    time.sleep(0.25)
    result = idle(proc, 1.0)
    print(phase, json.dumps(result), flush=True)
    # Leave headroom for scheduling jitter. This isn't a speed contest: just
    # reject periodic input polls and an owner thread spinning in userspace.
    assert result["voluntary_switches"] <= 8, ("idle poll loop", phase, result)
    assert result["cpu_ticks"] <= 1, ("idle CPU", phase, result)


def terminal(binary, root, mode, check_idle):
    master, slave = os.openpty()
    resize(slave, 96, 28)
    saved = termios.tcgetattr(slave)
    child = env(root)
    child.update(TERM="xterm-256color", COLORTERM="truecolor")
    if mode == "regular":
        # A reflowing emulator that doesn't answer the cursor report must
        # still draw the resized draft when the one-shot deadline expires.
        child["VTE_VERSION"] = "8001"
    args = [binary, *FLAGS, "--no-session", "--model", "portfixture/offline", "--tools", "read"]
    app = subprocess.Popen(
        [*args, "--tui-mode", mode], cwd=root, env=child, stdin=slave, stdout=slave, stderr=slave
    )
    stream = bytearray()

    def until(start, *wanted, timeout=2.0):
        deadline = time.monotonic() + timeout
        while not all(mark in stream[start:] for mark in wanted):
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([master], [], [], left)[0]:
                raise AssertionError((mode, wanted, app.poll(), bytes(stream[start:][-300:])))
            stream.extend(os.read(master, 65536))

    def type_and_wait(data, *marks):
        start = len(stream)
        assert os.write(master, data) == len(data)
        until(start, *marks)

    try:
        until(0, b"offline", b"\x1b[?2026l", timeout=6.0)
        if check_idle:
            quiet(app, mode + " at startup")
        # No keypress to wake a lost window-change notification.
        start = len(stream)
        resize(slave, 73, 23)
        app.send_signal(signal.SIGWINCH)
        until(start, "─".encode() * 73, b"\x1b[?2026l", timeout=0.75)
        if mode == "regular":
            assert b"\x1b[6n" in stream[start:]
        type_and_wait(b"!draft", b"!draft")
        # A lone Escape is a real deadline even when no further bytes arrive.
        type_and_wait(b"\x1b", b"\x1b[7m ", b"\x1b[?2026l")
        type_and_wait(b"read note", b"read note")
        # A proper CSI frame isn't a lone Escape. Splitting it across the
        # deadline must neither clear the editor nor require another timer.
        os.write(master, b"\x1b[")
        time.sleep(0.06)
        type_and_wait(b"D!", b"read not!")
        type_and_wait(b"\r", b"IDLE-READ-OK")
        if check_idle:
            quiet(app, mode + " after a turn")
        type_and_wait(b"after", b"after\x1b[7m ")
        # A termination signal alone must release the raw terminal and cursor.
        deadline = time.monotonic()
        app.terminate()
        assert app.wait(timeout=1.5) == 143, (mode, app.returncode)
        assert time.monotonic() - deadline < 1.0
        until(0, b"\x1b[?2004l", b"\x1b[?25h")
        assert (b"\x1b[?1049l" in stream) == (mode == "fullscreen")
        assert termios.tcgetattr(slave) == saved, "terminal attributes leaked"
        print(f"{mode}: resize without input, split CSI, settlement, next key and signal cleanup OK")
    finally:
        if app.poll() is None:
            app.kill()
            app.wait()
        os.close(slave)
        os.close(master)


def rpc_idle(binary, root):
    with Rpc([binary, *FLAGS, "--no-session", "--model", "portfixture/offline"], root, env(root)) as rpc:
        assert not rpc.command("get_state")["isStreaming"]
        quiet(rpc.p, "RPC")
        assert not rpc.command("get_state")["isStreaming"]


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    cli = Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="pi-quiet-") as tmp:
        directory = Path(tmp)
        (directory / "note.txt").write_text("IDLE-READ-OK\n")
        for screen in ["fullscreen", "regular"]:
            terminal(cli, directory, screen, True)
        rpc_idle(cli, directory)
