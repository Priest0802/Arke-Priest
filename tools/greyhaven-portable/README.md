# Greyhaven Explorer — disposable standalone acceptance pilot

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

The pilot feature requires a new exact package shape with an empty real
`greyhaven-pilot-v2-data` identity directory and separate `greyhaven-pilot-v2-fixtures`
directory on a fixed local hard-disk volume. No old Arke or prior Greyhaven profile
is adopted, even with a marker. Missing, redirected, reparse, offline, symlink,
hardlinked package entries and unknown siblings are refused before helper
dispatch; launch does not create the identity directory. Wrong executable name and elevated
or unreadable token are refused. Exact `--version` is informational only; unknown
arguments, legacy recovery, uninstall, indexd, integration, admin, automation,
update and check-listing modes are refused. Only normal foreground window shapes
and informational version are recognized: all child helper CLI, launch and
receiver paths are refused in this minimal acceptance build. No preview or
decoder host starts. All
ARKE_* runtime overrides except the launcher's two existing disable-only
variables are refused.

The pilot forces nonresident operation, no tray/hotkeys/API/Explorer
registration/jump list/pin/startup/Win+E/quit recovery. Explicit file-operation
elevation and folder-permission grants are refused. Whole-PC background indexing
is disabled. No persistent profile, secret store, legacy credential migration,
logs, tags, history or thumbnail/menu caches; in-session state resets on restart.
No remote transport/device operations, archive mounting/extraction/compression,
external/virtual drag-and-drop, shared temporary staging or global Recent Docs
read/add/removal. No default-app changes or optional system-management actions.
Ordinary explicit file actions are intended only within the separate synthetic
fixture. Raw Win32 name checks reject device/ADS/dot-space/ambiguous aliases
before filesystem lookup. Resolved canonical names must agree exactly except
the verbatim drive prefix. The pinned local fixture directory identity is
rechecked by volume serial/file index with a retained minimal FILE_LIST_DIRECTORY
handle requesting read/write share but no delete share. Actual rename refusal
and identity recheck must be proven in a separately approved disposable
native test; this is not lifetime protection or a hostile-race guarantee. Full bounded tree admission (1,024 entries/16 levels) rejects
foreign/reparse/offline/multi-link entries before every allowed backend route.
Mutation preflight checks source/destination, prepared paths/names and exact
fixture-root aliases; no recycle=true deletion, no conversion to permanent
delete, no recycle-based Undo::Remove or global Recycle Bin restore/purge.
Only an explicitly confirmed direct permanent deletion may be considered later
under isolated runtime review. Composite "Move to new folder" and its stale
undo/redo are refused as a whole before filesystem work, not converted into
separate actions. Stale custom Open With program actions also refuse before
program list resolution or spawn. Native file handlers, open-with, native reveal,
OS file clipboard get/set/clear, previews, settings import/export and external
background images are refused; direct in-app synthetic directory browsing and
direct local commands only. Generic text editor clipboard behavior is not an
OS file clipboard route. Ordinary OS caches/metadata are not a security
sandbox or a proof of zero side effects. The checks are **not** hostile
TOCTOU/race-proof or an OS sandbox; use only an exclusive disposable standard-user
VM/account, offline, with synthetic data and no broad host mappings. No real
user files. AUMID, IPC prefix, binary name and PE resource identity remain
distinct from Arke. Installer/COM/service identity migration and production
recovery routing remain separate; exact original recovery helper is independent
and unavailable via pilot CLI. Existing upstream source/about attribution is
retained. This is not the 1.0 product or the private appearance overlay.

## Packaging (only after native review)

Prepare a NEW private output from an independently verified actual Windows
x64 binary; this tool does not authenticate arbitrary binaries:

```text
python tools/greyhaven-portable/prepare.py --exe <reviewed-greyhaven-explorer.exe> --output <new-private-pilot-folder> --sha256 <reviewed-hash> --pilot-commit <full-commit-sha>
```

It rejects existing output, reparse/symlink ancestry, wrong PE machine/file/hash,
copies only the verified input plus required notices, creates a fresh empty
greyhaven-pilot-v2-data identity and greyhaven-pilot-v2-fixtures directories,
a launch command, manifest and instructions. No execution
or install. Hash/PE checks are only part of provenance; native metadata/build
flags and exact reviewed artifact must be established independently.

## Windows VM acceptance before real use

- In a disposable VM, prove all forbidden argument, env, parent, elevation,
  missing-data and junction/reparse cases refuse before persistent writes.
- Compare existing Arke side-by-side with the portable pilot: separate data,
  AUMID/process state, untouched folder handler, Explorer/Win+E, shortcuts,
  services, credentials targets (names only), and no background index/update.
- Test only synthetic files, initially list/direct directory navigation and
  refusal of previews/native handler/clipboard/recycle/restore/purge/background
  and backup imports/exports. Explicit direct fixture copy/move/create/rename/
  confirmed permanent delete and contained move undo require separately
  approved isolated verification, data hashes and refusal checks. No external
  drag acceptance, remote routes or old/shared state mutation. Close last pilot window: no resident process.
- Verify same-machine original Arke settings/service/exe and existing Explorer
  remain unchanged. On any unexpected change, preserve evidence and stop.
- Rollback closes the pilot, verifies only its process has exited, removes
  **only** the exact new pilot folder if evidence is no longer needed. Never
  run legacy uninstaller, restore-explorer, or remove shared registry/service/data.
  A VM snapshot is the safe recovery for unexpected external mutations.

## Current verification limitations

The two earlier portable and shell-safety branches are independent verified
ancestors of this source design, not evidence that this combined tree compiles
or runs. The package-test fixtures are header-only non-executable bytes.
Independent source review, exact feature builds, isolated Windows native runtime,
security and Explorer-route comparisons remain mandatory. No timing claim.
See the separate source review evidence for actual local pure-test counts.
