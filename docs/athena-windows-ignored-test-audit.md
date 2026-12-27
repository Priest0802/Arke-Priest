# Windows ignored-test gap audit (review only)

Candidate commit 2de1f609ef5d36c3f3476fec4f1af8c7a0a2aa29.
[Candidate hosted Windows run 52139033424](https://github.com/Priest0802/Arke-Priest/actions/runs/52139033424), job 161223364266: 5,584 passed, 10 slow, 93 skipped. Both binaries compiled, lockfile unchanged, evidence uploaded. [Evidence artifact 17989740459](https://github.com/Priest0802/Arke-Priest/actions/runs/52139033424/artifacts/17989740459) archive SHA256 verified against metadata (7116756cbe0dc1ec084f7d7a8b7718506ab48d75c9bfb082be8e67c67a475a45); its JUnit contains 5,584 cases, 0 failures/errors, but **does not emit ignored test elements**. Console summary counts 93, does not name them. [Process-isolated upstream baseline 52134824298](https://github.com/Priest0802/Arke-Priest/actions/runs/52134824298) passed 5,563, skipped 93; earlier non-isolated Cargo test had 5,383 passes/180 fails/93 ignored, all resolved by upstream nextest profile.

Exact source reconstruction: 95 unconditional ignore annotations + 2 conditional Windows ignores - 4 Linux-only tests = 93. App 17, core 22, platform 44, remote 9, indexd 1 match original runner per-crate ignores. Preflight runner list required to validate names independently. No tests dispatched or source annotations edited in this audit.

## Disposition matrix
| Code | Tests | Disposition | Scope |
|---|---:|---|---|
| H1 | 9 | Hosted focused synthetic/native read-only | Eight scratch fixtures + one conditional read-only USN metadata query. No global desktop state. |
| H2 | 20 | Hosted optional synthetic benchmarks/resource-heavy | Generated local data/in-memory benchmarks. Serial resource-budgeted lab job only; permanent purge limited to test-created scratch. Two list_speed tests parse generated WebDAV/FTP fixtures. |
| H3 | 2 | Hosted optional fixture-only shell launches | Creates own temp .cmd/.lnk; only invokes known fixture writing args.txt. Secondary scope, no ambient shell commands. |
| H4 | 2 | Hosted optional loopback throughput | Embedded 127.0.0.1 servers, literal fake auth, NoSecrets/NoHttp; repeated 256 MiB transfers, no external system. |
| F | 7 | Fixture-dependent, deferred | Explicit generated/approved fixtures required. Whole-drive default and absent-env no-ops must not masquerade as passing checks. Actual product signatures/assets required. |
| V1 | 18 | Live Recycle Bin, dedicated disposable VM | Real Bin metadata/state, priming and permanent matching-prefix cleanup even on nominal no-op tests. No production host. |
| V2 | 4 | Live global desktop/clipboard, VM only | Replaces clipboard/registers global input or sends actual Win+E. Dedicated interactive VM, no user session. |
| V3 | 10 | Native Shell/extensions/Explorer events, VM only | Requires Explorer or actual installed handlers; may load ambient extensions/invoke background command. Controlled fixture VM. |
| X | 6 | External network/accounts, deferred | External endpoints/proxy, writable UNC, trust/key/FTP account. Do not contact or supply credentials. |
| P | 5 | Cloud placeholder / physical MTP, deferred | Separate lab account/phone only; one restarts hardware via pnputil as admin, one deletes prior prefix matches. No user data. |
| U | 8 | Child harness entry points, not additional tests | Started by parent tests with special env/pipe protocol; standalone no-op, wait or intentional crash. Parent families passed. |
| L | 2 | Linux fixture semantics, not Windows tests | cfg_attr(windows, ignore); Linux path/backslash semantics. Separate portable Linux test. |
| **Total** | **93** | | |

## Safe additional verification plan

1. Keep the reviewed public, standard GitHub-hosted Windows x64 runner, read-only repository token, exact source/lockfile, Rust/Cargo 1.100.0 and hash-pinned nextest 0.9.154, CI profile, artifacts logs/JUnit/test-list/checksums/provenance only. No user machines, external endpoint or account credentials, paid/self-hosted runners, release/signing/publishing, binary distribution, elevation or system settings changes.
2. First list-only (no ignored test execution): `cargo +1.100.0 nextest list --locked --workspace --run-ignored only --message-format json`. Compare actual selected package/name list against all 93 source rows, using filter-match fields rather than total alone. If mismatch, stop. [Official list docs](https://nexte.st/docs/listing/) and [filtersets](https://nexte.st/docs/filtersets/).
3. H1 first phase: exactly eight synthetic fixture-scoped tests. Four preview cases use unique test-owned temp folders, real file watcher, simulated GPUI input and FakeShell. ZIP virtual-drop builds its own ZIP and stages extracted bytes; built-in ZipFolder native COM object (no actual clipboard). CopyFile2 cancellation uses a held oplock only on a generated file, releases after 15 seconds (test timeout >15s). Two default-verb queries use CMF_DEFAULTONLY and explicitly **do not invoke the verb**. Filter list first; only run if exact matched set is these eight and scratch environment is isolated.

```powershell
$filter = '(package(arke-app) & (test(=tests::live_preview_save::written_in_place) | test(=tests::live_preview_save::temp_file_renamed_over_it) | test(=tests::live_preview_save::word_rename_dance) | test(=tests::live_preview_save::replace_file_w) | test(=tests::virtual_drop::zip_folder_items_are_taken_like_a_drop))) | (package(arke-platform) & (test(=windows::fast_copy::tests::a_copy_stuck_opening_a_file_returns_once_cancelled) | test(=windows::open_together::tests::files_of_one_folder_have_one_default_command) | test(=windows::open_together::tests::files_in_different_folders_have_one_default_command)))'
cargo +1.100.0 nextest list --locked --workspace --run-ignored only -E $filter --message-format json
# STOP until matched names/count and fresh isolated runner are confirmed.
cargo +1.100.0 nextest run --locked --workspace --profile ci --run-ignored only --test-threads 1 -E $filter
```

4. Ninth H1 test separately: `package(arke-indexd) & test(=usn::tests::reads_the_journal_size_without_admin)` with existing NTFS C: journal and verified non-elevated token. Its journal_size uses FILE_READ_ATTRIBUTES and FSCTL_QUERY_USN_JOURNAL, metadata only; no journal records or modifications. Do not create journal or elevate if missing. Record capability gap.
5. H2/H3/H4 optional later, with exact reviewed per-job allowlists and resource safety. H2 includes 100k-file folder-size fixture, 2–4M fake index nodes, synthetic archive/ADS writes, purge-only test-created folders. Big-copy cancellation allocates 8 GiB; do not run absent ample scratch (unset ARKE_BIG_TO; must not target external volume). Unset ARKE_THUMB_BENCH_DIR or force unique test scratch. H3 only generated args.cmd under its own temp .lnk (do not invoke ambient commands). H4 server source binds 127.0.0.1:0 in testing.rs:335, testing_ftp.rs:147,289; local mock account only, repeated 256 MiB transfers. No active credentials, no external network. Benchmarks not hard thresholds in variable hosted hardware.
6. F requires controlled input: ARKE_SPLIT_DIR generated archive fixtures + src; ARKE_INDEX_BENCH_NAMES generated path-list (missing input returns success without measuring); ARKE_PHOTOS generated images; ARKE_LIST_DIR generated folder; ARKE_INDEX_ROOTS explicit unique scratch (default C: reads the whole drive, never run unguarded); ARKE_TEST_RELEASE_DIR/VERSION actual approved product signature set. Do not substitute upstream signed executables or invoke signing/publishing; normal throwaway-key tests cover verification logic, not release chain. A scratch-root run is not whole-drive verification.
7. Do not enable V1/V2/V3/X/P/U/L in hosted gate. V1 fast_recycle::test_support::Sandbox::new calls purge_leftovers and prime_bin, which moves a scratch item into real Bin and purges prior matching-prefix leftovers; Drop purges primed item. Bulk delete also purges previous matching temp folders. Upstream live-recycle exists, do not activate inherited workflow. Separate disposable Windows lab VM with unique test account, empty scratch, explicit scope and before/after manifests; no production. V2 actually writes system clipboard/sends Win+E/registers global hotkeys. V3 actual installed shell extensions and Explorer notifications; background_only_commands_run invokes a matched installed command (default Everything). Controlled clean interactive VM only. X can change external UNC/FTP paths, trust host keys, use proxy/download upstream; no external test or credentials. P requires OneDrive cloud placeholders or real phone lab; online-only recycle no-ops if env absent, not true pass; unplug test uses pnputil /restart-device as administrator; full MTP deletes earlier arke-live-/arke-step- prefix entries. Do not test on user phone or cloud account. U helpers can no-op/hang/crash unless parent starts them with handshakes; do not set helper env. L Linux only.
8. Record exact failures, prerequisites and selected/remaining counts. Don't disable ignores, loosen global gates, blanket-run ignored tests, or infer production readiness. No dispatch done here.

Parent helper evidence from candidate logs: crashlog::tests::a_panic_that_ends_the_process_leaves_its_lines_in_the_file; phone_host::tests::a_device_is_reached_through_the_host; platform::windows::overlay_host::tests::a_program_answers_for_each_item; shell_host::again::tests::what_was_learned_outlives_its_host/a_command_runs_though_its_host_is_gone; thumb_host::tests::a_host_process_answers; video_host::tests::a_failing_host_costs_only_its_video; windows::inuse::tests::names_the_process_that_locks_a_file; windows::process::tests::a_crash_reports_where_it_came_from. All pass. Their eight child entry points are not independent gaps.

## Exact 93-source-annotation roster

### H1 — Hosted focused synthetic/native read-only (9)

| Source at candidate | Function | Ignore annotation |
|---|---|---|
| `crates/app/src/tests/live_preview_save.rs:143` | `written_in_place` | `#[ignore = "real disk and watcher (a temp folder of its own)"]` |
| `crates/app/src/tests/live_preview_save.rs:149` | `temp_file_renamed_over_it` | `#[ignore = "real disk and watcher (a temp folder of its own)"]` |
| `crates/app/src/tests/live_preview_save.rs:155` | `word_rename_dance` | `#[ignore = "real disk and watcher (a temp folder of its own)"]` |
| `crates/app/src/tests/live_preview_save.rs:161` | `replace_file_w` | `#[ignore = "real disk and watcher (a temp folder of its own)"]` |
| `crates/app/src/tests/virtual_drop.rs:594` | `zip_folder_items_are_taken_like_a_drop` | `#[ignore = "uses File Explorer's zip folders"]` |
| `crates/indexd/src/usn.rs:814` | `reads_the_journal_size_without_admin` | `#[ignore = "real volume"]` |
| `crates/platform/src/windows/fast_copy.rs:3030` | `a_copy_stuck_opening_a_file_returns_once_cancelled` | `#[ignore = "depends on the Windows build's CopyFile2: run by hand"]` |
| `crates/platform/src/windows/open_together.rs:218` | `files_of_one_folder_have_one_default_command` | `#[ignore = "reads this machine's file associations; run by hand"]` |
| `crates/platform/src/windows/open_together.rs:235` | `files_in_different_folders_have_one_default_command` | `#[ignore = "reads this machine's file associations; run by hand"]` |

### H2 — Hosted optional synthetic benchmarks/resource-heavy (20)

| Source at candidate | Function | Ignore annotation |
|---|---|---|
| `crates/core/src/archive/tests/dates.rs:177` | `dates_cost_next_to_nothing` | `#[ignore = "benchmark; run manually"]` |
| `crates/core/src/archive/tests/motw.rs:246` | `marking_costs_one_write_per_file` | `#[ignore = "benchmark; run manually"]` |
| `crates/core/src/filter.rs:600` | `folder_filter_speed` | `#[ignore = "benchmark; run manually"]` |
| `crates/core/src/index/tests/speed.rs:17` | `folder_size_speed` | `#[ignore = "benchmark; run manually"]` |
| `crates/core/src/index/tests/speed.rs:326` | `index_speed` | `#[ignore = "benchmark; run manually"]` |
| `crates/core/src/index/tests/speed.rs:419` | `children_of_speed` | `#[ignore = "benchmark; run manually"]` |
| `crates/core/src/index/tests/speed.rs:465` | `merge_speed` | `#[ignore = "benchmark; run manually"]` |
| `crates/core/src/index/tests/speed.rs:544` | `typing_burst_speed` | `#[ignore = "benchmark; run manually"]` |
| `crates/core/src/index/tests/speed.rs:604` | `rank_speed` | `#[ignore = "benchmark; run manually"]` |
| `crates/core/src/name_words.rs:289` | `name_words_speed` | `#[ignore = "benchmark; run manually"]` |
| `crates/core/src/pdf_text.rs:672` | `search_speed` | `#[ignore = "benchmark; run manually"]` |
| `crates/core/src/search.rs:2364` | `content_search_benchmark` | `#[ignore = "benchmark"]` |
| `crates/core/src/sort.rs:1791` | `name_groups_speed` | `#[ignore = "benchmark; run manually"]` |
| `crates/core/src/thumb_cache.rs:1584` | `thumb_cache_disk_speed` | `#[ignore = "benchmark; run manually"]` |
| `crates/platform/src/windows/fast_copy.rs:2820` | `fast_copy_timing` | `#[ignore = "benchmark: writes 20,000 files to %TEMP%"]` |
| `crates/platform/src/windows/fileops/tests.rs:73` | `a_cancel_stops_in_the_middle_of_a_big_file` | `#[ignore = "copies a file of 8 GB until it is cancelled; run by hand"]` |
| `crates/platform/src/windows/purge.rs:620` | `purge_timing` | `#[ignore = "benchmark: writes 20,000 files to %TEMP%"]` |
| `crates/platform/src/windows/purge.rs:646` | `purge_tree_timing` | `#[ignore = "benchmark: writes 60,000 files in 6,000 folders to %TEMP%, three times"]` |
| `crates/remote/src/dav.rs:786` | `list_speed` | `#[ignore = "benchmark; run manually"]` |
| `crates/remote/src/ftp/listing.rs:652` | `list_speed` | `#[ignore = "benchmark; run manually"]` |

### H3 — Hosted optional fixture-only shell launches (2)

| Source at candidate | Function | Ignore annotation |
|---|---|---|
| `crates/platform/src/windows/fileops/drag.rs:1146` | `files_dropped_on_a_shortcut_reach_its_program` | `#[ignore = "starts cmd.exe through the shell; run by hand"]` |
| `crates/platform/src/windows/menu/one.rs:1090` | `a_file_sent_to_a_shortcut_reaches_its_program` | `#[ignore = "starts cmd.exe through the shell; run by hand"]` |

### H4 — Hosted optional loopback throughput (2)

| Source at candidate | Function | Ignore annotation |
|---|---|---|
| `crates/remote/src/live_tests.rs:922` | `sftp_speed` | `#[ignore = "benchmark; run manually"]` |
| `crates/remote/src/live_tests.rs:942` | `ftp_speed` | `#[ignore = "benchmark; run manually"]` |

### F — Fixture-dependent, deferred (7)

| Source at candidate | Function | Ignore annotation |
|---|---|---|
| `crates/app/src/update_sig.rs:187` | `live_release_is_signed` | `#[ignore = "needs a downloaded release"]` |
| `crates/core/src/archive/tests/split_sets.rs:325` | `real_sets_extract` | `#[ignore = "needs split archives made by other programs in ARKE_SPLIT_DIR"]` |
| `crates/core/src/index/tests/speed.rs:178` | `index_bench_from_paths` | `#[ignore = "benchmark; run manually"]` |
| `crates/core/src/index/tests/speed.rs:267` | `first_pass_crossover` | `#[ignore = "benchmark; run manually"]` |
| `crates/core/src/index/tests/speed.rs:708` | `real_drive_index` | `#[ignore = "benchmark; run manually (walks the whole local drive)"]` |
| `crates/core/src/thumbs.rs:1711` | `thumbnail_peak_memory` | `#[ignore = "benchmark: decodes a folder of photos of your own"]` |
| `crates/core/src/winfs.rs:1575` | `folder_listing_speed` | `#[ignore = "benchmark: lists the folder in ARKE_LIST_DIR"]` |

### V1 — Live Recycle Bin, dedicated disposable VM (18)

| Source at candidate | Function | Ignore annotation |
|---|---|---|
| `crates/app/src/tests/live_recycle.rs:69` | `delete_and_undo_through_arke_with_the_switch_on_and_off` | `#[ignore = "uses the real Recycle Bin (only this test's own temp items, restored at the end)"]` |
| `crates/platform/src/windows/fast_recycle.rs:2792` | `an_offline_file_is_left_to_the_engine` | `#[ignore = "uses the real Recycle Bin (only this test's own temp items, purged at the end)"]` |
| `crates/platform/src/windows/fast_recycle.rs:2846` | `records_match_what_windows_writes` | `#[ignore = "uses the real Recycle Bin (only this test's own temp items, purged at the end)"]` |
| `crates/platform/src/windows/fast_recycle.rs:2893` | `a_folder_goes_to_the_bin_and_comes_back` | `#[ignore = "uses the real Recycle Bin (only this test's own temp items, purged at the end)"]` |
| `crates/platform/src/windows/fast_recycle.rs:2937` | `a_folder_with_a_read_only_file_goes_to_the_bin_and_comes_back` | `#[ignore = "uses the real Recycle Bin (only this test's own temp items, purged at the end)"]` |
| `crates/platform/src/windows/fast_recycle.rs:3017` | `odd_names_end_up_like_windows_puts_them` | `#[ignore = "uses the real Recycle Bin (only this test's own temp items, purged at the end)"]` |
| `crates/platform/src/windows/fast_recycle.rs:3084` | `items_in_use_are_treated_like_the_engine_treats_them` | `#[ignore = "uses the real Recycle Bin (only this test's own temp items, purged at the end)"]` |
| `crates/platform/src/windows/fast_recycle.rs:3150` | `links_go_with_their_folder_and_their_targets_stay` | `#[ignore = "uses the real Recycle Bin (only this test's own temp items, purged at the end)"]` |
| `crates/platform/src/windows/fast_recycle.rs:3211` | `recorded_sizes_match_windows_for_streams_and_attributes` | `#[ignore = "uses the real Recycle Bin (only this test's own temp items, purged at the end)"]` |
| `crates/platform/src/windows/fast_recycle.rs:3250` | `long_paths_follow_the_engine` | `#[ignore = "uses the real Recycle Bin (only this test's own temp items, purged at the end)"]` |
| `crates/platform/src/windows/fast_recycle.rs:3296` | `many_at_once_each_get_their_own_place` | `#[ignore = "uses the real Recycle Bin (only this test's own temp items, purged at the end)"]` |
| `crates/platform/src/windows/fast_recycle.rs:3367` | `fast_recycle_timing` | `#[ignore = "benchmark: writes 20,000 files to %TEMP% and uses the Recycle Bin"]` |
| `crates/platform/src/windows/fast_recycle.rs:3420` | `loose_files_ask_about_the_bin_once` | `#[ignore = "uses the real Recycle Bin (only this test's own temp items, purged at the end)"]` |
| `crates/platform/src/windows/fast_recycle.rs:3440` | `cancel_stops_the_fast_path` | `#[ignore = "uses the real Recycle Bin (only this test's own temp items, purged at the end)"]` |
| `crates/platform/src/windows/fast_recycle.rs:3457` | `loose_files_timing` | `#[ignore = "benchmark: writes 20,000 files to %TEMP% and uses the Recycle Bin"]` |
| `crates/platform/src/windows/fast_recycle.rs:3488` | `everything_fits_timing` | `#[ignore = "benchmark: writes files to %TEMP% and uses the Recycle Bin"]` |
| `crates/platform/src/windows/fast_recycle.rs:3556` | `engine_loose_files_timing` | `#[ignore = "benchmark: uses the real Recycle Bin (only this test's own temp items, purged at the end)"]` |
| `crates/platform/src/windows/fileops/tests.rs:1506` | `bulk_delete_timing` | `#[ignore = "benchmark: writes 3 x 20,000 files to %TEMP% and uses the Recycle Bin"]` |

### V2 — Live global desktop/clipboard, VM only (4)

| Source at candidate | Function | Ignore annotation |
|---|---|---|
| `crates/app/src/platform/windows/remote_clip.rs:1518` | `remote_items_go_on_the_real_clipboard` | `#[ignore = "uses the real clipboard"]` |
| `crates/platform/src/windows/e_hook.rs:1160` | `live_hook_takes_win_e` | `#[ignore = "presses Win+E on the real desktop"]` |
| `crates/platform/src/windows/fileops/lazy_clipboard.rs:1155` | `own_files_are_read_while_another_program_holds_the_clipboard` | `#[ignore = "uses the system clipboard: run by hand"]` |
| `crates/platform/src/windows/hotkey.rs:129` | `live_registration_is_given_back_on_drop` | `#[ignore = "registers a global key on the real desktop"]` |

### V3 — Native Shell/extensions/Explorer events, VM only (10)

| Source at candidate | Function | Ignore annotation |
|---|---|---|
| `crates/platform/src/windows/folder_visit.rs:3050` | `a_real_update_of_the_folder_itself_hints` | `#[ignore = "uses the shell's change notifications, delivered by explorer.exe"]` |
| `crates/platform/src/windows/menu.rs:1841` | `the_whole_menu_doesnt_wait_for_send_to` | `#[ignore = "reads this machine's Windows menu; run by hand"]` |
| `crates/platform/src/windows/menu.rs:1907` | `prints_the_menu_with_verbs` | `#[ignore = "loads this machine's shell extensions; run by hand"]` |
| `crates/platform/src/windows/menu.rs:1948` | `background_only_commands_run` | `#[ignore = "needs a background-only shell command installed"]` |
| `crates/platform/src/windows/menu.rs:1974` | `give_access_to_lists_its_items` | `#[ignore = "loads this machine's shell extensions; run by hand"]` |
| `crates/platform/src/windows/menu.rs:2046` | `items_from_two_folders_get_one_menu` | `#[ignore = "reads this machine's Windows menu; run by hand"]` |
| `crates/platform/src/windows/menu/one.rs:941` | `this_machines_send_to_reads_quickly` | `#[ignore = "reads this machine's Send To; run by hand"]` |
| `crates/platform/src/windows/menu_parts.rs:569` | `menu_extension_timing` | `#[ignore = "loads this machine's shell extensions; run by hand"]` |
| `crates/platform/src/windows/menu_parts.rs:703` | `menu_thread_leftovers` | `#[ignore = "loads this machine's shell extensions; run by hand"]` |
| `crates/platform/src/windows/overlays.rs:478` | `notices_of_a_folder_are_heard` | `#[ignore = "uses the shell's change notifications, delivered by explorer.exe"]` |

### X — External network/accounts, deferred (6)

| Source at candidate | Function | Ignore annotation |
|---|---|---|
| `crates/app/src/update.rs:2362` | `live_channels` | `#[ignore = "network"]` |
| `crates/app/src/update.rs:2406` | `live_download_through_a_proxy` | `#[ignore = "network"]` |
| `crates/platform/src/windows/fast_copy.rs:2876` | `a_tree_copied_to_a_share_is_taken_whole_and_lands_as_it_was` | `#[ignore = "needs a share: set ARKE_TEST_SHARE to a writable UNC folder"]` |
| `crates/platform/src/windows/http.rs:269` | `reaches_github` | `#[ignore = "needs network"]` |
| `crates/remote/src/live_tests.rs:56` | `an_rsa_key_signs_in_to_openssh` | `#[ignore = "needs an OpenSSH server and a key it takes; run by hand"]` |
| `crates/remote/src/live_tests.rs:855` | `works_against_a_real_ftp_server` | `#[ignore = "needs an FTP server and an account on it; run by hand"]` |

### P — Cloud placeholder / physical MTP, deferred (5)

| Source at candidate | Function | Ignore annotation |
|---|---|---|
| `crates/app/src/platform/windows.rs:4359` | `files_in_onedrive_are_known_as_its` | `#[ignore = "needs a signed-in OneDrive and ARKE_LIVE_ONEDRIVE_FILE"]` |
| `crates/platform/src/windows/fast_recycle.rs:2810` | `a_real_online_only_file_is_left_to_the_engine` | `#[ignore = "needs a signed-in OneDrive and ARKE_LIVE_ONEDRIVE_FILE"]` |
| `crates/remote/src/live_tests.rs:1021` | `a_real_phone_lists_a_big_folder_and_goes_on` | `#[ignore = "needs a phone plugged in; run by hand"]` |
| `crates/remote/src/live_tests.rs:1065` | `a_real_phone_pulled_halfway_keeps_no_part` | `#[ignore = "needs a phone plugged in and an administrator; run by hand"]` |
| `crates/remote/src/live_tests.rs:1134` | `a_real_phone_takes_every_change` | `#[ignore = "needs a phone plugged in; run by hand"]` |

### U — Child harness entry points, not additional tests (8)

| Source at candidate | Function | Ignore annotation |
|---|---|---|
| `crates/app/src/crashlog.rs:515` | `child_ends_with_a_panic_in_a_callback` | `#[ignore = "started by a_panic_that_ends_the_process_leaves_its_lines_in_the_file"]` |
| `crates/app/src/phone_host.rs:1467` | `host_child` | `#[ignore = "started by the phone host tests as their host process"]` |
| `crates/app/src/platform/windows/overlay_host.rs:505` | `host_child` | `#[ignore = "started by the overlay host tests as their host process"]` |
| `crates/app/src/shell_host/again.rs:195` | `host_child` | `#[ignore = "started by the menu host tests as their host process"]` |
| `crates/app/src/thumb_host.rs:599` | `host_child` | `#[ignore = "started by the thumbnail host tests as their host process"]` |
| `crates/app/src/video_host.rs:801` | `host_child` | `#[ignore = "started by the video host tests as their host process"]` |
| `crates/platform/src/windows/inuse.rs:404` | `hold_open` | `#[ignore = "started by lock_in_other_process and wait_in, in a process of its own"]` |
| `crates/platform/src/windows/process.rs:942` | `crash_child` | `#[ignore = "crashes on purpose; run as a child process"]` |

### L — Linux fixture semantics, not Windows tests (2)

| Source at candidate | Function | Ignore annotation |
|---|---|---|
| `crates/core/src/archive_path/tests.rs:402` | `a_backslash_is_part_of_a_linux_name` | `#[cfg_attr(windows, ignore = "written with Linux paths")]` |
| `crates/core/src/index_service/tests/changes.rs:342` | `a_partial_watch_is_shown_and_not_rebuilt_for` | `#[cfg_attr(windows, ignore = "written with Unix paths")]` |
