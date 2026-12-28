#!/usr/bin/env python3
"""Separate, explicit disposable Windows NTFS buffer-policy experiment.

Reuses the reviewed fixture generator, checksums, cleanup and per-child bounds.
Invokes only the new ignored test; never a production setting or installer.
No hosted dispatch, account creation, cache changes or artifact publication.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import tempfile
import time

import transfer_benchmark as bench

CANDIDATE = "2de1f609ef5d36c3f3476fec4f1af8c7a0a2aa29"
BASELINE = "cbfdc017cd677908ac17f17ef2affb103f664a15"
ARMS = (("candidate", "existing"), ("candidate", "buffered"),
        ("baseline", "existing"), ("baseline", "buffered"), ("native", "native"))


def schedule(tier: str):
    if tier not in ("smoke", "matched", "cancel"):
        raise ValueError("unexpected profile tier")
    arms = ARMS[:-1] if tier == "cancel" else ARMS
    repeats = 20 if tier == "matched" else 1
    return [(trial, *arm) for trial in range(repeats)
            for arm in arms[trial % len(arms):] + arms[:trial % len(arms)]]


def ntfs_root(root: Path):
    # Only the exact fixed local TEMP volume, no scans or mapped/network roots.
    volume = ctypes.windll.kernel32.GetVolumeInformationW
    volume.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD,
                       ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
                       ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR, wintypes.DWORD]
    volume.restype = wintypes.BOOL
    name = ctypes.create_unicode_buffer(32)
    if not volume(root.drive + "\\", None, 0, None, None, None, name, len(name)) or name.value.casefold() != "ntfs":
        raise SystemExit("Profile requires a verified fixed local NTFS TEMP volume.")


def summarize(rows: list[dict], tier: str, size: int, cache: str) -> dict:
    plan = schedule(tier)
    result = {"tier": tier, "workload_mib": size, "cache": cache,
              "planned": len(plan), "recorded": len(rows), "complete": False}
    if len(rows) > len(plan):
        raise ValueError("unexpected profile row count")
    # Do not report speed summaries from partial, failed or unmatched runs.
    manifests = {}
    for row, (trial, variant, policy) in zip(rows, plan):
        if (row.get("trial"), row.get("variant"), row.get("buffer_policy")) != (trial, variant, policy):
            raise ValueError("profile schedule mismatch")
        if row.get("workload") != f"profile-{size}" or row.get("cache") != cache:
            raise ValueError("profile workload/cache mismatch")
        if row.get("bytes") != size * bench.MIB or row.get("files") != 1:
            raise ValueError("profile fixture dimensions mismatch")
        digest = row.get("source_manifest_sha256")
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("invalid fixture manifest")
        if manifests.setdefault(trial, digest) != digest:
            raise ValueError("matched profile fixture bytes differ")
        if row.get("integrity") is not True:
            return result
        bench.validate_profile_metrics(row, policy, size * bench.MIB, tier == "cancel")
        if tier == "cancel" and row.get("outcome") == "cancelled":
            if any(type(row.get(key)) is not int or row[key] != 0 for key in ("complete_files", "partial_files")):
                raise ValueError("profile cancellation left residual target")
    if len(rows) != len(plan):
        return result
    if tier == "cancel":
        # A completed-before-cancel observation is inconclusive, not passed.
        result["cancel_gates"] = {f"{r['variant']}/{r['buffer_policy']}": {
            "gate": r.get("cancel_gate"),
            "copyfile2_attempt_observed": bool(r["copyfile2"]["calls_with_unbuffered"] +
                                              r["copyfile2"]["calls_without_unbuffered"]),
        } for r in rows}
        result["complete"] = all(r.get("outcome") == "cancelled" and r.get("cancel_gate") == "PASS"
                                 and r.get("engine_paths") == ["fast copy"]
                                 and r["copyfile2"]["calls_with_unbuffered"] +
                                     r["copyfile2"]["calls_without_unbuffered"] > 0 for r in rows)
        return result
    if any(r.get("outcome") != "done" for r in rows):
        return result
    grouped = {(v, p): [] for v, p in ARMS}
    for row in rows:
        grouped[(row["variant"], row["buffer_policy"])].append(row)
    metrics = ("elapsed_seconds", "flush_seconds", "api_plus_flush_seconds")
    def distribution(values):
        median = statistics.median(values)
        return {"p50": median, "p95": bench.percentile(values, .95),
                "relative_mad": statistics.median(abs(x-median) for x in values)/median if median else None}
    result["arms"] = {}
    for (v, p), items in grouped.items():
        counts = None if p == "native" else {
            key: sum(r["copyfile2"][key] for r in items) for key in items[0]["copyfile2"]
        }
        result["arms"][f"{v}/{p}"] = {
            "count": len(items), "copyfile2_totals": counts,
            **{key: distribution([r[key] for r in items]) for key in metrics},
        }
    # Pair exact same seed/trial across policy variants.
    result["pairs"] = []
    for name, lhs, rhs in (
        ("candidate_buffered_vs_existing", ("candidate", "buffered"), ("candidate", "existing")),
        ("baseline_buffered_vs_existing", ("baseline", "buffered"), ("baseline", "existing")),
        ("candidate_vs_baseline_existing", ("candidate", "existing"), ("baseline", "existing")),
        ("candidate_vs_baseline_buffered", ("candidate", "buffered"), ("baseline", "buffered")),
        ("candidate_existing_vs_native", ("candidate", "existing"), ("native", "native")),
        ("candidate_buffered_vs_native", ("candidate", "buffered"), ("native", "native")),
    ):
        a = {r["trial"]: r for r in grouped[lhs]}
        b = {r["trial"]: r for r in grouped[rhs]}
        if a.keys() != b.keys():
            raise ValueError("unmatched profile trials")
        pair = {"name": name, "paired_count": len(a)}
        for key in ("elapsed_seconds", "api_plus_flush_seconds"):
            ratio = [a[i][key] / b[i][key] for i in a]
            if not all(math.isfinite(r) for r in ratio):
                raise ValueError("invalid paired profile ratio")
            left = [a[i][key] for i in a]
            right = [b[i][key] for i in a]
            pair[key] = {"median_ratio": statistics.median(ratio),
                         "median_delta_seconds": statistics.median(a[i][key] - b[i][key] for i in a),
                         "p50_ratio": statistics.median(left)/statistics.median(right),
                         "p95_ratio": bench.percentile(left,.95)/bench.percentile(right,.95)}
        result["pairs"].append(pair)
    result["complete"] = True
    result["classification"] = "SMOKE_ONLY" if tier == "smoke" else "MATCHED_DIAGNOSTIC_REVIEW_REQUIRED"
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--candidate-exe", required=True)
    p.add_argument("--baseline-exe", required=True)
    p.add_argument("--tier", required=True, choices=("smoke", "matched", "cancel"))
    p.add_argument("--size", required=True, type=int, choices=bench.PROFILE_SIZES)
    p.add_argument("--cache", required=True, choices=("as-generated", "pre-read"))
    p.add_argument("--deadline-min", required=True, type=int)
    args = p.parse_args()
    if not 1 <= args.deadline_min <= (120 if args.tier == "matched" else 30):
        p.error("smoke/cancel max 30 min, matched max 120 min; external VM timeout required")
    if os.environ.get("ARKE_BENCH_BUFFER_PROFILE") != "YES":
        raise SystemExit("Separate explicit disposable buffer-profile opt-in required.")
    root = bench.require_disposable_windows()
    ntfs_root(root)
    if shutil.disk_usage(root).free < 8 << 30:
        raise SystemExit("Need at least 8 GiB free on owned fixed scratch.")
    candidate, baseline = bench.checked_exe(args.candidate_exe), bench.checked_exe(args.baseline_exe)
    if candidate == baseline:
        raise SystemExit("Distinct exact test executables required.")
    session = Path(tempfile.mkdtemp(prefix="arke-transfer-bench-", dir=root))
    (session / "profile-manifest.json").write_text(json.dumps({
        "schema": 1, "candidate_source_parent": CANDIDATE, "baseline_source_parent": BASELINE,
        "candidate_exe_sha256": bench.hash_file(candidate)[1],
        "baseline_exe_sha256": bench.hash_file(baseline)[1],
        "filesystem": "NTFS", "tier": args.tier, "size_mib": args.size, "cache": args.cache,
        "external_timeout_required": True,
    }, indent=2), encoding="utf-8")
    deadline = time.monotonic() + args.deadline_min * 60
    rows = []
    print(f"Profile session: {session}", flush=True)
    for trial, variant, policy in schedule(args.tier):
        try:
            bench.budget(deadline)
            row = bench.run_trial(session, baseline if variant == "baseline" else candidate,
                                  variant, f"profile-{args.size}", args.cache, trial, deadline,
                                  args.tier == "cancel", profile_policy=policy)
        except (OSError, ValueError, TimeoutError):
            print("Profile stopped during guarded fixture/transfer preparation", flush=True)
            break
        rows.append(row)
        # Private synthetic workspace only. Failed rows may contain local
        # diagnostic paths/errors; do not upload or print those raw records.
        with (session / "profile-results.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, allow_nan=False) + "\n")
        print(f"{variant}/{policy} repetition {trial}: {row['outcome']}", flush=True)
        if row.get("stop") or row.get("integrity") is not True:
            break
        if args.tier == "cancel" and (row.get("cancel_gate") != "PASS" or
                row.get("engine_paths") != ["fast copy"] or
                row["copyfile2"]["calls_with_unbuffered"] + row["copyfile2"]["calls_without_unbuffered"] == 0):
            # No retry or automatic interpretation of a too-fast/preparation-only cancellation.
            break
    try:
        report = summarize(rows, args.tier, args.size, args.cache)
    except (OSError, ValueError, KeyError, TypeError):
        report = {"tier": args.tier, "complete": False, "recorded": len(rows)}
    (session / "profile-summary.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print("Complete profile" if report["complete"] else "Incomplete profile; no speed claim", flush=True)
    return 0 if report["complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
