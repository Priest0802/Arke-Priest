"""Portable checks only: never creates accounts or runs a transfer."""
import copy
import unittest

import hosted_transfer_child as child
import transfer_benchmark as harness


class EnvironmentBoundary(unittest.TestCase):
    def setUp(self):
        self.env = child.expected_environment(r"C:\Windows", r"D:\scratch\work",
                                              "ArkeBench_test", "VM", "github_123")

    def test_exact_names_and_values_and_windows_case(self):
        child.verify_environment({k.lower(): v for k, v in self.env.items()}, self.env)

    def test_home_drive_and_path_exactly_synthetic_scratch(self):
        self.assertEqual(self.env["HOMEDRIVE"], "D:")
        self.assertEqual(self.env["HOMEPATH"], r"\scratch\work")
        self.assertEqual(self.env["HOMEDRIVE"] + self.env["HOMEPATH"], self.env["TEMP"])
        with self.assertRaises(ValueError):
            child.verify_environment({**self.env, "HOMEPATH": r"\Users\Host"}, self.env)
        with self.assertRaises(ValueError):
            child.expected_environment(r"C:\Windows", r"\\server\share\work", "test", "vm", "")

    def test_any_unexpected_name_rejected_including_unrecognized_secret(self):
        for name in ("GH_TOKEN", "CUSTOM_API_KEY", "USERPROFILE", "GITHUB_ENV", "PSModulePath", "UNEXPECTED"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                child.verify_environment({**self.env, name: "synthetic"}, self.env)

    def test_missing_changed_and_duplicate_names_rejected(self):
        for altered in ({k: v for k, v in self.env.items() if k != "TEMP"},
                        {**self.env, "TEMP": r"C:\Users\Host"},
                        {**self.env, "temp": self.env["TEMP"]}):
            with self.assertRaises(ValueError):
                child.verify_environment(altered, self.env)

    def test_bad_tracking_rejected(self):
        with self.assertRaises(ValueError):
            child.expected_environment(r"C:\Windows", r"D:\work", "test", "vm", "x\nvalue")


class PublicReportBoundary(unittest.TestCase):
    def setUp(self):
        self.a, self.b = "a" * 64, "b" * 64
        rows = []
        for i, (work, (size, files)) in enumerate(child.WORKLOADS.items()):
            for j, variant in enumerate(("candidate", "baseline", "native")):
                rows.append(dict(kind="copy", variant=variant, backend="ifileoperation" if variant == "native" else "arke",
                                 workload=work, cache="as-generated", trial=0, seed=0x41524B45,
                                 bytes=size, files=files, fixture="trial-" + f"{i*3+j:032x}",
                                 source_manifest_sha256=f"{i:064x}", schema=1, mode="copy", outcome="done", error=None,
                                 elapsed_seconds=0.6+j*.1, cpu_seconds=0.2, sampled_peak_working_set_bytes=1024,
                                 sampled_peak_commit_bytes=2048, cancel_latency_seconds=None, cancel_trigger=None,
                                 engine_paths=[] if variant == "native" else ["fast copy"], integrity=True))
        self.data = {"proof": child.PROOF.copy(), "report": {
            "manifest": dict(schema=1, candidate_commit=child.BASE, baseline_commit=child.UPSTREAM,
                             candidate_exe_sha256=self.a, baseline_exe_sha256=self.b, platform="Windows-2025Server-10.0.26100",
                             python="3.13.2", cpu_count=4, token_elevated=False, cache="as-generated", workload="all",
                             repeats=1, cancel_trials=0),
            "rows": rows,
            "summary": {**harness.aggregate(rows, 1), "planned": 9, "attempted": 9, "stopped": None, "complete": True}}}

    def validate(self, data):
        return child.validate_report(data, self.a, self.b, harness.aggregate)

    def test_completed_matching_report_and_no_fixture_ids(self):
        result = self.validate(self.data)
        self.assertEqual(len(result["rows"]), 9)
        self.assertNotIn("platform", result["manifest"])
        self.assertEqual(len(result["summary"]["comparisons"]), 6)
        self.assertTrue(all("fixture" not in row for row in result["rows"]))
        self.assertTrue(all(c["gate"] == "SMOKE_ONLY_P95_DESCRIPTIVE" for c in result["summary"]["comparisons"]))

    def test_reject_unexpected_nested_output_and_unknown_engine(self):
        mutations = [
            lambda d: d["report"]["manifest"].update(secret="synthetic"),
            lambda d: d["report"]["rows"][0].update(error="synthetic path"),
            lambda d: d["report"]["rows"][0].update(engine_paths=["copy engine (admin)"]),
            lambda d: d["report"]["summary"]["comparisons"][0].update(secret="synthetic"),
            lambda d: d["report"]["summary"]["groups"]["large/as-generated/native"].update(extra="synthetic"),
        ]
        for mutate in mutations:
            bad = copy.deepcopy(self.data)
            mutate(bad)
            with self.assertRaises(ValueError):
                self.validate(bad)

    def test_reject_unmatched_or_wrong_binary_or_elevated(self):
        mutations = [
            lambda d: d["report"]["rows"][0].update(source_manifest_sha256="f"*64),
            lambda d: d["report"]["manifest"].update(candidate_exe_sha256="f"*64),
            lambda d: d["report"]["manifest"].update(token_elevated=True),
            lambda d: d["proof"].update(medium_integrity=False),
            lambda d: d["report"]["rows"][0].update(elapsed_seconds=float("inf")),
            lambda d: d["report"]["rows"][0].update(integrity=False),
        ]
        for mutate in mutations:
            bad = copy.deepcopy(self.data)
            mutate(bad)
            with self.assertRaises(ValueError):
                self.validate(bad)

    def test_duplicate_keys_and_nonfinite_json_rejected(self):
        for raw in ('{"a":1,"a":2}', '{"a":NaN}'):
            with self.assertRaises(ValueError):
                child.bounded_json(raw)


if __name__ == "__main__":
    unittest.main()
