// Copyright (C) 2026 Koimsurai
// SPDX-License-Identifier: AGPL-3.0-only
// Additional terms under section 7 of the license: see NOTICE.

//! Fail-closed private portable pilot policy. No installer or machine integration.

pub(crate) const ENABLED: bool = cfg!(feature = "standalone-pilot");
pub(crate) const PRODUCT: &str = if ENABLED { "Greyhaven Explorer" } else { "Arke" };
pub(crate) const COMMAND: &str = if ENABLED { "greyhaven-explorer" } else { "arke" };

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Entry {
    Version,
    Window,
    Helper,
}

fn local_drive_path(path: &str) -> bool {
    let path = path.strip_prefix(r"\\?\").unwrap_or(path);
    let bytes = path.as_bytes();
    bytes.len() >= 3
        && bytes[0].is_ascii_alphabetic()
        && bytes[1] == b':'
        && matches!(bytes[2], b'\\' | b'/')
        && !path[3..].contains(':')
}

/// Only exact foreground GUI, version and internal helper argument shapes; all other
/// switches, including future ones, are refused before the general CLI dispatch.
pub(crate) fn classify_args(args: &[String]) -> Option<Entry> {
    let args = args.get(1..)?;
    match args {
        [] => Some(Entry::Window),
        [one] if one == "--version" => Some(Entry::Version),
        [one] if matches!(one.as_str(), "--no-resident" | "--new-window") => Some(Entry::Window),
        [one] if local_drive_path(one) => Some(Entry::Window),
        [flag, path] if flag == "--new-window" && local_drive_path(path) => Some(Entry::Window),
        [one] if matches!(
            one.as_str(),
            "--shell-host" | "--thumb-host" | "--video-host" | "--phone-host" | "--overlay-host" | "--pick-file"
        ) => Some(Entry::Helper),
        [flag, second] if flag == "--shell-host" && second == "--spare" => Some(Entry::Helper),
        _ => None,
    }
}

/// A direct path launch must be a directory; arbitrary files are not routed on to the shell.
pub(crate) fn permitted_window_path(args: &[String]) -> bool {
    args.last().filter(|arg| local_drive_path(arg)).is_none_or(|arg| std::path::Path::new(arg).is_dir())
}

/// No ARKE_* environment overrides except the launcher's two disable-only flags.
pub(crate) fn permitted_environment_name(name: &str) -> bool {
    let name = name.to_ascii_uppercase();
    !name.starts_with("ARKE_")
        || matches!(name.as_str(), "ARKE_NO_FOLDER_HANDLER" | "ARKE_NO_SHELL_WINDOW")
}

/// A real product data directory; all its ancestors must be real non-reparse directories.
/// Authorization creates no directory or marker. This is not an OS sandbox.
pub(crate) fn permitted_root(path: Option<&std::path::Path>) -> bool {
    let Some(path) = path else { return false };
    if !path.is_absolute()
        || path.file_name() != Some(std::ffi::OsStr::new("greyhaven-data"))
        || path.components().any(|component| {
            matches!(component, std::path::Component::CurDir | std::path::Component::ParentDir)
        })
    {
        return false;
    }
    #[cfg(windows)]
    {
        use std::path::{Component, Prefix};
        if !matches!(
            path.components().next(),
            Some(Component::Prefix(prefix))
                if matches!(prefix.kind(), Prefix::Disk(_) | Prefix::VerbatimDisk(_))
        ) {
            return false;
        }
    }
    path.ancestors().all(|ancestor| {
        let Ok(metadata) = std::fs::symlink_metadata(ancestor) else { return false };
        if !metadata.is_dir() || metadata.file_type().is_symlink() { return false; }
        #[cfg(windows)]
        {
            use std::os::windows::fs::MetadataExt as _;
            const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x400;
            if metadata.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0 { return false; }
        }
        true
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn classify(flags: &[&str]) -> Option<Entry> {
        let mut args = vec![COMMAND.to_owned()];
        args.extend(flags.iter().map(|s| (*s).to_owned()));
        classify_args(&args)
    }

    #[test]
    fn exact_standalone_allowlist_rejects_all_other_switches() {
        for flag in [
            "--indexd", "--uninstall", "--restore-explorer", "--register-elevated",
            "--unregister-elevated", "--grant-folder-access", "--com-check", "--background",
            "--quit", "--api", "--after-update", "--from-setup", "--search", "--bench",
            "-Embedding", "/Embedding", "--embedding", "--RESTORE-EXPLORER",
            "--check-listing", "--relaunched", "--place", "--unknown", "--",
        ] {
            assert_eq!(classify(&[flag]), None, "{flag}");
            assert_eq!(classify(&["--new-window", flag]), None, "{flag}");
            assert_eq!(classify(&["--version", flag]), None, "{flag}");
        }
        assert_eq!(classify(&["--version"]), Some(Entry::Version));
        for args in [
            &[][..], &["--no-resident"], &["--new-window"], &[r"C:\synthetic"],
            &["--new-window", r"C:\synthetic"], &[r"\\?\C:\synthetic"],
        ] {
            assert_eq!(classify(args), Some(Entry::Window), "{args:?}");
        }
        for path in [r"\\server\share", "sftp://host", r"\\?\GLOBALROOT\Device\x", "C:relative", "C:\\folder:stream"] {
            assert_eq!(classify(&[path]), None, "{path}");
        }
        for flag in ["--shell-host", "--thumb-host", "--video-host", "--phone-host", "--overlay-host", "--pick-file"] {
            assert_eq!(classify(&[flag]), Some(Entry::Helper));
            assert_eq!(classify(&[flag, "--api"]), None);
        }
        assert_eq!(classify(&["--shell-host", "--spare"]), Some(Entry::Helper));
        assert_eq!(classify(&["--thumb-host", "--spare"]), None);
    }

    #[test]
    fn environment_cannot_opt_in_to_hooks_or_automation() {
        for name in ["ARKE_WIN_E_HOOK", "ARKE_EARLY_TAKEOVER", "ARKE_TEST_COMMANDS", "arke_test_proxy", "ARKE_THEME", "ARKE_RELEASES_REPO", "ARKE_DEMO_PHONE", "ARKE_TAKEOVER_TEST_ROOT", "ARKE_FUTURE_FLAG"] {
            assert!(!permitted_environment_name(name), "{name}");
        }
        for name in ["PATH", "TEMP", "ARKE_NO_FOLDER_HANDLER", "ARKE_NO_SHELL_WINDOW"] {
            assert!(permitted_environment_name(name), "{name}");
        }
    }

    #[test]
    fn requires_real_product_directory_and_real_ancestors_without_creating_anything() {
        let root = std::env::temp_dir().canonicalize().unwrap().join(format!("greyhaven-pilot-policy-{}", std::process::id()));
        std::fs::create_dir(&root).unwrap();
        let correct = root.join("greyhaven-data");
        let wrong = root.join("data");
        assert!(!permitted_root(None));
        assert!(!permitted_root(Some(&correct)));
        assert!(!correct.exists());
        std::fs::create_dir(&wrong).unwrap();
        assert!(!permitted_root(Some(&wrong)));
        std::fs::write(&correct, b"not a directory").unwrap();
        assert!(!permitted_root(Some(&correct)));
        std::fs::remove_file(&correct).unwrap();
        std::fs::create_dir(&correct).unwrap();
        assert!(permitted_root(Some(&correct)));
        std::fs::remove_dir(&correct).unwrap();
        #[cfg(unix)]
        {
            std::os::unix::fs::symlink(&wrong, &correct).unwrap();
            assert!(!permitted_root(Some(&correct)));
            std::fs::remove_file(&correct).unwrap();
            let nested = wrong.join("greyhaven-data");
            std::fs::create_dir(&nested).unwrap();
            let alias = root.join("alias");
            std::os::unix::fs::symlink(&wrong, &alias).unwrap();
            assert!(!permitted_root(Some(&alias.join("greyhaven-data"))));
            std::fs::remove_file(&alias).unwrap();
            std::fs::remove_dir(&nested).unwrap();
        }
        std::fs::remove_dir(&wrong).unwrap();
        std::fs::remove_dir(&root).unwrap();
    }
}
