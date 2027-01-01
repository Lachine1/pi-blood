"""Compare the unconfigured editor, global skills, and a failed /help turn to Pi.

Both clients run with a disposable HOME inside a new repository boundary. The
HTTP provider is local and receives only generated skill descriptions. No key,
agent session, working-tree instructions or extensions from the caller are used.
"""

import argparse
import json
import os
import shutil
import tempfile
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from render_compare import capture, endpoint, setup, text_of


@contextmanager
def rejected():
    calls = []
    fault = {
        "message": "Invalid API key format",
        "type": "authentication_error",
        "param": None,
        "code": "invalid_api_key",
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((self.path, body))
            payload = json.dumps({"error": fault}).encode()
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", calls
        finally:
            server.shutdown()
            thread.join(timeout=3)
            assert not thread.is_alive()


def client(binary, root, mode, fd, url, theme=None):
    home = root / "home"
    term = setup(home, root, binary, mode, theme or "dark", url, fd)
    term.start.remove("--no-skills")
    if not theme:
        del term.start[term.start.index("--use-theme") :]
    # The default upstream preamble includes absolute installation paths
    # to its own documentation. Use a shared preamble so the context
    # estimator sees the same input, not two different installations.
    term.start.extend(["--system-prompt", "Help with the requested command."])
    term.start[term.start.index("-x") + 1] = "188"
    term.start[term.start.index("-y") + 1] = "49"
    # Also stop the upstream ancestor walk: TMPDIR might itself be under a
    # developer's home with a real .agents/skills above the disposable HOME.
    (home / ".git").mkdir()
    models = Path(term.env["PI_CODING_AGENT_DIR"]) / "models.json"
    data = json.loads(models.read_text())
    data["providers"]["loopback"]["models"][0]["contextWindow"] = 1_000_000
    models.write_text(json.dumps(data))
    for i in reversed(range(61)):
        name = f"fixture-{i:02d}" if i % 2 else f"toolbox-command-{i:02d}"
        folder = home / ".agents" / "skills" / name
        folder.mkdir(parents=True)
        details = " ".join(f"Check the example {j} for {name}." for j in range(9))
        (folder / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: {details}\n---\nPrivate body."
        )
    return term


def exercise(binary, root, mode, fd, theme):
    stages = {}
    inputs = []
    with rejected() as (url, calls), client(binary, root, mode, fd, url, theme) as term:

        def record(name, cond):
            frame = capture(term, cond, name)
            frame["title"] = term.mux(
                "display-message", "-p", "-t", "check:0.0", "#{pane_title}"
            ).strip()
            stages[name] = frame
            return "\n".join(frame["rows"])

        startup = record("start", lambda _, s: "offline" in s and "startup help" in s)
        assert "[Skills]\n  fixture-01, fixture-03" in startup, "missing or unsorted user skills"
        assert startup.count("toolbox-command-60") == 1 and "\n~\n" in startup
        assert stages["start"]["title"] == "π - home", stages["start"]["title"]
        assert "0.0%/1.0M (auto)" in startup
        for i in range(2):
            term.send(b"/help")
            draft = record(f"draft-{i}", lambda _, s, turn=i: s.count("/help") >= turn + 1)
            assert "Show available commands" not in draft and len(calls) == i
            term.send(b"\r")
            result = record(
                f"rejected-{i}",
                lambda _, s, turn=i: s.count("Invalid API key format") > turn and "Working" not in s,
            )
            assert result.count("use /bug") == 1 and result.count(" /help") == i + 1
            assert len(calls) == i + 1
            path, request = calls[-1]
            assert path == "/v1/chat/completions" and request["model"] == "offline"
            last = request["messages"][-1]
            assert last["role"] == "user" and text_of(last["content"]) == "/help"
            system = text_of(request["messages"][0]["content"])
            assert "toolbox-command-60/SKILL.md" in system and "Private body." not in system
            inputs.append((system.replace(str(root / "home"), "$HOME"), request["tools"]))
            assert "0.0%/1.0M" not in result, "the failed turn still occupies context"
        term.mux("resize-window", "-t", "check:0", "-x", "80", "-y", "46")
        record("narrow", lambda f, s: f["size"] == [80, 46] and "─" * 80 in s and "use /bug" in s)
        term.send(b"\x04")
    assert len(calls) == 2
    return stages, inputs


def success(binary, root, fd):
    note = "HELP-RESULT: local file read succeeded.\n"
    with endpoint(note, "/help") as url:
        term = client(binary, root, "fullscreen", fd, url)
        (root / "home" / "note.txt").write_text(note)
        with term:
            term.until(lambda _, s: "offline" in s and "[Skills]" in s, "startup")
            term.send(b"/help\r")
            frame = term.until(lambda _, s: "note.txt" in s and "HELP-RESULT" in s, "successful help")
            screen = "\n".join(frame["rows"])
            assert screen.count(" /help") == 1 and "use /bug" not in screen and "Error:" not in screen
            term.send(b"\x04")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument(
        "--fd",
        type=Path,
        default=os.getenv("PI_TEST_FD") or shutil.which("fd") or shutil.which("fdfind"),
    )
    parser.add_argument("--save", type=Path)
    opt = parser.parse_args()
    if not __debug__ or not opt.fd:
        parser.error("Use python without -O, with fd or fdfind on PATH or --fd.")
    fd = opt.fd.resolve(strict=True)
    ref = opt.reference.resolve(strict=True)
    binary = opt.binary.resolve(strict=True)
    failures = []
    with tempfile.TemporaryDirectory(prefix="sc-") as folder:
        base = Path(folder)
        for mode, theme in (("fullscreen", None), ("regular", "dark")):
            expected, reference_inputs = exercise(ref, base / f"{mode}-p", mode, fd, theme)
            actual, native_inputs = exercise(binary, base / f"{mode}-b", mode, fd, theme)
            assert reference_inputs == native_inputs, "Different system text or tool definitions"
            if opt.save:
                opt.save.mkdir(exist_ok=True)
                (opt.save / f"{mode}.json").write_text(
                    json.dumps([expected, actual], ensure_ascii=False)
                )
            for stage, left in expected.items():
                right = actual[stage]
                for key, value in left.items():
                    if right[key] == value:
                        continue
                    failures.append((mode, stage, key))
                    if key in ("rows", "style"):
                        diffs = [i for i, (a, b) in enumerate(zip(value, right[key])) if a != b]
                        print(
                            mode,
                            stage,
                            key,
                            "row differences",
                            diffs,
                            "lengths",
                            len(value),
                            len(right[key]),
                        )
                    else:
                        print(mode, stage, key, value, right[key])
            print(f"Startup: {mode}, {len(actual)} frames, two verified /help requests")
        success(ref, base / "success-p", fd)
        success(binary, base / "success-b", fd)
    assert not failures, failures
    print(
        "Startup, skills, title, error, hint, reflow and footer match Pi. Both success paths read the file."
    )


if __name__ == "__main__":
    main()
