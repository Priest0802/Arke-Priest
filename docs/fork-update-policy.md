# Fork pilot update policy (2026-12-27)

Based on Arke, Copyright (C) 2026 Koimsurai, AGPL-3.0-only; see NOTICE.

The pilot will not check, download, install, restart into or restore any upstream update,
including a pre-existing cached download. It will not clean the existing updater's files or
automatically apply on exit. Existing updater preferences cannot override this safeguard.
Settings > About > Updates explains that a reviewed fork release channel is not yet available.
An updater signed with the upstream key still represents upstream Arke, not the fork.
The upstream signature implementation remains intact; no new key or release channel is created.

Package managers and standalone installers run outside the app can still replace files.
Use a separate pilot directory and do not enroll it in an upstream package manager or install
over a production Arke instance. Do not treat this safeguard as a repair for an already damaged
installation (#3043), or as proof that the upstream updater has no remaining defects.

Before enabling any update channel, require distinct fork identity, reviewed own signing and
provenance, and verified recovery/rollback tests. No automatic update channel is enabled by
this commit.
