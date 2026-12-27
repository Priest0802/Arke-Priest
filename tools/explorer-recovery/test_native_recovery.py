"""Windows-only private application-hive testing; never run live Explorer recovery.

Only a generated copy of the production helper is invoked. The copy substitutes the
single C# root-handle provider with RegLoadAppKeyW on a new file owned by this test.
All other PowerShell and Win32 recovery logic is unchanged. It is never packaged.
"""
import ctypes
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_recovery import COM, ROOT, EXE, OPEN, COM_KEY, raw, sz, integrated

SOURCE = Path(__file__).with_name("Restore-Explorer.ps1")
ORIGINAL_ROOT = "static IntPtr Root(bool machine) { return new IntPtr(unchecked((int)(machine ? 0x80000002u : 0x80000001u))); }"
PRIVATE_ROOT = '''[DllImport("advapi32.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern int RegLoadAppKeyW(string file, out IntPtr handle, int sam, uint options, uint reserved);
        static IntPtr testRoot = IntPtr.Zero;
        static IntPtr Root(bool machine) {
            if (testRoot != IntPtr.Zero) return testRoot;
            IntPtr loaded;
            Check(RegLoadAppKeyW(@"{hive_path}", out loaded, Read|Write, 1, 0));
            if (loaded == IntPtr.Zero) throw new InvalidOperationException("Private hive unavailable");
            testRoot = loaded;
            AppDomain.CurrentDomain.ProcessExit += delegate { RegCloseKey(testRoot); };
            return testRoot;
        }'''


def private_script(source, hive):
    """Exactly one substitution, or fail closed. No fallback/predefined root."""
    if not hive.is_absolute() or hive.name != "fixture.hive":
        raise AssertionError("expected absolute dedicated fixture path")
    if source.count(ORIGINAL_ROOT) != 1:
        raise AssertionError("production root changed; manual review required")
    # Use a C# verbatim string literal; double quotes are prohibited by Windows paths.
    if '"' in str(hive):
        raise AssertionError("unexpected quote in hive path")
    result = source.replace(ORIGINAL_ROOT, PRIVATE_ROOT.replace("{hive_path}", str(hive)))
    if any(x in result.lower() for x in ("0x80000001", "0x80000002", "hkey_current_user", "hkey_local_machine", "regoverridepredefkey", "regloadkeyw(", "regsavekeyw(", "regopencurrentuser(", "regconnectregistryw(")):
        raise AssertionError("forbidden predefined registry roots")
    if result.count("RegLoadAppKeyW(") != 2 or "static IntPtr Root(bool machine)" not in result:
        raise AssertionError("root replacement failed")
    return result


class SourceIsolation(unittest.TestCase):
    def test_root_is_only_substitution(self):
        source = SOURCE.read_text(encoding="utf-8")
        hive = Path.cwd() / "fixture.hive"
        result = private_script(source, hive)
        injected = PRIVATE_ROOT.replace("{hive_path}", str(hive))
        self.assertEqual(result.replace(injected, ORIGINAL_ROOT), source)
        self.assertNotIn("RegDeleteKeyW(", result)
        self.assertNotIn("RegDeleteTreeW(", result)
        with self.assertRaises(AssertionError):
            private_script(source.replace(ORIGINAL_ROOT, "changed"), hive)


class Hive:
    """Independent ctypes fixture seeder/reader, only relative to loaded app hive."""
    READ = 0x20019
    WRITE = 0x20006

    def __init__(self, path):
        if not path.is_absolute() or path.name != "fixture.hive":
            raise AssertionError("expected absolute dedicated fixture path")
        self.dll = ctypes.WinDLL("advapi32", use_last_error=True)
        self.handle = W.HKEY()
        self._bind("RegLoadAppKeyW", [W.LPCWSTR, ctypes.POINTER(W.HKEY), W.DWORD, W.DWORD, W.DWORD])
        self._bind("RegOpenKeyExW", [W.HKEY, W.LPCWSTR, W.DWORD, W.DWORD, ctypes.POINTER(W.HKEY)])
        self._bind("RegCreateKeyExW", [W.HKEY, W.LPCWSTR, W.DWORD, W.LPWSTR, W.DWORD, W.DWORD, W.LPVOID, ctypes.POINTER(W.HKEY), ctypes.POINTER(W.DWORD)])
        self._bind("RegQueryValueExW", [W.HKEY, W.LPCWSTR, W.LPVOID, ctypes.POINTER(W.DWORD), W.LPVOID, ctypes.POINTER(W.DWORD)])
        self._bind("RegSetValueExW", [W.HKEY, W.LPCWSTR, W.DWORD, W.DWORD, W.LPVOID, W.DWORD])
        self._bind("RegCloseKey", [W.HKEY])
        self.check(self.dll.RegLoadAppKeyW(str(path), ctypes.byref(self.handle), self.READ | self.WRITE, 1, 0))
        if not self.handle.value:
            raise RuntimeError("private hive handle missing")

    def _bind(self, name, args):
        fn = getattr(self.dll, name)
        fn.argtypes = args
        fn.restype = W.LONG

    @staticmethod
    def check(code):
        if code:
            raise OSError(code, "native application hive API failed")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.check(self.dll.RegCloseKey(self.handle))

    def key(self, key, create=False):
        if not (key.startswith(ROOT + "\\") or key == ROOT):
            raise AssertionError("outside private fixture classes")
        h = W.HKEY()
        if create:
            disposition = W.DWORD()
            code = self.dll.RegCreateKeyExW(self.handle, key, 0, None, 0, self.READ | self.WRITE, None, ctypes.byref(h), ctypes.byref(disposition))
        else:
            code = self.dll.RegOpenKeyExW(self.handle, key, 0, self.READ, ctypes.byref(h))
            if code in (2, 3):
                return None
        self.check(code)
        return h

    def exists(self, key):
        h = self.key(key)
        if h is None:
            return False
        self.check(self.dll.RegCloseKey(h))
        return True

    def create(self, key):
        self.check(self.dll.RegCloseKey(self.key(key, create=True)))

    def set(self, key, name, value):
        h = self.key(key, create=True)
        try:
            data = bytes.fromhex(value["data"])
            buf = ctypes.create_string_buffer(data)
            self.check(self.dll.RegSetValueExW(h, name, 0, value["kind"], buf, len(data)))
        finally:
            self.check(self.dll.RegCloseKey(h))

    def get(self, key, name):
        h = self.key(key)
        if h is None:
            return None
        try:
            kind, length = W.DWORD(), W.DWORD()
            code = self.dll.RegQueryValueExW(h, name, None, ctypes.byref(kind), None, ctypes.byref(length))
            if code == 2:
                return None
            self.check(code)
            buf = ctypes.create_string_buffer(max(1, length.value))
            self.check(self.dll.RegQueryValueExW(h, name, None, ctypes.byref(kind), buf, ctypes.byref(length)))
            return raw(kind.value, buf.raw[:length.value])
        finally:
            self.check(self.dll.RegCloseKey(h))


@unittest.skipUnless(os.name == "nt", "native Windows application hive required")
class NativeRecovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.powershell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        # Read-only version/policy check, not a substitute for running the script normally.
        p = subprocess.run([str(cls.powershell), "-NoProfile", "-NonInteractive", "-Command",
            "$PSVersionTable.PSVersion.ToString(); [Environment]::Is64BitProcess; Get-ExecutionPolicy -List"],
            capture_output=True, text=True, errors="replace", timeout=30)
        print(p.stdout, flush=True)
        if p.returncode or not p.stdout.startswith("5.1.") or "True" not in p.stdout.splitlines():
            raise RuntimeError("native 64-bit Windows PowerShell 5.1 is required: " + p.stderr)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="arke-recovery-test-")
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name).resolve()
        self.hive = self.dir / "fixture.hive"
        self.snapshot = self.dir / "snapshot.json"
        self.script = self.dir / "Test-PrivateHive.ps1"
        # No policy override, no unblock, no script text injection, no live source execution.
        self.script.write_text(private_script(SOURCE.read_text(encoding="utf-8"), self.hive), encoding="utf-8-sig")
        # Load a genuinely private empty hive before invoking any generated script.
        if self.hive.exists():
            raise RuntimeError("fixture hive must not exist before initialization")
        with Hive(self.hive) as registry:
            registry.create(ROOT)
        self.addCleanup(lambda: self.assertTrue(self.hive.exists()))

    def cli(self, action, scope="Machine", expect=0):
        cmd = [str(self.powershell), "-NoProfile", "-NonInteractive", "-File", str(self.script), "-Action", action, "-Scope", scope, "-SnapshotPath", str(self.snapshot), "-ExePath", EXE]
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=60)
        self.assertEqual(p.returncode, expect, p.stdout + "\n" + p.stderr)
        return p.stdout + p.stderr

    @staticmethod
    def machine_expected():
        key = ROOT + "\\CLSID\\" + COM
        app = ROOT + "\\AppID\\" + COM
        return {(COM_KEY, ""): sz('"' + EXE + '"'), (key, "RegisteredBy"): sz("Open folders in Arke"), (key, "AppID"): sz(COM), (key, ""): sz("Arke"), (app, "RunAs"): sz("Interactive User")}

    def write(self, values):
        with Hive(self.hive) as registry:
            for (key, name), value in values.items():
                if value is not None:
                    registry.set(key, name, value)

    def assert_values(self, values):
        with Hive(self.hive) as registry:
            for (key, name), value in values.items():
                self.assertEqual(registry.get(key, name), value, (key, name))

    def test_native_typed_roundtrip_no_key_deletion(self):
        expected = self.machine_expected()
        slots = list(expected)
        baseline = dict(zip(slots, [raw(2, ("%TEMP%" + chr(0)).encode("utf-16le")), raw(3, bytes([0,255])), raw(7, chr(0).join(["A", "B", "", ""]).encode("utf-16le")), raw(11, bytes([255])*8), None]))
        self.write(baseline)
        self.cli("Capture")
        original = self.snapshot.read_bytes()
        self.write(expected)
        foreign = (COM_KEY + "\\ForeignChild", "Extra")
        self.write({foreign: raw(0, b"")})
        self.cli("Plan")
        self.assert_values(expected)
        self.assertIn("No keys deleted", self.cli("Restore", expect=3))
        self.assert_values({**baseline, foreign: raw(0, b"")})
        with Hive(self.hive) as registry:
            self.assertTrue(registry.exists(slots[-1][0]))
            self.assertTrue(registry.exists(foreign[0]))
        self.assertEqual(self.snapshot.read_bytes(), original)
        self.assertTrue(Path(str(self.snapshot) + ".recovery-block").is_file())
        self.cli("Restore", expect=3)

    def test_native_drift_and_malformed_snapshot_fail_closed(self):
        expected = self.machine_expected()
        self.cli("Capture")
        original = self.snapshot.read_bytes()
        self.write(expected)
        foreign = (COM_KEY, "")
        drift = {**expected, foreign: sz("Foreign command")}
        self.write(drift)
        self.assertIn("Drift detected", self.cli("Restore", expect=1))
        self.assert_values(drift)
        self.assertFalse(Path(str(self.snapshot) + ".recovery-block").exists())
        malformed = json.loads(original)
        malformed["entries"][0]["key"] = ROOT + "\\Foreign"
        self.snapshot.write_text(json.dumps(malformed), encoding="utf-8")
        self.cli("Restore", expect=1)
        self.assert_values(drift)
        self.assertFalse(Path(str(self.snapshot) + ".recovery-block").exists())
        with Hive(self.hive) as registry:
            self.assertFalse(registry.exists(ROOT + "\\Foreign"))

    def test_native_exact_preexisting_shape(self):
        expected = self.machine_expected()
        with Hive(self.hive) as registry:
            for key, _ in expected:
                registry.create(key)
        self.cli("Capture")
        self.write(expected)
        self.cli("Restore")
        self.assert_values(dict.fromkeys(expected))
        with Hive(self.hive) as registry:
            for key, _ in expected:
                self.assertTrue(registry.exists(key))

    def test_native_user_scope_matches_token_contract(self):
        # Preserve the production token restriction. Do not elevate or modify identity.
        if ctypes.windll.shell32.IsUserAnAdmin():
            self.assertIn("original non-elevated user session", self.cli("Capture", scope="User", expect=1))
            self.assertFalse(self.snapshot.exists())
            self.assertFalse(Path(str(self.snapshot) + ".recovery-block").exists())
            with Hive(self.hive) as registry:
                self.assertFalse(registry.exists(OPEN))
            print("User-scope elevated-token refusal verified; non-elevated roundtrip remains a VM gate.", flush=True)
            return
        data = {"keys": [], "values": []}
        integrated(data)
        expected = {(v["key"], v["name"]): v["raw"] for v in data["values"]}
        baseline = {(OPEN, ""): raw(4, bytes([255,0,0,0])), (OPEN, "DelegateExecute"): raw(3, bytes([0,255]))}
        self.write(baseline)
        self.cli("Capture", scope="User")
        self.write(expected)
        self.cli("Restore", scope="User", expect=3)
        self.assert_values({**dict.fromkeys(expected), **baseline})


if __name__ == "__main__":
    unittest.main()
