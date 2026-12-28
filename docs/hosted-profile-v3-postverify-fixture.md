# V3 parent postverify: tiny shared-helper diagnostic, source only

Exact prior actual cancellation run 52341912117, remote 83bcc9bd,
reported overall STOPPED / PARENT_POSTVERIFY while validated child
PASS_PROFILE_CANCEL, four verified arms, typed REQUEST_ABORTED and
ALL_ARMS_MATCHED_SINGLE_OR_DOUBLE. Exact per-arm response counts and
failing parent subcondition unavailable; no full parent gate success.
The retrospective is source-only, no claim of a definite runtime cause.

This proposal extracts the same strict parent postverify logic into
`tools/hosted_profile_cancel_v3_postverify.ps1`, used by the existing
real V3 supervisor and new tiny positive/negative fixture supervisor.
No weakening of existing V3 cancellation engine or report consumers,
ACL/owner rules, exact filenames, hash, inventory, size or failure
retention. No actual CopyFile2 run, Rust build, executable launch,
timing/benchmark or real production/user data.

The shared helper checks the original parent-only evidence ACL; exact
stage/work/out/payload ACL/owners; read-only candidate/baseline file ACL;
exact payload and executable roster, source and staged hashes, pinned
Python hash, exactly one work session and seven fixed metadata/log
files with no trial residual directories, correct size bounds, exactly
three out files. Fixed parent-only postverify marker before each
subcheck: EVIDENCE_ACL, STAGE_ACL, PAYLOAD_ACL, PAYLOAD_INVENTORY,
PAYLOAD_HASH, EXE_INVENTORY, PYTHON_HASH, WORK_ROOT, SESSION_ROSTER,
SESSION_SIZE, OUT_ROSTER, POSTVERIFY_COMPLETE. Existing real parent
also marks JOB_DISPOSE and ACCOUNT_CLEANUP after safe postverify;
marker is best-effort, unknown if unavailable, never a replacement
for strict verification; no raw error/path/ACL records or arbitrary
values. The old actual V3 workflow remains immutable and does not
match the proposed new fixture branch.

## Tiny fixture only

Unique public-fork standard Windows x64 hosted creation-only branch
`athena/transfer-buffer-profile-v3-postverify-fixture`, one attempt,
read-only repo access, no charged runner, artifact, release, PR,
rerun/dispatch, or user PC. Exact source/runner hashes, pinned Python
3.12.10 x64 toolcache and digest, portable Python77/77, selector8/8,
managed job layout/read-bound3/3, shared helper15/15 tiny tests with
mocked Windows identity/ACL/reparse and real small local inventory/hash
checks. No native API call in portable tests. No Rust build.

Only the final stage opts in to POSTVERIFY_FIXTURE. All real native
profile/benchmark/smoke opt-ins stay NO even in child environment.
Normal alternate credential launch, fresh expiring local Users account,
exact name/description bounds, no Administrators, clean explicit env;
child independently checks exact SID, medium-integrity nonadmin
token and environment. Parent-owned protected evidence and dummy
sources, sealed exact stage/payload RX and work/out Modify ACLs;
plain local fixed NTFS paths/ancestors, >=512MiB free. Two dummy
`.exe`-named tiny text data files are never launched; use exact payload
roster names and hashed staged scripts, with the expected gate filename
populated only by the dedicated tiny fixture writer in this separate
stage. Actual V3 gate and native files remain untouched. Private job
helper from proven direct contract, exact startup stdin token+EOF,
verified specific private job assignment and one active process before
release; child checks job membership. 120s external process-tree
wall cap, KILL_ON_JOB_CLOSE/no breakaway, terminate only owned job or
blocked unreleased exact process handle. Final step 5min, job 10min.
No Windows native file-copy calls or Rust build; only account/job/token
containment/identity APIs and tiny synthetic metadata file writes.

The child creates exactly one work session with three tiny metadata
files and four tiny synthetic trial-named logs, no trial directories,
and three fixed out files with explicit FIXTURE_ONLY status/proof (not
actual V3 PASS). Parent verifies exact child exit/standard identity
proof and job drained, then runs the exact shared postverify helper.
All fixture payload/logs are small, no large file data. On positive
success, create one exclusive known tiny extra work entry and invoke
same helper again; it must reject at WORK_ROOT. Retain deliberate
negative stage for disposable teardown. Only if both expected cases
and standard-account proof hold, remove exact synthetic account SID
after confirmed job exit; unsafe failure retains stage/account for
expiry/runner teardown. No recursive removal, no unexpected file
deletion. Fixed parent-only fixture report validates exact schema,
stage enum, parent return, positive and negative booleans and proof,
rejects missing/malformed/partial/extra output, no raw paths, digests,
errors, account IDs, timings or actual cancellation claims. Only full
positive plus expected negative and parent success is green.

If this tiny fixture fails, its fixed substage can precisely narrow
parent ACL/roster/hash behavior without another 1GiB engine run. If it
passes, it establishes the same helper accepts intended synthetic
Windows account isolation and rejects an unexpected root entry, but
does not retroactively prove the previous unrecorded runtime cause
nor equivalent final runtime inventory. Future actual V3 test requires
separate review and can reuse this exact helper/substage marker.
No hosted execution, account creation, source publication or device
action performed in preparing the proposal.
