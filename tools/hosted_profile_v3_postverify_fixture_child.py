"""Tiny disposable postverify fixture writer, never launches a transfer/test binary."""
import argparse
import ctypes as C
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hosted_transfer_child as shared
import transfer_benchmark as bench

READY = b"ARKE_V3_POSTVERIFY_FIXTURE_READY_V1\n"
OPT_IN = "ARKE_PROFILE_POSTVERIFY_FIXTURE_OPT_IN"
STATUS = b"POSTVERIFY_FIXTURE_ONLY"
PROOF = b'{"schema":1,"classification":"FIXTURE_ONLY","proof":{"standard_identity_verified":true,"medium_integrity":true,"administrator":false,"exact_environment_verified":true}}'


def current_process_in_job():
    if os.name != "nt":
        return False
    kernel = C.WinDLL("kernel32", winmode=0x800)
    kernel.GetCurrentProcess.restype = C.c_void_p
    kernel.IsProcessInJob.argtypes = [C.c_void_p, C.c_void_p, C.POINTER(C.c_int32)]
    kernel.IsProcessInJob.restype = C.c_int32
    result = C.c_int32()
    return bool(kernel.IsProcessInJob(kernel.GetCurrentProcess(), None, C.byref(result)) and result.value == 1)


def ready(stream, job_check):
    shared.require(stream.readline(len(READY) + 1) == READY and stream.read(1) == b""
                   and job_check() is True)


def plain_chain(path, directory=True):
    shared.require(path.is_absolute() and ".." not in path.parts and path.resolve(strict=True) == path)
    shared.plain(path, directory)
    for parent in path.parents:
        shared.plain(parent, True)
    return path


def write_new(path, data):
    shared.require(type(data) is bytes and len(data) <= 4096)
    with path.open("xb") as f:
        f.write(data)


def write_fixture(work, out):
    # Caller verifies stage, token, environment and job first. No arbitrary
    # fixture/source path args and no executable invocation or API copy.
    plain_chain(work)
    plain_chain(out)
    shared.require(not any(work.iterdir()) and not any(out.iterdir()))
    session = work / "arke-transfer-bench-synthetic"
    session.mkdir()
    for name in ("profile-manifest.json","profile-results.jsonl","profile-summary.json"):
        write_new(session / name, b'{"classification":"FIXTURE_ONLY"}')
    for i in range(4):
        write_new(session / f"trial-{i:032x}.log", b"synthetic fixture only\n")
    write_new(out / "diagnostics.json", PROOF)
    write_new(out / "private-report.json", b'{"classification":"FIXTURE_ONLY"}')
    write_new(out / "standard-status.txt", STATUS)


def expected_env(windows, work, account, machine, tracking):
    result = shared.expected_environment(windows, work, account, machine, tracking)
    result["ARKE_BENCH_DISPOSABLE_VM"] = "NO"
    result[OPT_IN] = "YES"
    return result


def main():
    p = argparse.ArgumentParser()
    for key in ("stage","windows","account","machine","sid"):
        p.add_argument("--"+key, required=True)
    p.add_argument("--tracking",default="")
    try:
        args = p.parse_args()
        shared.require(os.name == "nt" and sys.version_info[:3] == (3,12,10))
        ready(sys.stdin.buffer, current_process_in_job)
        stage = plain_chain(Path(args.stage))
        shared.require(re.fullmatch(r"arke-standard-smoke-[0-9a-f]{32}",stage.name) is not None)
        work, out, payload = [plain_chain(stage/name) for name in ("work","out","payload")]
        shared.require(Path.cwd() == work and Path(__file__).resolve().parent == payload)
        shared.verify_environment(os.environ,expected_env(args.windows,str(work),args.account,args.machine,args.tracking))
        shared.verify_token(args.windows,args.sid,bench)
        write_fixture(work,out)
        return 0
    except BaseException:
        return 2  # no raw data, arbitrary paths, error strings or account IDs


if __name__ == "__main__":
    sys.exit(main())
