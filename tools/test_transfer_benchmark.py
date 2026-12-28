"""Portable tests of the benchmark runner; never launch any Windows program."""
from pathlib import Path
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import transfer_benchmark as b


class Fixtures(unittest.TestCase):
    def setUp(self):
        self.guard = tempfile.TemporaryDirectory(prefix="arke-bench-unit-")
        self.root = Path(self.guard.name)

    def tearDown(self):
        self.guard.cleanup()

    def test_elevated_token_refuses_timing_before_fixture_creation(self):
        with patch.object(b.os, "name", "nt"), patch.dict(b.os.environ, {b.CONFIRM: "YES"}), \
                patch.object(b, "windows_admin_token", return_value=True):
            with self.assertRaisesRegex(SystemExit, "Elevated token"):
                b.require_disposable_windows()

    def test_workload_caps_and_data_shape(self):
        expected = {"large": 1, "small": 8192, "mixed": 2185, "cancel": 2}
        for name, count in expected.items():
            specs = b.workload(name)
            b.validate_spec(specs)
            self.assertEqual(len(specs), count)
            self.assertLessEqual(sum(s.size for s in specs), b.MAX_BYTES)
        with self.assertRaises(ValueError):
            b.validate_spec([b.Spec("../outside", 5)])
        with self.assertRaises(ValueError):
            b.validate_spec([b.Spec("too-big", b.MAX_BYTES + 1)])

    def test_deterministic_sha256_and_exact_inventory(self):
        a, c = self.root / "a", self.root / "c"
        a.mkdir()
        c.mkdir()
        specs = [b.Spec("x.bin", 64), b.Spec("nested/y.bin", 107)]
        manifest, dirs = b.make_fixture(a, specs, 123)
        self.assertEqual(b.make_fixture(c, specs, 123), (manifest, dirs))
        b.validate_complete(c, manifest, dirs)
        (c / "extra.bin").write_bytes(b"x")
        with self.assertRaises(ValueError):
            b.validate_complete(c, manifest, dirs)
        (c / "extra.bin").unlink()
        (c / "x.bin").write_bytes(b"m" * 64)
        with self.assertRaises(ValueError):
            b.validate_complete(c, manifest, dirs)

    def test_cancel_partial_integrity(self):
        source, dest = self.root / "source", self.root / "dest"
        source.mkdir()
        dest.mkdir()
        manifest, dirs = b.make_fixture(source, [b.Spec("x.bin", 100), b.Spec("y.bin", 50)], 9)
        (dest / "x.bin").write_bytes((source / "x.bin").read_bytes()[:10])
        shutil.copy2(source / "y.bin", dest / "y.bin")
        self.assertEqual(b.validate_cancelled(dest, source, manifest, dirs),
                         {"complete_files": 1, "partial_files": 1})
        (dest / "x.bin").write_bytes(b"wrong")
        with self.assertRaises(ValueError):
            b.validate_cancelled(dest, source, manifest, dirs)

    def test_cleanup_only_exact_owned_trial(self):
        session = self.root / "arke-transfer-bench-abc"
        session.mkdir()
        trial = session / "trial-xyz"
        trial.mkdir()
        (trial / "source").mkdir()
        (trial / "dest").mkdir()
        (trial / "source" / "x").write_bytes(b"fixture")
        (trial / b.MARKER).write_text("abc")
        sibling = session / "leave-alone"
        sibling.write_text("keep")
        with self.assertRaises(ValueError):
            b.cleanup_fixture(trial, session, "wrong")
        self.assertTrue((trial / "source" / "x").exists())
        b.cleanup_fixture(trial, session, "abc")
        self.assertFalse(trial.exists())
        self.assertEqual(sibling.read_text(), "keep")

    @unittest.skipIf(not hasattr(Path, "symlink_to"), "symlink facility unavailable")
    def test_inventory_refuses_link_and_preserves_target(self):
        folder = self.root / "fixture"
        folder.mkdir()
        target = self.root / "outside"
        target.write_text("keep")
        try:
            (folder / "link").symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("cannot make a synthetic symlink on this machine")
        with self.assertRaises(ValueError):
            b.inventory(folder)
        self.assertEqual(target.read_text(), "keep")

    def test_budget_stops_before_generation(self):
        a = self.root / "source"
        a.mkdir()
        with self.assertRaises(TimeoutError):
            b.make_fixture(a, [b.Spec("x", 1)], 1, time.monotonic() - 1)
        self.assertFalse(any(a.iterdir()))

    def test_supervisor_success_and_timeout_preservation_using_fake_child(self):
        session = self.root / "arke-transfer-bench-test"
        session.mkdir()
        specs = [b.Spec("nested/x", 31)]
        fake_exe = self.root / "unused.exe"

        def fake_child(command, **kwargs):
            env, stdout = kwargs["env"], kwargs["stdout"]
            trial = Path(env["ARKE_BENCH_FIXTURE"])
            shutil.copytree(trial / "source", trial / "dest" / "source")
            metrics = {"schema": 1, "backend": "arke", "mode": "copy", "outcome": "done",
                       "bytes": 31, "files": 1, "elapsed_seconds": .1, "cpu_seconds": .02,
                       "sampled_peak_working_set_bytes": 100, "sampled_peak_commit_bytes": 100}
            stdout.write((b.RESULT_PREFIX + json.dumps(metrics) + "\n").encode())
            return subprocess.CompletedProcess(command, 0)

        with patch.object(b, "workload", return_value=specs), patch.object(b.subprocess, "run", side_effect=fake_child):
            row = b.run_trial(session, fake_exe, "candidate", "large", "as-generated", 0,
                              time.monotonic() + 60, False)
        self.assertTrue(row["integrity"])
        self.assertFalse((session / row["fixture"]).exists())
        self.assertEqual(len(row["source_manifest_sha256"]), 64)

        with patch.object(b, "workload", return_value=specs), patch.object(
                b.subprocess, "run", side_effect=subprocess.TimeoutExpired("fake", 1)):
            row = b.run_trial(session, fake_exe, "candidate", "large", "as-generated", 1,
                              time.monotonic() + 60, False)
        self.assertEqual(row["outcome"], "timeout")
        self.assertTrue(row["stop"])
        self.assertTrue((session / row["fixture"] / "source" / "nested" / "x").exists())


class Statistics(unittest.TestCase):
    def test_matched_rotation(self):
        plan = b.schedule(3, ["large"], ["as-generated"])
        self.assertEqual([variant for _, _, _, variant in plan],
                         ["candidate", "baseline", "native", "baseline", "native", "candidate",
                          "native", "candidate", "baseline"])

    def test_parse_and_percentiles(self):
        metric = {"schema": 1, "outcome": "done", "elapsed_seconds": 2}
        self.assertEqual(b.parse_metrics("noise\n" + b.RESULT_PREFIX + json.dumps(metric)), metric)
        with self.assertRaises(ValueError):
            b.parse_metrics("")
        self.assertEqual(b.percentile([1, 2, 3, 4, 5], .95), 5)
        self.assertEqual(b.percentile(list(range(1, 21)), .95), 19)

    def test_exact_serial_libtest_nocapture_framing(self):
        metric = {"schema": 1, "outcome": "done", "elapsed_seconds": 1.0}
        payload = json.dumps(metric)
        pretty = "running 1 test\r\ntest windows::fileops::transfer_bench::measure_disposable_transfer ... " + b.RESULT_PREFIX + payload + "\r\nok\r\n"
        self.assertEqual(b.parse_metrics(pretty), metric)
        self.assertEqual(b.parse_metrics("noise\n" + b.RESULT_PREFIX + payload), metric)

    def test_reject_arbitrary_duplicate_or_malformed_framing(self):
        payload = '{"schema":1,"outcome":"done","elapsed_seconds":1}'
        bare = b.RESULT_PREFIX + payload
        framed = b.LIBTEST_RESULT_PREFIX + payload
        for invalid in (
            "arbitrary " + bare,
            "test wrong::name ... " + bare,
            bare + "\n" + framed,
            framed + "\n" + framed,
            bare + "\narbitrary " + bare,
            b.LIBTEST_RESULT_PREFIX + "{invalid",
            b.LIBTEST_RESULT_PREFIX + "[]",
            b.LIBTEST_RESULT_PREFIX + '{"schema":true,"outcome":"done","elapsed_seconds":1}',
            b.LIBTEST_RESULT_PREFIX + '{"schema":1,"outcome":"done","elapsed_seconds":true}',
            b.LIBTEST_RESULT_PREFIX + '{"schema":1,"schema":1,"outcome":"done","elapsed_seconds":1}',
            b.LIBTEST_RESULT_PREFIX + '{"schema":1,"outcome":"done","elapsed_seconds":1,"cpu_seconds":NaN}',
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                b.parse_metrics(invalid)

    def test_gate_distinguishes_smoke_regression_and_incomplete(self):
        def rows(n, candidate):
            return [{"kind": "copy", "workload": "large", "cache": "as-generated",
                     "variant": variant, "integrity": True, "outcome": "done",
                     "elapsed_seconds": seconds, "bytes": b.MIB, "files": 1,
                     "trial": i, "source_manifest_sha256": str(i)}
                    for i in range(n)
                    for variant, seconds in (("candidate", candidate), ("baseline", 1), ("native", 1))]
        smoke = b.aggregate(rows(5, 1.01), 5)
        self.assertTrue(all(c["gate"] == "SMOKE_ONLY_P95_DESCRIPTIVE" for c in smoke["comparisons"]))
        passed = b.aggregate(rows(20, 1.01), 20)
        self.assertTrue(all(c["gate"] == "PASS_PROVISIONAL_PARITY" for c in passed["comparisons"]))
        fail = b.aggregate(rows(20, 1.4), 20)
        self.assertTrue(all(c["gate"] == "INVESTIGATE_REGRESSION" for c in fail["comparisons"]))
        mismatched = rows(20, 1)
        mismatched[1]["source_manifest_sha256"] = "different"
        result = b.aggregate(mismatched, 20)
        self.assertEqual(result["comparisons"][0]["gate"], "FAIL_UNMATCHED_FIXTURES")
        one = b.aggregate(rows(1, .70), 1)
        self.assertTrue(all(c["gate"] == "SMOKE_ONLY_P95_DESCRIPTIVE" for c in one["comparisons"]))
        self.assertAlmostEqual(one["comparisons"][1]["paired_median_elapsed_reduction_percent"], 30)
        small = rows(20, .70)
        for row in small:
            row["workload"] = "small"
        target = b.aggregate(small, 20)["comparisons"][1]
        self.assertEqual(target["ambition"], "TARGET_MET")
        for row in small:
            if row["variant"] == "candidate" and row["trial"] >= 18:
                row["elapsed_seconds"] = 1.1
        self.assertEqual(b.aggregate(small, 20)["comparisons"][1]["ambition"], "NOT_ESTABLISHED")
        partial = b.aggregate(rows(2, 1), 5)
        self.assertTrue(all(c["gate"] == "INCOMPLETE" for c in partial["comparisons"]))


if __name__ == "__main__":
    unittest.main()
