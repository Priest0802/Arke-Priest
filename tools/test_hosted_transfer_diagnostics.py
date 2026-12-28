"""Portable diagnostic/preflight regressions. No real benchmark/account runs."""
import copy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import hosted_transfer_child as child
import transfer_benchmark as harness


def started():
    d = child.new_diagnostic()
    for flag in child.FLAGS[:7]:
        d[flag] = True
    d["stage"] = "harness_exit"
    d["reason"] = "HARNESS_NONZERO_NO_REPORT"
    d["supervisor_exit_code"] = 2
    return d


def row(i, outcome="done", error=None):
    trial, workload, cache, variant = harness.schedule(1, ["large", "small", "mixed"], ["as-generated"])[i]
    r = {"kind": "copy", "variant": variant, "workload": workload, "cache": cache,
         "trial": trial, "outcome": outcome, "integrity": outcome == "done",
         "fixture": "trial-" + f"{i:032x}"}
    if error is not None:
        r["error"] = error
    return r


class Capture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        self.session = self.work / "arke-transfer-bench-abcdefgh"
        self.session.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def write_rows(self, rows, summary=True, stopped="failed/timed-out synthetic fixture retained"):
        if rows:
            (self.session / "results.jsonl").write_text(
                "\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        if summary:
            (self.session / "summary.json").write_text(json.dumps({
                "groups": {}, "comparisons": [], "cancellation": [],
                "planned": 9, "attempted": len(rows), "stopped": stopped, "complete": False
            }))

    def test_counters_native_exit_and_no_raw_private_content(self):
        r = row(1, "error", "benchmark process exited 101")
        self.write_rows([row(0), r])
        (self.session / (r["fixture"] + ".log")).write_text("private synthetic path and panic; no metrics")
        d = started()
        child.collect_progress(self.work, harness, d)
        self.assertEqual(d["reason"], "NATIVE_PROCESS_NONZERO")
        self.assertEqual(d["native_exit_code"], 101)
        self.assertEqual(d["engines"]["candidate"]["verified"], 1)
        self.assertEqual(d["engines"]["baseline"]["failed"], 1)
        self.assertEqual(d["first_failed_engine"], "baseline")
        self.assertEqual(d["first_failed_workload"], "large")
        self.assertNotIn("private", json.dumps(child.validate_diagnostic(d)))

    def test_engine_error_vs_destination_layout_without_error_text(self):
        for i, metric, expected in [(0, "error", "ENGINE_RETURNED_ERROR"), (1, "done", "DESTINATION_LAYOUT")]:
            r = row(0, "error", "transfer did not finish or unexpected destination set")
            self.write_rows([r])
            (self.session / (r["fixture"] + ".log")).write_text(
                harness.LIBTEST_RESULT_PREFIX + json.dumps({"schema": 1, "outcome": metric, "elapsed_seconds": 1.0,
                                                        "error": "C:/synthetic/secret"}))
            d = started()
            child.collect_progress(self.work, harness, d)
            self.assertEqual(d["reason"], expected)
            self.assertNotIn("secret", json.dumps(child.validate_diagnostic(d)))

    def test_sha_mismatch_and_timeout_fixed_codes(self):
        for outcome, error, reason in [("error", "size/SHA-256 mismatch: private", "SHA_MISMATCH"),
                                        ("timeout", None, "NATIVE_CHILD_TIMEOUT")]:
            self.write_rows([row(0, outcome, error)])
            d = started()
            child.collect_progress(self.work, harness, d)
            self.assertEqual(d["reason"], reason)
            self.assertNotIn("private", json.dumps(child.validate_diagnostic(d)))

    def test_preparation_failure_without_recorded_trial(self):
        self.write_rows([], stopped="insufficient space with reserved 1 GiB cushion")
        d = started()
        child.collect_progress(self.work, harness, d)
        self.assertTrue(d["summary_seen"])
        self.assertEqual(d["reason"], "DISK_RESERVE")
        self.assertTrue(all(c["recorded"] == 0 for c in d["engines"].values()))
        child.validate_diagnostic(d)

    def test_reject_invalid_schedule_and_multiple_sessions(self):
        self.write_rows([row(1)])
        with self.assertRaises(ValueError):
            child.collect_progress(self.work, harness, started())
        (self.work / "arke-transfer-bench-ijklmnop").mkdir()
        with self.assertRaises(ValueError):
            child.collect_progress(self.work, harness, started())

    def test_reject_unknown_fields_values_flags_or_impossible_counts(self):
        good = child.new_diagnostic()
        child.validate_diagnostic(good)
        mutations = [
            lambda d: d.update(raw_error="secret"),
            lambda d: d.update(reason="C:/private"),
            lambda d: d.update(token_verified=True),
            lambda d: d.update(supervisor_exit_code="101"),
            lambda d: d["engines"]["candidate"].update(recorded=4, verified=4),
            lambda d: d["engines"]["candidate"].update(recorded=1, failed=1),
        ]
        for mutate in mutations:
            d = copy.deepcopy(good)
            mutate(d)
            with self.assertRaises(ValueError):
                child.validate_diagnostic(d)


class Preflight(unittest.TestCase):
    def test_tiny_work_fixture_cleanup(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            with patch.object(harness, "require_disposable_windows", return_value=work.resolve()),                     patch.object(child.shutil, "disk_usage", return_value=type("Space", (), {"free": 9 << 30})()):
                child.fixture_preflight(work, harness, child.new_diagnostic())
            self.assertEqual(list(work.iterdir()), [])

    def test_discovery_pass_wrong_output_and_timeout(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            expected = "windows::fileops::transfer_bench::measure_disposable_transfer: test\n"
            def fake_run(*args, **kw):
                kw["stdout"].write(expected.encode())
                return subprocess.CompletedProcess(args, 0)
            d = child.new_diagnostic()
            with patch.object(child.subprocess, "run", side_effect=fake_run):
                child.discover_standard(work / "fake.exe", "candidate", work, d)
            (work / "private-discovery-candidate.log").unlink()
            with patch.object(child.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
                with self.assertRaises(ValueError):
                    child.discover_standard(work / "fake.exe", "candidate", work, d)
            self.assertEqual(d["reason"], "DISCOVERY_NONZERO")
            (work / "private-discovery-candidate.log").unlink()
            with patch.object(child.subprocess, "run", side_effect=subprocess.TimeoutExpired([], 20)):
                with self.assertRaises(subprocess.TimeoutExpired):
                    child.discover_standard(work / "fake.exe", "candidate", work, d)
            self.assertEqual(d["reason"], "DISCOVERY_TIMEOUT")


if __name__ == "__main__":
    unittest.main()
