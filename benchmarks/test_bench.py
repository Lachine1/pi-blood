"""Offline controls for the benchmark. These never start or time either CLI."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

import report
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
        for version in ("0.1.1", "0.1.2"):
            for profile in ("default", "single"):
                with self.subTest(version=version, profile=profile):
                    raw = json.loads((root / f"{version}-{profile}.json").read_text())
                    stats = report.summarize(raw, check_hashes=True)
                    self.assertEqual(len(stats), 25)
                    table = report.table(stats, raw["environment"]["blood"])
                    self.assertIn(f"| pi-blood {version} |", table.splitlines()[0])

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


if __name__ == "__main__":
    unittest.main()
