"""Pure report validator and gated standard-account entrypoint, source only."""
import ctypes as C
import json
import os
from pathlib import Path
import runpy
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import direct_copyfile2_contract as direct
import hosted_transfer_child as shared

READY = b"ARKE_DIRECT_JOB_READY_V1\n"
PUBLIC = "ARKE_DIRECT_COPYFILE2_SUPERVISOR_V1 "
LIMIT = 8192


def current_process_in_job():
    shared.require(os.name == "nt")
    kernel = C.WinDLL("kernel32", winmode=0x800)
    kernel.GetCurrentProcess.restype = C.c_void_p
    kernel.IsProcessInJob.argtypes = [C.c_void_p, C.c_void_p, C.POINTER(C.c_int32)]
    kernel.IsProcessInJob.restype = C.c_int32
    in_job = C.c_int32()
    shared.require(kernel.IsProcessInJob(kernel.GetCurrentProcess(), None, C.byref(in_job)) != 0)
    return in_job.value == 1


def ready(stream, job_check):
    shared.require(stream.readline(len(READY) + 1) == READY
                   and stream.read(1) == b"" and job_check() is True)


def validate_output(data, exit_code):
    shared.require(type(data) is bytes and len(data) <= LIMIT
                   and type(exit_code) is int and exit_code in (0, 1, 2))
    text = data.decode("ascii")
    if text.endswith("\r\n"):
        text = text[:-2]
    elif text.endswith("\n"):
        text = text[:-1]
    shared.require("\n" not in text and "\r" not in text and text.startswith(direct.PREFIX))
    report = shared.bounded_json(text[len(direct.PREFIX):])
    if report == {"schema": 1, "status": "BOUNDARY_REJECTED"}:
        shared.keys(report, "schema status")
        shared.require(type(report["schema"]) is int and exit_code == 1)
    else:
        direct.validate_public(report)
        shared.require(direct.result_exit(report) == exit_code)
    return {"schema": 1, "supervisor_status": "VALIDATED", "child_exit": exit_code, "child": report}


def main():
    gate = sys.argv[1:2] == ["gate"]
    try:
        if gate:
            shared.require(os.name == "nt")
            ready(sys.stdin.buffer, current_process_in_job)
            script = shared.plain(Path(__file__).resolve().parent / "direct_copyfile2_contract.py")
            sys.argv[:] = [str(script), *sys.argv[2:]]
            runpy.run_path(str(script), run_name="__main__")
            raise ValueError("unexpected direct return")
        if len(sys.argv) == 3 and sys.argv[1] == "validate" and sys.argv[2] in ("0", "1", "2"):
            result = validate_output(sys.stdin.buffer.read(LIMIT + 1), int(sys.argv[2]))
            print(PUBLIC + json.dumps(result, separators=(",", ":")))
            return 0
        raise ValueError("invalid boundary mode")
    except SystemExit:
        raise
    except BaseException:
        if gate:
            print(direct.PREFIX + '{"schema":1,"status":"BOUNDARY_REJECTED"}')
        return 1


if __name__ == "__main__":
    sys.exit(main())
