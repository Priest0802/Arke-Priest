"""Direct Win32 contract only: two 64 MiB synthetic CopyFile2 calls, no benchmark.

Explicitly gated to a reviewed disposable standard-account supervisor. No Arke
copy engine, no workflow, no product code. Never invoke on a user PC.
"""
import argparse
import ctypes as C
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hosted_transfer_child as shared
import transfer_benchmark as bench

MIB = 1 << 20
TOTAL = 64 * MIB
RESERVE = 512 * MIB
MAX_EVENTS = 1024
ARMS = {"buffered": 1, "unbuffered": 1 | 4096}
SOURCE = "source.bin"
DEST = {a: a + ".bin" for a in ARMS}
MARKER = "direct-copyfile2-owned.txt"
OPT_IN = "ARKE_DIRECT_COPYFILE2_OPT_IN"
ABORTED = 0x800704D3  # HRESULT_FROM_WIN32(ERROR_REQUEST_ABORTED=1235)
CHUNK_FINISHED = 2
CONTINUE, CANCEL = 0, 1
PREFIX = "ARKE_DIRECT_COPYFILE2_CONTRACT_V1 "
ROW_FIELDS = "arm return_category callbacks matched_context mismatched_context invalid_messages partial_events cancel_responses overflow"
RETURNS = {"SUCCESS", "REQUEST_ABORTED", "OTHER_HRESULT"}
REASONS = {"COMPLETE", "WORKER_TIMEOUT", "WORKER_REJECTED", "FIXTURE_REJECTED",
           "OBSERVATION_REJECTED", "INTEGRITY_REJECTED", "CLEANUP_REJECTED"}
require = shared.require


# Windows SDK / windows-0.62.2 x64 COPYFILE2_MESSAGE header and ChunkFinished
# view. Only read the union member selected by Type == CHUNK_FINISHED.
class ChunkFinished(C.Structure):
    _fields_ = [("stream", C.c_uint32), ("flags", C.c_uint32),
                ("source", C.c_void_p), ("destination", C.c_void_p),
                ("chunk_number", C.c_uint64), ("chunk_size", C.c_uint64),
                ("stream_size", C.c_uint64), ("stream_bytes", C.c_uint64),
                ("total_size", C.c_uint64), ("total_bytes", C.c_uint64)]


class MessageHeader(C.Structure):
    _fields_ = [("kind", C.c_int32), ("padding", C.c_uint32)]


class ChunkMessage(C.Structure):
    _fields_ = [("header", MessageHeader), ("chunk", ChunkFinished)]


class Parameters(C.Structure):
    _fields_ = [("size", C.c_uint32), ("flags", C.c_uint32),
                ("pf_cancel", C.c_void_p), ("callback", C.c_void_p),
                ("context", C.c_void_p)]


def validate_abi():
    require(C.sizeof(C.c_void_p) == 8 and C.sizeof(Parameters) == 32
            and Parameters.context.offset == 24 and C.sizeof(MessageHeader) == 8
            and C.sizeof(ChunkFinished) == 72 and ChunkMessage.chunk.offset == 8
            and ChunkFinished.total_bytes.offset == 64 and C.sizeof(ChunkMessage) == 80)


def return_category(hr):
    require(type(hr) is int and -(1 << 31) <= hr < 1 << 32)
    return {0: "SUCCESS", ABORTED: "REQUEST_ABORTED"}.get(hr & 0xffffffff, "OTHER_HRESULT")


class Observer:
    """Inline callback decision; only valid genuine partial progress can claim."""
    def __init__(self, arm):
        require(arm in ARMS)
        self.arm = arm
        self.callbacks = self.matched_context = self.mismatched_context = 0
        self.invalid_messages = self.partial_events = self.cancel_responses = 0
        self.overflow = False

    def observe(self, context_matches, kind, total=None, transferred=None):
        if self.callbacks >= MAX_EVENTS:
            self.overflow = True
            return CONTINUE
        self.callbacks += 1
        if not context_matches:
            self.mismatched_context += 1
            return CONTINUE
        self.matched_context += 1
        if type(kind) is not int or not 0 <= kind <= 6:
            self.invalid_messages += 1
            return CONTINUE
        if kind == CHUNK_FINISHED:
            if type(total) is not int or total != TOTAL or type(transferred) is not int or not 0 <= transferred <= TOTAL:
                self.invalid_messages += 1
                return CONTINUE
            if 0 < transferred < TOTAL:
                self.partial_events += 1
        # After the first real partial claim, subsequent matched, valid messages
        # get CANCEL as well. Count every response; do not hide duplicates.
        if self.partial_events:
            self.cancel_responses += 1
            return CANCEL
        return CONTINUE

    def row(self, hr):
        return {"arm": self.arm, "return_category": return_category(hr),
                **{key: getattr(self, key) for key in ROW_FIELDS.split()[2:]}}


def native_row(row, arm):
    shared.keys(row, ROW_FIELDS)
    require(type(row["arm"]) is str and row["arm"] == arm
            and type(row["return_category"]) is str and row["return_category"] in RETURNS)
    counts = ROW_FIELDS.split()[2:-1]
    require(all(type(row[k]) is int and 0 <= row[k] <= MAX_EVENTS for k in counts)
            and type(row["overflow"]) is bool)
    require(row["callbacks"] == row["matched_context"] + row["mismatched_context"]
            and row["overflow"] <= (row["callbacks"] == MAX_EVENTS)
            and row["invalid_messages"] + row["cancel_responses"] <= row["matched_context"]
            and row["partial_events"] <= row["cancel_responses"]
            and bool(row["partial_events"]) == bool(row["cancel_responses"]))
    return dict(row)


def classify(row, arm, source_integrity, dest_absent):
    row = native_row(row, arm)
    require(type(source_integrity) is bool and type(dest_absent) is bool)
    if not source_integrity:
        state = "INTEGRITY_REJECTED"
    elif row["overflow"] or row["mismatched_context"] or row["invalid_messages"]:
        state = "OBSERVATION_REJECTED"
    elif not row["partial_events"]:
        state = "INCONCLUSIVE_NO_PARTIAL"
    elif row["return_category"] != "REQUEST_ABORTED":
        state = "INCONCLUSIVE_RETURN"
    elif not dest_absent or row["cancel_responses"] != 1:
        state = "CONTRACT_DIFFERENCE"
    else:
        state = "CONTRACT_MATCH"
    return {**row, "source_integrity": source_integrity, "destination_absent": dest_absent, "state": state}


def validate_public(report):
    shared.keys(report, "schema status reason proof rows")
    require(type(report["schema"]) is int and report["schema"] == 1
            and type(report["status"]) is str and report["status"] in {"COMPLETE", "STOPPED"}
            and type(report["reason"]) is str and report["reason"] in REASONS
            and (report["status"] == "COMPLETE") == (report["reason"] == "COMPLETE")
            and type(report["rows"]) is list
            and len(report["rows"]) <= 2)
    shared.keys(report["proof"], " ".join(shared.PROOF))
    require(all(type(report["proof"][k]) is bool and report["proof"][k] is v for k, v in shared.PROOF.items()))
    for arm, row in zip(ARMS, report["rows"]):
        shared.keys(row, ROW_FIELDS + " source_integrity destination_absent state")
        actual = classify({k: row[k] for k in ROW_FIELDS.split()}, arm,
                          row["source_integrity"], row["destination_absent"])
        require(row == actual)
    require(report["status"] != "COMPLETE" or (len(report["rows"]) == 2
            and all(r["state"] not in {"INTEGRITY_REJECTED", "OBSERVATION_REJECTED"} for r in report["rows"])))
    return report



def result_exit(report):
    report = validate_public(report)
    if report["status"] == "STOPPED":
        return 1
    # COMPLETE means both arms recorded, not that Windows matched our strict
    # contract. An inconclusive/different arm must never produce a green exit.
    return 0 if all(r["state"] == "CONTRACT_MATCH" for r in report["rows"]) else 2


def plain_chain(path, directory=True):
    # No reparse points at *any* ancestor, no lexical traversal, local path only.
    require(path.is_absolute() and ".." not in path.parts
            and path.resolve(strict=True) == path)
    shared.plain(path, directory)
    for parent in path.parents:
        shared.plain(parent, True)
    return path


def own_file(path, maximum=TOTAL):
    plain_chain(path, False)
    info = path.lstat()
    require(info.st_nlink == 1 and 0 <= info.st_size <= maximum)
    return path


def absent(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return True
    return False


def root_path(work, nonce):
    require(re.fullmatch(r"[0-9a-f]{32}", nonce) is not None)
    return work / ("direct-copyfile2-" + nonce)


def verify_owned(root, nonce, allowed):
    plain_chain(root)
    require(root.name == "direct-copyfile2-" + nonce
            and set(p.name for p in root.iterdir()).issubset(set(allowed) | {MARKER, SOURCE})
            and own_file(root / MARKER, 32).read_bytes() == nonce.encode("ascii"))
    return root


def data_blocks():
    for i in range(64):
        yield hashlib.shake_256(b"arke-direct-CopyFile2-contract-v1:" + i.to_bytes(4, "little")).digest(MIB)


def expected_hash():
    digest = hashlib.sha256()
    for block in data_blocks():
        digest.update(block)
    return digest.hexdigest()


def source_matches(path, expected):
    own_file(path)
    if path.stat().st_size != TOTAL:
        return False
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for _ in range(64):
            block = file.read(MIB)
            if len(block) != MIB:
                return False
            digest.update(block)
        if file.read(1):
            return False
    return digest.hexdigest() == expected


def verify_boundary(args):
    require(os.name == "nt" and sys.version_info[:3] == (3, 12, 10))
    validate_abi()
    stage = plain_chain(Path(args.stage))
    require(re.fullmatch(r"arke-standard-smoke-[0-9a-f]{32}", stage.name) is not None)
    work = plain_chain(stage / "work")
    payload = plain_chain(stage / "payload")
    require(Path.cwd() == work and Path(__file__).resolve(strict=True).parent == payload)
    expected = shared.expected_environment(args.windows, str(work), args.account, args.machine, args.tracking)
    expected[OPT_IN] = "YES"
    shared.verify_environment(os.environ, expected)
    shared.verify_token(args.windows, args.sid, bench)
    require(bench.require_disposable_windows() == work)
    k = C.WinDLL("kernel32", winmode=0x800)
    api = k.GetVolumeInformationW
    api.argtypes = [C.c_wchar_p, C.c_wchar_p, C.c_uint32, C.c_void_p,
                    C.c_void_p, C.c_void_p, C.c_wchar_p, C.c_uint32]
    api.restype = C.c_int32
    fs = C.create_unicode_buffer(32)
    require(api(work.drive + "\\", None, 0, None, None, None, fs, len(fs))
            and fs.value == "NTFS" and shutil.disk_usage(work).free >= RESERVE)
    return work, root_path(work, args.nonce)


def native_call(src, dst, arm):
    validate_abi()
    observer = Observer(arm)
    context = C.c_uint64(0x434F505946494C45)  # local valid object, not published
    expected_context = C.addressof(context)
    callback_type = C.WINFUNCTYPE(C.c_int32, C.c_void_p, C.c_void_p)

    @callback_type
    def callback(message, supplied):
        try:
            if supplied != expected_context:
                return observer.observe(False, None)
            if not message:
                return observer.observe(True, None)
            kind = C.cast(message, C.POINTER(MessageHeader)).contents.kind
            if kind == CHUNK_FINISHED:
                chunk = C.cast(message, C.POINTER(ChunkMessage)).contents.chunk
                return observer.observe(True, kind, chunk.total_size, chunk.total_bytes)
            return observer.observe(True, kind)
        except BaseException:
            observer.overflow = True  # reject incomplete observation
            return CONTINUE

    params = Parameters(C.sizeof(Parameters), ARMS[arm], None,
                        C.cast(callback, C.c_void_p), expected_context)
    copy = C.WinDLL("kernel32", winmode=0x800).CopyFile2
    copy.argtypes = [C.c_wchar_p, C.c_wchar_p, C.POINTER(Parameters)]
    copy.restype = C.c_int32
    # Exactly one direct call; no fallback, no timed comparison, pfCancel NULL.
    return observer.row(copy(str(src), str(dst), C.byref(params)))


def worker(args):
    _, root = verify_boundary(args)
    verify_owned(root, args.nonce, DEST.values())
    src = own_file(root / SOURCE)
    dest = root / DEST[args.arm]
    require(absent(dest) and source_matches(src, expected_hash()))
    row = native_row(native_call(src, dest, args.arm), args.arm)
    print(PREFIX + json.dumps(row, separators=(",", ":")))


def clean(root, nonce):
    verify_owned(root, nonce, DEST.values())
    # Confirm complete fixed inventory before deleting ANY entry. No recursive
    # deletion, unknown path, link, reparse point, or marker mismatch tolerated.
    paths = [own_file(p, 32 if p.name == MARKER else TOTAL) for p in root.iterdir()]
    for path in paths:
        if path.name != MARKER:
            own_file(path).unlink()
    own_file(root / MARKER, 32).unlink()
    root.rmdir()


def supervisor(args):
    start = time.monotonic()
    _, root = verify_boundary(args)
    require(absent(root))
    root.mkdir()
    with (root / MARKER).open("xb") as f:
        f.write(args.nonce.encode("ascii"))
    verify_owned(root, args.nonce, ())
    digest = hashlib.sha256()
    with (root / SOURCE).open("xb") as f:
        for block in data_blocks():
            f.write(block)
            digest.update(block)
    expected = digest.hexdigest()
    require(source_matches(root / SOURCE, expected))
    rows, status, reason = [], "STOPPED", "FIXTURE_REJECTED"
    try:
        for arm in ARMS:
            verify_owned(root, args.nonce, DEST.values())
            require(absent(root / DEST[arm]) and source_matches(root / SOURCE, expected))
            seconds = min(60, 180 - (time.monotonic() - start))
            require(seconds > 0)
            command = [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), *sys.argv[1:], "--arm", arm]
            # subprocess.run kills and waits for exactly its child on timeout;
            # external disposable supervisor must independently cap process tree.
            reason = "WORKER_REJECTED"
            result = subprocess.run(command, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    timeout=seconds)
            require(result.returncode == 0 and len(result.stdout) <= 2048)
            line = result.stdout.decode("ascii").strip()
            require(line.startswith(PREFIX) and "\n" not in line and "\r" not in line)
            raw = native_row(shared.bounded_json(line[len(PREFIX):]), arm)
            reason = "FIXTURE_REJECTED"
            missing = absent(root / DEST[arm])
            if not missing:
                own_file(root / DEST[arm])
            row = classify(raw, arm, source_matches(root / SOURCE, expected), missing)
            rows.append(row)
            if row["state"] in {"INTEGRITY_REJECTED", "OBSERVATION_REJECTED"}:
                reason = row["state"]
                break
        else:
            status, reason = "COMPLETE", "COMPLETE"
    except subprocess.TimeoutExpired:
        reason = "WORKER_TIMEOUT"
    except (OSError, ValueError, UnicodeError):
        pass
    # Cleanup is allowed only after both workers returned successfully,
    # the exact reports were verified and source integrity held. A timeout,
    # rejected/malformed response or unsafe observation leaves the complete
    # test-owned root untouched for disposable runner teardown; a killed
    # child may still have OS I/O unwinding. Never erase this evidence here.
    if status == "COMPLETE":
        try:
            require(len(rows) == len(ARMS)
                    and all(r["source_integrity"] is True
                            and r["state"] not in {"INTEGRITY_REJECTED", "OBSERVATION_REJECTED"}
                            for r in rows))
            verify_owned(root, args.nonce, DEST.values())
            require(source_matches(root / SOURCE, expected))
            for row in rows:
                dest = root / DEST[row["arm"]]
                require(absent(dest) is row["destination_absent"])
                if not row["destination_absent"]:
                    own_file(dest)
            clean(root, args.nonce)
        except (OSError, ValueError):
            status, reason = "STOPPED", "CLEANUP_REJECTED"
    report = validate_public({"schema": 1, "status": status, "reason": reason, "proof": shared.PROOF, "rows": rows})
    print(PREFIX + json.dumps(report, separators=(",", ":")))
    return result_exit(report)


class FixedParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("invalid arguments")


def main():
    p = FixedParser(add_help=False)
    for key in ("stage", "windows", "account", "machine", "sid", "tracking", "nonce"):
        p.add_argument("--" + key, required=True)
    p.add_argument("--arm", choices=tuple(ARMS))
    try:
        args = p.parse_args()
        if args.arm is not None:
            worker(args)
            return 0
        return supervisor(args)
    except BaseException:
        # No raw path, SID, user, exception, or unexpected child output.
        print(PREFIX + '{"schema":1,"status":"BOUNDARY_REJECTED"}')
        return 1


if __name__ == "__main__":
    sys.exit(main())
