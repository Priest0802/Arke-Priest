#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Prepare a NEW portable-only folder from a reviewed Windows pilot build; do not execute it."""
import argparse
import hashlib
import json
import re
import shutil
import stat
import struct
from pathlib import Path

BASE = "2de1f609ef5d36c3f3476fec4f1af8c7a0a2aa29"
ROOT = Path(__file__).resolve().parents[2]
NOTICE_FILES = ("LICENSE", "NOTICE", "TRADEMARK.md",
                "THIRD_PARTY_LICENSES.md", "THIRD_PARTY_NOTICES.md")
LAUNCHER = b"""@echo off\r
setlocal\r
cd /d "%~dp0"\r
set "ARKE_NO_FOLDER_HANDLER=1"\r
set "ARKE_NO_SHELL_WINDOW=1"\r
start "" /wait "%~dp0greyhaven-explorer.exe" --no-resident\r
exit /b %errorlevel%\r
"""
READ_ME = """Greyhaven Explorer — private standalone pilot, based on Arke.
Use only disposable synthetic folders during acceptance. Never run elevated,
connect production shares, transfer real files, pin to the taskbar, or copy
prior Arke settings into greyhaven-pilot-v2-data. No installer or Explorer takeover.
The identity folder must stay empty; settings, history and caches are memory-only
and reset when the process closes. Work only in greyhaven-pilot-v2-fixtures.
Network, portable devices, archive operations, external/virtual drag staging,
native handlers/reveal, previews, settings import/export, OS file clipboard
and recycle/restore/purge are unavailable. No silent conversion to permanent
delete. Use direct synthetic in-app browsing only until separately approved
runtime file-operation checks. Use an exclusive disposable
offline standard-user Windows VM; this is not an OS sandbox.
Launch only with Launch-Greyhaven.cmd. Close all pilot windows to exit.
To remove: verify the pilot processes ended and remove only this exact folder.
Never invoke legacy uninstall or restore-explorer or edit registry settings.
Do not delete Windows Explorer, Arke, or external data.
manifest.json records expected build provenance and SHA-256. This package is not
a release. Windows itself may maintain ordinary metadata. No real-file rollout.
Keep this folder if you need to retain test evidence.
"""


def sha256_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def real_ancestry(path):
    # A new package must live under an existing real directory, not a symlink or
    # Windows reparse/junction ancestor. Does not create the supplied path.
    for ancestor in (path, *path.parents):
        info = ancestor.lstat()
        if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & 0x400):
            return False
    return True


def verify_pe(path, expected_hash):
    if path.is_symlink() or not path.is_file() or path.name.lower() != "greyhaven-explorer.exe":
        raise ValueError("Expected exact regular greyhaven-explorer.exe from reviewed build")
    if not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
        raise ValueError("Expected exact lowercase SHA-256")
    if sha256_file(path) != expected_hash:
        raise ValueError("Executable hash mismatch")
    with path.open("rb") as stream:
        dos = stream.read(64)
        if len(dos) != 64 or dos[:2] != b"MZ":
            raise ValueError("Invalid DOS/PE header")
        offset = struct.unpack_from("<I", dos, 0x3C)[0]
        if offset < 64 or offset > path.stat().st_size - 24:
            raise ValueError("Invalid PE offset")
        stream.seek(offset)
        header = stream.read(24)
        if (header[:4] != b"PE\0\0" or struct.unpack_from("<H", header, 4)[0] != 0x8664
                or not struct.unpack_from("<H", header, 22)[0] & 0x0002
                or struct.unpack_from("<H", header, 22)[0] & 0x2000):
            raise ValueError("Expected x64 executable PE, not DLL")


def prepare(exe, output, expected_hash, pilot_commit):
    if not re.fullmatch(r"[0-9a-f]{40}", pilot_commit):
        raise ValueError("Expected exact reviewed pilot commit SHA")
    if output.exists() or output.is_symlink():
        raise FileExistsError("Output folder already exists; never overwrite")
    if not real_ancestry(output.absolute().parent):
        raise ValueError("Expected existing real output ancestry")
    verify_pe(exe, expected_hash)
    for name in NOTICE_FILES:
        if not (ROOT / name).is_file():
            raise ValueError("Required legal notice missing: " + name)
    output.mkdir(mode=0o700, exist_ok=False)
    (output / "greyhaven-pilot-v2-data").mkdir(mode=0o700)
    (output / "greyhaven-pilot-v2-fixtures").mkdir(mode=0o700)
    copied = output / "greyhaven-explorer.exe"
    # Exclusive destination; review source signature/provenance separately.
    with exe.open("rb") as src, copied.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    if sha256_file(copied) != expected_hash:
        raise ValueError("Copy mismatch: discard only this incomplete test package")
    for name in NOTICE_FILES:
        shutil.copyfile(ROOT / name, output / name)
    (output / "Launch-Greyhaven.cmd").write_bytes(LAUNCHER)
    (output / "README-PILOT.txt").write_text(READ_ME, encoding="utf-8")
    (output / "manifest.json").write_text(json.dumps({
        "product": "Greyhaven Explorer", "origin": "Based on Arke",
        "distribution": "disposable standalone Windows x64 acceptance pilot; no installer",
        "storage_policy": "ephemeral-v2-memory-only",
        "identity_directory": "greyhaven-pilot-v2-data",
        "synthetic_fixture_directory": "greyhaven-pilot-v2-fixtures",
        "reviewed_general_base": BASE, "reviewed_pilot_commit": pilot_commit,
        "executable_sha256": expected_hash, "required_build_feature": "standalone-pilot",
    }, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--pilot-commit", required=True)
    args = parser.parse_args()
    try:
        prepare(args.exe, args.output, args.sha256, args.pilot_commit)
    except (OSError, ValueError) as err:
        parser.exit(1, f"Pilot package not prepared: {err}\n")
    print("Prepared new standalone folder only. Nothing launched or installed.")


if __name__ == "__main__":
    main()
