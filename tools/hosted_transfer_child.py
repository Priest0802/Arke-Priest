"""Standard-account hosted diagnostic boundary; never a production launcher."""
import argparse
import csv
import importlib.util
import json
import math
import ntpath
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import shutil

BASE = "2de1f609ef5d36c3f3476fec4f1af8c7a0a2aa29"
UPSTREAM = "cbfdc017cd677908ac17f17ef2affb103f664a15"
WORKLOADS = {"large": (512 << 20, 1), "small": (32 << 20, 8192), "mixed": (344 << 20, 2185)}
VARIANTS = {"candidate", "baseline", "native"}
PROOF = {"standard_identity_verified": True, "medium_integrity": True,
         "administrator": False, "exact_environment_verified": True}
LIMIT = 1 << 20


def require(condition):
    if not condition:
        raise ValueError("boundary validation failed")


def expected_environment(windows, work, account, machine, tracking):
    system = ntpath.join(windows, "System32")
    home_drive, home_path = ntpath.splitdrive(work)
    require(re.fullmatch(r"[A-Za-z]:", home_drive) is not None
            and home_path.startswith("\\") and not home_path.startswith("\\\\"))
    result = {
        "SYSTEMROOT": windows, "WINDIR": windows,
        "SYSTEMDRIVE": ntpath.splitdrive(windows)[0],
        "COMSPEC": ntpath.join(system, "cmd.exe"),
        "PATH": system + ";" + windows,
        "TEMP": work, "TMP": work, "HOMEDRIVE": home_drive, "HOMEPATH": home_path,
        "USERNAME": account, "USERDOMAIN": machine,
        "ARKE_BENCH_DISPOSABLE_VM": "YES", "ARKE_CHANNEL": "dev",
    }
    if tracking:
        require(re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", tracking) is not None)
        result["RUNNER_TRACKING_ID"] = tracking
    return result


def verify_environment(actual, expected):
    # Windows names are case-insensitive. Do not log unexpected names or values.
    folded = {}
    for key, value in actual.items():
        require(key.upper() not in folded)
        folded[key.upper()] = value
    require(folded == expected)


def plain(path, directory=False):
    info = path.lstat()
    require(not (getattr(info, "st_file_attributes", 0) & 0x400))
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
    return path


def load_harness(path):
    spec = importlib.util.spec_from_file_location("reviewed_transfer_benchmark", plain(path))
    require(spec is not None and spec.loader is not None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def bounded_json(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result)
            result[key] = value
        return result
    return json.loads(text, object_pairs_hook=unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid number")))


def keys(value, expected):
    require(type(value) is dict and set(value) == set(expected.split()))


def number(value, low, high):
    require(type(value) in (float, int) and math.isfinite(value) and low <= value <= high)


def digest(value):
    require(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None)


def validate_report(envelope, candidate_hash, baseline_hash, aggregate):
    """Validate every output field, recompute comparisons, remove fixture IDs."""
    keys(envelope, "proof report")
    require(envelope["proof"] == PROOF)
    report = envelope["report"]
    keys(report, "manifest rows summary")
    m = report["manifest"]
    keys(m, "schema candidate_commit baseline_commit candidate_exe_sha256 baseline_exe_sha256 platform python cpu_count token_elevated cache workload repeats cancel_trials")
    digest(candidate_hash)
    digest(baseline_hash)
    require(m["schema"] == 1 and m["candidate_commit"] == BASE and m["baseline_commit"] == UPSTREAM
            and m["candidate_exe_sha256"] == candidate_hash and m["baseline_exe_sha256"] == baseline_hash
            and m["token_elevated"] is False and m["cache"] == "as-generated" and m["workload"] == "all"
            and m["repeats"] == 1 and m["cancel_trials"] == 0)
    require(type(m["platform"]) is str and re.fullmatch(r"Windows-[A-Za-z0-9_.-]{1,100}", m["platform"]) is not None)
    require(type(m["python"]) is str and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", m["python"]) is not None)
    require(type(m["cpu_count"]) is int and 1 <= m["cpu_count"] <= 512)
    require(type(report["rows"]) is list and len(report["rows"]) == 9)
    seen, manifests, sanitized = set(), {}, []
    for row in report["rows"]:
        keys(row, "kind variant backend workload cache trial seed bytes files fixture source_manifest_sha256 schema mode outcome error elapsed_seconds cpu_seconds sampled_peak_working_set_bytes sampled_peak_commit_bytes cancel_latency_seconds cancel_trigger engine_paths integrity")
        workload, variant = row["workload"], row["variant"]
        require(workload in WORKLOADS and variant in VARIANTS and (workload, variant) not in seen)
        seen.add((workload, variant))
        require(row["kind"] == row["mode"] == "copy" and row["schema"] == 1
                and row["backend"] == ("ifileoperation" if variant == "native" else "arke")
                and row["cache"] == "as-generated" and row["trial"] == 0 and row["seed"] == 0x41524B45
                and (row["bytes"], row["files"]) == WORKLOADS[workload]
                and row["outcome"] == "done" and row["integrity"] is True
                and row["error"] is None and row["cancel_latency_seconds"] is None and row["cancel_trigger"] is None)
        require(type(row["fixture"]) is str and re.fullmatch(r"trial-[0-9a-f]{32}", row["fixture"]) is not None)
        digest(row["source_manifest_sha256"])
        require(manifests.setdefault(workload, row["source_manifest_sha256"]) == row["source_manifest_sha256"])
        number(row["elapsed_seconds"], 1e-9, 180)
        if row["cpu_seconds"] is not None:
            number(row["cpu_seconds"], 0, 10_000)
        for name in ("sampled_peak_working_set_bytes", "sampled_peak_commit_bytes"):
            if row[name] is not None:
                require(type(row[name]) is int and 0 <= row[name] <= 256 << 30)
        paths = row["engine_paths"]
        require(type(paths) is list and len(paths) <= 2 and len(set(paths)) == len(paths)
                and all(path in {"fast copy", "copy engine"} for path in paths))
        require(not paths if variant == "native" else bool(paths))
        sanitized.append({k: v for k, v in row.items() if k != "fixture"})
    require(seen == {(w, v) for w in WORKLOADS for v in VARIANTS})
    # Recompute all nested output; comparison also rejects unexpected keys/strings.
    computed = {**aggregate(report["rows"], 1), "planned": 9, "attempted": 9,
                "stopped": None, "complete": True}
    require(report["summary"] == computed
            and len(computed["comparisons"]) == 6
            and all(r["gate"] == "SMOKE_ONLY_P95_DESCRIPTIVE" and r["paired_count"] == 1
                    for r in computed["comparisons"]))
    public_manifest = {k: v for k, v in m.items() if k != "platform"}
    # Trusted parent records OS version; do not publish child free-form platform text.
    return {"proof": PROOF, "manifest": public_manifest, "rows": sanitized, "summary": computed}


def read_bounded(path):
    plain(path)
    require(path.stat().st_size <= LIMIT)
    return path.read_text(encoding="utf-8")


def verify_token(windows, sid, harness):
    require(os.name == "nt" and re.fullmatch(r"S-1-5-21-(?:[0-9]+-){3}[0-9]+", sid))
    whoami = plain(Path(windows) / "System32" / "whoami.exe")
    def query(*args):
        result = subprocess.run([str(whoami), *args, "/fo", "csv", "/nh"],
                                capture_output=True, text=True, timeout=10, check=True)
        require(len(result.stdout) <= 64 * 1024)
        return list(csv.reader(result.stdout.splitlines()))
    user = query("/user")
    require(len(user) == 1 and sid in user[0])
    groups = query("/groups")
    sids = {field for row in groups for field in row if field.startswith("S-1-")}
    require("S-1-16-8192" in sids and "S-1-5-32-544" not in sids
            and {x for x in sids if x.startswith("S-1-16-")} == {"S-1-16-8192"}
            and not harness.windows_admin_token())



# Fixed, public diagnostic vocabulary. No free-form errors, paths, fixture
# identifiers, raw logs, usernames, SIDs, or timing samples on failure.
STAGES = {"environment", "token", "binary_preflight", "fixture_preflight",
          "candidate_discovery", "baseline_discovery", "harness_launch",
          "harness_exit", "result_schema", "complete"}
REASONS = {"ENVIRONMENT_REJECTED", "TOKEN_REJECTED", "BINARY_PATH_OR_HASH",
           "TEMP_ROOT_REJECTED", "FIXTURE_IO_OR_CLEANUP", "DISCOVERY_LAUNCH_OR_ACCESS", "DISCOVERY_NONZERO",
           "DISCOVERY_OUTPUT_INVALID", "DISCOVERY_TIMEOUT", "HARNESS_LAUNCH_OR_ACCESS",
           "HARNESS_SUPERVISOR_TIMEOUT", "HARNESS_NONZERO_NO_REPORT",
           "HARNESS_NO_RECORDED_TRIAL", "HARNESS_OTHER", "DIAGNOSTIC_SOURCE_INVALID",
           "NATIVE_CHILD_TIMEOUT", "NATIVE_PROCESS_NONZERO", "NATIVE_RESULT_SCHEMA",
           "NATIVE_COUNT_MISMATCH", "ENGINE_RETURNED_ERROR", "NATIVE_OUTCOME_UNEXPECTED",
           "DESTINATION_LAYOUT", "INVENTORY_MISMATCH", "SHA_MISMATCH", "FIXTURE_CLEANUP",
           "DISK_RESERVE", "SUITE_DEADLINE", "FIXTURE_REPARSE_OR_SPECIAL",
           "REPORT_REJECTED", "SUCCESS"}
FLAGS = ("environment_verified", "token_verified", "binaries_verified",
         "fixture_preflight", "candidate_discovery", "baseline_discovery",
         "harness_started", "session_seen", "summary_seen")
COUNT_KEYS = "recorded verified failed timed_out"


def new_diagnostic():
    return {"schema": 1, "stage": "environment", "reason": "ENVIRONMENT_REJECTED",
            **{flag: False for flag in FLAGS},
            "supervisor_exit_code": None, "native_exit_code": None,
            "native_result": "NOT_SEEN", "first_failed_engine": None,
            "first_failed_workload": None, "engines": {
                v: {key: 0 for key in COUNT_KEYS.split()} for v in sorted(VARIANTS)}}


def set_phase(diag, stage, reason):
    diag["stage"], diag["reason"] = stage, reason


def exit_code(value):
    require(type(value) is int and -(2**31) <= value < 2**32)
    return value


def validate_diagnostic(d):
    keys(d, "schema stage reason " + " ".join(FLAGS) +
         " supervisor_exit_code native_exit_code native_result first_failed_engine first_failed_workload engines")
    require(type(d["schema"]) is int and d["schema"] == 1
            and d["stage"] in STAGES and d["reason"] in REASONS)
    for flag in FLAGS:
        require(type(d[flag]) is bool)
    # Each successive gate requires every previous gate. A session may be
    # created before any recorded trial; a summary may describe zero trials.
    for before, after in zip(FLAGS, FLAGS[1:]):
        require(not d[after] or d[before])
    required = {"environment": 0, "token": 1, "binary_preflight": 2, "fixture_preflight": 3,
                "candidate_discovery": 4, "baseline_discovery": 5, "harness_launch": 6,
                "harness_exit": 7, "result_schema": 7, "complete": 9}
    require(all(d[flag] for flag in FLAGS[:required[d["stage"]]]))
    for name in ("supervisor_exit_code", "native_exit_code"):
        if d[name] is not None:
            exit_code(d[name])
    require(d["supervisor_exit_code"] is None or d["harness_started"])
    require(d["native_result"] in {"NOT_SEEN", "DONE", "ERROR", "CANCELLED", "INVALID"})
    require(type(d["engines"]) is dict and set(d["engines"]) == VARIANTS)
    failures = 0
    for counts in d["engines"].values():
        keys(counts, COUNT_KEYS)
        require(all(type(n) is int and 0 <= n <= 3 for n in counts.values()))
        require(counts["recorded"] == counts["verified"] + counts["failed"] + counts["timed_out"])
        failures += counts["failed"] + counts["timed_out"]
        require(not counts["recorded"] or d["session_seen"])
    if failures:
        require(failures == 1 and d["first_failed_engine"] in VARIANTS
                and d["first_failed_workload"] in WORKLOADS)
        failed = d["engines"][d["first_failed_engine"]]
        require(failed["failed"] + failed["timed_out"] == 1
                and d["native_exit_code"] != 0)
    else:
        require(d["first_failed_engine"] is None and d["first_failed_workload"] is None
                and d["native_exit_code"] is None and d["native_result"] == "NOT_SEEN")
    if d["reason"] == "SUCCESS":
        require(d["stage"] == "complete" and all(d[f] for f in FLAGS)
                and d["supervisor_exit_code"] == 0
                and all(c["verified"] == 3 for c in d["engines"].values()))
    else:
        require(d["stage"] != "complete")
    return d


def fixture_preflight(work, harness, diag):
    # Exact current run-owned root; only a tiny marker created by this code.
    set_phase(diag, "fixture_preflight", "TEMP_ROOT_REJECTED")
    require(harness.require_disposable_windows() == work.resolve(strict=True))
    diag["reason"] = "DISK_RESERVE"
    require(shutil.disk_usage(work).free >= 8 << 30)
    diag["reason"] = "FIXTURE_IO_OR_CLEANUP"
    folder = plain(Path(tempfile.mkdtemp(prefix="arke-work-preflight-", dir=work)), True)
    first, second = folder / "write-check", folder / "rename-check"
    data = b"arke synthetic preflight"
    with first.open("xb") as f:
        f.write(data)
    require(plain(first).read_bytes() == data)
    first.rename(second)
    require(plain(second).read_bytes() == data)
    second.unlink()
    folder.rmdir()


def discover_standard(exe, variant, work, diag, test="windows::fileops::transfer_bench::measure_disposable_transfer"):
    set_phase(diag, variant + "_discovery", "DISCOVERY_LAUNCH_OR_ACCESS")
    log = work / ("private-discovery-" + variant + ".log")
    try:
        with log.open("xb") as out:
            proc = subprocess.run([str(exe), "--list", "--ignored", "--exact", test],
                                  env=dict(os.environ), cwd=work, stdout=out,
                                  stderr=subprocess.STDOUT, timeout=20,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        diag["reason"] = "DISCOVERY_TIMEOUT"
        raise
    diag["reason"] = "DISCOVERY_NONZERO"
    require(proc.returncode == 0)
    diag["reason"] = "DISCOVERY_OUTPUT_INVALID"
    listing = read_bounded(log).splitlines()
    require(listing.count(test + ": test") == 1
            and sum(line.endswith(": test") for line in listing) == 1)


def known_reason(error):
    # Map exact trusted supervisor messages or their fixed prefixes only.
    # The actual error (which may contain a private path) is never emitted.
    if type(error) is not str:
        return "HARNESS_OTHER"
    exact = {
        "insufficient space with reserved 1 GiB cushion": "DISK_RESERVE",
        "suite deadline": "SUITE_DEADLINE",
        "benchmark suite deadline reached": "SUITE_DEADLINE",
        "suite time budget expired before a new transfer": "SUITE_DEADLINE",
        "expected exactly one benchmark result": "NATIVE_RESULT_SCHEMA",
        "invalid benchmark result schema": "NATIVE_RESULT_SCHEMA",
        "invalid benchmark duration": "NATIVE_RESULT_SCHEMA",
        "unexpected benchmark result framing": "NATIVE_RESULT_SCHEMA",
        "duplicate benchmark result field": "NATIVE_RESULT_SCHEMA",
        "nonfinite benchmark result number": "NATIVE_RESULT_SCHEMA",
        "benchmark log larger than expected": "NATIVE_RESULT_SCHEMA",
        "benchmark backend/mode/count mismatch": "NATIVE_COUNT_MISMATCH",
        "missing or extra file/directory": "INVENTORY_MISMATCH",
        "transfer did not finish or unexpected destination set": "DESTINATION_LAYOUT",
        "cleanup outside own trial": "FIXTURE_CLEANUP",
        "cleanup marker mismatch": "FIXTURE_CLEANUP",
        "unexpected trial entries; retaining fixture": "FIXTURE_CLEANUP",
    }
    if error in exact:
        return exact[error]
    if error.startswith("size/SHA-256 mismatch: "):
        return "SHA_MISMATCH"
    if error.startswith(("refusing symlink/reparse entry: ", "refusing special entry: ")):
        return "FIXTURE_REPARSE_OR_SPECIAL"
    return "HARNESS_OTHER"


def native_result(session, row, harness):
    fixture = row.get("fixture")
    require(type(fixture) is str and re.fullmatch(r"trial-[0-9a-f]{32}", fixture))
    log = session / (fixture + ".log")
    if not log.exists():
        return "NOT_SEEN"
    try:
        text = read_bounded(log)
        if harness.RESULT_PREFIX not in text:
            return "NOT_SEEN"
        result = harness.parse_metrics(text)
        return result["outcome"].upper()
    except (OSError, ValueError, TypeError, KeyError):
        return "INVALID"


def collect_progress(work, harness, diag):
    # Inspect only the one newly created session in the exact synthetic work
    # directory; no recursive search or arbitrary paths. Run only after the
    # supervisor has returned/failed. Existing harness timing is untouched.
    sessions = []
    for i, entry in enumerate(work.iterdir()):
        require(i < 32)
        if re.fullmatch(r"arke-transfer-bench-[a-z0-9_]{8,32}", entry.name):
            sessions.append(plain(entry, True))
    if not sessions:
        return
    require(len(sessions) == 1)
    session = sessions[0]
    diag["session_seen"] = True
    rows_path = session / "results.jsonl"
    rows = [bounded_json(line) for line in read_bounded(rows_path).splitlines()] if rows_path.exists() else []
    plan = harness.schedule(1, ["large", "small", "mixed"], ["as-generated"])
    require(len(rows) <= len(plan))
    # Build counters locally before publishing; malformed source never yields
    # misleading partial diagnostic counters.
    progress = new_diagnostic()
    reason = None
    for row, (trial, workload, cache, variant) in zip(rows, plan):
        require(type(row) is dict and row.get("trial") == trial
                and row.get("workload") == workload and row.get("cache") == cache
                and row.get("variant") == variant and row.get("kind") == "copy"
                and reason is None)
        outcome, integrity = row.get("outcome"), row.get("integrity")
        require(outcome in {"done", "error", "timeout"} and type(integrity) is bool
                and integrity == (outcome == "done"))
        c = progress["engines"][variant]
        c["recorded"] += 1
        if integrity:
            c["verified"] += 1
            continue
        c["timed_out" if outcome == "timeout" else "failed"] += 1
        progress["first_failed_engine"], progress["first_failed_workload"] = variant, workload
        progress["native_result"] = native_result(session, row, harness)
        error = row.get("error")
        match = re.fullmatch(r"benchmark process exited (-?[0-9]{1,10})", error) if type(error) is str else None
        if outcome == "timeout":
            reason = "NATIVE_CHILD_TIMEOUT"
        elif match:
            progress["native_exit_code"] = exit_code(int(match.group(1)))
            reason = "NATIVE_PROCESS_NONZERO"
        else:
            reason = known_reason(error)
            if reason == "DESTINATION_LAYOUT" and progress["native_result"] in {"ERROR", "CANCELLED"}:
                reason = "ENGINE_RETURNED_ERROR" if progress["native_result"] == "ERROR" else "NATIVE_OUTCOME_UNEXPECTED"
    summary = session / "summary.json"
    if summary.exists():
        data = bounded_json(read_bounded(summary))
        keys(data, "groups comparisons cancellation planned attempted stopped complete")
        require(data["planned"] == 9 and data["attempted"] == len(rows)
                and type(data["complete"]) is bool)
        diag["summary_seen"] = True
        if reason is None and not data["complete"]:
            reason = known_reason(data["stopped"])
    for key in ("engines", "first_failed_engine", "first_failed_workload", "native_exit_code", "native_result"):
        diag[key] = progress[key]
    if reason is not None:
        diag["reason"] = reason
    elif not rows:
        diag["reason"] = "HARNESS_NO_RECORDED_TRIAL"


def run_child(args):
    root = plain(Path(args.stage), True)
    out = plain(root / "out", True)
    status = out / "standard-status.txt"
    diag = new_diagnostic()
    code = "FAIL_ENVIRONMENT"
    try:
        work = plain(root / "work", True)
        require(str(Path.cwd()) == str(work))
        verify_environment(os.environ, expected_environment(args.windows, str(work), args.account,
                                                          args.machine, args.tracking))
        diag["environment_verified"] = True
        code = "FAIL_TOKEN"
        set_phase(diag, "token", "TOKEN_REJECTED")
        payload = plain(root / "payload", True)
        harness_path = plain(payload / "transfer_benchmark.py")
        harness = load_harness(harness_path)
        verify_token(args.windows, args.sid, harness)
        diag["token_verified"] = True

        code = "FAIL_PREFLIGHT"
        set_phase(diag, "binary_preflight", "BINARY_PATH_OR_HASH")
        candidate, baseline = plain(Path(args.candidate)), plain(Path(args.baseline))
        for exe, variant, expected in ((candidate, "candidate", args.candidate_hash),
                                       (baseline, "baseline", args.baseline_hash)):
            require(exe.parent == plain(payload / variant, True)
                    and re.fullmatch(r"arke_platform-[a-z0-9]+\.exe", exe.name)
                    and harness.hash_file(exe)[1] == expected)
        diag["binaries_verified"] = True
        fixture_preflight(work, harness, diag)
        diag["fixture_preflight"] = True
        discover_standard(candidate, "candidate", work, diag)
        diag["candidate_discovery"] = True
        discover_standard(baseline, "baseline", work, diag)
        diag["baseline_discovery"] = True

        code = "FAIL_HARNESS"
        set_phase(diag, "harness_launch", "HARNESS_LAUNCH_OR_ACCESS")
        raw_log = work / "private-benchmark-output.log"
        command = [sys.executable, "-I", "-S", "-B", str(harness_path), "run",
                   "--candidate-exe", str(candidate), "--baseline-exe", str(baseline),
                   "--candidate-commit", BASE, "--baseline-commit", UPSTREAM,
                   "--workload", "all", "--cache", "as-generated", "--repeats", "1",
                   "--cancel-trials", "0", "--deadline-min", "15", "--print-report"]
        try:
            with raw_log.open("xb") as log:
                # Popen confirms successful launch before its wait. No timing
                # change: identical supervisor arguments, fixture, timeout/env.
                with subprocess.Popen(command, env=dict(os.environ), cwd=work,
                                      stdout=log, stderr=subprocess.STDOUT) as proc:
                    diag["harness_started"] = True
                    try:
                        proc.wait(timeout=1080)
                    except subprocess.TimeoutExpired:
                        set_phase(diag, "harness_exit", "HARNESS_SUPERVISOR_TIMEOUT")
                        proc.kill()
                        proc.wait()
                        raise
                    diag["supervisor_exit_code"] = exit_code(proc.returncode)
        finally:
            if diag["harness_started"]:
                if diag["supervisor_exit_code"] is not None:
                    set_phase(diag, "harness_exit", "HARNESS_NONZERO_NO_REPORT")
                timed_out = diag["reason"] == "HARNESS_SUPERVISOR_TIMEOUT"
                try:
                    collect_progress(work, harness, diag)
                except (OSError, ValueError, TypeError, KeyError):
                    diag["reason"] = "DIAGNOSTIC_SOURCE_INVALID"
                if timed_out:
                    diag["reason"] = "HARNESS_SUPERVISOR_TIMEOUT"
        require(diag["supervisor_exit_code"] == 0)
        code = "FAIL_SCHEMA"
        set_phase(diag, "result_schema", "REPORT_REJECTED")
        lines = [line for line in read_bounded(raw_log).splitlines() if line.startswith("{")]
        require(len(lines) == 1)
        envelope = {"proof": PROOF, "report": bounded_json(lines[0])}
        validate_report(envelope, args.candidate_hash, args.baseline_hash, harness.aggregate)
        with (out / "private-report.json").open("x", encoding="utf-8") as f:
            json.dump(envelope, f, allow_nan=False)
        set_phase(diag, "complete", "SUCCESS")
        validate_diagnostic(diag)
        code = "PASS_STANDARD_SMOKE"
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError, SystemExit):
        if diag["stage"] == "complete":
            set_phase(diag, "result_schema", "REPORT_REJECTED")
    # Strictly validate even failure diagnostics. No arbitrary raw error output.
    try:
        validate_diagnostic(diag)
        with (out / "diagnostics.json").open("x", encoding="ascii") as f:
            json.dump(diag, f, allow_nan=False)
    except (OSError, ValueError, TypeError, KeyError):
        code = "FAIL_SCHEMA"
    status.write_text(code, encoding="ascii")
    return 0 if code == "PASS_STANDARD_SMOKE" else 2


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="action", required=True)
    run = sub.add_parser("run")
    for key in ("stage", "windows", "account", "machine", "sid", "candidate", "baseline",
                "candidate-hash", "baseline-hash"):
        run.add_argument("--" + key, required=True)
    run.add_argument("--tracking", default="")
    diagnostic = sub.add_parser("validate-diagnostic")
    diagnostic.add_argument("--input", required=True)
    validate = sub.add_parser("validate-only")
    for key in ("input", "harness", "candidate-hash", "baseline-hash"):
        validate.add_argument("--" + key, required=True)
    args = p.parse_args()
    if args.action == "run":
        return run_child(args)
    # Pure schema validation; no setup or benchmark launch, including as administrator.
    if args.action == "validate-diagnostic":
        try:
            print(json.dumps(validate_diagnostic(bounded_json(read_bounded(Path(args.input)))),
                             allow_nan=False, separators=(",", ":")))
            return 0
        except (OSError, ValueError, TypeError, KeyError):
            return 2
    try:
        harness = load_harness(Path(args.harness))
        result = validate_report(bounded_json(read_bounded(Path(args.input))),
                                 args.candidate_hash, args.baseline_hash, harness.aggregate)
    except (OSError, ValueError, TypeError, KeyError):
        return 2
    print(json.dumps(result, allow_nan=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
