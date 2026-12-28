# Review-only NTFS buffer-policy profiling experiment (source only)

The validated hosted smoke [52202559516](https://github.com/Priest0802/Arke-Priest/actions/runs/52202559516)
observed 512 MiB candidate 3.3891 s, exact upstream 3.0283 s, native
IFileOperation proxy 0.3691 s, one matched sample. All nine copies passed
checksums and exact inventories. Scratch was independently verified NTFS.
Small/mixed were promising; none establishes a release result. See
the separate preserved large-file source review for evidence and caveats.

This is a **local-only incremental test harness**, no product optimization,
no hosted workflow changes, no deployment. Rust Windows compilation, real
transfers and cancellation remain future approval gates. The product continues
to use unchanged CopyFile2 flags, overwrite avoidance, progress, cancellation,
pause and retry rules. All additions to fast_copy's actual policy/call path
are `#[cfg(test)]`; the experiment has no persisted setting, API option or
production entrypoint. The regular smoke remains opt-in and unchanged when not
using the explicit profile arm.

## Exact isolated experiment

- Build the same complete reviewed profiling harness patch over candidate
  2de1f609ef5d36c3f3476fec4f1af8c7a0a2aa29 and exact upstream
  cbfdc017cd677908ac17f17ef2affb103f664a15 in separate clean source checkouts.
  The patch includes existing framing-corrected common smoke source plus
  only profiling additions. Confirm pinned Rust 1.100.0 and locked metadata;
  build both native release platform tests, no release/installer package,
  compare exact binary hashes and run the new fake-path Rust scope test.
  Existing candidate/upstream fast_copy.rs blobs match at baseline.
- Disposable interactive Windows x64 VM, standard non-elevated token, verified
  local fixed NTFS volume under dedicated TEMP, at least 8 GiB free. No
  NAS, OneDrive, SMB, removable, existing personal files, external network
  path, elevated launch, Defender/cache/registry/policy changes. User-facing
  GUI comparison is later, separate. The driver refuses other volumes or
  absent double opt-in before generating fixtures; the ignored Rust test
  independently checks exact scratch ownership, non-elevation, same NTFS
  volume, ordinary plain single source and expected bytes/name.
- Test-only scope matches **only the exact generated source and absent
  destination leaf** in normalized ordinary DOS form. An unrelated operation
  cannot receive the override. It records whether the existing policy would
  request NO_BUFFERING; buffered arm removes only that flag, never
  FAIL_IF_EXISTS, metadata or other flags. Actual CopyFile2 call and success
  counters are collected after each API return, plus optional fallback
  count. A successful call carrying a flag is evidence of the flag passed,
  **not actual physical I/O or storage cache behavior**. Native direct
  IFileOperation supplies no CopyFile2 flag claim. Empty/mismatched counters,
  unexpected engine fallback, failed integrity or inconsistent policy halt
  the comparison; no fabricated rows. Test-only cancellation callback counts
  prove the same scoped attempt observed the existing cancel bit and returned
  CANCEL; they never change that return, add delay, or alter product behavior.
  Keep scope/callback/cancel behavior
  intact; no per-chunk logging or retry beyond the actual existing policy.
- Same tracked API-return timer and process-only CPU/memory sampler as smoke.
  After API return/sampling ends, validate exact landed single-file shape
  in the freshly owned destination; open only that generated destination
  file (no reparse traversal at final leaf), verify handle metadata, then
  Rust File::sync_all (Windows FlushFileBuffers). Measure only file-open +
  flush interval separately and report API+flush **sum of two measured
  intervals** (not end-to-end wall across validation/sampler operations).
  Apply identical boundary to all five arms. No file content rewritten,
  source data generation outside copy timer, no drive/volume/global flush,
  no cache eviction, no forced cold-cache claim, no power-loss durability
  guarantee. A faster cached return with comparable copy+flush time is
  not faster persistent storage. Independent full source/destination SHA,
  exact inventory and cleanup outside timer as before. Failed or timed-out
  synthetic fixtures retained for VM disposal; do not recursively clean.
- Each size has exactly one generated file (255, 256, 257, 512, 1024 MiB).
  Five arms: candidate existing/buffered, upstream existing/buffered,
  native IFileOperation API proxy from candidate binary. Same bytes/seed,
  separate fresh fixture per arm. One size/cache regime per invocation,
  no concurrent trials. As-generated and pre-read are both cache-affected,
  not cold. Every completed 20-repetition group rotates all five arms,
  each occupies first position exactly four times, with matching manifest
  checks. Report paired ratios/deltas, marginal p50/p95, relative MAD and aggregated actual flags for API-return/flush/sum;
  one repetition classified SMOKE_ONLY, matched diagnostic still review
  required, not a release claim. Native API proxy is not Explorer GUI.

## Future reviewed run sequence (not executed tonight)

1. Validate source/build and exact discovery under standard account; run
   the pure fake-path Rust scope test and all portable tests. Prove the
   ignored profile test appears once in both test binaries. No timing yet.
2. Cancellation tier at 512 or 1024 MiB first: four arms, both policies
   on both builds, 1 attempt each. Require explicit Cancelled, correct
   exact one-file destination absence/unmodified source and latency within the existing 3 s
   provisional investigation bound, and reported partial file bytes increasing
   during an outstanding exact scoped CopyFile2 attempt (not directory/plan
   progress or stale fallback bytes). The proposed test-only two-phase gate
   observes an exact scoped attempt within 15 s of operation start, then
   qualifying partial progress within 15 s of first observation, absolute
   30 s ceiling with no fallback reset. Overdue samples/actual request
   timestamps, preparation/progress deadline or completed-before-cancel are
   inconclusive; the ordinary smoke remains 750 ms. Verify exact
   requested/removed/attempted flags, exactly one checked begun/returned
   native API attempt (no fallback), zero successful API calls, and one or
   two valid native CANCEL responses in that one exact claimed attempt/context,
   with zero unmatched, unsupported-dense, invalid, overflow or lifecycle
   errors. Direct run 52328479232 observed two matching responses per one
   direct attempt and typed REQUEST_ABORTED; the bound 1..2 is diagnostic,
   not a universal Windows cardinality guarantee or proof of the earlier
   engine failure. Require the exact claimed actual native HRESULT class
   ERROR_REQUEST_ABORTED, not aggregate Cancelled, success or another error;
   no destination flush or performance comparison in this
   tier. Completion before cancellation or either deadline cancel is
   inconclusive and stops, not retried or called successful. Separate GUI
   pause/resume and overwrite/ACL/timestamp/stream regression gates remain.
3. Smoke tier one matched five-arm repetition at 255/256/257 MiB, then
   512/1024 if all prior checks pass. One invocation each, 30-min hard
   suite bound; no arbitrary sizes or retries. Stop on first fault.
4. Matched tier 20 repetitions per size/cache if separately reviewed;
   100 sequential trials per suite, up to 120-min suite bound, each child
   max 180 s including flush. The API and flush time are from distinct
   intervals. Only one fixture pair at a time, <=1 GiB each, 1 GiB
   free-space cushion per trial and >=8 GiB at session start. External
   VM/job hard timeout mandatory for a blocking filesystem/COM driver
   or killed child; keep failed scratch and discard VM. No profiling
   timer introduced in ordinary app/CI.
5. Regression suite run the existing ordinary smoke harness for small and
   mixed, then full matched 20-trial comparison, cancellation/pause and
   safe conflict/metadata tests on both builds. Keep threshold policy
   unchanged until both equivalent completion boundaries and cache pressure,
   exact correctness, cancellation and small/mixed tail performance are
   assessed. Separate authorized profiling of filesystem/OS I/O counters
   later; no raw path traces published.

Example commands in the disposable VM only, using exact inspected executable
paths from separate locked release builds:

```powershell
cargo +1.100.0 test --locked --release -p arke-platform --lib --no-run
# On each build: verify exact discovery, no test execution:
& 'C:\vm-code\candidate\target\release\deps\arke_platform-<hash>.exe' --list --ignored --exact windows::fileops::transfer_bench::buffer_profile::measure_buffer_policy
$env:ARKE_BENCH_DISPOSABLE_VM = 'YES'
$env:ARKE_BENCH_BUFFER_PROFILE = 'YES'
python tools/transfer_buffer_profile.py --candidate-exe 'C:\vm-code\candidate\target\release\deps\arke_platform-<hash>.exe' --baseline-exe 'C:\vm-code\upstream\target\release\deps\arke_platform-<hash>.exe' --tier cancel --size 1024 --cache as-generated --deadline-min 30
# Only if prior reviewed correctness/cancel stage passes:
python tools/transfer_buffer_profile.py --candidate-exe 'C:\vm-code\candidate\target\release\deps\arke_platform-<hash>.exe' --baseline-exe 'C:\vm-code\upstream\target\release\deps\arke_platform-<hash>.exe' --tier smoke --size 256 --cache as-generated --deadline-min 30
# Later separately reviewed matched run, size/cache explicitly selected:
python tools/transfer_buffer_profile.py --candidate-exe 'C:\vm-code\candidate\target\release\deps\arke_platform-<hash>.exe' --baseline-exe 'C:\vm-code\upstream\target\release\deps\arke_platform-<hash>.exe' --tier matched --size 512 --cache pre-read --deadline-min 120
Remove-Item Env:ARKE_BENCH_BUFFER_PROFILE
Remove-Item Env:ARKE_BENCH_DISPOSABLE_VM
```
The driver records exact binary hashes, candidate/upstream source parent IDs,
size, regime, policy counters, source manifests and matched summaries in its
unique synthetic session. Failed raw logs/paths are for private disposable
scratch only. Existing hosted workflow is deliberately unchanged and does
not support/publish these new experimental results. Future publishing must
use independently validated, allowlisted evidence like the prior smoke.
Never upload executables, raw errors, secrets or fixture file data.

## Local verification limits

`python -m unittest discover -s tools -p test_transfer_buffer_profile.py -v`
tests pure opt-in/profile policy counts, threshold shapes, exact test framing,
flush/cancel guards, balanced schedules, manifest mismatch, incomplete/failure
refusal and paired aggregation. Original benchmark portable tests remain
unchanged. Windows-specific Rust scope test uses fake Windows path strings
only; native compilation and real timing are not performed in this source-only
step. Obtain review and verify actual native compilation before any benchmark.
