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


def run_child(args):
    root = plain(Path(args.stage), True)
    out = plain(root / "out", True)
    status = out / "standard-status.txt"
    code = "FAIL_ENVIRONMENT"
    try:
        work = plain(root / "work", True)
        require(str(Path.cwd()) == str(work))
        verify_environment(os.environ, expected_environment(args.windows, str(work), args.account,
                                                          args.machine, args.tracking))
        code = "FAIL_TOKEN"
        payload = plain(root / "payload", True)
        harness_path = plain(payload / "transfer_benchmark.py")
        harness = load_harness(harness_path)
        verify_token(args.windows, args.sid, harness)
        code = "FAIL_HARNESS"
        candidate, baseline = plain(Path(args.candidate)), plain(Path(args.baseline))
        for exe, variant in ((candidate, "candidate"), (baseline, "baseline")):
            require(exe.parent == plain(payload / variant, True)
                    and re.fullmatch(r"arke_platform-[a-z0-9]+\.exe", exe.name))
        raw_log = work / "private-benchmark-output.log"
        command = [sys.executable, "-I", "-S", "-B", str(harness_path), "run",
                   "--candidate-exe", str(candidate), "--baseline-exe", str(baseline),
                   "--candidate-commit", BASE, "--baseline-commit", UPSTREAM,
                   "--workload", "all", "--cache", "as-generated", "--repeats", "1",
                   "--cancel-trials", "0", "--deadline-min", "15", "--print-report"]
        with raw_log.open("xb") as log:
            proc = subprocess.run(command, env=dict(os.environ), cwd=work,
                                  stdout=log, stderr=subprocess.STDOUT, timeout=1080)
        require(proc.returncode == 0)
        code = "FAIL_SCHEMA"
        lines = [line for line in read_bounded(raw_log).splitlines() if line.startswith("{")]
        require(len(lines) == 1)
        envelope = {"proof": PROOF, "report": bounded_json(lines[0])}
        validate_report(envelope, args.candidate_hash, args.baseline_hash, harness.aggregate)
        # Parent independently validates this private report before publishing.
        with (out / "private-report.json").open("x", encoding="utf-8") as f:
            json.dump(envelope, f, allow_nan=False)
        code = "PASS_STANDARD_SMOKE"
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        pass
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
    validate = sub.add_parser("validate-only")
    for key in ("input", "harness", "candidate-hash", "baseline-hash"):
        validate.add_argument("--" + key, required=True)
    args = p.parse_args()
    if args.action == "run":
        return run_child(args)
    # Pure schema validation; no setup or benchmark launch, including as administrator.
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
