# Transfer-engine benchmark: reviewed pilot proposal (not a release)

**Scope:** source-only test tooling for the general Arke-Priest base
`2de1f609ef5d36c3f3476fec4f1af8c7a0a2aa29`, with upstream comparison
`cbfdc017cd677908ac17f17ef2affb103f664a15` (Arke v0.15.1).
Based on Arke, copyright (C) 2026 Koimsurai, AGPL-3.0-only; see NOTICE.
This adds an **ignored** Windows platform test and a Python 3.10+ standard-library
runner. It makes no change to the application's normal operation, dependencies,
installer, portable CI or release process. No performance result is established
until the engine test is run and reviewed in a disposable Windows VM.

## What is tested

| Workload | Generated files | Data |
| --- | ---: | ---: |
| Large | 1 | 512 MiB, crosses the current fast-copy 256 MiB unbuffered threshold |
| Small | 8,192 in 128 directories | 32 MiB, each file 4 KiB |
| Mixed | 2,185 across nested directories | 344 MiB, 4 KiB/128 KiB/8 MiB/256 MiB files |
| Cancel | 2 | 1,664 MiB, separate responsiveness trial |

Every matched repetition generates the same seeded pseudorandom byte stream,
file names and sizes in a new, empty fixture on the **same local fixed volume**.
Content is generated with bounded 1 MiB buffers, not sparse zero-filled files.
No user files are read or copied. Source generation, optional pre-read, hashes,
verification and cleanup are outside the copy timer. Per-file SHA-256, lengths
and exact relative file/directory inventory are compared afterward, including
the source to catch unintended mutation. A canonical manifest digest identifies
matched data. Plain files/folders only: no symlinks, junctions, alternate streams,
ACL, compression-state or timestamp preservation assertions in this speed test;
those belong in separate functional regressions.

Three comparisons within each matched group, with rotated execution order:

1. **Candidate app transfer engine:** the real Windows platform
   `perform_tracked(FileOp::Copy)` route with app-default fast copy enabled.
   Its actual progress/log route(s) are recorded; fallback to the native engine
   is allowed and must be visible, not falsely labeled as a fast-copy success.
2. **Upstream baseline app engine:** identical benchmark patch, workload,
   settings and VM, compiled from the verified upstream base.
3. **Native IFileOperation API proxy:** direct Windows Shell `IFileOperation`
   `CopyItem`/ `PerformOperations` on the same generated source and empty target
   in the candidate test binary. Explorer uses this Windows copy engine,
   but this is **not Explorer UI** and has no app queue/name-conflict preflight.
   It is a useful engine reference, not proof of UI speed superiority.

The same-volume copy test is intentional. Same-volume move is generally
metadata/rename, not comparable to byte throughput. A separately reviewed
second VM with two disposable local volumes can test cross-volume copy/move
using equal data and separate drive pairs; this first harness refuses that
scope and never uses a NAS, phone, OneDrive, USB device or production folders.

## Preconditions and exact run procedure (later, after approval)

- Dedicated Windows x64 VM or isolated hosted Windows runner only; no production PC.
  Prefer a fresh snapshot and local NTFS fixed virtual disk with at least 8 GiB
  free. Run without elevation; do not disable Defender, change cache settings,
  install shell takeover, run the application, or use real customer files.
  Record Windows build, VM/hypervisor/CPU/RAM, virtual disk type, file system,
  free space and storage controller before comparing. Keep those constant.
- Apply the **same source-only patch** to separate clean candidate and upstream
  checkouts at the exact commits above (or a separately approved candidate).
  Verify `git rev-parse HEAD` before applying and `git diff --check` afterward.
  Preserve `Cargo.lock`, pinned Rust 1.100.0 and identical release build settings.
  The patch is benchmark scaffolding, not a product feature. Build no installer,
  sign no binaries, and do not publish compiled artifacts.
- Build the benchmark test binary in both checkouts using the pinned official toolchain.
  `cargo +1.100.0 test --locked --release -p arke-platform --lib --no-run`
  yields the exact test executable path (typically
  `target\release\deps\arke_platform-<hash>.exe`).
  Do not run the complete test suite for speed measurements; other tests would
  compete and modify the in-process engine configuration. Keep both executables
  separate, and retain the code-base SHAs and harness-patch SHA-256 alongside
  their binary SHA-256 values. The runner records actual binary SHA-256 values.
- **Explicit VM-only opt-in:** in a PowerShell opened in the disposable VM:

  ```powershell
  $env:ARKE_BENCH_DISPOSABLE_VM = 'YES'
  python tools\transfer_benchmark.py run --candidate-exe 'C:\vm-code\candidate\target\release\deps\arke_platform-<hash>.exe' --baseline-exe 'C:\vm-code\upstream\target\release\deps\arke_platform-<hash>.exe' --candidate-commit 2de1f609ef5d36c3f3476fec4f1af8c7a0a2aa29 --baseline-commit cbfdc017cd677908ac17f17ef2affb103f664a15 --workload all --cache both --repeats 5 --cancel-trials 1 --deadline-min 45
  Remove-Item Env:ARKE_BENCH_DISPOSABLE_VM
  ```

  Substitute the exact inspected executable paths (no wildcard expansion).
  Five matched repetitions are smoke calibration only. For a release gate,
  run each workload/cache regime with `--repeats 20`, deadline up to 120
  minutes, and review the complete results. First run one workload with 1
  repeat to validate setup; never infer a speed target from one data point.
  The code refuses non-Windows execution, non-fixed TEMP volumes, invalid
  fixture markers, unexpected paths/reparse points, nonempty destinations
  and sizes over 2 GiB or 10,000 files. Disk reserve is checked both before
  source generation and immediately before copy.

Every trial runs the ignored test in a **new benchmark process**. It cannot
affect an active Explorer/app installation. The runner creates an exclusive
session under the VM's local TEMP directory, with unique trial subdirectories
and nonce markers. It validates the exact source/destination ownership and
explicit plain paths in the child. It writes only its own synthetic files and
logs. On successful verification it removes only its validated trial's
known tree; it preserves the session result/logs. On failure or timeout it
retains only that synthetic trial for review and stops the suite. The
180-second per-trial process timeout terminates only the exact benchmark
child, not Explorer, another service or unrelated process. Do not immediately
delete a timed-out COM fixture: Windows may still be unwinding I/O. Review or
discard the disposable VM. Suite deadline and file limits bound normal work;
one kernel/file-system call can still block setup, verification, or cleanup,
so a dedicated outside VM/CI job timeout is the final safety boundary.
No deletion of real/non-benchmark data is a benchmark action.

## Metrics and interpretation

- Monotonic wall time (seconds) measures the complete platform copy call,
  including setup/fast-path selection, not data creation, compilation,
  checksum verification, or GUI. Throughput is logical MiB/s and files/s,
  not raw disk-device throughput or guaranteed sustained writes.
- Process CPU seconds are the Windows current-process user + kernel time
  delta. Working set and commit are sampled approximately every 100 ms during
  the transfer, including endpoints. These are process-only observations, not
  system-wide CPU, disk cache, kernel workers, or any separate COM process;
  `null` means unavailable. Record VM resource pressure and disk variability.
- Report p50 wall time and nearest-rank p95 per workload/cache/engine, median
  throughput and files/s, lower-tail p05 throughput (not high p95 throughput),
  sample count, median absolute deviation divided by
  median, and sampled CPU/memory summaries. All trials remain visible.
  Each exact matched manifest/byte/file-count pair also contributes its
  elapsed ratio candidate/reference and elapsed delta candidate minus reference.
  Report the median paired ratio, median delta, and elapsed reduction
  100 × (1 − median paired ratio). The ratio of marginal p50s and p95s
  is a different statistic and remains separately reported.
  With fewer than 20 observations p95 is descriptive only; five samples
  often make p95 the maximum. Do not average or silently drop failed trials.
- **Cache regimes:** as-generated = uncontrolled, not cold (writes and
  metadata checks already touch data). Pre-read = full source SHA-256 pass
  immediately before copying, an intentionally warmed *source*. Neither
  guarantees cache contents; do not flush cache, reboot between trials, or
  alter Defender. Rotate order across candidate/upstream/native to reduce
  ordering bias. An actual cold-cache VM snapshot/restart study would be a
  separate experiment, never called cold on these numbers.
- Cancellation: perform separate matched candidate and upstream trials,
  request cancellation once as soon as counters report transfer progress
  (10 ms poll), or after 750 ms while preparing if nothing yet reported.
  Record trigger type and time from request to engine return. Confirm
  explicit cancelled result, unmodified source, only expected target files,
  all complete files correct, partial files matching a source prefix.
  Completing before cancellation is **inconclusive**, never a false pass.
  Three-second latency is a provisional investigation threshold consistent
  with current cancel responsiveness expectations, not a promise that every
  Windows filesystem driver can be interrupted. No cancellation comparison
  with raw native API is claimed. This test does not exercise app UI
  responsiveness or the user-facing no-progress indicator.

### Required correctness and no-material-regression gate (calibrate margins first)

All copy trials must complete and pass exact file set, byte count and SHA-256.
Any corruption, missing/extra items, source mutation, unhandled exception or
timeout blocks release pending diagnosis. Cancellation must have at least one
genuinely interrupted, integrity-safe run per engine, with delayed cancel
investigated. For each comparable group, provisional maximum investigation margins, not performance promises:

- Candidate / upstream p50 elapsed ratio ≤ **1.10**, p95 ≤ **1.25**.
- Candidate / native API proxy p50 elapsed ratio ≤ **1.15**, p95 ≤ **1.30**.
- Use at least 20 matched, completed repetitions; robust noise above 15%
  relative MAD triggers re-test in a quieter comparable environment.
- A performance threshold miss is an investigation/retest gate, not proof
  of a regression from one VM measurement. CPU/commit/working-set deltas and
  tail latencies are diagnostic; investigate material repeatable increases
  (e.g., >25% or >64 MiB memory), not fabricated guarantees. Results are
  hardware/filesystem/security-software dependent. Repeatable material
  regression must be corrected or explicitly reviewed before any release;
  passing these margins does not establish a speed advantage.

### Separate performance ambition

Aim for at least **25% lower elapsed time** on both small-file and mixed-file
copies where achievable, versus the native IFileOperation proxy: median paired
elapsed ratio ≤0.75, marginal p50 elapsed ratio ≤0.75, and marginal p95 elapsed
ratio ≤1.00 (no tail regression). Do not interpret 25% less elapsed time as a
25% throughput increase. This is an engineering target, **not** the baseline
correctness/no-material-regression gate, nor a claimed existing result.
Large-file copies may already be limited by the storage path. A target miss
means optimize or revise the claim, not fabricate superiority; measured
results and configuration must be published before asserting any advantage.

Before distribution, compare actual Windows Explorer UI and actual candidate
application UI in a separate disposable GUI VM with the same fixtures,
locations and operation type, no takeover initially. Measure user click to
visible completion, operation-center progress, pause/resume/cancel under
load, and keyboard/window responsiveness, including neutral no-progress
status on a controlled stalled case. Capture synchronized wall-time and
integrity evidence. Explorer API proxy results must never be marketed as
actual Explorer UI measurements.

## Hosted smoke calibration (separate reviewed CI branch)

The dedicated, exact-fork-branch workflow uses a fresh hosted Windows x64
runner; checkout and build provenance, locked metadata and Rust version,
test discovery and source-only diagnostic logs are recorded. This does not
install or run Arke itself, publish binaries or modify portable CI. The first
calibration is exactly one repetition for each of the three copy workloads,
as-generated cache, with rotated engine order across workloads, no cancel
trials. The runner checks its **default token** before timing; if elevated or
unknown, compile and discover the ignored test only, and record a clear
SKIPPED timing result. Do not elevate, create a lower-privilege account, change
privileges, or weaken the non-admin requirement to force a timing result.
The supervisor independently refuses an elevated process token. Successful
non-admin hosted smoke timings are diagnostic only (one sample per group,
no performance gate), not an actual Explorer UI comparison. Final gates
remain the non-admin disposable interactive Windows VM and actual GUI tests.

## Source-only validation

Run the portable supervisor unit tests on Linux or Windows without executing
any benchmark child: `python -m unittest discover -s tools -p test_transfer_benchmark.py -v`.
These check fixture bounds, deterministic hashes, exact inventories,
link/refusal and ownership checks, cleanup boundaries, timeout preservation
with a fake child, schedule rotation and threshold calculations.
Native Rust test compilation and measurements require the separately approved
Windows test step; no timing or throughput values have been generated here.
