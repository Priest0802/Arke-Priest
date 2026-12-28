"""Private cargo-log classifier, fixed compile-only public record.

No raw compiler/cargo diagnostics, filenames, command lines, arbitrary code
strings, environment or artifact paths are emitted. Patterns are observations,
not proof of root cause; empty diagnostics remain an explicit unknown.
"""
from __future__ import annotations

import argparse
import json
import re
import stat
import sys
from pathlib import Path

PREFIX = "ARKE_COORDINATED_COMPILE_DIAGNOSTIC_V1 "
TYPECHECK_PREFIX = "ARKE_COORDINATED_TYPECHECK_DIAGNOSTIC_V1 "
MAX_JSON = 128 << 20
MAX_STDERR = 16 << 20
MAX_LINE = 2 << 20
MAX_LINES = 100_000
MAX_CODES = 32
REPARSE = 0x400
LINTS = frozenset(("unused_must_use", "unsafe_op_in_unsafe_fn", "unfulfilled_lint_expectations",
                   "unused_imports", "unused_variables", "unused_mut", "unused_assignments",
                   "unreachable_code", "unreachable_pub", "private_interfaces", "private_bounds",
                   "missing_docs", "dead_code", "unused_lifetimes", "redundant_lifetimes",
                   "trivial_numeric_casts", "unit_bindings"))
# Match only fixed categories, never publish a captured substring.
MESSAGE_PATTERNS = {
    "LINK_DIAGNOSTIC": r"linking with .{1,250} failed|linker .{1,250} (?:not found|failed)|could not find native static library|unresolved external symbol|undefined reference",
    "MACRO_DIAGNOSTIC": r"proc(?:edural)? macro (?:panicked|failed)|proc-macro derive panicked|custom attribute panicked",
    "TARGET_DIAGNOSTIC": r"can.t find crate for|target may not be installed|target specification",
    "RESOURCE_DIAGNOSTIC": r"out of memory|allocation .{1,150} failed|no space left on device|not enough memory",
    "MUST_USE_DIAGNOSTIC": r"unused .{1,200} must be used|unused return value of",
}
STDERR_PATTERNS = {
    "DEPENDENCY_FETCH": r"failed to (?:download|get|fetch)|unable to update .{1,500}|failed to load source for dependency",
    "NETWORK": r"spurious network error|could not resolve host|failed to connect|network failure|operation timed out",
    "LOCKED_RESOLUTION": r"lock file .{1,500} needs to be updated|failed to select a version for|no matching package named",
    "CUSTOM_BUILD": r"failed to run custom build command for|custom build command failed",
    "HOST_TOOLCHAIN": r"failed to find tool|tool .{1,250} not found|linker .{1,250} not found|C compiler cannot create executables|MSVC toolchain",
    "LINK": r"linking with .{1,250} failed|LNK[0-9]{4}|unresolved external symbol|undefined reference|could not find native static library",
    "RESOURCE": r"out of memory|no space left on device|not enough memory|signal: 9|SIGKILL|STATUS_NO_MEMORY|0xc0000017",
    "PROCESS_EXIT": r"process didn't exit successfully|could not execute process|process exited with",
    "RUSTC_ABORT": r"could not compile|aborting due to",
}
UNKNOWN = "UNCLASSIFIED_FAILURE"


class Refused(ValueError):
    """Internal fixed refusal, never serialize exception data."""


def require(ok):
    if not ok:
        raise Refused()


def plain(path, max_size):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & REPARSE)
            and 0 <= info.st_size <= max_size)
    return info


def bounded_lines(path, max_size):
    before = plain(path, max_size)
    read = 0
    with path.open("rb") as stream:
        for index in range(MAX_LINES + 1):
            chunk = stream.readline(MAX_LINE + 1)
            if not chunk:
                break
            read += len(chunk)
            require(index < MAX_LINES and len(chunk) <= MAX_LINE and read <= max_size)
            # Invalid UTF-8 is a refused record, not a silent replacement.
            yield chunk.decode("utf-8", errors="strict")
    after = plain(path, max_size)
    require(read == before.st_size == after.st_size and before.st_mtime_ns == after.st_mtime_ns)


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result)
        result[key] = value
    return result


def constants(_):
    raise Refused()



def nonempty(value):
    return type(value) is str and bool(value)


def strings(value, nonempty_list=False):
    return (type(value) is list and (not nonempty_list or bool(value))
            and all(nonempty(x) for x in value))


def target_shape(target):
    return (type(target) is dict
            and set(target) == {"kind", "crate_types", "name", "src_path", "edition", "doc", "doctest", "test"}
            and strings(target["kind"], True) and strings(target["crate_types"], True)
            and all(nonempty(target[k]) for k in ("name", "src_path", "edition"))
            and all(type(target[k]) is bool for k in ("doc", "doctest", "test")))


def artifact_shape(r):
    p = r.get("profile")
    return (set(r) == {"reason", "package_id", "manifest_path", "target", "profile", "features", "filenames", "executable", "fresh"}
            and nonempty(r["package_id"]) and nonempty(r["manifest_path"]) and target_shape(r["target"])
            and type(p) is dict and set(p) == {"opt_level", "debuginfo", "debug_assertions", "overflow_checks", "test"}
            and p["opt_level"] in ("0", "1", "2", "3", "s", "z")
            and (p["debuginfo"] is None or (type(p["debuginfo"]) is int and 0 <= p["debuginfo"] <= 2)
                 or (type(p["debuginfo"]) is str and p["debuginfo"] in ("none", "line-directives-only", "line-tables-only", "limited", "full")))
            and all(type(p[k]) is bool for k in ("debug_assertions", "overflow_checks", "test"))
            and strings(r["features"]) and strings(r["filenames"]) and type(r["fresh"]) is bool
            and (r["executable"] is None or nonempty(r["executable"])))


def script_shape(r):
    return (set(r) == {"reason", "package_id", "linked_libs", "linked_paths", "cfgs", "env", "out_dir"}
            and nonempty(r["package_id"]) and nonempty(r["out_dir"])
            and all(strings(r[k]) for k in ("linked_libs", "linked_paths", "cfgs"))
            and type(r["env"]) is list
            and all(type(pair) is list and len(pair) == 2 and nonempty(pair[0]) and type(pair[1]) is str
                    for pair in r["env"]))


def message_shape(r):
    m = r.get("message")
    if not (set(r) == {"reason", "package_id", "manifest_path", "target", "message"}
            and nonempty(r["package_id"]) and nonempty(r["manifest_path"]) and target_shape(r["target"])
            and type(m) is dict and {"level", "message", "code", "spans", "children", "rendered"} <= set(m)
            and nonempty(m["level"]) and type(m["message"]) is str
            and type(m["spans"]) is list and type(m["children"]) is list
            and (m["rendered"] is None or type(m["rendered"]) is str)):
        return False
    code = m["code"]
    return code is None or (type(code) is dict and set(code) == {"code", "explanation"}
                            and nonempty(code["code"])
                            and (code["explanation"] is None or type(code["explanation"]) is str))


def fixed_base(exit_code, typecheck=False):
    out = {"schema":1, "classification":"COMPILE_DIAGNOSTIC_ONLY",
            "gate":"STOPPED", "cargo_return":"success" if exit_code == 0 else "failure",
            "input":"UNVERIFIED", "json_records":0, "json_rejected":0,
            "compiler_errors":0, "coded_errors":0, "lint_errors":0,
            "uncoded_errors":0, "other_code_errors":0, "platform_error_records":0,
            "rustc_codes":[], "lint_codes":[], "compiler_categories":[],
            "stderr_categories":[], "stderr_error_lines":0,
            "build_finished":"UNKNOWN", "platform_test_artifacts":0}
    if typecheck:
        out["classification"] = "TYPECHECK_DIAGNOSTIC_ONLY"
        out["platform_test_metadata"] = 0
    return out


def classify(messages: Path, stderr: Path, exit_code: int, *, typecheck=False):
    require(type(exit_code) is int and -(1 << 31) <= exit_code <= 0xFFFFFFFF and type(typecheck) is bool)
    out = fixed_base(exit_code, typecheck)
    codes, lints, compiler, stderr_kinds = set(), set(), set(), set()
    finished = []
    try:
        for line in bounded_lines(messages, MAX_JSON):
            try:
                r = json.loads(line, object_pairs_hook=unique_pairs, parse_constant=constants)
                require(type(r) is dict and type(r.get("reason")) is str)
            except (ValueError, TypeError, RecursionError, OverflowError):
                out["json_rejected"] += 1
                continue
            out["json_records"] += 1
            reason = r["reason"]
            if finished:
                out["json_rejected"] += 1
                continue
            if reason not in ("compiler-message", "compiler-artifact", "build-script-executed", "build-finished"):
                out["json_rejected"] += 1
                continue
            if reason == "build-finished":
                if set(r) != {"reason", "success"} or type(r.get("success")) is not bool:
                    out["json_rejected"] += 1
                else:
                    finished.append(r["success"])
                continue
            if reason == "build-script-executed":
                if not script_shape(r):
                    out["json_rejected"] += 1
                continue
            if reason == "compiler-artifact":
                if not artifact_shape(r):
                    out["json_rejected"] += 1
                    continue
                target, profile, exe = r["target"], r["profile"], r["executable"]
                if target["name"] == "arke_platform" and profile["test"] is True:
                    lib_test = (target["kind"] == ["lib"]
                                and target["crate_types"] in (["lib"], ["rlib"])
                                and target["test"] is True)
                    if typecheck:
                        # Pinned Cargo check --tests produces a lib test metadata
                        # artifact with no executable and a single .rmeta file.
                        # Never reinterpret a full compile artifact as a check.
                        if (lib_test and exe is None and len(r["filenames"]) == 1
                                and r["filenames"][0].lower().endswith(".rmeta")):
                            out["platform_test_metadata"] += 1
                        else:
                            if nonempty(exe):
                                out["platform_test_artifacts"] += 1
                            out["json_rejected"] += 1
                    elif (not lib_test or not nonempty(exe)
                            or not exe.lower().endswith(".exe") or exe not in r["filenames"]):
                        out["json_rejected"] += 1
                    else:
                        out["platform_test_artifacts"] += 1
                continue
            if not message_shape(r):
                out["json_rejected"] += 1
                continue
            exact_platform = r["target"]["name"] == "arke_platform"
            message = r["message"]
            if message["level"] != "error":
                continue
            out["compiler_errors"] += 1
            out["platform_error_records"] += int(exact_platform)
            raw_code = message.get("code")
            code = raw_code.get("code") if type(raw_code) is dict else None
            if type(code) is str and re.fullmatch(r"E[0-9]{4}", code):
                out["coded_errors"] += 1
                codes.add(code)
            elif type(code) is str and code in LINTS:
                out["lint_errors"] += 1
                lints.add(code)
            elif raw_code is None:
                out["uncoded_errors"] += 1
            else:
                out["other_code_errors"] += 1
            require(len(codes) <= MAX_CODES and len(lints) <= MAX_CODES)
            text = message.get("message")
            if type(text) is not str:
                out["json_rejected"] += 1
                continue
            tags = {name for name, pattern in MESSAGE_PATTERNS.items() if re.search(pattern, text, re.I)}
            compiler.update(tags if tags else {"OTHER_COMPILER_ERROR"})
        for line in bounded_lines(stderr, MAX_STDERR):
            if re.match(r"^\s*error(?::|\[| occurred)", line, re.I):
                out["stderr_error_lines"] += 1
            stderr_kinds.update(name for name, pattern in STDERR_PATTERNS.items() if re.search(pattern, line, re.I))
        require(len(finished) <= 1)
        out["input"] = "VALIDATED" if out["json_rejected"] == 0 else "PARTIAL_JSON_REJECTED"
        out["build_finished"] = ("SUCCESS" if finished[0] else "FAILURE") if finished else "UNKNOWN"
        out["rustc_codes"] = sorted(codes)
        out["lint_codes"] = sorted(lints)
        out["compiler_categories"] = sorted(compiler)
        out["stderr_categories"] = sorted(stderr_kinds)
        if exit_code == 0 and not out["json_rejected"] and not out["compiler_errors"] and not out["stderr_error_lines"] and finished == [True]:
            if typecheck and out["platform_test_metadata"] == 1 and out["platform_test_artifacts"] == 0:
                out["gate"] = "TYPECHECKED_ONLY"
            elif not typecheck and out["platform_test_artifacts"] == 1:
                out["gate"] = "COMPILED_ONLY"
        if out["gate"] == "STOPPED" and not out["compiler_errors"] and not out["stderr_categories"]:
            out["stderr_categories"] = [UNKNOWN]
        return out
    except (OSError, ValueError, TypeError, OverflowError, UnicodeError, RecursionError):
        refused = fixed_base(exit_code, typecheck)
        refused["input"] = "MISSING_CHANGED_INVALID_OR_LIMIT"
        return refused


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--messages", required=True)
    p.add_argument("--stderr", required=True)
    p.add_argument("--cargo-exit", required=True, type=int)
    p.add_argument("--typecheck-only", action="store_true")
    a = p.parse_args()
    try:
        record = classify(Path(a.messages), Path(a.stderr), a.cargo_exit, typecheck=a.typecheck_only)
        print((TYPECHECK_PREFIX if a.typecheck_only else PREFIX) + json.dumps(record, separators=(",", ":"), allow_nan=False))
        return 0 if record["gate"] == ("TYPECHECKED_ONLY" if a.typecheck_only else "COMPILED_ONLY") else 2
    except (ValueError, TypeError, OverflowError):
        return 2


if __name__ == "__main__":
    sys.exit(main())
