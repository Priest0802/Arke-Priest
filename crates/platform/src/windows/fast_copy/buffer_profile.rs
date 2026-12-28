// Copyright (C) 2026 Koimsurai
// SPDX-License-Identifier: AGPL-3.0-only
// Additional terms under section 7 of the license: see NOTICE.

// Compiled only in tests. A process-local, exact synthetic-file policy probe.
// No production setting, no changes to a different operation's flags.
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};

use parking_lot::Mutex;
mod coordination;
mod coord_runtime;
use coord_runtime::{Coordinated, COORD_ACTIVE, COORD_WAKE};
pub(super) use coord_runtime::{coordinate_attempt, coordinate_entry, coordinate_witness};
use serde::Serialize;
use windows::Win32::Storage::FileSystem::{COPY_FILE_NO_BUFFERING, COPYFILE_FLAGS};

static ACTIVE: AtomicBool = AtomicBool::new(false);
static NEXT_GENERATION: AtomicU64 = AtomicU64::new(0);
const MAX_OBSERVED_RESPONSES: u32 = 1024;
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
    pub(crate) scoped_attempts_started: u32,
    pub(crate) scoped_attempts_returned: u32,
    pub(crate) qualified_cancel_claims: u32,
    pub(crate) matched_cancel_attempts: u32,
    pub(crate) claimed_return_cancel_callbacks: u32,
    pub(crate) active_attempts_at_snapshot: u32,
    pub(crate) lifecycle_invalid: u32,
    pub(crate) observed_cancel_callbacks: u32,
    pub(crate) callback_count_overflow: u32,
    pub(crate) matched_cancel_callbacks: u32,
    pub(crate) unmatched_cancel_callbacks: u32,
    pub(crate) unmatched_no_active_attempt: u32,
    pub(crate) unmatched_context: u32,
    pub(crate) unmatched_no_claim: u32,
    pub(crate) unmatched_attempt_serial: u32,
    pub(crate) unmatched_unsupported_dense_message: u32,
    pub(crate) unmatched_invalid_message_type: u32,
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

/// Opaque test-only identity carried across the exact native invocation.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct AttemptToken {
    generation: u64,
    serial: u64,
    context: usize,
}

#[derive(Clone, Copy)]
struct Attempt {
    token: AttemptToken,
    start_bytes: u64,
    responses: u32,
}

struct State {
    generation: u64,
    source: PathBuf,
    target: PathBuf,
    buffered: bool,
    counts: Counts,
    in_flight: Option<Attempt>,
    next_attempt: u64,
    qualified_cancel_attempt: Option<AttemptToken>,
    coordination: Option<Coordinated>,
}

pub(crate) struct Scope { generation: u64 }

impl Scope {
    /// Caller independently established an exact disposable NTFS fixture, one
    /// known plain source file and absent target. The only matching paths are
    /// compared in ordinary DOS form. No other file can receive the override.
    pub(crate) fn begin(source: &Path, target: &Path, buffered: bool) -> Self {
        let mut state = STATE.lock();
        assert!(state.is_none(), "one isolated profile operation");
        let generation = NEXT_GENERATION.fetch_update(Ordering::Relaxed, Ordering::Relaxed,
            |n| n.checked_add(1)).expect("profile scope generation exhausted") + 1;
        *state = Some(State {
            generation,
            source: arke_core::path::unverbatim(source),
            target: arke_core::path::unverbatim(target),
            buffered,
            counts: Counts::default(),
            in_flight: None,
            next_attempt: 0,
            qualified_cancel_attempt: None,
            coordination: None,
        });
        ACTIVE.store(true, Ordering::Release);
        Self { generation }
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
        assert_eq!(state.generation, self.generation, "exact profile scope");
        let observed = read_bytes();
        let seen = state.next_attempt > 0;
        let qualified = state.in_flight.is_some_and(|attempt| {
            observed > attempt.start_bytes && observed > 0 && observed < total
        });
        let (result, claim) = decide(observed, seen, qualified);
        if claim {
            assert!(qualified && state.qualified_cancel_attempt.is_none(),
                    "at most one exact qualified cancel claim");
            state.qualified_cancel_attempt = state.in_flight.map(|attempt| attempt.token);
            state.counts.qualified_cancel_claims += 1;
        }
        result
    }

    pub(crate) fn counts(&self) -> Counts {
        let guard = STATE.lock();
        let state = guard.as_ref().expect("active profile");
        assert_eq!(state.generation, self.generation, "exact profile scope");
        let mut counts = state.counts;
        counts.active_attempts_at_snapshot = if state.in_flight.is_some() { 1 } else { 0 };
        counts
    }
}

impl Drop for Scope {
    fn drop(&mut self) {
        let mut guard = STATE.lock();
        if guard.as_ref().is_some_and(|state| state.generation == self.generation) {
            ACTIVE.store(false, Ordering::Release);
            *guard = None;
            if COORD_ACTIVE.swap(false, Ordering::AcqRel) { COORD_WAKE.notify_all(); }
        } else if let Some(state) = guard.as_mut() {
            state.counts.lifecycle_invalid = 1;
        }
    }
}

fn matches_scope(state: &State, src: &Path, dst: &Path) -> bool {
    arke_core::path::unverbatim(src) == state.source
        && arke_core::path::unverbatim(dst) == state.target
}

fn with_scope<T>(src: &Path, dst: &Path, f: impl FnOnce(&mut State) -> T) -> Option<T> {
    if !ACTIVE.load(Ordering::Acquire) {
        return None;
    }
    let mut guard = STATE.lock();
    let state = guard.as_mut()?;
    if !matches_scope(state, src, dst) {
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

pub(super) fn begin_call(src: &Path, dst: &Path, start_bytes: u64, context: usize) -> Option<AttemptToken> {
    with_scope(src, dst, |state| {
        state.counts.scoped_attempts_started = state.counts.scoped_attempts_started.saturating_add(1);
        let Some(serial) = state.next_attempt.checked_add(1) else {
            state.counts.lifecycle_invalid = 1;
            return None;
        };
        state.next_attempt = serial;
        let token = AttemptToken { generation: state.generation, serial, context };
        if state.in_flight.is_some() {
            // Never overwrite a live record. Both the overlap and any later
            // unmatched return invalidate this arm, not actual CopyFile2.
            state.counts.lifecycle_invalid = 1;
        } else {
            state.in_flight = Some(Attempt { token, start_bytes, responses: 0 });
        }
        Some(token)
    }).flatten()
}

/// Observe the existing branch that will answer CANCEL. Win32 callbacks run
/// synchronously before their call returns. The context pointer is not a
/// separate token for a hypothetical callback violating that API contract;
/// the strict canceled gate permits only one exact completed native attempt.
pub(super) fn cancel_callback(context: usize, message_type: i32) {
    if !ACTIVE.load(Ordering::Acquire) {
        return;
    }
    let mut guard = STATE.lock();
    let Some(state) = guard.as_mut() else { return };
    // Combined matching and unmatched observations share one finite ceiling.
    if state.counts.observed_cancel_callbacks >= MAX_OBSERVED_RESPONSES {
        state.counts.callback_count_overflow = 1;
        return;
    }
    state.counts.observed_cancel_callbacks += 1;
    let bucket = match state.in_flight {
        None => &mut state.counts.unmatched_no_active_attempt,
        Some(attempt) if attempt.token.context != context => &mut state.counts.unmatched_context,
        Some(_) if state.qualified_cancel_attempt.is_none() => &mut state.counts.unmatched_no_claim,
        Some(attempt) if Some(attempt.token) != state.qualified_cancel_attempt => {
            &mut state.counts.unmatched_attempt_serial
        }
        // 7/8 are documented sparse-range messages on newer Windows APIs.
        // They are unsupported by this deliberately dense synthetic fixture,
        // not intrinsically invalid Windows messages. NONE/MAX/unknown also
        // cannot qualify. No message union is read by this test-only hook.
        Some(_) if matches!(message_type, 7 | 8) => &mut state.counts.unmatched_unsupported_dense_message,
        Some(_) if !(1..=6).contains(&message_type) => &mut state.counts.unmatched_invalid_message_type,
        Some(_) => {
            let attempt = state.in_flight.as_mut().expect("matched live attempt");
            if attempt.responses == 0 {
                state.counts.matched_cancel_attempts += 1;
            }
            attempt.responses += 1;
            state.counts.matched_cancel_callbacks += 1;
            let token = attempt.token;
            coord_runtime::coordinate_response(state, token);
            return;
        }
    };
    *bucket += 1;
    state.counts.unmatched_cancel_callbacks += 1;
}

/// Record the actual return with the opaque token carried across this native
/// call. A context pointer can be reused, but a checked scope generation and
/// serial cannot. Wrong paths with a supplied token, missing scoped tokens,
/// overlapping or stale returns are invalid evidence.
pub(super) fn call(src: &Path, dst: &Path, token: Option<AttemptToken>, flags: COPYFILE_FLAGS, result: NativeReturn) {
    if !ACTIVE.load(Ordering::Acquire) {
        return;
    }
    let mut guard = STATE.lock();
    let Some(state) = guard.as_mut() else { return };
    if !matches_scope(state, src, dst) {
        if token.is_some() {
            state.counts.lifecycle_invalid = 1;
        }
        return;
    }
    coord_runtime::coordinate_return(state, token, result);
    // Only exact return consumes the active record and carries response count.
    let claimed = if let Some(attempt) = state.in_flight.filter(|a| Some(a.token) == token) {
        state.in_flight = None;
        state.counts.scoped_attempts_returned = state.counts.scoped_attempts_returned.saturating_add(1);
        let claimed = Some(attempt.token) == state.qualified_cancel_attempt;
        if claimed {
            state.counts.claimed_return_cancel_callbacks = attempt.responses;
        }
        claimed
    } else {
        state.counts.lifecycle_invalid = 1;
        false
    };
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
}

pub(super) fn fallback(src: &Path, dst: &Path) {
    let _ = with_scope(src, dst, |state| state.counts.fallback_attempts += 1);
}


#[test]
fn exact_scope_changes_only_no_buffering_and_records_api_flags() {
    let _serial = FAKE_SCOPE_TESTS.lock();
    use NativeReturn::{OtherError, Success};
    use windows::Win32::Storage::FileSystem::{COPY_FILE_FAIL_IF_EXISTS, COPY_FILE_REQUEST_COMPRESSED_TRAFFIC};
    let source = Path::new(r"C:\synthetic-profile-test\source.bin");
    let target = Path::new(r"C:\synthetic-profile-test\target.bin");
    let other = Path::new(r"C:\synthetic-profile-test\other.bin");
    let flags = COPY_FILE_NO_BUFFERING | COPY_FILE_REQUEST_COMPRESSED_TRAFFIC;
    assert_eq!(policy(source, target, flags), flags);
    {
        let scope = Scope::begin(source, target, true);
        assert_eq!(policy(source, other, flags), flags);
        let asked = policy(source, target, flags);
        assert_eq!(asked, COPY_FILE_REQUEST_COMPRESSED_TRAFFIC);
        let token = begin_call(source, target, 100, 11);
        assert!(token.is_some());
        assert_eq!(scope.observe_cancel(200, || 100, |_, seen, qualified| ((seen, qualified), false)), (true, false));
        assert_eq!(scope.observe_cancel(200, || 101, |_, seen, qualified| ((seen, qualified), false)), (true, true));
        call(source, target, token, asked | COPY_FILE_FAIL_IF_EXISTS, Success);
        assert_eq!(scope.observe_cancel(200, || 101, |_, seen, qualified| ((seen, qualified), false)), (true, false));
        assert!(begin_call(source, other, 0, 33).is_none());
        call(source, other, None, flags, Success); // unrelated uninstrumented call ignored
        let c = scope.counts();
        assert_eq!(c.default_requested_unbuffered, 1);
        assert_eq!(c.policy_removed_unbuffered, 1);
        assert_eq!(c.calls_without_unbuffered, 1);
        assert_eq!(c.successes_without_unbuffered, 1);
        assert_eq!(c.calls_with_unbuffered, 0);
        assert_eq!(c.scoped_attempts_started, 1);
        assert_eq!(c.scoped_attempts_returned, 1);
        assert_eq!(c.active_attempts_at_snapshot, 0);
        assert_eq!(c.lifecycle_invalid, 0);
        assert_eq!(c.observed_cancel_callbacks, 0);
    }
    {
        // Ordinary copy policy fallback remains supported, and each API
        // return must have a distinct, matched begin token.
        let scope = Scope::begin(source, target, false);
        assert_eq!(policy(source, target, flags), flags);
        let a = begin_call(source, target, 0, 22);
        call(source, target, a, flags, OtherError);
        fallback(source, target);
        let b = begin_call(source, target, 100, 22);
        assert_ne!(a, b);
        assert!(!scope.observe_cancel(200, || 100, |_, _, qualified| (qualified, false)));
        assert!(scope.observe_cancel(200, || 101, |_, _, qualified| (qualified, false)));
        call(source, target, b, COPY_FILE_FAIL_IF_EXISTS, Success);
        let c = scope.counts();
        assert_eq!(c.calls_with_unbuffered, 1);
        assert_eq!(c.successes_with_unbuffered, 0);
        assert_eq!(c.fallback_attempts, 1);
        assert_eq!(c.successes_without_unbuffered, 1);
        assert_eq!(c.scoped_attempts_started, 2);
        assert_eq!(c.scoped_attempts_returned, 2);
        assert_eq!(c.lifecycle_invalid, 0);
    }
    assert_eq!(policy(source, target, flags), flags);
}

#[test]
fn exact_attempt_lifecycle_and_combined_callback_bounds() {
    let _serial = FAKE_SCOPE_TESTS.lock();
    use NativeReturn::{OtherError, RequestAborted, Success};
    use windows::Win32::Storage::FileSystem::COPY_FILE_FAIL_IF_EXISTS;
    let src = Path::new(r"C:\synthetic-profile-lifecycle\source.bin");
    let dst = Path::new(r"C:\synthetic-profile-lifecycle\target.bin");
    let other = Path::new(r"C:\synthetic-profile-lifecycle\other.bin");
    let flags = COPY_FILE_FAIL_IF_EXISTS;
    for responses in [0, 1, 2, 3] {
        let scope = Scope::begin(src, dst, true);
        let token = begin_call(src, dst, 0, 11);
        assert!(scope.observe_cancel(200, || 50, |_, _, q| (q, q)));
        for _ in 0..responses { cancel_callback(11, 5); }
        call(src, dst, token, flags, RequestAborted);
        let c = scope.counts();
        assert_eq!(c.matched_cancel_callbacks, responses);
        assert_eq!(c.matched_cancel_attempts, if responses > 0 { 1 } else { 0 });
        assert_eq!(c.claimed_return_cancel_callbacks, responses);
        assert_eq!(c.observed_cancel_callbacks, responses);
        assert_eq!(c.qualified_cancel_claims, 1);
        assert_eq!(c.scoped_attempts_started, 1);
        assert_eq!(c.scoped_attempts_returned, 1);
        assert_eq!(c.claimed_request_aborted_returns, 1);
        assert_eq!(c.lifecycle_invalid, 0);
        // Acceptance of one/two (not zero/three) is independently enforced
        // by the strict portable report gate, not by changing this recorder.
    }
    {
        let scope = Scope::begin(src, dst, true);
        let token = begin_call(src, dst, 0, 22);
        assert!(scope.observe_cancel(200, || 50, |_, _, q| (q, q)));
        cancel_callback(22, 5);
        for _ in 1..MAX_OBSERVED_RESPONSES { cancel_callback(99, 5); }
        cancel_callback(22, 5); // combined total overflow, not a second pass response
        call(src, dst, token, flags, RequestAborted);
        let c = scope.counts();
        assert_eq!(c.observed_cancel_callbacks, MAX_OBSERVED_RESPONSES);
        assert_eq!(c.matched_cancel_callbacks, 1);
        assert_eq!(c.unmatched_cancel_callbacks, MAX_OBSERVED_RESPONSES - 1);
        assert_eq!(c.unmatched_context, MAX_OBSERVED_RESPONSES - 1);
        assert_eq!(c.callback_count_overflow, 1);
    }
    {
        let scope = Scope::begin(src, dst, true);
        assert!(begin_call(src, other, 0, 31).is_none());
        assert_eq!(scope.observe_cancel(200, || 1, |_, seen, q| ((seen, q), false)), (false, false));
        let a = begin_call(src, dst, 0, 32);
        assert!(!scope.observe_cancel(200, || 0, |_, _, q| (q, false)));
        assert!(!scope.observe_cancel(200, || 200, |_, _, q| (q, false)));
        cancel_callback(32, 5); // no claim
        assert!(scope.observe_cancel(200, || 50, |_, _, q| (q, q)));
        cancel_callback(31, 5);
        cancel_callback(32, 7);
        cancel_callback(32, 8); // legitimate Windows sparse types, unsupported here
        for kind in [0, 9, 123] { cancel_callback(32, kind); }
        cancel_callback(32, 5);
        call(src, dst, a, flags, RequestAborted);
        cancel_callback(32, 5); // after return
        let b = begin_call(src, dst, 50, 32); // same pointer, new serial
        cancel_callback(32, 5); // previous claim is not the new serial
        call(src, dst, a, flags, OtherError); // stale return cannot consume b
        assert_eq!(scope.counts().active_attempts_at_snapshot, 1);
        call(src, dst, b, flags, RequestAborted);
        let c = scope.counts();
        assert_eq!(c.unmatched_no_claim, 1);
        assert_eq!(c.unmatched_context, 1);
        assert_eq!(c.unmatched_unsupported_dense_message, 2);
        assert_eq!(c.unmatched_invalid_message_type, 3);
        assert_eq!(c.unmatched_no_active_attempt, 1);
        assert_eq!(c.unmatched_attempt_serial, 1);
        assert_eq!(c.unmatched_cancel_callbacks, 9);
        assert_eq!(c.matched_cancel_callbacks, 1);
        assert_eq!(c.matched_cancel_attempts, 1);
        assert_eq!(c.scoped_attempts_started, 2);
        assert_eq!(c.scoped_attempts_returned, 2);
        assert_eq!(c.lifecycle_invalid, 1);
    }
    let old = {
        let scope = Scope::begin(src, dst, true);
        let token = begin_call(src, dst, 0, 51);
        call(src, dst, token, flags, Success);
        assert_eq!(scope.counts().lifecycle_invalid, 0);
        token
    };
    {
        let scope = Scope::begin(src, dst, true);
        let present = begin_call(src, dst, 0, 51); // same pointer/serial, different generation
        assert_ne!(old, present);
        call(src, dst, old, flags, RequestAborted);
        assert_eq!(scope.counts().active_attempts_at_snapshot, 1);
        assert_eq!(scope.counts().scoped_attempts_returned, 0);
        assert_eq!(scope.counts().lifecycle_invalid, 1);
        call(src, dst, present, flags, Success);
        assert_eq!(scope.counts().scoped_attempts_returned, 1);
    }
    {
        let scope = Scope::begin(src, dst, true);
        let token = begin_call(src, dst, 0, 53);
        call(src, other, None, flags, Success); // genuinely unrelated
        assert_eq!(scope.counts().lifecycle_invalid, 0);
        call(src, other, token, flags, Success); // supplied token on wrong paths
        assert_eq!(scope.counts().lifecycle_invalid, 1);
        assert_eq!(scope.counts().active_attempts_at_snapshot, 1);
        assert_eq!(scope.counts().scoped_attempts_returned, 0);
        call(src, dst, token, flags, Success);
    }
    {
        let scope = Scope::begin(src, dst, true);
        let token = begin_call(src, dst, 0, 54);
        call(src, dst, None, flags, OtherError); // missing scoped token
        assert_eq!(scope.counts().lifecycle_invalid, 1);
        assert_eq!(scope.counts().active_attempts_at_snapshot, 1);
        assert_eq!(scope.counts().scoped_attempts_returned, 0);
        call(src, dst, token, flags, Success);
    }
    {
        let scope = Scope::begin(src, dst, true);
        let token = begin_call(src, dst, 0, 55);
        assert_eq!(scope.counts().active_attempts_at_snapshot, 1);
        call(src, dst, token, flags, Success);
        assert_eq!(scope.counts().lifecycle_invalid, 0);
        call(src, dst, token, flags, Success); // duplicate return
        assert_eq!(scope.counts().scoped_attempts_returned, 1);
        assert_eq!(scope.counts().lifecycle_invalid, 1);
    }
    {
        let scope = Scope::begin(src, dst, true);
        let a = begin_call(src, dst, 0, 61);
        let b = begin_call(src, dst, 0, 61); // overlapping begin cannot overwrite
        assert_ne!(a, b);
        assert_eq!(scope.counts().lifecycle_invalid, 1);
        call(src, dst, b, flags, RequestAborted);
        assert_eq!(scope.counts().active_attempts_at_snapshot, 1);
        call(src, dst, a, flags, Success);
        assert_eq!(scope.counts().scoped_attempts_started, 2);
        assert_eq!(scope.counts().scoped_attempts_returned, 1);
        assert_eq!(scope.counts().lifecycle_invalid, 1);
    }
}

/// Actual callback entrypoint, only valid fabricated Win32 messages and
/// Chunks context. No CopyFile2 call, file lookup, or native I/O.
#[test]
fn actual_on_chunk_context_and_native_return_class_are_exact() {
    use super::{Chunks, on_chunk};
    use crate::types::OpProgress;
    use std::cell::Cell;
    use windows::Win32::Foundation::{ERROR_ACCESS_DENIED, ERROR_REQUEST_ABORTED};
    use windows::Win32::Storage::FileSystem::{
        COPY_FILE_FAIL_IF_EXISTS, COPYFILE2_CALLBACK_CHUNK_FINISHED,
        COPYFILE2_CALLBACK_POLL_CONTINUE, COPYFILE2_MESSAGE, COPYFILE2_MESSAGE_0,
        COPYFILE2_MESSAGE_0_1, COPYFILE2_MESSAGE_TYPE, COPYFILE2_PROGRESS_CANCEL, COPYFILE2_PROGRESS_CONTINUE,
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
                dwStreamNumber: 1, uliChunkNumber: 1, uliChunkSize: 50,
                uliStreamSize: 200, uliStreamBytesTransferred: 50,
                uliTotalFileSize: 200, uliTotalBytesTransferred: 50,
                ..Default::default()
            },
        },
    };
    let poll = COPYFILE2_MESSAGE { Type: COPYFILE2_CALLBACK_POLL_CONTINUE, ..Default::default() };
    let abort = Some(ERROR_REQUEST_ABORTED.to_hresult());
    let other = Some(ERROR_ACCESS_DENIED.to_hresult());
    assert_eq!(NativeReturn::classify_hresult(None), Success);
    assert_eq!(NativeReturn::classify_hresult(abort), RequestAborted);
    assert_eq!(NativeReturn::classify_hresult(other), OtherError);
    for responses in [1, 2] {
        let scope = Scope::begin(src, dst, false);
        let progress = OpProgress::default();
        let chunks = Chunks { progress: &progress, size: 200, sent: Cell::new(0) };
        let context = std::ptr::from_ref(&chunks).cast::<std::ffi::c_void>();
        let token = begin_call(src, dst, 0, context as usize);
        // SAFETY: valid live fabricated message and local Chunks.
        assert_eq!(unsafe { on_chunk(&raw const partial, context) }, COPYFILE2_PROGRESS_CONTINUE);
        assert_eq!(progress.bytes.load(Ordering::Relaxed), 50);
        assert!(scope.observe_cancel(200, || progress.bytes.load(Ordering::Relaxed), |_, _, q| (q, q)));
        progress.request_cancel();
        for _ in 0..responses {
            // SAFETY: same valid local context and poll message; no union read.
            assert_eq!(unsafe { on_chunk(&raw const poll, context) }, COPYFILE2_PROGRESS_CANCEL);
        }
        call(src, dst, token, flags, NativeReturn::classify_hresult(abort));
        let c = scope.counts();
        assert_eq!(c.matched_cancel_callbacks, responses);
        assert_eq!(c.matched_cancel_attempts, 1);
        assert_eq!(c.claimed_return_cancel_callbacks, responses);
        assert_eq!(c.claimed_request_aborted_returns, 1);
        assert_eq!(c.lifecycle_invalid, 0);
    }
    {
        let scope = Scope::begin(src, dst, false);
        let progress = OpProgress::default();
        let chunks = Chunks { progress: &progress, size: 200, sent: Cell::new(0) };
        let unrelated = Chunks { progress: &progress, size: 200, sent: Cell::new(0) };
        let context = std::ptr::from_ref(&chunks).cast::<std::ffi::c_void>();
        let wrong = std::ptr::from_ref(&unrelated).cast::<std::ffi::c_void>();
        let token = begin_call(src, dst, 0, context as usize);
        // SAFETY: both contexts and all fabricated messages are valid local objects.
        assert_eq!(unsafe { on_chunk(&raw const partial, context) }, COPYFILE2_PROGRESS_CONTINUE);
        assert!(scope.observe_cancel(200, || progress.bytes.load(Ordering::Relaxed), |_, _, q| (q, q)));
        progress.request_cancel();
        assert_eq!(unsafe { on_chunk(&raw const poll, wrong) }, COPYFILE2_PROGRESS_CANCEL);
        for raw_kind in [7, 8, 9] {
            let unexpected = COPYFILE2_MESSAGE { Type: COPYFILE2_MESSAGE_TYPE(raw_kind), ..Default::default() };
            // Existing actual return stays CANCEL, while dense fixture observation rejects this type.
            assert_eq!(unsafe { on_chunk(&raw const unexpected, context) }, COPYFILE2_PROGRESS_CANCEL);
        }
        assert_eq!(unsafe { on_chunk(&raw const poll, context) }, COPYFILE2_PROGRESS_CANCEL);
        assert_eq!(unsafe { on_chunk(&raw const poll, context) }, COPYFILE2_PROGRESS_CANCEL);
        call(src, dst, token, flags, NativeReturn::classify_hresult(other));
        assert_eq!(unsafe { on_chunk(&raw const poll, context) }, COPYFILE2_PROGRESS_CANCEL);
        let c = scope.counts();
        assert_eq!(c.claimed_return_cancel_callbacks, 2);
        assert_eq!(c.claimed_other_error_returns, 1);
        assert_eq!(c.claimed_request_aborted_returns, 0);
        assert_eq!(c.unmatched_context, 1);
        assert_eq!(c.unmatched_unsupported_dense_message, 2);
        assert_eq!(c.unmatched_invalid_message_type, 1);
        assert_eq!(c.unmatched_no_active_attempt, 1);
    }
    {
        let scope = Scope::begin(src, dst, false);
        let progress = OpProgress::default();
        let chunks = Chunks { progress: &progress, size: 200, sent: Cell::new(0) };
        let context = std::ptr::from_ref(&chunks).cast::<std::ffi::c_void>();
        let token = begin_call(src, dst, 0, context as usize);
        // SAFETY: valid local fabricated partial message and context.
        assert_eq!(unsafe { on_chunk(&raw const partial, context) }, COPYFILE2_PROGRESS_CONTINUE);
        assert!(scope.observe_cancel(200, || progress.bytes.load(Ordering::Relaxed), |_, _, q| (q, q)));
        call(src, dst, token, flags, NativeReturn::classify_hresult(None));
        progress.request_cancel();
        assert_eq!(scope.counts().claimed_success_returns, 1);
        assert_eq!(scope.counts().matched_cancel_callbacks, 0);
    }
}
