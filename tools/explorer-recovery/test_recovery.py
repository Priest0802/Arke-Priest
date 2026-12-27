"""Run the actual PowerShell CLI with synthetic registry fixtures only."""
import json
import os
import pathlib
import subprocess
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).with_name("Restore-Explorer.ps1")
PWSH = os.getenv("PWSH", "pwsh")
ROOT = r"Software\Classes"
COM = "{8F3B6C21-4E7A-4D2B-9C5E-A1D04F7E3340}"
WIN_E = "{52205fd8-5dfb-447d-801a-d0b52f2e83e1}"
STOCK = "{11dbb47c-a525-400b-9e80-a54615a090c0}"
HOMES = ("{679f85cb-0220-4080-b29b-5540cc05aab6}", "{f874310e-b6b7-47dc-bc84-b9e6b38f5903}", "{20D04FE0-3AEA-1069-A2D8-08002B30309D}")
EXE = r"C:\Arke-Priest\arke.exe"
OPEN = ROOT + r"\Folder\shell\open\command"
COM_KEY = ROOT + "\\CLSID\\" + COM + r"\LocalServer32"


def raw(kind, data):
    return {"kind": kind, "data": data.hex()}


def sz(text):
    return raw(1, (text + "\0").encode("utf-16le"))


def value(key, name, data):
    return {"key": key, "name": name, "raw": data}


def add(fixture, key, name, data):
    fixture["values"] = [v for v in fixture["values"] if (v["key"].lower(), v["name"].lower()) != (key.lower(), name.lower())]
    fixture["values"].append(value(key, name, data))
    while len(key) > len(ROOT):
        if key not in fixture["keys"]:
            fixture["keys"].append(key)
        key = key.rsplit("\\", 1)[0]


def normal(fixture):
    return sorted(fixture["keys"]), sorted(fixture["values"], key=lambda v: (v["key"], v["name"]))


def integrated(fixture):
    for verb, suffix in (("open", ' "%1"'), ("explore", ' "%1"'), ("opennewwindow", ' --new-window "%1"')):
        key = ROOT + "\\Folder\\shell\\" + verb + "\\command"
        add(fixture, key, "", sz('"' + EXE + '"' + suffix))
        add(fixture, key, "DelegateExecute", sz(COM))
    key = ROOT + "\\CLSID\\" + WIN_E + "\\shell\\opennewwindow\\command"
    add(fixture, key, "", sz('"' + EXE + '" --home'))
    add(fixture, key, "DelegateExecute", sz(""))
    for guid in HOMES:
        key = ROOT + "\\CLSID\\" + guid + "\\shell\\opennewwindow"
        add(fixture, key, "LaunchExplorerFlags", raw(4, b"\x01\0\0\0"))
        add(fixture, key, "OnlyInBrowserWindow", sz(""))
        add(fixture, key, "MultiSelectModel", sz("Document"))
        add(fixture, key + "\\command", "DelegateExecute", sz(STOCK))
    add(fixture, COM_KEY, "", sz('"' + EXE + '"'))


class Recovery(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.temp.name)
        self.fixture = self.dir / "registry.json"
        self.snapshot = self.dir / "snapshot.json"
        self.baseline = {"host": "SYNTHETIC-WINDOWS", "user": "S-1-5-21-1-2-3-1001", "keys": [ROOT + "\\CLSID"], "values": []}
        self.save(self.baseline)

    def tearDown(self):
        self.temp.cleanup()

    def save(self, fixture):
        self.fixture.write_text(json.dumps(fixture))

    def load(self):
        return json.loads(self.fixture.read_text())

    def cli(self, action, scope="User", expect=0):
        cmd = [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPT), "-Action", action, "-Scope", scope, "-SnapshotPath", str(self.snapshot), "-ExePath", EXE, "-FixturePath", str(self.fixture)]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, expect, p.stdout + "\n" + p.stderr)
        return p.stdout + p.stderr

    def test_roundtrip_typed_prior_and_missing(self):
        # REG_EXPAND_SZ, REG_BINARY, REG_MULTI_SZ, DWORD, QWORD, and missing values.
        add(self.baseline, OPEN, "", raw(2, b"%\0X\0%\0\0\0"))
        add(self.baseline, OPEN, "DelegateExecute", raw(3, b"\x00\xff\xa0"))
        add(self.baseline, ROOT+"\\Folder\\shell\\explore\\command", "", raw(7, "A\0B\0\0".encode("utf-16le")))
        add(self.baseline, ROOT+"\\CLSID\\"+HOMES[0]+"\\shell\\opennewwindow", "LaunchExplorerFlags", raw(4, b"\xff\0\0\0"))
        add(self.baseline, ROOT+"\\CLSID\\"+HOMES[1]+"\\shell\\opennewwindow", "OnlyInBrowserWindow", raw(11, b"\xff"*8))
        add(self.baseline, COM_KEY, "Unrelated", raw(0, b""))
        self.save(self.baseline)
        self.cli("Capture")
        immutable = self.snapshot.read_bytes()
        data = self.load()
        integrated(data)
        self.save(data)
        self.cli("Plan")
        self.assertEqual(normal(self.load()), normal(data))
        self.assertIn("No keys deleted", self.cli("Restore", expect=3))
        self.assertEqual(normal(self.load())[1], normal(self.baseline)[1])
        self.assertEqual(set(self.load()["keys"]), set(data["keys"]))
        self.assertEqual(self.snapshot.read_bytes(), immutable)
        self.assertTrue(pathlib.Path(str(self.snapshot)+".recovery-block").is_file())
        self.cli("Restore", expect=3)  # retry is harmless, and never deletes keys
        self.assertEqual(normal(self.load())[1], normal(self.baseline)[1])
        self.assertEqual(set(self.load()["keys"]), set(data["keys"]))

    def test_drift_aborts_without_writes(self):
        self.cli("Capture")
        data = self.load()
        integrated(data)
        add(data, OPEN, "DelegateExecute", sz("{FOREIGN-APP}"))
        self.save(data)
        before = self.fixture.read_bytes()
        self.assertIn("Drift detected", self.cli("Restore", expect=1))
        self.assertEqual(self.fixture.read_bytes(), before)

    def test_unrelated_new_key_not_removed(self):
        self.cli("Capture")
        data = self.load()
        integrated(data)
        add(data, OPEN, "ThirdParty", sz("Keep"))
        self.save(data)
        self.cli("Restore", expect=3)
        self.assertEqual(self.load()["values"], [value(OPEN, "ThirdParty", sz("Keep"))])

    def test_success_when_original_key_shape_preexists(self):
        # All managed keys already exist: exact value restore and original key shape.
        integrated(self.baseline)
        self.baseline["values"] = []
        self.save(self.baseline)
        self.cli("Capture")
        data = self.load()
        integrated(data)
        self.save(data)
        self.cli("Restore")
        self.assertEqual(normal(self.load()), normal(self.baseline))

    def test_key_created_by_foreign_writer_after_capture_is_retained(self):
        self.cli("Capture")
        data = self.load()
        integrated(data)
        # Simulate additional data from a foreign writer after capture.
        # Exact timing is not modeled by the JSON backend; no key-delete call exists.
        child = OPEN + "\\ForeignChild"
        add(data, child, "Foreign", raw(3, b"\x00\xff"))
        add(data, OPEN, "NewValue", sz("Preserve"))
        self.save(data)
        self.assertIn("No keys deleted", self.cli("Restore", expect=3))
        self.assertEqual(normal(self.load())[0], normal(data)[0])
        self.assertEqual(self.load()["values"], [value(child, "Foreign", raw(3, b"\x00\xff")), value(OPEN, "NewValue", sz("Preserve"))])
        self.cli("Restore", expect=3)

    def test_original_key_removed_by_foreign_writer_is_not_recreated(self):
        integrated(self.baseline)
        self.baseline["values"] = []
        self.save(self.baseline)
        self.cli("Capture")
        data = self.load()
        data["keys"].remove(OPEN)
        self.save(data)
        self.assertIn("1 original keys are now missing", self.cli("Restore", expect=3))
        self.assertEqual(normal(self.load()), normal(data))

    def test_identity_bad_snapshot_and_immutable(self):
        self.cli("Capture")
        before = self.snapshot.read_bytes()
        self.cli("Capture", expect=1)
        self.assertEqual(self.snapshot.read_bytes(), before)
        data = self.load()
        data["user"] = "S-1-5-21-OTHER"
        self.save(data)
        self.cli("Restore", expect=1)
        self.assertEqual(self.load(), data)

    def test_missing_snapshot_no_writes(self):
        before = self.fixture.read_bytes()
        self.cli("Restore", expect=1)
        self.assertEqual(self.fixture.read_bytes(), before)

    def test_snapshot_injection_rejected(self):
        self.cli("Capture")
        s = json.loads(self.snapshot.read_text())
        s["entries"][0]["key"] = r"Software\Microsoft\Windows\CurrentVersion\Run"
        self.snapshot.write_text(json.dumps(s))
        before = self.fixture.read_bytes()
        self.cli("Restore", expect=1)
        self.assertEqual(self.fixture.read_bytes(), before)

    def test_machine_scope_roundtrip(self):
        key = ROOT+"\\CLSID\\"+COM
        app = ROOT+"\\AppID\\"+COM
        add(self.baseline, key, "AppID", sz("different"))
        self.save(self.baseline)
        self.cli("Capture", scope="Machine")
        data = self.load()
        add(data, app, "RunAs", sz("Interactive User"))
        add(data, key, "AppID", sz(COM))
        add(data, key, "RegisteredBy", sz("Open folders in Arke"))
        add(data, key, "", sz("Arke"))
        add(data, key+"\\LocalServer32", "", sz('"' + EXE + '"'))
        self.save(data)
        self.cli("Restore", scope="Machine", expect=3)
        self.assertEqual(normal(self.load())[1], normal(self.baseline)[1])
        self.assertEqual(set(self.load()["keys"]), set(data["keys"]))

    def test_cannot_capture_existing_integration(self):
        data = self.load()
        integrated(data)
        self.save(data)
        self.cli("Capture", expect=1)
        self.assertFalse(self.snapshot.exists())


if __name__ == "__main__":
    unittest.main()
