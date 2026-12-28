# SPDX-License-Identifier: AGPL-3.0-only
import hashlib
import json
import struct
import tempfile
import unittest
from pathlib import Path
from prepare import prepare, verify_pe, BASE, NOTICE_FILES


def fixture(machine=0x8664, characteristic=0x0002):
    # Non-executable header fixture; tests format guards only.
    data = bytearray(128)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 64)
    data[64:68] = b"PE\0\0"
    struct.pack_into("<H", data, 68, machine)
    struct.pack_into("<H", data, 86, characteristic)
    return data


class PackageTest(unittest.TestCase):
    def test_new_folder_only_and_provenance(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            exe = root / "greyhaven-explorer.exe"
            exe.write_bytes(fixture())
            digest = hashlib.sha256(exe.read_bytes()).hexdigest()
            legacy = root / "Arke"
            legacy.mkdir()
            external = legacy / "settings.json"
            external.write_text("untouched")
            target = root / "Pilot"
            prepare(exe, target, digest, "0" * 40)
            self.assertEqual(external.read_text(), "untouched")
            self.assertEqual((target / "greyhaven-explorer.exe").read_bytes(), exe.read_bytes())
            self.assertEqual(list((target / "greyhaven-pilot-v2-data").iterdir()), [])
            self.assertEqual(list((target / "greyhaven-pilot-v2-fixtures").iterdir()), [])
            self.assertTrue(all((target / name).is_file() for name in NOTICE_FILES))
            manifest = json.loads((target / "manifest.json").read_text())
            self.assertEqual(manifest["reviewed_general_base"], BASE)
            self.assertEqual(manifest["storage_policy"], "ephemeral-v2-memory-only")
            self.assertEqual(manifest["identity_directory"], "greyhaven-pilot-v2-data")
            self.assertEqual(manifest["synthetic_fixture_directory"], "greyhaven-pilot-v2-fixtures")
            self.assertEqual(manifest["executable_sha256"], digest)
            with self.assertRaises(FileExistsError):
                prepare(exe, target, digest, "0" * 40)

    def test_wrong_hash_wrong_name_and_non_x64(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            exe = root / "greyhaven-explorer.exe"
            for raw in (b"not PE", fixture(0x14c), fixture(characteristic=0x2002)):
                exe.write_bytes(raw)
                with self.assertRaises(ValueError):
                    verify_pe(exe, hashlib.sha256(raw).hexdigest())
            exe.write_bytes(fixture())
            with self.assertRaises(ValueError):
                verify_pe(exe, "1" * 64)
            other = root / "arke.exe"
            other.write_bytes(exe.read_bytes())
            with self.assertRaises(ValueError):
                verify_pe(other, hashlib.sha256(other.read_bytes()).hexdigest())
            with self.assertRaises(ValueError):
                prepare(exe, root / "Pilot", "0" * 64, "bad")
            self.assertFalse((root / "Pilot").exists())

    def test_nested_symlink_output_ancestry_is_refused(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            exe = root / "greyhaven-explorer.exe"
            exe.write_bytes(fixture())
            real = root / "real"
            real.mkdir()
            alias = root / "alias"
            try:
                alias.symlink_to(real, target_is_directory=True)
            except OSError:
                self.skipTest("symlink creation not available")
            with self.assertRaises(ValueError):
                prepare(exe, alias / "Pilot", hashlib.sha256(exe.read_bytes()).hexdigest(), "0" * 40)
            self.assertFalse((real / "Pilot").exists())


if __name__ == "__main__":
    unittest.main()
