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
}

struct State {
    source: PathBuf,
    target: PathBuf,
    buffered: bool,
    counts: Counts,
    in_flight_start_bytes: Option<u64>,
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
            in_flight_start_bytes: None,
        });
        ACTIVE.store(true, Ordering::Release);
        Self
    }

    /// Test-only observation while the exact scoped API attempt is outstanding.
    pub(crate) fn in_flight_progress(&self, observed_bytes: u64) -> bool {
        STATE.lock().as_ref().and_then(|state| state.in_flight_start_bytes)
            .is_some_and(|start| observed_bytes > start)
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

pub(super) fn begin_call(src: &Path, dst: &Path, start_bytes: u64) {
    let _ = with_scope(src, dst, |state| state.in_flight_start_bytes = Some(start_bytes));
}

/// Counts actual CopyFile2 API calls after the function returns. A successful
/// call carrying a flag does not prove the physical storage's implementation.
pub(super) fn call(src: &Path, dst: &Path, flags: COPYFILE_FLAGS, successful: bool) {
    let _ = with_scope(src, dst, |state| {
        state.in_flight_start_bytes = None;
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
        begin_call(source, target, 100);
        assert!(!scope.in_flight_progress(100));
        assert!(scope.in_flight_progress(101));
        call(source, target, asked | COPY_FILE_FAIL_IF_EXISTS, true);
        assert!(!scope.in_flight_progress(101));
        call(source, other, flags, true);
        let c = scope.counts();
        assert_eq!(c.default_requested_unbuffered, 1);
        assert_eq!(c.policy_removed_unbuffered, 1);
        assert_eq!(c.calls_without_unbuffered, 1);
        assert_eq!(c.successes_without_unbuffered, 1);
        assert_eq!(c.calls_with_unbuffered, 0);
    }
    {
        let scope = Scope::begin(source, target, false);
        assert_eq!(policy(source, target, flags), flags);
        call(source, target, flags, false);
        fallback(source, target);
        begin_call(source, target, 100);
        assert!(!scope.in_flight_progress(100)); // stale first-attempt bytes
        assert!(scope.in_flight_progress(101));
        call(source, target, COPY_FILE_FAIL_IF_EXISTS, true);
        let c = scope.counts();
        assert_eq!(c.calls_with_unbuffered, 1);
        assert_eq!(c.successes_with_unbuffered, 0);
        assert_eq!(c.fallback_attempts, 1);
        assert_eq!(c.successes_without_unbuffered, 1);
    }
    assert_eq!(policy(source, target, flags), flags);
}
