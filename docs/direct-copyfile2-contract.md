# Independent direct CopyFile2 contract test (not a product or speed test)

Source-only proposal following successful callback-proof compile gate
52316579827, actual parent 4ef9369274a32f2fceeb7f08f8be82a9ee4d6f74.
No changes to Arke Rust code, copy policy, existing benchmarks, prior
workflows, or main. No native experiment has been run.

## Why separate

The validated fabricated FFI proof confirms exact context/claim/HRESULT
classification on Windows in a pure test. The previous full-engine
cancellation attempt stopped at CANCEL_CALLBACK_UNVERIFIED; no actual
native HRESULT, callback count, flags or cancellation integrity were
established. This experiment calls the documented native API directly,
without the Arke transfer pipeline, global cancel bit, queue, tracked work,
fallback, or speed harness. It may differentiate direct API behavior from
a harness observation problem but cannot identify the earlier failure
by itself.

The small Python 3.12.10 x64 ctypes executable is staged as source within
the same established standard-account, clean-environment boundary. It
uses system32-only kernel32 CopyFile2; typed c_int32 HRESULT, exact x64
COPYFILE2_EXTENDED_PARAMETERS, and reads only the documented message
header and selected ChunkFinished view. The layout and constants were
checked against checksum-verified pinned windows 0.62.2 binding source:
message header 8 B, ChunkFinished 72 B, TotalBytesTransferred absolute
offset 72, extended parameters 32 B with context offset 24, fail-if-exists
1, no-buffering 4096, callback ChunkFinished 2, CONTINUE 0, CANCEL 1,
ERROR_REQUEST_ABORTED 1235. Portable mocked-pointer adapter exercises
both exact flag sets and actual ctypes callback adapter; it is not an
actual Win32 API test. No additional native build or downloaded runtime
required beyond the previously approved pinned Python, to be verified by
a separate reviewed supervisor.

## Scope and safeguards

- A separate reviewed supervisor is **mandatory**: exact pinned code and
  Python hash, only public standard no-charge hosted runner or an
  explicitly approved disposable lab; never a user PC. Reuse the already
  proven explicit clean environment and medium integrity local standard
  account, restricted stage ACLs and no host credentials. Add exactly
  ARKE_DIRECT_COPYFILE2_OPT_IN=YES to the existing environment; do not
  inherit profile/smoke opt-ins. Parent must enforce 180 s external
  process-tree ceiling and cleanup policy, with no privilege or security
  changes. No workflow or account supervisor is added here.
- Child independently checks OS, exact Python3.12.10, ABI, strict stage
  name, absolute canonical plain stage/work/payload ancestry, current
  directory, exact allowlisted environment, user SID, medium integrity,
  no Administrators membership or elevated token, fixed local NTFS,
  >=512 MiB free. Stage must be new and created solely for this approved
  experiment, with protected payload and work directory; do not set
  opt-in on a production machine.
- One newly created nonce-named child root, exact nonce marker created
  exclusively, one deterministic 64 MiB source, two fixed destination
  names each initially absent and <=64 MiB. Max allocated logical file
  data 192 MiB. No arbitrary user source/destination arguments. Source
  generated in 1 MiB blocks with SHA-256 and checked before and after
  each actual returned arm; reparse and hardlink rejection. Cleanup
  only after both workers returned, both observations and source integrity
  verified, and COMPLETE (including safe inconclusive/difference). Recheck
  the exact owned inventory, marker/root, source SHA and recorded destination
  presence before removing known plain one-link files; no recursive delete.
  Timeout, malformed/failed worker, unsafe observation, integrity rejection,
  unexpected ownership, link or marker mismatch retains the fixture for
  disposable runner teardown. Never erase evidence while OS I/O may unwind.
- Exactly two direct requests, buffered FAIL_IF_EXISTS and unbuffered
  FAIL_IF_EXISTS|NO_BUFFERING; no compression request on either arm,
  no fallback/retry, pfCancel null. At this small size the latter is
  explicitly requested for the contract experiment; it is not a claim
  that the product normally requests it. One child process per arm
  (up to 60 s each including checks, remaining total 180 s); timed
  fields are never output. Child timeout kills/waits only that child.
  Parent external hard deadline remains required across all work,
  including startup, cleanup and any blocked native process.
- Callback returns CONTINUE until an actual valid matching context
  reports strictly positive partial ChunkFinished bytes (<64 MiB).
  Then returns CANCEL for that event and subsequent valid matching
  callback messages under the same claim; records every response.
  No callback sleep, fabricated progress, global cancellation bit,
  volume cache changes, or alternate cancellation mechanism.
  Unexpected context/invalid messages or bounded event overflow reject
  observation rather than invent proof. Fast completion with no partial
  callback is inconclusive. Native return S_OK, documented aborted
  HRESULT and any other HRESULT classified separately.

## Public results, not benchmark data

Only validated fixed report fields: arm, return category, bounded total,
matching/mismatching/invalid/partial/CANCEL-response counts, overflow,
source integrity and destination absence booleans, derived state and
exact standard-account proof. No raw hashes, paths, IDs, timings, native
HRESULT, machine/account information, error text, raw logs or binaries.
Fixed STOPPED reason on invalid worker protocol, timeout, fixture or
cleanup rejection. Missing/malformed boundary returns fixed rejection.
COMPLETE means both arms recorded, not proof of matching contract.
Exit 0 only if both arms have exactly one CANCEL response, valid actual
partial progress, matching context, no overflow/invalid observations,
native REQUEST_ABORTED, source integrity and absent destination.
Exit 2 when both recorded but any inconclusive/contract difference,
exit 1 when stopped/rejected. A future parent must validate report
schema and reconcile exit code, never rely on process exit alone.

Direct runtime may reveal duplicate matching responses, unexpected
return, wrong context or completed-too-fast conditions distinct from
the previous engine aggregate. Any difference remains evidence, not
a relaxed Arke correctness gate. The official contract documents
CANCEL -> HRESULT_FROM_WIN32(ERROR_REQUEST_ABORTED) and deletion of
partial destination, but does not specify callback cardinality:
- https://learn.microsoft.com/windows/win32/api/winbase/nc-winbase-pcopyfile2_progress_routine
- https://learn.microsoft.com/windows/win32/api/winbase/ne-winbase-copyfile2_message_action
- https://learn.microsoft.com/windows/win32/api/winbase/ns-winbase-copyfile2_extended_parameters
- https://learn.microsoft.com/windows/win32/api/winbase/ne-winbase-copyfile2_message_type

No native API call, timing, workflow, remote push, account creation,
host access or product changes performed in this proposal.

Portable test roster: 26 direct tests, 86 total with existing suite. No intentional skips. The non-Windows refusal is mocked on all platforms; on Windows the reparse-attribute rejection is mocked on a synthetic file rather than requesting symlink privilege or changing security policy. Linux uses a real synthetic symlink.
