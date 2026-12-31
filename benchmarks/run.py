#!/usr/bin/env python3
"""Compare two real Pi applications. Linux, Python 3.11+, no account or hosted API.

Exercise each binary sequentially and validate all samples, including warmups.
The test provider listens on loopback only. The PTY timer sees complete application
frames, not GUI refreshes or tmux polling. Report code is in report.py.
"""

import argparse
import hashlib
import json
import os
import platform
import random
import re
import resource
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import time
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter_ns as clock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from control import Rpc
from render_compare import endpoint, setup
from term import resize

PROGRAMS = ("pi", "blood")
WORKLOADS = ("version", "print", "rpc", "fullscreen", "regular")
GEOMETRIES = ((72, 21), (110, 33), (62, 20), (96, 28))
PACED = "Read"
RAPID = " the note"
PASTE = " 猫 🧪"
PROMPT = PACED + RAPID + PASTE
STATE_CALLS = 32
SINGLE_WORKER = {"BLOOD_JOBS": "1", "UV_THREADPOOL_SIZE": "1", "OMP_NUM_THREADS": "1"}
TIMEOUT = 10
SYNC_END = b"\x1b[?2026l"
REF_VERSION = "1.12.0"
PORT_VERSION = "pi-blood 0.1.1 (Pi v1.12.0)"


def plan(rounds):
    # Rotate cases and balance which program goes first within each workload.
    for trial in range(rounds):
        offset = trial % len(WORKLOADS)
        for case in WORKLOADS[offset:] + WORKLOADS[:offset]:
            reverse = (trial + WORKLOADS.index(case)) % 2
            yield trial, case, PROGRAMS[::-1] if reverse else PROGRAMS


def cpu_ms():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return (r.ru_utime + r.ru_stime) * 1e3


def rss_kib(proc):
    # Read a live process, not ru_maxrss inherited from the Python parent.
    with Path(f"/proc/{proc.pid}/smaps_rollup").open(encoding="ascii") as smaps:
        for line in smaps:
            if line.startswith("Rss:"):
                key, amount, unit = line.split()
                assert key == "Rss:" and unit == "kB" and int(amount) > 0
                return int(amount)
    raise RuntimeError("Linux smaps_rollup is required for RSS")


@contextmanager
def launch_on(cpus):
    # Linux affinity is per thread. The already-running HTTP server stays on
    # the control CPU. Restore the driver there immediately after spawning.
    old = os.sched_getaffinity(0)
    os.sched_setaffinity(0, cpus)
    try:
        yield
    finally:
        os.sched_setaffinity(0, old)


def measure_cli(args, cwd, env, cpus, expected):
    # Output is smaller than a pipe. A pidfd avoids both polling and artificial
    # sleeps in subprocess.wait(timeout=...) on short commands.
    before = cpu_ms()
    with launch_on(cpus):
        start = clock()
        p = subprocess.Popen(
            args,
            env=env,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    try:
        pidfd = os.pidfd_open(p.pid)
        try:
            if not select.select([pidfd], [], [], TIMEOUT)[0]:
                raise TimeoutError("CLI did not exit")
            end = clock()
        finally:
            os.close(pidfd)
        out, err = p.communicate(timeout=TIMEOUT)
        assert p.returncode == 0 and out == expected, (p.returncode, out[:220], err[-220:])
        return {"wall_ns": end - start, "cpu_ms": round(cpu_ms() - before, 4)}
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()


def measure_rpc(args, work, env, cpus, note):
    with launch_on(cpus):
        start = clock()
        rpc = Rpc(args, work, env)
    with rpc:
        state = rpc.command("get_state")
        ready = clock()
        assert state["messageCount"] == 0 and not state["isStreaming"]
        assert state["model"]["id"] == "offline" and os.sched_getaffinity(rpc.p.pid) == cpus
        durations = []
        for _ in range(STATE_CALLS):
            t = clock()
            state = rpc.command("get_state")
            durations.append(clock() - t)
            assert state["messageCount"] == 0 and not state["isStreaming"]
        t = clock()
        ack = rpc.command("prompt", message=PROMPT)
        assert ack["disposition"] == "started"
        finished = rpc.wait("agent_settled")
        turn = clock() - t
        assert finished["aborted"] is False
        assert rpc.command("get_last_assistant_text")["text"] == note.strip()
        kinds = [x["type"] for x in rpc.history]
        assert kinds.count("tool_execution_end") == 1 and kinds.count("agent_settled") == 1
        return {"first_state_ns": ready - start, "state_ns": durations, "read_ns": turn}


class Screen:
    """Read synchronized ANSI frames from an actual PTY. No fixed capture interval."""

    def __init__(self, proc, master):
        self.proc = proc
        self.master = master
        self.output = bytearray()
        self.answers = 0

    def drain(self, timeout):
        if not select.select([self.master], [], [], timeout)[0]:
            return False
        block = os.read(self.master, 65536)
        self.arrival = clock()
        if not block:
            raise EOFError("unexpected PTY end")
        self.output.extend(block)
        if len(self.output) > 2_000_000:
            raise ValueError("unexpected PTY output volume")
        # Answer every primary device attributes query, including those split
        # across reads. Otherwise Pi waits for a terminal capability timeout.
        queries = self.output.count(b"\x1b[c")
        if queries > self.answers:
            reply = b"\x1b[?1;2c" * (queries - self.answers)
            assert os.write(self.master, reply) == len(reply)
            self.answers = queries
        return True

    def frame(self, offset, start, *marks, width=None):
        # A stale marker from a preceding key/width never satisfies a new wait.
        # When shrinking, the old, longer rule contains the new one as a substring.
        bar = "─".encode()
        rule = re.compile(b"(?<!" + bar + b")" + bar * width + b"(?!" + bar + b")") if width else None
        deadline = time.monotonic() + TIMEOUT
        while time.monotonic() < deadline:
            if not self.drain(0.25):
                if self.proc.poll() is not None:
                    break
                continue
            end = self.output.rfind(SYNC_END, offset)
            if (
                end >= offset
                and all(self.output.find(m, offset, end) >= 0 for m in marks)
                and (rule is None or rule.search(self.output, offset, end))
            ):
                return self.arrival - start
        raise AssertionError((marks, self.proc.poll(), bytes(self.output[offset:][-400:])))

    def send(self, data, *marks):
        offset = len(self.output)
        start = clock()
        assert os.write(self.master, data) == len(data)
        return self.frame(offset, start, *marks)

    def settle(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.drain(max(0, end - time.monotonic()))


def measure_terminal(args, work, env, cpus, mode, marker, pauses):
    master, slave = os.openpty()
    proc = None
    try:
        resize(slave, 96, 28)
        orig = termios.tcgetattr(slave)
        with launch_on(cpus):
            start = clock()
            proc = subprocess.Popen(args, env=env, cwd=work, stdin=slave, stdout=slave, stderr=slave)
        tty = Screen(proc, master)
        ready = tty.frame(0, start, b"Press ctrl+o", b"0.0%/128k", b"offline", width=96)
        assert (b"\x1b[?1049h" in tty.output) == (mode == "fullscreen")
        assert b"\x1b[?2004h" in tty.output and not termios.tcgetattr(slave)[3] & termios.ICANON
        assert os.sched_getaffinity(proc.pid) == cpus
        tty.settle(0.18)
        sample = {"startup_ns": ready, "idle_rss_kib": rss_kib(proc), "da1_answers": tty.answers}
        draft = b""
        for segment, field, delay in [(PACED, "paced_ns", 0.06), (RAPID, "rapid_ns", 0)]:
            latencies = []
            for c in segment.encode():
                if delay:
                    tty.settle(delay)
                draft += bytes([c])
                latencies.append(tty.send(bytes([c]), draft + b"\x1b[7m "))
            sample[field] = latencies
        tty.settle(0.06)
        draft += PASTE.encode()
        sample["paste_ns"] = tty.send(b"\x1b[200~" + PASTE.encode() + b"\x1b[201~", draft + b"\x1b[7m ")
        sample["resize_ns"] = []
        for (w, h), pause in zip(GEOMETRIES, pauses, strict=True):
            tty.settle(pause / 1000)
            offset = len(tty.output)
            start = clock()
            resize(slave, w, h)
            # This PTY slave isn't the foreground terminal of a login shell.
            os.kill(proc.pid, signal.SIGWINCH)
            sample["resize_ns"].append(tty.frame(offset, start, draft, width=w))
        tty.settle(0.07)
        sample["read_ns"] = tty.send(b"\r", b"note.txt", marker.encode(), b"CH80.0%")
        tty.settle(0.12)
        sample["after_rss_kib"] = rss_kib(proc)
        sample["pty_bytes"] = len(tty.output)
        assert os.write(master, b"\x04") == 1
        deadline = time.monotonic() + TIMEOUT
        while proc.poll() is None and time.monotonic() < deadline:
            tty.drain(0.02)
        while tty.drain(0):
            pass
        assert proc.returncode == 0 and termios.tcgetattr(slave) == orig
        assert b"\x1b[?2004l" in tty.output and b"\x1b[?25h" in tty.output
        assert (b"\x1b[?1049l" in tty.output) == (mode == "fullscreen")
        return sample
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait()
        os.close(slave)
        os.close(master)


def sample(root, cpus, fd, program, binary, case, index, pauses):
    work = root / "project"
    marker = f"FILE-OK-{index:04}"
    note = f"# Reading\n\n- **Important**: check this file.\n- Quoted: 猫 🧪\n\n{marker}\n"
    (work / "note.txt").write_text(note, encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="run-", dir=root) as job:
        envdir = Path(job) / "app"
        provider = nullcontext("http://127.0.0.1:1/v1") if case == "version" else endpoint(note, PROMPT)
        with provider as url:
            # Reuse the exact isolated profile and model from the parity suite,
            # but spawn the argv directly. No tmux, shell or npx in the timer.
            mode = "regular" if case == "regular" else "fullscreen"
            fixture = setup(work, envdir, binary, mode, "dark", url, fd)
            args = fixture.start[fixture.start.index("--") + 1 :]
            env = fixture.env
            env.update(
                NODE_COMPILE_CACHE=str(root / "node-cache"),
                TMPDIR=str(root / "tmp"),
            )
            if len(cpus) == 1:
                env.update(SINGLE_WORKER)
            if case == "version":
                version = REF_VERSION if program == "pi" else PORT_VERSION
                return measure_cli(
                    [str(binary), "--version"], work, env, cpus, (version + "\n").encode()
                )
            if case == "print":
                return measure_cli([*args, "-p", PROMPT], work, env, cpus, note.encode())
            if case == "rpc":
                return measure_rpc(args, work, env, cpus, note)
            return measure_terminal(args, work, env, cpus, case, marker, pauses)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def system_info(reference, binary, fd):
    pkg = next(d for d in reference.parents if d.name == "pi-coding-agent")
    manifest = json.loads((pkg / "package.json").read_text())
    assert manifest["name"] == "@earendil-works/pi-coding-agent" and manifest["version"] == REF_VERSION
    assert reference == pkg / manifest["bin"]["pi"]
    model = next(
        x.split(":", 1)[-1].strip()
        for x in Path("/proc/cpuinfo").read_text().splitlines()
        if x.startswith(("model name", "Hardware"))
    )
    node = shutil.which("node", path="/usr/bin:/bin")
    assert node, "The isolated comparator needs node in /usr/bin or /bin"
    return {
        "kernel": platform.release(),
        "arch": platform.machine(),
        "libc": " ".join(platform.libc_ver()),
        "cpu": model,
        "logical_cpus_allowed": sorted(os.sched_getaffinity(0)),
        "python": platform.python_version(),
        "node": subprocess.check_output([node, "--version"], text=True).strip(),
        "fd": subprocess.check_output([fd, "--version"], text=True).strip(),
        "pi": REF_VERSION,
        "blood": PORT_VERSION,
        "port_sha256": digest(binary),
        "port_bytes": binary.stat().st_size,
        "pi_package_json_sha256": digest(pkg / "package.json"),
        "pi_entry_sha256": digest(reference),
        "rpc_fixture_sha256": digest(ROOT / "tests/control.py"),
        "pty_fixture_sha256": digest(ROOT / "tests/term.py"),
        "test_fixture_sha256": digest(ROOT / "tests/render_compare.py"),
        "runner_sha256": digest(Path(__file__)),
    }


def main():
    if not __debug__:
        raise SystemExit("Run without -O: all protocol checks are mandatory")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=ROOT / "out/pi-blood")
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument(
        "--fd",
        type=Path,
        default=os.getenv("PI_TEST_FD") or shutil.which("fd") or shutil.which("fdfind"),
    )
    parser.add_argument("--out", type=Path, required=True, help="New JSON file; never overwrites")
    parser.add_argument("--rounds", type=int, default=20)
    parser.add_argument("--warmups", type=int, default=2)
    parser.add_argument(
        "--cpu", default="all", help="Application CPU mask: all (default) or one logical CPU ID"
    )
    parser.add_argument(
        "--control-cpu",
        type=int,
        required=True,
        help="CPU for harness/service; distinct from a pinned application CPU",
    )
    opt = parser.parse_args()
    if not opt.fd or not os.access(opt.fd, os.X_OK):
        parser.error("Supply --fd /path/to/fd (or fdfind)")
    if opt.rounds < 2 or opt.rounds % 2 or opt.warmups < 0:
        parser.error("--rounds must be even and >=2; warmups cannot be negative")
    allowed = os.sched_getaffinity(0)
    if opt.cpu != "all" and not opt.cpu.isdecimal():
        parser.error("--cpu must be all or a logical CPU ID")
    cpus = allowed if opt.cpu == "all" else {int(opt.cpu)}
    if opt.control_cpu not in allowed or not cpus <= allowed or cpus == {opt.control_cpu}:
        parser.error(f"Choose distinct --cpu and --control-cpu values from {sorted(allowed)}")
    reference = opt.reference.resolve(strict=True)
    binary = opt.binary.resolve(strict=True)
    fd = opt.fd.resolve(strict=True)
    targets = {"pi": reference, "blood": binary}
    data = {
        "schema": 2,
        "environment": system_info(reference, binary, fd),
        "app_cpus": sorted(cpus),
        "worker_overrides": SINGLE_WORKER if len(cpus) == 1 else {},
        "control_cpu": opt.control_cpu,
        "rounds": opt.rounds,
        "discarded_rounds": opt.warmups,
        "started_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "samples": [],
    }
    partial = opt.out.with_name(opt.out.name + ".partial")
    if opt.out.exists():
        parser.error("Choose a new --out path")
    opt.out.parent.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory(prefix="pi-bench-") as directory,
        partial.open("x", encoding="utf-8") as checkpoint,
    ):
        root = Path(directory)
        for sub in ("project", "tmp", "node-cache"):
            (root / sub).mkdir()
        os.sched_setaffinity(0, {opt.control_cpu})
        try:
            phases = ((True, opt.warmups), (False, opt.rounds))
            for warm, count in phases:
                for index, case, order in plan(count):
                    rng = random.Random(531 + index)
                    pauses = [rng.randint(24, 122) for _ in GEOMETRIES]
                    trial = {"round": index, "case": case, "order": list(order)}
                    if case in ("regular", "fullscreen"):
                        trial["resize_pauses_ms"] = pauses
                    for name in order:
                        try:
                            trial[name] = sample(
                                root, cpus, fd, name, targets[name], case, index, pauses
                            )
                        except Exception as exc:
                            exc.add_note(f"warmup={warm}, round={index}, case={case}, program={name}")
                            raise
                    if not warm:
                        data["samples"].append(trial)
                        checkpoint.write(json.dumps(trial, allow_nan=False) + "\n")
                        checkpoint.flush()
                    if case == WORKLOADS[(index - 1) % len(WORKLOADS)]:
                        label = "warmup" if warm else "measured"
                        print(f"{label}: {index + 1}/{count} paired rounds passed", flush=True)
            data["node_compile_cache_used"] = any(p.is_file() for p in (root / "node-cache").rglob("*"))
            data["finished_utc"] = datetime.now(UTC).isoformat(timespec="seconds")
            assert len(data["samples"]) == opt.rounds * len(WORKLOADS)
            assert digest(binary) == data["environment"]["port_sha256"]
        finally:
            os.sched_setaffinity(0, allowed)
    with opt.out.open("x", encoding="utf-8") as dest:
        json.dump(data, dest, indent=2, allow_nan=False)
        dest.write("\n")
    partial.unlink()
    print(f"Saved {len(data['samples'])} validated pairs to {opt.out}")


if __name__ == "__main__":
    main()
