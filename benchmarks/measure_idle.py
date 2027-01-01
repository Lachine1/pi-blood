#!/usr/bin/env python3
"""Linux PTY idle cost, before and after a real tool call. No live model or caller settings."""

import argparse
import json
import math
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import termios
from pathlib import Path
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from idle import idle
from run import (
    PORT_VERSION,
    PROMPT,
    SINGLE_WORKER,
    Screen,
    digest,
    endpoint,
    launch_on,
    resize,
    setup,
    system_info,
)


def window(proc, tty, seconds):
    tty.settle(1.2)
    offset = len(tty.output)
    row = idle(proc, seconds, wait=tty.settle)
    row["terminal_bytes"] = len(tty.output) - offset
    return row


def measure(work, home, exe, fd, mode, cpu, seconds, marker):
    note = f"Read from disk: {marker}\n"
    (work / "note.txt").write_text(note, encoding="utf-8")
    with endpoint(note, PROMPT) as url:
        fixture = setup(work, home, exe, mode, "dark", url, fd)
        args = fixture.start[fixture.start.index("--") + 1 :]
        fixture.env.update(SINGLE_WORKER)
        master, slave = os.openpty()
        proc = None
        try:
            resize(slave, 96, 28)
            original = termios.tcgetattr(slave)
            with launch_on({cpu}):
                proc = subprocess.Popen(
                    args, cwd=work, env=fixture.env, stdin=slave, stdout=slave, stderr=slave
                )
            tty = Screen(proc, master)
            tty.frame(0, perf_counter_ns(), b"offline", b"0.0%/128k", width=96)
            assert os.sched_getaffinity(proc.pid) == {cpu}
            assert (b"\x1b[?1049h" in tty.output) == (mode == "fullscreen")
            initial = window(proc, tty, seconds)
            tty.send(b"\x1b[200~" + PROMPT.encode() + b"\x1b[201~", PROMPT.encode())
            tty.send(b"\r", b"note.txt", marker.encode(), b"CH80.0%")
            settled = window(proc, tty, seconds)
            # After the second quiet period the process must still respond to input.
            tty.send(b"awake", b"awake\x1b[7m ")
            tty.send(b"\x03", b"\x1b[7m ")
            assert os.write(master, b"\x04") == 1
            tty.settle(0.25)
            assert proc.wait(timeout=4) == 0
            while tty.drain(0):
                pass
            assert termios.tcgetattr(slave) == original and b"\x1b[?2004l" in tty.output
            return {"initial": initial, "settled": settled}
        finally:
            if proc is not None and proc.poll() is None:
                proc.kill()
                proc.wait()
            os.close(master)
            os.close(slave)


def summary(data):
    names = data["programs"]
    for mode in ("fullscreen", "regular"):
        for name in names:
            for state in ("initial", "settled"):
                rows = [
                    item[state]
                    for item in data["samples"]
                    if item["program"] == name and item["mode"] == mode
                ]
                assert len(rows) == len(names)
                cpu = [1e11 * r["cpu_ticks"] / r["tick_hz"] / r["elapsed_ns"] for r in rows]
                csw = [1e9 * r["voluntary_switches"] / r["elapsed_ns"] for r in rows]
                print(
                    f"{mode} {name} {state}: {statistics.median(cpu):.2f}% of one CPU, "
                    f"{statistics.median(csw):.2f} voluntary switches/s (median)"
                )


def main():
    if not __debug__:
        raise SystemExit("Run without -O; terminal and protocol checks are mandatory")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=Path("out/pi-blood"))
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--before", type=Path, help="Optional earlier release or the pre-idle-fix build")
    parser.add_argument("--cpu", type=int, required=True)
    parser.add_argument("--control-cpu", type=int, required=True)
    parser.add_argument("--seconds", type=float, default=4.0)
    parser.add_argument(
        "--fd",
        type=Path,
        default=os.getenv("PI_TEST_FD") or shutil.which("fd") or shutil.which("fdfind"),
    )
    parser.add_argument("--out", type=Path, required=True)
    opt = parser.parse_args()
    mask = os.sched_getaffinity(0)
    if opt.cpu == opt.control_cpu or not {opt.cpu, opt.control_cpu} <= mask:
        parser.error(f"Choose two different CPUs from {sorted(mask)}")
    if not opt.fd or not os.access(opt.fd, os.X_OK):
        parser.error("Provide --fd /path/to/fd or fdfind")
    if not math.isfinite(opt.seconds) or opt.seconds <= 0 or opt.out.exists():
        parser.error("Use positive seconds and a new --out path")
    binary, reference, fd = (p.resolve(strict=True) for p in (opt.binary, opt.reference, opt.fd))
    programs = {"pi": reference, "blood": binary}
    if opt.before:
        programs["before"] = opt.before.resolve(strict=True)
    data = {
        "schema": 1,
        "environment": system_info(reference, binary, fd),
        "idle_script_sha256": digest(Path(__file__)),
        "cpu": opt.cpu,
        "control_cpu": opt.control_cpu,
        "seconds_per_window": opt.seconds,
        "programs": list(programs),
        "samples": [],
    }
    with tempfile.TemporaryDirectory(prefix="pi-idle-") as folder:
        root = Path(folder)
        project = root / "project"
        project.mkdir()
        clean = {"PATH": "/usr/bin:/bin", "HOME": str(root), "TMPDIR": str(root), "PI_OFFLINE": "1"}
        for name, exe in programs.items():
            if name == "pi":
                continue
            version = subprocess.check_output(
                [exe, "--version"], cwd=project, env=clean, text=True, timeout=8
            ).strip()
            if name == "before":
                assert version in ("pi-blood 0.1.1 (Pi v1.12.0)", "pi-blood 0.1.3 (Pi v1.12.0)")
                data["before_version"] = version
                data["before_sha256"] = digest(exe)
            else:
                assert version == PORT_VERSION
        os.sched_setaffinity(0, {opt.control_cpu})
        try:
            names = list(programs)
            for i in range(len(names)):
                for mode in ("fullscreen", "regular"):
                    for name in names[i:] + names[:i]:
                        slot = len(data["samples"])
                        values = measure(
                            project,
                            root / f"job-{slot}",
                            programs[name],
                            fd,
                            mode,
                            opt.cpu,
                            opt.seconds,
                            f"IDLE-FILE-{i}",
                        )
                        data["samples"].append({"mode": mode, "round": i, "program": name, **values})
                    print(f"{mode} round {i + 1}/{len(names)} passed", flush=True)
        finally:
            os.sched_setaffinity(0, mask)
    assert data["environment"]["port_sha256"] == digest(binary)
    summary(data)
    opt.out.parent.mkdir(parents=True, exist_ok=True)
    with opt.out.open("x", encoding="utf-8") as dest:
        json.dump(data, dest, indent=2, allow_nan=False)
        dest.write("\n")


if __name__ == "__main__":
    main()
