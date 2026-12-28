# Coordinated native cancellation source-only proposal

Parent c8f23c45 (actual V3 run 52350328040). Both locked builds/pure gates passed,
but first candidate/existing row completed before qualifying cancel, overall
STOPPED/PARENT_DIAGNOSTIC/COMPLETED_BEFORE_CANCEL; zero verified arms. No native
return proof, postverify not reached. Earlier run 52341912117 separately had
four independently validated child arms but failed parent postverify. Tiny
fixture run 52348707020 separately established shared helper accepts nominal
Windows ACL/inventory and rejects extra work entry. None is full release proof.

This proposal adds **separate coordinated native correctness only**; no native
run, no workflow, no standard-account launch, no test timing, no performance
claim, no app/production change. Original free-running V3 predicates and old
child/parent consumers are unchanged. Ordinary/test profiles have no active
rendezvous, do not lock/wait on this adapter; the test-only inactive atomic
guard is not a new production cost. Do not use coordinated-instrumentation
binaries as a replacement performance baseline. Production CopyFile2 parameters,
callback action, normal progress, cancellation signal and fallback untouched.

New ignored test `measure_coordinated_cancel` needs all exact disposable/profile/
coordinated opt-ins, non-elevated token, same fixed local NTFS and exact one
generated dense 1024MiB file, existing/buffered only. Actual callback hook is
cfg(test) and used only by explicit scoped coordinator. Exact first token
generation/serial/context + actual progress identity, zero initial bytes,
actual prior positive CHUNK_FINISHED normal progress update, real subsequent
callback entry with same context, no preexisting cancellation or pause.
No fake callback, signal or native return in actual coordinated test.
Independent requester waits for event (not 10ms polling); single predicate
mutex/Condvar releases STATE atomically. Real request_cancel outside STATE
and pause lock, strict timestamp at claim/request/ack/release and first
actual matched CANCEL response before hold cutoff (not merely scheduled release). Callback
resumes unchanged normal flag check. Strict finite hold <=250ms budget
(deadline equality rejects, scheduler itself not controllable), existing
15s preparation +15s progress and 30s absolute, no backdating. Actual
elapsed event-to-completion <=3s includes hold; no throughput. If no partial
or second callback, timeout, stale/duplicate/missing identity, late request/
ack/release, native success or error rather than typed abort, fail/inconclusive.
Sticky invalid gate cannot be reset by late request/return. Existing scope
counters must independently prove one matched actual attempt, 1..2 actual
CANCEL responses, exact requested/effective buffering flags, no fallback,
success, other return, invalid/unmatched or overflow. This fixture's observed
1..2 bound is not a universal Win32 guarantee.

Separate private ARKE_COORDINATED_CANCEL_V1 exact result; no ordinary metrics,
raw error text, account/path/sid, CPU or throughput. Strict parser and validators
reuse previous V3 policy/typed native count rules; exact phase and rendezvous
nanosecond order and bounded hold/latency independently derived. New internal
run_trial(coordinated=True) requires explicit opt-ins and exact standard
disposable Windows-local session guard; only selected coordinator test name.
Reuse actual existing fixture source checksum, exact target lstat absence,
residual inventory and guarded cleanup; non-pass retains fixture. Exact
four-arm child and envelope validator requires matching source manifest,
distinct fixtures, expected standard identity proof and pinned candidate/
baseline manifest, no partial or ordinary V3 pass. Sanitized return is marked
child-only, *not parent gate completion*. A future dedicated standard-account
supervisor must independently verify token/env, sealed payload/hash, private
job and timeout, then use exact same shared strict parent postverify + cleanup
COMPLETE; current actual/ordinary V3 workflows/parent scripts are not changed
and cannot accept coordinated protocol. No runnable hosted path added here.

Pure tests: state decision tests (no OS); explicitly ignored threaded
fabricated adapter event/ack/timeout tests (no actual CopyFile2 or file IO,
not a runtime native result); portable Python exact protocol, time, policy,
old-mode rejection, envelope and tiny fixture mocks using real source hash/
absence/cleanup and retaining unsafe fixtures. Native Windows compilation and
actual isolated contract remain unverified pending independent source review.
The controlled hold changes scheduling; it can establish correctness when a
real partial/second native callback exists, not free-running user response
latency, frequency or throughput. Separate uninstrumented UI/VM acceptance
still required. No retries, host actions or publication authorized.
