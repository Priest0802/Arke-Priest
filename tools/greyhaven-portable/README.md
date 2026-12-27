# Greyhaven Explorer — private standalone pilot

**Local source review only. Not a public release, installed product or approved
native build.** The verified general base is
`2de1f609ef5d36c3f3476fec4f1af8c7a0a2aa29` (5,584 Windows tests passed **before**
this pilot change). No private appearance overlay is included, only the approved
original logo/name for this modified product based on Arke. Upstream notice,
copyright and license files are unchanged.

## Build and protections

On a reviewed Windows x64 build worker, after source review:

```text
cargo +1.100.0 build --release --locked -p arke-app --bin greyhaven-explorer --features standalone-pilot
```

Do not invoke release or installer tooling, create tags, publish, or use actual
user devices to test. Feature-off retains original general behavior. Required
native CI evidence: feature-off workspace nextest, pilot compile and targeted
test harness, explicit PE metadata + hash (no executable launch or upload).

The pilot feature uses its own real `greyhaven-data` directory under a local
drive; missing or reparse/symlink ancestor directories are refused before helper
dispatch, with no marker/directory creation. Wrong executable name and elevated
or unreadable token are refused. Exact `--version` is informational only; unknown
arguments, legacy recovery, uninstall, indexd, integration, admin, automation,
update and check-listing modes are refused. Only normal foreground window shapes
and exact internal helper forms are recognized. A helper must also have an
OS-reported parent at the same canonical executable path. This is an additional
launch check, not a general process authentication or sandbox boundary. All
ARKE_* runtime overrides except the launcher's two existing disable-only
variables are refused.

The pilot forces nonresident operation, no tray/hotkeys/API/Explorer
registration/jump list/pin/startup/Win+E/quit recovery. Explicit file-operation
elevation and folder-permission grants are refused. Whole-PC background indexing
is disabled; no persistent secret store or legacy credential migration is used,
and the remote cache belongs to pilot data. Do not test remote connections or
real user files. Stock file operations still act on the user's explicit requests;
the app is **not** a security sandbox. Windows itself may maintain ordinary
recent-file metadata/caches. AUMID and IPC prefix are distinct, as is the binary
name and resource metadata. Installer/COM/service identity migration remains
separate; no existing integration, CI, recovery or release endpoint was changed.
Existing upstream source/about links are retained as attribution pending a
reviewed separate distribution identity.

## Packaging (only after native review)

Prepare a NEW private output from an independently verified actual Windows
x64 binary; this tool does not authenticate arbitrary binaries:

```text
python tools/greyhaven-portable/prepare.py --exe <reviewed-greyhaven-explorer.exe> --output <new-private-pilot-folder> --sha256 <reviewed-hash> --pilot-commit <full-commit-sha>
```

It rejects existing output, reparse/symlink ancestry, wrong PE machine/file/hash,
copies only the verified input plus required notices, creates a fresh empty
greyhaven-data folder, a launch command, manifest and instructions. No execution
or install. Hash/PE checks are only part of provenance; native metadata/build
flags and exact reviewed artifact must be established independently.

## Windows VM acceptance before real use

- In a disposable VM, prove all forbidden argument, env, parent, elevation,
  missing-data and junction/reparse cases refuse before persistent writes.
- Compare existing Arke side-by-side with the portable pilot: separate data,
  AUMID/process state, untouched folder handler, Explorer/Win+E, shortcuts,
  services, credentials targets (names only), and no background index/update.
- Test only synthetic files, including list/preview/copy/move/delete/cancel/
  undo/recycle and data hashes. Close last pilot window: no resident process.
- Verify same-machine original Arke settings/service/exe and existing Explorer
  remain unchanged. On any unexpected change, preserve evidence and stop.
- Rollback closes the pilot, verifies only its process has exited, removes
  **only** the exact new pilot folder if evidence is no longer needed. Never
  run legacy uninstaller, restore-explorer, or remove shared registry/service/data.
  A VM snapshot is the safe recovery for unexpected external mutations.

## Current verification limitations

The previous equivalent strict policy source passed 3 isolated Rust tests
before the cloud workspace reset. Reconstructed source has passed exact
xtask header predicate and critical static guard-order checks; native CI is
still required. No native app compile or GUI/provenance proof exists for this
new source. The package test fixtures are header-only non-executable bytes.
