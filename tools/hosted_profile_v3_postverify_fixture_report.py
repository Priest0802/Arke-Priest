"""Fixed result validator for the tiny fixture only; never reads native logs."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hosted_transfer_child as shared

PREFIX = "ARKE_V3_POSTVERIFY_FIXTURE_V1 "
CLASSIFICATION = "POSTVERIFY_FIXTURE_ONLY"
STAGES = {
    "PARENT_GUARD","PARENT_INPUTS","PARENT_ACCOUNT","PARENT_ACL","PARENT_PAYLOAD",
    "PARENT_LAUNCH","PARENT_WAIT","PARENT_PROOF","POSITIVE_POSTVERIFY","NEGATIVE_POSTVERIFY",
    "EVIDENCE_ACL","STAGE_ACL","PAYLOAD_ACL","PAYLOAD_INVENTORY","PAYLOAD_HASH",
    "EXE_INVENTORY","PYTHON_HASH","WORK_ROOT","SESSION_ROSTER","SESSION_SIZE","OUT_ROSTER",
    "POSTVERIFY_COMPLETE","JOB_DISPOSE","ACCOUNT_CLEANUP","COMPLETE","UNKNOWN",
}


def validate(d, parent_return):
    shared.require(parent_return in ("succeeded","failed"))
    shared.keys(d,"schema classification gate stage positive_verified negative_verified proof")
    shared.require(type(d["schema"]) is int and d["schema"] == 1
                   and d["classification"] == CLASSIFICATION and d["gate"] in ("PASSED","STOPPED")
                   and type(d["stage"]) is str and d["stage"] in STAGES
                   and type(d["positive_verified"]) is bool and type(d["negative_verified"]) is bool
                   and (not d["negative_verified"] or d["positive_verified"]))
    proof=d["proof"]
    if proof is not None:
        shared.keys(proof," ".join(shared.PROOF))
        shared.require(all(type(proof[k]) is bool and proof[k] is v for k,v in shared.PROOF.items()))
    shared.require(not d["positive_verified"] or proof is not None)
    complete = (d["gate"] == "PASSED")
    shared.require(complete == (parent_return == "succeeded"))
    if complete:
        shared.require(d["stage"] == "COMPLETE" and d["positive_verified"] and d["negative_verified"]
                       and proof is not None)
    # Reconstruct only exact validated fixed categories.
    return {"schema":1,"classification":CLASSIFICATION,"gate":d["gate"],"stage":d["stage"],
            "positive_verified":d["positive_verified"],"negative_verified":d["negative_verified"],
            "proof":dict(shared.PROOF) if proof is not None else None,
            "parent_return":parent_return,"evidence":"VALIDATED"}


def report(evidence, parent_return):
    fallback={"schema":1,"classification":CLASSIFICATION,"gate":"STOPPED","stage":"UNKNOWN",
              "positive_verified":False,"negative_verified":False,"proof":None,
              "parent_return":parent_return,"evidence":"MISSING_OR_REJECTED"}
    try:
        shared.plain(evidence,True)
        p=shared.plain(evidence/"fixture-summary.json")
        shared.require(p.stat().st_size <= 4096)
        return validate(shared.bounded_json(shared.read_bounded(p)),parent_return)
    except (OSError,ValueError,TypeError,KeyError,OverflowError,RecursionError):
        return fallback


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--evidence",required=True)
    p.add_argument("--parent-return",required=True,choices=("succeeded","failed"))
    args=p.parse_args()
    r=report(Path(args.evidence),args.parent_return)
    print(PREFIX+json.dumps(r,separators=(",",":"),allow_nan=False))
    return 0 if r["gate"]=="PASSED" else 2


if __name__=="__main__":
    sys.exit(main())
