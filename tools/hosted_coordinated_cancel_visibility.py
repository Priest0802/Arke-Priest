"""Only typed, reconstructed public evidence from the sealed parent directory."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hosted_coordinated_cancel_child as child
import hosted_transfer_child as shared
import coordinated_cancel_protocol as coord

PREFIX = "ARKE_COORDINATED_CANCEL_GATE_V1 "
PARENT_STAGES = {"PARENT_GUARD", "PARENT_SCRATCH", "PARENT_INPUTS", "PARENT_ACCOUNT",
                 "PARENT_ACL", "PARENT_PAYLOAD", "PARENT_ENVIRONMENT", "PARENT_COMMAND_LINE",
                 "PARENT_LAUNCH", "PARENT_WAIT", "PARENT_OUTPUT", "PARENT_STATUS",
                 "PARENT_DIAGNOSTIC", "PARENT_RESULT", "PARENT_POSTVERIFY",
                 "PARENT_CLEANUP", "PARENT_COMPLETE"}
POSTVERIFY = {"EVIDENCE_ACL", "STAGE_ACL", "PAYLOAD_ACL", "PAYLOAD_INVENTORY",
              "PAYLOAD_HASH", "EXE_INVENTORY", "PYTHON_HASH", "WORK_ROOT",
              "SESSION_ROSTER", "SESSION_SIZE", "OUT_ROSTER", "POSTVERIFY_COMPLETE",
              "JOB_DISPOSE", "ACCOUNT_CLEANUP", "COMPLETE"}
ERRORS = (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError)

def fixed_text(path, limit, allowed):
    try:
        shared.plain(path)
        shared.require(path.stat().st_size <= limit)
        with path.open("rb") as f:
            raw = f.read(limit + 1)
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

def load_json(path, limit):
    shared.plain(path)
    shared.require(path.stat().st_size <= limit)
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    shared.require(len(raw) <= limit)
    return shared.bounded_json(raw.decode("utf-8"))

def validate_safe_summary(value):
    """Independent strict reconstruction of the parent's validated child-only result."""
    shared.keys(value, "classification child_verified_arms arms")
    shared.require(value["classification"] == coord.CLASSIFICATION
                   and type(value["child_verified_arms"]) is int and value["child_verified_arms"] == 4
                   and type(value["arms"]) is list and len(value["arms"]) == 4)
    result = []
    for row, name in zip(value["arms"], child.ARM_NAMES):
        shared.keys(row, "arm attempts responses typed_abort coordinated source_integrity_verified target_absence_verified")
        shared.require(row["arm"] == name and type(row["attempts"]) is int and row["attempts"] == 1
                       and type(row["responses"]) is int and row["responses"] in (1, 2))
        for key in ("typed_abort", "coordinated", "source_integrity_verified", "target_absence_verified"):
            shared.require(row[key] is True)
        result.append({"arm": name, "attempts": 1, "responses": row["responses"],
                       "typed_abort": True, "coordinated": True, "source_integrity_verified": True,
                       "target_absence_verified": True})
    return result

def public_record(evidence, parent_return):
    shared.require(parent_return in ("succeeded", "failed"))
    result = {"schema": 1, "classification": coord.CLASSIFICATION, "gate": "STOPPED",
              "parent_return": parent_return, "parent_stage": "UNKNOWN",
              "postverify_stage": "UNKNOWN", "status": "UNKNOWN",
              "child_stage": None, "child_reason": None, "verified_arms": None,
              "verified_prefix": [], "first_unverified_arm": None, "arms": [],
              "evidence": "EVIDENCE_REJECTED"}
    try:
        shared.plain(evidence, True)
        result["parent_stage"] = fixed_text(evidence / "parent-stage.txt", 64, PARENT_STAGES) or "UNKNOWN"
        result["postverify_stage"] = fixed_text(evidence / "postverify-stage.txt", 64, POSTVERIFY) or "UNKNOWN"
        status = fixed_text(evidence / "standard-status.txt", 64, set(child.STATUS.values()))
        shared.require(status is not None)
        result["status"] = status
        diag = child.validate_diagnostic(load_json(evidence / "standard-diagnostics.json", 16 << 10))
        shared.require(child.STATUS[diag["stage"]] == status)
        result.update(child_stage=diag["stage"], child_reason=diag["reason"],
                      verified_arms=diag["verified_arms"], verified_prefix=diag["verified_prefix"],
                      first_unverified_arm=diag["first_unverified_arm"], evidence="VALIDATED_DIAGNOSTIC")
        if status != child.STATUS["complete"]:
            return result
        # Child success is not parent success. Even validated four-arm proof
        # remains STOPPED unless all parent cleanup and postverify complete.
        arms = validate_safe_summary(load_json(evidence / "standard-coordinated-cancel.json", 16 << 10))
        result.update(arms=arms, evidence="VALIDATED_CHILD_ONLY")
        if parent_return == "succeeded" and result["parent_stage"] == "PARENT_COMPLETE" and result["postverify_stage"] == "COMPLETE":
            result.update(gate="PASSED", evidence="VALIDATED_PARENT_AND_CHILD")
        return result
    except ERRORS:
        return result

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--evidence", required=True)
    p.add_argument("--parent-return", choices=("succeeded", "failed"), required=True)
    args = p.parse_args()
    record = public_record(Path(args.evidence), args.parent_return)
    print(PREFIX + json.dumps(record, allow_nan=False, ensure_ascii=True, separators=(",", ":")))
    return 0 if record["gate"] == "PASSED" else 2

if __name__ == "__main__":
    raise SystemExit(main())
