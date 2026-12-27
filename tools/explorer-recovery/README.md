# Independent Explorer recovery (candidate)

This utility is deliberately separate from Arke.exe. It uses Windows PowerShell and the
Windows registry API directly; neither Arke's UI, COM server, updater nor Explorer integration
must launch. It never replaces or runs explorer.exe, changes the shell executable, invokes UAC,
kills processes, restarts Windows, or runs a recursive registry deletion.

**First-pilot wiring candidate.** The application stages the embedded recovery helper in
`%APPDATA%\ArkeExplorerRecovery`, captures on a fresh explicit opt-in, and verifies the immutable
baseline before registration. Win+E hooks/window interception/HKLM COM are intentionally off.
Normal off and uninstall use the independent helper; the installer bundles a copy and refuses
legacy no-snapshot deletion. Native Windows use,
Windows PowerShell 5.1 compatibility and UI/hotkey behavior require disposable Windows VM
validation before a release. Synthetic fixture testing was done on PowerShell 7.7.1 on Linux.

## Required integration contract

1. Preserve a copy of this recovery script independent of the executable being updated, in a
   stable recovery directory. Package it correctly under the Windows policy applicable to the
   distribution; do not tell users to disable or bypass PowerShell execution policy.
2. Immediately before the first integration registry mutation, capture the per-user baseline using
   the actual absolute installed exe path. Capture writes a new immutable snapshot only; no registry
   writes. Abort integration if capture fails. Never manufacture a pre-integration baseline after
   integration. Existing Arke registrations require separate migration/recovery review. The
   integration must serialize capture, registry changes, and recovery. Capture does not stop Arke.
3. Use the stable same snapshot for all updates, repairs and Win+E changes. It must outlive Arke.exe
   and the installer. Never reset it to another Arke's command. An executable move requires
   explicit migration with preserved baseline and independently validated new expected command path.
4. Installer/startup/registration must refuse any integration write, including reapply on startup,
   when the snapshot's sibling `.recovery-block` marker is present. The Restore action creates this
   marker before the first registry write and retains it. An explicit fresh integration decision
   should archive the previous baseline and marker, then capture a new baseline from the original
   registry. Do not clear the marker silently.
5. For machine-wide COM changes, capture separately before the first HKLM write (including all-users
   installer registration). Keep the machine snapshot separate, protected for admin writes, and
   require the same authorized Windows user to perform recovery. Snapshot includes the five
   values used by the app and the four used by the installer. Do not use the existing installer's
   `uninsdeletekey` flags for these keys where exact recovery is promised. Multiple user accounts
   should not share a user snapshot; shared machine registration needs coordinated approval.
6. Do not call the legacy no-backup removal fallback for this exact-recovery contract. Existing
   upstream `folder-handler-backup.json` captures prior bytes but may update them after foreign
   drift and discard it on restore. The independently captured baseline is not a replacement for
   live integration settings until the complete integration path honors it.
7. Exit Arke and disable its autostart through normal controls before standalone restoring. The utility refuses
   to restore while a matching Arke process runs (the in-app synchronized path checks the exact
   caller PID and executable and refuses other running Arke copies). This is necessary because the resident keyboard
   hook intercepts Win+E without registry writes; it goes away when Arke exits. A startup marker
   is additionally required to prevent an updater/new process from immediately reapplying.

## Usage (native 64-bit Windows PowerShell)

Commands are examples for the same user's machine, run under normal script execution policy. The
installer must create the recovery directory first, with ordinary appropriate access controls.
Avoid including snapshots in support logs or public releases: they contain prior registry strings.

```powershell
# Before integration (installer/application controls this moment):
powershell.exe -NoProfile -File Restore-Explorer.ps1 -Action Capture -Scope User -SnapshotPath "C:\path\to\recovery\explorer-user.json" -ExePath "C:\path\to\Arke\arke.exe"

# Inspection only (even if Arke cannot start):
powershell.exe -NoProfile -File Restore-Explorer.ps1 -Action Plan -Scope User -SnapshotPath "C:\path\to\recovery\explorer-user.json"

# After confirming Arke is stopped and can't auto-start:
powershell.exe -NoProfile -File Restore-Explorer.ps1 -Action Restore -Scope User -SnapshotPath "C:\path\to\recovery\explorer-user.json"
```

The first pilot captures the stable baseline as `%APPDATA%\ArkeExplorerRecovery\explorer-user.json`
and leaves its recovery-block sibling in place after restoration. To start a fresh integration
session, review/archive that snapshot plus the marker and verify original Explorer operation first;
this candidate deliberately does not offer automatic reactivation.

Machine-scope recovery uses `-Scope Machine` and the corresponding separately captured snapshot.
It is not automatic, and the tool does not request elevation. When machine-scope writes lack
appropriate authorization Windows returns access denied, and the snapshot remains.

The fixed user allowlist covers Folder open/explore/opennewwindow verbs, the Win+E CLSID verb,
the three Windows Home/This PC class verbs, and Arke's own LocalServer32 value. Machine scope
covers only Arke's COM class/AppID values; there is no shell-wide/registry-wide reset.
The script binds a snapshot to machine hostname, current Windows SID, scope and executable.
It saves registry type + raw bytes including null/missing values and originally missing key
ancestors. It will not overwrite existing snapshot files. Protect the snapshot from tampering;
identity/allowlist validation is not a digital signature and cannot prove a tampered file's
origin.

Plan reports counts. Restore preflights all managed values, refuses unexpected changes rather than
overwriting them, then rechecks each value immediately before changing it. Every changed value
is re-read. **No registry keys are deleted**, including originally missing keys that are now
empty: Win32 RegDeleteKeyW deletes a key and its values, so a foreign writer can add data after
an emptiness check. Retained keys or missing original keys are reported as incomplete key-shape
restoration (exit 3), even if every managed value matches. Empty HKCU class keys may affect
HKLM fallback or Explorer behavior; this requires disposable Windows VM verification before
release. Uninstall and reactivation remain blocked on incomplete restoration. This is not an
atomic registry transaction: concurrent changes between read/write cannot be guaranteed safe.
Do not run with other registry editors/integration writers active. The immutable snapshot and
guard remain; do not treat a nonzero exit code as success.

Exit 0: capture/plan succeeded, or all managed values and keys verified restored.
Exit 1: validation, drift, access, concurrent-change, or operational error; inspect before retry.
Exit 3: managed values restored but some key shapes differ; originally missing keys are deliberately
retained, or original keys are missing. No key deletion is attempted. Retain baseline and review
manually, including actual Explorer behavior.

## Tests

```bash
PWSH=/path/to/pwsh python3 tools/explorer-recovery/test_recovery.py -v
```

The tests run the actual script CLI using only synthetic fixture JSON files. They cover original
types/raw bytes, missing values, exact preexisting key shape, retained new empty keys, repeated
recovery, foreign drift, post-capture foreign data and missing original keys, immutable snapshots, incorrect identity/allowlist, missing snapshot, machine scope,
and refusal to capture an already-integrated state. The native P/Invoke declaration has been
compiled but not invoked in the cloud. Before release, validate Windows PowerShell 5.1 and both
Windows architectures in clean disposable Windows VMs, including installed app broken/absent,
Win+E behavior after quitting, original custom handler, update/new executable path, interrupted
restore, and machine scope under intentionally approved admin credentials. Do not use a household
or production computer as the test fixture.

### Native Windows test gate (planned, not run)

Use a fresh hosted Windows runner for fixture tests, with its normal execution policy. Record
`$PSVersionTable.PSVersion` and `Get-ExecutionPolicy -List`; run the existing Python test file
with `PWSH` pointing to the native 64-bit WindowsPowerShell v1.0 executable (PowerShell 5.1).
If a script is blocked by policy, stop and report the gate blocked. Do not weaken policy, remove
zone markers or inject script text into a command line.

A future **test-only** backend can exercise the same Win32 API implementation without global
registry writes. Generate a separate test script from the reviewed source by replacing only the
C# root-handle provider with `RegLoadAppKeyW` loading an absolute, uniquely named disposable hive
file, with `REG_PROCESS_APPKEY` (process-only). Verify the replacement count and reject any
predefined HKCU/HKLM root constants in the generated script. On load failure stop, never fall
back to a real predefined hive. Use a separate independent native reader/writer to seed and check
raw values in the same private hive, across sequential child processes. Close all handles before
removing test files. The test variant is not a packaged script, and does not permit arbitrary
registry paths in production. A Windows runner must use its unchanged policy for this variant
too. See Microsoft Win32 `RegLoadAppKeyW` documentation. Test capture/plan/restore, typed data,
missing values, new key retention, foreign writes and interruption before/after individual writes.

The actual app and installer still need an interactive disposable Windows VM (not a household
machine). Start from clean checkpoints, standard user account, no real files or credentials;
record exact HKCU/HKLM targeted raw values, key shape, snapshot hash and running process state.
Acceptance matrix: (1) install and launch without opt-in, no routing change; (2) explicit opt-in
only after immutable capture; (3) ordinary quit/relaunch, including closed application windows;
(4) explicit emergency restoration, guard persistence, broken or missing Arke.exe; (5) native
Win+E, Explorer.exe and explicit Explorer windows unaffected; (6) no HKLM COM registration,
keyboard hook, Explorer watcher, or elevation prompt; (7) custom prior typed and missing values;
(8) foreign drift and policy refusal without mutation/uninstall; (9) interrupted restore/retry;
(10) wrong SID, elevated/32-bit PowerShell, different process, missing legacy snapshot refusal;
(11) successful installer/uninstaller with exact preserved values; (12) retained empty HKCU class
keys must not mask native HKLM handlers. Per-user COM registration/fallback and ordinary quit
versus permanent restoration behavior remain outstanding: direct command mode without HKCU COM
and preserved valid installed opt-in across ordinary quit are preferred but not yet claimed.
No integration should be enabled for the first portable pilot; activation requires separate VM
validation and user choice. Do not infer success based only on synthetic fixture tests.


### Test-only native harness (local engineering branch)

`test_native_recovery.py` generates the proposed single-root substitution in a fresh temporary
folder and tests source isolation on every OS. It compiles the unchanged recovery API calls with
the new private root. It is not part of the application's embedded or installer-packaged helper.
The Python fixture writer uses independent ctypes calls on `RegLoadAppKeyW` handles; neither side
uses a predefined registry root. Both specify `REG_PROCESS_APPKEY`, and each loaded handle is
closed before the next process loads the same test file. The actual recovery script's identity,
allowlist, process/elevation checks, validation, raw read/write, snapshot and guard are unchanged.
On Windows run:

```powershell
python tools/explorer-recovery/test_native_recovery.py -v
```

The test prints native PowerShell 5.1 version, bitness and existing execution policy. If script
execution is blocked, tests fail rather than override policy. Machine-scope cases refer only to
synthetic keys inside the private hive and do not elevate; user-scope tests the full roundtrip
under a non-elevated account, or asserts the existing elevated-token refusal (no capture, guard,
or key creation) if the hosted runner has an elevated token. A refusal test is not a successful
non-elevated roundtrip. No Windows run is claimed until
executed on the approved disposable runner. This does not validate Explorer shell behavior,
actual HKCU/HKLM routing, installer, process ownership, or recoverability after a real app crash;
those are separate VM gates. This branch is local-only pending review; do not publish/release it
or add this test to a live production machine.

The separate `athena/recovery-private-hive-ci` review branch adds a narrowly scoped Windows job
that calls Python from cmd.exe (avoiding the GitHub Actions PowerShell wrapper). It does not
build, launch or install Arke, weaken execution policy, request elevation, publish artifacts,
or mutate any production registry. The branch and workflow must remain unpublished until reviewed.

### Non-elevated token gate (read-only capability probe, local review only)

The native hosted test verified refusal when the runner had an elevated token. A future
User-scope roundtrip should use an existing genuinely non-elevated session, not a synthetic
administrator token with only its admin SID disabled. The optional local-review script
`probe_limited_token.py` does not launch any process, alter a token, access registry keys or
retrieve credentials. It queries the current token, and only if that token is actually Full,
elevated and admin-enabled, queries its OS-issued UAC linked counterpart. It checks that the
linked token is Limited, primary, non-elevated, medium integrity, admin not enabled and the same
user SID. It prints only token properties and whether a safe launch can be considered, not SIDs
or handles. If no genuine standard or limited token is available, use a separate disposable VM
with an already provisioned standard user; do not create accounts or change UAC/policy to make
the CI test pass.

A separately reviewed future launcher could use Windows `CreateProcessAsUserW` with the verified
limited token for the fixed private-hive test, with no credential/privilege/ACL changes. It
must fail closed on API permission refusal, fixed-path access failure, or missing standard token;
no arbitrary child command, no interactive desktop, no fallback to an elevated process. Verify
child identity, token properties and no elevation before the test starts; do not claim interactive
Explorer behavior from a process-private app hive. See Microsoft documentation for UAC split
tokens, `TOKEN_ELEVATION_TYPE`, `TOKEN_LINKED_TOKEN`, and `CreateProcessAsUserW`.

Microsoft's merged-HKCR rules can omit duplicate machine class subkeys when per-user class
subkeys of the same name exist. Retained empty per-user keys can therefore obscure machine
registrations; matching touched values alone does not certify native behavior or exact original
registry shape. Retain exit 3 and block uninstall/reintegration when key shape differs. A future
interactive VM must validate typical initially missing HKCU keys, native shell/COM fallback,
and an independently reviewed safe completion path before opt-in integration is released.

### Key deletion research (no implementation)

The documented `RegDeleteKeyW` / `RegDeleteKeyExW` and transacted
`RegDeleteKeyTransactedW` operations delete a key and its values; none exposes a
"delete only if empty and still the key we created" conditional operation. Microsoft
also documents that applications cannot lock a key across a write to synchronize
access. KTM/transactional registry APIs may merit separate investigation, but these
references alone do not establish that an emptiness read plus deletion in a transaction
is safe against all concurrent **nontransacted** writers or key replacement. Do not
interpret a transaction name as that guarantee, and never fall back to nontransacted
delete if a test fails. An originally missing key may have been created by another
writer, so capture alone also does not prove Arke created it. A future design would
need contemporaneous creation-disposition/provenance tracking and a documented or
proven conflict-safe compare-and-delete against foreign values, child keys, and key
replacement; concurrency tests on private hives would be necessary before an isolated
VM. Until such a primitive and completion path are validated, do not delete any keys.
Snapshot retention, exit 3, and blocked uninstall remain intentional. An exact-shape
promise is not available for a takeover that introduces keys, even when managed values
are restored exactly. First portable pilot must not take over the shell.
