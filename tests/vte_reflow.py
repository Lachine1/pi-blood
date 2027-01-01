"""Exercise direct VTE scrollback, independently of tmux (run with xvfb-run -a).

Needs the GTK 3 and VTE 2.91 introspection packages and VTE 0.80 or newer.
VTE emits its own cursor-position replies. This test never sends a fabricated
reply or reads content from the caller's terminal.
"""

import shlex
import sys
import tempfile
import time
from pathlib import Path

import gi
from flow import FLAGS, env

gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
from gi.repository import GLib, Gtk, Vte


def advance(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.005)


def exercise(cli, root, mode, count):
    work = root / "work"
    work.mkdir()
    (work / "note.txt").write_text("FILE-VTE-OK\n")
    child = env(root)
    version = Vte.get_major_version() * 10000 + Vte.get_minor_version() * 100 + Vte.get_micro_version()
    child.update(TERM="xterm-256color", COLORTERM="truecolor", VTE_VERSION=str(version))
    args = [
        cli,
        *FLAGS,
        "--no-session",
        "--model",
        "portfixture/offline",
        "--tools",
        "read",
        "--tui-mode",
        mode,
    ]
    seeds = [f"SHELL-{i:02d}" for i in range(count)]
    shell = (
        "printf '%s\\n' "
        + shlex.join(seeds)
        + "; "
        + shlex.join(args)
        + "; printf 'RETURN-OK\\n'; read -r -t 10"
    )
    argv = [
        "/usr/bin/env",
        "-i",
        *[f"{k}={v}" for k, v in child.items()],
        "/bin/bash",
        "--noprofile",
        "--norc",
        "-c",
        shell,
    ]
    window = Gtk.Window()
    terminal = Vte.Terminal()
    terminal.set_scrollback_lines(500)
    window.add(terminal)
    window.show_all()
    advance(0.12)

    def resize(width, height):
        window.resize(width * terminal.get_char_width() + 2, height * terminal.get_char_height() + 2)
        advance(0.35)
        assert (terminal.get_column_count(), terminal.get_row_count()) == (width, height)

    def snapshot(alternate=False):
        if alternate:
            return terminal.get_text_format(Vte.Format.TEXT)
        end = int(terminal.get_vadjustment().get_value()) + terminal.get_row_count()
        return terminal.get_text_range_format(Vte.Format.TEXT, 0, 0, end, 0)[0]

    def wait_for(marker, alternate=False):
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            if marker in snapshot(alternate):
                advance(0.12)
                return
            advance(0.02)
        raise AssertionError((mode, marker, snapshot(alternate)))

    def check(stage, answered=False):
        text = snapshot(mode == "fullscreen")
        if mode == "regular":
            assert [line for line in text.splitlines() if line.startswith("SHELL-")] == seeds
            assert text.count("v1.12.0") == 1, (stage, "header replayed or lost")
        assert text.count("Active draft 猫") == 1, (mode, stage, "draft replayed or lost")
        assert text.count("FILE-VTE-OK") == int(answered), (mode, stage, "wrong reply count")
        # No synthetic billing in the offline fixture. On a completed turn
        # Pi estimates context from the committed system, user and tool data.
        assert text.count("%/128k (auto)") == 1, (mode, stage, "stale footer")
        assert ("0.0%/128k (auto)" in text) == (not answered), (mode, stage, "context estimate")
        assert terminal.get_cursor_position().column == (0 if answered else 15)

    try:
        resize(96, 28)
        terminal.spawn_async(
            Vte.PtyFlags.DEFAULT,
            str(work),
            argv,
            None,
            GLib.SpawnFlags.DEFAULT,
            None,
            None,
            -1,
            None,
            None,
            None,
        )
        wait_for("offline", mode == "fullscreen")
        terminal.feed_child("\x1b[200~Active draft 猫\x1b[201~".encode())
        wait_for("Active draft 猫", mode == "fullscreen")
        check("paste")
        for dims in [(72, 21), (110, 33), (62, 17), (96, 28)]:
            resize(*dims)
            check(dims)
        terminal.feed_child(b"\r")
        wait_for("FILE-VTE-OK", mode == "fullscreen")
        check("result", True)
        for dims in [(76, 22), (92, 31)]:
            resize(*dims)
            check(dims, True)
        terminal.feed_child(b"\x04")
        wait_for("RETURN-OK")
        final = snapshot()
        assert [line for line in final.splitlines() if line.startswith("SHELL-")] == seeds
        assert final.count("FILE-VTE-OK") == int(mode == "regular")
        terminal.feed_child(b"\r")
        advance(0.05)
    finally:
        window.destroy()
        advance(0.05)
    print(f"VTE {mode}: {count} preceding lines, six resizes, draft, read, cursor and exit OK.")


if __name__ == "__main__":
    binary = str(Path(sys.argv[1]).resolve(strict=True))
    for screen, length in [("regular", 2), ("regular", 40), ("fullscreen", 2)]:
        with tempfile.TemporaryDirectory(prefix="vte-") as folder:
            exercise(binary, Path(folder), screen, length)
