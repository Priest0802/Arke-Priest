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


def metrics(policy, size=512, fallback=False, cancel=False, responses=1):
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
                      scoped_attempts_started=unbuffered + buffered,
                      scoped_attempts_returned=unbuffered + buffered,
                      qualified_cancel_claims=int(cancel),
                      matched_cancel_attempts=int(cancel and responses > 0),
                      claimed_return_cancel_callbacks=responses if cancel else 0,
                      active_attempts_at_snapshot=0, lifecycle_invalid=0,
                      observed_cancel_callbacks=responses if cancel else 0,
                      callback_count_overflow=0,
                      matched_cancel_callbacks=responses if cancel else 0,
                      unmatched_cancel_callbacks=0,
                      unmatched_no_active_attempt=0, unmatched_context=0, unmatched_no_claim=0,
                      unmatched_attempt_serial=0, unmatched_unsupported_dense_message=0,
                      unmatched_invalid_message_type=0, request_aborted_returns=1 if cancel else 0,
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

    def test_cancel_requires_one_attempt_one_or_two_responses_and_qualified_trigger(self):
        for policy in ("existing", "buffered"):
            good = metrics(policy, cancel=True)
            for responses in (1, 2):
                b.validate_profile_metrics(metrics(policy, cancel=True, responses=responses), policy, 512*b.MIB, True)
            for updates in ({"matched_cancel_callbacks": 0}, {"matched_cancel_callbacks": 2},
                            {"matched_cancel_callbacks": True}, {"unmatched_cancel_callbacks": 1},
                            {"unmatched_cancel_callbacks": False}, {"unmatched_cancel_callbacks": 3},
                            {"scoped_attempts_started": 2}, {"scoped_attempts_returned": 0},
                            {"qualified_cancel_claims": 0}, {"matched_cancel_attempts": 2},
                            {"claimed_return_cancel_callbacks": 0}, {"active_attempts_at_snapshot": 1},
                            {"lifecycle_invalid": 1}, {"callback_count_overflow": 1},
                            {"observed_cancel_callbacks": False}, {"unmatched_invalid_message_type": 1}):
                row = copy.deepcopy(good)
                row["copyfile2"].update(updates)
                with self.assertRaises(ValueError):
                    b.validate_profile_metrics(row, policy, 512*b.MIB, True)
            for field in b.PROFILE_COUNT_FIELDS:
                row = copy.deepcopy(good)
                del row["copyfile2"][field]
                with self.assertRaises(ValueError):
                    b.validate_profile_metrics(row, policy, 512*b.MIB, True)
            row = copy.deepcopy(good)
            row["copyfile2"]["private_path"] = "secret"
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
        with self.assertRaises(ValueError):
            b.validate_profile_metrics(metrics("existing", fallback=True, cancel=True, responses=2),
                                       "existing", 512*b.MIB, True)

    def test_exact_claimed_hresult_and_independent_callback_reason(self):
        base = metrics("existing", cancel=True)
        self.assertEqual(b.classify_profile_count_evidence(base["copyfile2"]),
                         ("CLAIMED_REQUEST_ABORTED", "MATCHED_SINGLE"))
        self.assertEqual(b.classify_profile_count_evidence(metrics("existing", cancel=True, responses=2)["copyfile2"]),
                         ("CLAIMED_REQUEST_ABORTED", "MATCHED_DOUBLE"))
        zero = {"matched_cancel_callbacks":0, "observed_cancel_callbacks":0,
                "claimed_return_cancel_callbacks":0, "matched_cancel_attempts":0}
        cases = [
            (zero, "CLAIMED_REQUEST_ABORTED", "ZERO"),
            ({"matched_cancel_callbacks":3,"observed_cancel_callbacks":3,"claimed_return_cancel_callbacks":3},
             "CLAIMED_REQUEST_ABORTED", "RESPONSE_LIMIT_EXCEEDED"),
            ({"unmatched_cancel_callbacks":1023,"unmatched_context":1023,"observed_cancel_callbacks":1024,"callback_count_overflow":1},
             "CLAIMED_REQUEST_ABORTED", "OVERFLOW"),
            ({"matched_cancel_callbacks":2,"observed_cancel_callbacks":2,"claimed_return_cancel_callbacks":2,"matched_cancel_attempts":2},
             "CLAIMED_REQUEST_ABORTED", "LIFECYCLE_INVALID"),
            ({"matched_cancel_callbacks":2,"observed_cancel_callbacks":2,"claimed_return_cancel_callbacks":2,
              "calls_with_unbuffered":2,"scoped_attempts_started":2,"scoped_attempts_returned":2,"other_error_returns":1},
             "CLAIMED_REQUEST_ABORTED", "LIFECYCLE_INVALID"),
            ({"matched_cancel_callbacks":1,"observed_cancel_callbacks":1025,"unmatched_cancel_callbacks":1024,
              "unmatched_context":1024,"callback_count_overflow":1},
             "CLAIMED_REQUEST_ABORTED", "MALFORMED"),
            ({"lifecycle_invalid":1}, "LIFECYCLE_INVALID", "LIFECYCLE_INVALID"),
            ({"scoped_attempts_started":2}, "LIFECYCLE_INVALID", "LIFECYCLE_INVALID"),
            ({"active_attempts_at_snapshot":1}, "LIFECYCLE_INVALID", "LIFECYCLE_INVALID"),
            ({"claimed_return_cancel_callbacks":0}, "CLAIMED_REQUEST_ABORTED", "LIFECYCLE_INVALID"),
            ({"unmatched_cancel_callbacks":2,"observed_cancel_callbacks":3,"unmatched_context":1,"unmatched_no_claim":1},
             "CLAIMED_REQUEST_ABORTED", "UNMATCHED_MIXED"),
            ({"claimed_request_aborted_returns":0}, "LIFECYCLE_INVALID", "MATCHED_SINGLE"),
            ({"request_aborted_returns":0,"claimed_request_aborted_returns":0,"other_error_returns":1,"claimed_other_error_returns":1},
             "CLAIMED_OTHER_ERROR", "MATCHED_SINGLE"),
            ({"request_aborted_returns":0,"claimed_request_aborted_returns":0,"successes_with_unbuffered":1,"claimed_success_returns":1,**zero},
             "CLAIMED_SUCCESS", "ZERO"),
            ({"claimed_request_aborted_returns":True}, "MALFORMED", "MATCHED_SINGLE"),
            ({"unmatched_cancel_callbacks":1}, "CLAIMED_REQUEST_ABORTED", "MALFORMED"),
        ]
        for bucket in ("unmatched_context","unmatched_attempt_serial","unmatched_no_claim",
                       "unmatched_no_active_attempt","unmatched_unsupported_dense_message","unmatched_invalid_message_type"):
            cases.append(({"unmatched_cancel_callbacks":1,"observed_cancel_callbacks":2,bucket:1},
                          "CLAIMED_REQUEST_ABORTED",bucket.upper()))
        for updates, returned, callback in cases:
            row=copy.deepcopy(base)
            row["copyfile2"].update(updates)
            self.assertEqual(b.classify_profile_count_evidence(row["copyfile2"]), (returned,callback))
            with self.assertRaises(ValueError):
                b.validate_profile_metrics(row,"existing",512*b.MIB,True)

    def test_exact_one_file_absence_and_final_cleanup_guard(self):
        import hashlib
        with tempfile.TemporaryDirectory() as t:
            session = Path(t)
            trial = session / "trial-synthetic"
            source, dest = trial / "source", trial / "dest"
            source.mkdir(parents=True)
            dest.mkdir()
            nonce = "synthetic-marker"
            (trial / b.MARKER).write_text(nonce, encoding="ascii")
            name = "large-1m.bin"
            data = b"tiny synthetic data"
            (source / name).write_bytes(data)
            expected = {name: (len(data), hashlib.sha256(data).hexdigest())}
            self.assertEqual(b.validate_profile_cancelled_absence(dest, expected, set()),
                             {"complete_files":0,"partial_files":0})
            landed = dest / "source"
            landed.mkdir()
            self.assertEqual(b.validate_profile_cancelled_absence(dest, expected, set()),
                             {"complete_files":0,"partial_files":0})
            leaf = landed / name
            leaf.write_bytes(data[:2])
            # Ordinary cancellation still allows verified prefix; profile never does.
            self.assertEqual(b.validate_cancelled(landed, source, expected, set())["partial_files"], 1)
            with self.assertRaises(ValueError):
                b.validate_profile_cancelled_absence(dest, expected, set())
            with self.assertRaises(ValueError):
                b.cleanup_fixture(trial, session, nonce, expected)
            self.assertTrue((trial / b.MARKER).exists() and (source / name).exists() and leaf.exists())
            leaf.unlink()
            (landed / "unexpected").mkdir()
            with self.assertRaises(ValueError):
                b.validate_profile_cancelled_absence(dest, expected, set())
            with self.assertRaises(ValueError):
                b.cleanup_fixture(trial, session, nonce, expected)
            self.assertTrue((source / name).exists())
            (landed / "unexpected").rmdir()
            (source / name).write_bytes(b"late synthetic source drift")
            with self.assertRaises(ValueError):
                b.cleanup_fixture(trial, session, nonce, expected)
            self.assertTrue((trial / b.MARKER).exists() and (source / name).exists())
            (source / name).write_bytes(data)
            b.cleanup_fixture(trial, session, nonce, expected)
            self.assertFalse(trial.exists())

    def test_profile_absence_only_file_not_found_and_plain_paths(self):
        import stat
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as t:
            dest = Path(t) / "dest"
            dest.mkdir()
            landed = dest / "source"
            landed.mkdir()
            name = "large-1m.bin"
            leaf = landed / name
            expected = {name: (1, "a"*64)}
            native_lstat = type(leaf).lstat
            for target in (dest, landed, leaf):
                def reparse(path, target=target):
                    if path == target:
                        return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=b.REPARSE)
                    return native_lstat(path)
                with patch.object(type(leaf), "lstat", reparse):
                    with self.assertRaises(ValueError):
                        b.validate_profile_cancelled_absence(dest, expected, set())
            for errno in (PermissionError, NotADirectoryError):
                def inaccessible(path, errno=errno):
                    if path == leaf:
                        raise errno("synthetic refusal")
                    return native_lstat(path)
                with patch.object(type(leaf), "lstat", inaccessible):
                    with self.assertRaises(errno):
                        b.validate_profile_cancelled_absence(dest, expected, set())
            self.assertEqual(b.validate_profile_cancelled_absence(dest, expected, set())["partial_files"], 0)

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
                     cancel_gate="PASS" if cancel else None, complete_files=0, partial_files=0)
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
        with self.assertRaises(ValueError):
            b.validate_profile_metrics(metrics("existing",fallback=True,cancel=True),"existing",512*b.MIB,True)
        for updates in ({"successes_with_unbuffered":1}, {"fallback_attempts":1},
                        {"calls_without_unbuffered":1}, {"policy_removed_unbuffered":1}):
            r=metrics("existing",cancel=True)
            r["copyfile2"].update(updates)
            with self.assertRaises(ValueError):
                b.validate_profile_metrics(r,"existing",512*b.MIB,True)


if __name__=="__main__":
    unittest.main()
