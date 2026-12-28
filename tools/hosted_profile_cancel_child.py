"""Review-only four-arm cancellation correctness boundary, no speed benchmark.

The independently checked standard-account supervisor supplies an exact clean
environment and read-only staged payload. Reuse its established token, path,
fixture and report primitives. Never invoke ordinary smoke or matched timing.
"""
import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

# -I -S -B excludes caller/site paths. Add only the exact code directory, not
# the account's writable work directory or any inherited module search path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import hosted_transfer_child as shared
import transfer_benchmark as bench
import transfer_buffer_profile as profile

SIZE = 1024
TOTAL = SIZE * bench.MIB
WORKLOAD = "profile-1024"
CACHE = "as-generated"
PLAN = ((0, "candidate", "existing"), (0, "candidate", "buffered"),
        (0, "baseline", "existing"), (0, "baseline", "buffered"))
STAGES = ("environment", "token", "binary_preflight", "fixture_preflight",
          "candidate_discovery", "baseline_discovery", "harness", "result_schema", "complete")
REASONS = {"ENVIRONMENT_REJECTED", "TOKEN_REJECTED", "BINARY_PATH_OR_HASH",
           "TEMP_ROOT_OR_FIXTURE_REJECTED", "DISCOVERY_REJECTED", "PROFILE_SUPERVISOR_FAILED",
           "PROFILE_ROW_INVALID", "NO_RECORDED_ARM", "PREPARATION_ONLY",
           "PROGRESS_DEADLINE", "CANCEL_CALLBACK_UNVERIFIED", "NATIVE_RETURN_UNVERIFIED",
           "COMPLETED_BEFORE_CANCEL", "CANCEL_LATENCY_INVALID", "POLICY_EVIDENCE_REJECTED",
           "NATIVE_CHILD_TIMEOUT", "NATIVE_PROCESS_NONZERO", "NATIVE_RESULT_INVALID",
           "NATIVE_PROTOCOL_REJECTED", "NATIVE_PROGRESS_UNVERIFIED",
           "FIXTURE_GUARD_REJECTED", "FIXTURE_INTEGRITY_REJECTED", "FIXTURE_CLEANUP_REJECTED",
           "INTEGRITY_OR_CLEANUP_REJECTED",
           "REPORT_REJECTED", "SUCCESS"}


def profile_environment(windows, work, account, machine, tracking):
    result = shared.expected_environment(windows, work, account, machine, tracking)
    result["ARKE_BENCH_BUFFER_PROFILE"] = "YES"
    return result


def verify_manifest(m, candidate_hash, baseline_hash):
    shared.keys(m, "schema candidate_source_parent baseline_source_parent candidate_exe_sha256 baseline_exe_sha256 filesystem tier size_mib cache external_timeout_required")
    shared.digest(candidate_hash)
    shared.digest(baseline_hash)
    shared.require(candidate_hash != baseline_hash and type(m["schema"]) is int and m["schema"] == 1
                   and m["candidate_source_parent"] == shared.BASE and m["baseline_source_parent"] == shared.UPSTREAM
                   and m["candidate_exe_sha256"] == candidate_hash and m["baseline_exe_sha256"] == baseline_hash
                   and m["filesystem"] == "NTFS" and m["tier"] == "cancel"
                   and type(m["size_mib"]) is int and m["size_mib"] == SIZE and m["cache"] == CACHE
                   and m["external_timeout_required"] is True)


def verify_row(row, arm):
    shared.keys(row, "kind variant backend workload cache trial seed bytes files fixture source_manifest_sha256 buffer_policy schema mode outcome error elapsed_seconds cpu_seconds sampled_peak_working_set_bytes sampled_peak_commit_bytes cancel_latency_seconds cancel_trigger cancel_progress_bytes engine_paths copyfile2 flush_seconds api_plus_flush_seconds complete_files partial_files integrity cancel_gate")
    trial, variant, policy = arm
    shared.require(type(row["schema"]) is int and row["schema"] == 1
                   and type(row["trial"]) is int and row["trial"] == trial
                   and row["variant"] == variant and row["buffer_policy"] == policy
                   and row["kind"] == row["mode"] == "cancel" and row["backend"] == "arke"
                   and row["workload"] == WORKLOAD and row["cache"] == CACHE
                   and type(row["seed"]) is int and row["seed"] == 0x41524B45
                   and type(row["bytes"]) is int and row["bytes"] == TOTAL
                   and type(row["files"]) is int and row["files"] == 1
                   and type(row["fixture"]) is str and re.fullmatch(r"trial-[0-9a-f]{32}", row["fixture"])
                   and row["outcome"] == "cancelled" and row["integrity"] is True
                   and row["cancel_gate"] == "PASS" and row["error"] is None)
    shared.digest(row["source_manifest_sha256"])
    shared.number(row["elapsed_seconds"], 1e-9, 180)
    if row["cpu_seconds"] is not None:
        shared.number(row["cpu_seconds"], 0, 10_000)
    for k in ("sampled_peak_working_set_bytes", "sampled_peak_commit_bytes"):
        if row[k] is not None:
            shared.require(type(row[k]) is int and 0 <= row[k] <= 256 << 30)
    shared.require(type(row["complete_files"]) is int and type(row["partial_files"]) is int
                   and row["complete_files"] == row["partial_files"] == 0)
    bench.validate_profile_metrics(row, policy, TOTAL, True)
    # No copy speed, ordinary elapsed, cpu/memory, private fixture IDs or paths
    # may leave this boundary. Cancellation latency is a correctness gate.
    return {k: row[k] for k in ("variant", "buffer_policy", "outcome", "cancel_gate",
                                "cancel_trigger", "cancel_progress_bytes", "cancel_latency_seconds",
                                "copyfile2", "complete_files", "partial_files", "integrity")}


def validate_report(envelope, candidate_hash, baseline_hash):
    shared.keys(envelope, "proof manifest rows summary")
    shared.keys(envelope["proof"], " ".join(shared.PROOF))
    shared.require(all(type(envelope["proof"][k]) is bool and envelope["proof"][k] is v
                       for k, v in shared.PROOF.items()))
    verify_manifest(envelope["manifest"], candidate_hash, baseline_hash)
    rows = envelope["rows"]
    shared.require(type(rows) is list and len(rows) == len(PLAN))
    sanitized = [verify_row(row, arm) for row, arm in zip(rows, PLAN)]
    shared.require(len({r["source_manifest_sha256"] for r in rows}) == 1
                   and len({r["fixture"] for r in rows}) == len(PLAN))
    summary = envelope["summary"]
    shared.keys(summary, "tier workload_mib cache planned recorded complete cancel_gates")
    shared.require(type(summary["complete"]) is bool and summary["complete"] is True
                   and type(summary["workload_mib"]) is int and type(summary["planned"]) is int
                   and type(summary["recorded"]) is int)
    shared.keys(summary["cancel_gates"], "candidate/existing candidate/buffered baseline/existing baseline/buffered")
    for gate in summary["cancel_gates"].values():
        shared.keys(gate, "gate copyfile2_attempt_observed")
        shared.require(gate["gate"] == "PASS" and gate["copyfile2_attempt_observed"] is True)
    shared.require(summary == profile.summarize(rows, "cancel", SIZE, CACHE))
    return {"proof": shared.PROOF, "manifest": envelope["manifest"], "arms": sanitized,
            "matched_source_manifest_sha256": rows[0]["source_manifest_sha256"],
            "classification": "CANCELLATION_CORRECTNESS_ONLY", "verified_arms": len(PLAN)}


COMPLETE_CALLBACK_EVIDENCE = "ALL_ARMS_MATCHED_SINGLE_OR_DOUBLE"


def diagnostic(stage, reason, verified=0):
    # Evidence describes the first unverified arm, or all four only after
    # successful full validation. Missing evidence is unknown, not zero.
    complete = stage == "complete" and reason == "SUCCESS" and verified == len(PLAN)
    return {"schema": 3, "stage": stage, "reason": reason, "verified_arms": verified,
            "first_unverified_arm": None if verified == len(PLAN) else "/".join(PLAN[verified][1:]),
            "native_return_evidence": "CLAIMED_REQUEST_ABORTED" if complete else None,
            "callback_evidence": COMPLETE_CALLBACK_EVIDENCE if complete else None}


def validate_diagnostic(d):
    shared.keys(d, "schema stage reason verified_arms first_unverified_arm native_return_evidence callback_evidence")
    n = d["verified_arms"]
    shared.require(type(d["schema"]) is int and d["schema"] == 3 and d["stage"] in STAGES
                   and d["reason"] in REASONS and type(n) is int and 0 <= n <= len(PLAN)
                   and d["first_unverified_arm"] == (None if n == len(PLAN) else "/".join(PLAN[n][1:])))
    shared.require(d["stage"] in ("harness", "result_schema", "complete") or n == 0)
    reasons = {
        "environment": {"ENVIRONMENT_REJECTED"},
        "token": {"TOKEN_REJECTED"},
        "binary_preflight": {"BINARY_PATH_OR_HASH"},
        "fixture_preflight": {"TEMP_ROOT_OR_FIXTURE_REJECTED"},
        "candidate_discovery": {"DISCOVERY_REJECTED"},
        "baseline_discovery": {"DISCOVERY_REJECTED"},
        "harness": REASONS - {"ENVIRONMENT_REJECTED", "TOKEN_REJECTED", "BINARY_PATH_OR_HASH",
                              "TEMP_ROOT_OR_FIXTURE_REJECTED", "DISCOVERY_REJECTED",
                              "REPORT_REJECTED", "SUCCESS"},
        "result_schema": {"REPORT_REJECTED"},
        "complete": {"SUCCESS"},
    }
    shared.require(d["reason"] in reasons[d["stage"]])
    returned, callback = d["native_return_evidence"], d["callback_evidence"]
    shared.require((returned is None and callback is None)
                   or (type(returned) is str and returned in bench.RETURN_EVIDENCE
                       and type(callback) is str and callback in (bench.CALLBACK_EVIDENCE | {COMPLETE_CALLBACK_EVIDENCE})))
    if d["stage"] == "complete":
        shared.require(n == len(PLAN) and returned == "CLAIMED_REQUEST_ABORTED" and callback == COMPLETE_CALLBACK_EVIDENCE)
    elif d["stage"] != "harness":
        shared.require(returned is None and callback is None)
    else:
        shared.require(callback != COMPLETE_CALLBACK_EVIDENCE)
    if d["reason"] == "CANCEL_CALLBACK_UNVERIFIED":
        shared.require(callback is not None and callback not in bench.MATCHED_CALLBACK_EVIDENCE)
    if d["reason"] == "NATIVE_RETURN_UNVERIFIED":
        shared.require(returned is not None and returned != "CLAIMED_REQUEST_ABORTED" and callback in bench.MATCHED_CALLBACK_EVIDENCE)
    return d


def failure_reason(session, row, arm, evidence=None):
    # Examine only an exact synthetic native log, and emit only fixed reason
    # codes. No arbitrary strings, paths, raw records, or numerical samples.
    if row.get("outcome") == "timeout":
        return "NATIVE_CHILD_TIMEOUT"
    if row.get("outcome") == "done":
        if evidence is not None:
            returned, callback = bench.classify_profile_count_evidence(row.get("copyfile2"))
            evidence["native_return_evidence"] = returned
            evidence["callback_evidence"] = callback
        return "COMPLETED_BEFORE_CANCEL"
    # Known exact supervisor messages or reviewed fixed prefixes only.
    # They classify a boundary, never publish the message or its path.
    error = row.get("error")
    if error in ("profile cancellation left target file",
                 "profile cancellation left unexpected residual inventory",
                 "profile cancellation left unexpected destination entry",
                 "profile destination changed during validation",
                 "profile destination parent not a known plain directory",
                 "profile destination container not a plain directory"):
        return "FIXTURE_INTEGRITY_REJECTED"
    if error in ("profile cancellation residual inventory changed before cleanup",
                 "profile cancellation source changed before cleanup"):
        return "FIXTURE_CLEANUP_REJECTED"
    reason = shared.known_reason(error)
    if reason in {"DISK_RESERVE", "SUITE_DEADLINE", "FIXTURE_REPARSE_OR_SPECIAL"}:
        return "FIXTURE_GUARD_REJECTED"
    if reason in {"INVENTORY_MISMATCH", "SHA_MISMATCH", "DESTINATION_LAYOUT"}:
        return "FIXTURE_INTEGRITY_REJECTED"
    if reason == "FIXTURE_CLEANUP":
        return "FIXTURE_CLEANUP_REJECTED"
    if type(error) is str and re.fullmatch(r"benchmark process exited -?[0-9]{1,10}", error):
        return "NATIVE_PROCESS_NONZERO"
    fixture = row.get("fixture")
    if type(fixture) is not str or not re.fullmatch(r"trial-[0-9a-f]{32}", fixture):
        return "PROFILE_ROW_INVALID"
    try:
        log = session / (fixture + ".log")
        if not log.exists():
            return "PROFILE_SUPERVISOR_FAILED"
        try:
            result = bench.parse_metrics(shared.read_bounded(log), test_name=bench.PROFILE_TEST_NAME)
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            return "NATIVE_PROTOCOL_REJECTED"
        # Derive these two independent enums from exact counters, before
        # selecting a single primary reason. Never copy raw fields.
        returned, callback = bench.classify_profile_count_evidence(result.get("copyfile2"))
        if evidence is not None:
            evidence["native_return_evidence"] = returned
            evidence["callback_evidence"] = callback
        if result.get("outcome") == "done":
            return "COMPLETED_BEFORE_CANCEL"
        if result.get("outcome") != "cancelled":
            return "NATIVE_RESULT_INVALID"
        if result.get("cancel_trigger") == "preparation_deadline":
            return "PREPARATION_ONLY"
        if result.get("cancel_trigger") == "progress_deadline":
            return "PROGRESS_DEADLINE"
        observed = result.get("cancel_progress_bytes")
        if result.get("cancel_trigger") != "reported_progress" or type(observed) is not int or not 0 < observed < TOTAL:
            return "NATIVE_PROGRESS_UNVERIFIED"
        latency = result.get("cancel_latency_seconds")
        if type(latency) not in (float, int) or not math.isfinite(latency) or not 0 <= latency <= 3:
            return "CANCEL_LATENCY_INVALID"
        if callback not in bench.MATCHED_CALLBACK_EVIDENCE:
            return "CANCEL_CALLBACK_UNVERIFIED"
        if returned != "CLAIMED_REQUEST_ABORTED":
            return "NATIVE_RETURN_UNVERIFIED"
        try:
            bench.validate_profile_metrics(result, arm[2], TOTAL, True)
        except (ValueError, TypeError, KeyError, OverflowError):
            return "POLICY_EVIDENCE_REJECTED"
        return "INTEGRITY_OR_CLEANUP_REJECTED"
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return "NATIVE_RESULT_INVALID"


def read_session(work, candidate_hash, baseline_hash):
    # Exactly one new session in the synthetic work root (no recursive search).
    sessions = []
    for i, entry in enumerate(work.iterdir()):
        shared.require(i < 32)
        if re.fullmatch(r"arke-transfer-bench-[a-z0-9_]{8,32}", entry.name):
            sessions.append(shared.plain(entry, True))
    if not sessions:
        return None, diagnostic("harness", "NO_RECORDED_ARM")
    shared.require(len(sessions) == 1)
    session = sessions[0]
    manifest = shared.bounded_json(shared.read_bounded(session / "profile-manifest.json"))
    verify_manifest(manifest, candidate_hash, baseline_hash)
    path = session / "profile-results.jsonl"
    lines = shared.read_bounded(path).splitlines() if path.exists() else []
    if len(lines) > len(PLAN):
        return None, diagnostic("harness", "PROFILE_ROW_INVALID")
    verified, digest, fixtures = 0, None, set()
    rows = []
    for line, arm in zip(lines, PLAN):
        try:
            row = shared.bounded_json(line)
            shared.require(type(row) is dict and (row.get("trial"), row.get("variant"), row.get("buffer_policy")) == arm)
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            return None, diagnostic("harness", "PROFILE_ROW_INVALID", verified)
        try:
            verify_row(row, arm)
            shared.require(digest is None or digest == row["source_manifest_sha256"])
            shared.require(row["fixture"] not in fixtures)
            digest = row["source_manifest_sha256"]
            fixtures.add(row["fixture"])
        except (ValueError, TypeError, KeyError, OverflowError):
            detail = diagnostic("harness", "PROFILE_ROW_INVALID", verified)
            detail["reason"] = failure_reason(session, row, arm, detail)
            return None, detail
        rows.append(row)
        verified += 1
    if verified != len(PLAN):
        return None, diagnostic("harness", "NO_RECORDED_ARM", verified)
    try:
        summary = shared.bounded_json(shared.read_bounded(session / "profile-summary.json"))
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return None, diagnostic("result_schema", "REPORT_REJECTED", verified)
    return {"proof": shared.PROOF, "manifest": manifest, "rows": rows, "summary": summary}, diagnostic("result_schema", "REPORT_REJECTED", verified)


def run_child(args):
    root = shared.plain(Path(args.stage), True)
    out = shared.plain(root / "out", True)
    status = out / "standard-status.txt"
    diag = diagnostic("environment", "ENVIRONMENT_REJECTED")
    code = "FAIL_ENVIRONMENT"
    try:
        work = shared.plain(root / "work", True)
        shared.require(str(Path.cwd()) == str(work))
        shared.verify_environment(os.environ, profile_environment(args.windows, str(work),
                                                               args.account, args.machine, args.tracking))
        code = "FAIL_TOKEN"
        diag = diagnostic("token", "TOKEN_REJECTED")
        payload = shared.plain(root / "payload", True)
        shared.require(Path(__file__).resolve().parent == payload.resolve(strict=True))
        shared.verify_token(args.windows, args.sid, bench)

        code = "FAIL_PREFLIGHT"
        diag = diagnostic("binary_preflight", "BINARY_PATH_OR_HASH")
        candidate, baseline = shared.plain(Path(args.candidate)), shared.plain(Path(args.baseline))
        for exe, variant, expected in ((candidate, "candidate", args.candidate_hash),
                                       (baseline, "baseline", args.baseline_hash)):
            shared.require(exe.parent == shared.plain(payload / variant, True)
                           and re.fullmatch(r"arke_platform-[a-z0-9]+\.exe", exe.name)
                           and bench.hash_file(exe)[1] == expected)
        shared.require(candidate != baseline and args.candidate_hash != args.baseline_hash)
        diag = diagnostic("fixture_preflight", "TEMP_ROOT_OR_FIXTURE_REJECTED")
        shared.fixture_preflight(work, bench, {})
        profile.ntfs_root(work)
        for exe, variant in ((candidate, "candidate"), (baseline, "baseline")):
            diag = diagnostic(variant + "_discovery", "DISCOVERY_REJECTED")
            shared.discover_standard(exe, variant, work, {}, test=bench.PROFILE_TEST_NAME)

        code = "FAIL_HARNESS"
        diag = diagnostic("harness", "PROFILE_SUPERVISOR_FAILED")
        # Reuse the exact reviewed profile driver, no alternate native path.
        # Fixed arguments only; no smoke, matched timing, or caller override.
        shared.require(tuple(profile.schedule("cancel")) == PLAN)
        original_argv = sys.argv
        try:
            sys.argv = [str(payload / "transfer_buffer_profile.py"),
                        "--candidate-exe", str(candidate), "--baseline-exe", str(baseline),
                        "--tier", "cancel", "--size", str(SIZE), "--cache", CACHE,
                        "--deadline-min", "15"]
            result = profile.main()
        finally:
            sys.argv = original_argv
        envelope, diag = read_session(work, args.candidate_hash, args.baseline_hash)
        shared.require(type(result) is int and result == 0 and envelope is not None)
        code = "FAIL_SCHEMA"
        validate_report(envelope, args.candidate_hash, args.baseline_hash)
        with (out / "private-report.json").open("x", encoding="utf-8") as f:
            json.dump(envelope, f, allow_nan=False)
        diag = diagnostic("complete", "SUCCESS", len(PLAN))
        code = "PASS_PROFILE_CANCEL"
    except (OSError, ValueError, TypeError, KeyError, OverflowError, subprocess.SubprocessError, SystemExit):
        # Fixed status and diagnostic only; the outer supervisor drains raw
        # child streams and never publishes private synthetic logs.
        pass
    validate_diagnostic(diag)
    with (out / "diagnostics.json").open("x", encoding="ascii") as f:
        json.dump(diag, f, allow_nan=False)
    status.write_text(code, encoding="ascii")
    return 0 if code == "PASS_PROFILE_CANCEL" else 2


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="action", required=True)
    run = sub.add_parser("run")
    for key in ("stage", "windows", "account", "machine", "sid", "candidate", "baseline",
                "candidate-hash", "baseline-hash"):
        run.add_argument("--" + key, required=True)
    run.add_argument("--tracking", default="")
    diag = sub.add_parser("validate-diagnostic")
    diag.add_argument("--input", required=True)
    validate = sub.add_parser("validate-only")
    for key in ("input", "harness", "candidate-hash", "baseline-hash"):
        validate.add_argument("--" + key, required=True)
    args = p.parse_args()
    if args.action == "run":
        return run_child(args)
    try:
        value = shared.bounded_json(shared.read_bounded(Path(args.input)))
        if args.action == "validate-diagnostic":
            safe = validate_diagnostic(value)
        else:
            shared.require(Path(args.harness).resolve(strict=True) == Path(bench.__file__).resolve(strict=True))
            safe = validate_report(value, args.candidate_hash, args.baseline_hash)
        print(json.dumps(safe, allow_nan=False, separators=(",", ":")))
        return 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
