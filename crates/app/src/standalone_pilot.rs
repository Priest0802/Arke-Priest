// Copyright (C) 2026 Arke-Priest contributors
// SPDX-License-Identifier: AGPL-3.0-only

//! Opt-in build policy. The portable marker only selects data paths; it is not a shell guard.

/// Windows pilot only; independent of environment, settings and test builds.
pub(crate) const ACTIVE: bool = enabled_for(cfg!(windows), cfg!(feature = "standalone-pilot"));

const fn enabled_for(windows: bool, feature: bool) -> bool {
    windows && feature
}

/// Association preference is not proof of an active or recovered registration.
pub(crate) const fn effective_choice(requested: bool) -> bool {
    !ACTIVE && requested
}

/// Automatic removal can affect shared legacy profiles and shortcuts. The standalone
/// build has no installer; remove only explicitly reviewed pilot-owned files separately.
#[cfg(windows)]
pub(crate) const UNINSTALL_REFUSAL: &str = "Standalone pilot: automatic uninstall disabled. For prior integration, use the trusted independent recovery helper with the original snapshot. Remove only separately reviewed pilot-owned files.\n";

/// An independent restore cannot infer a recovered system from absent or unreadable evidence.
#[cfg(any(windows, test))]
pub(crate) fn require_snapshot(state: Result<bool, String>) -> Result<(), String> {
    match state {
        Ok(true) => Ok(()),
        Ok(false) => Err("original recovery snapshot is missing; independent review required".into()),
        Err(err) => Err(err),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn build_policy_is_windows_and_explicit_feature_only() {
        assert!(enabled_for(true, true));
        assert!(!enabled_for(true, false));
        assert!(!enabled_for(false, true));
        assert!(!enabled_for(false, false));
        assert_eq!(ACTIVE, cfg!(windows) && cfg!(feature = "standalone-pilot"));
        assert_eq!(effective_choice(true), !ACTIVE);
        assert!(!effective_choice(false));
        #[cfg(windows)]
        assert!(UNINSTALL_REFUSAL.contains("automatic uninstall disabled"));
    }

    #[test]
    fn missing_or_unreadable_snapshot_never_certifies_uninstall() {
        assert!(require_snapshot(Ok(true)).is_ok());
        assert!(require_snapshot(Ok(false)).is_err());
        assert!(require_snapshot(Err("unreadable".into())).is_err());
    }
}
