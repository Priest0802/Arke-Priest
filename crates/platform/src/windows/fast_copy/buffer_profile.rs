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
    if state.in_flight.is_some_and(|attempt| {
        attempt.context == context && Some(attempt.serial) == state.qualified_cancel_attempt
    }) {
        state.counts.matched_cancel_callbacks += 1;
    } else {
        state.counts.unmatched_cancel_callbacks += 1;
    }
}

/// Counts actual CopyFile2 API calls after the function returns. A successful
/// call carrying a flag does not prove the physical storage's implementation.
pub(super) fn call(src: &Path, dst: &Path, flags: COPYFILE_FLAGS, successful: bool) {
    let _ = with_scope(src, dst, |state| {
        state.in_flight = None;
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
        call(source, target, asked | COPY_FILE_FAIL_IF_EXISTS, true);
        assert_eq!(scope.observe_cancel(200, || 101, |_, seen, qualified| ((seen, qualified), false)), (true, false));
        call(source, other, flags, true);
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
        call(source, target, flags, false);
        fallback(source, target);
        begin_call(source, target, 100, 22);
        assert!(!scope.observe_cancel(200, || 100, |_, _, qualified| (qualified, false))); // stale first-attempt bytes
        assert!(scope.observe_cancel(200, || 101, |_, _, qualified| (qualified, false)));
        call(source, target, COPY_FILE_FAIL_IF_EXISTS, true);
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
        call(source, other, flags, false); // unrelated return must not clear our attempt
        cancel_callback(31); // unrelated context cannot satisfy the claim
        cancel_callback(32); // actual matching callback branch
        cancel_callback(32); // duplicate must be rejected by the report gate
        call(source, target, flags | COPY_FILE_FAIL_IF_EXISTS, false);
        cancel_callback(32); // late callback after return cannot satisfy it
        let c = scope.counts();
        assert_eq!(c.matched_cancel_callbacks, 2);
        assert_eq!(c.unmatched_cancel_callbacks, 2);
    }
    {
        let scope = Scope::begin(source, target, false);
        begin_call(source, target, 0, 41);
        assert!(scope.observe_cancel(200, || 50, |_, _, q| (q, q)));
        call(source, target, flags, false);
        fallback(source, target);
        begin_call(source, target, 50, 41); // same Chunks context, new attempt
        cancel_callback(41); // previous attempt's claim cannot qualify fallback
        call(source, target, COPY_FILE_FAIL_IF_EXISTS, false);
        assert_eq!(scope.counts().matched_cancel_callbacks, 0);
        assert_eq!(scope.counts().unmatched_cancel_callbacks, 1);
    }
    {
        let scope = Scope::begin(source, target, false);
        begin_call(source, target, 0, 45);
        cancel_callback(45); // deadline or other unclaimed cancel is not proof
        call(source, target, flags, false);
        assert_eq!(scope.counts().matched_cancel_callbacks, 0);
        assert_eq!(scope.counts().unmatched_cancel_callbacks, 1);
    }
    {
        let scope = Scope::begin(source, target, true);
        begin_call(source, target, 0, 51);
        assert!(scope.observe_cancel(200, || 50, |_, _, q| (q, q)));
        cancel_callback(51);
        call(source, target, COPY_FILE_FAIL_IF_EXISTS, false);
        assert_eq!(scope.counts().matched_cancel_callbacks, 1);
        assert_eq!(scope.counts().unmatched_cancel_callbacks, 0);
    }
    assert_eq!(policy(source, target, flags), flags);
}
