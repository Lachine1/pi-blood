"""Check lazy startup and two real model requests over one HTTP/1.1 connection."""

import json
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from control import Rpc
from flow import FLAGS, env


def local(exe, root):
    # pid/maps measures what the process actually loaded, not its link flags.
    # No online model is selected, so this stays true even after a turn.
    args = [exe, *FLAGS, "--no-session", "--model", "portfixture/offline", "--tools", "read"]
    with Rpc(args, root, env(root)) as rpc:
        state = rpc.command("get_state")
        assert state["model"]["id"] == "offline" and state["messageCount"] == 0
        mappings = Path(f"/proc/{rpc.p.pid}/maps")
        assert "/libcurl.so" not in mappings.read_text(), "HTTP stack loaded for an offline session"
        rpc.command("prompt", message="Read note.txt")
        assert not rpc.wait("agent_settled")["aborted"]
        assert rpc.command("get_last_assistant_text")["text"] == "The local canary."
        assert "/libcurl.so" not in mappings.read_text()
    print("Local: the session and real read did not load libcurl.")


@contextmanager
def service(close_first):
    accepted, seen = [], []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def setup(self):
            super().setup()
            accepted.append(self.client_address)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, body["messages"][-1]))
            if len(seen) == 1:
                fn = {"name": "read", "arguments": '{"path":"note.txt"}'}
                call = {"index": 0, "id": "local-read", "type": "function", "function": fn}
                delta, reason = {"tool_calls": [call]}, "tool_calls"
            else:
                delta, reason = {"content": "File received."}, "stop"
            choice = {"index": 0, "delta": delta, "finish_reason": reason}
            payload = ("data: " + json.dumps({"choices": [choice]}) + "\n\ndata: [DONE]\n\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(payload)))
            if close_first and len(seen) == 1:
                self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(payload)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", seen, accepted
        finally:
            server.shutdown()
            worker.join(timeout=3)
            assert not worker.is_alive()


def unavailable(exe, root):
    # A missing/incompatible optional library must not strand the user or
    # attempt another provider. Override just this disposable child's loader.
    empty = root / "missing"
    empty.mkdir()
    (empty / "libcurl.so.4").touch()
    clean = env(root)
    clean["LD_LIBRARY_PATH"] = str(empty)
    local = [exe, *FLAGS, "--no-session", "--model", "portfixture/offline", "--tools", "read"]
    network = [
        exe,
        *FLAGS,
        "--no-session",
        "--model",
        "openai/gpt-4o-mini",
        "--base-url",
        "http://127.0.0.1:1/v1",
    ]
    for args, online in ((local, False), (network, True)):
        result = subprocess.run(
            [*args, "-p", "Read note.txt"],
            cwd=root,
            env=clean,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=8,
            check=False,
        )
        if online:
            assert result.returncode == 1 and not result.stdout
            assert b"Could not initialize HTTPS transport" in result.stderr, result.stderr[:300]
        else:
            assert result.returncode == 0 and result.stdout.strip() == b"The local canary."
    print("Transport unavailable: local read worked; HTTP failed explicitly.")


def network(exe, root):
    for close_first, expected in ((False, 1), (True, 2)):
        with service(close_first) as (url, seen, accepted):
            cmd = [
                exe,
                *FLAGS,
                "--no-session",
                "--model",
                "openai/gpt-4o-mini",
                "--base-url",
                url,
                "--tools",
                "read",
                "-p",
                "Read note.txt",
            ]
            result = subprocess.run(
                cmd,
                cwd=root,
                env=env(root),
                capture_output=True,
                timeout=10,
                stdin=subprocess.DEVNULL,
                check=True,
            )
            assert (result.returncode, result.stdout) == (0, b"File received.\n"), result.stderr[:300]
            assert [path for path, _ in seen] == ["/v1/chat/completions"] * 2
            user, tool = [message for _, message in seen]
            assert user["role"] == "user" and "Read note.txt" in str(user["content"])
            assert tool["role"] == "tool" and tool["tool_call_id"] == "local-read"
            assert tool["content"] == "The local canary.\n", tool
            assert len(accepted) == expected, ("unexpected connection count", len(accepted), expected)
            print(
                f"HTTP/1.1: 2 verified requests, {len(accepted)} connection(s), close_first={close_first}."
            )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    binary = Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="lifetime-") as tmp:
        work = Path(tmp)
        (work / "note.txt").write_text("The local canary.\n")
        local(binary, work)
        network(binary, work)
        unavailable(binary, work)
