"""Portable visibility tests; fabricated tiny files only, never launch a profile."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import hosted_profile_cancel_child as child
import hosted_profile_cancel_visibility as visibility
import transfer_benchmark as bench
from test_transfer_buffer_profile import metrics
from test_hosted_profile_cancel_child import envelope


class Visibility(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def write(self, status, diag, stage="PARENT_DIAGNOSTIC"):
        (self.root / "parent-stage.txt").write_text(stage + "\n", encoding="ascii")
        (self.root / "standard-status.txt").write_text(status + "\n", encoding="ascii")
        (self.root / "standard-diagnostics.json").write_text(json.dumps(diag), encoding="ascii")

    def result(self, parent_return="failed"):
        result = visibility.public_diagnostic(self.root, parent_return)
        # Never expose ordinary timing, memory, paths, account or arbitrary text.
        text = json.dumps(result)
        for s in ("PRIVATE_SECRET", "elapsed_seconds", "cpu_seconds", "cancel_latency_seconds",
                  "sampled_peak", "fixture_id", "C:\\\\Users"):
            self.assertNotIn(s, text)
        self.assertEqual(set(result), {
            "schema", "gate", "parent_return", "parent_stage", "status", "evidence",
            "child_stage", "child_reason", "verified_arms", "first_unverified_arm", "verified_prefix",
            "native_return_evidence", "callback_evidence"})
        return result

    def test_verified_prefix_reconstructed_from_fixed_plan(self):
        self.write("FAIL_HARNESS", child.diagnostic("harness", "PREPARATION_ONLY", 2))
        r = self.result()
        self.assertEqual(r["gate"], "STOPPED")
        self.assertEqual(r["status"], "FAIL_HARNESS")
        self.assertEqual(r["child_reason"], "PREPARATION_ONLY")
        self.assertEqual(r["verified_arms"], 2)
        self.assertEqual(r["verified_prefix"], ["candidate/existing", "candidate/buffered"])
        self.assertEqual(r["first_unverified_arm"], "baseline/existing")

    def test_parent_only_and_malformed_status_are_fixed(self):
        for status in (None, "PRIVATE_SECRET", "FAIL_TOKEN\nPRIVATE_SECRET", " FAIL_TOKEN",
                       "FAIL_TOKEN "*100, "FAIL_TOKEN\x00"):
            with self.subTest(status=status is None):
                (self.root / "parent-stage.txt").write_text("PARENT_COMMAND_LINE\n")
                p = self.root / "standard-status.txt"
                if p.exists(): p.unlink()
                if status is not None: p.write_text(status)
                r = self.result()
                self.assertEqual(r["parent_stage"], "PARENT_COMMAND_LINE")
                self.assertEqual(r["status"], "NO_VALIDATED_STATUS")
                self.assertEqual(r["evidence"], "STATUS_MISSING_OR_REJECTED")
                self.assertIsNone(r["verified_arms"])
        (self.root / "parent-stage.txt").write_text("PRIVATE_SECRET")
        self.assertEqual(self.result()["parent_stage"], "PARENT_STAGE_UNAVAILABLE")

    def test_status_only_missing_or_bad_diag_never_leaks(self):
        good = child.diagnostic("token", "TOKEN_REJECTED")
        self.write("FAIL_TOKEN", good)
        p = self.root / "standard-diagnostics.json"
        bad = [
            None,
            '{"stage":"token","stage":"PRIVATE_SECRET"}',
            json.dumps({**good, "private": "PRIVATE_SECRET"}),
            json.dumps({**good, "reason": "PRIVATE_SECRET"}),
            json.dumps({**good, "verified_arms": True}),
            json.dumps({**good, "first_unverified_arm": "PRIVATE_SECRET"}),
            json.dumps({**good, "native_return_evidence": "PRIVATE_SECRET"}),
            json.dumps({**good, "callback_evidence": "PRIVATE_SECRET"}),
            json.dumps({**good, "schema": 2}),
            json.dumps(child.diagnostic("complete", "SUCCESS", 4)),
            "PRIVATE_SECRET" * 2000,
        ]
        for data in bad:
            with self.subTest(kind=data is None):
                if p.exists(): p.unlink()
                if data is not None: p.write_text(data)
                r = self.result()
                self.assertEqual(r["status"], "FAIL_TOKEN")
                self.assertEqual(r["evidence"], "DIAGNOSTIC_MISSING_OR_REJECTED")
                self.assertIsNone(r["child_stage"])
                self.assertIsNone(r["verified_arms"])

    def test_pass_requires_parent_success_and_consistent_child(self):
        self.write("PASS_PROFILE_CANCEL", child.diagnostic("complete", "SUCCESS", 4), "PARENT_COMPLETE")
        self.assertEqual(self.result("succeeded")["gate"], "PASSED")
        self.assertEqual(self.result("failed")["gate"], "STOPPED")
        # Marker is best effort; a marker failure cannot alter actual gate.
        (self.root / "parent-stage.txt").unlink()
        self.assertEqual(self.result("succeeded")["gate"], "PASSED")
        (self.root / "standard-diagnostics.json").write_text(json.dumps(child.diagnostic("harness","PREPARATION_ONLY",0)))
        self.assertEqual(self.result("succeeded")["gate"], "STOPPED")

    def test_reparse_like_symlink_not_read(self):
        p = self.root / "standard-status.txt"
        other = self.root / "other"
        other.write_text("PASS_PROFILE_CANCEL")
        # Portable symlink test where supported, with no permission changes.
        try:
            p.symlink_to(other)
        except (OSError, NotImplementedError):
            # Hosted token needn't support symlink creation. Mock the same
            # fail-closed plain-path refusal; no permission/policy changes.
            original = child.shared.plain
            def deny(path, directory=False):
                if path == p: raise ValueError("reparse refused")
                return original(path, directory)
            with patch.object(child.shared, "plain", side_effect=deny):
                self.assertEqual(self.result()["status"], "NO_VALIDATED_STATUS")
            return
        self.assertEqual(self.result()["status"], "NO_VALIDATED_STATUS")

    def test_native_diagnostic_exact_reason_without_raw_error(self):
        row = {"fixture":"trial-"+"a"*32, "outcome":"error", "error":"benchmark process exited 101"}
        self.assertEqual(child.failure_reason(self.root,row,child.PLAN[0]),"NATIVE_PROCESS_NONZERO")
        row["error"]="size/SHA-256 mismatch: PRIVATE_SECRET"
        self.assertEqual(child.failure_reason(self.root,row,child.PLAN[0]),"FIXTURE_INTEGRITY_REJECTED")
        row["error"]="unexpected trial entries; retaining fixture"
        self.assertEqual(child.failure_reason(self.root,row,child.PLAN[0]),"FIXTURE_CLEANUP_REJECTED")
        row["error"]="refusing symlink/reparse entry: PRIVATE_SECRET"
        self.assertEqual(child.failure_reason(self.root,row,child.PLAN[0]),"FIXTURE_GUARD_REJECTED")
        row["error"]="unclassified PRIVATE_SECRET"
        log=self.root/(row["fixture"]+".log")
        log.write_text("PRIVATE_SECRET")
        self.assertEqual(child.failure_reason(self.root,row,child.PLAN[0]),"NATIVE_PROTOCOL_REJECTED")
        native=metrics("existing",size=child.SIZE,cancel=True)
        native["cancel_progress_bytes"]=0
        log.write_text(bench.RESULT_PREFIX+json.dumps(native))
        self.assertEqual(child.failure_reason(self.root,row,child.PLAN[0]),"NATIVE_PROGRESS_UNVERIFIED")
        native["cancel_progress_bytes"]=bench.MIB
        native["cancel_trigger"]="progress_deadline"
        log.write_text(bench.RESULT_PREFIX+json.dumps(native))
        self.assertEqual(child.failure_reason(self.root,row,child.PLAN[0]),"PROGRESS_DEADLINE")
        native["cancel_trigger"]="reported_progress"
        native["copyfile2"]["matched_cancel_callbacks"]=0
        log.write_text(bench.RESULT_PREFIX+json.dumps(native))
        self.assertEqual(child.failure_reason(self.root,row,child.PLAN[0]),"CANCEL_CALLBACK_UNVERIFIED")
        native["copyfile2"]["matched_cancel_callbacks"]=2
        log.write_text(bench.RESULT_PREFIX+json.dumps(native))
        self.assertEqual(child.failure_reason(self.root,row,child.PLAN[0]),"CANCEL_CALLBACK_UNVERIFIED")
        native["copyfile2"]["matched_cancel_callbacks"]=1
        native["copyfile2"]["unmatched_cancel_callbacks"]=1
        log.write_text(bench.RESULT_PREFIX+json.dumps(native))
        self.assertEqual(child.failure_reason(self.root,row,child.PLAN[0]),"CANCEL_CALLBACK_UNVERIFIED")

    def test_matching_double_is_not_callback_failure_and_residual_reason_fixed(self):
        native = metrics("existing",size=child.SIZE,cancel=True,responses=2)
        row = {"fixture":"trial-"+"a"*32,"outcome":"error","error":"unclassified PRIVATE_SECRET"}
        log = self.root/(row["fixture"]+".log")
        log.write_text(bench.RESULT_PREFIX+json.dumps(native))
        detail = {}
        self.assertEqual(child.failure_reason(self.root,row,child.PLAN[0],detail),
                         "INTEGRITY_OR_CLEANUP_REJECTED")
        self.assertEqual(detail,{"native_return_evidence":"CLAIMED_REQUEST_ABORTED",
                                 "callback_evidence":"MATCHED_DOUBLE"})
        row["error"] = "profile cancellation left target file"
        self.assertEqual(child.failure_reason(self.root,row,child.PLAN[0]),"FIXTURE_INTEGRITY_REJECTED")
        row["error"] = "profile cancellation residual inventory changed before cleanup"
        self.assertEqual(child.failure_reason(self.root,row,child.PLAN[0]),"FIXTURE_CLEANUP_REJECTED")

    def test_failed_native_return_and_callback_categories_are_separate_and_fixed(self):
        session=self.root/"arke-transfer-bench-12345678"
        session.mkdir()
        data=envelope()
        (session/"profile-manifest.json").write_text(json.dumps(data["manifest"]))
        row=dict(data["rows"][0],outcome="error",integrity=False,error="PRIVATE_SECRET")
        (session/"profile-results.jsonl").write_text(json.dumps(row)+"\n")
        log=session/(row["fixture"]+".log")
        zero={"matched_cancel_callbacks":0,"observed_cancel_callbacks":0,
              "matched_cancel_attempts":0,"claimed_return_cancel_callbacks":0}
        cases=[
            (zero,"CANCEL_CALLBACK_UNVERIFIED","CLAIMED_REQUEST_ABORTED","ZERO"),
            ({"matched_cancel_callbacks":3,"observed_cancel_callbacks":3,"claimed_return_cancel_callbacks":3},
             "CANCEL_CALLBACK_UNVERIFIED","CLAIMED_REQUEST_ABORTED","RESPONSE_LIMIT_EXCEEDED"),
            ({"unmatched_cancel_callbacks":1,"observed_cancel_callbacks":2,"unmatched_context":1},
             "CANCEL_CALLBACK_UNVERIFIED","CLAIMED_REQUEST_ABORTED","UNMATCHED_CONTEXT"),
            ({"unmatched_cancel_callbacks":1,"observed_cancel_callbacks":2,"unmatched_attempt_serial":1},
             "CANCEL_CALLBACK_UNVERIFIED","CLAIMED_REQUEST_ABORTED","UNMATCHED_ATTEMPT_SERIAL"),
            ({"lifecycle_invalid":1},"CANCEL_CALLBACK_UNVERIFIED","LIFECYCLE_INVALID","LIFECYCLE_INVALID"),
            ({"claimed_request_aborted_returns":0,"request_aborted_returns":0,"successes_with_unbuffered":1,
              "claimed_success_returns":1,**zero},"CANCEL_CALLBACK_UNVERIFIED","CLAIMED_SUCCESS","ZERO"),
            ({"claimed_request_aborted_returns":0,"request_aborted_returns":0,"other_error_returns":1,
              "claimed_other_error_returns":1},"NATIVE_RETURN_UNVERIFIED","CLAIMED_OTHER_ERROR","MATCHED_SINGLE"),
            ({"claimed_request_aborted_returns":0,"request_aborted_returns":0,"other_error_returns":1,
              "claimed_other_error_returns":1,"matched_cancel_callbacks":2,"observed_cancel_callbacks":2,
              "claimed_return_cancel_callbacks":2},"NATIVE_RETURN_UNVERIFIED","CLAIMED_OTHER_ERROR","MATCHED_DOUBLE"),
        ]
        for update,reason,returned,callback in cases:
            native=metrics("existing",size=child.SIZE,cancel=True)
            native["copyfile2"].update(update)
            log.write_text(bench.RESULT_PREFIX+json.dumps(native))
            result,diag=child.read_session(self.root,"a"*64,"b"*64)
            self.assertIsNone(result)
            self.assertEqual(diag["reason"],reason)
            self.assertEqual(diag["native_return_evidence"],returned)
            self.assertEqual(diag["callback_evidence"],callback)
            self.write("FAIL_HARNESS",diag)
            safe=self.result()
            self.assertEqual(safe["native_return_evidence"],returned)
            self.assertEqual(safe["callback_evidence"],callback)
            self.assertEqual(safe["verified_arms"],0)
            self.assertEqual(safe["gate"],"STOPPED")

    def test_malformed_later_row_preserves_only_verified_prefix(self):
        session = self.root / "arke-transfer-bench-12345678"
        session.mkdir()
        data = envelope()
        (session/"profile-manifest.json").write_text(json.dumps(data["manifest"]))
        rows = session/"profile-results.jsonl"
        rows.write_text(json.dumps(data["rows"][0])+"\nPRIVATE_SECRET\n")
        result,diag = child.read_session(self.root,"a"*64,"b"*64)
        self.assertIsNone(result)
        self.assertEqual(diag["reason"],"PROFILE_ROW_INVALID")
        self.assertEqual(diag["verified_arms"],1)
        self.assertNotIn("PRIVATE_SECRET",json.dumps(diag))
        # Four verified rows without a complete summary still fail, but report
        # the verified prefix count accurately.
        rows.write_text("".join(json.dumps(row)+"\n" for row in data["rows"]))
        result,diag = child.read_session(self.root,"a"*64,"b"*64)
        self.assertIsNone(result)
        self.assertEqual(diag["stage"],"result_schema")
        self.assertEqual(diag["verified_arms"],4)

    def test_isolated_cli_has_single_fixed_line_on_failure(self):
        self.write("FAIL_PREFLIGHT", child.diagnostic("fixture_preflight","TEMP_ROOT_OR_FIXTURE_REJECTED"))
        script = Path(visibility.__file__)
        r = subprocess.run([sys.executable,"-I","-S","-B",str(script),
                            "--evidence",str(self.root),"--parent-return","failed"],
                           capture_output=True,text=True,timeout=10)
        self.assertEqual(r.returncode,2)
        self.assertEqual(r.stderr,"")
        self.assertEqual(len(r.stdout.splitlines()),1)
        self.assertTrue(r.stdout.startswith(visibility.PREFIX))
        data=json.loads(r.stdout[len(visibility.PREFIX):])
        self.assertEqual(data["child_stage"],"fixture_preflight")
        self.assertEqual(data["child_reason"],"TEMP_ROOT_OR_FIXTURE_REJECTED")
        self.assertNotIn(str(self.root),r.stdout)


if __name__ == "__main__":
    unittest.main()
