// Copyright (C) 2026 Koimsurai
// SPDX-License-Identifier: AGPL-3.0-only
// Additional terms under section 7 of the license: see NOTICE.

// Compiled only in tests. A process-local, exact synthetic-file policy probe.
// No production setting, no changes to a different operation's flags.
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};

use parking_lot::Mutex;
use serde::Serialize;
use windows::Win32::Storage::FileSystem::{COPY_FILE_NO_BUFFERING, COPYFILE_FLAGS};

static ACTIVE: AtomicBool = AtomicBool::new(false);
static STATE: Mutex<Option<State>> = Mutex::new(None);
// Serialize pure synthetic scope tests when ordinary test suites run them.
static FAKE_SCOPE_TESTS: Mutex<()> = Mutex::new(());

#[derive(Debug, Default, Clone, Copy, Serialize)]
pub(crate) struct Counts {
    pub(crate) default_requested_unbuffered: u32,
    pub(crate) policy_removed_unbuffered: u32,
    pub(crate) calls_with_unbuffered: u32,
    pub(crate) calls_without_unbuffered: u32,
    pub(crate) successes_with_unbuffered: u32,
    pub(crate) successes_without_unbuffered: u32,
    pub(crate) fallback_attempts: u32,
    pub(crate) matched_cancel_callbacks: u32,
    pub(crate) unmatched_cancel_callbacks: u32,
    pub(crate) unmatched_no_active_attempt: u32,
    pub(crate) unmatched_context: u32,
    pub(crate) unmatched_no_claim: u32,
    pub(crate) unmatched_attempt_serial: u32,
    pub(crate) request_aborted_returns: u32,
    pub(crate) other_error_returns: u32,
    pub(crate) claimed_success_returns: u32,
    pub(crate) claimed_request_aborted_returns: u32,
    pub(crate) claimed_other_error_returns: u32,
}

/// Test-only class of the actual CopyFile2 HRESULT, never raw error text.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum NativeReturn {
    Success,
    RequestAborted,
    OtherError,
}

impl NativeReturn {
    pub(super) fn classify(result: &windows::core::Result<()>) -> Self {
        Self::classify_hresult(result.as_ref().err().map(|error| error.code()))
    }

    fn classify_hresult(error: Option<windows::core::HRESULT>) -> Self {
        use windows::Win32::Foundation::ERROR_REQUEST_ABORTED;
        match error {
            None => Self::Success,
            Some(code) if code == ERROR_REQUEST_ABORTED.to_hresult() => Self::RequestAborted,
            Some(_) => Self::OtherError,
        }
    }
}

#[derive(Clone, Copy)]
struct Attempt {
    serial: u32,
    context: usize,
    start_bytes: u64,
}

struct State {
    source: PathBuf,
    target: PathBuf,
    buffered: bool,
    counts: Counts,
    in_flight: Option<Attempt>,
    next_attempt: u32,
    qualified_cancel_attempt: Option<u32>,
}

pub(crate) struct Scope;

impl Scope {
    /// Caller independently established an exact disposable NTFS fixture, one
    /// known plain source file and absent target. The only matching paths are
    /// compared in ordinary DOS form. No other file can receive the override.
    pub(crate) fn begin(source: &Path, target: &Path, buffered: bool) -> Self {
        let mut state = STATE.lock();
        assert!(state.is_none(), "one isolated profile operation");
        *state = Some(State {
            source: arke_core::path::unverbatim(source),
            target: arke_core::path::unverbatim(target),
            buffered,
            counts: Counts::default(),
            in_flight: None,
            next_attempt: 0,
            qualified_cancel_attempt: None,
        });
        ACTIVE.store(true, Ordering::Release);
        Self
    }

    /// Observe an exact attempt and claim it for a qualified test-only cancel.
    /// The byte read, current attempt check and claim share one short mutex
    /// snapshot. The decision callback must be pure; real request_cancel is
    /// still made by the sampler after releasing this lock.
    pub(crate) fn observe_cancel<T>(
        &self,
        total: u64,
        read_bytes: impl FnOnce() -> u64,
        decide: impl FnOnce(u64, bool, bool) -> (T, bool),
    ) -> T {
        let mut guard = STATE.lock();
        let state = guard.as_mut().expect("active profile");
        let observed = read_bytes();
        let seen = state.next_attempt > 0;
        let qualified = state.in_flight.is_some_and(|attempt| {
            observed > attempt.start_bytes && observed > 0 && observed < total
        });
        let (result, claim) = decide(observed, seen, qualified);
        if claim {
            assert!(qualified && state.qualified_cancel_attempt.is_none(),
                    "at most one exact qualified cancel claim");
            state.qualified_cancel_attempt = state.in_flight.map(|attempt| attempt.serial);
        }
        result
    }

    pub(crate) fn counts(&self) -> Counts {
        STATE.lock().as_ref().expect("active profile").counts
    }
}

impl Drop for Scope {
    fn drop(&mut self) {
        ACTIVE.store(false, Ordering::Release);
        *STATE.lock() = None;
    }
}

fn with_scope<T>(src: &Path, dst: &Path, f: impl FnOnce(&mut State) -> T) -> Option<T> {
    if !ACTIVE.load(Ordering::Acquire) {
        return None;
    }
    let mut guard = STATE.lock();
    let state = guard.as_mut()?;
    if arke_core::path::unverbatim(src) != state.source
        || arke_core::path::unverbatim(dst) != state.target
    {
        return None;
    }
    Some(f(state))
}

pub(super) fn policy(src: &Path, dst: &Path, flags: COPYFILE_FLAGS) -> COPYFILE_FLAGS {
    with_scope(src, dst, |state| {
        if (flags & COPY_FILE_NO_BUFFERING) != COPYFILE_FLAGS(0) {
            state.counts.default_requested_unbuffered += 1;
            if state.buffered {
                state.counts.policy_removed_unbuffered += 1;
                return flags & !COPY_FILE_NO_BUFFERING;
            }
        }
        flags
    })
    .unwrap_or(flags)
}

pub(super) fn begin_call(src: &Path, dst: &Path, start_bytes: u64, context: usize) {
    let _ = with_scope(src, dst, |state| {
        state.next_attempt += 1;
        state.in_flight = Some(Attempt { serial: state.next_attempt, context, start_bytes });
    });
}

/// Observe only the existing native callback branch that returns CANCEL.
/// The exact active context AND claimed attempt serial must match; unrelated,
/// late, duplicate or unclaimed callbacks never constitute proof.
pub(super) fn cancel_callback(context: usize) {
    if !ACTIVE.load(Ordering::Acquire) {
        return;
    }
    let mut guard = STATE.lock();
    let Some(state) = guard.as_mut() else { return };
    let bucket = match state.in_flight {
        None => &mut state.counts.unmatched_no_active_attempt,
        Some(attempt) if attempt.context != context => &mut state.counts.unmatched_context,
        Some(_) if state.qualified_cancel_attempt.is_none() => &mut state.counts.unmatched_no_claim,
        Some(attempt) if Some(attempt.serial) != state.qualified_cancel_attempt => {
            &mut state.counts.unmatched_attempt_serial
        }
        Some(_) => {
            state.counts.matched_cancel_callbacks += 1;
            return;
        }
    };
    *bucket += 1;
    state.counts.unmatched_cancel_callbacks += 1;
}

/// Counts actual CopyFile2 API calls after the function returns. A successful
/// call carrying a flag does not prove the physical storage's implementation.
pub(super) fn call(src: &Path, dst: &Path, flags: COPYFILE_FLAGS, result: NativeReturn) {
    let _ = with_scope(src, dst, |state| {
        // Classify the return from the exact attempt before clearing its
        // serial. Do not infer a native abort from the operation-wide bit.
        let claimed = state.in_flight.take().is_some_and(|attempt| {
            Some(attempt.serial) == state.qualified_cancel_attempt
        });
        match result {
            NativeReturn::Success if claimed => state.counts.claimed_success_returns += 1,
            NativeReturn::RequestAborted => {
                state.counts.request_aborted_returns += 1;
                state.counts.claimed_request_aborted_returns += if claimed { 1 } else { 0 };
            }
            NativeReturn::OtherError => {
                state.counts.other_error_returns += 1;
                state.counts.claimed_other_error_returns += if claimed { 1 } else { 0 };
            }
            NativeReturn::Success => {}
        }
        let successful = result == NativeReturn::Success;
        if (flags & COPY_FILE_NO_BUFFERING) != COPYFILE_FLAGS(0) {
            state.counts.calls_with_unbuffered += 1;
            state.counts.successes_with_unbuffered += if successful { 1 } else { 0 };
        } else {
            state.counts.calls_without_unbuffered += 1;
            state.counts.successes_without_unbuffered += if successful { 1 } else { 0 };
        }
    });
}

pub(super) fn fallback(src: &Path, dst: &Path) {
    let _ = with_scope(src, dst, |state| state.counts.fallback_attempts += 1);
}


#[test]
fn exact_scope_changes_only_no_buffering_and_records_api_flags() {
    let _serial = FAKE_SCOPE_TESTS.lock();
    use NativeReturn::{OtherError, RequestAborted, Success};
    use windows::Win32::Storage::FileSystem::{COPY_FILE_FAIL_IF_EXISTS, COPY_FILE_REQUEST_COMPRESSED_TRAFFIC};
    let source = Path::new(r"C:\synthetic-profile-test\source.bin");
    let target = Path::new(r"C:\synthetic-profile-test\target.bin");
    let other = Path::new(r"C:\synthetic-profile-test\other.bin");
    let flags = COPY_FILE_NO_BUFFERING | COPY_FILE_REQUEST_COMPRESSED_TRAFFIC;
    assert_eq!(policy(source, target, flags), flags);
    {
        // Pure fake path/counter test; does not touch or create any file.
        let scope = Scope::begin(source, target, true);
        assert_eq!(policy(source, other, flags), flags);
        let asked = policy(source, target, flags);
        assert_eq!(asked, COPY_FILE_REQUEST_COMPRESSED_TRAFFIC);
        begin_call(source, target, 100, 11);
        assert_eq!(scope.observe_cancel(200, || 100, |_, seen, qualified| ((seen, qualified), false)), (true, false));
        assert_eq!(scope.observe_cancel(200, || 101, |_, seen, qualified| ((seen, qualified), false)), (true, true));
        call(source, target, asked | COPY_FILE_FAIL_IF_EXISTS, Success);
        assert_eq!(scope.observe_cancel(200, || 101, |_, seen, qualified| ((seen, qualified), false)), (true, false));
        call(source, other, flags, Success);
        let c = scope.counts();
        assert_eq!(c.default_requested_unbuffered, 1);
        assert_eq!(c.policy_removed_unbuffered, 1);
        assert_eq!(c.calls_without_unbuffered, 1);
        assert_eq!(c.successes_without_unbuffered, 1);
        assert_eq!(c.calls_with_unbuffered, 0);
        assert_eq!(c.matched_cancel_callbacks, 0);
        assert_eq!(c.unmatched_cancel_callbacks, 0);
    }
    {
        let scope = Scope::begin(source, target, false);
        assert_eq!(policy(source, target, flags), flags);
        call(source, target, flags, OtherError);
        fallback(source, target);
        begin_call(source, target, 100, 22);
        assert!(!scope.observe_cancel(200, || 100, |_, _, qualified| (qualified, false))); // stale first-attempt bytes
        assert!(scope.observe_cancel(200, || 101, |_, _, qualified| (qualified, false)));
        call(source, target, COPY_FILE_FAIL_IF_EXISTS, Success);
        let c = scope.counts();
        assert_eq!(c.calls_with_unbuffered, 1);
        assert_eq!(c.successes_with_unbuffered, 0);
        assert_eq!(c.fallback_attempts, 1);
        assert_eq!(c.successes_without_unbuffered, 1);
    }
    {
        let scope = Scope::begin(source, target, false);
        // Unrelated begin cannot arm the scope; zero/full bytes never qualify.
        begin_call(source, other, 0, 31);
        assert_eq!(scope.observe_cancel(200, || 1, |_, seen, qualified| ((seen, qualified), false)), (false, false));
        begin_call(source, target, 0, 32);
        assert!(!scope.observe_cancel(200, || 0, |_, _, q| (q, false)));
        assert!(!scope.observe_cancel(200, || 200, |_, _, q| (q, false)));
        assert!(scope.observe_cancel(200, || 50, |_, _, q| (q, q)));
        call(source, other, flags, OtherError); // unrelated return must not clear our attempt
        cancel_callback(31); // unrelated context cannot satisfy the claim
        cancel_callback(32); // actual matching callback branch
        cancel_callback(32); // duplicate must be rejected by the report gate
        call(source, target, flags | COPY_FILE_FAIL_IF_EXISTS, RequestAborted);
        cancel_callback(32); // late callback after return cannot satisfy it
        let c = scope.counts();
        assert_eq!(c.matched_cancel_callbacks, 2);
        assert_eq!(c.unmatched_cancel_callbacks, 2);
        assert_eq!(c.unmatched_context, 1);
        assert_eq!(c.unmatched_no_active_attempt, 1);
        assert_eq!(c.request_aborted_returns, 1);
        assert_eq!(c.claimed_request_aborted_returns, 1);
    }
    {
        let scope = Scope::begin(source, target, false);
        begin_call(source, target, 0, 41);
        assert!(scope.observe_cancel(200, || 50, |_, _, q| (q, q)));
        call(source, target, flags, OtherError);
        fallback(source, target);
        begin_call(source, target, 50, 41); // same Chunks context, new attempt
        cancel_callback(41); // previous attempt's claim cannot qualify fallback
        call(source, target, COPY_FILE_FAIL_IF_EXISTS, RequestAborted);
        assert_eq!(scope.counts().matched_cancel_callbacks, 0);
        assert_eq!(scope.counts().unmatched_cancel_callbacks, 1);
        assert_eq!(scope.counts().unmatched_attempt_serial, 1);
        assert_eq!(scope.counts().claimed_other_error_returns, 1);
        assert_eq!(scope.counts().claimed_request_aborted_returns, 0);
    }
    {
        let scope = Scope::begin(source, target, false);
        begin_call(source, target, 0, 45);
        cancel_callback(45); // deadline or other unclaimed cancel is not proof
        call(source, target, flags, OtherError);
        assert_eq!(scope.counts().matched_cancel_callbacks, 0);
        assert_eq!(scope.counts().unmatched_cancel_callbacks, 1);
        assert_eq!(scope.counts().unmatched_no_claim, 1);
    }
    {
        let scope = Scope::begin(source, target, true);
        begin_call(source, target, 0, 51);
        assert!(scope.observe_cancel(200, || 50, |_, _, q| (q, q)));
        cancel_callback(51);
        call(source, target, COPY_FILE_FAIL_IF_EXISTS, RequestAborted);
        assert_eq!(scope.counts().matched_cancel_callbacks, 1);
        assert_eq!(scope.counts().unmatched_cancel_callbacks, 0);
        assert_eq!(scope.counts().claimed_request_aborted_returns, 1);
    }
    assert_eq!(policy(source, target, flags), flags);
}

/// Actual callback entrypoint, with only fabricated in-memory Win32 messages
/// and Chunks context. No CopyFile2 call, disk path lookup, or file I/O.
#[test]
fn actual_on_chunk_context_and_native_return_class_are_exact() {
    use super::{Chunks, on_chunk};
    use crate::types::OpProgress;
    use std::cell::Cell;
    use windows::Win32::Foundation::{ERROR_ACCESS_DENIED, ERROR_REQUEST_ABORTED};
    use windows::Win32::Storage::FileSystem::{
        COPY_FILE_FAIL_IF_EXISTS, COPYFILE2_CALLBACK_CHUNK_FINISHED,
        COPYFILE2_CALLBACK_POLL_CONTINUE, COPYFILE2_MESSAGE, COPYFILE2_MESSAGE_0,
        COPYFILE2_MESSAGE_0_1, COPYFILE2_PROGRESS_CANCEL, COPYFILE2_PROGRESS_CONTINUE,
    };
    use NativeReturn::{OtherError, RequestAborted, Success};

    let _serial = FAKE_SCOPE_TESTS.lock();
    let src = Path::new(r"C:\synthetic-profile-ffi\source.bin");
    let dst = Path::new(r"C:\synthetic-profile-ffi\target.bin");
    let flags = COPY_FILE_FAIL_IF_EXISTS | COPY_FILE_NO_BUFFERING;
    let partial = COPYFILE2_MESSAGE {
        Type: COPYFILE2_CALLBACK_CHUNK_FINISHED,
        dwPadding: 0,
        Info: COPYFILE2_MESSAGE_0 {
            ChunkFinished: COPYFILE2_MESSAGE_0_1 {
                dwStreamNumber: 1,
                uliChunkNumber: 1,
                uliChunkSize: 50,
                uliStreamSize: 200,
                uliStreamBytesTransferred: 50,
                uliTotalFileSize: 200,
                uliTotalBytesTransferred: 50,
                ..Default::default()
            },
        },
    };
    let poll = COPYFILE2_MESSAGE {
        Type: COPYFILE2_CALLBACK_POLL_CONTINUE,
        ..Default::default()
    };
    // Fabricated typed HRESULTs; do not construct a Windows Error object
    // or call an OS API to test the class mapping.
    let success = None;
    let abort = Some(ERROR_REQUEST_ABORTED.to_hresult());
    let other = Some(ERROR_ACCESS_DENIED.to_hresult());
    assert_eq!(NativeReturn::classify_hresult(success), Success);
    assert_eq!(NativeReturn::classify_hresult(abort), RequestAborted);
    assert_eq!(NativeReturn::classify_hresult(other), OtherError);

    {
        let scope = Scope::begin(src, dst, false);
        let progress = OpProgress::default();
        let chunks = Chunks { progress: &progress, size: 200, sent: Cell::new(0) };
        let unrelated = Chunks { progress: &progress, size: 200, sent: Cell::new(0) };
        let context = std::ptr::from_ref(&chunks).cast::<std::ffi::c_void>();
        let wrong_context = std::ptr::from_ref(&unrelated).cast::<std::ffi::c_void>();
        begin_call(src, dst, 0, context as usize);
        // SAFETY: both fabricated messages and the exact local Chunks are
        // live; on_chunk only reads the populated chunk-finished bytes here.
        assert_eq!(unsafe { on_chunk(&raw const partial, context) }, COPYFILE2_PROGRESS_CONTINUE);
        assert_eq!(progress.bytes.load(Ordering::Relaxed), 50);
        assert_eq!(chunks.sent.get(), 50);
        assert!(scope.observe_cancel(200, || progress.bytes.load(Ordering::Relaxed),
                                     |_, _, q| (q, q)));
        progress.request_cancel();
        // SAFETY: valid local poll message and exact context; the cancel
        // branch does not read the poll union or use any handles.
        assert_eq!(unsafe { on_chunk(&raw const poll, context) }, COPYFILE2_PROGRESS_CANCEL);
        let c = scope.counts();
        assert_eq!(c.matched_cancel_callbacks, 1);
        assert_eq!(c.unmatched_cancel_callbacks, 0);
        // The actual callback is proven here; the HRESULT is fabricated to
        // test the return classifier separately, not a native I/O result.
        call(src, dst, flags, NativeReturn::classify_hresult(abort));
        let c = scope.counts();
        assert_eq!(c.claimed_request_aborted_returns, 1);
        assert_eq!(c.request_aborted_returns, 1);
        assert_eq!(c.claimed_success_returns, 0);
        assert_eq!(c.claimed_other_error_returns, 0);
        // SAFETY: valid fabricated message/contexts. A late callback after
        // recorded return cannot satisfy the original attempt claim.
        assert_eq!(unsafe { on_chunk(&raw const poll, context) }, COPYFILE2_PROGRESS_CANCEL);
        assert_eq!(scope.counts().unmatched_no_active_attempt, 1);
        begin_call(src, dst, 50, context as usize);
        // Same context reused by a different serial, or unrelated context.
        // SAFETY: both local contexts are live and share the cancel bit.
        assert_eq!(unsafe { on_chunk(&raw const poll, context) }, COPYFILE2_PROGRESS_CANCEL);
        assert_eq!(unsafe { on_chunk(&raw const poll, wrong_context) }, COPYFILE2_PROGRESS_CANCEL);
        let c = scope.counts();
        assert_eq!(c.matched_cancel_callbacks, 1);
        assert_eq!(c.unmatched_attempt_serial, 1);
        assert_eq!(c.unmatched_context, 1);
    }
    {
        let scope = Scope::begin(src, dst, false);
        let progress = OpProgress::default();
        let chunks = Chunks { progress: &progress, size: 200, sent: Cell::new(0) };
        let context = std::ptr::from_ref(&chunks).cast::<std::ffi::c_void>();
        begin_call(src, dst, 0, context as usize);
        progress.request_cancel(); // unclaimed cancel, no partial proof
        // SAFETY: valid local fabricated message and context.
        assert_eq!(unsafe { on_chunk(&raw const poll, context) }, COPYFILE2_PROGRESS_CANCEL);
        assert_eq!(scope.counts().matched_cancel_callbacks, 0);
        assert_eq!(scope.counts().unmatched_no_claim, 1);
    }
    {
        let scope = Scope::begin(src, dst, false);
        let progress = OpProgress::default();
        let chunks = Chunks { progress: &progress, size: 200, sent: Cell::new(0) };
        let context = std::ptr::from_ref(&chunks).cast::<std::ffi::c_void>();
        begin_call(src, dst, 0, context as usize);
        // SAFETY: valid in-memory chunk-finished message and context.
        assert_eq!(unsafe { on_chunk(&raw const partial, context) }, COPYFILE2_PROGRESS_CONTINUE);
        assert!(scope.observe_cancel(200, || progress.bytes.load(Ordering::Relaxed),
                                     |_, _, q| (q, q)));
        progress.request_cancel();
        // SAFETY: both fabricated callbacks return the real existing branch.
        assert_eq!(unsafe { on_chunk(&raw const poll, context) }, COPYFILE2_PROGRESS_CANCEL);
        assert_eq!(unsafe { on_chunk(&raw const poll, context) }, COPYFILE2_PROGRESS_CANCEL);
        assert_eq!(scope.counts().matched_cancel_callbacks, 2);
        // The test records the duplicate; the strict report gate rejects it.
        call(src, dst, flags, NativeReturn::classify_hresult(other));
        assert_eq!(scope.counts().claimed_other_error_returns, 1);
        assert_eq!(scope.counts().claimed_request_aborted_returns, 0);
    }
    {
        let scope = Scope::begin(src, dst, false);
        let progress = OpProgress::default();
        let chunks = Chunks { progress: &progress, size: 200, sent: Cell::new(0) };
        let context = std::ptr::from_ref(&chunks).cast::<std::ffi::c_void>();
        begin_call(src, dst, 0, context as usize);
        // SAFETY: valid in-memory chunk-finished message and context.
        assert_eq!(unsafe { on_chunk(&raw const partial, context) }, COPYFILE2_PROGRESS_CONTINUE);
        assert!(scope.observe_cancel(200, || progress.bytes.load(Ordering::Relaxed),
                                     |_, _, q| (q, q)));
        // A late successful return cannot qualify solely from global cancel.
        call(src, dst, flags, NativeReturn::classify_hresult(success));
        progress.request_cancel();
        assert_eq!(scope.counts().claimed_success_returns, 1);
        assert_eq!(scope.counts().matched_cancel_callbacks, 0);
    }
}
