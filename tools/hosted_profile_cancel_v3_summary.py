"""Fixed public summary of the parent's already independently validated V3 report.

Never read raw native output / private report. Never publish paths, digests,
numeric timing, progress bytes, memory, or error strings.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hosted_profile_cancel_child as child
import hosted_transfer_child as shared
import transfer_benchmark as bench

PREFIX = "ARKE_PROFILE_CANCEL_RESULT_V3 "
FIELDS = ("variant buffer_policy outcome cancel_gate cancel_trigger cancel_progress_bytes "
          "cancel_latency_seconds copyfile2 complete_files partial_files integrity")


def summary(report, candidate_hash, baseline_hash):
    shared.keys(report, "proof manifest arms matched_source_manifest_sha256 classification verified_arms")
    shared.keys(report["proof"], " ".join(shared.PROOF))
    shared.require(all(type(report["proof"][k]) is bool and report["proof"][k] is v
                       for k, v in shared.PROOF.items()))
    child.verify_manifest(report["manifest"], candidate_hash, baseline_hash)
    shared.digest(report["matched_source_manifest_sha256"])
    shared.require(report["classification"] == "CANCELLATION_CORRECTNESS_ONLY"
                   and type(report["verified_arms"]) is int and report["verified_arms"] == 4
                   and type(report["arms"]) is list and len(report["arms"]) == len(child.PLAN) == 4)
    rows = []
    for row, (_, variant, policy) in zip(report["arms"], child.PLAN):
        shared.keys(row, FIELDS)
        shared.require(row["variant"] == variant and row["buffer_policy"] == policy
                       and row["outcome"] == "cancelled" and row["cancel_gate"] == "PASS"
                       and row["cancel_trigger"] == "reported_progress"
                       and row["integrity"] is True
                       and type(row["complete_files"]) is int and type(row["partial_files"]) is int
                       and row["complete_files"] == row["partial_files"] == 0)
        # Values below are already independently verified by the parent's V3
        # validate_report, including actual elapsed-vs-latency bound, which
        # is intentionally absent in its sanitized result. Do not invent it.
        shared.require(type(row["cancel_progress_bytes"]) is int
                       and 0 < row["cancel_progress_bytes"] < child.TOTAL)
        shared.number(row["cancel_latency_seconds"], 0, 3)
        counts = row["copyfile2"]
        returned, callback = bench.classify_profile_count_evidence(counts)
        first = int(policy == "existing")
        shared.require(returned == "CLAIMED_REQUEST_ABORTED" and callback in bench.MATCHED_CALLBACK_EVIDENCE
                       and counts["default_requested_unbuffered"] == 1
                       and counts["policy_removed_unbuffered"] == 1-first
                       and counts["calls_with_unbuffered"] == first
                       and counts["calls_without_unbuffered"] == 1-first
                       and counts["scoped_attempts_started"] == counts["scoped_attempts_returned"] == 1
                       and counts["qualified_cancel_claims"] == counts["matched_cancel_attempts"] == 1
                       and counts["matched_cancel_callbacks"] in (1,2)
                       and counts["claimed_return_cancel_callbacks"] == counts["matched_cancel_callbacks"]
                       and counts["request_aborted_returns"] == counts["claimed_request_aborted_returns"] == 1
                       and all(counts[k] == 0 for k in ("fallback_attempts", "successes_with_unbuffered",
                          "successes_without_unbuffered", "other_error_returns", "claimed_success_returns",
                          "claimed_other_error_returns", "unmatched_cancel_callbacks",
                          "active_attempts_at_snapshot", "lifecycle_invalid", "callback_count_overflow")))
        rows.append({"arm": variant+"/"+policy, "native_return": returned, "callback_evidence": callback,
                     "attempts": 1, "responses": counts["matched_cancel_callbacks"],
                     "unbuffered_requested": 1, "unbuffered_removed": 1-first,
                     "unbuffered_calls": first, "buffered_calls": 1-first, "fallbacks": 0,
                     "source_integrity_verified": True, "target_absence_verified": True,
                     "qualified_progress_and_latency_verified": True})
    return {"schema": 3, "classification": "CANCELLATION_CORRECTNESS_ONLY",
            "proof": dict(shared.PROOF), "verified_arms": 4, "arms": rows}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True)
    p.add_argument("--candidate-hash", required=True)
    p.add_argument("--baseline-hash", required=True)
    args = p.parse_args()
    try:
        report = shared.bounded_json(shared.read_bounded(Path(args.input)))
        safe = summary(report, args.candidate_hash, args.baseline_hash)
        print(PREFIX + json.dumps(safe, allow_nan=False, separators=(",", ":")))
        return 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return 2


if __name__ == "__main__":
    sys.exit(main())
