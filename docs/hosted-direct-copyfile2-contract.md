# Direct Win32 callback contract — dedicated hosted supervisor proposal

Not a full-engine cancellation retry or a performance benchmark. Exact
reviewed V2 direct source (93bce325, tree 90e0e909) is byte-identical. The
new dedicated branch would be
`athena/direct-copyfile2-contract-ci`. A single creation-only initial
push attempt on a public fork's standard GitHub-hosted Windows x64 runner,
10-minute job and 5-minute final step ceiling, read-only repository
permissions, no artifact or executable upload. No manual dispatch or
rerun. No user devices, charge, deployment, security-policy or product
change. Actual native execution requires separate review and authorization.

## Boundary

The workflow refuses unsupported runner before checkout and checks exact
remote parent 4ef9369, full reviewed V2 patch digest, exact changed paths,
all pinned script hashes, 93 portable tests, selector 8, pure supervisor
policy 17, managed helper 3. The managed helper tests exercise only ABI
layout and bounded in-memory reader, not native Windows functions.
Python is selected with the previously verified exact tool-cache path
Python/3.12.10/x64/python.exe, unique application path, version and x64
checks. Its observed SHA256 is captured at preflight and rechecked before
launch and postverify; no arbitrary fallback or downloads. This is exact
runtime identity consistency, not a separately supplied official binary
digest. Only the final scoped step turns on the direct experiment opt-in;
ordinary benchmark and profile/cancellation opt-ins remain NO.

Normal credential launch uses a unique, two-hour-expiring standard local
account on the ephemeral default administrator runner. No password
output, argument, environment variable, saved credential or broad grant.
Account placed only in the built-in Users group (not Administrators);
child independently verifies exact SID, medium (and only medium) integrity,
no Administrators SID/elevation, exact clean environment, work path, local
NTFS and space. Stage root, work and payload have protected explicit ACL
with only SYSTEM, Administrators, actual parent SID and exact synthetic
SID. Synthetic SID has Modify only to work, ReadAndExecute to stage and
payload, no ownership of protected payload. Verify exact allow rules,
owners, inheritance and rights on paths/files; source SHA pinned and
staged hashes verified before and after. Every ancestor must be plain,
ordinary fixed local path without reparse. No broad deletion or access
to other account data.

## Hard native process-tree deadline

The trusted Python gate blocks reading a fixed stdin token before any
fixture, worker or native API runs. Parent creates an unnamed,
non-inheritable private Windows Job Object, sets and reads back solely
KILL_ON_JOB_CLOSE (no breakaway flags), assigns exact standard account
process handle, independently verifies specific job membership and one
active process, then sends the token. Child verifies it is in a job.
Failure to assign (including host job nesting constraints) fails closed
before the gate opens. Every descendant inherits the job under normal
non-breakaway semantics. Parent stopwatch from before launch enforces
remaining 180-second wall deadline. On timeout terminate only this
private job and close its handle in every path; if parent dies, closing
the last job handle kills associated processes. A pre-assignment blocked
process can be killed via its exact owned process handle. No PID-based
global kill, taskkill wildcard, process enumeration, or privilege change.
Verify job active count zero before accepting report. Native arms each
also have independent <=60s worker timeout and same aggregate 180s
local ceiling. Any missing/invalid report or remaining active process
fails closed; never release job gate again or retry.

Microsoft primary references:
- https://learn.microsoft.com/windows/win32/procthread/job-objects
- https://learn.microsoft.com/windows/win32/api/jobapi2/nf-jobapi2-assignprocesstojobobject
- https://learn.microsoft.com/windows/win32/api/winnt/ns-winnt-jobobject_extended_limit_information
- https://learn.microsoft.com/windows/win32/api/winnt/ns-winnt-jobobject_basic_limit_information
- https://learn.microsoft.com/windows/win32/api/jobapi2/nf-jobapi2-terminatejobobject

## Reporting and cleanup

No direct child stdout/stderr, private paths, SID, environment values,
raw error text, timings, raw HRESULT or binary artifacts in public output.
Strict bounded output capture and independent trusted Python parser
validate exact one-line schema, field types, version, fixed categories,
arm ordering/counts, proof booleans and derived state, then reconcile
actual child exit 0/1/2. A missing/malformed/extra line is rejected.
A valid report is emitted only after exact postverification of payload
and no active job process. Parent failure emits fixed stage only.
Completed safe difference/inconclusive is exit2, not green. A stop is
exit1. Exit0 requires both arms strict matching cancellation contract.
No product-cancellation inference from this result alone.

Child only cleans its exact owned marker root after both arms safely
returned and final source/destination/ownership verification. No cleanup
on timeout, malformed worker, unsafe observation, integrity or ownership
failure; disposable runner teardown retains then removes ephemeral data.
Parent doesn't recursively delete scratch or profile. Only after a safe
validated COMPLETE, exact account SID/name rechecked and work directory
empty, remove that synthetic account. All other paths retained until
runner teardown, including failures; account expires automatically.
Private job closed regardless. No native execution, account creation,
remote publish or workflow run performed in source preparation.
