"""Portable synthetic validation only: no account, native copy, or fixtures."""
import copy
import json
import os
import sys
from types import SimpleNamespace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import hosted_profile_cancel_child as child
import hosted_transfer_child as shared
import transfer_benchmark as bench
import transfer_buffer_profile as profile
from test_transfer_buffer_profile import metrics


def envelope():
    rows = [dict(**metrics(p, size=child.SIZE, cancel=True), kind="cancel", trial=i, variant=v,
                 workload=child.WORKLOAD, cache=child.CACHE, seed=0x41524B45,
                 fixture=f"trial-{j:032x}", source_manifest_sha256="c"*64,
                 integrity=True, cancel_gate="PASS", complete_files=0, partial_files=0)
            for j, (i, v, p) in enumerate(child.PLAN)]
    return {"proof": dict(shared.PROOF), "manifest": {"schema": 1,
            "candidate_source_parent": shared.BASE, "baseline_source_parent": shared.UPSTREAM,
            "candidate_exe_sha256": "a"*64, "baseline_exe_sha256": "b"*64,
            "filesystem": "NTFS", "tier": "cancel", "size_mib": child.SIZE,
            "cache": child.CACHE, "external_timeout_required": True},
            "rows": rows, "summary": profile.summarize(rows, "cancel", child.SIZE, child.CACHE)}


class Boundary(unittest.TestCase):
    def validate(self, data):
        return child.validate_report(data, "a"*64, "b"*64)

    def test_exact_four_arms_and_sanitized_correctness_only(self):
        data = envelope()
        safe = self.validate(data)
        self.assertEqual(safe["verified_arms"], 4)
        self.assertEqual(safe["classification"], "CANCELLATION_CORRECTNESS_ONLY")
        self.assertEqual(tuple((0, r["variant"], r["buffer_policy"]) for r in safe["arms"]), child.PLAN)
        text = json.dumps(safe)
        for forbidden in ("elapsed_seconds", "cpu_seconds", "sampled_peak", "fixture", "flush_seconds", "mib_per_s"):
            self.assertNotIn(forbidden, text)

    def test_mixed_single_double_four_arms_are_exact_and_residuals_rejected(self):
        data = envelope()
        for row in data["rows"][::2]:
            row["copyfile2"].update(matched_cancel_callbacks=2, observed_cancel_callbacks=2,
                                    claimed_return_cancel_callbacks=2)
        data["summary"] = profile.summarize(data["rows"], "cancel", child.SIZE, child.CACHE)
        self.assertEqual(self.validate(data)["verified_arms"], 4)
        for name in ("complete_files", "partial_files"):
            bad = copy.deepcopy(data)
            bad["rows"][0][name] = 1
            with self.assertRaises(ValueError):
                self.validate(bad)
        good = child.diagnostic("complete", "SUCCESS", 4)
        self.assertEqual(good["schema"], 3)
        self.assertEqual(good["callback_evidence"], child.COMPLETE_CALLBACK_EVIDENCE)

    def test_exact_clean_environment_adds_only_profile_opt_in(self):
        args = (r"C:\Windows", r"D:\scratch\work", "synthetic", "VM", "github_123")
        old = shared.expected_environment(*args)
        new = child.profile_environment(*args)
        self.assertEqual(new, {**old, "ARKE_BENCH_BUFFER_PROFILE": "YES"})
        shared.verify_environment(new, new)
        for altered in (old, {**new, "ARKE_BENCH_BUFFER_PROFILE": "NO"}, {**new, "SECRET": "synthetic"}):
            with self.assertRaises(ValueError):
                shared.verify_environment(altered, new)

    def test_wrong_plan_policy_progress_latency_and_manifest_rejected(self):
        mutations = [
            lambda d: d["rows"].reverse(),
            lambda d: d["rows"].pop(),
            lambda d: d["rows"][0].update(variant="native"),
            lambda d: d["rows"][0].update(outcome="done"),
            lambda d: d["rows"][0].update(cancel_trigger="preparation_deadline"),
            lambda d: d["rows"][0].update(cancel_trigger="progress_deadline"),
            lambda d: d["rows"][0]["copyfile2"].update(matched_cancel_callbacks=0),
            lambda d: d["rows"][0]["copyfile2"].update(matched_cancel_callbacks=2),
            lambda d: d["rows"][0]["copyfile2"].update(unmatched_cancel_callbacks=1),
            lambda d: d["rows"][0]["copyfile2"].update(matched_cancel_callbacks=True),
            lambda d: d["rows"][0]["copyfile2"].update(claimed_request_aborted_returns=0),
            lambda d: d["rows"][0]["copyfile2"].update(request_aborted_returns=0,claimed_request_aborted_returns=0,
                                                       other_error_returns=1,claimed_other_error_returns=1),
            lambda d: d["rows"][0]["copyfile2"].update(request_aborted_returns=0,claimed_request_aborted_returns=0,
                                                       successes_with_unbuffered=1,claimed_success_returns=1,
                                                       matched_cancel_callbacks=0),
            lambda d: d["rows"][0].update(cancel_progress_bytes=0),
            lambda d: d["rows"][0].update(cancel_progress_bytes=child.TOTAL),
            lambda d: d["rows"][0].update(cancel_latency_seconds=True),
            lambda d: d["rows"][0].update(cancel_latency_seconds=float("nan")),
            lambda d: d["rows"][0].update(cancel_latency_seconds=3.01),
            lambda d: d["rows"][0]["copyfile2"].update(default_requested_unbuffered=0, calls_with_unbuffered=0, calls_without_unbuffered=1),
            lambda d: d["rows"][0]["copyfile2"].update(successes_with_unbuffered=1),
            lambda d: d["rows"][0]["copyfile2"].update(fallback_attempts=1),
            lambda d: d["rows"][0].update(source_manifest_sha256="d"*64),
            lambda d: d["rows"][0].update(fixture=d["rows"][1]["fixture"]),
            lambda d: d["rows"][0].update(partial_files=2),
            lambda d: d["rows"][0].update(integrity=False),
            lambda d: d["rows"][0].update(secret="private"),
            lambda d: d["rows"][0].update(error="private path"),
            lambda d: d["manifest"].update(filesystem="ReFS"),
            lambda d: d["manifest"].update(tier="smoke"),
            lambda d: d["manifest"].update(size_mib=512),
            lambda d: d["manifest"].update(candidate_exe_sha256="f"*64),
            lambda d: d["proof"].update(medium_integrity=1),
            lambda d: d["proof"].update(administrator=0),
            lambda d: d["summary"].update(complete=1),
            lambda d: d["summary"]["cancel_gates"]["candidate/existing"].update(copyfile2_attempt_observed=1),
            lambda d: d["summary"].update(private="path"),
        ]
        for i, mutate in enumerate(mutations):
            with self.subTest(case=i):
                data = envelope()
                mutate(data)
                with self.assertRaises(ValueError):
                    self.validate(data)

    def test_exact_requested_fallback_cancellation_rejected(self):
        data = envelope()
        desired = metrics("existing", size=child.SIZE, cancel=True, fallback=True, responses=2)
        data["rows"][0]["copyfile2"] = desired["copyfile2"]
        with self.assertRaises(ValueError):
            profile.summarize(data["rows"], "cancel", child.SIZE, child.CACHE)
        with self.assertRaises(ValueError):
            self.validate(data)

    def test_fixed_failure_codes_and_verified_prefix(self):
        with tempfile.TemporaryDirectory() as t:
            work = Path(t)
            session = work / "arke-transfer-bench-12345678"
            session.mkdir()
            data = envelope()
            (session / "profile-manifest.json").write_text(json.dumps(data["manifest"]))
            (session / "profile-results.jsonl").write_text(json.dumps(data["rows"][0]) + "\n")
            result, diag = child.read_session(work, "a"*64, "b"*64)
            self.assertIsNone(result)
            self.assertEqual(diag["verified_arms"], 1)
            self.assertEqual(diag["first_unverified_arm"], "candidate/buffered")
            self.assertEqual(diag["reason"], "NO_RECORDED_ARM")
            bad = dict(data["rows"][1], outcome="error", integrity=False, error="private")
            native = metrics("buffered", size=child.SIZE, cancel=True)
            native["cancel_trigger"] = "preparation_deadline"
            (session / "profile-results.jsonl").write_text(json.dumps(data["rows"][0]) + "\n" + json.dumps(bad) + "\n")
            (session / (bad["fixture"] + ".log")).write_text(bench.RESULT_PREFIX + json.dumps(native))
            result, diag = child.read_session(work, "a"*64, "b"*64)
            self.assertIsNone(result)
            self.assertEqual(diag["verified_arms"], 1)
            self.assertEqual(diag["reason"], "PREPARATION_ONLY")
            self.assertNotIn("private", json.dumps(child.validate_diagnostic(diag)))

    def test_child_executes_only_fixed_cancel_driver_with_verified_environment(self):
        # Mock native token/I/O and profile entrypoint; only tiny fabricated
        # evidence files are written, no account, native subprocess or copy.
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            for name in ("work", "out", "payload", "payload/candidate", "payload/baseline"):
                (root/name).mkdir()
            cand=root/"payload/candidate/arke_platform-a.exe"
            base=root/"payload/baseline/arke_platform-b.exe"
            cand.write_bytes(b"a")
            base.write_bytes(b"b")
            args=SimpleNamespace(stage=str(root), windows=r"C:\Windows", account="synthetic",
                                 machine="VM", tracking="", sid="fake", candidate=str(cand),
                                 baseline=str(base), candidate_hash="a"*64, baseline_hash="b"*64)
            oldcwd=Path.cwd()
            env={**shared.expected_environment(args.windows,r"D:\synthetic",args.account,args.machine,args.tracking),
                 "ARKE_BENCH_BUFFER_PROFILE":"YES"}
            captured=[]
            def fake_main():
                captured.append(sys.argv[:])
                session=root/"work/arke-transfer-bench-12345678"
                session.mkdir()
                data=envelope()
                (session/"profile-manifest.json").write_text(json.dumps(data["manifest"]))
                (session/"profile-results.jsonl").write_text("".join(json.dumps(r)+"\n" for r in data["rows"]))
                (session/"profile-summary.json").write_text(json.dumps(data["summary"]))
                return 0
            try:
                os.chdir(root/"work")
                with (patch.dict(os.environ,env,clear=True),
                      patch.object(child,"__file__",str(root/"payload/hosted_profile_cancel_child.py")),
                      patch.object(child,"profile_environment",return_value=env),
                      patch.object(shared,"verify_token") as token,
                      patch.object(shared,"fixture_preflight"),
                      patch.object(profile,"ntfs_root"),
                      patch.object(shared,"discover_standard") as discover,
                      patch.object(bench,"hash_file",side_effect=lambda p: (1,"a"*64 if p==cand else "b"*64)),
                      patch.object(profile,"main",side_effect=fake_main)):
                    self.assertEqual(child.run_child(args),0)
                    token.assert_called_once()
                    self.assertEqual(discover.call_count,2)
                    self.assertTrue(all(c.kwargs["test"]==bench.PROFILE_TEST_NAME for c in discover.call_args_list))
                self.assertEqual(len(captured),1)
                self.assertEqual(captured[0][1:],["--candidate-exe",str(cand),"--baseline-exe",str(base),
                                                  "--tier","cancel","--size","1024","--cache","as-generated","--deadline-min","15"])
                self.assertEqual((root/"out/standard-status.txt").read_text(),"PASS_PROFILE_CANCEL")
                self.assertEqual(child.validate_diagnostic(json.loads((root/"out/diagnostics.json").read_text()))["verified_arms"],4)
            finally:
                os.chdir(oldcwd)

    def test_bad_environment_never_reaches_token_or_harness(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            (root/"work").mkdir()
            (root/"out").mkdir()
            args=SimpleNamespace(stage=str(root),windows=r"C:\Windows",account="fake",machine="VM",tracking="")
            oldcwd=Path.cwd()
            try:
                os.chdir(root/"work")
                with (patch.dict(os.environ,{"UNEXPECTED":"private"},clear=True),
                      patch.object(child,"profile_environment",return_value={"ARKE_BENCH_BUFFER_PROFILE":"YES"}),
                      patch.object(shared,"verify_token") as token,
                      patch.object(profile,"main") as run):
                    self.assertEqual(child.run_child(args),2)
                    token.assert_not_called()
                    run.assert_not_called()
                self.assertEqual((root/"out/standard-status.txt").read_text(),"FAIL_ENVIRONMENT")
            finally:
                os.chdir(oldcwd)

    def test_diagnostic_reject_unknown_and_fake_success(self):
        good = child.diagnostic("complete", "SUCCESS", 4)
        self.assertEqual(child.validate_diagnostic(good), good)
        for bad in (dict(good, verified_arms=3), dict(good, reason="private"),
                    dict(good, stage="environment"), dict(good, first_unverified_arm="bad"),
                    dict(good, secret="value"), dict(good, verified_arms=True),
                    dict(good, native_return_evidence="CLAIMED_OTHER_ERROR"),
                    dict(good, callback_evidence="MATCHED_SINGLE"),
                    dict(good, callback_evidence="DUPLICATE"),
                    dict(good, schema=1), dict(good, schema=2)):
            with self.assertRaises(ValueError):
                child.validate_diagnostic(bad)


if __name__ == "__main__":
    unittest.main()
