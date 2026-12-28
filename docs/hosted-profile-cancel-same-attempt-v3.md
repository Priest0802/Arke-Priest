# V3 same-attempt callback proof (test-only source)

The isolated direct Windows experiment 52328479232 had a validated
nonadmin medium-integrity standard identity and exact clean environment.
Both 64 MiB arms returned REQUEST_ABORTED, source SHA valid, target
absent, one real partial event and **two matching CANCEL responses**:
buffered 6 total callbacks, unbuffered 11, zero unmatched/invalid or
overflow. Exit2 CONTRACT_DIFFERENCE under the then-exact-one rule, not
green. Earlier full-engine cancellation 52309000717 stopped at
CANCEL_CALLBACK_UNVERIFIED; actual prior counts/HRESULT were not
established. Do not claim the earlier failure's cause, successful Arke
cancellation, or any speed result from the direct observation.

All Rust changes are cfg(test); actual CopyFile2 parameters, flags,
callback return path, cancel signal, I/O, fallback behavior, timers and
production code are unchanged. Each exact instrumented begin returns
opaque generation/serial/context token across that native call. Scope
generations and attempt serials are checked non-reusable; no serial or
pointer emitted. Scoped missing/wrong/stale tokens, wrong paths with
supplied token, overlapping begin and duplicate return invalidate the
arm. An unrelated None token on unrelated paths is ignored. The native
callback relies on documented synchronous callback-before-return and
exact active context/single qualified claim; the callback receives a
Chunks pointer only. It cannot distinguish a hypothetical old callback
violating that API contract during a newly claimed attempt if pointer is
reused; no parameter change or false guarantee. Reused pointer cannot
legitimize a stale return token or a second eligible cancellation
attempt. Count distinct matched attempts separately from each response
on one live claim; carry exact per-attempt response count through its
actual typed return. Combined matched+unmatched observation is capped
at 1024 with explicit overflow. The dense fixture accepts documented
message types 1..6 only; sparse 7/8 on newer Windows are valid Windows
types unsupported for this dense fixture, not intrinsically invalid;
NONE/MAX/unknown reject. This hook reads no added union fields and does
not change existing callback answer.

Strict cancellation acceptance: one checked begun/returned API attempt,
one qualified claim, one distinct matched attempt, one or two valid
responses, exact matching carried response count, zero unmatched,
unsupported, invalid, lifecycle or overflow, zero successful/other
errors/fallback and one actual typed REQUEST_ABORTED on that claim.
Zero, >2, malformed or inconsistent evidence fails closed; 1..2 is a
diagnostic observation bound, not a universal Windows guarantee. Same
15s prepare+15s progress/30s absolute gate, actual request timestamp,
positive in-flight partial bytes and <=3s conservative latency. Ordinary
smoke 750ms, copy-policy fallback, general multi-file cancellation and
production untouched. Target absence is strict for the exact single-file
profile only: lstat plain dest container/expected parent/leaf, only
FileNotFoundError is absence, no other inventory or residual target,
source exact SHA retained. Recheck lstat absence, exact marker, owned
source SHA and empty destination inventory immediately before any cleanup;
unsafe retains fixture.

The portable profile count schema requires the exact new field set.
Ordinary result framing remains unchanged. Hosted child/public
diagnostic version3 uses fixed separate native return and response
categories MATCHED_SINGLE, MATCHED_DOUBLE, RESPONSE_LIMIT_EXCEEDED,
OVERFLOW, LIFECYCLE_INVALID and fixed unmatched buckets, not raw data.
Complete four-arm diagnostic ALL_ARMS_MATCHED_SINGLE_OR_DOUBLE is an
aggregate verified status, never a fabricated per-arm count. Old V1/V2
diagnostics reject. Future separately reviewed cancellation workflow
must update V3 prefix/fallback and exact source/common hashes; no old
workflow modified or run here. The exact common source patch is to be
applied to both baseline/candidate before native compile-only proof.
No native test or real transfer in preparing source.
