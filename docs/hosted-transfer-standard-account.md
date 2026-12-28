# Standard-account hosted diagnostic proposal (not a performance release gate)

Hosted smoke [run 52155714423](https://github.com/Priest0802/Arke-Priest/actions/runs/52155714423)
compiled the exact candidate/upstream release platform tests and discovered the
ignored benchmark, but correctly skipped timing because the default runner had
an elevated token. This isolated proposal preserves the reviewed five-file
harness (patch SHA-256 c87cd0decd756e2e59cfdc5bdd20ea623cf8b7c3edf5de8a7e5fee1d87128f22),
candidate 2de1f609ef5d36c3f3476fec4f1af8c7a0a2aa29, original upstream
cbfdc017cd677908ac17f17ef2affb103f664a15, Rust 1.100.0 and locked release builds.

## Narrow follow-up after actual hosted failure

Run [52196196035](https://github.com/Priest0802/Arke-Priest/actions/runs/52196196035)
passed 20 portable tests and compiled both exact native release harnesses.
It then stopped before entering the account helper: multiple Application
results from Get-Command python yielded an array rather than a scalar path.
No account or benchmark was launched; no timings exist. The failed branch is
immutable. This local follow-up is a separate initial-creation-only branch
`athena/transfer-standard-smoke-python-path`, solely parented to that failed
remote commit 0cc9dbf2f66a817813eb454abf61552552cb8ac7. It pins the exact
documented cached x64 Python 3.12.10 version from
[the actual hosted image](https://github.com/actions/runner-images/blob/win25-vs2026/20261213.340/images/windows/Windows2025-VS2026-Readme.md).
Require exactly one case-insensitive Application candidate matching the ordinary,
plain path RUNNER_TOOL_CACHE/Python/3.12.10/x64/python.exe. Reject missing,
duplicate, reparse, wrong-version/architecture or alternate paths; no download,
search fallback, PATH reordering, or installing anything. Run eight pure selector
cases and existing 20 portable tests before native compilation; recheck the same
scalar exact path and executable SHA-256 after compilation and again before launching the isolated helper. All prior environment,
account, output, timeout, and single-attempt protections remain unchanged.

## Bounded diagnostic follow-up after pinned-Python run

Run [52198662743](https://github.com/Priest0802/Arke-Priest/actions/runs/52198662743)
passed exact Python selection, all 28 portable cases, both locked release
builds/discovery, and the standard child exact environment/token checks. It
then stopped with FAIL_HARNESS, a deliberately broad code that can cover a
staged binary/path failure, harness spawn/nonzero exit, fixture generation,
native process, engine, integrity, or cleanup. The raw synthetic log was never
published; no specific cause, successful transfer count or timing is established.
The ~30-second interval alone does not identify any of these branches.

This local-only diagnostic proposal has the prior exact remote commit
e6512d05e7b5c9f42a4f77f07997d0b99b6016e2 as sole parent, new creation-only
first-attempt branch athena/transfer-standard-smoke-diagnostic. The concrete
source-level protocol issue is separate from hypothetical COM/ACL/volume errors:
[Rust 1.100.0 PrettyFormatter::write_test_name/write_test_start](https://github.com/rust-lang/rust/blob/1.100.0/library/test/src/formatters/pretty.rs)
writes the exact serial test header without a newline. The benchmark invokes
the named ignored test with --nocapture --test-threads=1; its println can
therefore follow the exact header on the same line. The old Python parser
requires the marker at column one, incorrectly rejecting such a result as
missing, even on native exit 0. The private log from the failed run was not
retained, so this is concrete source evidence of a defect, not proof of that
run's root cause.

The separate framing-only diff modifies only tools/transfer_benchmark.py and
tools/test_transfer_benchmark.py. Accept bare output or the exact pinned named
libtest header followed by the existing marker; refuse arbitrary/other test
prefixes, duplicate records/fields, malformed/nonfinite JSON. No timing or
copy logic changes, same exact test binary invocation. The revised common
harness patch SHA-256 is
5075d63530f30bd2e36135f0f95e79ed588f294976b28ec04a0bbd8795411b70
(old c87cd0decd756e2e59cfdc5bdd20ea623cf8b7c3edf5de8a7e5fee1d87128f22).
The Rust engine/test files, workload/order/cache choice, fixture/hash checks,
copy timers and native API proxy are unchanged. Apply the identical revised
patch to candidate and exact upstream; both paths use the same result parser.

Actual local reproduction, using checksum-verified official Rust 1.100.0
(commit 0ef1bc386) on disposable Linux cloud scratch, a print-only test with
the identical ignored test module/name and no actual file operation:
```rust
#[cfg(test)]
mod windows { pub mod fileops { pub mod transfer_bench {
    #[test]
    #[ignore]
    fn measure_disposable_transfer() {
        println!("{}", r#"ARKE_TRANSFER_BENCH_V1 {"schema":1,"outcome":"done","elapsed_seconds":1.0}"#);
    }
}}}
```
Compile with rustc +1.100.0 --test probe.rs and invoke:
```text
probe --exact windows::fileops::transfer_bench::measure_disposable_transfer --ignored --nocapture --test-threads=1
```
Observed output (synthetic data, not transfer timing):
```text
test windows::fileops::transfer_bench::measure_disposable_transfer ... ARKE_TRANSFER_BENCH_V1 {"schema":1,"outcome":"done","elapsed_seconds":1.0}
ok
```
Native process exit 0 and 1 test passed; the old bare-only selection found 0
result lines, while the corrected parser accepted the exact synthetic object.
This reproduces the protocol defect with the pinned formatter, not the
unpreserved hosted transfer failure.

After actual token/environment checks, preflight under that same standard
account verifies both protected staged binary SHA-256 values and ordinary
paths; the exact TEMP root is fixed/local and matches unique work; disk reserve
is still adequate; one tiny own marker is written, read, renamed and cleaned.
Run only --list --ignored --exact for each staged executable (20-second limit)
and require the exact test discovery line. It checks loader/path/access but
does not execute the transfer test, create benchmark trials, invoke COM or
establish performance. Preflight occurs outside the timed engine and may warm
the executable/metadata cache; this is still as-generated diagnostic smoke,
never cold-cache evidence. The existing 20-minute outer timeout is unchanged.

Only if every preflight passes, launch the exact unchanged supervisor once.
After return or failure, inspect at most bounded private JSONL/summary and
one failed trial log from the single new synthetic session inside owned work;
validate exact matched schedule prefix and count recorded, checksum-verified,
failed and timed-out rows by candidate/baseline/native. Distinguish fixed
reason codes for root/reserve/fixture I/O, binary/hash, discovery/timeout,
supervisor launch/exit/timeout, native test nonzero exit, missing/invalid
native metrics, engine error versus destination layout, inventory/SHA mismatch,
and cleanup. Numeric process exit code and fixed native outcome are allowed;
no raw log/error content, paths, fixture IDs, time samples or arbitrary text
on failure. If the private diagnostic is unavailable/malformed, fail closed
with a fixed diagnostic-source-invalid code and do not invent a cause.
Parent independently validates the bounded diagnostic schema and all counters
before publishing. Trusted parent records filesystem family (NTFS/ReFS/other)
without publishing any path; GitHub announced its D: transition to ReFS, but
it was not verified for the prior failed run.

The previous native executables existed only on the destroyed hosted VM;
reusing them would require a forbidden binary upload. A new separately
approved run must compile each exact release harness once, then do both
standard-account discoveries and the gated unchanged smoke in that same job.
Do not run preflight-only and then rebuild for timing, or retry failure.
This proposal is one additional bounded diagnostic attempt for review, not
authorization for repeated blind retries.

## Supported approach and boundary

GitHub documents that hosted Windows jobs normally run as administrators with
UAC disabled, each normal job is a fresh VM, and standard hosted runners in
public repositories have free compute. This uses only that same public fork
and standard runner, not a larger, paid, or self-hosted runner.

Only the initial branch-creation push to the reviewed branch in the exact
public fork, all-zero previous ref and run attempt 1, can execute the job.
No workflow_dispatch; ordinary updates, reruns or noncreation pushes skip
the job. An owner deliberately deleting/recreating a branch is distinct.

- [GitHub hosted runner reference](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
- [GitHub Actions billing](https://docs.github.com/en/actions/concepts/billing-and-usage)
- [Microsoft New-LocalUser](https://learn.microsoft.com/powershell/module/microsoft.powershell.localaccounts/new-localuser)
- [Microsoft ProcessStartInfo](https://learn.microsoft.com/dotnet/api/system.diagnostics.processstartinfo)
- [Microsoft ProcessStartInfo.Password](https://learn.microsoft.com/dotnet/api/system.diagnostics.processstartinfo.password)
- [Microsoft CreateProcessWithLogonW explicit environment](https://learn.microsoft.com/windows/win32/api/winbase/nf-winbase-createprocesswithlogonw)
- [Microsoft mandatory integrity control](https://learn.microsoft.com/windows/win32/secauthz/mandatory-integrity-control)

Windows Sandbox previously proved normal alternate-credential standard-account
launch. This revised explicit-environment .NET route and hosted account/logon,
tool ACL and noninteractive session remain runtime-unverified. A random,
uniquely named standard local user expires after two hours. The user joins
only the built-in Users group, and Administrators membership must be absent.
No UAC, policy, privileges, logon rights, Defender, execution policy, global
ACL, cache, authentication service or runner configuration changes. The
cryptographically random password is stored only in parent process memory
and the .NET SecureString Password property, never arguments, files, workflow
secrets, environment, or logs.

Do not use Start-Process -UseNewEnvironment: depending on PowerShell runtime
it reconstructs Machine and current User registry environment, not necessarily
clean alternate-account settings. Instead use documented .NET ProcessStartInfo
with UseShellExecute=false, normal local UserName, Domain, SecureString
Password, LoadUserProfile=true and the absolute existing Python executable.
Clear its Environment dictionary and construct a verified, nonempty explicit
block from only fixed validated Windows system paths, scratch TEMP/TMP plus HOMEDRIVE/HOMEPATH derived from the same exact ordinary
local work directory (the documented Windows API otherwise supplies these),
synthetic account/domain, benchmark/dev opt-in and an optional validated
nonsecret runner cleanup tracking identifier. No host-profile or job
authentication variable is copied, enumerated, or logged. The child runs
direct Python -I -S -B and independently checks every exact environment name
and value against the same reconstructed allowlist before any benchmark.
Unexpected, missing or altered names/values cause refusal without printing
them. LoadUserProfile loads only the new local user's normal Windows registry
profile, not the runner's profile. Any unexpected Windows-injected variables
also fail closed. Check the documented 1024-character credential-process
command-line bound before launch; no additional environment exceptions. Record exact Python, PowerShell and .NET versions plus
interpreter executable SHA-256. The existing Python harness independently
rejects elevation.

Protected ACL inheritance on the unique local fixed-volume scratch root
allows system, Administrators, the parent identity, and read/execute to the
synthetic account. Only separate work/out directories grant that account
Modify. Copy exactly two inspected test executables, the unchanged reviewed
benchmark and direct child helper into protected scratch, checking hashes.
Python must already be in the machine-wide hosted tool cache; do not widen
tool or account access to make it work.

Child verifies expected account SID, exact medium mandatory level
(S-1-16-8192), no Administrators SID and non-elevated token. It uses only
the isolated work directory as TEMP/TMP. Same nine matched synthetic copy
trials: one per large/small/mixed workload and candidate/upstream/native,
as-generated cache, rotated order, no cancellation. Exact checksums and
inventory validation; 180s per-child, 15-minute suite, 18-minute child
supervisor, 20-minute parent, and 90-minute job bound. At least 8 GiB free
before preparation. Any logon, token, environment, ACL, tool, output or
checksum failure stops; never relax security or retry as administrator.

Parent drains child stdout/stderr to null. Raw harness output stays only in
private scratch. Child validates every report key, known enums, bounded
numeric and digest values, exact 9 pairs, fixture manifests and binary hashes,
and recomputes the aggregate with the exact harness. Parent independently
invokes only the pure validator from trusted source, not the benchmark, and
publishes bounded allowlisted JSON, stripping fixture identifiers and
child-supplied free-form platform content. Fixed failure codes only; no raw
child output, executables, credentials or fixture data are uploaded. Harness
cleans its verified synthetic trials; parent removes exact copied plain
payload files after completion, exact synthetic local account, and in-memory
password. Timeout terminates only the known child tree; failed fixtures,
profile and logs remain for the ephemeral VM's destruction, not recursive
administrative deletion. No user PC is modified.

## Interpretation

One matched hosted repetition is a diagnostic, not a performance claim.
IFileOperation is a Windows Shell API proxy, not interactive Explorer. Runner
OS, storage, hypervisor, cache, account/session and security software differ
from a desktop; one observation cannot establish either median or tail
superiority. The genuine release gate remains a separately reviewed,
non-elevated disposable interactive Windows VM with matched 20-repeat
measurements, checksum checks, cancellation and actual Explorer UI versus
candidate UI comparison. The 25% elapsed-time reduction ambition for small
and mixed files is not an achieved result.
