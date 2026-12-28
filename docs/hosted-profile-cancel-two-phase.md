# Two-phase cancellation correctness proposal (local source only)

The visibility diagnostic [52294987786](https://github.com/Priest0802/Arke-Priest/actions/runs/52294987786)
resolved the observability gap: fixed validated status FAIL_HARNESS,
harness/PREPARATION_ONLY, zero verified arms, candidate/existing first
unverified. Native test returned Cancelled with preparation_deadline, not
qualifying in-flight partial progress. Earlier standard-account and native
compile/discovery gates passed.

The 750ms sampler starts immediately before perform_tracked, after Python
synthetic fixture creation/hash and native fixture/token/NTFS preflight.
Tracked operation admission/planning, folder setup, API start and first
sampled partial chunk occur within its interval. This does not identify
which component took time or prove CopyFile2 hadn't started. It is
inconclusive correctness, not a product cancellation defect.

The **ignored profile sampler only** now proposes two finite phases:
observe an exact scoped attempt before 15 s; then observe strictly partial
bytes beyond that active attempt's starting baseline before another 15 s.
No fallback reset. Absolute 30 s ceiling; late sample at either boundary
loses even if it contains qualifying data. The actual existing
OpProgress::cancelled_at request timestamp must also fall inside the
qualified window, rejecting missing/stale/late timestamp. The same existing
10ms sampler cadence and original real request_cancel call remain; measured
cancellation latency conservatively starts at the qualified sample. Ordinary
smoke still uses its original 750ms work/byte trigger. No added sleep,
throttle, pause, artificial I/O or change to normal product copy.

Scope's exact path, attempt serial, current byte baseline and context
identity are test-only observations. A short single mutex snapshot reads
file bytes, verifies current outstanding attempt and claims its serial
only for qualified cancel. The existing native callback's already-present
cancel-bit branch records the matching attempt/context before its existing
unchanged CANCEL return. No new cancellation request is initiated by the
callback. Late return/unmatched context, stale earlier-attempt bytes,
unclaimed callback, fallback with same context but different serial,
duplicate callback, or zero matched callbacks cannot pass. This matters
because post-return scope bookkeeping alone cannot establish that the
native callback honored the request.

Strict schema adds two exact test-only counters. A cancelled profile must
have one matched callback, zero unmatched, existing exact fast-copy
requested/effective flag/fallback evidence and no successful API calls,
finite partial byte progress, actual Cancelled, reported_progress,
latency <=3s and <= operation elapsed, source SHA/inventory and valid
destination prefix/inventory. Successful copy profiles require zero
callbacks. No gate broadened. Both preparation_deadline and
progress_deadline, too-fast Done, missing/unverified callback or any invalid
evidence remain inconclusive/failed and stop, with fixed diagnostics
distinct from preparation-only. Prefix counts remain exact. No speed claim.

The original 180s native child, 15 minute inner suite, 20 minute outer and
90 minute job caps remain unchanged; same fixed four 1GiB arms, no retries,
same exact standard-account/NTFS/ACL boundaries and cleanup. No new
workflow added or modified in this source-only proposal; future reviewed
workflow must use the new exact common patch digest and verify native
compile and pure gate + fake-path scope tests before any separate
authorized runtime cancellation trial.

Pure injected-clock Rust tests cover time just before/at/after both
deadlines, stale/ended/already-triggered, no phase reset, and actual
request timestamp before/at/after limit. Fake-path scope test covers
unrelated begin, zero/full/stale bytes, exact callback, unrelated/late/
duplicate/unclaimed callback and fallback serial; native execution of
that existing test name has not been done on this version. Portable
Python tests cover missing/malformed/zero/duplicate/unmatched callback
counters, both deadline triggers and exact report/no-leak validation.
The pure platform-independent Rust decision module can be compiled and
executed using pinned Rust 1.100.0 on Linux without importing Windows APIs,
no native file operation. All actual Windows build/cancellation and
real timing remain unverified for this proposal.
