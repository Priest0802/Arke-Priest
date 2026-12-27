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
is re-read. Newly created keys are removed only if empty (deepest first). Original existing keys
are not removed. Unrelated added data is preserved and reported as an incomplete key-shape
restore (exit 3); no arbitrary command tree is removed. The immutable snapshot is retained for
retries. This is not an atomic registry transaction; concurrent changes can interrupt recovery
and require a new read-only plan/review. Do not run with other registry editors/integration
writers active. Do not treat a nonzero exit code as success.

Exit 0: capture/plan succeeded, or all managed values and keys verified restored.
Exit 1: validation, drift, access, concurrent-change, or operational error; inspect before retry.
Exit 3: managed values restored but some key shapes differ because outside data or missing original
keys prevent exact restoration. Retain baseline and review manually.

## Tests

```bash
PWSH=/path/to/pwsh python3 tools/explorer-recovery/test_recovery.py -v
```

The tests run the actual script CLI using only synthetic fixture JSON files. They cover original
types/raw bytes, missing values, existing key shape, repeated recovery, foreign drift, unrelated
new data, immutable snapshots, incorrect identity/allowlist, missing snapshot, machine scope,
and refusal to capture an already-integrated state. The native P/Invoke declaration has been
compiled but not invoked in the cloud. Before release, validate Windows PowerShell 5.1 and both
Windows architectures in clean disposable Windows VMs, including installed app broken/absent,
Win+E behavior after quitting, original custom handler, update/new executable path, interrupted
restore, and machine scope under intentionally approved admin credentials. Do not use a household
or production computer as the test fixture.
