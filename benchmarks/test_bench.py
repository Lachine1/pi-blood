"""Offline controls for the benchmark. These never start or time either CLI."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

import report
import revisions
from run import SYNC_END, Screen


class FrameTests(unittest.TestCase):
    def test_requires_new_complete_right_width_frame(self):
        draft = b"Read the note"
        bar = "─".encode()
        screen = Screen(None, None)
        screen.output.extend(draft + bar * 72 + SYNC_END)
        start = len(screen.output)
        blocks = iter(
            [
                draft + bar * 96 + SYNC_END,  # a 72-cell substring is not a resized frame
                draft + bar * 72 + SYNC_END[:-1],  # incomplete terminator
                SYNC_END[-1:],
            ]
        )
        arrivals = iter([10, 20, 30])

        def next_block(_):
            screen.output.extend(next(blocks))
            screen.arrival = next(arrivals)
            return True

        with patch.object(screen, "drain", next_block):
            self.assertEqual(screen.frame(start, 0, draft, width=72), 30)

    def test_stale_marker_does_not_satisfy_another_key(self):
        screen = Screen(None, None)
        screen.output.extend(b"x" + SYNC_END)
        start = len(screen.output)
        replies = iter([b"y", b"x"])

        def next_block(_):
            ch = next(replies)
            screen.output.extend(ch + SYNC_END)
            screen.arrival = 20 if ch == b"x" else 10
            return True

        with patch.object(screen, "drain", next_block):
            self.assertEqual(screen.frame(start, 0, b"x"), 20)


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((Path(__file__).parent / "results/0.1.1-default.json").read_text())
        self.terminal = next(x for x in self.data["samples"] if x["case"] == "fullscreen")

    def test_versioned_inputs(self):
        root = Path(__file__).parent / "results"
        for version in ("0.1.1", "0.1.2", "0.1.4"):
            for profile in ("default", "single"):
                with self.subTest(version=version, profile=profile):
                    raw = json.loads((root / f"{version}-{profile}.json").read_text())
                    stats = report.summarize(raw, check_hashes=True)
                    self.assertEqual(len(stats), 25)
                    table = report.table(stats, raw["environment"]["blood"])
                    self.assertIn(f"| pi-blood {version} |", table.splitlines()[0])

    def test_readmes_lead_with_upstream_pi_and_paired_results(self):
        # Native release comparisons are separate runs. Their current-version
        # medians must not be spliced into an upstream comparison.
        version = report.PORT_VERSION.split()[1]
        root = Path(__file__).resolve().parent
        raw = json.loads((root / f"results/{version}-default.json").read_text())
        self.assertEqual(raw["environment"]["blood"], report.PORT_VERSION)
        self.assertEqual(raw["app_cpus"], raw["environment"]["logical_cpus_allowed"])
        stats = report.summarize(raw, check_hashes=True)
        heading = f"| Pi {report.REF_VERSION} | pi-blood {version} |"
        doc = (root.parent / "README.md").read_text(encoding="utf-8")
        section = doc.split("\n## Performance\n", 1)[1].split("\n## ", 1)[0]
        table = section.split("\n|", 1)[1].split("\n\n", 1)[0].splitlines()
        self.assertIn(heading, table[0])
        self.assertNotIn("<details", section.split("\n|", 1)[0])
        metrics = {
            "First fullscreen frame": "fullscreen.startup_ns",
            "Launch, read a file and exit (`-p`)": "print.wall_ns",
            "Enter to file-backed reply, fullscreen": "fullscreen.read_ns",
            "Key redraw after a 60 ms pause": "fullscreen.paced_ns",
            "Key redraw immediately after a frame": "fullscreen.rapid_ns",
            "Immediate key redraw, inline mode": "regular.rapid_ns",
            "Unicode paste, fullscreen": "fullscreen.paste_ns",
            "Window resize, fullscreen": "fullscreen.resize_ns",
            "Launch to first RPC state": "rpc.first_state_ns",
            "Idle memory, configured fullscreen client": "fullscreen.idle_rss_kib",
        }
        self.assertEqual(len(table[2:]), len(metrics))
        for line in table[2:]:
            label, *cells = [cell.strip() for cell in line.strip("|").split("|")]
            row = stats[metrics.pop(label)]
            values = [f"{row[p]['median']:.2f} {row['unit']}" for p in ("pi", "blood")]
            values.extend([f"{row['change_pct']:+.1f}%", f"{row['blood_lower']}/{row['pairs']}"])
            self.assertEqual(cells, values, label)
        full = (root / "README.md").read_text(encoding="utf-8")
        self.assertIn(heading, next(line for line in full.splitlines() if line.startswith("|")))
        self.assertIn(report.table(stats, report.PORT_VERSION), full)

    def test_zero_accounting_rejects_the_entire_profile(self):
        data = json.loads((Path(__file__).parent / "rejected/0.1.4-default-zero-cpu.json").read_text())
        self.assertEqual(len(data["samples"]), data["rounds"] * len(report.WORKLOADS))
        missing = [
            s["round"] for s in data["samples"] if s["case"] == "version" and s["blood"]["cpu_ms"] == 0
        ]
        self.assertEqual(missing, [0, 14])
        with self.assertRaisesRegex(ValueError, "Invalid value in version 0: blood.cpu_ms"):
            report.summarize(data, check_hashes=True)

    def test_wrong_version_pin(self):
        self.data["environment"]["blood"] = report.PORT_VERSION
        with self.assertRaisesRegex(ValueError, "run.py"):
            report.summarize(self.data, check_hashes=True)

    def test_missing_pair(self):
        self.data["samples"].pop()
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            report.summarize(self.data)

    def test_duplicate_trial(self):
        self.data["samples"][1] = self.data["samples"][0]
        with self.assertRaisesRegex(ValueError, "order"):
            report.summarize(self.data)

    def test_wrong_program_order(self):
        self.terminal["order"].reverse()
        with self.assertRaisesRegex(ValueError, "order"):
            report.summarize(self.data)

    def test_missing_key(self):
        self.terminal["pi"]["rapid_ns"].pop()
        with self.assertRaisesRegex(ValueError, "Missing events"):
            report.summarize(self.data)

    def test_invalid_latency(self):
        for value in [0, -1, True, float("nan"), float("inf"), "0.4"]:
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Invalid value"):
                self.terminal["blood"]["paste_ns"] = value
                report.summarize(self.data)

    def test_wrong_input_digest(self):
        self.data["environment"]["runner_sha256"] = "mismatch"
        with self.assertRaisesRegex(ValueError, "run.py"):
            report.summarize(self.data, check_hashes=True)

    def test_quartiles_and_ratios(self):
        self.assertEqual(report.describe([1, 2, 4, 9, 17]), {"q1": 2, "median": 4, "q3": 9})
        for trial in self.data["samples"]:
            if trial["case"] == "fullscreen":
                trial["pi"]["paced_ns"] = [1, 2, 6, 100]
                trial["blood"]["paced_ns"] = [1, 1, 3, 100]
        metric = report.summarize(self.data)["fullscreen.paced_ns"]
        self.assertEqual(metric["pi_over_blood"], 2)
        self.assertEqual(metric["change_pct"], -50)
        self.assertEqual(metric["blood_lower"], self.data["rounds"])


class NativeReleaseTests(unittest.TestCase):
    def setUp(self):
        self.results = Path(__file__).parent / "results" / "releases"
        self.data = json.loads((self.results / "0.1.4-default.json").read_text())

    def test_completeness_and_binary_identity(self):
        for profile in ("default", "single"):
            with self.subTest(profile=profile):
                data = json.loads((self.results / f"0.1.4-{profile}.json").read_text())
                self.assertEqual(data["programs"], self.data["programs"])
                self.assertEqual(data["rounds"], 20)
                self.assertEqual(data["warmups"], 2)
                self.assertEqual(len(data["samples"]), 160)
                self.assertEqual(len(revisions.summarize(data)), 35)
                paired = json.loads((self.results.parent / f"0.1.4-{profile}.json").read_text())
                self.assertEqual(data["cpus"], paired["app_cpus"])
                self.assertEqual(
                    data["programs"]["current"]["sha256"], paired["environment"]["port_sha256"]
                )
                self.assertEqual(
                    data["programs"]["current"]["bytes"], paired["environment"]["port_bytes"]
                )

    def test_same_binary(self):
        self.data["programs"]["current"]["sha256"] = self.data["programs"]["previous"]["sha256"]
        with self.assertRaisesRegex(ValueError, "releases"):
            revisions.summarize(self.data)

    def test_changed_harness(self):
        self.data["inputs"].pop("benchmarks/revisions.py")
        with self.assertRaisesRegex(ValueError, "inputs"):
            revisions.summarize(self.data)

    def test_missing_or_reordered_samples(self):
        rows = self.data["samples"]
        with self.assertRaises(ValueError):
            revisions.summarize({**self.data, "samples": rows[:-1]})
        rows[0]["order"].reverse()
        with self.assertRaisesRegex(ValueError, "order"):
            revisions.summarize(self.data)

    def test_wrong_measurement_boundaries(self):
        skill = next(row for row in self.data["samples"] if row["case"] == "skills")
        first = skill["previous"].copy()
        skill["previous"]["theme_ns"] = first["startup_ns"] - 1
        with self.assertRaisesRegex(ValueError, "Palette"):
            revisions.summarize(self.data)
        skill["previous"] = first
        history = next(row for row in self.data["samples"] if row["case"] == "history")
        history["current"]["ack_ns"] = history["current"]["read_ns"] + 1
        with self.assertRaisesRegex(ValueError, "Acknowledgement"):
            revisions.summarize(self.data)

    def test_missing_key_or_nonfinite_sample(self):
        skill = next(row for row in self.data["samples"] if row["case"] == "skills")
        keys = skill["current"]["rapid_ns"]
        keys.pop()
        with self.assertRaisesRegex(ValueError, "Invalid observations"):
            revisions.summarize(self.data)
        keys.append(float("nan"))
        with self.assertRaisesRegex(ValueError, "Invalid observations"):
            revisions.summarize(self.data)


if __name__ == "__main__":
    unittest.main()
