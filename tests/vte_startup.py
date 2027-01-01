"""Pixel check in a real terminal; run under a private Xvfb, not on the desktop.

The emulated terminal, not the test driver, handles all OSC queries. Capture
only the test widget; a matching frame is not evidence of matching font metrics
on other terminal emulators. Needs GTK3 and VTE 2.91 (0.80+).
"""

import argparse
import os
import tempfile
import time
from pathlib import Path

import gi
from startup_compare import client, rejected

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
from gi.repository import Gdk, GLib, Gtk, Pango, Vte

CAMPBELL = (
    "0c0c0c c50f1f 13a10e c19c00 0037da 881798 3a96dd cccccc "
    "767676 e74856 16c60c f9f1a5 3b78ff b4009e 61d6d6 f2f2f2"
)


def rgb(value):
    color = Gdk.RGBA()
    assert color.parse("#" + value)
    return color


def advance(seconds):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.005)


def visible_cells(term, text):
    # VTE reports an absolute ring index for the cursor, including offscreen
    # blank buffers left by ED2. Locate the exact visible slice in that ring
    # instead of folding the cursor modulo the height or assuming an origin.
    col, y = term.get_cursor_position()
    height, width = term.get_row_count(), term.get_column_count()
    start = max(0, y - height + 1)
    ring = term.get_text_range_format(Vte.Format.TEXT, start, 0, y + height, 0)[0]
    rows = text.split("\n")
    assert len(rows) == height + 1 and not rows[-1]
    lines = ring.split("\n")
    offsets = [i for i in range(len(lines) - height + 1) if lines[i : i + height] == rows[:-1]]
    assert len(offsets) == 1, ("ambiguous viewport", offsets)
    row = y - start - offsets[0]
    assert 0 <= row < height and 0 <= col < width
    # An erased space and a written space occupy the same terminal cell. All
    # fixture glyphs here are single-width. Compare every cell and pixel.
    assert all(len(line) <= width for line in rows[:-1])
    return "\n".join(line.ljust(width) for line in rows[:-1]), col, row


def frames(binary, root, fd, save, label, light=False):
    with rejected() as (url, calls):
        setup = client(binary, root, "fullscreen", fd, url)
        child = setup.env
        version = (
            Vte.get_major_version() * 10000 + Vte.get_minor_version() * 100 + Vte.get_micro_version()
        )
        child["VTE_VERSION"] = str(version)
        args = setup.start[setup.start.index("--") + 1 :]
        argv = ["/usr/bin/env", "-i", *[f"{k}={v}" for k, v in child.items()], *args]
        window = Gtk.Window()
        term = Vte.Terminal()
        colors = [rgb(s) for s in CAMPBELL.split()]
        if light:
            term.set_colors(rgb("202020"), rgb("f7f7f7"), colors)
        else:
            term.set_colors(colors[7], colors[0], colors)
        term.set_font(Pango.FontDescription("Monospace 12"))
        term.set_cursor_blink_mode(Vte.CursorBlinkMode.OFF)
        window.add(term)
        window.show_all()
        advance(0.09)
        w, h = 188, 49
        window.resize(w * term.get_char_width() + 2, h * term.get_char_height() + 2)
        advance(0.12)
        assert (term.get_column_count(), term.get_row_count()) == (w, h)
        finished = []
        term.connect("child-exited", lambda _, status: finished.append(status))
        result = {}

        def see(stage, marker):
            end = time.monotonic() + 8
            while marker not in term.get_text_format(Vte.Format.TEXT):
                if time.monotonic() > end or finished:
                    raise AssertionError(
                        (label, stage, marker, term.get_text_format(Vte.Format.TEXT)[:1400])
                    )
                advance(0.02)
            advance(0.32)
            text = term.get_text_format(Vte.Format.TEXT)
            title, _ = term.get_termprop_string(Vte.TERMPROP_XTERM_TITLE)
            win = window.get_window()
            pix = Gdk.pixbuf_get_from_window(win, 0, 0, win.get_width(), win.get_height())
            if save:
                save.mkdir(exist_ok=True, parents=True)
                pix.savev(str(save / f"{label}-{stage}.png"), "png", [], [])
            cells, column, row = visible_cells(term, text)
            result[stage] = (cells, title, column, row, bytes(pix.get_pixels()))
            print(label, stage, title, pix.get_width(), pix.get_height(), flush=True)
            assert "[Skills]" in text and "toolbox-command-60" in text and "offline" in text
            assert title == "π - home"
            return text

        try:
            term.spawn_async(
                Vte.PtyFlags.DEFAULT,
                child["HOME"],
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
            see("startup", "offline")
            term.feed_child(b"/help")
            see("typing", "/help")
            assert not calls
            term.feed_child(b"\r")
            text = see("rejected", "Invalid API key format")
            assert len(calls) == 1 and "use /bug" in text and "401:" in text
            term.feed_child(b"\x04")
            end = time.monotonic() + 5
            while not finished and time.monotonic() < end:
                advance(0.03)
            assert finished == [0], finished
        finally:
            window.destroy()
            advance(0.08)
        return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary", type=Path)
    p.add_argument("--reference", required=True, type=Path)
    p.add_argument("--fd", type=Path, default=os.environ.get("PI_TEST_FD"))
    p.add_argument("--save", type=Path)
    opt = p.parse_args()
    if not __debug__ or not opt.fd:
        p.error("Use python without -O and set --fd.")
    errors = []
    with tempfile.TemporaryDirectory(prefix="vs-") as parent:
        for style in ("campbell", "light"):
            results = []
            # Equal length roots avoid skewing the context estimate with paths.
            for label, exe in (("pi", opt.reference), ("blood", opt.binary)):
                (Path(parent) / ("p" if label == "pi" else "b")).mkdir(exist_ok=True)
                name = f"{label}-{style}"
                results.append(
                    frames(
                        exe.resolve(strict=True),
                        Path(parent) / ("p" if label == "pi" else "b") / style,
                        opt.fd.resolve(strict=True),
                        opt.save,
                        name,
                        style == "light",
                    )
                )
            a, b = results
            for stage, expected in a.items():
                actual = b[stage]
                if actual != expected:
                    errors.append((style, stage))
                    if expected[0] != actual[0]:
                        a_rows, b_rows = expected[0].split("\n"), actual[0].split("\n")
                        changes = [
                            i for i, (a_row, b_row) in enumerate(zip(a_rows, b_rows)) if a_row != b_row
                        ]
                        print("row counts", len(a_rows), len(b_rows), "text differs on", changes)
                        for i in changes[:2]:
                            print(i, repr(a_rows[i][-80:]), repr(b_rows[i][-80:]))
                    if expected[1:4] != actual[1:4]:
                        print("title and cursor", expected[1:4], actual[1:4])
                    print(
                        style,
                        stage,
                        "text/title/cursor match:",
                        expected[:-1] == actual[:-1],
                        "different channel bytes:",
                        sum(i != j for i, j in zip(expected[-1], actual[-1], strict=True)),
                    )
    assert not errors, errors
    print("VTE: text, tab title, cursor and every pixel matched for both palettes.")


if __name__ == "__main__":
    main()
