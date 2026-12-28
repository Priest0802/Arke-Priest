// Copyright (C) 2026 Koimsurai
// SPDX-License-Identifier: AGPL-3.0-only
// Additional terms under section 7 of the license: see NOTICE.

// Fork benchmark harness (2026-12-27). Never a production or ordinary CI test.
// Python supervisor creates and independently hashes the disposable source tree.

use std::fs;
use std::os::windows::fs::MetadataExt;
use std::path::{Component, Path, PathBuf};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

use serde_json::json;
use windows::Win32::Foundation::FILETIME;
use windows::Win32::Storage::FileSystem::{GetDiskFreeSpaceExW, GetDriveTypeW};
use windows::Win32::System::Com::{CLSCTX_ALL, CoCreateInstance};
use windows::Win32::System::Threading::{GetCurrentProcess, GetProcessTimes};
use windows::Win32::UI::Shell::{FOF_NO_UI, FileOperation, IFileOperation};
use windows::core::{HSTRING, PCWSTR};

use super::{Com, perform_tracked, shell_item};
use crate::error::PlatformError;
use crate::types::{FileOp, OpOutcome, OpProgress};

mod buffer_profile;
mod profile_cancel_gate;

const REPARSE: u32 = 0x400;
const DRIVE_FIXED: u32 = 3;
const MAX_BYTES: u64 = 2 << 30;
const MAX_FILES: u64 = 10_000;
const MARKER: &str = ".arke-bench-nonce";

fn plain(path: &Path) -> fs::Metadata {
    let m = fs::symlink_metadata(path).expect("fixture entry metadata");
    assert_eq!(m.file_attributes() & REPARSE, 0, "reparse fixture refused");
    assert!(!m.file_type().is_symlink(), "link fixture refused");
    assert!(m.is_dir() || m.is_file(), "special fixture refused");
    m
}

fn count_tree(root: &Path) -> (u64, u64) {
    let mut pending = vec![root.to_path_buf()];
    let (mut bytes, mut files, mut dirs) = (0u64, 0u64, 0u64);
    while let Some(folder) = pending.pop() {
        assert!(plain(&folder).is_dir());
        dirs += 1;
        assert!(dirs <= MAX_FILES + 1, "fixture directory bound");
        for entry in fs::read_dir(folder).expect("fixture listing") {
            let path = entry.expect("fixture entry").path();
            let metadata = plain(&path);
            if metadata.is_dir() {
                pending.push(path);
                assert!(pending.len() as u64 <= MAX_FILES, "fixture directory bound");
            } else {
                bytes = bytes.checked_add(metadata.len()).expect("fixture size");
                files += 1;
                assert!(bytes <= MAX_BYTES && files <= MAX_FILES, "fixture size bound");
            }
        }
    }
    (bytes, files)
}

fn fixture() -> (PathBuf, PathBuf, u64, u64) {
    assert_eq!(
        std::env::var("ARKE_BENCH_DISPOSABLE_VM").as_deref(),
        Ok("YES"),
        "explicit disposable Windows VM opt-in required"
    );
    let root = std::env::temp_dir().canonicalize().expect("TEMP");
    let given = PathBuf::from(std::env::var_os("ARKE_BENCH_FIXTURE").expect("unique trial fixture"));
    assert!(given.is_absolute(), "absolute fixture path required");
    assert!(plain(&given).is_dir());
    let trial = given.canonicalize().expect("trial");
    let rel = trial.strip_prefix(&root).expect("trial must be under TEMP");
    let components: Vec<_> = rel.components().collect();
    assert_eq!(components.len(), 2, "one session and one trial");
    let Component::Normal(session) = components[0] else {
        panic!("invalid session path");
    };
    let Component::Normal(name) = components[1] else {
        panic!("invalid trial path");
    };
    assert!(session.to_string_lossy().starts_with("arke-transfer-bench-"));
    assert!(name.to_string_lossy().starts_with("trial-"));
    let parent = trial.parent().expect("session directory");
    assert!(plain(parent).is_dir());
    let nonce = std::env::var("ARKE_BENCH_NONCE").expect("fixture nonce");
    assert!(nonce.len() == 32 && nonce.bytes().all(|b| b.is_ascii_hexdigit()));
    let marker = trial.join(MARKER);
    let marker_meta = plain(&marker);
    assert!(marker_meta.is_file() && marker_meta.len() == 32);
    assert_eq!(fs::read_to_string(marker).expect("fixture marker"), nonce);
    let source = trial.join("source");
    let dest = trial.join("dest");
    assert!(plain(&source).is_dir() && plain(&dest).is_dir());
    assert!(fs::read_dir(&dest).expect("destination").next().is_none());
    assert_eq!(fs::read_dir(&trial).expect("trial").count(), 3);

    // Restrict to one fixed local volume, never NAS/UNC/removable/subst drives.
    assert!(crate::windows::fast_copy::local_letter(&trial));
    let volume = crate::windows::fast_copy::volume_root(&trial).expect("volume");
    assert_eq!(crate::windows::fast_copy::volume_root(&source), Some(volume.clone()));
    assert_eq!(crate::windows::fast_copy::volume_root(&dest), Some(volume.clone()));
    let wide = HSTRING::from(volume.as_os_str());
    // SAFETY: wide is a live NUL-terminated string; valid output pointer below.
    assert_eq!(unsafe { GetDriveTypeW(&wide) }, DRIVE_FIXED);
    let (bytes, files) = count_tree(&source);
    let expected_bytes: u64 = std::env::var("ARKE_BENCH_EXPECT_BYTES").unwrap().parse().unwrap();
    let expected_files: u64 = std::env::var("ARKE_BENCH_EXPECT_FILES").unwrap().parse().unwrap();
    assert_eq!((bytes, files), (expected_bytes, expected_files));
    assert!(bytes > 0 && files > 0);
    let mut free = 0u64;
    // SAFETY: wide and free live for the duration of the call.
    unsafe { GetDiskFreeSpaceExW(&wide, Some(&raw mut free), None, None) }
        .expect("free space");
    assert!(free >= bytes + (1 << 30) + files * 4096, "bounded space with reserve");
    // Windows shell APIs expect a conventional DOS path, not the verbatim
    // path returned by canonicalize. The fixed-drive check above has validated it.
    (arke_core::path::unverbatim(&source), arke_core::path::unverbatim(&dest), bytes, files)
}

/// Direct Windows shell copy API, without Arke's recorder, fallback or UI. This
/// compares the same copy engine used by Explorer, not the Explorer UI itself.
fn native_copy(source: &Path, dest: &Path) -> Result<OpOutcome, PlatformError> {
    let _com = Com::init()?;
    // SAFETY: COM is initialized on this thread; all interfaces remain valid here.
    let fo: IFileOperation = unsafe { CoCreateInstance(&FileOperation, None, CLSCTX_ALL) }?;
    let src = shell_item(source)?;
    let into = shell_item(dest)?;
    // SAFETY: valid COM interface; destination was independently verified empty.
    unsafe { fo.SetOperationFlags(FOF_NO_UI) }?;
    // SAFETY: valid source and destination interfaces, no new name or per-item sink.
    unsafe { fo.CopyItem(&src, &into, PCWSTR::null(), None) }?;
    // SAFETY: the queued interfaces are valid on this thread.
    unsafe { fo.PerformOperations() }?;
    // SAFETY: valid COM interface on this thread.
    if unsafe { fo.GetAnyOperationsAborted() }?.as_bool() {
        Ok(OpOutcome::Cancelled)
    } else {
        Ok(OpOutcome::Done)
    }
}

fn cpu_ticks() -> Option<u64> {
    let (mut created, mut exited, mut kernel, mut user) = (
        FILETIME::default(), FILETIME::default(), FILETIME::default(), FILETIME::default(),
    );
    // SAFETY: current process pseudo handle needs no close.
    let process = unsafe { GetCurrentProcess() };
    // SAFETY: process and all output pointers are valid.
    unsafe {
        GetProcessTimes(
            process,
            &raw mut created,
            &raw mut exited,
            &raw mut kernel,
            &raw mut user,
        )
    }.ok()?;
    let ticks = |f: FILETIME| (u64::from(f.dwHighDateTime) << 32) | u64::from(f.dwLowDateTime);
    Some(ticks(kernel) + ticks(user))
}

#[derive(Default)]
struct Probe {
    peak_working: Option<u64>,
    peak_commit: Option<u64>,
    cancel_at: Option<Instant>,
    cancellation_trigger: Option<&'static str>,
    cancel_progress_bytes: Option<u64>,
}

impl Probe {
    fn memory(&mut self) {
        if let Some((_, working, _, commit)) = crate::windows::process::memory_use() {
            self.peak_working = Some(self.peak_working.unwrap_or_default().max(working));
            self.peak_commit = Some(self.peak_commit.unwrap_or_default().max(commit));
        }
    }
}

fn sample(
    started: Instant,
    ended: &AtomicBool,
    progress: &OpProgress,
    cancel: bool,
    profile: Option<(&crate::windows::fast_copy::buffer_profile::Scope, u64)>,
) -> Probe {
    let mut stats = Probe::default();
    let mut gate = profile_cancel_gate::ProfileCancelGate::default();
    let mut last_memory = started.checked_sub(Duration::from_secs(1)).unwrap_or(started);
    while !ended.load(Ordering::Acquire) {
        let now = Instant::now();
        if now.duration_since(last_memory) >= Duration::from_millis(100) {
            stats.memory();
            last_memory = now;
        }
        if cancel && stats.cancel_at.is_none() {
            if let Some((scope, total)) = profile {
                // One scoped snapshot and claim: partial byte delta belongs
                // to the exact outstanding attempt, including on fallback.
                let (decision, observed, decided_at) = scope.observe_cancel(
                    total,
                    || progress.bytes.load(Ordering::Relaxed),
                    |observed, seen, qualified| {
                        // Timestamp after the snapshot, not before sampling
                        // memory or acquiring the scoped-state mutex.
                        let at = Instant::now();
                        let decision = gate.poll(
                            at.duration_since(started),
                            ended.load(Ordering::Acquire),
                            seen,
                            qualified,
                        );
                        ((decision, observed, at),
                         decision == profile_cancel_gate::Decision::ReportedProgress)
                    },
                );
                if decision.trigger().is_some() && !ended.load(Ordering::Acquire) {
                    // Same real cancel request as ordinary tracked operations.
                    // Check its actual timestamp too: neither an overdue sample
                    // nor a scheduling delay after the sample may qualify.
                    // A late API return still cannot pass without the matching
                    // native callback and zero-success proof.
                    progress.request_cancel();
                    let requested = progress.cancelled_at()
                        .and_then(|at| at.checked_duration_since(started));
                    let confirmed = gate.confirm_request(decision, requested);
                    // Keep a conservative latency boundary at the sample,
                    // not a later timestamp that could undercount the delay.
                    stats.cancel_at = Some(decided_at);
                    stats.cancel_progress_bytes = Some(observed);
                    stats.cancellation_trigger = confirmed.trigger();
                }
            } else {
                // Ordinary smoke cancellation retains its exact original
                // 750 ms fallback and work/byte criterion.
                let reporting = progress.work().done > 0
                    || progress.bytes.load(Ordering::Relaxed) > 0;
                if reporting || now.duration_since(started) >= Duration::from_millis(750) {
                    stats.cancel_at = Some(now);
                    stats.cancel_progress_bytes = None;
                    stats.cancellation_trigger = Some(if reporting { "reported_progress" } else { "preparation_deadline" });
                    progress.request_cancel();
                }
            }
        }
        std::thread::park_timeout(Duration::from_millis(if cancel { 10 } else { 100 }));
    }
    stats.memory();
    stats
}

#[test]
#[ignore = "explicit disposable Windows VM transfer benchmark; never run in ordinary CI"]
#[expect(clippy::print_stdout, reason = "benchmark emits one machine-readable result")]
fn measure_disposable_transfer() {
    let (source, dest, bytes, files) = fixture();
    let backend = std::env::var("ARKE_BENCH_ENGINE").expect("benchmark backend");
    let mode = std::env::var("ARKE_BENCH_MODE").expect("benchmark mode");
    assert!(matches!(backend.as_str(), "arke" | "ifileoperation"));
    assert!(matches!(mode.as_str(), "copy" | "cancel"));
    let cancel = mode == "cancel";
    assert!(!cancel || backend == "arke", "native API cancellation not compared to UI");
    let progress = Arc::new(OpProgress::default());
    let ended = AtomicBool::new(false);
    // One benchmark process: default app fast-copy setting, no persisted settings.
    crate::windows::fast_copy::set_enabled(true);
    let before = cpu_ticks();
    let started = Instant::now();
    let (result, end, stats) = std::thread::scope(|scope| {
        let sampler = scope.spawn(|| sample(started, &ended, &progress, cancel, None));
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            if backend == "arke" {
                perform_tracked(
                    &FileOp::Copy { sources: vec![source], dest },
                    None,
                    &progress,
                ).0
            } else {
                native_copy(&source, &dest)
            }
        }));
        let end = Instant::now();
        ended.store(true, Ordering::Release);
        sampler.thread().unpark();
        let stats = sampler.join().expect("sampler");
        (result.unwrap_or_else(|err| std::panic::resume_unwind(err)), end, stats)
    });
    let cpu = before.zip(cpu_ticks()).map(|(a, b)| b.saturating_sub(a) as f64 / 10_000_000.0);
    let (outcome, error) = match result {
        Ok(OpOutcome::Done) => ("done", None),
        Ok(OpOutcome::Cancelled) => ("cancelled", None),
        Err(e) => ("error", Some(e.to_string())),
    };
    let cancel_latency = stats.cancel_at.filter(|&at| at <= end)
        .map(|at| end.duration_since(at).as_secs_f64());
    // The Python supervisor independently checks file set and SHA-256 after timing.
    // Do not mutate or remove any fixture here: only its exact owning supervisor cleans it.
    println!("ARKE_TRANSFER_BENCH_V1 {}", json!({
        "schema": 1,
        "backend": backend,
        "mode": mode,
        "outcome": outcome,
        "error": error,
        "elapsed_seconds": end.duration_since(started).as_secs_f64(),
        "bytes": bytes,
        "files": files,
        "cpu_seconds": cpu,
        "sampled_peak_working_set_bytes": stats.peak_working,
        "sampled_peak_commit_bytes": stats.peak_commit,
        "cancel_latency_seconds": cancel_latency,
        "cancel_trigger": stats.cancellation_trigger,
        "engine_paths": progress.log.paths(),
    }));
}
