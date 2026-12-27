# Greyhaven Explorer — 1.0 release gates

This fork starts from [Arke v0.15.1](https://github.com/Koimsurai/Arke/releases/tag/v0.15.1), commit `cbfdc017cd677908ac17f17ef2affb103f664a15`. This document sets intended acceptance criteria, **not claims that any gate has passed**. The initial target is Windows x64. Greyhaven Explorer is an independent project based on Arke; preserve AGPL-3.0-only, NOTICE, third-party notices, source correspondence, and the upstream trademark policy. Before any modified binary is distributed, use a distinct product identity, artwork, application IDs, support and update URLs.

## Principles

1. File integrity and security before convenience, performance or appearance.
2. Native Windows Explorer and shell remain installed and unmodified. A failure of this application must not prevent access to files.
3. Portable, standard-user pilot before any optional shell integration. No automatic takeover, Win+E interception, elevated index service or ACL changes at first launch.
4. Disable upstream automatic updates before the pilot; do not bypass signature validation. A fork-controlled, authenticated update channel, signed artifacts and rollback are separate release gates.
5. Validate changes using throwaway test files, simulated faults and isolated Windows builds. A passing Linux unit test is not Windows acceptance.
6. Prefer restrained Greyhaven slate/navy/teal/silver with readable text and a static/opaque low-resource alternative. Preserve native accessibility, keyboard, screen reader and reduced-motion settings.
7. Support explicit Light and Dark appearance, plus Follow Windows as the system-default mode. System mode must read the user's OS appearance preferences at startup and respond to changes while running, without changing Windows settings. Each appearance mode must work with Solid, Mica and Acrylic where supported; fall back to opaque high-contrast rendering if native glass is unavailable. Validate contrast, controls, and restoration of saved settings across both modes and system transitions.

## Development sequence

Maintain general safety fixes separately from optional Greyhaven appearance and identity assets. Verify the general base first; layer the optional edition after baseline acceptance, avoiding private workstation configuration in public source. All release and recovery gates still apply to the resulting private or public build.

- [ ] Verify source provenance and current dependency lock; document upstream baseline and issue triage.
- [ ] Resolve or explicitly disable affected high-risk workflows. Test behavior via the same entry point users invoke; negative tests must prove the destination and source remain intact.
- [ ] Add standalone Explorer recovery, integration preflight and crash/update/uninstall rollback tests.
- [ ] Establish Windows CI with least-privilege permissions, pinned dependencies, test artifacts, SHA-256, provenance, SBOM, dependency vulnerability review and a malware scan. No release/signing secrets in repository.
- [ ] Implement a distinct product identity, reviewed update policy and profile-based Greyhaven appearance. Preserve default usable local file views, columns, Quick Look and keyboard navigation.
- [ ] Validate isolated Windows 11 x64 portable build, local storage and disposable SMB test share, removable drives, MTP, cancellation, locked/write-protected files, long paths, archive safety, Explorer interop and RDP.
- [ ] Conduct a supervised pilot with Explorer unchanged as fallback. Collect memory, CPU, GPU, latency and error evidence; exercise rollback independently from the app.
- [ ] Release 1.0 only when critical/high defects in the supported enabled workflows have verified fixes or safe explicit mitigations, all recovery tests pass, release artifacts are properly identified and verified, and pilot acceptance is recorded. Expand deployment separately.

## Initial risk register (reported vs verified)

| Priority | Upstream report | Required acceptance |
|---|---|---|
| P0 | [#2684](https://github.com/Koimsurai/Arke/issues/2684) MTP short download overwrites existing destination, then removes it; present in initial source | Verify expected size on staged file before replacement; short/long, cancel/failure, successful overwrite, move source deletion only after successful commit. |
| P0 | [#3043](https://github.com/Koimsurai/Arke/issues/3043) updater leaves missing executable | Disable upstream updater in pilot; test failed/staged update preserves functional executable/previous version. |
| P0 | [#2791](https://github.com/Koimsurai/Arke/issues/2791) missing executable strands folder opening | Exact pre-integration backup, independent restore, missing/corrupt application, changed registry state, uninstall and reboot tests. |
| P0 | [#2517](https://github.com/Koimsurai/Arke/issues/2517) reported network filesystem-driver BSOD; upstream claims v0.15.0 fix, reporter confirmation pending | Isolated only; no reproductions on production or driver changes. Confirm supported network workflow and exclude incompatible driver combination if unresolved. |
| P0 | [#3040](https://github.com/Koimsurai/Arke/issues/3040) reported file changes revert after restart | Reproduce with synthetic files, distinguish sync behavior, validate persistence or explicitly scope unsupported workflows. |
| P1 | [#3011](https://github.com/Koimsurai/Arke/issues/3011) locked delete stalls; [#2795](https://github.com/Koimsurai/Arke/issues/2795) large transfer stall | Bounded progress, cancellation, actionable errors, no UI-thread freeze or silent data loss. |
| P1 | [#1954](https://github.com/Koimsurai/Arke/issues/1954) remote hotkey; [#2379](https://github.com/Koimsurai/Arke/issues/2379) shell integration compatibility | Disable hooks/takeover in portable profile; test Windows Explorer, Win+E, RDP and other application launches independently. |
| P1 | [#1245](https://github.com/Koimsurai/Arke/issues/1245) Smart App Control unsigned binary | Signing and compatible distribution plan; never disable Windows security to install. |
| Regression | [#2125](https://github.com/Koimsurai/Arke/issues/2125), [#1583](https://github.com/Koimsurai/Arke/issues/1583), [#3102](https://github.com/Koimsurai/Arke/issues/3102) reported closed upstream | Retest external drive folder identity, Explorer drag, protected writes; do not label closed as independently verified. |
| Regression | [GHSA-pjmj-f7rh-5484](https://github.com/Koimsurai/Arke/security/advisories/GHSA-pjmj-f7rh-5484), claimed fixed in 0.12.1 | Validate archive extraction cannot traverse pre-existing symlinks/junctions outside the chosen destination. |

Triage the remaining upstream reports by supported workflow, classify reproduced/fixed/regression-tested/unsupported/needs information, and document evidence. No claim that this shortlist covers every upstream defect.

## Explorer rollback contract

Before optional takeover, capture exact registry values and kinds, missing values and keys, prior handler, account identity, and any related opt-in COM/shortcut changes. Persist and validate a versioned immutable original snapshot outside the executable and update directory. Never overwrite the pre-integration snapshot on a later reapply. Restore only explicitly scoped modifications, after checking expected ownership/current state; abort on unrelated drift instead of deleting it. Preserve pre-existing keys/values and recover missing entries only when the snapshot proves they existed. A standalone recovery utility must work when the executable is missing; it must support a read-only preview, explicit application, useful errors, and no silent elevation. Test crash, failed installation/update, uninstall, and a missing executable. Disable reapplication/autostart during restore. For any administrator-level machine-wide integration, make the separate scope explicit and independently test its backup/recovery before enabling.

## Evidence and governance

Use isolated development branches. Keep test logs, commands, platform versions and limitations with changes. No release promotion from untested branches; do not contact upstream or merge code there. Keep device-specific addresses, credentials and personal data outside the public source tree. Record known issues in release notes. Revisit these gates as tests and upstream evidence evolve.
