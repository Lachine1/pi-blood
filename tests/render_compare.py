"""Exercise both real CLIs against the same loopback provider in private tmux servers.

No captured row is injected into either renderer. The independent faux-provider
comparison in terminal_compare.py deliberately uses different startup resources.
Here the model, tool results, usage, working directory, tmux options and loaded
resources are paired so a difference of even one terminal cell is meaningful.
"""

import argparse
import difflib
import json
import os
import shutil
import tempfile
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from flow import FLAGS
from terminal_compare import Terminal

# Each scenario specifies a real file and a prompt. The service must get the
# bytes back via the actual read tool, not the original Python fixture.
CASES = {
    "read": ("quote the note 猫 🧪", "VIEW-RESULT\n"),
    "markdown": (
        "Read `note.txt` and report **status**. 猫 🧪",
        (
            "# Build passed\n\nVIEW-RESULT: **checks** pass. Run `pi --version` next.\n\n"
            "- Read config\n- Verify **status**\n\n> Ready to ship\n\n"
            '```js\nconst key = "hello";\nconsole.log(key, 2);\n```\n'
        ),
    ),
    "compact": (
        "one\ntwo\nthree\nfour\nfive\nsix\nseven 猫",
        "VIEW-RESULT\n\nThe **example** is `ready`.\n",
    ),
    "resources": ("read the note", "VIEW-RESULT\n"),
    "cursor": (
        "Please review the sample and preserve the exact position of these words across the viewport.\nEnd 猫",
        "## VIEW-RESULT\n\nEach `word` stays in its own column.\n",
    ),
}


def text_of(content):
    if isinstance(content, str):
        return content
    return "".join(part["text"] for part in content if part.get("type") == "text")


@contextmanager
def endpoint(note, draft):
    seen, failures = [], []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                assert self.path == "/v1/chat/completions", self.path
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                assert data["model"] == "offline" and data["stream"] is True
                assert [tool["function"]["name"] for tool in data["tools"]] == ["read"]
                turn = len(seen)
                msg = data["messages"][-1]
                seen.append(msg["role"])
                if turn == 0:
                    assert msg["role"] == "user" and draft in text_of(msg["content"]), msg
                    call = {
                        "index": 0,
                        "id": "note_1",
                        "type": "function",
                        "function": {"name": "read", "arguments": json.dumps({"path": "note.txt"})},
                    }
                    delta, stop = {"tool_calls": [call]}, "tool_calls"
                else:
                    assert turn == 1 and msg["role"] == "tool" and msg["tool_call_id"] == "note_1", msg
                    text = text_of(msg["content"])
                    assert text == note, (text, note)
                    delta, stop = {"content": text.strip()}, "stop"
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for piece, finish in [({"role": "assistant"}, None), (delta, None), ({}, stop)]:
                    chunk = {
                        "id": f"answer_{turn}",
                        "model": "offline",
                        "object": "chat.completion.chunk",
                        "choices": [{"index": 0, "delta": piece, "finish_reason": finish}],
                    }
                    if finish:
                        # Distinct per-call input, cached input and output. The footer
                        # must display lifetime totals and only the latest context.
                        n, out, cached = (1830, 31, 0) if turn == 0 else (2050, 42, 1640)
                        chunk["usage"] = {
                            "prompt_tokens": n,
                            "completion_tokens": out,
                            "total_tokens": n + out,
                            "prompt_tokens_details": {"cached_tokens": cached},
                        }
                    self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except (
                AssertionError,
                OSError,
                KeyError,
                IndexError,
                TypeError,
                ValueError,
                RecursionError,
            ) as exc:
                failures.append(repr(exc))
                self.close_connection = True

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.03}, daemon=True
        )
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1"
        finally:
            server.shutdown()
            thread.join(timeout=3)
            assert not thread.is_alive() and not failures, failures
    assert seen == ["user", "tool"], seen


def setup(work, where, binary, mode, theme, url, fd, settings=None):
    where.mkdir()
    flags = ["--approve" if value == "--no-approve" else value for value in FLAGS]
    argv = [
        binary,
        *flags,
        "--no-session",
        "--model",
        "loopback/offline",
        "--tools",
        "read",
        "--tui-mode",
        mode,
        "--use-theme",
        theme,
    ]
    term = Terminal(where, work, argv)
    agent = Path(term.env["PI_CODING_AGENT_DIR"])
    agent.mkdir()
    tools = where / "tools"
    tools.mkdir()
    (tools / "fd").symlink_to(fd)
    term.env["PATH"] = f"{tools}:{term.env['PATH']}"
    # The pinned reference checks these two options at startup. Give both
    # applications the same, fully specified keyboard protocol.
    config = where / "mux.conf"
    config.write_text("set -g status off\nset -s extended-keys on\nset -s extended-keys-format csi-u\n")
    term.base[-1] = str(config)
    model = {
        "id": "offline",
        "name": "Offline",
        "reasoning": False,
        "input": ["text"],
        "contextWindow": 128000,
        "maxTokens": 8192,
        "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},
    }
    service = {
        "api": "openai-completions",
        "baseUrl": url,
        "apiKey": "loopback-fixture",
        "models": [model],
    }
    (agent / "models.json").write_text(json.dumps({"providers": {"loopback": service}}))
    (agent / "settings.json").write_text(json.dumps(settings or {}))
    return term


def capture(term, condition, stage):
    frame = term.until(condition, stage)
    frame["style"] = term.mux("capture-pane", "-p", "-e", "-N", "-S", "-", "-t", "check:0.0").split(
        "\n"
    )[:-1]
    frame["hardware"] = term.mux("display-message", "-p", "-t", "check:0.0", "#{cursor_flag}").strip()
    return frame


def frames(binary, where, work, mode, theme, fd, scenario):
    result = {}
    draft, note = CASES[scenario]
    compact = scenario == "compact"
    resources = scenario == "resources"
    caret = scenario == "cursor"
    settings = {"quietStartup": True} if compact else {}
    if caret:
        settings = {
            "quietStartup": "header",
            "editorPaddingX": 2,
            "outputPad": 0,
            "showHardwareCursor": True,
        }
    with endpoint(note, draft) as url:
        terminal = setup(work, where, binary, mode, theme, url, fd, settings)
        if scenario == "markdown":
            terminal.start[terminal.start.index("-x") + 1] = "82"
            terminal.start[terminal.start.index("-y") + 1] = "46"
            terminal.start.extend(["--name", "Typography"])
        if compact:
            terminal.env.pop("COLORTERM")
        if resources:
            terminal.start.extend(["-e", str(work / "display.ts")])
            # Check the real tmux warning, not a test-only copy of its text.
            (where / "mux.conf").write_text("set -g status off\nset -s extended-keys off\n")
        with terminal as term:

            def record(stage, cond):
                result[stage] = capture(term, cond, stage)

            def resize(stage, w, h, marker):
                term.mux("resize-window", "-t", "check:0", "-x", str(w), "-y", str(h))
                record(stage, lambda f, s: f["size"] == [w, h] and marker in s and "─" * w in s)

            def ready(_frame, s):
                if "offline" not in s:
                    return False
                if resources:
                    return "display.ts" in s and "extended-keys is off" in s
                return compact or "startup help" in s

            record("startup", ready)
            term.send(("\x1b[200~" + draft + "\x1b[201~").encode())
            tail = draft.splitlines()[-1]
            record("paste", lambda _, s: tail in s)
            if compact or caret:
                if caret:
                    resize("resize", 64, 26, tail)
                else:
                    resize("resize", 52, 17, tail)
                term.send(b"\x1b[D")
                record(
                    "caret", lambda f, s: tail in s and f["cursor"][0] < result["resize"]["cursor"][0]
                )
            elif scenario == "read":
                resize("resize", 72, 21, tail)
            term.send(b"\r")
            record(
                "result",
                lambda f, s: "note.txt" in s and "VIEW-RESULT" in s and "working" not in s.lower(),
            )
            if scenario == "markdown":
                resize("narrow", 58, 29, "VIEW-RESULT")
                resize("wide", 102, 40, "VIEW-RESULT")
            if compact:
                resize("grow", 76, 31, "VIEW-RESULT")
                term.send(b"\x0f")
                record("expand", lambda f, s: s.count("VIEW-RESULT") == 2)
                term.send(b"\x0f")
                record("collapse", lambda f, s: s.count("VIEW-RESULT") == 1)
            for frame in result.values():
                assert frame["alternate"] == int(mode == "fullscreen")
                assert frame["hardware"] == str(int(caret)), (scenario, "wrong hardware cursor mode")
                assert len(frame["rows"]) == len(frame["style"])
            term.send(b"\x04")
            deadline = time.monotonic() + 5
            while term.mux("list-panes", "-t", "check", "-F", "#{pane_id}", check=False).strip():
                if time.monotonic() > deadline:
                    raise AssertionError("Ctrl+D did not exit")
                time.sleep(0.03)
    return result


def compare(opt):
    tools = opt.fd or shutil.which("fd") or shutil.which("fdfind")
    if not tools:
        raise SystemExit(
            "The upstream TUI needs fd or fdfind for paired startup. Supply --fd /path/to/fd."
        )
    fd = Path(tools).resolve(strict=True)
    assert os.access(fd, os.X_OK) and fd.is_file()
    ref = opt.reference.resolve(strict=True)
    release = next(d for d in ref.parents if d.name == "pi-coding-agent")
    assert json.loads((release / "package.json").read_text())["version"] == "1.12.0"
    binary = opt.binary.resolve(strict=True)
    bad = []
    checked = 0
    with tempfile.TemporaryDirectory(prefix="rc-") as tmp:
        base = Path(tmp)
        work = base / "project"
        work.mkdir()
        (work / "display.ts").write_text("export default function(pi) {}\n")
        for scenario in opt.scenario or list(CASES):
            (work / "note.txt").write_text(CASES[scenario][1], encoding="utf-8")
            for theme in opt.theme or ["dark", "light"]:
                for mode in opt.mode or ["fullscreen", "regular"]:
                    label = f"{scenario}-{theme}-{mode}"
                    oracle = frames(ref, base / (label + "-p"), work, mode, theme, fd, scenario)
                    actual = frames(binary, base / (label + "-b"), work, mode, theme, fd, scenario)
                    if opt.save:
                        opt.save.mkdir(exist_ok=True)
                        (opt.save / (label + ".json")).write_text(
                            json.dumps([oracle, actual], ensure_ascii=False, indent=1)
                        )
                    for stage, expected in oracle.items():
                        checked += 1
                        out = actual[stage]
                        mismatch = [key for key in expected if out[key] != expected[key]]
                        print(
                            label,
                            stage,
                            "different: " + ", ".join(mismatch) if mismatch else "identical",
                        )
                        if mismatch:
                            bad.append((label, stage))
                        if not opt.diff:
                            continue
                        for key in mismatch:
                            if key == "style":
                                for i, (left, right) in enumerate(zip(expected[key], out[key])):
                                    if left != right:
                                        print(
                                            f"First style difference on row {i}: {left!r} vs {right!r}"
                                        )
                                        break
                                continue
                            if key == "rows":
                                print(
                                    "\n".join(
                                        difflib.unified_diff(
                                            expected[key],
                                            out[key],
                                            fromfile="Pi",
                                            tofile="Blood",
                                            lineterm="",
                                            n=1,
                                        )
                                    )
                                )
                            else:
                                print(key, expected[key], out[key])
    print(
        f"Exact: {checked - len(bad)}/{checked} frames (scrollback, cursor, size, plain rows and styled rows)."
    )
    if bad:
        raise AssertionError(f"Mismatching terminal frames: {bad}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--fd", type=Path, default=os.getenv("PI_TEST_FD"))
    parser.add_argument("--mode", choices=["regular", "fullscreen"], action="append")
    parser.add_argument("--theme", choices=["dark", "light"], action="append")
    parser.add_argument("--scenario", choices=tuple(CASES), action="append")
    parser.add_argument("--save", type=Path)
    parser.add_argument("--diff", action="store_true")
    compare(parser.parse_args())
