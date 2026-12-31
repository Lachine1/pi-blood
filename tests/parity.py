"""Exercise the shipped CLI or an isolated upstream install. No cloud credentials or model calls."""

import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
CASE = json.loads((ROOT / "READ-CASE.json").read_text(encoding="utf-8"))
PROMPT = CASE["prompt"][0]["text"]


def records(raw):
    # str.splitlines would corrupt valid JSON payloads containing U+2028 and U+2029.
    lines = raw.split(b"\n")
    assert lines[-1] == b"", "missing final LF"
    return [json.loads(line) for line in lines[:-1]]


def trace(events):
    result = []
    for event in events:
        kind = event["type"]
        item = {"type": kind}
        if kind == "session":
            item["version"] = event["version"]
        if kind in ("message_start", "message_end"):
            item["role"] = event["message"]["role"]
        if kind == "message_update":
            assert "message" not in event and "partial" not in event["assistantMessageEvent"]
            item["update"] = event["assistantMessageEvent"]
        if kind.startswith("tool_execution_"):
            item.update({k: event[k] for k in ("toolName", "toolCallId", "args", "isError") if k in event})
        if kind == "turn_end":
            item["toolResults"] = [x["toolCallId"] for x in event["toolResults"]]
        for key in ("willRetry", "aborted"):
            if key in event:
                item[key] = event[key]
        result.append(item)
    return result


def verify(events, saved, cwd):
    assert trace(events) == CASE["wire"], "wire events differ from Pi: " + str(trace(events))
    assert saved[0]["id"] == events[0]["id"] and Path(saved[0]["cwd"]) == cwd
    ids = {x["id"]: idx for idx, x in enumerate(saved[1:], 1)}
    assert len(ids) + 1 == len(saved) == len(CASE["disk"])
    for idx, (entry, want) in enumerate(zip(saved, CASE["disk"])):
        assert entry["type"] == want["type"]
        if idx:
            parent = entry["parentId"]
            assert (ids[parent] if parent is not None else None) == want["parent"]
        if entry["type"] == "message":
            assert entry["message"]["role"] == want["role"]
        elif entry["type"] == "model_change":
            assert entry["modelId"] == want["model"] and entry["provider"] == want["provider"]
        elif entry["type"] == "thinking_level_change":
            assert entry["thinkingLevel"] == want["thinkingLevel"]
        elif entry["type"] == "session":
            assert entry["version"] == want["version"]
    messages = [x["message"] for x in saved if x["type"] == "message"]
    assert messages == [x["message"] for x in events if x["type"] == "message_end"]
    assert messages[1]["content"] == CASE["prompt"]
    assert [x["name"] for x in messages[0]["toolsAdded"]] == ["read"]
    assert messages[2]["stopReason"] == "toolUse" and messages[4]["stopReason"] == "stop"
    declared = next(x["update"]["toolCall"] for x in CASE["wire"] if x.get("update", {}).get("type") == "toolcall_end")
    assert messages[2]["content"] == [declared]
    assert all(m["provider"] == "portfixture" and m["model"] == "offline" for m in (messages[2], messages[4]))
    assert [t["message"] for t in events if t["type"] == "turn_end"] == [messages[2], messages[4]]
    assert [t["toolResults"] for t in events if t["type"] == "turn_end"] == [[messages[3]], []]
    assert next(e["messages"] for e in events if e["type"] == "agent_end") == messages
    assert messages[2]["content"][0]["id"] == messages[3]["toolCallId"] == "read-1"
    assert not messages[3]["isError"] and messages[3]["content"][0]["text"] == CASE["toolResultText"]
    assert messages[4]["content"][0]["text"] == CASE["finalText"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--reference", action="store_true", help="test the pinned npm installation, not the port")
    args = parser.parse_args()
    binary = args.binary.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="pi-parity-") as d:
        tmp = Path(d)
        work = tmp / "project"
        work.mkdir()
        note = work / "note.txt"
        note.write_text(CASE["fixture"]["content"], encoding="utf-8")
        home = tmp / "home"
        home.mkdir()
        empty = tmp / "empty"
        empty.mkdir()
        sessions = tmp / "sessions"
        env = dict(HOME=str(home), TMPDIR=str(tmp), PI_CODING_AGENT_DIR=str(home / "agent"),
                   PATH=os.environ["PATH"] if args.reference else str(empty), PI_OFFLINE="1")
        prefix = [str(binary), "--offline", "--no-extensions", "--no-mcp", "--no-approve",
                  "--no-context-files", "--no-skills", "--no-prompt-templates", "--no-themes"]
        if args.reference:
            package = next(p for p in binary.parents if p.name == "pi-coding-agent")
            pkg = package / "package.json"
            assert json.loads(pkg.read_text(encoding="utf-8"))["version"] == "1.12.0", pkg
            modules = next(p for p in package.parents if p.name == "node_modules")
            # Resolve the provider import from the isolated release, never from a user's global modules.
            (tmp / "node_modules").symlink_to(modules, target_is_directory=True)
            shutil.copyfile(ROOT / "tests/oracle/provider.ts", tmp / "provider.ts")
            prefix += ["-e", str(tmp / "provider.ts")]
        prefix += ["--model", "portfixture/offline", "--tools", "read", "--session-dir", str(sessions)]

        def run(*flags, payload=b""):
            p = subprocess.run(prefix + list(flags), cwd=work, env=env, input=payload,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
            assert not p.returncode, (p.returncode, p.stderr[-900:], p.stdout[-500:])
            return p.stdout

        events = records(run("--mode", "json", PROMPT))
        files = list(sessions.rglob("*.jsonl"))
        assert len(files) == 1, files
        pristine = files[0].read_bytes()
        saved = records(pristine)
        verify(events, saved, work)
        print(f"JSON: {len(events)} records. Disk: {len(saved)} records. Message equality, topology and tool result OK.")
        for field, value in [('stopReason', 'pending'), ('content', [{'type':'toolCall','id':'read-1','name':'read','arguments':{'path':'wrong.txt'}}])]:
            wrong_stream, wrong_disk = deepcopy(events), deepcopy(saved)
            emitted = [evt['message'] for evt in wrong_stream if evt['type'] == 'message_end']
            stored = [rec['message'] for rec in wrong_disk if rec['type'] == 'message']
            emitted[2][field] = value
            stored[2][field] = value
            try:
                verify(wrong_stream, wrong_disk, work)
            except AssertionError:
                pass
            else:
                raise AssertionError(f'same bad {field} accepted on both wires')
        # A verifier that only checks the count and first/last records must not pass.
        broken = [dict(x) for x in saved]
        broken[-1]["parentId"] = None
        try:
            verify(events, broken, work)
        except AssertionError:
            pass
        else:
            raise AssertionError("disconnected leaf incorrectly accepted")
        for value in (CASE["finalText"], "The lock is on the garden gate.", "Grüße\u2028東京 🌍"):
            note.write_text(value + "\n", encoding="utf-8")
            text = run("--no-session", "-p", PROMPT).decode("utf-8").rstrip("\r\n")
            assert text == value, (value, text)
        cmds = [{"id": "state\u2028one", "type": "get_state"}, {"id": "two", "type": "get_messages"}]
        payload = "".join(json.dumps(x, ensure_ascii=False) + "\r\n" for x in cmds).encode("utf-8")
        replies = records(run("--mode", "rpc", "--no-session", payload=payload))
        assert not any(r["type"] == "session" for r in replies)
        reply = {x["id"]: x for x in replies if x["type"] == "response"}
        for cmd in cmds:
            response = reply[cmd["id"]]
            assert response["success"] and response["command"] == cmd["type"]
        assert not reply[cmds[0]["id"]]["data"]["isStreaming"]
        assert reply["two"]["data"]["messages"] == []
        assert list(sessions.rglob("*.jsonl")) == files and files[0].read_bytes() == pristine
        print("Changed contents, Unicode, RPC correlation, CRLF, no-session isolation and negative control OK.")


if __name__ == "__main__":
    main()
