"""Emit only fixed, independently validated cancellation diagnostic fields.

No runner setup, file transfers, private report reads, or raw exception output.
The evidence directory is the parent-owned scratch directory from the exact
reviewed supervisor. Even malformed input produces a fixed fallback record.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hosted_profile_cancel_child as child
import hosted_transfer_child as shared

PREFIX = "ARKE_PROFILE_CANCEL_DIAGNOSTIC_V2 "
PARENT_STAGES = {
    "PARENT_GUARD", "PARENT_SCRATCH", "PARENT_INPUTS", "PARENT_ACCOUNT", "PARENT_ACL",
    "PARENT_PAYLOAD", "PARENT_ENVIRONMENT", "PARENT_COMMAND_LINE", "PARENT_LAUNCH",
    "PARENT_WAIT", "PARENT_OUTPUT", "PARENT_STATUS", "PARENT_DIAGNOSTIC", "PARENT_RESULT",
    "PARENT_POSTVERIFY", "PARENT_CLEANUP", "PARENT_COMPLETE",
}
STATUS_STAGES = {
    "PASS_PROFILE_CANCEL": {"complete"},
    "FAIL_ENVIRONMENT": {"environment"},
    "FAIL_TOKEN": {"token"},
    "FAIL_PREFLIGHT": {"binary_preflight", "fixture_preflight",
                       "candidate_discovery", "baseline_discovery"},
    "FAIL_HARNESS": {"harness", "result_schema"},
    "FAIL_SCHEMA": {"result_schema"},
}
ERRORS = (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError)


def fixed_text(path, limit, allowed):
    """Read only the specified plain, bounded file and exact allowed text."""
    try:
        shared.plain(path)
        shared.require(path.stat().st_size <= limit)
        # Supervisor writes ASCII and/or UTF-8 with one line ending. No trim
        # of arbitrary leading/trailing whitespace, duplicate lines or tokens.
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
        shared.require(len(raw) <= limit)
        value = raw.decode("ascii")
        if value.endswith("\r\n"):
            value = value[:-2]
        elif value.endswith("\n"):
            value = value[:-1]
        shared.require(value in allowed)
        return value
    except ERRORS:
        return None


def public_diagnostic(evidence, parent_return):
    """Reconstruct an allowlisted status. Never echo a raw file or exception."""
    shared.require(parent_return in {"succeeded", "failed"})
    result = {
        "schema": 2, "gate": "STOPPED",
        "parent_return": parent_return,
        "parent_stage": "PARENT_STAGE_UNAVAILABLE",
        "status": "NO_VALIDATED_STATUS",
        "evidence": "EVIDENCE_DIRECTORY_REJECTED",
        "child_stage": None, "child_reason": None,
        "native_return_evidence": None, "callback_evidence": None,
        "verified_arms": None, "first_unverified_arm": None,
        "verified_prefix": [],
    }
    try:
        shared.plain(evidence, True)
    except ERRORS:
        return result
    stage = fixed_text(evidence / "parent-stage.txt", 64, PARENT_STAGES)
    if stage is not None:
        result["parent_stage"] = stage
    status = fixed_text(evidence / "standard-status.txt", 64, STATUS_STAGES)
    if status is None:
        result["evidence"] = "STATUS_MISSING_OR_REJECTED"
        return result
    result["status"] = status
    try:
        path = shared.plain(evidence / "standard-diagnostics.json")
        shared.require(path.stat().st_size <= 16 << 10)
        with path.open("rb") as stream:
            raw = stream.read((16 << 10) + 1)
        shared.require(len(raw) <= 16 << 10)
        diag = child.validate_diagnostic(shared.bounded_json(raw.decode("utf-8")))
        shared.require(diag["stage"] in STATUS_STAGES[status])
    except ERRORS:
        result["evidence"] = "DIAGNOSTIC_MISSING_OR_REJECTED"
        return result
    # This is the independently revalidated status/diagnostic pair, not
    # arbitrary child output. Prefix labels are reconstructed from fixed PLAN.
    result.update(evidence="VALIDATED_STATUS_AND_DIAGNOSTIC",
                  child_stage=diag["stage"], child_reason=diag["reason"],
                  native_return_evidence=diag["native_return_evidence"],
                  callback_evidence=diag["callback_evidence"],
                  verified_arms=diag["verified_arms"],
                  first_unverified_arm=diag["first_unverified_arm"],
                  verified_prefix=["/".join(arm[1:]) for arm in child.PLAN[:diag["verified_arms"]]])
    if status == "PASS_PROFILE_CANCEL" and parent_return == "succeeded":
        result["gate"] = "PASSED"
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--evidence", required=True)
    p.add_argument("--parent-return", required=True, choices=("succeeded", "failed"))
    args = p.parse_args()
    record = public_diagnostic(Path(args.evidence), args.parent_return)
    print(PREFIX + json.dumps(record, ensure_ascii=True, allow_nan=False, separators=(",", ":")))
    return 0 if record["gate"] == "PASSED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
