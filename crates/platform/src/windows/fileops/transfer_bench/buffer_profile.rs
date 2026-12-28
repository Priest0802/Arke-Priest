// Copyright (C) 2026 Koimsurai
// SPDX-License-Identifier: AGPL-3.0-only
// Additional terms under section 7 of the license: see NOTICE.

// Separate experimental ignored test; original transfer smoke is unchanged.
use std::fs::{self, OpenOptions};
use std::mem::size_of;
use std::os::windows::fs::{MetadataExt, OpenOptionsExt};
use std::path::Path;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Instant;

use serde_json::json;
use windows::Win32::Foundation::HANDLE;
use windows::Win32::Security::{GetTokenInformation, TOKEN_ELEVATION, TOKEN_QUERY, TokenElevation};
use windows::Win32::Storage::FileSystem::{FILE_FLAG_OPEN_REPARSE_POINT, GetVolumeInformationW};
use windows::Win32::System::Threading::{GetCurrentProcess, OpenProcessToken};
use windows::core::{HSTRING, Owned};

use super::{cpu_ticks, fixture, native_copy, plain, sample};
use crate::types::{FileOp, OpOutcome, OpProgress};
use crate::windows::fast_copy::{self, buffer_profile as policy};

const MIB: u64 = 1 << 20;
const SIZES: [u64; 5] = [255, 256, 257, 512, 1024];

/// Query failures are refusal, not an assumption of non-elevation.
fn non_elevated() -> bool {
    // SAFETY: current process pseudo handle needs no close.
    let process = unsafe { GetCurrentProcess() };
    let mut token = HANDLE::default();
    // SAFETY: process is valid and token is a valid writable output.
    if unsafe { OpenProcessToken(process, TOKEN_QUERY, &raw mut token) }.is_err() {
        return false;
    }
    // SAFETY: OpenProcessToken returned a uniquely owned handle.
    let token = unsafe { Owned::new(token) };
    let mut elevation = TOKEN_ELEVATION::default();
    let mut size = 0u32;
    // SAFETY: exact structure and output length are valid for this call.
    let queried = unsafe {
        GetTokenInformation(
            *token,
            TokenElevation,
            Some((&raw mut elevation).cast()),
            size_of::<TOKEN_ELEVATION>() as u32,
            &raw mut size,
        )
    };
    queried.is_ok() && size == size_of::<TOKEN_ELEVATION>() as u32
        && elevation.TokenIsElevated == 0
}

fn same_ntfs(source: &Path, dest: &Path) -> bool {
    let (Some(src), Some(dst)) = (fast_copy::volume_root(source), fast_copy::volume_root(dest))
    else {
        return false;
    };
    if src != dst {
        return false;
    }
    let root = HSTRING::from(src.as_os_str());
    let mut name = [0u16; 32];
    // SAFETY: wide string and buffer are valid for the call.
    let read = unsafe { GetVolumeInformationW(&root, None, None, None, None, Some(&mut name)) };
    read.is_ok()
        && name.iter().position(|&c| c == 0).is_some_and(|len| {
            String::from_utf16_lossy(&name[..len]).eq_ignore_ascii_case("NTFS")
        })
}

/// Only the generated exact file, under the already-verified empty destination.
/// Validate shape before touching the file. Measure open + sync_all only,
/// separately from API return, and never issue a volume-wide/cache flush.
fn flush_owned(dest: &Path, name: &str, bytes: u64) -> f64 {
    assert!(plain(dest).is_dir());
    assert_eq!(fs::read_dir(dest).expect("owned destination").count(), 1);
    let landed = dest.join("source");
    assert!(plain(&landed).is_dir());
    assert_eq!(fs::read_dir(&landed).expect("owned destination folder").count(), 1);
    let path = landed.join(name);
    let metadata = plain(&path);
    assert!(metadata.is_file() && metadata.len() == bytes);
    let started = Instant::now();
    let file = OpenOptions::new()
        .write(true)
        .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT.0)
        .open(path)
        .expect("owned file open");
    let opened = file.metadata().expect("owned file handle metadata");
    assert!(opened.is_file() && opened.len() == bytes && opened.file_attributes() & super::REPARSE == 0);
    file.sync_all().expect("owned file flush");
    let seconds = started.elapsed().as_secs_f64();
    drop(file);
    seconds
}

#[test]
#[ignore = "explicit non-elevated disposable NTFS buffer profile only"]
#[expect(clippy::print_stdout, reason = "benchmark emits one machine-readable result")]
fn measure_buffer_policy() {
    assert_eq!(
        std::env::var("ARKE_BENCH_BUFFER_PROFILE").as_deref(),
        Ok("YES"),
        "separate disposable profile opt-in required"
    );
    assert!(non_elevated(), "verified non-elevated token required");
    let (source, dest, bytes, files) = fixture();
    assert!(same_ntfs(&source, &dest), "same local NTFS volume required");
    assert!(files == 1 && bytes % MIB == 0 && SIZES.contains(&(bytes / MIB)));
    let name = format!("large-{}m.bin", bytes / MIB);
    assert_eq!(fs::read_dir(&source).expect("source").count(), 1);
    let src_file = source.join(&name);
    let meta = plain(&src_file);
    assert!(meta.is_file() && meta.len() == bytes);
    let dst_file = dest.join("source").join(&name);

    let requested = std::env::var("ARKE_BENCH_BUFFER_POLICY").expect("profile policy");
    let mode = std::env::var("ARKE_BENCH_MODE").expect("profile mode");
    assert!(matches!(mode.as_str(), "copy" | "cancel"));
    let cancel = mode == "cancel";
    assert!(matches!(requested.as_str(), "existing" | "buffered" | "native"));
    assert!(!cancel || requested != "native");
    let scope = (requested != "native").then(|| {
        policy::Scope::begin(&src_file, &dst_file, requested == "buffered")
    });
    let progress = Arc::new(OpProgress::default());
    let ended = AtomicBool::new(false);
    fast_copy::set_enabled(true);
    let before = cpu_ticks();
    let started = Instant::now();
    let (result, end, stats) = std::thread::scope(|threads| {
        let sampler = threads.spawn(|| sample(started, &ended, &progress, cancel, scope.as_ref().map(|scope| (scope, bytes))));
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            if requested == "native" {
                native_copy(&source, &dest)
            } else {
                super::super::perform_tracked(
                    &FileOp::Copy { sources: vec![source], dest: dest.clone() },
                    None,
                    &progress,
                ).0
            }
        }));
        let end = Instant::now();
        ended.store(true, Ordering::Release);
        sampler.thread().unpark();
        let stats = sampler.join().expect("sampler");
        (result.unwrap_or_else(|err| std::panic::resume_unwind(err)), end, stats)
    });
    let cpu = before.zip(cpu_ticks()).map(|(a, b)| b.saturating_sub(a) as f64 / 10_000_000.0);
    let counts = scope.as_ref().map(policy::Scope::counts);
    drop(scope);
    let (outcome, error) = match result {
        Ok(OpOutcome::Done) => ("done", None),
        Ok(OpOutcome::Cancelled) => ("cancelled", None),
        Err(e) => ("error", Some(e.to_string())),
    };
    // All file-operation timing and sampling ended before this optional flush.
    // Cancellation trials never flush or treat their elapsed time as speed.
    let flush = (outcome == "done" && !cancel).then(|| flush_owned(&dest, &name, bytes));
    let elapsed = end.duration_since(started).as_secs_f64();
    let cancel_latency = stats.cancel_at.filter(|&at| at <= end)
        .map(|at| end.duration_since(at).as_secs_f64());
    println!("ARKE_TRANSFER_BENCH_V1 {}", json!({
        "schema": 1,
        "backend": if requested == "native" { "ifileoperation" } else { "arke" },
        "mode": mode,
        "outcome": outcome,
        "error": error,
        "elapsed_seconds": elapsed,
        "bytes": bytes,
        "files": files,
        "cpu_seconds": cpu,
        "sampled_peak_working_set_bytes": stats.peak_working,
        "sampled_peak_commit_bytes": stats.peak_commit,
        "cancel_latency_seconds": cancel_latency,
        "cancel_trigger": stats.cancellation_trigger,
        "cancel_progress_bytes": stats.cancel_progress_bytes,
        "engine_paths": progress.log.paths(),
        "buffer_policy": requested,
        "copyfile2": counts,
        "flush_seconds": flush,
        "api_plus_flush_seconds": flush.map(|seconds| elapsed + seconds),
    }));
}

// Separate ignored native-contract experiment; same source/destination
// constraints, no ordinary profile metrics, no flush or throughput.
#[test]
#[ignore = "explicit non-elevated disposable coordinated native cancellation correctness only"]
#[expect(clippy::print_stdout, reason = "private fixed protocol result")]
fn measure_coordinated_cancel() {
    assert_eq!(std::env::var("ARKE_BENCH_COORDINATED_CANCEL").as_deref(), Ok("YES"));
    assert_eq!(std::env::var("ARKE_BENCH_BUFFER_PROFILE").as_deref(), Ok("YES"));
    assert_eq!(std::env::var("ARKE_BENCH_MODE").as_deref(), Ok("cancel"));
    assert_eq!(std::env::var("ARKE_BENCH_ENGINE").as_deref(), Ok("arke"));
    assert!(non_elevated(), "verified non-elevated token required");
    let (source, dest, bytes, files) = fixture();
    assert!(same_ntfs(&source, &dest), "same local NTFS volume required");
    assert!(files == 1 && bytes == 1024 * MIB);
    let src_file = source.join("large-1024m.bin");
    let dst_file = dest.join("source").join("large-1024m.bin");
    assert_eq!(fs::read_dir(&source).expect("source").count(), 1);
    let meta = plain(&src_file);
    assert!(meta.is_file() && meta.len() == bytes);
    let requested = std::env::var("ARKE_BENCH_BUFFER_POLICY").expect("profile policy");
    assert!(matches!(requested.as_str(), "existing" | "buffered"));
    let progress = Arc::new(OpProgress::default());
    fast_copy::set_enabled(true);
    let started = Instant::now();
    let scope = policy::Scope::begin_coordinated(&src_file, &dst_file, requested == "buffered", &progress, bytes, started);
    let (result, end) = std::thread::scope(|threads| {
        let requester = threads.spawn(|| scope.coordinate_request(&progress));
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            super::super::perform_tracked(
                &FileOp::Copy { sources: vec![source], dest: dest.clone() }, None, &progress,
            ).0
        }));
        let end = Instant::now();
        scope.coordinate_ended();
        requester.join().expect("coordinated requester");
        (result.unwrap_or_else(|err| std::panic::resume_unwind(err)), end)
    });
    let counts = scope.counts();
    let evidence = scope.coordination_record();
    drop(scope);
    let outcome = match result {
        Ok(OpOutcome::Done) => "done",
        Ok(OpOutcome::Cancelled) => "cancelled",
        Err(_) => "error",
    };
    let end_ns = u64::try_from(end.duration_since(started).as_nanos()).unwrap_or(u64::MAX);
    // Do not report ordinary timing/CPU/memory, raw errors or paths.
    // Private protocol includes conservative correctness clock evidence only.
    println!("ARKE_COORDINATED_CANCEL_V1 {}", json!({
        "schema": 1, "classification": "COORDINATED_NATIVE_CANCELLATION_ONLY",
        "backend": "arke", "mode": "coordinated_cancel", "outcome": outcome,
        "bytes": bytes, "files": files, "buffer_policy": requested,
        "engine_paths": progress.log.paths(), "copyfile2": counts,
        "coordination": evidence, "end_ns": end_ns,
    }));
}
