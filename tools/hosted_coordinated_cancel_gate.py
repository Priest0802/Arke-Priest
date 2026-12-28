"""Start gate for the exact existing coordinated child. No native copy or user data here."""
import ctypes as C
import os
from pathlib import Path
import runpy
import sys

READY = b"ARKE_COORDINATED_JOB_READY_V1\n"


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
    # Parent verifies specific private job membership before writing this
    # exact token. Child independently confirms job membership and EOF.
    if stream.readline(len(READY) + 1) != READY or stream.read(1) != b"" or job_check() is not True:
        raise ValueError("gate refused")


def launch(stream, job_check, args, execute=runpy.run_path):
    ready(stream, job_check)
    if args[:1] != ["run"]:
        raise ValueError("only cancellation child run mode")
    script = Path(__file__).resolve(strict=True).parent / "hosted_coordinated_cancel_child.py"
    # This source and exact payload ACL/hash are verified by parent.
    sys.argv[:] = [str(script), *args]
    execute(str(script), run_name="__main__")
    raise ValueError("unexpected child return")


def main():
    try:
        launch(sys.stdin.buffer, current_process_in_job, sys.argv[1:])
    except SystemExit:
        raise
    except BaseException:
        return 2  # no raw exception, path, or secret output


if __name__ == "__main__":
    sys.exit(main())
