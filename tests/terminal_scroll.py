"""Preserve an existing main buffer across resizes, even after output overflows."""

import shlex
import sys
import tempfile
import time
from pathlib import Path

from flow import FLAGS
from terminal_compare import Terminal


def exercise(cli, root, count):
    work = root / "project"
    work.mkdir()
    (work / "note.txt").write_text("SCROLLBACK-REPLY\n")
    seeds = [f"previous-shell-{n:02d}" for n in range(count)]
    first = "Active draft 猫"
    cmd = [
        str(cli),
        *FLAGS,
        "--no-session",
        "--model",
        "portfixture/offline",
        "--tools",
        "read",
        "--tui-mode",
        "regular",
    ]
    shell = (
        "printf '%s\\n' "
        + shlex.join(seeds)
        + "; "
        + shlex.join(cmd)
        + '; printf "\\nPROMPT-RESTORED\\n"; read -r -t 8'
    )
    tty = Terminal(root, work, ["/bin/bash", "--noprofile", "--norc", "-c", shell])

    def verify(f, label, pending):
        rows = f["rows"]
        assert f["alternate"] == 0, label
        assert [r for r in rows if r.startswith("previous-shell-")] == seeds, (label, rows)
        assert sum("v1.12.0" in r for r in rows) == 1, (label, "duplicate header", rows)
        if pending:
            assert sum(first in r for r in rows) == 1, (label, "wrong draft count", rows)
            cy = f["history"] + f["cursor"][1]
            assert rows[cy] == first and f["cursor"][0] == 15, (label, f)
        else:
            assert sum("SCROLLBACK-REPLY" in r for r in rows) == 1, (label, "wrong answer count", rows)

    with tty:
        tty.until(lambda _, s: "offline" in s and "ctrl+" in s, "initial")
        tty.send(("\x1b[200~" + first + "\x1b[201~").encode())
        verify(tty.until(lambda _, s: first in s, "typed"), "typed", True)
        for w, h in [(72, 21), (110, 33), (62, 17), (96, 28)]:
            tty.mux("resize-window", "-t", "check:0", "-x", str(w), "-y", str(h))
            tty.until(
                lambda f, s, w=w, h=h: f["size"] == [w, h] and first in s and "─" * w in s,
                "draft reflow",
            )
            time.sleep(0.12)
            verify(tty.frame(), (count, w, h), True)
        tty.send(b"\r")
        done = tty.until(lambda _, s: "note.txt" in s and "SCROLLBACK-REPLY" in s, "answer")
        verify(done, "answer", False)
        for w, h in [(76, 22), (92, 31)]:
            tty.mux("resize-window", "-t", "check:0", "-x", str(w), "-y", str(h))
            tty.until(lambda f, s, w=w, h=h: f["size"] == [w, h] and "─" * w in s, "answer reflow")
            time.sleep(0.12)
            verify(tty.frame(), (count, w, h), False)
        tty.send(b"\x04")
        verify(tty.until(lambda _, s: "PROMPT-RESTORED" in s, "shell returned"), "exit", False)
        tty.send(b"\r")


if __name__ == "__main__":
    binary = Path(sys.argv[1]).resolve(strict=True)
    for size in (2, 40):
        with tempfile.TemporaryDirectory(prefix="sb-") as folder:
            exercise(binary, Path(folder), size)
    print(
        "Shared main buffer: short and scrolled shell history, one header, draft, reply and shell return OK."
    )
