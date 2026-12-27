# Dependency security and build provenance audit

**Date:** 2026-12-27  
**Baseline:** Arke 0.15.1, commit `cbfdc017cd677908ac17f17ef2affb103f664a15`  
**Scope:** public source and locked Rust dependencies; no production installation, release, or authenticated upstream data.

## Evidence

`Cargo.lock` contains 940 packages: 918 crates.io registry entries (all checksummed), 15 workspace packages, and seven locally patched upstream packages. No Git dependencies. The baseline lock SHA-256 is `37b50326977d6efaf3cf6a95eec6949bf2a6298458ac082b46cb1f1d1c8a3a09`. All 918 registry checksums matched the local crates.io sparse index cache; this is not a byte-level validation of every downloaded archive or an audit of locally patched source.

The official [OSV batch query API](https://google.github.io/osv.dev/post-v1-querybatch/) returned results for all 925 requested exact package versions, including the seven patched upstream equivalents, across ten batches without errors or pagination. The [RustSec database](https://rustsec.org/) supplied the following records. They are package-version matches, not proof that any specific vulnerable function is reachable.

| Package, locked version | Advisory and classification | Applicability and action |
| --- | --- | --- |
| zbus 5.19.0 | [RUSTSEC-2026-0724](https://rustsec.org/advisories/RUSTSEC-2026-0724.html), [GHSA-pw6x-mf6v-82h4](https://github.com/advisories/GHSA-pw6x-mf6v-82h4), CVSS 5.5 local denial of service | Arke's direct zbus usage is Linux-only (platform Cargo.toml); its D-Bus file-manager/portal/tray paths are affected in principle. Upgrade to 6.9.0 with coordinated GPUI/accessibility/portal/tray dependency migration and Linux integration tests. Not addressed by this narrow lock update. |
| heapless 0.9.3 | Nine informational unsoundness records: [0574](https://rustsec.org/advisories/RUSTSEC-2026-0574.html), [0575](https://rustsec.org/advisories/RUSTSEC-2026-0575.html), [0576](https://rustsec.org/advisories/RUSTSEC-2026-0576.html), [0577](https://rustsec.org/advisories/RUSTSEC-2026-0577.html), [0578](https://rustsec.org/advisories/RUSTSEC-2026-0578.html), [0579](https://rustsec.org/advisories/RUSTSEC-2026-0579.html), [0580](https://rustsec.org/advisories/RUSTSEC-2026-0580.html), [0581](https://rustsec.org/advisories/RUSTSEC-2026-0581.html), [0582](https://rustsec.org/advisories/RUSTSEC-2026-0582.html) | GPUI and GPUI sum-tree depend on heapless across platforms. Fix in 0.9.4; applicability of specific defective functions was not proven. |
| chrono 0.4.45; paste 1.0.15; rustybuzz 0.20.1; ttf-parser 0.25.1 | Unmaintained: [0543](https://rustsec.org/advisories/RUSTSEC-2026-0543.html), [0436](https://rustsec.org/advisories/RUSTSEC-2024-0436.html), [0206](https://rustsec.org/advisories/RUSTSEC-2026-0206.html), [0192](https://rustsec.org/advisories/RUSTSEC-2026-0192.html) | Maintenance risk rather than four demonstrated vulnerabilities. GPUI and transitive dependencies need coordinated replacements; lock-only edits cannot replace API families. |
| zbus_names 4.3.5; zvariant 5.15.1; zvariant_derive 5.15.1 | Unmaintained standalone crates: [0371](https://rustsec.org/advisories/RUSTSEC-2026-0371.html), [0370](https://rustsec.org/advisories/RUSTSEC-2026-0370.html), [0372](https://rustsec.org/advisories/RUSTSEC-2026-0372.html) | Linux D-Bus ecosystem; migration into zbus 6 is the recommended resolution. |

Total: one scored vulnerability, nine informational unsoundness records, seven unmaintained records. The full Windows target dependency tree was not independently resolved from the incomplete offline source cache; Windows direct platform exclusion of zbus is verified from manifest, not a completed call-graph or binary reachability analysis.

Four locked versions were also confirmed yanked through the official crates.io API: [pin-project-lite 0.2.17](https://crates.io/api/v1/crates/pin-project-lite/0.2.17), [serde 1.0.229](https://crates.io/api/v1/crates/serde/1.0.229), [serde_core 1.0.229](https://crates.io/api/v1/crates/serde_core/1.0.229), and [serde_derive 1.0.229](https://crates.io/api/v1/crates/serde_derive/1.0.229). A yank is a package maintenance/build concern; no separate advisory for these exact versions appeared in the OSV scan.

## Narrow remediation

Commit `9fb6db18a3c565690da794aa3a86d11f8c0020b2` updates exactly five packages (940 total remain; 935 untouched). No broad update or GPUI version change.

- heapless 0.9.3 → 0.9.4
- pin-project-lite 0.2.17 → 0.2.19
- serde, serde_core, serde_derive 1.0.229 → 1.0.230 together

Each target version is unyanked, published more than seven days before this audit, within the pinned Rust 1.100 compiler range, and matched the live crates.io checksum. Cargo 1.100 resolved the targeted updates; `cargo metadata --locked --offline --no-deps --format-version 1` and `git diff --check` passed. The post-update lock SHA-256 is `d3f8dd1f491422087e52ad159a3880fa70a5cb4b38c2adde11e0ece43e9e7253`. The five updated exact versions returned no OSV matches. Full Windows and Linux application compilation/test remain required before merging; metadata with dependencies was blocked offline by missing package archives.

## Release gates and licensing

- Build from the locked commit with the pinned toolchain and `--locked` on nested Cargo invocations. Baseline xtask's release build omitted this flag. Run native Windows tests plus targeted Linux tests. Require advisory and license CI, dependency provenance review, and artifact checksum/signature/attestation checks before publishing; no blanket safety claim or release generated by this audit.
- Baseline CI has many actions pinned to immutable SHAs, read-only checkout credentials, cargo-deny and zizmor jobs, version-pinned SHA-256-checked Inno Setup/translations, a separate publish job, and artifact-attestation/minisign logic. These are configuration controls, not confirmation of any specific binary, signing key, completed CI run or attestation. Fork-specific release identities, update URLs/keys and installer application IDs must be kept distinct from upstream.
- The original project's AGPL-3.0-only license and NOTICE require attribution, modified-version notices, and the project's documented trademark distinction for published modified builds. Preserve LICENSE, NOTICE, third-party license texts, corresponding source and build instructions. Regenerate notices for the updated lock and ensure MPL-2.0 source obligations: THIRD_PARTY_NOTICES.md currently calls nucleo-matcher unmodified although third_party/README.md documents a local patch. Correct this discrepancy before distribution. The cached 288 registry manifests examined had allowed-compatible license expressions; the other 630 registry manifests and effective build-graph license audit were not independently evaluated here. Full cargo-deny/license verification remains a release gate.

This is a point-in-time dependency and supply-chain audit, not a penetration test, malware scan, legal determination, or assurance that all remaining code is safe.
