"""Private coordinated native cancellation-only protocol; no CLI or execution.

Separate from ordinary V3 smoke/profile/cancellation. The only valid success
requires exact real rendezvous evidence plus existing V3 native policy checks.
No raw error, identity, paths or performance result is accepted here.
"""
import re
import json

import transfer_benchmark as bench

PREFIX = "ARKE_COORDINATED_CANCEL_V1 "
TEST_NAME = "windows::fileops::transfer_bench::buffer_profile::measure_coordinated_cancel"
CLASSIFICATION = "COORDINATED_NATIVE_CANCELLATION_ONLY"
TOTAL = 1024 * bench.MIB
PLAN = (("candidate", "existing"), ("candidate", "buffered"),
        ("baseline", "existing"), ("baseline", "buffered"))
TERMINAL = {"NO_ATTEMPT", "PREPARATION_DEADLINE", "ATTEMPT_REJECTED",
            "NO_PARTIAL_CALLBACK", "PARTIAL_WITNESS_REJECTED", "NO_SUBSEQUENT_CALLBACK",
            "EVENT_REJECTED", "CLAIM_REJECTED", "REQUEST_UNACKNOWLEDGED",
            "RENDEZVOUS_TIMEOUT", "ACK_REJECTED", "RELEASE_REJECTED",
            "NATIVE_RETURN_UNVERIFIED", "OPERATION_ENDED_WITHOUT_PROOF",
            "PROGRESS_CONTEXT_REJECTED", "DUPLICATE_CALLBACK_ENTRY", "RESPONSE_REJECTED"}
NATIVE = set("schema classification backend mode outcome bytes files buffer_policy engine_paths copyfile2 coordination end_ns".split())
CLOCKS = "attempt_ns witness_ns event_ns claim_ns request_ns ack_ns release_ns first_response_ns deadline_ns".split()
COORD = set(CLOCKS + ["status", "reason", "witness_bytes"])
BASE_EXTRA = set("kind variant workload cache trial seed fixture source_manifest_sha256 complete_files partial_files integrity cancel_gate".split())


def require(ok):
    if not ok:
        raise ValueError("coordinated cancellation evidence rejected")


def exact(d, keys):
    require(type(d) is dict and set(d) == keys)


def integer(value, low, high):
    require(type(value) is int and low <= value <= high)
    return value


def parse(stdout):
    require(type(stdout) is str and len(stdout) <= 8 * bench.MIB)
    libtest = f"test {TEST_NAME} ... " + PREFIX
    rows = []
    for line in stdout.splitlines():
        if line.startswith(PREFIX):
            rows.append(line[len(PREFIX):])
        elif line.startswith(libtest):
            rows.append(line[len(libtest):])
        elif PREFIX in line or bench.RESULT_PREFIX in line:
            raise ValueError("unexpected coordinated protocol framing")
    require(len(rows) == 1)
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result)
            result[key] = value
        return result
    def constant(_):
        raise ValueError("nonfinite coordinated result")
    row = json.loads(rows[0], object_pairs_hook=unique, parse_constant=constant)
    exact(row, NATIVE)
    return row


def validate_native(row, policy):
    """Strict success only; any completed/timeout/rejected arm stays non-pass."""
    exact(row, NATIVE)
    require(policy in ("existing", "buffered"))
    require(type(row["schema"]) is int and row["schema"] == 1
            and row["classification"] == CLASSIFICATION and row["backend"] == "arke"
            and row["mode"] == "coordinated_cancel" and row["outcome"] == "cancelled"
            and type(row["bytes"]) is int and row["bytes"] == TOTAL
            and type(row["files"]) is int and row["files"] == 1
            and row["buffer_policy"] == policy and row["engine_paths"] == ["fast copy"])
    c = row["coordination"]
    exact(c, COORD)
    require(c["status"] == "COORDINATED" and c["reason"] == "SUCCESS")
    a, w, e, claim, request, ack, release, response, deadline = [integer(c[k], 0, 30_000_000_000) for k in CLOCKS]
    end = integer(row["end_ns"], 1, 180_000_000_000)
    progressed = integer(c["witness_bytes"], 1, TOTAL - 1)
    expected_deadline = min(a + 15_000_000_000, 30_000_000_000, e + 250_000_000)
    require(a < 15_000_000_000 and a <= w <= e <= claim <= request <= ack <= release
            and release <= response < deadline == expected_deadline and response <= end
            and end - e <= 3_000_000_000)
    # Derived conservative actual event-to-end clock, not a speed measurement.
    # Reuse every existing V3 policy/count/typed abort/latency rule.
    bench.validate_profile_metrics({
        "buffer_policy": policy, "outcome": "cancelled", "copyfile2": row["copyfile2"],
        "engine_paths": row["engine_paths"], "cancel_trigger": "reported_progress",
        "cancel_progress_bytes": progressed, "cancel_latency_seconds": (end-e)/1e9,
        "elapsed_seconds": end/1e9, "flush_seconds": None, "api_plus_flush_seconds": None,
    }, policy, TOTAL, True)
    return c


def validate_arm(row, variant, policy):
    """After independently verified source/inventory/absence and exact cleanup."""
    exact(row, NATIVE | BASE_EXTRA)
    require((variant, policy) in PLAN and row["variant"] == variant and row["kind"] == "coordinated_cancel"
            and row["workload"] == "profile-1024" and row["cache"] == "as-generated"
            and type(row["trial"]) is int and row["trial"] == 0
            and type(row["seed"]) is int and row["seed"] == 0x41524B45
            and type(row["fixture"]) is str and re.fullmatch(r"trial-[0-9a-f]{32}", row["fixture"])
            and type(row["source_manifest_sha256"]) is str
            and re.fullmatch(r"[0-9a-f]{64}", row["source_manifest_sha256"])
            and row["integrity"] is True and row["cancel_gate"] == "COORDINATED_PASS"
            and type(row["complete_files"]) is int and type(row["partial_files"]) is int
            and row["complete_files"] == row["partial_files"] == 0)
    validate_native({k: row[k] for k in NATIVE}, policy)
    # Safe fixed counts only; no timing values or paths in eventual public bridge.
    return {"arm": variant + "/" + policy, "attempts": 1,
            "responses": row["copyfile2"]["matched_cancel_callbacks"],
            "typed_abort": True, "coordinated": True,
            "source_integrity_verified": True, "target_absence_verified": True}


def validate_four(rows):
    require(type(rows) is list and len(rows) == len(PLAN))
    safe = [validate_arm(row, *arm) for row, arm in zip(rows, PLAN)]
    require(len({r["source_manifest_sha256"] for r in rows}) == 1
            and len({r["fixture"] for r in rows}) == 4)
    # This is child-only evidence. A separate parent must independently validate
    # report/token/environment + shared postverify and COMPLETE before any pass.
    return {"classification": CLASSIFICATION, "child_verified_arms": 4, "arms": safe}


def validate_envelope(envelope, candidate_hash, baseline_hash):
    """Future independent parent validator, still only child proof.

    Caller must establish sealed standard-account identity, exact binaries,
    private job empty, and strict shared postverify + cleanup COMPLETE itself.
    This function does not perform or certify any of those parent OS actions.
    """
    import hosted_transfer_child as shared
    exact(envelope, {"classification", "proof", "manifest", "rows"})
    require(envelope["classification"] == CLASSIFICATION)
    proof = envelope["proof"]
    exact(proof, set(shared.PROOF))
    require(all(type(proof[k]) is bool and proof[k] is v for k,v in shared.PROOF.items()))
    m = envelope["manifest"]
    exact(m, set("schema candidate_source_parent baseline_source_parent candidate_exe_sha256 baseline_exe_sha256 filesystem tier size_mib cache external_timeout_required".split()))
    for digest in (candidate_hash, baseline_hash):
        require(type(digest) is str and re.fullmatch(r"[0-9a-f]{64}", digest))
    require(candidate_hash != baseline_hash and type(m["schema"]) is int and m["schema"] == 1
            and m["candidate_source_parent"] == shared.BASE and m["baseline_source_parent"] == shared.UPSTREAM
            and m["candidate_exe_sha256"] == candidate_hash and m["baseline_exe_sha256"] == baseline_hash
            and m["filesystem"] == "NTFS" and m["tier"] == "coordinated_cancel"
            and type(m["size_mib"]) is int and m["size_mib"] == 1024 and m["cache"] == "as-generated"
            and m["external_timeout_required"] is True)
    return validate_four(envelope["rows"])
