// Copyright (C) 2026 Koimsurai
// SPDX-License-Identifier: AGPL-3.0-only
// Additional terms under section 7 of the license: see NOTICE.

//! Fail-closed private portable pilot policy. No installer or machine integration.

pub(crate) const ENABLED: bool = cfg!(feature = "standalone-pilot");
pub(crate) const PRODUCT: &str = if ENABLED {
    "Greyhaven Explorer"
} else {
    "Arke"
};
pub(crate) const COMMAND: &str = if ENABLED {
    "greyhaven-explorer"
} else {
    "arke"
};

/// Windows pilot only; independent of environment, settings and test builds.
pub(crate) const ACTIVE: bool = enabled_for(cfg!(windows), ENABLED);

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
        Ok(false) => {
            Err("original recovery snapshot is missing; independent review required".into())
        }
        Err(err) => Err(err),
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Entry {
    Version,
    Window,
}

fn local_drive_path(path: &str) -> bool {
    let path = path.strip_prefix(r"\\?\").unwrap_or(path);
    let bytes = path.as_bytes();
    if bytes.len() < 3 || !bytes[0].is_ascii_alphabetic() || bytes[1] != b':' || bytes[2] != b'\\' {
        return false;
    }
    let tail = &path[3..];
    tail.is_empty() || tail.split('\\').all(plain_win32_name)
}

/// Refuse Win32 aliases before any filesystem call, including device names with extensions,
/// ADS, dot/space normalization, embedded forward slashes and device/control characters.
fn plain_win32_name(name: &str) -> bool {
    if name.is_empty()
        || name.starts_with(' ')
        || name == "."
        || name == ".."
        || name.ends_with(['.', ' '])
        || name.chars().any(|c| {
            c.is_control() || matches!(c, '<' | '>' | ':' | '"' | '/' | '\\' | '|' | '?' | '*')
        })
        || name.encode_utf16().count() > 255
    {
        return false;
    }
    let stem = name
        .split('.')
        .next()
        .unwrap_or("")
        .trim_end()
        .to_ascii_uppercase();
    if matches!(
        stem.as_str(),
        "CON" | "PRN" | "AUX" | "NUL" | "CONIN$" | "CONOUT$"
    ) {
        return false;
    }
    // Windows also treats superscript 1/2/3 as device digits.
    !["COM", "LPT"].iter().any(|prefix| {
        stem.strip_prefix(prefix).is_some_and(|digit| {
            matches!(
                digit,
                "0" | "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8" | "9" | "¹" | "²" | "³"
            )
        })
    })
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
        _ => None,
    }
}

/// A direct path launch must be a directory; arbitrary files are not routed on to the shell.
pub(crate) fn permitted_window_path(args: &[String]) -> bool {
    args.last()
        .filter(|arg| local_drive_path(arg))
        .is_none_or(|arg| {
            let path = std::path::Path::new(arg);
            allowed_fixture_path(path) && path.is_dir()
        })
}

const FIXTURE_DIR: &str = "greyhaven-pilot-v2-fixtures";

/// An existing, separately named synthetic fixture, never the application's own directory.
pub(crate) fn fixture_root() -> Option<std::path::PathBuf> {
    #[cfg(windows)]
    {
        static FIXTURE: std::sync::OnceLock<Option<FixturePin>> = std::sync::OnceLock::new();
        let pinned = FIXTURE
            .get_or_init(|| {
                let exe = std::env::current_exe().ok()?;
                let root = exe.parent()?.join(FIXTURE_DIR);
                if !plain_local_ancestry(&root) || !canonical_exact(&root) {
                    return None;
                }
                FixturePin::open(root)
            })
            .as_ref()?;
        if !pinned.unchanged() {
            return None;
        }
        Some(pinned.path.clone())
    }
    #[cfg(not(windows))]
    {
        let root = std::env::current_exe().ok()?.parent()?.join(FIXTURE_DIR);
        (plain_local_ancestry(&root) && canonical_exact(&root)).then_some(root)
    }
}

#[cfg(windows)]
struct FixturePin {
    path: std::path::PathBuf,
    // Retain a read-list directory handle with no delete share. Actual rename
    // refusal and identity recheck need isolated native proof before any reliance.
    _handle: std::fs::File,
    identity: (u32, u32, u32),
}

#[cfg(windows)]
impl FixturePin {
    fn open(path: std::path::PathBuf) -> Option<Self> {
        let handle = directory_handle(&path)?;
        let identity = handle_identity(&handle)?;
        Some(Self {
            path,
            _handle: handle,
            identity,
        })
    }

    fn unchanged(&self) -> bool {
        plain_local_ancestry(&self.path)
            && canonical_exact(&self.path)
            && directory_handle(&self.path).and_then(|handle| handle_identity(&handle))
                == Some(self.identity)
    }
}

#[cfg(windows)]
fn directory_handle(path: &std::path::Path) -> Option<std::fs::File> {
    use std::os::windows::fs::OpenOptionsExt as _;
    use windows::Win32::Storage::FileSystem::{
        FILE_FLAG_BACKUP_SEMANTICS, FILE_FLAG_OPEN_REPARSE_POINT, FILE_LIST_DIRECTORY,
        FILE_SHARE_READ, FILE_SHARE_WRITE,
    };
    // Request minimal directory list/read access (not access zero), no write or delete access.
    // No delete share, including during identity rechecks. This remains a preflight, not a sandbox.
    std::fs::OpenOptions::new()
        .access_mode(FILE_LIST_DIRECTORY.0)
        .share_mode(FILE_SHARE_READ.0 | FILE_SHARE_WRITE.0)
        .custom_flags(FILE_FLAG_BACKUP_SEMANTICS.0 | FILE_FLAG_OPEN_REPARSE_POINT.0)
        .open(path)
        .ok()
}

#[cfg(windows)]
fn handle_identity(file: &std::fs::File) -> Option<(u32, u32, u32)> {
    use std::os::windows::io::AsRawHandle as _;
    use windows::Win32::{
        Foundation::HANDLE,
        Storage::FileSystem::{BY_HANDLE_FILE_INFORMATION, GetFileInformationByHandle},
    };
    let mut info = BY_HANDLE_FILE_INFORMATION::default();
    // SAFETY: live metadata-only handle, valid output.
    unsafe { GetFileInformationByHandle(HANDLE(file.as_raw_handle()), &raw mut info) }.ok()?;
    const BAD: u32 = 0x400 | 0x1000 | 0x40000 | 0x400000;
    if info.dwFileAttributes & BAD != 0 || info.dwFileAttributes & 0x10 == 0 {
        return None;
    }
    Some((
        info.dwVolumeSerialNumber,
        info.nFileIndexHigh,
        info.nFileIndexLow,
    ))
}

fn strict_drive_text(text: &str) -> Option<&str> {
    local_drive_path(text).then(|| text.strip_prefix(r"\\?\").unwrap_or(text))
}

#[cfg(windows)]
fn disk_text(path: &std::path::Path) -> Option<&str> {
    strict_drive_text(path.to_str()?)
}

fn canonical_exact(path: &std::path::Path) -> bool {
    // Called only after root-outward metadata checks: do not resolve a known reparse point.
    let Ok(actual) = std::fs::canonicalize(path) else {
        return false;
    };
    #[cfg(windows)]
    {
        disk_text(path)
            .zip(disk_text(&actual))
            .is_some_and(|(asked, resolved)| asked == resolved)
    }
    #[cfg(not(windows))]
    {
        actual == path
    }
}

#[cfg(windows)]
fn fixed_drive(path: &std::path::Path) -> bool {
    use std::path::{Component, Prefix};
    use windows::Win32::Storage::FileSystem::{GetDriveTypeW, QueryDosDeviceW};
    use windows::core::PCWSTR;
    let Some(Component::Prefix(prefix)) = path.components().next() else {
        return false;
    };
    let letter = match prefix.kind() {
        Prefix::Disk(letter) | Prefix::VerbatimDisk(letter) => letter,
        _ => return false,
    };
    let root = [u16::from(letter), b':' as u16, b'\\' as u16, 0];
    // SAFETY: the root is a NUL-terminated drive name. This asks mount metadata only.
    if unsafe { GetDriveTypeW(PCWSTR(root.as_ptr())) } != 3 {
        return false;
    } // DRIVE_FIXED
    let device = [u16::from(letter), b':' as u16, 0];
    let mut target = [0u16; 1024];
    // SAFETY: a NUL-terminated drive name and a valid output slice.
    let n = unsafe { QueryDosDeviceW(PCWSTR(device.as_ptr()), Some(&mut target)) };
    if n == 0 || n as usize > target.len() {
        return false;
    }
    let end = target.iter().position(|c| *c == 0).unwrap_or(target.len());
    let name = String::from_utf16_lossy(&target[..end]);
    // Refuse SUBST/redirected DOS aliases, network and ambiguous device mappings.
    name.strip_prefix(r"\Device\HarddiskVolume")
        .is_some_and(|suffix| {
            !suffix.is_empty() && suffix.bytes().all(|byte| byte.is_ascii_digit())
        })
}

fn plain_components(path: &std::path::Path) -> bool {
    path.is_absolute()
        && !path.components().any(|component| {
            matches!(
                component,
                std::path::Component::CurDir | std::path::Component::ParentDir
            )
        })
}

fn plain_local_ancestry(path: &std::path::Path) -> bool {
    if !plain_components(path) {
        return false;
    }
    #[cfg(windows)]
    if disk_text(path).is_none() || !fixed_drive(path) {
        return false;
    }
    // Root first: never inspect a child through an unchecked reparse ancestor.
    let ancestors: Vec<_> = path.ancestors().collect();
    ancestors.iter().rev().all(|ancestor| {
        let Ok(info) = std::fs::symlink_metadata(ancestor) else {
            return false;
        };
        if !info.is_dir() || info.file_type().is_symlink() {
            return false;
        }
        #[cfg(windows)]
        {
            use std::os::windows::fs::MetadataExt as _;
            const DISALLOWED: u32 = 0x400 | 0x1000 | 0x40000 | 0x400000;
            if info.file_attributes() & DISALLOWED != 0 {
                return false;
            }
        }
        canonical_exact(ancestor)
    })
}

fn plain_fixture_entry(path: &std::path::Path) -> bool {
    #[cfg(windows)]
    if disk_text(path).is_none() {
        return false;
    }
    let Ok(info) = std::fs::symlink_metadata(path) else {
        return false;
    };
    if info.file_type().is_symlink() || !(info.is_file() || info.is_dir()) {
        return false;
    }
    #[cfg(windows)]
    {
        use std::os::windows::{
            fs::{MetadataExt as _, OpenOptionsExt as _},
            io::AsRawHandle as _,
        };
        use windows::Win32::{
            Foundation::HANDLE,
            Storage::FileSystem::{BY_HANDLE_FILE_INFORMATION, GetFileInformationByHandle},
        };
        const DISALLOWED: u32 = 0x400 | 0x1000 | 0x40000 | 0x400000;
        if info.file_attributes() & DISALLOWED != 0 {
            return false;
        }
        if info.is_file() {
            use windows::Win32::Storage::FileSystem::{
                FILE_FLAG_OPEN_REPARSE_POINT, FILE_SHARE_DELETE, FILE_SHARE_READ, FILE_SHARE_WRITE,
            };
            let Ok(file) = std::fs::OpenOptions::new()
                .access_mode(0)
                .share_mode(FILE_SHARE_READ.0 | FILE_SHARE_WRITE.0 | FILE_SHARE_DELETE.0)
                .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT.0)
                .open(path)
            else {
                return false;
            };
            let mut attributes = BY_HANDLE_FILE_INFORMATION::default();
            // SAFETY: file owns this live read-only handle, output points at a valid structure.
            if unsafe {
                GetFileInformationByHandle(HANDLE(file.as_raw_handle()), &raw mut attributes)
            }
            .is_err()
                || attributes.nNumberOfLinks != 1
                || attributes.dwFileAttributes & DISALLOWED != 0
            {
                return false;
            }
        }
    }
    #[cfg(unix)]
    if info.is_file() {
        use std::os::unix::fs::MetadataExt as _;
        if info.nlink() != 1 {
            return false;
        }
    }
    canonical_exact(path)
}

fn within_fixture(root: &std::path::Path, path: &std::path::Path) -> bool {
    #[cfg(windows)]
    let (root, path) = {
        let Some(root) = disk_text(root) else {
            return false;
        };
        let Some(path) = disk_text(path) else {
            return false;
        };
        (std::path::Path::new(root), std::path::Path::new(path))
    };
    if !plain_components(path) || !path.starts_with(root) || !plain_local_ancestry(root) {
        return false;
    }
    path.ancestors()
        .take_while(|ancestor| *ancestor != root)
        .collect::<Vec<_>>()
        .into_iter()
        .rev()
        .all(plain_fixture_entry)
}

/// User file reads are confined to the reviewed synthetic local fixture. This preflight is
/// not a hostile-race-proof sandbox. Acceptance requires an exclusive disposable account.
pub(crate) fn allowed_fixture_path(path: &std::path::Path) -> bool {
    if !ENABLED {
        return true;
    }
    fixture_root().is_some_and(|root| within_fixture(&root, path) && plain_tree(&root))
}

/// Same fixture root after normalizing the one permitted verbatim-prefix spelling.
fn same_fixture_path(a: &std::path::Path, b: &std::path::Path) -> bool {
    #[cfg(windows)]
    {
        disk_text(a).zip(disk_text(b)).is_some_and(|(a, b)| a == b)
    }
    #[cfg(not(windows))]
    {
        a == b
    }
}

/// Every source or deletion must be a descendant, never either spelling of the root.
pub(crate) fn fixture_item_path(path: &std::path::Path) -> bool {
    if !ENABLED {
        return true;
    }
    fixture_root().is_some_and(|root| {
        !same_fixture_path(&root, path) && within_fixture(&root, path) && plain_tree(&root)
    })
}

/// Validate a prospective new name, before a file that does not exist can reach the OS.
pub(crate) fn permitted_fixture_name(name: &str) -> bool {
    !ENABLED || plain_win32_name(name)
}

/// Explicit operations may recurse through sources; recheck the entire bounded test fixture
/// before each mutation. Refuse a foreign link/offline entry rather than following it.
pub(crate) fn fixture_tree_plain() -> bool {
    if !ENABLED {
        return true;
    }
    fixture_root().is_some_and(|root| plain_tree(&root))
}

fn plain_tree(root: &std::path::Path) -> bool {
    if !plain_local_ancestry(root) {
        return false;
    }
    let mut todo = vec![(root.to_path_buf(), 0usize)];
    let mut seen = 0usize;
    while let Some((dir, depth)) = todo.pop() {
        if depth > 16 || !plain_fixture_entry(&dir) {
            return false;
        }
        let Ok(entries) = std::fs::read_dir(&dir) else {
            return false;
        };
        for entry in entries {
            let Ok(entry) = entry else { return false };
            seen += 1;
            let path = entry.path();
            if seen > 1024 || !plain_fixture_entry(&path) {
                return false;
            }
            let Ok(kind) = entry.file_type() else {
                return false;
            };
            if kind.is_dir() {
                todo.push((path, depth + 1));
            } else if !kind.is_file() {
                return false;
            }
        }
    }
    true
}

/// No ARKE_* environment overrides except the launcher's two disable-only flags.
pub(crate) fn permitted_environment_name(name: &str) -> bool {
    let name = name.to_ascii_uppercase();
    !name.starts_with("ARKE_")
        || matches!(
            name.as_str(),
            "ARKE_NO_FOLDER_HANDLER" | "ARKE_NO_SHELL_WINDOW"
        )
}

/// A distinct package prepared into a previously nonexistent directory. Data must be
/// empty; neither a marker nor an older package/root can satisfy this launch check.
pub(crate) fn permitted_package(data: Option<&std::path::Path>) -> bool {
    let Some(data) = data else { return false };
    if !permitted_root(Some(data)) {
        return false;
    }
    let Some(parent) = data.parent() else {
        return false;
    };
    let allowed = [
        "greyhaven-pilot-v2-data",
        FIXTURE_DIR,
        "greyhaven-explorer.exe",
        "Launch-Greyhaven.cmd",
        "README-PILOT.txt",
        "manifest.json",
        "LICENSE",
        "NOTICE",
        "TRADEMARK.md",
        "THIRD_PARTY_LICENSES.md",
        "THIRD_PARTY_NOTICES.md",
    ];
    std::fs::read_dir(parent).is_ok_and(|entries| {
        let mut seen = std::collections::HashSet::new();
        let valid = entries.into_iter().all(|result| {
            let Ok(entry) = result else { return false };
            let name = entry.file_name();
            let Some(name) = name.to_str() else {
                return false;
            };
            let Ok(kind) = entry.file_type() else {
                return false;
            };
            let expected_dir = matches!(name, "greyhaven-pilot-v2-data" | FIXTURE_DIR);
            allowed.contains(&name)
                && seen.insert(name.to_owned())
                && (if expected_dir {
                    kind.is_dir()
                } else {
                    kind.is_file()
                })
                && plain_fixture_entry(&entry.path())
        });
        valid && seen.len() == allowed.len()
    })
}

/// A real product data directory; all its ancestors must be real non-reparse directories.
/// Authorization creates no directory or marker. This is not an OS sandbox.
pub(crate) fn permitted_root(path: Option<&std::path::Path>) -> bool {
    let Some(path) = path else { return false };
    path.file_name() == Some(std::ffi::OsStr::new("greyhaven-pilot-v2-data"))
        && plain_local_ancestry(path)
        && std::fs::read_dir(path).is_ok_and(|mut entries| entries.next().is_none())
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
            "--indexd",
            "--uninstall",
            "--restore-explorer",
            "--register-elevated",
            "--unregister-elevated",
            "--grant-folder-access",
            "--com-check",
            "--background",
            "--quit",
            "--api",
            "--after-update",
            "--from-setup",
            "--search",
            "--bench",
            "-Embedding",
            "/Embedding",
            "--embedding",
            "--RESTORE-EXPLORER",
            "--check-listing",
            "--relaunched",
            "--place",
            "--unknown",
            "--",
            "--phone-host",
            "--pick-file",
            "--shell-host",
            "--overlay-host",
        ] {
            assert_eq!(classify(&[flag]), None, "{flag}");
            assert_eq!(classify(&["--new-window", flag]), None, "{flag}");
            assert_eq!(classify(&["--version", flag]), None, "{flag}");
        }
        assert_eq!(classify(&["--version"]), Some(Entry::Version));
        for args in [
            &[][..],
            &["--no-resident"],
            &["--new-window"],
            &[r"C:\synthetic"],
            &["--new-window", r"C:\synthetic"],
            &[r"\\?\C:\synthetic"],
        ] {
            assert_eq!(classify(args), Some(Entry::Window), "{args:?}");
        }
        for path in [
            r"\\server\share",
            "sftp://host",
            r"\\?\GLOBALROOT\Device\x",
            "C:relative",
            "C:\\folder:stream",
        ] {
            assert_eq!(classify(&[path]), None, "{path}");
        }
        for flag in ["--thumb-host", "--video-host"] {
            assert_eq!(classify(&[flag]), None);
            assert_eq!(classify(&[flag, "--api"]), None);
        }
        assert_eq!(classify(&["--shell-host", "--spare"]), None);
        assert_eq!(classify(&["--thumb-host", "--spare"]), None);
    }

    #[test]
    fn strict_win32_names_and_alias_spellings_are_refused_before_metadata() {
        for path in [
            r"C:\fixture.\a",
            r"C:\fixture \a",
            r"C:\fixture\.\a",
            r"C:\fixture\..\a",
            r"C:\fixture\\a",
            r"C:\fixture\a:stream",
            r"C:\fixture\NUL.txt",
            r"C:\fixture\COM¹",
            r"C:\fixture\LPT².txt",
            r"C:\fixture\CONIN$",
            r"C:\fixture\a.",
            r"C:\fixture\ a",
            r"C:\fixture\a ",
            "C:/fixture",
            r"\\server\share",
            r"\\.\C:\fixture",
            r"\\?\GLOBALROOT\Device\HarddiskVolume1",
            r"\\?\UNC\server\share",
        ] {
            assert!(!local_drive_path(path), "{path}");
        }
        for name in [
            "CON", "nul.txt", "LPT1.log", "COM³", "CONOUT$", "foo.", "a:b", "a/b", "a\\b", ".",
            "..", " x", "x ",
        ] {
            assert!(!plain_win32_name(name), "{name}");
        }
        assert!(plain_win32_name("fixture-1.txt"));
        assert!(plain_win32_name("fixture two"));
        assert_eq!(
            strict_drive_text(r"C:\fixture"),
            strict_drive_text(r"\\?\C:\fixture")
        );
        assert_ne!(
            strict_drive_text(r"C:\fixture"),
            strict_drive_text(r"C:\FIXTURE")
        );
        assert_ne!(
            strict_drive_text(r"C:\fixture"),
            strict_drive_text(r"C:\FIXTUR~1")
        );
    }

    #[test]
    #[cfg(unix)]
    fn bounded_whole_tree_refuses_foreign_entry_even_if_requested_file_is_plain() {
        let base = std::env::temp_dir()
            .canonicalize()
            .unwrap()
            .join(format!("greyhaven-bounded-{}", std::process::id()));
        std::fs::create_dir(&base).unwrap();
        let root = base.join("fixture");
        std::fs::create_dir(&root).unwrap();
        let one = root.join("one");
        std::fs::write(&one, b"keep").unwrap();
        assert!(within_fixture(&root, &one));
        assert!(plain_tree(&root));
        let foreign = base.join("outside");
        std::fs::write(&foreign, b"outside").unwrap();
        let alias = root.join("foreign");
        std::os::unix::fs::symlink(&foreign, &alias).unwrap();
        assert!(within_fixture(&root, &one));
        assert!(!plain_tree(&root));
        std::fs::remove_file(alias).unwrap();
        for i in 0..1024 {
            std::fs::write(root.join(format!("scratch-{i}")), b"x").unwrap();
        }
        assert!(!plain_tree(&root));
        assert!(same_fixture_path(&root, &root));
        assert!(!same_fixture_path(&root, &one));
        assert_eq!(std::fs::read(&foreign).unwrap(), b"outside");
        std::fs::remove_dir_all(root).unwrap();
        std::fs::remove_file(foreign).unwrap();
        std::fs::remove_dir(base).unwrap();
    }

    #[test]
    #[cfg(unix)]
    fn fixture_rejects_foreign_hardlink_and_symlink() {
        let base = std::env::temp_dir()
            .canonicalize()
            .unwrap()
            .join(format!("greyhaven-fixture-{}", std::process::id()));
        std::fs::create_dir(&base).unwrap();
        let root = base.join("fixtures");
        std::fs::create_dir(&root).unwrap();
        let foreign = base.join("foreign");
        std::fs::write(&foreign, b"keep").unwrap();
        let own = root.join("own");
        std::fs::write(&own, b"fixture").unwrap();
        assert!(within_fixture(&root, &own));
        assert!(!within_fixture(&root, &foreign));
        assert!(plain_tree(&root));
        let link = root.join("hardlink");
        std::fs::hard_link(&foreign, &link).unwrap();
        assert!(!within_fixture(&root, &link));
        assert!(!plain_tree(&root));
        std::fs::remove_file(link).unwrap();
        let alias = root.join("alias");
        std::os::unix::fs::symlink(&foreign, &alias).unwrap();
        assert!(!within_fixture(&root, &alias));
        assert!(!plain_tree(&root));
        std::fs::remove_file(alias).unwrap();
        assert_eq!(std::fs::read(&foreign).unwrap(), b"keep");
        assert!(plain_tree(&root));
        std::fs::remove_file(own).unwrap();
        std::fs::remove_file(foreign).unwrap();
        std::fs::remove_dir(root).unwrap();
        std::fs::remove_dir(base).unwrap();
    }

    #[test]
    fn package_requires_exact_new_shape_and_never_adopts_old_profile() {
        let parent = std::env::temp_dir()
            .canonicalize()
            .unwrap()
            .join(format!("greyhaven-package-{}", std::process::id()));
        std::fs::create_dir(&parent).unwrap();
        let data = parent.join("greyhaven-pilot-v2-data");
        let fixtures = parent.join(FIXTURE_DIR);
        std::fs::create_dir(&data).unwrap();
        std::fs::create_dir(&fixtures).unwrap();
        assert!(!permitted_package(Some(&data)));
        let files = [
            "greyhaven-explorer.exe",
            "Launch-Greyhaven.cmd",
            "README-PILOT.txt",
            "manifest.json",
            "LICENSE",
            "NOTICE",
            "TRADEMARK.md",
            "THIRD_PARTY_LICENSES.md",
            "THIRD_PARTY_NOTICES.md",
        ];
        for name in files {
            std::fs::write(parent.join(name), b"fixture").unwrap();
        }
        assert!(permitted_package(Some(&data)));
        let old = parent.join("greyhaven-data");
        std::fs::create_dir(&old).unwrap();
        std::fs::write(old.join("settings.json"), b"foreign").unwrap();
        assert!(!permitted_package(Some(&data)));
        assert_eq!(
            std::fs::read(old.join("settings.json")).unwrap(),
            b"foreign"
        );
        std::fs::remove_file(old.join("settings.json")).unwrap();
        std::fs::remove_dir(old).unwrap();
        assert!(permitted_package(Some(&data)));
        for name in files {
            std::fs::remove_file(parent.join(name)).unwrap();
        }
        std::fs::remove_dir(data).unwrap();
        std::fs::remove_dir(fixtures).unwrap();
        std::fs::remove_dir(parent).unwrap();
    }

    #[test]
    fn environment_cannot_opt_in_to_hooks_or_automation() {
        for name in [
            "ARKE_WIN_E_HOOK",
            "ARKE_EARLY_TAKEOVER",
            "ARKE_TEST_COMMANDS",
            "arke_test_proxy",
            "ARKE_THEME",
            "ARKE_RELEASES_REPO",
            "ARKE_DEMO_PHONE",
            "ARKE_TAKEOVER_TEST_ROOT",
            "ARKE_FUTURE_FLAG",
        ] {
            assert!(!permitted_environment_name(name), "{name}");
        }
        for name in [
            "PATH",
            "TEMP",
            "ARKE_NO_FOLDER_HANDLER",
            "ARKE_NO_SHELL_WINDOW",
        ] {
            assert!(permitted_environment_name(name), "{name}");
        }
    }

    #[test]
    fn requires_real_product_directory_and_real_ancestors_without_creating_anything() {
        let root = std::env::temp_dir()
            .canonicalize()
            .unwrap()
            .join(format!("greyhaven-pilot-policy-{}", std::process::id()));
        std::fs::create_dir(&root).unwrap();
        let correct = root.join("greyhaven-pilot-v2-data");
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
        std::fs::write(correct.join("foreign"), b"keep").unwrap();
        assert!(!permitted_root(Some(&correct)));
        assert_eq!(std::fs::read(correct.join("foreign")).unwrap(), b"keep");
        std::fs::remove_file(correct.join("foreign")).unwrap();
        std::fs::remove_dir(&correct).unwrap();
        #[cfg(unix)]
        {
            std::os::unix::fs::symlink(&wrong, &correct).unwrap();
            assert!(!permitted_root(Some(&correct)));
            std::fs::remove_file(&correct).unwrap();
            let nested = wrong.join("greyhaven-pilot-v2-data");
            std::fs::create_dir(&nested).unwrap();
            let alias = root.join("alias");
            std::os::unix::fs::symlink(&wrong, &alias).unwrap();
            assert!(!permitted_root(Some(
                &alias.join("greyhaven-pilot-v2-data")
            )));
            std::fs::remove_file(&alias).unwrap();
            std::fs::remove_dir(&nested).unwrap();
        }
        std::fs::remove_dir(&wrong).unwrap();
        std::fs::remove_dir(&root).unwrap();
    }
}

#[cfg(test)]
mod shell_guard_tests {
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
