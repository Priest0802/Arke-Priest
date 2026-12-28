# Reviewed isolated Windows cancellation correctness proposal

The exact source-only buffer-policy harness completed its native compile gate in
[run 52238744438](https://github.com/Priest0802/Arke-Priest/actions/runs/52238744438).
Both locked platform test executables compiled, discovered exactly one ignored
profile test, and passed the pure fake-path scope test. No transfers were
executed in that run.

This separate, first-creation-only branch starts from exact successful remote
commit bb5880e5a04bd8cdf238b15cb81b97a1d69a1c33. It proposes **only four
cancellation correctness attempts**, first at 1024 MiB as-generated: candidate
existing and buffered, upstream existing and buffered. A single attempt per
arm, fixed trial seed and matching synthetic manifest. No native API proxy,
ordinary smoke, matched transfer throughput, speed comparison, retries,
deployment or user machine. One standard free public GitHub-hosted Windows x64
job (not self-hosted or larger runner), one initial creation push attempt,
90 minute cap including native compilation; 15 minute inner suite, 180 s
per native child, 20 minute outer standard-account process. No manual dispatch.

The profiling Rust code and driver, exact common source patches, candidate
2de1f609ef5d36c3f3476fec4f1af8c7a0a2aa29, upstream
cbfdc017cd677908ac17f17ef2affb103f664a15, Rust/Cargo 1.100.0, pinned Python
3.12.10, Cargo locks, and ordinary app behavior remain unchanged. Recompile
exact release platform test executables, check exact discovery and fake scope,
verify their hashes before launch. Do not reuse public executable artifacts.

Reuse the previously successful standard-account **parent** supervisor.
Explicit ProfileCancellation switch, exact new branch and additional
ARKE_PROFILE_CANCEL_OPT_IN guard; all parent transfer opt-ins otherwise NO.
The ordinary historical smoke launch path stays separate. On a fresh hosted
VM only, normal local Users-only disposable account with one-run password
in process memory, no admin group, no elevation change, credential bypass,
special privilege or user-device work. Existing ACL-isolated read-only
payload and Modify only on unique synthetic work/out, explicit cleared and
verified exact child environment (one extra profile opt-in), medium integrity
and expected SID, no host environment/credentials/private data. Target account
and payload cleanup are exact; on fault retain failed synthetic scratch for
fresh VM teardown, never recursive deletion of a writable tree.

The separate child imports only trusted staged sibling modules via exact
source path with isolated interpreter, verifies token, binary paths/hashes,
fixed local NTFS scratch, at least 8 GiB free, a tiny write/rename/delete
preflight, and exact native ignored profile discovery. It calls the already
reviewed profile driver with fixed arguments (one 1 GiB synthetic file;
four cancellation arms; no alternate mode). Driver uses the existing
same-volume fixture safeguards, exact marker/nonce, source SHA/inventory,
destination complete/prefix integrity, one file pair per arm, exact owned
fixture cleanup after verification, no forced cache/volume flush. Failed,
preparation-deadline, completed-before-cancel, slow or inconclusive attempts
stop immediately; no retry or fallback benchmark.

A complete gate requires all four explicit Cancelled rows in fixed order,
same source digest and distinct fixture identifiers, actual fast-copy path,
partial byte progress during outstanding exact scoped CopyFile2 attempt,
finite cancellation latency <=3 s and <= observed operation elapsed, correct
requested/removed flags, actual attempted flags and fallback counts, zero
successful API calls, exact integrity and no flush timing. These are evidence
of cancellation correctness and API flag use, not physical I/O behavior. The
child and independent trusted parent validate exact keys, types, enums,
bounded counters, matching manifests, recomputed summary and proof. Sensitive
or arbitrary fields, unknown keys, unverified/partial rows, malformed JSON,
nonfinite or boolean numeric values are refused. Failure diagnostics consist
only of stage/reason and verified-prefix counts, no raw errors or paths.
The public job summary contains only the independently allowlisted report,
which excludes normal elapsed time, CPU/memory, fixture IDs and raw logs.
Cancellation latency itself is retained solely for the correctness gate.
No raw log files or artifacts, no executable upload. Standard-account
supervisor streams are kept private in scratch; no raw error output is
published by the workflow.

Portable tests create fabricated reports and tiny isolated evidence files
only. Native success, actual cancellation, flag refusal, latency, and
integrity are not established by these local tests. This patch is local for
review; no hosted run or publication has occurred for it.
