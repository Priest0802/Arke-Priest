"""Fixed four-arm coordinated native correctness driver; isolated hosted VM only."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hosted_transfer_child as shared
import transfer_benchmark as bench
import transfer_buffer_profile as profile
import coordinated_cancel_protocol as coord

STAGES = {
    "environment": {"ENVIRONMENT_REJECTED"}, "token": {"TOKEN_REJECTED"},
    "binary_preflight": {"BINARY_PATH_OR_HASH"},
    "fixture_preflight": {"FIXTURE_PREFLIGHT_REJECTED"},
    "candidate_discovery": {"DISCOVERY_REJECTED"},
    "baseline_discovery": {"DISCOVERY_REJECTED"},
    "discovery_cleanup": {"DISCOVERY_CLEANUP_REJECTED"},
    "harness": {"FIXTURE_OR_SUITE_REJECTED", "NATIVE_CHILD_TIMEOUT",
                "NATIVE_PROCESS_NONZERO", "NATIVE_PROTOCOL_REJECTED",
                "NATIVE_COMPLETED_BEFORE_CANCEL", "INTEGRITY_OR_CLEANUP_REJECTED"} | coord.TERMINAL,
    "result_schema": {"REPORT_REJECTED"}, "complete": {"SUCCESS"},
}
STATUS = {
    "environment": "FAIL_ENVIRONMENT", "token": "FAIL_TOKEN",
    "binary_preflight": "FAIL_PREFLIGHT", "fixture_preflight": "FAIL_PREFLIGHT",
    "candidate_discovery": "FAIL_PREFLIGHT", "baseline_discovery": "FAIL_PREFLIGHT",
    "discovery_cleanup": "FAIL_PREFLIGHT", "harness": "FAIL_HARNESS",
    "result_schema": "FAIL_SCHEMA", "complete": "PASS_COORDINATED_CANCEL",
}
ARM_NAMES = tuple(v + "/" + p for v, p in coord.PLAN)

def environment(windows, work, account, machine, tracking):
    result = shared.expected_environment(windows, work, account, machine, tracking)
    result.update(ARKE_BENCH_BUFFER_PROFILE="YES", ARKE_BENCH_COORDINATED_CANCEL="YES")
    return result

def diagnostic(stage, reason, verified=0):
    return {"schema": 1, "stage": stage, "reason": reason, "verified_arms": verified,
            "verified_prefix": list(ARM_NAMES[:verified]),
            "first_unverified_arm": ARM_NAMES[verified] if verified < 4 and stage == "harness" else None}

def validate_diagnostic(d):
    shared.keys(d, "schema stage reason verified_arms verified_prefix first_unverified_arm")
    shared.require(type(d["schema"]) is int and d["schema"] == 1
                   and type(d["stage"]) is str and d["stage"] in STAGES
                   and type(d["reason"]) is str and d["reason"] in STAGES[d["stage"]])
    n = d["verified_arms"]
    shared.require(type(n) is int and 0 <= n <= 4)
    shared.require((n == 4 if d["stage"] in ("complete", "result_schema")
                    else n < 4 if d["stage"] == "harness" else n == 0))
    expected = diagnostic(d["stage"], d["reason"], n)
    shared.require(d == expected)
    return expected

def manifest(candidate_hash, baseline_hash):
    return {"schema": 1, "candidate_source_parent": shared.BASE,
            "baseline_source_parent": shared.UPSTREAM,
            "candidate_exe_sha256": candidate_hash, "baseline_exe_sha256": baseline_hash,
            "filesystem": "NTFS", "tier": "coordinated_cancel", "size_mib": 1024,
            "cache": "as-generated", "external_timeout_required": True}

def write_new(path, value):
    with path.open("x", encoding="utf-8") as f:
        json.dump(value, f, allow_nan=False, separators=(",", ":"))

def clear_discovery(work):
    """Exactly two own exclusive-created logs after successful exact discovery."""
    names = {"private-discovery-" + v + ".log" for v in ("candidate", "baseline")}
    shared.require({p.name for p in work.iterdir()} == names)
    paths = [shared.plain(work / n) for n in sorted(names)]
    for p in paths:
        # Independently repeat exact discovery validation before touching anything.
        lines = shared.read_bounded(p).splitlines()
        shared.require(lines.count(coord.TEST_NAME + ": test") == 1
                       and sum(line.endswith(": test") for line in lines) == 1)
    for p in paths:
        shared.plain(p).unlink()
    shared.require(not list(work.iterdir()))

def failure_reason(session, row, variant, policy):
    """Only fixed categories, never raw row/error/path. Nonpass cannot count."""
    try:
        shared.require(type(row) is dict and row.get("variant") == variant
                       and row.get("buffer_policy") == policy and row.get("kind") == "coordinated_cancel"
                       and type(row.get("fixture")) is str and re.fullmatch(r"trial-[0-9a-f]{32}", row["fixture"])
                       and row.get("stop") is True and row.get("integrity") is False)
        if row.get("outcome") == "timeout":
            return "NATIVE_CHILD_TIMEOUT"
        shared.require(row.get("outcome") == "error")
        error = row.get("error")
        if type(error) is str and re.fullmatch(r"benchmark process exited -?[0-9]{1,10}", error):
            return "NATIVE_PROCESS_NONZERO"
        log = shared.plain(session / (row["fixture"] + ".log"))
        shared.require(log.stat().st_size <= 8 * bench.MIB)
        native = coord.parse(log.read_text(encoding="utf-8"))
        try:
            coord.validate_native(native, policy)
        except (ValueError, TypeError, KeyError, OverflowError):
            # A fixed reason is accepted only from a typed, exact coordinated row
            # with expected arm identity, not arbitrary error/status strings.
            shared.require(type(native["schema"]) is int and native["schema"] == 1
                           and native["classification"] == coord.CLASSIFICATION
                           and native["backend"] == "arke" and native["mode"] == "coordinated_cancel"
                           and type(native["bytes"]) is int and native["bytes"] == coord.TOTAL
                           and type(native["files"]) is int and native["files"] == 1
                           and native["buffer_policy"] == policy
                           and type(native["outcome"]) is str and native["outcome"] in ("done", "cancelled", "error"))
            c = native["coordination"]
            coord.exact(c, coord.COORD)
            for key in coord.CLOCKS:
                shared.require(c[key] is None or type(c[key]) is int and 0 <= c[key] <= 180_000_000_000)
            shared.require(c["witness_bytes"] is None or type(c["witness_bytes"]) is int and 0 <= c["witness_bytes"] <= coord.TOTAL)
            coord.integer(native["end_ns"], 1, 180_000_000_000)
            shared.require(type(native["engine_paths"]) is list and native["engine_paths"] in ([], ["fast copy"]))
            returned, callback = bench.classify_profile_count_evidence(native["copyfile2"])
            shared.require(returned != "MALFORMED" and callback != "MALFORMED")
            if c["status"] == "INCONCLUSIVE" and type(c["reason"]) is str and c["reason"] in coord.TERMINAL:
                return c["reason"]
            if native["outcome"] == "done":
                return "NATIVE_COMPLETED_BEFORE_CANCEL"
            return "NATIVE_PROTOCOL_REJECTED"
        return "INTEGRITY_OR_CLEANUP_REJECTED"
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return "NATIVE_PROTOCOL_REJECTED"

def run_arms(work, candidate, baseline, candidate_hash, baseline_hash, *, clock=time.monotonic):
    """Fixed schedule, exclusive session, stop after first failure; no retry."""
    session = shared.plain(Path(tempfile.mkdtemp(prefix="arke-transfer-bench-", dir=work)), True)
    m = manifest(candidate_hash, baseline_hash)
    write_new(session / "profile-manifest.json", m)
    deadline = clock() + 15 * 60
    rows = []
    reason = "FIXTURE_OR_SUITE_REJECTED"
    with (session / "profile-results.jsonl").open("x", encoding="utf-8") as f:
        for variant, policy in coord.PLAN:
            try:
                if clock() >= deadline:
                    break
                row = bench.run_trial(session, candidate if variant == "candidate" else baseline,
                                      variant, "profile-1024", "as-generated", 0, deadline, True,
                                      profile_policy=policy, coordinated=True)
                try:
                    coord.validate_arm(row, variant, policy)
                except (ValueError, TypeError, KeyError, OverflowError):
                    reason = failure_reason(session, row, variant, policy)
                    break
                # Distinct case and matched generated source across every prefix.
                shared.require(all(r["fixture"] != row["fixture"] and
                                   r["source_manifest_sha256"] == row["source_manifest_sha256"] for r in rows))
                f.write(json.dumps(row, allow_nan=False, separators=(",", ":")) + "\n")
                f.flush()
                rows.append(row)
            except (OSError, ValueError, TypeError, KeyError, OverflowError, TimeoutError):
                reason = "FIXTURE_OR_SUITE_REJECTED"
                break
    complete = len(rows) == 4
    write_new(session / "profile-summary.json", {"classification": coord.CLASSIFICATION,
              "planned": 4, "verified": len(rows), "complete": complete})
    if not complete:
        return None, diagnostic("harness", reason, len(rows))
    envelope = {"classification": coord.CLASSIFICATION, "proof": dict(shared.PROOF), "manifest": m, "rows": rows}
    coord.validate_envelope(envelope, candidate_hash, baseline_hash)
    return envelope, diagnostic("complete", "SUCCESS", 4)

def run_child(args):
    root = shared.plain(Path(args.stage), True)
    out = shared.plain(root / "out", True)
    diag = diagnostic("environment", "ENVIRONMENT_REJECTED")
    try:
        work = shared.plain(root / "work", True)
        shared.require(str(Path.cwd()) == str(work))
        shared.verify_environment(os.environ, environment(args.windows, str(work), args.account, args.machine, args.tracking))
        diag = diagnostic("token", "TOKEN_REJECTED")
        payload = shared.plain(root / "payload", True)
        shared.require(Path(__file__).resolve().parent == payload.resolve(strict=True))
        shared.verify_token(args.windows, args.sid, bench)
        diag = diagnostic("binary_preflight", "BINARY_PATH_OR_HASH")
        candidate, baseline = shared.plain(Path(args.candidate)), shared.plain(Path(args.baseline))
        for exe, variant, digest in ((candidate, "candidate", args.candidate_hash), (baseline, "baseline", args.baseline_hash)):
            shared.digest(digest)
            shared.require(exe.parent == shared.plain(payload / variant, True)
                           and re.fullmatch(r"arke_platform-[a-z0-9]+\.exe", exe.name)
                           and bench.hash_file(exe)[1] == digest)
        shared.require(candidate != baseline and args.candidate_hash != args.baseline_hash)
        diag = diagnostic("fixture_preflight", "FIXTURE_PREFLIGHT_REJECTED")
        shared.require(not list(work.iterdir()))
        shared.fixture_preflight(work, bench, {})
        profile.ntfs_root(work)
        for exe, variant in ((candidate, "candidate"), (baseline, "baseline")):
            diag = diagnostic(variant + "_discovery", "DISCOVERY_REJECTED")
            shared.discover_standard(exe, variant, work, {}, test=coord.TEST_NAME)
        diag = diagnostic("discovery_cleanup", "DISCOVERY_CLEANUP_REJECTED")
        clear_discovery(work)
        diag = diagnostic("harness", "FIXTURE_OR_SUITE_REJECTED")
        envelope, diag = run_arms(work, candidate, baseline, args.candidate_hash, args.baseline_hash)
        if envelope is not None:
            diag = diagnostic("result_schema", "REPORT_REJECTED", 4)
            coord.validate_envelope(envelope, args.candidate_hash, args.baseline_hash)
            write_new(out / "private-report.json", envelope)
            diag = diagnostic("complete", "SUCCESS", 4)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, subprocess.SubprocessError, SystemExit, RecursionError):
        pass
    write_new(out / "diagnostics.json", validate_diagnostic(diag))
    with (out / "standard-status.txt").open("x", encoding="ascii") as f:
        f.write(STATUS[diag["stage"]])
    return 0 if diag["stage"] == "complete" else 2

def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="action", required=True)
    run = sub.add_parser("run")
    for key in ("stage", "windows", "account", "machine", "sid", "candidate", "baseline", "candidate-hash", "baseline-hash"):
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
            safe = coord.validate_envelope(value, args.candidate_hash, args.baseline_hash)
        print(json.dumps(safe, allow_nan=False, separators=(",", ":")))
        return 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
