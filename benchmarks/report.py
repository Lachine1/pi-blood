#!/usr/bin/env python3
"""Validate a complete run and reconstruct its Markdown table or JSON statistics."""

import argparse
import hashlib
import json
import math
import statistics
from pathlib import Path

from run import (
    GEOMETRIES,
    PACED,
    PORT_VERSION,
    PROGRAMS,
    RAPID,
    REF_VERSION,
    ROOT,
    SINGLE_WORKER,
    STATE_CALLS,
    WORKLOADS,
    digest,
    plan,
)

# Raw fields, display names, unit divisors and samples per application instance.
CLI = (
    ("wall_ns", "elapsed", "ms", 1_000_000, 1),
    ("cpu_ms", "CPU time", "ms", 1, 1),
)
TUI = (
    ("startup_ns", "first frame", "ms", 1_000_000, 1),
    ("idle_rss_kib", "idle RSS", "MiB", 1024, 1),
    ("paced_ns", "paced key", "ms", 1_000_000, len(PACED)),
    ("rapid_ns", "back-to-back key", "ms", 1_000_000, len(RAPID)),
    ("paste_ns", "Unicode paste", "ms", 1_000_000, 1),
    ("resize_ns", "resize", "ms", 1_000_000, len(GEOMETRIES)),
    ("read_ns", "Enter to reply", "ms", 1_000_000, 1),
    ("after_rss_kib", "post-reply RSS", "MiB", 1024, 1),
    ("pty_bytes", "terminal output", "KiB", 1024, 1),
)
METRICS = {
    "version": ("`--version`", CLI),
    "print": ("`-p` read", CLI),
    "rpc": (
        "RPC",
        (
            ("first_state_ns", "launch to state", "ms", 1_000_000, 1),
            ("state_ns", "warm state", "µs", 1000, STATE_CALLS),
            ("read_ns", "prompt to settled", "ms", 1_000_000, 1),
        ),
    ),
    "fullscreen": ("Fullscreen", TUI),
    "regular": ("Inline", TUI),
}


ARCHIVED_PORTS = tuple(f"pi-blood {tag} (Pi v1.12.0)" for tag in ("0.1.1", "0.1.2", "0.1.3"))


def checked_runner(version):
    # These releases use the same code apart from the expected --version
    # line. Recreate that single line to verify archived samples without Git.
    source = (ROOT / "benchmarks/run.py").read_bytes()
    pin = f'PORT_VERSION = "{PORT_VERSION}"\n'.encode()
    if source.count(pin) != 1:
        raise ValueError("Missing runner version pin")
    original = source.replace(pin, f'PORT_VERSION = "{version}"\n'.encode(), 1)
    return hashlib.sha256(original).hexdigest()


def validate(data, check_hashes=False):
    n = data["rounds"]
    if data["schema"] != 2 or type(n) is not int or n < 2 or n % 2:
        raise ValueError("Expected schema 2 and a positive, even round count")
    if len(data["samples"]) != n * len(WORKLOADS):
        raise ValueError("Incomplete or duplicated run")
    env = data["environment"]
    if env["pi"] != REF_VERSION or env["blood"] not in (*ARCHIVED_PORTS, PORT_VERSION):
        raise ValueError("Unexpected versions")
    apps, control = data["app_cpus"], data["control_cpu"]
    allowed = env["logical_cpus_allowed"]
    if control not in allowed or not apps or not set(apps) <= set(allowed) or apps == [control]:
        raise ValueError("Invalid application or control CPU")
    if len(apps) != 1 and apps != allowed:
        raise ValueError("Unexpected application CPU mask")
    if data["worker_overrides"] != (SINGLE_WORKER if len(apps) == 1 else {}):
        raise ValueError("Unexpected worker configuration")
    if check_hashes:
        if checked_runner(env["blood"]) != env["runner_sha256"]:
            raise ValueError("Source differs from measured input: run.py")
        inputs = {
            "test_fixture_sha256": ROOT / "tests/render_compare.py",
            "rpc_fixture_sha256": ROOT / "tests/control.py",
            "pty_fixture_sha256": ROOT / "tests/term.py",
        }
        for field, path in inputs.items():
            if digest(path) != env[field]:
                raise ValueError(f"Source differs from measured input: {path.name}")
    for row, (i, case, order) in zip(data["samples"], plan(n), strict=True):
        if (row["round"], row["case"], row["order"]) != (i, case, list(order)):
            raise ValueError(f"Wrong trial or execution order at {case} {i}")
        for program in PROGRAMS:
            for key, _, _, _, count in METRICS[case][1]:
                value = row[program][key]
                seq = [value] if count == 1 else value
                if not isinstance(seq, list) or len(seq) != count:
                    raise ValueError(f"Missing events in {case} {i}: {program}.{key}")
                if not all(type(x) in (int, float) and math.isfinite(x) and x > 0 for x in seq):
                    raise ValueError(f"Invalid value in {case} {i}: {program}.{key}")


def describe(observations):
    q1, median, q3 = statistics.quantiles(observations, n=4, method="inclusive")
    return {"q1": q1, "median": median, "q3": q3}


def summarize(data, check_hashes=False):
    validate(data, check_hashes)
    summary = {}
    for case, (name, metrics) in METRICS.items():
        trials = [row for row in data["samples"] if row["case"] == case]
        for key, title, unit, scale, count in metrics:
            row = {
                "label": f"{name}: {title}",
                "unit": unit,
                "pairs": len(trials),
                "events_per_process": count,
            }
            series = {}
            for program in PROGRAMS:
                values = [trial[program][key] for trial in trials]
                # Keys within one session share scheduler state. Don't count
                # each as an independent process or mix workloads together.
                series[program] = [(statistics.median(v) if count > 1 else v) / scale for v in values]
                row[program] = describe(series[program])
            p, b = row["pi"]["median"], row["blood"]["median"]
            row["pi_over_blood"] = p / b
            row["change_pct"] = 100 * (b / p - 1)
            row["blood_lower"] = sum(
                bv < pv for pv, bv in zip(series["pi"], series["blood"], strict=True)
            )
            summary[f"{case}.{key}"] = row
    return summary


def cell(stats):
    return f"{stats['median']:.2f} [{stats['q1']:.2f}–{stats['q3']:.2f}]"


def table(rows, version):
    label = version.split(" (Pi ", 1)[0]
    lines = [
        f"| Measurement | Pi {REF_VERSION} | {label} | Change | Blood lower |",
        "|:--|--:|--:|--:|--:|",
    ]
    for r in rows.values():
        lines.append(
            f"| {r['label']} ({r['unit']}) | {cell(r['pi'])} | {cell(r['blood'])} | "
            f"{r['change_pct']:+,.1f}% | {r['blood_lower']}/{r['pairs']} |"
        )
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", type=Path)
    parser.add_argument("--check-inputs", action="store_true", help="Match runner and fixture hashes")
    fmt = parser.add_mutually_exclusive_group()
    fmt.add_argument(
        "--json", action="store_true", help="Include unrounded statistics and median ratios"
    )
    fmt.add_argument("--check", type=Path, help="Check that the document contains this exact table")
    opt = parser.parse_args()
    try:
        data = json.loads(opt.samples.read_text(encoding="utf-8"))
        stats = summarize(data, opt.check_inputs)
        markdown = table(stats, data["environment"]["blood"])
        if opt.check:
            if opt.check.read_text(encoding="utf-8").count(markdown) != 1:
                raise ValueError(f"Missing, duplicated or stale results table in {opt.check}")
            print(f"{opt.samples.name}: verified {len(data['samples'])} pairs, {len(stats)} metrics")
        elif opt.json:
            print(json.dumps(stats, indent=2, allow_nan=False))
        else:
            print(markdown, end="")
    except (OSError, TypeError, KeyError, ValueError, RecursionError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
