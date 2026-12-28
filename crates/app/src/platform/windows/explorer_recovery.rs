// Copyright (C) 2026 Koimsurai
// SPDX-License-Identifier: AGPL-3.0-only
// Additional terms under section 7 of the license: see NOTICE.

// Copyright (C) 2026 Arke-Priest contributors

//! First pilot: independent per-user Explorer recovery. No machine writes, native Win+E
//! hook, Explorer window interception, or legacy no-backup reset.

use std::io::Write as _;
use std::os::windows::process::CommandExt as _;
use std::path::{Path, PathBuf};

const SCRIPT: &str = include_str!(concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/../../tools/explorer-recovery/Restore-Explorer.ps1"
));
const RECOVERY_DIR: &str = "ArkeExplorerRecovery";
const SNAPSHOT: &str = "explorer-user.json";
const GUARD: &str = "explorer-user.json.recovery-block";
const SCRIPT_NAME: &str = "Restore-Explorer.ps1";

pub(crate) struct Recovery {
    dir: PathBuf,
}

impl Recovery {
    pub(crate) fn new() -> Option<Self> {
        let root = crate::paths::roaming_root()?;
        root.is_absolute().then(|| Self {
            dir: root.join(RECOVERY_DIR),
        })
    }

    fn script(&self) -> PathBuf {
        self.dir.join(SCRIPT_NAME)
    }

    fn snapshot(&self) -> PathBuf {
        self.dir.join(SNAPSHOT)
    }

    pub(crate) fn guard(&self) -> PathBuf {
        self.dir.join(GUARD)
    }

    pub(crate) fn has_snapshot(&self) -> bool {
        self.snapshot().try_exists().unwrap_or(false)
    }

    // Unknown path state fails closed; capture may only occur on explicit opt-in.
    fn snapshot_exists(&self) -> Result<bool, String> {
        self.snapshot().try_exists().map_err(|e| e.to_string())
    }

    fn blocked(&self) -> bool {
        self.guard().try_exists().unwrap_or(true)
    }

    fn ensure_script(&self) -> Result<(), String> {
        if crate::standalone_pilot::ACTIVE {
            return Err("standalone pilot: recovery capture disabled".into());
        }
        std::fs::create_dir_all(&self.dir).map_err(|e| e.to_string())?;
        let path = self.script();
        match std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&path)
        {
            Ok(mut file) => {
                file.write_all(SCRIPT.as_bytes())
                    .map_err(|e| e.to_string())?;
                file.sync_all().map_err(|e| e.to_string())?;
            }
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {}
            Err(e) => return Err(e.to_string()),
        }
        self.verify_script()
    }

    // Do not execute a modified or unexpected retained helper, even after an update.
    fn verify_script(&self) -> Result<(), String> {
        let bytes = std::fs::read(self.script()).map_err(|e| e.to_string())?;
        if bytes != SCRIPT.as_bytes() {
            return Err(
                "retained recovery helper differs from bundled helper; recovery review required"
                    .into(),
            );
        }
        Ok(())
    }

    fn run(&self, action: &str, exe: &Path, managed_restore: bool) -> Result<(), String> {
        self.verify_script()?;
        let root = std::env::var_os("SystemRoot")
            .map(PathBuf::from)
            .filter(|path| path.is_absolute())
            .ok_or("Windows SystemRoot unavailable")?;
        let powershell = root.join(r"System32\WindowsPowerShell\v1.0\powershell.exe");
        let mut command = std::process::Command::new(powershell);
        command
            .creation_flags(0x08000000)
            .args(["-NoProfile", "-NonInteractive", "-File"])
            .arg(self.script())
            .args(["-Action", action, "-Scope", "User", "-SnapshotPath"])
            .arg(self.snapshot())
            .arg("-ExePath")
            .arg(exe);
        if managed_restore {
            command
                .arg("-ManagedAppPid")
                .arg(std::process::id().to_string());
        }
        let output = command.output().map_err(|e| e.to_string())?;
        if output.status.success() {
            Ok(())
        } else {
            Err(format!(
                "independent recovery helper returned {}",
                output.status
            ))
        }
    }

    pub(crate) fn prepare(&self, exe: &Path, explicit: bool) -> Result<(), String> {
        if crate::standalone_pilot::ACTIVE {
            return Err("standalone pilot: new Explorer integration disabled".into());
        }
        if self.blocked() {
            return Err("Explorer recovery guard is present; integration remains blocked".into());
        }
        if !self.snapshot_exists()? {
            if !explicit {
                return Err(
                    "no original snapshot; explicit opt-in required before any integration".into(),
                );
            }
            self.ensure_script()?;
            self.run("Capture", exe, false)?;
        }
        self.run("Plan", exe, false)?;
        if self.blocked() {
            return Err("Explorer recovery began; integration remains blocked".into());
        }
        Ok(())
    }

    pub(crate) fn restore(&self, exe: &Path) -> Result<(), String> {
        if crate::standalone_pilot::ACTIVE {
            crate::standalone_pilot::require_snapshot(self.snapshot_exists())?;
        } else if !self.snapshot_exists()? {
            return Err(
                "original recovery snapshot is missing; refusing legacy registry deletion".into(),
            );
        }
        self.run("Restore", exe, true)
    }
}

pub(crate) fn guard_present() -> bool {
    Recovery::new().is_none_or(|recovery| recovery.blocked())
}

#[cfg(all(test, feature = "standalone-pilot"))]
mod standalone_tests {
    use super::*;

    #[test]
    fn standalone_pilot_refuses_capture_before_touching_path() {
        let recovery = Recovery {
            dir: PathBuf::from(r"C:\SyntheticNoIO\NeverCreate"),
        };
        // Both paths return before filesystem operations, irrespective of
        // the directory/snapshot/guard state.
        assert!(
            recovery
                .prepare(Path::new(r"C:\Synthetic\arke.exe"), true)
                .is_err()
        );
        assert!(recovery.ensure_script().is_err());
    }
}
