"""Portable tests only; no Windows or large fixtures actually executed."""
import copy
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import transfer_benchmark as b
import transfer_buffer_profile as profile


def metrics(policy, size=512, fallback=False, cancel=False):
    requested = int(size >= 256)
    counts = None
    paths = []
    if policy != "native":
        paths = ["fast copy"]
        unbuffered = requested if policy == "existing" else 0
        buffered = 1 - unbuffered + int(fallback)
        counts = dict(default_requested_unbuffered=requested,
                      policy_removed_unbuffered=requested if policy == "buffered" else 0,
                      calls_with_unbuffered=unbuffered, calls_without_unbuffered=buffered,
                      successes_with_unbuffered=unbuffered if not fallback and not cancel else 0,
                      successes_without_unbuffered=buffered if not cancel else 0,
                      fallback_attempts=int(fallback),
                      matched_cancel_callbacks=1 if cancel else 0,
                      unmatched_cancel_callbacks=0,
                      unmatched_no_active_attempt=0, unmatched_context=0, unmatched_no_claim=0,
                      unmatched_attempt_serial=0, request_aborted_returns=1 if cancel else 0,
                      other_error_returns=int(fallback), claimed_success_returns=0,
                      claimed_request_aborted_returns=1 if cancel else 0,
                      claimed_other_error_returns=0)
    return dict(schema=1, backend="ifileoperation" if policy == "native" else "arke",
                mode="cancel" if cancel else "copy", outcome="cancelled" if cancel else "done", error=None,
                elapsed_seconds=1.0, bytes=size*b.MIB, files=1,
                cpu_seconds=None, sampled_peak_working_set_bytes=None, sampled_peak_commit_bytes=None,
                cancel_latency_seconds=.1 if cancel else None,
                cancel_trigger="reported_progress" if cancel else None,
                cancel_progress_bytes=b.MIB if cancel else None, engine_paths=paths,
                buffer_policy=policy, copyfile2=counts, flush_seconds=None if cancel else .2,
                api_plus_flush_seconds=None if cancel else 1.2)


class ProfileProtocol(unittest.TestCase):
    def test_exact_test_framing_and_no_cross_test_prefix(self):
        payload = json.dumps(metrics("existing"))
        framed = f"test {b.PROFILE_TEST_NAME} ... " + b.RESULT_PREFIX + payload
        self.assertEqual(b.parse_metrics(framed, test_name=b.PROFILE_TEST_NAME), metrics("existing"))
        with self.assertRaises(ValueError):
            b.parse_metrics(framed)
        with self.assertRaises(ValueError):
            b.parse_metrics(b.LIBTEST_RESULT_PREFIX + payload, test_name=b.PROFILE_TEST_NAME)

    def test_threshold_profile_shapes_and_fallback(self):
        for size in b.PROFILE_SIZES:
            self.assertEqual(sum(x.size for x in b.workload(f"profile-{size}")), size*b.MIB)
            for policy in ("existing","buffered","native"):
                b.validate_profile_metrics(metrics(policy,size),policy,size*b.MIB,False)
        b.validate_profile_metrics(metrics("existing",fallback=True),"existing",512*b.MIB,False)

    def test_reject_wrong_flags_policy_paths_and_flush(self):
        base = metrics("existing")
        mutations = [
            lambda r: r.update(buffer_policy="buffered"),
            lambda r: r.update(engine_paths=["copy engine"]),
            lambda r: r.update(flush_seconds=None),
            lambda r: r.update(api_plus_flush_seconds=1.0),
            lambda r: r["copyfile2"].update(calls_with_unbuffered=0),
            lambda r: r["copyfile2"].update(fallback_attempts=1),
            lambda r: r["copyfile2"].update(default_requested_unbuffered=0),
        ]
        for mutate in mutations:
            r = copy.deepcopy(base)
            mutate(r)
            with self.assertRaises(ValueError):
                b.validate_profile_metrics(r,"existing",512*b.MIB,False)
        native = metrics("native")
        native["copyfile2"] = metrics("existing")["copyfile2"]
        with self.assertRaises(ValueError):
            b.validate_profile_metrics(native,"native",512*b.MIB,False)

    def test_cancel_requires_single_exact_native_callback_and_qualified_trigger(self):
        for policy in ("existing", "buffered"):
            good = metrics(policy, cancel=True)
            b.validate_profile_metrics(good, policy, 512*b.MIB, True)
            for updates in ({"matched_cancel_callbacks": 0}, {"matched_cancel_callbacks": 2},
                            {"matched_cancel_callbacks": True}, {"unmatched_cancel_callbacks": 1},
                            {"unmatched_cancel_callbacks": False}, {"unmatched_cancel_callbacks": 3}):
                row = copy.deepcopy(good)
                row["copyfile2"].update(updates)
                with self.assertRaises(ValueError):
                    b.validate_profile_metrics(row, policy, 512*b.MIB, True)
            row = copy.deepcopy(good)
            del row["copyfile2"]["matched_cancel_callbacks"]
            with self.assertRaises(ValueError):
                b.validate_profile_metrics(row, policy, 512*b.MIB, True)
            for trigger in ("preparation_deadline", "progress_deadline", None):
                row = dict(good, cancel_trigger=trigger)
                with self.assertRaises(ValueError):
                    b.validate_profile_metrics(row, policy, 512*b.MIB, True)
            done = metrics(policy)
            done["copyfile2"]["matched_cancel_callbacks"] = 1
            with self.assertRaises(ValueError):
                b.validate_profile_metrics(done, policy, 512*b.MIB, False)

    def test_exact_claimed_hresult_and_independent_callback_reason(self):
        base = metrics("existing", cancel=True)
        self.assertEqual(b.classify_profile_count_evidence(base["copyfile2"]),
                         ("CLAIMED_REQUEST_ABORTED", "EXACT_MATCH"))
        cases = [
            ({"matched_cancel_callbacks":0}, "CLAIMED_REQUEST_ABORTED", "ZERO"),
            ({"matched_cancel_callbacks":3}, "CLAIMED_REQUEST_ABORTED", "DUPLICATE"),
            ({"unmatched_cancel_callbacks":1,"unmatched_context":1}, "CLAIMED_REQUEST_ABORTED", "UNMATCHED_CONTEXT"),
            ({"unmatched_cancel_callbacks":1,"unmatched_attempt_serial":1}, "CLAIMED_REQUEST_ABORTED", "UNMATCHED_ATTEMPT_SERIAL"),
            ({"unmatched_cancel_callbacks":1,"unmatched_no_claim":1}, "CLAIMED_REQUEST_ABORTED", "UNMATCHED_NO_CLAIM"),
            ({"unmatched_cancel_callbacks":1,"unmatched_no_active_attempt":1}, "CLAIMED_REQUEST_ABORTED", "UNMATCHED_NO_ACTIVE_ATTEMPT"),
            ({"unmatched_cancel_callbacks":2,"unmatched_context":1,"unmatched_no_claim":1}, "CLAIMED_REQUEST_ABORTED", "UNMATCHED_MIXED"),
            ({"claimed_request_aborted_returns":0}, "UNCLAIMED_REQUEST_ABORTED", "EXACT_MATCH"),
            ({"request_aborted_returns":0,"claimed_request_aborted_returns":0,"other_error_returns":1,"claimed_other_error_returns":1}, "CLAIMED_OTHER_ERROR", "EXACT_MATCH"),
            ({"request_aborted_returns":0,"claimed_request_aborted_returns":0,"successes_with_unbuffered":1,"claimed_success_returns":1,"matched_cancel_callbacks":0}, "CLAIMED_SUCCESS", "ZERO"),
            ({"claimed_request_aborted_returns":True}, "MALFORMED", "EXACT_MATCH"),
            ({"unmatched_cancel_callbacks":1}, "CLAIMED_REQUEST_ABORTED", "MALFORMED"),
        ]
        for updates, returned, callback in cases:
            row=copy.deepcopy(base)
            row["copyfile2"].update(updates)
            self.assertEqual(b.classify_profile_count_evidence(row["copyfile2"]), (returned,callback))
            with self.assertRaises(ValueError):
                b.validate_profile_metrics(row,"existing",512*b.MIB,True)

    def test_cancel_no_flush_and_explicit_opt_in(self):
        r = metrics("buffered",cancel=True)
        b.validate_profile_metrics(r,"buffered",512*b.MIB,True)
        r.update(flush_seconds=.2,api_plus_flush_seconds=1.2)
        with self.assertRaises(ValueError):
            b.validate_profile_metrics(r,"buffered",512*b.MIB,True)
        with tempfile.TemporaryDirectory() as t:
            session = Path(t)
            with patch.dict(os.environ,{"ARKE_BENCH_BUFFER_PROFILE":"NO"}):
                with self.assertRaises(ValueError):
                    b.run_trial(session,Path("fake.exe"),"candidate","profile-512","as-generated",0,
                                time.monotonic()+1,False,profile_policy="buffered")
            self.assertEqual(list(session.iterdir()),[])


class Schedule(unittest.TestCase):
    def test_matched_twenty_rotates_fairly(self):
        plan=profile.schedule("matched")
        self.assertEqual(len(plan),100)
        for arm in profile.ARMS:
            self.assertEqual(sum((v,p)==arm for _,v,p in plan),20)
            self.assertEqual(sum((v,p)==arm for _,v,p in plan[::5]),4)
        self.assertEqual(len(profile.schedule("smoke")),5)
        self.assertEqual(len(profile.schedule("cancel")),4)

    def rows(self,tier):
        cancel=tier=="cancel"
        return [dict(**metrics(p,cancel=cancel),trial=i,variant=v,workload="profile-512",
                     cache="as-generated",source_manifest_sha256=f"{i:064x}",integrity=True,
                     cancel_gate="PASS" if cancel else None)
                for i,v,p in profile.schedule(tier)]

    def test_smoke_and_matched_summaries_no_claim_on_failure(self):
        for tier in ("smoke","matched"):
            rows=self.rows(tier)
            report=profile.summarize(rows,tier,512,"as-generated")
            self.assertTrue(report["complete"])
            self.assertEqual(len(report["pairs"]),6)
            self.assertEqual(report["arms"]["candidate/existing"]["copyfile2_totals"]["calls_with_unbuffered"], report["arms"]["candidate/existing"]["count"])
            self.assertIsNone(report["arms"]["native/native"]["copyfile2_totals"])
            self.assertEqual(report["arms"]["candidate/existing"]["elapsed_seconds"]["relative_mad"],0.0)
            self.assertFalse(profile.summarize(rows[:-1],tier,512,"as-generated")["complete"])
            rows[0]["integrity"]=False
            self.assertFalse(profile.summarize(rows,tier,512,"as-generated")["complete"])

    def test_manifest_mismatch_rejected(self):
        rows=self.rows("smoke")
        rows[1]["source_manifest_sha256"]="a"*64
        with self.assertRaises(ValueError):
            profile.summarize(rows,"smoke",512,"as-generated")

    def test_cancel_preparation_only_is_not_inflight_pass(self):
        rows=self.rows("cancel")
        self.assertTrue(profile.summarize(rows,"cancel",512,"as-generated")["complete"])
        rows[0]["copyfile2"]={k:0 for k in rows[0]["copyfile2"]}
        with self.assertRaises(ValueError):
            profile.summarize(rows,"cancel",512,"as-generated")

    def test_reviewer_false_complete_preparation_deadline(self):
        rows=self.rows("cancel")
        for row in rows:
            row["cancel_trigger"]="preparation_deadline"
        with self.assertRaises(ValueError):
            profile.summarize(rows,"cancel",512,"as-generated")

    def test_reviewer_false_complete_wrong_512_policy(self):
        rows=self.rows("cancel")
        rows[0]["copyfile2"].update(default_requested_unbuffered=0,
                                   calls_with_unbuffered=0,calls_without_unbuffered=1)
        with self.assertRaises(ValueError):
            profile.summarize(rows,"cancel",512,"as-generated")

    def test_cancel_rejects_invalid_latency_progress_flags(self):
        for latency in (True, None, float("nan"), float("inf"), -0.01, 1.00001, 3.00001, "0.1"):
            rows=self.rows("cancel")
            rows[0]["cancel_latency_seconds"]=latency
            with self.assertRaises(ValueError):
                profile.summarize(rows,"cancel",512,"as-generated")
        for progress in (True, None, 0, -1, 512*b.MIB, 512*b.MIB+1, 1.5):
            rows=self.rows("cancel")
            rows[0]["cancel_progress_bytes"]=progress
            with self.assertRaises(ValueError):
                profile.summarize(rows,"cancel",512,"as-generated")
        for policy in ("existing", "buffered"):
            for size in b.PROFILE_SIZES:
                b.validate_profile_metrics(metrics(policy,size,cancel=True),policy,size*b.MIB,True)
        b.validate_profile_metrics(metrics("existing",fallback=True,cancel=True),"existing",512*b.MIB,True)
        for updates in ({"successes_with_unbuffered":1}, {"fallback_attempts":1},
                        {"calls_without_unbuffered":1}, {"policy_removed_unbuffered":1}):
            r=metrics("existing",cancel=True)
            r["copyfile2"].update(updates)
            with self.assertRaises(ValueError):
                b.validate_profile_metrics(r,"existing",512*b.MIB,True)


if __name__=="__main__":
    unittest.main()
