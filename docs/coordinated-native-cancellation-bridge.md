# Coordinated cancellation bridge: source-only review

No hosted workflow has been added or triggered. No native executable was
compiled, linked or executed by this proposal. No account, host, private user
data, publication or fee. The only Rust change is the independently approved
one-line Arc correction in the ignored coordinated test, already native Windows
typechecked on Odin (offline locked exit 0; 20 unreachable-pub + 1 deprecated
warning unchanged). Exact corrected native source-only tree
26592a64a4fe940bef67fff4aaaa0168d663187d (full old-workflow-inclusive tree
cefb79eca76baf488ad637330f15da36c760c0a6); source parent dc42efd7b0f3d4626e75e2dcb3fa5532415edd7e.
Candidate lock d3f8dd1f491422087e52ad159a3880fa70a5cb4b38c2adde11e0ece43e9e7253;
baseline lock 37b50326977d6efaf3cf6a95eec6949bf2a6298458ac082b46cb1f1d1c8a3a09.
Exact existing profile and common patch hashes verified. Coordinated patch
7242ca5d038709f79ab23e0148c2e44c5607c106271bbae419d9bd32899b0400 plus separate
full-index Arc-only patch 78dff26675f0157f0c5cdb2e051924ca6b9fe4d00bfd6d1962e5edea485cfbbb
apply cleanly over cbfdc017cd677908ac17f17ef2affb103f664a15 and every common file
matches candidate byte for byte. No new production code or change to timings,
ordinary V3 tests, original/native copy policies or cancellation semantics.

## Concrete prior parent roster defect and evidence limit

Prior run 52341912117 independently validated child4 but parent postverify
failed. Tiny fixture run 52348707020 verified nominal shared helper only.
Later actual 52350328040 first free-running arm completed before cancel, no
verified arms. While reviewing the exact old code, a specific deterministic
mismatch became apparent: shared.discover_standard creates two exclusive
private-discovery-{candidate,baseline}.log files directly under work, and old
V3 child never removes them; shared postverify requires only one session
directory under work. This is a real incompatible roster when logs remain
and explains why these logs *would* fail WORK_ROOT, but the historical parent
substage was not observed; do not retrospectively claim that exact cause.

The new child uses exactly the same isolated discovery helper on the exact
new ignored test name. Only after both discovery operations pass, it requires
the work root to consist of exactly those two plain newly created files,
re-verifies bounded exact listing in both, deletes only those two own files,
then requires empty work before creating the sole unique synthetic session.
Failed discovery/roster/validation retains files and stops. Shared postverify
still rejects an extra discovery file; no relaxed final work roster.

## Exact source bridge

A new hosted_coordinated_cancel_child.py fixed driver calls the existing
coordinated run_trial path exactly four times: candidate/existing,
candidate/buffered, baseline/existing, baseline/buffered. Each is one 1GiB
local NTFS dense synthetic file, same seed/source manifest, distinct fixture
ID, as-generated, no retries. Uses existing exact standard token/environment,
binary path/hash, local NTFS/8GiB preflight, each arm 180s max and suite 15min,
parent private job 20min and job/drain guards. Max live source + destination
fixture about 2GiB, because successful owned fixture is verified then removed;
first failure retains its own fixture and stops, no next arm. Per-arm 3GiB+
reserve is maintained. No arbitrary arguments, native engine choice or copy
workflow; no throughput collection or claim.

The new private gate is the reviewed old job gate with only exact token and
fixed child filename substitutions. The new supervisor retains actual prior
normal alternate-account launch, medium standard token verification in child,
group/ACL/hash/explicit minimal environment, job and cleanup checks. It pins
the exact staged source files and Python, permits only unique creation-trigger
branch on standard public hosted Windows runner, no opt-in except during
isolated child launch. Payload and evidence stay private; no artifacts.

Shared Invoke-V3Postverify now accepts only a closed Legacy/default or
Coordinated mode, not generic caller-provided roster. Legacy count 7/old exact
names unchanged; new exact eight paths (two exe, transfer_benchmark.py,
hosted_coordinated_cancel_child.py, hosted_transfer_child.py,
transfer_buffer_profile.py, hosted_coordinated_cancel_gate.py,
coordinated_cancel_protocol.py). All existing ACL, ownership, hashes,
exact payload/EXE/session/output inventory, size and cleanup gates unchanged.
Existing old supervisor/workflow remain unchanged and their old historical
branch pin is unaffected; they intentionally cannot accept the new helper on
this proposal branch. New supervisor pins updated shared helper bytes. The
old branch selector must not overlap any future new workflow.

Private success is exact coordinated envelope validated independently using
existing strict protocol, not the old V3/performance schema. Nonpass status
and reason codes must match typed stage/prefix, exact fixed prior-order arm
labels only. Child-reported prefix counts on failure are diagnostic, not full
independent arm proof. Native terminal classifications are declarations from
an exact typed native protocol record, not evidence of successful copy. Any
ambiguous or malformed result is rejected; no arbitrary text/path/digest/
clock or resource measurement leaves the parent. Public bridge reconstructs
only exact arm labels, 1 attempt/1..2 responses, booleans and fixed codes.
A child PASS with parent failure, missing/invalid report, wrong stage,
postverify incomplete, or account cleanup incomplete is always STOPPED.
Only validated full child report plus parent succeeded/PARENT_COMPLETE/
postverify COMPLETE is PASSED. Controlled callback hold is not free-running
responsiveness or throughput and cannot substitute for uninstrumented UI/VM
acceptance. No claim of actual coordinated runtime success.

## Separate prospective CI proposal (not implemented)

Only after independent source review: add one creation-only standard public
windows-latest workflow pinned exact branch athena/transfer-buffer-profile-coordinated-actual,
repository, created push before=zero, run_attempt1, no dispatch/rerun,
contents:read, no artifacts, no charge or user devices. Source parent is
exact reviewed bridge commit; exact tree/changed path roster/full patch
hashes, existing immutable prior workflows and source lock IDs required.
Reuse previous verified profile/common/coordinated patches and apply exact
separate full-index Arc patch to original baseline; compare all harness bytes
and exact candidate/baseline lock hashes. No source or dependency change.

Use pinned Rust1.100.0 MSVC (same locked command and features) in two unique
targets. Compile exact arke-platform --lib --no-run only, no release artifact
export. All profile opts NO, except exact new ignored fabricated pure test
discovery/run if separately approved and verified no native I/O, same prior
scope/lifecycle/FFI/7 clock/11 state tests as previous compile workflow. Exact
native ignored coordinated discovery only before account launch; old
measurement test never run. Portable candidate tests 99 and baseline common
28; shared helper 22 (15 legacy +7 new), exact selector/job tests and AST
checks. Require every preflight successful before isolated final step.
Retain all existing exact Python 3.12.10 x64 path/hash and runner tokens.
One final supervisor invocation only, stage outputs drained privately, fixed
visibility gate only, no raw log/artifact upload. A public status must report
the exact parent/child result even on timeout/failure. No success if
postverify or account cleanup fails, no subsequent retry. Review actual CI
source and exact hashes separately before publication. No native experiment
until that review. If linking fails preserve bounded precise diagnostic and
stop (local typecheck did not prove link).
