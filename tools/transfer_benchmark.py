#!/usr/bin/env python3
"""Opt-in disposable-VM transfer-engine benchmark (Python 3.10+, stdlib only)."""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import random
import re
import shutil
import stat
import statistics
import subprocess
import tempfile
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass

CONFIRM = "ARKE_BENCH_DISPOSABLE_VM"
MIB = 1 << 20
CHUNK = MIB
MARKER = ".arke-bench-nonce"
MAX_BYTES = 2 << 30
MAX_FILES = 10_000
REPARSE = 0x400
RESULT_PREFIX = "ARKE_TRANSFER_BENCH_V1 "
BENCH_TEST_NAME = "windows::fileops::transfer_bench::measure_disposable_transfer"
# Rust 1.100 libtest serial pretty formatter emits this header without a newline.
# A nocapture println can therefore begin immediately after that exact header.
LIBTEST_RESULT_PREFIX = f"test {BENCH_TEST_NAME} ... " + RESULT_PREFIX
PROFILE_TEST_NAME = "windows::fileops::transfer_bench::buffer_profile::measure_buffer_policy"
PROFILE_SIZES = (255, 256, 257, 512, 1024)


@dataclass(frozen=True)
class Spec:
    rel: str
    size: int


def workload(name: str) -> list[Spec]:
    # Separate experimental profile sizes; ordinary smoke selection is unchanged.
    if name.startswith("profile-") and name[8:] in {str(size) for size in PROFILE_SIZES}:
        size = int(name[8:])
        return [Spec(f"large-{size}m.bin", size * MIB)]
    if name == "large":
        return [Spec("large-512m.bin", 512 * MIB)]
    if name == "small":
        return [Spec(f"small/d{i // 64:03d}/f{i:05d}.bin", 4096) for i in range(8192)]
    if name == "mixed":
        return ([Spec(f"small/d{i // 64:03d}/f{i:05d}.bin", 4096) for i in range(2048)]
                + [Spec(f"medium/m{i:03d}.bin", 128 * 1024) for i in range(128)]
                + [Spec(f"big/b{i:02d}.bin", 8 * MIB) for i in range(8)]
                + [Spec("large-256m.bin", 256 * MIB)])
    if name == "cancel":
        # Large enough to reach the copy path on a fast drive, still strictly bounded.
        return [Spec("cancel-1536m.bin", 1536 * MIB),
                Spec("sibling-128m.bin", 128 * MIB)]
    raise ValueError(f"unknown workload: {name}")


def validate_spec(spec: list[Spec]) -> None:
    paths = [Path(s.rel) for s in spec]
    if not spec or len(spec) > MAX_FILES or sum(s.size for s in spec) > MAX_BYTES:
        raise ValueError("fixture bounds exceeded")
    if (len(set(paths)) != len(paths)
            or any(p.is_absolute() or ".." in p.parts or p.drive or not p.parts for p in paths)
            or any(s.size < 0 for s in spec)):
        raise ValueError("invalid fixture paths or sizes")


def budget(deadline: float | None) -> None:
    if deadline is not None and time.monotonic() >= deadline:
        raise TimeoutError("benchmark suite deadline reached")


def hash_file(path: Path, deadline: float | None = None) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while block := stream.read(CHUNK):
            budget(deadline)
            size += len(block)
            digest.update(block)
    return size, digest.hexdigest()


def plain(path: Path) -> os.stat_result:
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & REPARSE):
        raise ValueError(f"refusing symlink/reparse entry: {path.name}")
    if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
        raise ValueError(f"refusing special entry: {path.name}")
    return info


def inventory(root: Path, deadline: float | None = None) -> tuple[dict[str, Path], set[str]]:
    """Exact relative file/directory set; never follow a reparse point or symlink."""
    if not stat.S_ISDIR(plain(root).st_mode):
        raise ValueError("inventory root must be a plain directory")
    files: dict[str, Path] = {}
    dirs: set[str] = set()
    todo = [root]
    while todo:
        folder = todo.pop()
        for entry in folder.iterdir():
            budget(deadline)
            info = plain(entry)
            rel = entry.relative_to(root).as_posix()
            if stat.S_ISDIR(info.st_mode):
                dirs.add(rel)
                todo.append(entry)
            else:
                files[rel] = entry
            if len(files) + len(dirs) > 2 * MAX_FILES + 10:
                raise ValueError("unexpectedly large fixture tree")
    return files, dirs


def make_fixture(source: Path, spec: list[Spec], seed: int, deadline: float | None = None) -> tuple[dict[str, tuple[int, str]], set[str]]:
    validate_spec(spec)
    if any(source.iterdir()):
        raise ValueError("source not empty")
    rng = random.Random(seed)
    files: dict[str, tuple[int, str]] = {}
    dirs: set[str] = set()
    for item in spec:
        budget(deadline)
        path = source / item.rel
        path.parent.mkdir(parents=True, exist_ok=True)
        parent = path.parent
        while parent != source:
            dirs.add(parent.relative_to(source).as_posix())
            parent = parent.parent
        digest = hashlib.sha256()
        remaining = item.size
        with path.open("xb") as stream:
            while remaining:
                budget(deadline)
                block = rng.randbytes(min(CHUNK, remaining))
                stream.write(block)
                digest.update(block)
                remaining -= len(block)
        files[item.rel] = (item.size, digest.hexdigest())
    return files, dirs


def validate_complete(root: Path, expected: dict[str, tuple[int, str]], dirs: set[str], deadline: float | None = None) -> None:
    actual, actual_dirs = inventory(root, deadline)
    if set(actual) != set(expected) or actual_dirs != dirs:
        raise ValueError("missing or extra file/directory")
    for rel, path in actual.items():
        if hash_file(path, deadline) != expected[rel]:
            raise ValueError(f"size/SHA-256 mismatch: {rel}")


def prefix_matches(a: Path, b: Path, deadline: float | None = None) -> bool:
    with a.open("rb") as source, b.open("rb") as partial:
        while block := partial.read(CHUNK):
            budget(deadline)
            if source.read(len(block)) != block:
                return False
    return True


def validate_cancelled(dest: Path, source: Path, expected: dict[str, tuple[int, str]],
                       dirs: set[str], deadline: float | None = None) -> dict[str, int]:
    if not dest.exists():
        return {"complete_files": 0, "partial_files": 0}
    files, actual_dirs = inventory(dest, deadline)
    if not set(files) <= set(expected) or not actual_dirs <= dirs:
        raise ValueError("cancel left unexpected file/directory")
    complete = partial = 0
    for rel, path in files.items():
        limit, digest = expected[rel]
        length = path.stat().st_size
        if length > limit:
            raise ValueError("cancel left an oversized file")
        if length == limit:
            if hash_file(path, deadline) != (limit, digest):
                raise ValueError("cancel left a corrupted completed file")
            complete += 1
        else:
            if not prefix_matches(source / rel, path, deadline):
                raise ValueError("cancel left inconsistent partial content")
            partial += 1
    return {"complete_files": complete, "partial_files": partial}


def validate_profile_cancelled_absence(dest: Path, expected: dict[str, tuple[int, str]],
                                        dirs: set[str], deadline: float | None = None) -> dict[str, int]:
    """Exact dense single-file CopyFile2 profile: no residual target, never follow links."""
    if len(expected) != 1 or dirs:
        raise ValueError("profile cancellation fixture must be one flat file")
    name = next(iter(expected))
    if (type(name) is not str or Path(name).name != name or name in (".", "..") or not name
            or any(c in name for c in ("/", "\\", ":"))):
        raise ValueError("profile cancellation fixture name invalid")
    budget(deadline)
    if not stat.S_ISDIR(plain(dest).st_mode):
        raise ValueError("profile destination container not a plain directory")
    entries = set()
    for entry in dest.iterdir():
        budget(deadline)
        if entry.name != "source" or entries:
            raise ValueError("profile cancellation left unexpected destination entry")
        entries.add(entry.name)
    landed = dest / "source"
    try:
        info = plain(landed)  # lstat, including dangling links/reparse
    except FileNotFoundError:
        if "source" in entries:
            raise ValueError("profile destination changed during validation")
        return {"complete_files": 0, "partial_files": 0}
    if "source" not in entries or not stat.S_ISDIR(info.st_mode):
        raise ValueError("profile destination parent not a known plain directory")
    leaf = landed / name
    try:
        plain(leaf)  # Any residual leaf, not just incorrect contents, rejects.
    except FileNotFoundError:
        pass
    else:
        raise ValueError("profile cancellation left target file")
    actual, actual_dirs = inventory(landed, deadline)
    if actual or actual_dirs:
        raise ValueError("profile cancellation left unexpected residual inventory")
    return {"complete_files": 0, "partial_files": 0}


def cleanup_fixture(trial: Path, session: Path, nonce: str,
                    profile_cancel_expected: dict[str, tuple[int, str]] | None = None,
                    deadline: float | None = None) -> None:
    """Only after a child returned and integrity was checked; never perform a broad deletion."""
    if trial.parent != session or not trial.name.startswith("trial-"):
        raise ValueError("cleanup outside own trial")
    plain(session)
    plain(trial)
    plain(trial / MARKER)
    if (trial / MARKER).read_text(encoding="ascii") != nonce:
        raise ValueError("cleanup marker mismatch")
    if set(p.name for p in trial.iterdir()) != {"source", "dest", MARKER}:
        raise ValueError("unexpected trial entries; retaining fixture")
    if profile_cancel_expected is not None:
        # Recheck lstat-based target absence at the cleanup boundary.
        validate_profile_cancelled_absence(trial / "dest", profile_cancel_expected, set(), deadline)
    files, dirs = inventory(trial, deadline) if profile_cancel_expected is not None else inventory(trial)
    if profile_cancel_expected is not None:
        # Exact final ownership/inventory and source SHA before deleting anything.
        # A late target, source drift or unknown directory retains the whole fixture.
        name = next(iter(profile_cancel_expected))
        source_rel = "source/" + name
        if (set(files) != {MARKER, source_rel}
                or not {"source", "dest"} <= dirs <= {"source", "dest", "dest/source"}):
            raise ValueError("profile cancellation residual inventory changed before cleanup")
        if hash_file(files[source_rel], deadline) != profile_cancel_expected[name]:
            raise ValueError("profile cancellation source changed before cleanup")
    for path in files.values():
        path.unlink()
    for rel in sorted(dirs, key=lambda p: len(Path(p).parts), reverse=True):
        (trial / rel).rmdir()
    trial.rmdir()


def windows_admin_token() -> bool:
    """Check the current token only; never elevate or change token privileges."""
    if os.name != "nt":
        raise ValueError("Windows token check requires Windows")
    kernel = ctypes.windll.kernel32
    advapi = ctypes.windll.advapi32
    from ctypes import wintypes
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.OpenProcessToken.restype = wintypes.BOOL
    advapi.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                          wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    advapi.GetTokenInformation.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    token = wintypes.HANDLE()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x0008, ctypes.byref(token)):
        raise OSError("could not query current process token")
    try:
        elevated = wintypes.DWORD()
        length = wintypes.DWORD()
        # TokenElevation (20) is a TOKEN_ELEVATION containing one DWORD.
        if not advapi.GetTokenInformation(token, 20, ctypes.byref(elevated),
                                          ctypes.sizeof(elevated), ctypes.byref(length)):
            raise OSError("could not determine current token elevation")
        return bool(elevated.value)
    finally:
        kernel.CloseHandle(token)


def require_disposable_windows() -> Path:
    if os.name != "nt" or os.environ.get(CONFIRM) != "YES":
        raise SystemExit("Run only inside a dedicated disposable Windows VM; set "
                         "ARKE_BENCH_DISPOSABLE_VM=YES explicitly there.")
    if windows_admin_token():
        raise SystemExit("Elevated token: benchmark timings are not authorized; use a non-elevated disposable VM.")
    root = Path(tempfile.gettempdir()).resolve(strict=True)
    plain(root)
    if not re.fullmatch(r"[A-Za-z]:", root.drive):
        raise SystemExit("TEMP must resolve to a local fixed drive")
    drive_type = ctypes.windll.kernel32.GetDriveTypeW
    drive_type.argtypes = [ctypes.c_wchar_p]
    drive_type.restype = ctypes.c_uint
    if drive_type(root.drive + "\\") != 3:
        raise SystemExit("TEMP is not on a fixed drive")
    return root


def schedule(repeats: int, names: list[str], caches: list[str]) -> list[tuple[int, str, str, str]]:
    """Rotate the three comparison orders within matched data/cache/repetition blocks."""
    modes = ["candidate", "baseline", "native"]
    rows = []
    for index in range(repeats):
        for wi, name in enumerate(names):
            for ci, cache in enumerate(caches):
                offset = (index + wi + ci) % len(modes)
                for engine in modes[offset:] + modes[:offset]:
                    rows.append((index, name, cache, engine))
    return rows


def parse_metrics(stdout: str, *, test_name: str = BENCH_TEST_NAME) -> dict:
    if test_name not in (BENCH_TEST_NAME, PROFILE_TEST_NAME):
        raise ValueError("unexpected benchmark test name")
    libtest_prefix = f"test {test_name} ... " + RESULT_PREFIX
    rows = []
    for line in stdout.splitlines():
        if line.startswith(RESULT_PREFIX):
            rows.append(line[len(RESULT_PREFIX):])
        elif line.startswith(libtest_prefix):
            rows.append(line[len(libtest_prefix):])
        elif RESULT_PREFIX in line:
            # Never accept a marker embedded in arbitrary output or another test.
            raise ValueError("unexpected benchmark result framing")
    if len(rows) != 1:
        raise ValueError("expected exactly one benchmark result")

    def unique(pairs):
        values = {}
        for key, value in pairs:
            if key in values:
                raise ValueError("duplicate benchmark result field")
            values[key] = value
        return values

    def invalid_constant(_):
        raise ValueError("nonfinite benchmark result number")

    row = json.loads(rows[0], object_pairs_hook=unique, parse_constant=invalid_constant)
    if (type(row) is not dict or type(row.get("schema")) is not int or row["schema"] != 1
            or row.get("outcome") not in {"done", "cancelled", "error"}):
        raise ValueError("invalid benchmark result schema")
    elapsed = row.get("elapsed_seconds")
    if type(elapsed) not in (float, int) or not math.isfinite(elapsed) or elapsed <= 0:
        raise ValueError("invalid benchmark duration")
    return row



PROFILE_COUNT_FIELDS = frozenset({
    "default_requested_unbuffered", "policy_removed_unbuffered",
    "calls_with_unbuffered", "calls_without_unbuffered",
    "successes_with_unbuffered", "successes_without_unbuffered", "fallback_attempts",
    "scoped_attempts_started", "scoped_attempts_returned", "qualified_cancel_claims",
    "matched_cancel_attempts", "claimed_return_cancel_callbacks",
    "active_attempts_at_snapshot", "lifecycle_invalid", "observed_cancel_callbacks",
    "callback_count_overflow", "matched_cancel_callbacks", "unmatched_cancel_callbacks",
    "unmatched_no_active_attempt", "unmatched_context", "unmatched_no_claim", "unmatched_attempt_serial",
    "unmatched_unsupported_dense_message", "unmatched_invalid_message_type",
    "request_aborted_returns", "other_error_returns",
    "claimed_success_returns", "claimed_request_aborted_returns", "claimed_other_error_returns",
})
LIFECYCLE_COUNT_FIELDS = frozenset({
    "scoped_attempts_started", "scoped_attempts_returned", "qualified_cancel_claims",
    "active_attempts_at_snapshot", "lifecycle_invalid",
})
CALLBACK_COUNT_FIELDS = frozenset({
    "matched_cancel_attempts", "claimed_return_cancel_callbacks",
    "observed_cancel_callbacks", "callback_count_overflow",
    "matched_cancel_callbacks", "unmatched_cancel_callbacks", "unmatched_no_active_attempt",
    "unmatched_context", "unmatched_no_claim", "unmatched_attempt_serial",
    "unmatched_unsupported_dense_message", "unmatched_invalid_message_type",
})
RETURN_COUNT_FIELDS = PROFILE_COUNT_FIELDS - CALLBACK_COUNT_FIELDS - LIFECYCLE_COUNT_FIELDS
RETURN_EVIDENCE = frozenset({
    "MALFORMED", "LIFECYCLE_INVALID", "NO_RETURN", "CLAIMED_REQUEST_ABORTED", "CLAIMED_SUCCESS",
    "CLAIMED_OTHER_ERROR", "OTHER_ATTEMPT_SUCCESS", "UNCLAIMED_REQUEST_ABORTED",
    "UNCLAIMED_OTHER_ERROR",
})
MATCHED_CALLBACK_EVIDENCE = frozenset({"MATCHED_SINGLE", "MATCHED_DOUBLE"})
CALLBACK_EVIDENCE = frozenset({
    "MALFORMED", "ZERO", "LIFECYCLE_INVALID", "OVERFLOW", "RESPONSE_LIMIT_EXCEEDED",
    "UNMATCHED_NO_ACTIVE_ATTEMPT", "UNMATCHED_CONTEXT", "UNMATCHED_NO_CLAIM",
    "UNMATCHED_ATTEMPT_SERIAL", "UNMATCHED_UNSUPPORTED_DENSE_MESSAGE",
    "UNMATCHED_INVALID_MESSAGE_TYPE", "UNMATCHED_MIXED",
}) | MATCHED_CALLBACK_EVIDENCE
CALLBACK_OBSERVATION_LIMIT = 1024


def classify_profile_count_evidence(counts: object) -> tuple[str, str]:
    """Fixed diagnostic enums; actual return and valid same-attempt responses are separate."""
    if type(counts) is not dict or set(counts) != PROFILE_COUNT_FIELDS:
        return "MALFORMED", "MALFORMED"
    return_valid = all(type(counts[k]) is int and 0 <= counts[k] <= 2 for k in RETURN_COUNT_FIELDS)
    lifecycle_valid = all(type(counts[k]) is int and 0 <= counts[k] <= 2 for k in LIFECYCLE_COUNT_FIELDS)
    if lifecycle_valid:
        lifecycle_valid = all(counts[k] <= 1 for k in (
            "qualified_cancel_claims", "active_attempts_at_snapshot", "lifecycle_invalid"))
    # Callback proof is independently derived from exact token lifecycle
    # counters, not from a valid HRESULT field. The return classifier also
    # reconciles actual typed calls/claims to that lifecycle.
    lifecycle_shape_ok = (lifecycle_valid
                          and counts["scoped_attempts_started"] == counts["scoped_attempts_returned"]
                          and counts["qualified_cancel_claims"] <= counts["scoped_attempts_returned"]
                          and not counts["active_attempts_at_snapshot"] and not counts["lifecycle_invalid"])
    if return_valid and lifecycle_valid:
        calls = counts["calls_with_unbuffered"] + counts["calls_without_unbuffered"]
        success = counts["successes_with_unbuffered"] + counts["successes_without_unbuffered"]
        aborted, other = counts["request_aborted_returns"], counts["other_error_returns"]
        cs, ca, co = (counts["claimed_success_returns"], counts["claimed_request_aborted_returns"],
                      counts["claimed_other_error_returns"])
        claimed_returns = cs + ca + co
        if (calls > 2 or success + aborted + other != calls or claimed_returns > 1
                or cs > success or ca > aborted or co > other):
            returned = "MALFORMED"
        else:
            lifecycle_ok = (lifecycle_shape_ok and counts["scoped_attempts_returned"] == calls
                            and counts["qualified_cancel_claims"] == claimed_returns)
            if not lifecycle_ok:
                returned = "LIFECYCLE_INVALID"
            elif cs:
                returned = "CLAIMED_SUCCESS"
            elif success:
                returned = "OTHER_ATTEMPT_SUCCESS"
            elif ca:
                returned = "CLAIMED_REQUEST_ABORTED"
            elif co:
                returned = "CLAIMED_OTHER_ERROR"
            elif aborted:
                returned = "UNCLAIMED_REQUEST_ABORTED"
            elif other:
                returned = "UNCLAIMED_OTHER_ERROR"
            else:
                returned = "NO_RETURN"
    else:
        returned = "MALFORMED"

    if any(type(counts[k]) is not int or not 0 <= counts[k] <= CALLBACK_OBSERVATION_LIMIT
           for k in CALLBACK_COUNT_FIELDS):
        callback = "MALFORMED"
    else:
        buckets = ("unmatched_no_active_attempt", "unmatched_context", "unmatched_no_claim",
                   "unmatched_attempt_serial", "unmatched_unsupported_dense_message",
                   "unmatched_invalid_message_type")
        active = [name for name in buckets if counts[name]]
        matched = counts["matched_cancel_callbacks"]
        unmatched = counts["unmatched_cancel_callbacks"]
        observed = counts["observed_cancel_callbacks"]
        distinct = counts["matched_cancel_attempts"]
        carried = counts["claimed_return_cancel_callbacks"]
        overflow = counts["callback_count_overflow"]
        if (sum(counts[k] for k in buckets) != unmatched or observed != matched + unmatched
                or distinct > matched or distinct > 2 or carried > matched or overflow > 1
                or (overflow and observed != CALLBACK_OBSERVATION_LIMIT)):
            callback = "MALFORMED"
        elif overflow:
            callback = "OVERFLOW"
        elif len(active) > 1:
            callback = "UNMATCHED_MIXED"
        elif active:
            callback = active[0].upper()
        elif not lifecycle_shape_ok:
            callback = "MALFORMED" if not lifecycle_valid else "LIFECYCLE_INVALID"
        elif matched == 0:
            callback = "ZERO" if distinct == carried == 0 else "MALFORMED"
        elif (distinct != 1 or carried != matched or counts["qualified_cancel_claims"] != 1
              or counts["scoped_attempts_started"] != 1 or counts["scoped_attempts_returned"] != 1):
            callback = "LIFECYCLE_INVALID"
        elif matched == 1:
            callback = "MATCHED_SINGLE"
        elif matched == 2:
            callback = "MATCHED_DOUBLE"
        else:
            callback = "RESPONSE_LIMIT_EXCEEDED"
    return returned, callback


def validate_profile_metrics(row: dict, policy: str, size: int, cancel: bool) -> None:
    if row.get("buffer_policy") != policy:
        raise ValueError("profile policy mismatch")
    counts = row.get("copyfile2")
    paths = row.get("engine_paths")
    done = row.get("outcome") == "done"
    if policy == "native":
        if counts is not None or paths != []:
            raise ValueError("native API must not claim CopyFile2 flags")
    else:
        returned, callback = classify_profile_count_evidence(counts)
        if (returned in {"MALFORMED", "LIFECYCLE_INVALID"}
                or callback in {"MALFORMED", "LIFECYCLE_INVALID"}):
            raise ValueError("invalid profile flag/return/callback/attempt evidence")
        requests = counts["default_requested_unbuffered"]
        removed = counts["policy_removed_unbuffered"]
        unbuffered = counts["calls_with_unbuffered"]
        buffered = counts["calls_without_unbuffered"]
        successes = counts["successes_with_unbuffered"] + counts["successes_without_unbuffered"]
        fallbacks = counts["fallback_attempts"]
        expected = int(size >= 256 * MIB)
        first_unbuffered = expected if policy == "existing" else 0
        if (paths != ["fast copy"] or requests != expected
                or removed != (expected if policy == "buffered" else 0)
                or unbuffered != first_unbuffered
                or fallbacks > first_unbuffered
                or buffered != 1 - first_unbuffered + fallbacks
                or counts["successes_with_unbuffered"] > unbuffered
                or counts["successes_without_unbuffered"] > buffered
                or (fallbacks and counts["successes_with_unbuffered"])):
            raise ValueError("profile did not establish exact fast-copy policy")
        if done:
            if (callback != "ZERO" or returned != "OTHER_ATTEMPT_SUCCESS"
                    or counts["request_aborted_returns"] != 0
                    or counts["other_error_returns"] != fallbacks
                    or counts["claimed_success_returns"] or counts["claimed_request_aborted_returns"]
                    or counts["claimed_other_error_returns"]
                    or successes != 1 or (fallbacks and not counts["successes_without_unbuffered"])):
                raise ValueError("profile copy did not establish successful API policy")
        elif not cancel or row.get("outcome") != "cancelled" or successes != 0:
            raise ValueError("profile cancellation did not establish failed API attempt")
        elif callback not in MATCHED_CALLBACK_EVIDENCE:
            raise ValueError("profile cancellation lacks one or two matching responses in one exact attempt")
        elif (fallbacks != 0 or unbuffered + buffered != 1
              or counts["scoped_attempts_started"] != 1 or counts["scoped_attempts_returned"] != 1
              or counts["qualified_cancel_claims"] != 1 or counts["matched_cancel_attempts"] != 1
              or counts["claimed_return_cancel_callbacks"] != counts["matched_cancel_callbacks"]
              or counts["active_attempts_at_snapshot"] or counts["lifecycle_invalid"]
              or returned != "CLAIMED_REQUEST_ABORTED" or counts["request_aborted_returns"] != 1
              or counts["other_error_returns"] != 0):
            raise ValueError("profile cancellation lacks one exact claimed native REQUEST_ABORTED return without fallback")
    if cancel and not done:
        latency = row.get("cancel_latency_seconds")
        progressed = row.get("cancel_progress_bytes")
        elapsed = row.get("elapsed_seconds")
        if (policy == "native" or row.get("cancel_trigger") != "reported_progress"
                or type(progressed) is not int or not 0 < progressed < size
                or type(latency) not in (int, float) or not math.isfinite(latency)
                or type(elapsed) not in (int, float) or not math.isfinite(elapsed)
                or not 0 <= latency <= min(3.0, elapsed)):
            raise ValueError("profile cancellation lacks bounded in-flight byte progress")
    flush, total = row.get("flush_seconds"), row.get("api_plus_flush_seconds")
    if cancel or not done:
        if flush is not None or total is not None:
            raise ValueError("cancel/failed profile must not report flush timing")
    elif (type(flush) not in (float, int) or not math.isfinite(flush) or not 0 <= flush <= 180
          or type(total) not in (float, int) or not math.isfinite(total)
          or not math.isclose(total, row["elapsed_seconds"] + flush, rel_tol=1e-9, abs_tol=1e-9)):
        raise ValueError("missing or invalid equal owned-file flush timing")

def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile. At fewer than 20 samples p95 is descriptive only."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p * len(ordered)) - 1)]


def aggregate(rows: list[dict], repetitions: int) -> dict:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        if row["kind"] == "copy":
            groups[(row["workload"], row["cache"], row["variant"])].append(row)
    report: dict[str, dict] = {}
    for key, items in groups.items():
        good = [r for r in items if r.get("integrity") is True and r.get("outcome") == "done"]
        seconds = [r["elapsed_seconds"] for r in good]
        stats = {"attempted": len(items), "valid": len(good)}
        if seconds:
            p50 = statistics.median(seconds)
            stats.update(p50_seconds=p50, p95_seconds=percentile(seconds, .95),
                         median_mib_per_s=statistics.median(r["bytes"] / MIB / r["elapsed_seconds"] for r in good),
                         p05_mib_per_s=percentile([r["bytes"] / MIB / r["elapsed_seconds"] for r in good], .05),
                         median_files_per_s=statistics.median(r["files"] / r["elapsed_seconds"] for r in good),
                         relative_mad=statistics.median(abs(s - p50) for s in seconds) / p50)
            for metric in ("cpu_seconds", "sampled_peak_working_set_bytes", "sampled_peak_commit_bytes"):
                values = [r[metric] for r in good if r.get(metric) is not None]
                stats[metric + "_p50"] = statistics.median(values) if values else None
                stats[metric + "_p95"] = percentile(values, .95) if values else None
        report["/".join(key)] = stats
    comparisons = []
    for name, cache in sorted({(k[0], k[1]) for k in groups}):
        c = report.get(f"{name}/{cache}/candidate", {})
        for ref, median_limit, tail_limit in (("baseline", 1.10, 1.25), ("native", 1.15, 1.30)):
            r = report.get(f"{name}/{cache}/{ref}", {})
            record = {"workload": name, "cache": cache, "reference": ref,
                      "p50_limit": median_limit, "p95_limit": tail_limit}
            # A comparison requires exact equal fixture content for each matched trial.
            candidate_rows = groups.get((name, cache, "candidate"), [])
            reference_rows = groups.get((name, cache, ref), [])
            def signatures(items):
                return {r["trial"]: (r["source_manifest_sha256"], r["bytes"], r["files"]) for r in items}
            if any(s.get("valid", 0) != s.get("attempted", 0) for s in (c, r)):
                record["gate"] = "FAIL_INTEGRITY_OR_OUTCOME"
            elif min(c.get("valid", 0), r.get("valid", 0)) < repetitions:
                record["gate"] = "INCOMPLETE"
            elif (len(signatures(candidate_rows)) != len(candidate_rows)
                  or len(signatures(reference_rows)) != len(reference_rows)
                  or signatures(candidate_rows) != signatures(reference_rows)):
                record["gate"] = "FAIL_UNMATCHED_FIXTURES"
            else:
                c_times = {row["trial"]: row["elapsed_seconds"] for row in candidate_rows}
                r_times = {row["trial"]: row["elapsed_seconds"] for row in reference_rows}
                paired = [c_times[i] / r_times[i] for i in sorted(c_times)]
                deltas = [c_times[i] - r_times[i] for i in sorted(c_times)]
                record["paired_count"] = len(paired)
                record["paired_median_ratio"] = statistics.median(paired)
                record["paired_median_delta_seconds"] = statistics.median(deltas)
                record["paired_median_elapsed_reduction_percent"] = 100 * (1 - statistics.median(paired))
                record["p50_ratio"] = c["p50_seconds"] / r["p50_seconds"]
                record["p95_ratio"] = c["p95_seconds"] / r["p95_seconds"]
                if repetitions < 20:
                    record["gate"] = "SMOKE_ONLY_P95_DESCRIPTIVE"
                elif max(c["relative_mad"], r["relative_mad"]) > .15:
                    record["gate"] = "RETEST_NOISY"
                elif record["p50_ratio"] > median_limit or record["p95_ratio"] > tail_limit:
                    record["gate"] = "INVESTIGATE_REGRESSION"
                else:
                    record["gate"] = "PASS_PROVISIONAL_PARITY"
                if ref == "native" and name in {"small", "mixed"}:
                    record["ambition"] = ("TARGET_MET" if record["gate"] == "PASS_PROVISIONAL_PARITY"
                                          and record["paired_median_ratio"] <= .75
                                          and record["p50_ratio"] <= .75
                                          and record["p95_ratio"] <= 1.0
                                          else "NOT_ESTABLISHED")
            comparisons.append(record)
    cancels = [r for r in rows if r["kind"] == "cancel"]
    return {"groups": report, "comparisons": comparisons, "cancellation": cancels}


def checked_exe(path: str) -> Path:
    exe = Path(path).resolve(strict=True)
    if not stat.S_ISREG(plain(exe).st_mode) or not re.fullmatch(r"arke_platform-[a-z0-9]+\.exe", exe.name):
        raise ValueError("expected explicit Cargo arke-platform test executable")
    return exe


def run_trial(session: Path, exe: Path, variant: str, name: str, cache: str, index: int,
              deadline: float, cancel: bool, *, profile_policy: str | None = None,
              coordinated: bool = False) -> dict:
    # Separate test-only opt-in. No CLI/ordinary smoke or profile calls this.
    if coordinated:
        if (os.environ.get("ARKE_BENCH_COORDINATED_CANCEL") != "YES"
                or os.environ.get(CONFIRM) != "YES"
                or not cancel or profile_policy not in ("existing", "buffered")
                or variant not in ("candidate", "baseline") or name != "profile-1024"
                or cache != "as-generated" or index != 0):
            raise ValueError("invalid coordinated cancellation scope")
        import coordinated_cancel_protocol as coordinated_protocol
        root = require_disposable_windows()
        if session.parent != root or not re.fullmatch(r"arke-transfer-bench-[a-z0-9_]{8,32}", session.name):
            raise ValueError("invalid coordinated session")
        if not stat.S_ISDIR(plain(session).st_mode) or session.resolve(strict=True) != session:
            raise ValueError("invalid coordinated session")
    if profile_policy is not None:
        if (os.environ.get("ARKE_BENCH_BUFFER_PROFILE") != "YES"
                or profile_policy not in ("existing", "buffered", "native")
                or (variant == "native") != (profile_policy == "native")
                or not name.startswith("profile-")
                or (cancel and variant == "native")):
            raise ValueError("invalid separate buffer profile opt-in or arm")
    elif name.startswith("profile-"):
        raise ValueError("profile workload requires separate explicit opt-in")
    spec = workload(name)
    bytes_total = sum(s.size for s in spec)
    if shutil.disk_usage(session).free < 2 * bytes_total + (1 << 30) + len(spec) * 4096:
        raise ValueError("insufficient space with reserved 1 GiB cushion")
    trial = session / ("trial-" + uuid.uuid4().hex)
    trial.mkdir()
    nonce = uuid.uuid4().hex
    (trial / MARKER).write_text(nonce, encoding="ascii")
    source, dest = trial / "source", trial / "dest"
    source.mkdir()
    dest.mkdir()
    seed = 0x41524B45 + index
    expected, dirs = make_fixture(source, spec, seed, deadline)
    if cache == "pre-read":
        validate_complete(source, expected, dirs, deadline)
    if time.monotonic() >= deadline:
        cleanup_fixture(trial, session, nonce)
        raise TimeoutError("suite time budget expired before a new transfer")
    backend = "ifileoperation" if variant == "native" else "arke"
    manifest_bytes = json.dumps(sorted(expected.items()), separators=(",", ":"), ensure_ascii=True).encode()
    base = {"kind": "cancel" if cancel else "copy", "variant": variant, "backend": backend,
            "workload": name, "cache": cache, "trial": index, "seed": seed,
            "bytes": bytes_total, "files": len(spec), "fixture": trial.name,
            "source_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest()}
    env = os.environ.copy()
    env.update(ARKE_BENCH_FIXTURE=str(trial), ARKE_BENCH_NONCE=nonce,
               ARKE_BENCH_ENGINE=backend, ARKE_BENCH_MODE="cancel" if cancel else "copy",
               ARKE_BENCH_EXPECT_BYTES=str(bytes_total), ARKE_BENCH_EXPECT_FILES=str(len(spec)))
    test_name = BENCH_TEST_NAME
    if profile_policy is not None:
        test_name = PROFILE_TEST_NAME
        base["buffer_policy"] = profile_policy
        env["ARKE_BENCH_BUFFER_POLICY"] = profile_policy
    if coordinated:
        test_name = coordinated_protocol.TEST_NAME
        base["kind"] = "coordinated_cancel"
    command = [str(exe), "--exact", test_name,
               "--ignored", "--nocapture", "--test-threads=1"]
    log = session / (trial.name + ".log")
    try:
        # Write output directly to the dedicated log (not an unbounded in-memory pipe).
        with log.open("xb") as output:
            child = subprocess.run(command, cwd=session, env=env, stdout=output,
                                   stderr=subprocess.STDOUT,
                                   timeout=min(180.0, max(1.0, deadline - time.monotonic())),
                                   check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        # subprocess.run terminates only the benchmark process. COM/OS I/O may still be unwinding;
        # do NOT clean this fixture, stop the suite and discard/review the disposable VM.
        return {**base, "outcome": "timeout", "integrity": False, "stop": True}
    try:
        if child.returncode:
            raise ValueError(f"benchmark process exited {child.returncode}")
        if log.stat().st_size > 8 * MIB:
            raise ValueError("benchmark log larger than expected")
        if coordinated:
            # Strict separate protocol; no old V3 row can qualify. Any
            # inconclusive or malformed result retains the owned fixture.
            metrics = coordinated_protocol.parse(log.read_text(encoding="utf-8", errors="replace"))
            coordinated_protocol.validate_native(metrics, profile_policy)
            validate_complete(source, expected, dirs, deadline)
            extra = validate_profile_cancelled_absence(dest, expected, dirs, deadline)
            row = {**base, **metrics, **extra, "integrity": True, "cancel_gate": "COORDINATED_PASS"}
            coordinated_protocol.validate_arm(row, variant, profile_policy)
            cleanup_fixture(trial, session, nonce, expected, deadline)
            return row
        metrics = parse_metrics(log.read_text(encoding="utf-8", errors="replace"), test_name=test_name)
        if (metrics.get("backend") != backend or metrics.get("mode") != ("cancel" if cancel else "copy")
                or metrics.get("bytes") != bytes_total or metrics.get("files") != len(spec)):
            raise ValueError("benchmark backend/mode/count mismatch")
        if profile_policy is not None:
            validate_profile_metrics(metrics, profile_policy, bytes_total, cancel)
        validate_complete(source, expected, dirs, deadline)
        landed = dest / "source"
        exact_profile_cancel = profile_policy is not None and cancel and metrics.get("outcome") == "cancelled"
        if cancel:
            if exact_profile_cancel:
                extra = validate_profile_cancelled_absence(dest, expected, dirs, deadline)
            else:
                if set(p.name for p in dest.iterdir()) - {"source"}:
                    raise ValueError("unexpected destination entry")
                extra = validate_cancelled(landed, source, expected, dirs, deadline)
            latency = metrics.get("cancel_latency_seconds")
            if metrics.get("outcome") == "cancelled" and isinstance(latency, (int, float)) and latency >= 0:
                cancel_gate = "PASS" if latency <= 3.0 else "INVESTIGATE_SLOW_CANCEL"
            elif metrics.get("outcome") == "done":
                validate_complete(landed, expected, dirs, deadline)
                cancel_gate = "INCONCLUSIVE_COMPLETED"
            else:
                raise ValueError("cancel did not return a valid outcome")
            row = {**base, **metrics, **extra, "integrity": True, "cancel_gate": cancel_gate}
        else:
            if metrics.get("outcome") != "done" or set(p.name for p in dest.iterdir()) != {"source"}:
                raise ValueError("transfer did not finish or unexpected destination set")
            validate_complete(landed, expected, dirs, deadline)
            row = {**base, **metrics, "integrity": True}
        if exact_profile_cancel:
            cleanup_fixture(trial, session, nonce, expected, deadline)
        else:
            cleanup_fixture(trial, session, nonce)
        return row
    except (OSError, ValueError, KeyError) as error:
        # Retain only the failed synthetic fixture for review; stop the suite.
        return {**base, "outcome": "error", "integrity": False, "stop": True,
                "error": str(error)}


def commit_sha(value: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F]{40}", value):
        raise argparse.ArgumentTypeError("full 40-character commit SHA required")
    return value.lower()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("run", help="Run only in an explicitly confirmed disposable Windows VM")
    run.add_argument("--candidate-exe", required=True)
    run.add_argument("--baseline-exe", required=True)
    run.add_argument("--candidate-commit", required=True, type=commit_sha)
    run.add_argument("--baseline-commit", required=True, type=commit_sha)
    run.add_argument("--workload", choices=("all", "large", "small", "mixed"), default="all")
    run.add_argument("--cache", choices=("both", "as-generated", "pre-read"), default="both")
    run.add_argument("--repeats", type=int, default=5)
    run.add_argument("--cancel-trials", type=int, default=1)
    run.add_argument("--deadline-min", type=int, default=45)
    run.add_argument("--print-report", action="store_true", help="Print synthetic provenance, results and aggregate as JSON")
    args = parser.parse_args()
    if not 1 <= args.repeats <= 20 or not 0 <= args.cancel_trials <= 3 or not 1 <= args.deadline_min <= 120:
        parser.error("repeats 1–20, cancel trials 0–3, deadline 1–120 min")
    root = require_disposable_windows()
    candidate, baseline = checked_exe(args.candidate_exe), checked_exe(args.baseline_exe)
    if candidate == baseline:
        parser.error("candidate and baseline executable must differ")
    session = Path(tempfile.mkdtemp(prefix="arke-transfer-bench-", dir=root))
    manifest = {"schema": 1, "candidate_commit": args.candidate_commit,
                "baseline_commit": args.baseline_commit,
                "candidate_exe_sha256": hash_file(candidate)[1], "baseline_exe_sha256": hash_file(baseline)[1],
                "platform": platform.platform(), "python": platform.python_version(),
                "cpu_count": os.cpu_count(), "token_elevated": False, "cache": args.cache, "workload": args.workload,
                "repeats": args.repeats, "cancel_trials": args.cancel_trials}
    (session / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Benchmark session: {session}", flush=True)
    names = ["large", "small", "mixed"] if args.workload == "all" else [args.workload]
    caches = ["as-generated", "pre-read"] if args.cache == "both" else [args.cache]
    plan = [(i, name, cache, variant, False) for i, name, cache, variant in schedule(args.repeats, names, caches)]
    for i in range(args.cancel_trials):
        for variant in (("candidate", "baseline") if i % 2 == 0 else ("baseline", "candidate")):
            plan.append((i, "cancel", "as-generated", variant, True))
    deadline = time.monotonic() + args.deadline_min * 60
    rows = []
    stopped = None
    for index, name, cache, variant, cancel in plan:
        try:
            if time.monotonic() >= deadline:
                stopped = "suite deadline"
                break
            exe = baseline if variant == "baseline" else candidate
            row = run_trial(session, exe, variant, name, cache, index, deadline, cancel)
        except (OSError, ValueError, TimeoutError) as error:
            stopped = str(error)
            break
        rows.append(row)
        with (session / "results.jsonl").open("a", encoding="utf-8") as out:
            out.write(json.dumps(row) + "\n")
        print(f"{variant} {name} {cache} trial {index}: {row['outcome']}", flush=True)
        if row.get("stop"):
            stopped = "failed/timed-out synthetic fixture retained"
            break
    summary = {**aggregate(rows, args.repeats), "planned": len(plan), "attempted": len(rows),
               "stopped": stopped, "complete": stopped is None and len(rows) == len(plan)}
    (session / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Summary: {session / 'summary.json'}")
    if args.print_report:
        print(json.dumps({"manifest": manifest, "rows": rows, "summary": summary}), flush=True)
    if not summary["complete"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
