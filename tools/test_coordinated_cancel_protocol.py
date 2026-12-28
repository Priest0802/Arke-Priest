"""Portable synthetic-only protocol and guarded fixture tests; no native copy."""
import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import coordinated_cancel_protocol as c
import transfer_benchmark as b
from test_transfer_buffer_profile import metrics


def native(policy="existing", responses=1):
    proof = {"status": "COORDINATED", "reason": "SUCCESS", "attempt_ns": 100,
             "witness_ns": 200, "witness_bytes": 45, "event_ns": 300,
             "claim_ns": 400, "request_ns": 500, "ack_ns": 600,
             "release_ns": 700, "first_response_ns": 800, "deadline_ns": 250_000_300}
    return dict(schema=1, classification=c.CLASSIFICATION, backend="arke",
                mode="coordinated_cancel", outcome="cancelled", bytes=c.TOTAL,
                files=1, buffer_policy=policy, engine_paths=["fast copy"],
                copyfile2=metrics(policy, size=1024, cancel=True, responses=responses)["copyfile2"],
                coordination=proof, end_ns=80_000_000)


def arms():
    return [dict(**native(p, 1+j%2), kind="coordinated_cancel", variant=v,
                 workload="profile-1024", cache="as-generated", trial=0, seed=0x41524B45,
                 fixture=f"trial-{j:032x}", source_manifest_sha256="a"*64,
                 complete_files=0, partial_files=0, integrity=True, cancel_gate="COORDINATED_PASS")
            for j, (v, p) in enumerate(c.PLAN)]


class Protocol(unittest.TestCase):
    def test_exact_framing_and_strong_distinct_classification(self):
        row = native()
        line = c.PREFIX + json.dumps(row)
        for prefix in ("", f"test {c.TEST_NAME} ... "):
            self.assertEqual(c.parse(prefix+line), row)
            c.validate_native(c.parse(prefix+line), "existing")
        for bad in ("other " + line, f"test {b.PROFILE_TEST_NAME} ... " + line,
                    line+"\n"+line, line.replace('"schema": 1', '"schema": 1, "schema": 1'),
                    b.RESULT_PREFIX+json.dumps(metrics("existing",size=1024,cancel=True)),
                    line.replace('"end_ns": 80000000', '"end_ns": NaN')):
            with self.subTest(bad=bad[:100]), self.assertRaises(ValueError):
                c.parse(bad)

    def test_clock_order_cutoffs_elapsed_and_sticky_nonpass(self):
        cases = [
            {"status": "INCONCLUSIVE", "reason": "RENDEZVOUS_TIMEOUT"},
            {"attempt_ns": 15_000_000_000}, {"witness_ns": 99}, {"witness_bytes": 0},
            {"witness_bytes": c.TOTAL}, {"event_ns": 199}, {"claim_ns": 299},
            {"request_ns": 399}, {"request_ns": 601}, {"ack_ns": 499},
            {"release_ns": 599}, {"first_response_ns": 699}, {"first_response_ns": None}, {"first_response_ns": 250_000_300}, {"release_ns": 250_000_300}, {"deadline_ns": 250_000_301},
            {"request_ns": None}, {"request_ns": True}, {"event_ns": 300.0},
            {"ack_ns": 250_000_300, "release_ns": 250_000_300},
            {"event_ns": 30_000_000_000}, {"event_ns": 300, "extra": "private"},
        ]
        for changes in cases:
            row = native(); row["coordination"].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                c.validate_native(row,"existing")
        for end in (0,699,3_000_000_301,True):
            row = native(); row["end_ns"]=end
            with self.subTest(end=end), self.assertRaises(ValueError):
                c.validate_native(row,"existing")
        row = native(); row["end_ns"]=3_000_000_300
        c.validate_native(row,"existing")  # exact conservative 3s inclusive
        row = native(); row["coordination"].update(attempt_ns=14_999_999_999,
            witness_ns=29_999_999_994,event_ns=29_999_999_995,claim_ns=29_999_999_996,
            request_ns=29_999_999_997,ack_ns=29_999_999_997,release_ns=29_999_999_998,
            first_response_ns=29_999_999_998,deadline_ns=29_999_999_999)
        row["end_ns"]=30_000_000_000
        c.validate_native(row,"existing")
        row["coordination"]["release_ns"]=29_999_999_999
        with self.assertRaises(ValueError): c.validate_native(row,"existing")

    def test_old_v3_performance_and_wrong_native_result_never_pass(self):
        for changes in ({"mode":"cancel"},{"classification":"CANCELLATION_CORRECTNESS_ONLY"},
                        {"outcome":"done"},{"outcome":"error"},{"schema":True},
                        {"bytes":c.TOTAL-1},{"files":True},{"buffer_policy":"buffered"},
                        {"engine_paths":[]},{"elapsed_seconds":1.0},{"error":"some path"}):
            row=native(); row.update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                c.validate_native(row,"existing")
        for changes in ({"matched_cancel_callbacks":0},{"matched_cancel_callbacks":3,
                          "observed_cancel_callbacks":3,"claimed_return_cancel_callbacks":3},
                        {"unmatched_cancel_callbacks":1},{"callback_count_overflow":1},
                        {"claimed_request_aborted_returns":0},{"request_aborted_returns":0,
                          "other_error_returns":1,"claimed_request_aborted_returns":0,"claimed_other_error_returns":1},
                        {"successes_with_unbuffered":1},{"fallback_attempts":1},
                        {"scoped_attempts_started":2},{"qualified_cancel_claims":0},
                        {"lifecycle_invalid":1},{"active_attempts_at_snapshot":1},
                        {"default_requested_unbuffered":0,"calls_with_unbuffered":0,"calls_without_unbuffered":1},
                        {"calls_without_unbuffered":1},{"claimed_return_cancel_callbacks":2}):
            row=native(); row["copyfile2"].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                c.validate_native(row,"existing")

    def test_exact_four_arms_no_partial_pass_no_public_times(self):
        rows=arms()
        safe=c.validate_four(rows)
        self.assertEqual(safe["child_verified_arms"],4)
        self.assertEqual([r["responses"] for r in safe["arms"]],[1,2,1,2])
        for forbidden in ("event_ns","witness_bytes","fixture","source_manifest_sha256","end_ns"):
            self.assertNotIn(forbidden,json.dumps(safe))
        with self.assertRaises(ValueError): c.validate_four(rows[:-1])
        with self.assertRaises(ValueError): c.validate_four(rows[::-1])
        for updates in ({"integrity":False},{"partial_files":1},{"complete_files":1},
                        {"cancel_gate":"PASS"},{"source_manifest_sha256":"b"*64},
                        {"fixture":rows[1]["fixture"]},{"kind":"cancel"},{"secret":"private"}):
            different=copy.deepcopy(rows); different[0].update(updates)
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                c.validate_four(different)

    def test_independent_child_envelope_requires_exact_medium_proof_manifest(self):
        import hosted_transfer_child as shared
        envelope={"classification": c.CLASSIFICATION, "proof":dict(shared.PROOF),
                  "manifest":{"schema":1,"candidate_source_parent":shared.BASE,"baseline_source_parent":shared.UPSTREAM,
                              "candidate_exe_sha256":"a"*64,"baseline_exe_sha256":"b"*64,
                              "filesystem":"NTFS","tier":"coordinated_cancel","size_mib":1024,
                              "cache":"as-generated","external_timeout_required":True},
                  "rows":arms()}
        self.assertEqual(c.validate_envelope(envelope,"a"*64,"b"*64)["child_verified_arms"],4)
        for field, change in (("proof",{"medium_integrity":False}),("proof",{"administrator":0}),
                              ("manifest",{"tier":"cancel"}),("manifest",{"size_mib":512}),
                              ("manifest",{"baseline_exe_sha256":"c"*64}),("manifest",{"filesystem":"ReFS"}),
                              ("manifest",{"external_timeout_required":False})):
            bad=copy.deepcopy(envelope); bad[field].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                c.validate_envelope(bad,"a"*64,"b"*64)
        bad=copy.deepcopy(envelope);bad["classification"]="CANCELLATION_CORRECTNESS_ONLY"
        with self.assertRaises(ValueError): c.validate_envelope(bad,"a"*64,"b"*64)


class Fixture(unittest.TestCase):
    def test_opt_in_rejects_before_any_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.dict(os.environ,{"ARKE_BENCH_COORDINATED_CANCEL":"NO"}):
                with self.assertRaises(ValueError):
                    b.run_trial(root,Path("fake.exe"),"candidate","profile-1024","as-generated",0,
                                time.monotonic()+10,True,profile_policy="existing",coordinated=True)
            self.assertEqual(list(root.iterdir()),[])

    def trial(self, failure):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); session=root/"arke-transfer-bench-abcdefgh"; session.mkdir()
            data=b"tiny synthetic source only"
            name="large-1024m.bin"
            def make(source, spec, seed, deadline):
                (source/name).write_bytes(data)
                return {name:(len(data),hashlib.sha256(data).hexdigest())},set()
            def execute(command, **kwargs):
                self.assertEqual(command[1:4],["--exact",c.TEST_NAME,"--ignored"])
                fixture=Path(kwargs["env"]["ARKE_BENCH_FIXTURE"])
                row=native()
                if failure=="native":
                    row["coordination"].update(status="INCONCLUSIVE",reason="RENDEZVOUS_TIMEOUT")
                if failure=="residual":
                    target=fixture/"dest"/"source"; target.mkdir(); (target/name).write_bytes(data[:2])
                if failure=="source":
                    (fixture/"source"/name).write_bytes(b"drift")
                kwargs["stdout"].write((c.PREFIX+json.dumps(row)+"\n").encode())
                return SimpleNamespace(returncode=0)
            env={b.CONFIRM:"YES","ARKE_BENCH_BUFFER_PROFILE":"YES","ARKE_BENCH_COORDINATED_CANCEL":"YES"}
            with patch.dict(os.environ,env), patch.object(b,"require_disposable_windows",return_value=root), \
                 patch.object(b.shutil,"disk_usage",return_value=SimpleNamespace(free=16<<30)), \
                 patch.object(b,"make_fixture",side_effect=make), patch.object(b.subprocess,"run",side_effect=execute):
                row=b.run_trial(session,Path("fake.exe"),"candidate","profile-1024","as-generated",0,
                    time.monotonic()+10,True,profile_policy="existing",coordinated=True)
            if failure:
                self.assertFalse(row["integrity"])
                self.assertTrue(row["stop"])
                self.assertTrue((session/row["fixture"]/b.MARKER).exists())
            else:
                self.assertTrue(row["integrity"])
                self.assertEqual(row["cancel_gate"],"COORDINATED_PASS")
                self.assertFalse((session/row["fixture"]).exists())
                c.validate_arm(row,"candidate","existing")

    def test_tiny_mocked_native_success_checks_real_source_absence_cleanup(self):
        self.trial(None)

    def test_tiny_mocked_inconclusive_residual_or_drift_retains(self):
        for failure in ("native","residual","source"):
            with self.subTest(failure=failure):
                self.trial(failure)


if __name__=="__main__": unittest.main()
