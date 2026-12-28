# Callback and native return proof follow-up (local source only)

The exact two-phase native cancellation run
[52309000717](https://github.com/Priest0802/Arke-Priest/actions/runs/52309000717)
stopped with FAIL_HARNESS / harness / CANCEL_CALLBACK_UNVERIFIED,
zero verified arms, candidate/existing first unverified. The successful
preflights and parsed native result established a reported qualifying-progress
sample and aggregate Cancelled, but exact callback/return/flag/integrity
acceptance failed. The V1 reason collapses zero, duplicate, unmatched,
missing/malformed callback data and even successful native return followed
by the global cancellation bit. All six cases were reproduced using only
fabricated tiny protocol rows; no specific real failure mechanism is
established. Do not infer native callback count, an engine defect, or
performance.

The production fast_copy CopyFile2 call passes the exact Chunks pointer
to pvCallbackContext, registers on_chunk for the large file, and sets
pfCancel null. on_chunk checks the existing cancel bit and returns CANCEL.
The scope hook already used the same context value and exact attempt
serial; there is no evidence of a pointer-conversion defect. The tracked
operation can return aggregate Cancelled from its global bit after a
successful/other-error API return, so its outcome is not native HRESULT
proof.

Microsoft documents PROGRESS_CANCEL as producing ERROR_REQUEST_ABORTED
converted to HRESULT and deleting partial fragments, STOP with the same
HRESULT but retaining partial data, and a separate pfCancel mechanism
(not used here). The context is copied from the caller-supplied value.
The docs list multiple callback message types and do not promise exactly
one callback after CANCEL. Treat any repeat as unverified rather than
relax the existing strict criterion.

Primary references:
- https://learn.microsoft.com/en-us/windows/win32/api/winbase/nc-winbase-pcopyfile2_progress_routine
- https://learn.microsoft.com/en-us/windows/win32/api/winbase/ne-winbase-copyfile2_message_action
- https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-copyfile2_extended_parameters
- https://learn.microsoft.com/en-us/windows/win32/api/winbase/ne-winbase-copyfile2_message_type

## Independent proof proposal

Only cfg(test) profiling instrumentation and pure Python consumer/schema
tests change. Actual production CopyFile2 arguments, callback behavior,
cancel signal, copy flags, timing, I/O, existing 15s +15s (absolute 30s)
profile observation gate, ordinary smoke 750ms and all bounded fixture/
timeout/account/cleanup rules are unchanged.

New exact native test name:
`windows::fast_copy::buffer_profile::actual_on_chunk_context_and_native_return_class_are_exact`.
It calls the real FFI on_chunk with valid fabricated in-memory
COPYFILE2_MESSAGE / ChunkFinished and PollContinue structures and actual
local Chunks context. No CopyFile2 API call, file, path lookup, callback sleep,
or native I/O. The pinned windows 0.62.2 binding definitions and typed
ERROR_REQUEST_ABORTED constant were independently verified from its
Cargo.lock checksum-matched source archive. Use exact typed fabricated
HRESULT values only, not Windows Error construction, for pure classifier
assertions. Tests cover progress callback data, exact CANCEL return,
matching context/serial, unrelated context, previously returned attempt,
new fallback serial, unclaimed and duplicate callbacks, and late successful
or other-error fabricated return. Serialize the two fake scope tests when
ordinary test suites run concurrently. This test is **not yet compiled or
executed on Windows**. It independently checks FFI pointer plumbing, not
actual Windows CopyFile2 runtime semantics.

The exact existing native return hook now records only fixed categorical
counts (success via existing counts, request aborted, other error, and
claimed exact attempt counterparts). No raw HRESULT, pointer, path,
account, message or timing added. Split unmatched count into no active
attempt, context mismatch, no claim and mismatched serial; sum must equal
existing unmatched count. Exact reported cancellation must retain all
existing flag/fallback, zero successful API, partial progress, actual
Cancelled, <=3s latency and source/destination integrity checks, AND one
matched callback, zero unmatched, one claimed native REQUEST_ABORTED and
overall one aborted return; any prior fallback return must be an other
error. Copy profiles have zero claimed returns and callbacks. No broadened
success path.

The versioned V2 diagnostic independently validates and publishes **only
fixed native_return_evidence and callback_evidence enums** alongside the
existing exact status, reason and verified prefix; they describe the first
unverified arm (or all four after full success), missing is unknown, not
zero. Even a late successful return with missing callback can report those
two distinct categories without exposing a raw row. Schema/enum/type/
counter consistency and unknown/sensitive fields are fail-closed. No
workflow changed in this source-only proposal. A future independently
reviewed workflow would need the new exact source/common digest and V2
prefix/fallback schema, native compile and explicit pure test discovery
before any separate real experiment.

If FFI proof succeeds but actual CopyFile2 behavior remains unestablished,
prefer a separate, precisely bounded direct Win32 callback-contract lab
test with synthetic disposable standard-account files/typed message and
return evidence, after review; not another blind comparative hosted retry.
No actual native tests, timing, new workflow, publication, device access
or source I/O were performed in preparing this proposal.
