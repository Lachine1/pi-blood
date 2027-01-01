"""Measure two pi-blood releases on identical, fresh, credential-free inputs.

The five existing workloads use run.py's timers. Add offline file access,
a populated home and an existing history to exercise the default product.
No installed user resources or hosted inference participate in any run.
"""

import argparse
import json
import math
import os
import platform
import random
import select
import shutil
import statistics
import subprocess
import tempfile
import termios
import time
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter_ns as clock

import report
import run

PREVIOUS = "pi-blood 0.1.3 (Pi v1.12.0)"
PROGRAMS = ("previous", "current")
VERSIONS = dict(zip(PROGRAMS, (PREVIOUS, run.PORT_VERSION), strict=True))
HISTORY = 1000
METRICS = {
    **report.METRICS,
    "offline": ("Offline file read", report.CLI),
    "skills": (
        "61 skills",
        (
            ("startup_ns", "first frame", "ms", 1_000_000, 1),
            ("theme_ns", "launch through palette redraw", "ms", 1_000_000, 1),
            ("rapid_ns", "back-to-back key", "ms", 1_000_000, len(run.PACED + run.RAPID)),
            ("read_ns", "Enter to reply", "ms", 1_000_000, 1),
        ),
    ),
    "history": (
        "1,000 messages",
        (
            ("startup_ns", "resume to state", "ms", 1_000_000, 1),
            ("state_ns", "warm state", "µs", 1_000, run.STATE_CALLS),
            ("ack_ns", "prompt acknowledgement", "ms", 1_000_000, 1),
            ("read_ns", "prompt to settled", "ms", 1_000_000, 1),
        ),
    ),
}


def order(rounds):
    cases = tuple(METRICS)
    for index in range(rounds):
        n = index % len(cases)
        for case in cases[n:] + cases[:n]:
            reverse = (index + cases.index(case)) % 2
            yield index, case, list(PROGRAMS[::-1] if reverse else PROGRAMS)


def resize_pauses(index):
    rng = random.Random(531 + index)
    return [rng.randint(24, 122) for _ in run.GEOMETRIES]


def seed_history(path, work):
    stamp = "2025-01-01T00:10:05.023Z"
    header = {
        "type": "session",
        "version": 3,
        "id": "history-input",
        "cwd": str(work),
        "timestamp": stamp,
    }
    records = [
        {"type": "session_info", "name": "Local notes"},
        {"type": "model_change", "provider": "loopback", "modelId": "offline"},
        {"type": "thinking_level_change", "thinkingLevel": "off"},
    ]
    for i in range(HISTORY):
        msg = {"role": "user", "timestamp": 1735690205023 + i}
        text = f"Question #{i} 猫: inspect file {i}."
        if i % 2:
            msg.update(
                role="assistant",
                model="offline",
                api="openai-completions",
                provider="loopback",
                stopReason="stop",
                usage={"input": 30, "output": 4, "totalTokens": 34, "cacheRead": 0, "cacheWrite": 0},
            )
            text = f"Answer #{i}: " + "a short response without a tool. " * 15
        msg["content"] = [{"type": "text", "text": text}]
        records.append({"type": "message", "message": msg})
    parent = None
    for i, entry in enumerate(records, 1):
        entry.update(id=f"{i:08x}", parentId=parent, timestamp=stamp)
        parent = entry["id"]
    path.write_text(
        "".join(
            json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
            for row in [header, *records]
        ),
        encoding="utf-8",
    )


def history(args, work, env, cpus, note):
    log = Path(env["HOME"]) / "log.jsonl"
    seed_history(log, work)
    args.remove("--no-session")
    args.extend(["--session", str(log)])
    with run.launch_on(cpus):
        start = clock()
        rpc = run.Rpc(args, work, env)
    with rpc:
        state = rpc.command("get_state")
        first = clock() - start
        assert os.sched_getaffinity(rpc.p.pid) == cpus
        assert state["messageCount"] == HISTORY and state["sessionName"] == "Local notes"
        assert not state["isStreaming"] and state["model"]["id"] == "offline"
        times = []
        for _ in range(run.STATE_CALLS):
            t = clock()
            data = rpc.command("get_state")
            times.append(clock() - t)
            assert data == state
        start = clock()
        ack = rpc.command("prompt", message=run.PROMPT)
        accepted = clock() - start
        assert ack["disposition"] == "started"
        settled = rpc.wait("agent_settled")
        elapsed = clock() - start
        assert settled["aborted"] is False
        assert rpc.command("get_last_assistant_text")["text"] == note.strip()
        assert rpc.command("get_state")["messageCount"] > HISTORY
        kinds = [x["type"] for x in rpc.history]
        assert kinds.count("tool_execution_end") == kinds.count("agent_settled") == 1
        return {"startup_ns": first, "state_ns": times, "ack_ns": accepted, "read_ns": elapsed}


COLORS = [
    "0c0c0c",
    "c50f1f",
    "13a10e",
    "c19c00",
    "0037da",
    "881798",
    "3a96dd",
    "cccccc",
    "767676",
    "e74856",
    "16c60c",
    "f9f1a5",
    "3b78ff",
    "b4009e",
    "61d6d6",
    "f2f2f2",
]


def palette(master, start):
    # Read the entire first frame before responding to all OSC queries, then
    # send the DA1 fence last. Time arrival of the final themed frame too.
    initial = bytearray()
    while run.SYNC_END not in initial:
        remaining = run.TIMEOUT - (clock() - start) / 1e9
        if remaining <= 0 or not select.select([master], [], [], remaining)[0]:
            raise TimeoutError("missing startup frame")
        part = os.read(master, 65536)
        done = clock()
        assert part and len(initial) < 200_000
        initial.extend(part)
    queries = {"10": COLORS[7], "11": COLORS[0], **{f"4;{i}": c for i, c in enumerate(COLORS)}}
    assert initial.count(b"\x1b[c") == 1 and b"\x1b[?1049h" in initial
    assert all(f"\x1b]{k};?\x07".encode() in initial for k in queries)
    assert b"[Skills]" in initial and "─".encode() * 188 in initial and b"0.0%/128k" in initial
    assert all(initial.count(f"toolbox-command-{i:02d}".encode()) == 1 for i in range(61))
    answer = (
        "".join(f"\x1b]{key};#{value}\x07" for key, value in queries.items()).encode() + b"\x1b[?1;2c"
    )
    assert os.write(master, answer) == len(answer)
    return done - start


def skills(args, work, env, cpus, marker):
    args.remove("--no-skills")
    del args[args.index("--use-theme") :]
    for i in reversed(range(61)):
        name = f"toolbox-command-{i:02d}"
        folder = Path(env["HOME"]) / ".agents/skills" / name
        folder.mkdir(parents=True)
        text = f"---\nname: {name}\ndescription: A private example for {name}. With resources.\n---\n"
        text += "Look up a markdown command and check its behavior. See references for examples.\n" * 155
        (folder / "SKILL.md").write_text(text, encoding="utf-8")
    master, slave = os.openpty()
    proc = None
    try:
        run.resize(slave, 188, 49)
        orig = termios.tcgetattr(slave)
        with run.launch_on(cpus):
            start = clock()
            proc = subprocess.Popen(args, env=env, cwd=work, stdin=slave, stdout=slave, stderr=slave)
        first = palette(master, start)
        tty = run.Screen(proc, master)
        theme = tty.frame(
            0, start, b"38;2;126;126;126m", b"38;2;188;152;0m[Skills]", b"toolbox-command-60"
        )
        assert os.sched_getaffinity(proc.pid) == cpus
        assert not termios.tcgetattr(slave)[3] & termios.ICANON
        tty.settle(0.18)
        draft, keys = b"", []
        for c in (run.PACED + run.RAPID).encode():
            draft += bytes([c])
            keys.append(tty.send(bytes([c]), draft + b"\x1b[7m "))
        tty.send(b"\x1b[200~" + run.PASTE.encode() + b"\x1b[201~", run.PROMPT.encode() + b"\x1b[7m ")
        tty.settle(0.07)
        reply = tty.send(b"\r", b"note.txt", marker.encode(), b"CH80.0%")
        assert os.write(master, b"\x04") == 1
        deadline = time.monotonic() + run.TIMEOUT
        while proc.poll() is None and time.monotonic() < deadline:
            tty.drain(0.02)
        while tty.drain(0):
            pass
        assert proc.returncode == 0 and termios.tcgetattr(slave) == orig
        assert b"\x1b[?1049l" in tty.output and b"\x1b[?2004l" in tty.output
        return {"startup_ns": first, "theme_ns": theme, "rapid_ns": keys, "read_ns": reply}
    finally:
        if proc and proc.poll() is None:
            proc.kill()
            proc.wait()
        os.close(master)
        os.close(slave)


def measure(root, cpus, fd, name, binary, case, index):
    if case in ("print", "rpc", "regular", "fullscreen"):
        return run.sample(root, cpus, fd, "blood", binary, case, index, resize_pauses(index))
    work = root / "project"
    marker = f"READ-BACK-{index:04d}"
    note = f"Actual file 猫 🧪 {marker}\n"
    (work / "note.txt").write_text(note, encoding="utf-8")
    server = (
        run.endpoint(note, run.PROMPT)
        if case in ("skills", "history")
        else nullcontext("http://127.0.0.1:1/v1")
    )
    with tempfile.TemporaryDirectory(prefix="run-", dir=root) as d, server as url:
        fixture = run.setup(work, Path(d) / "app", binary, "fullscreen", "dark", url, fd)
        args = fixture.start[fixture.start.index("--") + 1 :]
        env = fixture.env
        env.update(TMPDIR=str(root / "tmp"), NODE_COMPILE_CACHE=str(root / "node-cache"))
        if len(cpus) == 1:
            env.update(run.SINGLE_WORKER)
        if case == "version":
            return run.measure_cli(
                [binary, "--version"], work, env, cpus, (VERSIONS[name] + "\n").encode()
            )
        if case == "offline":
            args[args.index("loopback/offline")] = "portfixture/offline"
            return run.measure_cli([*args, "-p", "Read note.txt"], work, env, cpus, note.encode())
        if case == "history":
            return history(args, work, env, cpus, note)
        assert case == "skills"
        return skills(args, work, env, cpus, marker)


def inputs():
    files = [
        "benchmarks/revisions.py",
        "benchmarks/run.py",
        "tests/flow.py",
        "tests/render_compare.py",
        "tests/terminal_compare.py",
        "tests/control.py",
        "tests/term.py",
    ]
    return {filename: run.digest(run.ROOT / filename) for filename in files}


def run_cases(opt):
    allowed = os.sched_getaffinity(0)
    cpus = allowed if opt.cpu == "all" else {int(opt.cpu)}
    if opt.control_cpu not in allowed or not cpus <= allowed or cpus == {opt.control_cpu}:
        raise ValueError(f"Select distinct CPUs from {sorted(allowed)}")
    if opt.out.exists() or opt.rounds < 2 or opt.rounds % 2 or opt.warmups < 0:
        raise ValueError("Need a fresh output and positive even round count")
    targets = {k: getattr(opt, k).resolve(strict=True) for k in PROGRAMS}
    fd = opt.fd.resolve(strict=True)
    meta = {
        k: {"version": VERSIONS[k], "sha256": run.digest(f), "bytes": f.stat().st_size}
        for k, f in targets.items()
    }
    data = {
        "schema": 1,
        "programs": meta,
        "inputs": inputs(),
        "cpus": sorted(cpus),
        "allowed": sorted(allowed),
        "driver": opt.control_cpu,
        "workers": run.SINGLE_WORKER if len(cpus) == 1 else {},
        "cpu": next(
            s.split(":", 1)[1].strip()
            for s in Path("/proc/cpuinfo").read_text().splitlines()
            if s.startswith("model name")
        ),
        "fd": subprocess.check_output([fd, "--version"], text=True, timeout=8).strip(),
        "kernel": platform.release(),
        "python": platform.python_version(),
        "libc": " ".join(platform.libc_ver()),
        "started_utc": datetime.now(UTC).isoformat(),
        "rounds": opt.rounds,
        "warmups": opt.warmups,
        "samples": [],
    }
    opt.out.parent.mkdir(exist_ok=True, parents=True)
    partial = opt.out.with_name(opt.out.name + ".partial")
    with (
        tempfile.TemporaryDirectory(prefix="paired-") as tmp,
        partial.open("x", encoding="utf-8") as save,
    ):
        root = Path(tmp)
        for sub in ("project", "tmp", "node-cache", "project/.git"):
            (root / sub).mkdir()
        os.sched_setaffinity(0, {opt.control_cpu})
        try:
            for warm, count in [(True, opt.warmups), (False, opt.rounds)]:
                for i, case, pair in order(count):
                    row = {"round": i, "case": case, "order": pair}
                    for name in pair:
                        try:
                            row[name] = measure(root, cpus, fd, name, targets[name], case, i)
                        except Exception as exc:
                            exc.add_note(f"warmup={warm}, round={i}, case={case}, program={name}")
                            raise
                    if not warm:
                        data["samples"].append(row)
                        save.write(json.dumps(row, allow_nan=False) + "\n")
                        save.flush()
                    if case == tuple(METRICS)[(i - 1) % len(METRICS)]:
                        print(f"{'warmup' if warm else 'measured'}: {i + 1}/{count}", flush=True)
        finally:
            os.sched_setaffinity(0, allowed)
    for name, exe in targets.items():
        assert run.digest(exe) == meta[name]["sha256"]
    data["finished_utc"] = datetime.now(UTC).isoformat()
    rows = summarize(data)
    with opt.out.open("x", encoding="utf-8") as out:
        out.write(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n")
    partial.unlink()
    print(f"{opt.out}: {len(data['samples'])} validated pairs, {len(rows)} measurements")


def summarize(data):
    n = data["rounds"]
    if data["schema"] != 1 or data["inputs"] != inputs() or type(n) is not int or n < 2 or n % 2:
        raise ValueError("Wrong inputs or round count")
    binaries = data["programs"]
    if (
        any(binaries[k]["version"] != VERSIONS[k] for k in PROGRAMS)
        or binaries["previous"]["sha256"] == binaries["current"]["sha256"]
    ):
        raise ValueError("Missing or mismatched releases")
    cpus = data["cpus"]
    if (
        not cpus
        or (len(cpus) != 1 and cpus != data["allowed"])
        or not set(cpus) <= set(data["allowed"])
        or data["driver"] not in data["allowed"]
        or cpus == [data["driver"]]
        or data["workers"] != (run.SINGLE_WORKER if len(cpus) == 1 else {})
    ):
        raise ValueError("Wrong CPU configuration")
    observations = {}
    for (i, case, pair), row in zip(order(n), data["samples"], strict=True):
        if (row["round"], row["case"], row["order"]) != (i, case, pair):
            raise ValueError("Wrong trial or pair order")
        title, metrics = METRICS[case]
        for key, desc, unit, scale, count in metrics:
            field = f"{case}.{key}"
            entry = observations.setdefault(
                field, {"label": f"{title}: {desc} ({unit})", "previous": [], "current": []}
            )
            for name in PROGRAMS:
                values = row[name][key] if count > 1 else [row[name][key]]
                if (
                    not isinstance(values, list)
                    or len(values) != count
                    or not all(type(x) in (float, int) and math.isfinite(x) and x > 0 for x in values)
                ):
                    raise ValueError(f"Invalid observations: {field} {name}")
                entry[name].append(statistics.median(values) / scale)
        for prog in pair:
            result = row[prog]
            if case == "skills" and result["theme_ns"] < result["startup_ns"]:
                raise ValueError("Palette before first frame")
            if case == "history" and result["ack_ns"] > result["read_ns"]:
                raise ValueError("Acknowledgement after settlement")
    for record in observations.values():
        record["lower"] = sum(a > b for a, b in zip(record["previous"], record["current"], strict=True))
        for name in PROGRAMS:
            record[name] = report.describe(record[name])
        record["change_pct"] = 100 * (record["current"]["median"] / record["previous"]["median"] - 1)
    return observations


def table(rows, n):
    a, b = [v.split(" (Pi")[0] for v in VERSIONS.values()]
    lines = [f"| Measurement | {a} | {b} | Change | Lower |", "|:--|--:|--:|--:|--:|"]
    for r in rows.values():
        lines.append(
            f"| {r['label']} | {report.cell(r['previous'])} | {report.cell(r['current'])} | {r['change_pct']:+.1f}% | {r['lower']}/{n} |"
        )
    return "\n".join(lines) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--previous", type=Path)
    p.add_argument("--current", type=Path, default=run.ROOT / "out/pi-blood")
    p.add_argument("--out", type=Path)
    p.add_argument(
        "--fd",
        type=Path,
        default=os.getenv("PI_TEST_FD") or shutil.which("fd") or shutil.which("fdfind"),
    )
    p.add_argument("--cpu", default="all")
    p.add_argument("--control-cpu", type=int)
    p.add_argument("--warmups", type=int, default=2)
    p.add_argument("--rounds", type=int, default=20)
    p.add_argument("--report", type=Path)
    p.add_argument("--check", type=Path)
    p.add_argument("--json", action="store_true")
    opt = p.parse_args()
    if not __debug__:
        p.error("Run without -O")
    if opt.report:
        data = json.loads(opt.report.read_text())
        rows = summarize(data)
        text = table(rows, data["rounds"])
        if opt.check:
            if text not in opt.check.read_text():
                p.error("Markdown differs from raw measurements")
            print(f"{opt.report.name}: verified {len(data['samples'])} pairs, {len(rows)} metrics")
        else:
            print(json.dumps(rows, allow_nan=False) if opt.json else text, end="\n" if opt.json else "")
    elif not opt.previous or not opt.out or opt.control_cpu is None or not opt.fd:
        p.error("Provide --previous, --out, --fd and --control-cpu or use --report")
    else:
        run_cases(opt)


if __name__ == "__main__":
    main()
