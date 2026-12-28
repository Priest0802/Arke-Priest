import ctypes as C
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import direct_copyfile2_contract as d


class Contract(unittest.TestCase):
    def test_abi_exact_x64(self):
        d.validate_abi()
        self.assertEqual(d.ChunkMessage.chunk.offset + d.ChunkFinished.total_bytes.offset, 72)

    def test_actual_partial_only(self):
        o = d.Observer("buffered")
        self.assertEqual(o.observe(True, d.CHUNK_FINISHED, d.TOTAL, 0), d.CONTINUE)
        self.assertEqual(o.observe(True, d.CHUNK_FINISHED, d.TOTAL, 100), d.CANCEL)
        r = d.classify(o.row(d.ABORTED), "buffered", True, True)
        self.assertEqual(r["state"], "CONTRACT_MATCH")
        self.assertEqual(r["cancel_responses"], 1)

    def test_completed_fast_no_claim(self):
        o = d.Observer("unbuffered")
        self.assertEqual(o.observe(True, d.CHUNK_FINISHED, d.TOTAL, d.TOTAL), d.CONTINUE)
        self.assertEqual(d.classify(o.row(0), "unbuffered", True, False)["state"], "INCONCLUSIVE_NO_PARTIAL")

    def test_duplicate_is_visible_not_match(self):
        o = d.Observer("buffered")
        self.assertEqual(o.observe(True, d.CHUNK_FINISHED, d.TOTAL, 1), d.CANCEL)
        self.assertEqual(o.observe(True, 5), d.CANCEL)
        self.assertEqual(d.classify(o.row(d.ABORTED), "buffered", True, True)["state"], "CONTRACT_DIFFERENCE")

    def test_missing_dest_and_wrong_return(self):
        o = d.Observer("buffered")
        o.observe(True, d.CHUNK_FINISHED, d.TOTAL, 99)
        for hr in (0, 1, -1, 0x80070005):
            self.assertEqual(d.classify(o.row(hr), "buffered", True, True)["state"], "INCONCLUSIVE_RETURN")
        self.assertEqual(d.classify(o.row(d.ABORTED), "buffered", True, False)["state"], "CONTRACT_DIFFERENCE")
        self.assertEqual(d.classify(o.row(d.ABORTED), "buffered", False, True)["state"], "INTEGRITY_REJECTED")

    def test_wrong_context_or_invalid_message_never_claims(self):
        o = d.Observer("buffered")
        self.assertEqual(o.observe(False, d.CHUNK_FINISHED, d.TOTAL, 1), d.CONTINUE)
        self.assertEqual(o.observe(True, d.CHUNK_FINISHED, d.TOTAL - 1, 1), d.CONTINUE)
        self.assertEqual(o.observe(True, None), d.CONTINUE)
        self.assertEqual(o.cancel_responses, 0)
        self.assertEqual(d.classify(o.row(d.ABORTED), "buffered", True, True)["state"], "OBSERVATION_REJECTED")

    def test_counter_overflow_rejected(self):
        o = d.Observer("buffered")
        for _ in range(d.MAX_EVENTS + 1):
            o.observe(True, 5)
        self.assertEqual(d.classify(o.row(0), "buffered", True, False)["state"], "OBSERVATION_REJECTED")

    def test_exact_typed_hresult(self):
        self.assertEqual(d.return_category(C.c_int32(d.ABORTED).value), "REQUEST_ABORTED")
        self.assertEqual(d.return_category(0), "SUCCESS")
        with self.assertRaises(ValueError):
            d.return_category(True)

    def test_schema_rejects_sensitive_or_inconsistent_rows(self):
        o = d.Observer("buffered")
        o.observe(True, d.CHUNK_FINISHED, d.TOTAL, 1)
        r = o.row(d.ABORTED)
        for change in ({"path": "private"}, {"callbacks": 0}, {"arm": "unbuffered"},
                       {"cancel_responses": 0}, {"return_category": "arbitrary"},
                       {"overflow": True}, {"partial_events": True}):
            with self.assertRaises(ValueError):
                d.native_row({**r, **change}, "buffered")
        good = d.classify(r, "buffered", True, True)
        report = {"schema": 1, "status": "STOPPED", "reason": "WORKER_REJECTED", "proof": dict(d.shared.PROOF), "rows": [good]}
        self.assertEqual(d.validate_public(report), report)
        with self.assertRaises(ValueError):
            d.validate_public({**report, "status": "COMPLETE"})
        with self.assertRaises(ValueError):
            d.validate_public({**report, "rows": [{**good, "state": "arbitrary"}]})
        with self.assertRaises(ValueError):
            d.validate_public({**report, "proof": {**d.shared.PROOF, "administrator": 0}})

    def test_mocked_direct_abi_no_native_io(self):
        # Fake the library boundary only; actual ctypes pointer marshalling
        # and actual callback adapter are exercised with valid in-memory data.
        class FakeCopy:
            def __init__(self, arm):
                self.arm = arm
                self.calls = 0
            def __call__(me, src, dst, param):
                me.calls += 1
                p = C.cast(param, C.POINTER(d.Parameters)).contents
                self.assertEqual(p.size, 32)
                self.assertEqual(p.flags, d.ARMS[me.arm])
                self.assertIsNone(p.pf_cancel)
                self.assertNotEqual(p.context, 0)
                callback = C.CFUNCTYPE(C.c_int32, C.c_void_p, C.c_void_p)(p.callback)
                m = d.ChunkMessage()
                m.header.kind = d.CHUNK_FINISHED
                m.chunk.total_size = d.TOTAL
                m.chunk.total_bytes = 1234
                self.assertEqual(callback(C.addressof(m), p.context), d.CANCEL)
                return C.c_int32(d.ABORTED).value
        for arm in d.ARMS:
            copy = FakeCopy(arm)
            class Lib:
                CopyFile2 = copy
            with patch.object(d.C, "WINFUNCTYPE", C.CFUNCTYPE, create=True), patch.object(
                    d.C, "WinDLL", return_value=Lib(), create=True):
                row = d.native_call(Path("synthetic-source"), Path("synthetic-destination"), arm)
            self.assertEqual(copy.calls, 1)
            self.assertEqual(d.classify(row, arm, True, True)["state"], "CONTRACT_MATCH")

    def test_inconclusive_complete_never_green(self):
        rows = []
        for arm in d.ARMS:
            o = d.Observer(arm)
            o.observe(True, d.CHUNK_FINISHED, d.TOTAL, 1)
            rows.append(d.classify(o.row(d.ABORTED), arm, True, True))
        report = {"schema": 1, "status": "COMPLETE", "reason": "COMPLETE",
                  "proof": dict(d.shared.PROOF), "rows": rows}
        self.assertEqual(d.result_exit(report), 0)
        o = d.Observer("unbuffered")
        o.observe(True, d.CHUNK_FINISHED, d.TOTAL, d.TOTAL)
        report["rows"][-1] = d.classify(o.row(0), "unbuffered", True, False)
        self.assertEqual(d.result_exit(report), 2)

    def test_deterministic_64mib_fixture_bounded(self):
        h = hashlib.sha256()
        n = 0
        for block in d.data_blocks():
            self.assertEqual(len(block), d.MIB)
            h.update(block)
            n += len(block)
        self.assertEqual(n, d.TOTAL)
        self.assertEqual(h.hexdigest(), d.expected_hash())


class Fixture(unittest.TestCase):
    def test_marker_only_cleanup(self):
        with TemporaryDirectory() as temp:
            work = Path(temp).resolve()
            nonce = "a" * 32
            root = d.root_path(work, nonce)
            root.mkdir()
            (root / d.MARKER).write_text(nonce)
            (root / d.SOURCE).write_bytes(b"synthetic")
            (root / d.DEST["buffered"]).write_bytes(b"partial")
            other = work / "unrelated"
            other.write_bytes(b"untouched")
            d.clean(root, nonce)
            self.assertFalse(root.exists())
            self.assertEqual(other.read_bytes(), b"untouched")

    def test_unknown_entry_or_bad_marker_retains_all(self):
        with TemporaryDirectory() as temp:
            nonce = "c" * 32
            root = d.root_path(Path(temp).resolve(), nonce)
            root.mkdir()
            marker, src, unknown = root / d.MARKER, root / d.SOURCE, root / "other"
            marker.write_text(nonce)
            src.write_bytes(b"synthetic")
            unknown.write_bytes(b"unknown")
            with self.assertRaises(ValueError):
                d.clean(root, nonce)
            self.assertTrue(src.exists())
            unknown.unlink()
            marker.write_text("wrong")
            with self.assertRaises(ValueError):
                d.clean(root, nonce)
            self.assertTrue(src.exists())

    def test_hardlink_and_reparse_never_deleted(self):
        with TemporaryDirectory() as temp:
            work = Path(temp).resolve()
            nonce = "d" * 32
            root = d.root_path(work, nonce)
            root.mkdir()
            (root / d.MARKER).write_text(nonce)
            other = work / "other"
            other.write_bytes(b"untouched")
            src = root / d.SOURCE
            src.hardlink_to(other)
            with self.assertRaises(ValueError):
                d.clean(root, nonce)
            self.assertTrue(src.exists())
            src.unlink()
            # Test actual symlink on platforms where no extra permission is
            # needed. On Windows, never request Developer Mode or privilege:
            # inject the exact reparse attribute into lstat for this fixture.
            if d.os.name != "nt":
                src.symlink_to(other)
                with self.assertRaises(ValueError):
                    d.clean(root, nonce)
                self.assertTrue(src.is_symlink())
            else:
                from types import SimpleNamespace
                src.write_bytes(b"synthetic")
                native_lstat = type(src).lstat
                def marked_lstat(path):
                    info = native_lstat(path)
                    if path == src:
                        return SimpleNamespace(st_file_attributes=0x400,
                                               st_mode=info.st_mode,
                                               st_nlink=info.st_nlink,
                                               st_size=info.st_size)
                    return info
                with patch.object(type(src), "lstat", marked_lstat):
                    with self.assertRaises(ValueError):
                        d.clean(root, nonce)
                self.assertEqual(src.read_bytes(), b"synthetic")
            self.assertEqual(other.read_bytes(), b"untouched")

    def test_non_windows_stops_before_native_or_fixture(self):
        # Deterministic even on hosted Windows; no skipped roster or OS change.
        with patch.object(d.os, "name", "posix"), \
                patch.object(d, "native_call", side_effect=AssertionError("must not call")):
            with self.assertRaises(ValueError):
                d.verify_boundary(None)


class SupervisorCleanup(unittest.TestCase):
    def run_mocked(self, scenario, expect_status, expect_reason, retained,
                   expected_calls, expected_exit):
        import contextlib
        import io
        import json
        import subprocess
        from types import SimpleNamespace

        with TemporaryDirectory() as temp:
            work = Path(temp).resolve()
            nonce = "f" * 32
            root = d.root_path(work, nonce)
            data = b"synthetic owned fixture"
            args = SimpleNamespace(nonce=nonce)
            calls, hashes = [], []

            def check_source(path, expected):
                hashes.append(path)
                if len(hashes) == 6 and scenario == "late_integrity":
                    path.write_bytes(b"changed after both verified returns")
                if len(hashes) == 6 and scenario == "late_destination":
                    (root / d.DEST["buffered"]).write_bytes(b"unexpected late destination")
                d.own_file(path)
                return hashlib.sha256(path.read_bytes()).hexdigest() == expected

            def fake_worker(command, **kw):
                arm = command[-1]
                calls.append(arm)
                if scenario == "timeout" and arm == "unbuffered":
                    (root / d.DEST[arm]).write_bytes(b"partial")
                    raise subprocess.TimeoutExpired(command, 60)
                if scenario == "malformed":
                    (root / d.DEST[arm]).write_bytes(b"partial")
                    return SimpleNamespace(returncode=0, stdout=b"invalid")
                if scenario == "worker_failed":
                    (root / d.DEST[arm]).write_bytes(b"partial")
                    return SimpleNamespace(returncode=1, stdout=b"")
                o = d.Observer(arm)
                if scenario == "observation":
                    o.observe(False, d.CHUNK_FINISHED, d.TOTAL, 1)
                else:
                    o.observe(True, d.CHUNK_FINISHED, d.TOTAL, 1)
                hr = d.ABORTED
                if scenario == "integrity":
                    (root / d.SOURCE).write_bytes(b"changed owned data")
                if scenario == "inconclusive" and arm == "unbuffered":
                    o = d.Observer(arm)
                    o.observe(True, d.CHUNK_FINISHED, d.TOTAL, d.TOTAL)
                    hr = 0
                    (root / d.DEST[arm]).write_bytes(data)
                if scenario == "unknown_ownership" and arm == "unbuffered":
                    (root / "unexpected").write_bytes(b"retain")
                row = o.row(hr)
                return SimpleNamespace(returncode=0, stdout=(d.PREFIX + json.dumps(row)).encode())

            out = io.StringIO()
            # Only synthetic tiny fixture I/O; mock boundary, fixture blocks,
            # hash I/O and worker process. No native API or worker is invoked.
            with patch.object(d, "verify_boundary", return_value=(work, root)), \
                    patch.object(d, "data_blocks", return_value=[data]), \
                    patch.object(d, "source_matches", side_effect=check_source), \
                    patch.object(d.subprocess, "run", side_effect=fake_worker), \
                    patch.object(d, "clean", wraps=d.clean) as cleanup, \
                    contextlib.redirect_stdout(out):
                self.assertEqual(d.supervisor(args), expected_exit)
            report = json.loads(out.getvalue().strip()[len(d.PREFIX):])
            self.assertEqual(report["status"], expect_status)
            self.assertEqual(report["reason"], expect_reason)
            self.assertEqual(calls, expected_calls)
            self.assertEqual(root.exists(), retained)
            if retained:
                # Every stopped case must retain its marker and source, and
                # neither a failed worker nor integrity/observation failure
                # even enters destructive cleanup. Unknown ownership is
                # rejected at the final pre-clean ownership check.
                self.assertEqual((root / d.MARKER).read_text(), nonce)
                self.assertTrue((root / d.SOURCE).exists())
                cleanup.assert_not_called()
                if scenario in {"timeout", "malformed", "worker_failed"}:
                    self.assertTrue((root / d.DEST[calls[-1]]).exists())
            else:
                cleanup.assert_called_once_with(root, nonce)

    def test_timeout_after_successful_first_arm_retains_root(self):
        self.run_mocked("timeout", "STOPPED", "WORKER_TIMEOUT", True, list(d.ARMS), 1)

    def test_malformed_worker_retains_root(self):
        self.run_mocked("malformed", "STOPPED", "WORKER_REJECTED", True, ["buffered"], 1)

    def test_nonzero_worker_retains_root(self):
        self.run_mocked("worker_failed", "STOPPED", "WORKER_REJECTED", True, ["buffered"], 1)

    def test_integrity_failure_retains_root(self):
        self.run_mocked("integrity", "STOPPED", "INTEGRITY_REJECTED", True, ["buffered"], 1)

    def test_observation_failure_retains_root(self):
        self.run_mocked("observation", "STOPPED", "OBSERVATION_REJECTED", True, ["buffered"], 1)

    def test_unknown_final_ownership_retains_root(self):
        self.run_mocked("unknown_ownership", "STOPPED", "CLEANUP_REJECTED", True, list(d.ARMS), 1)

    def test_late_source_integrity_change_retains_root(self):
        self.run_mocked("late_integrity", "STOPPED", "CLEANUP_REJECTED", True, list(d.ARMS), 1)

    def test_late_destination_change_retains_root(self):
        self.run_mocked("late_destination", "STOPPED", "CLEANUP_REJECTED", True, list(d.ARMS), 1)

    def test_both_exact_safe_arms_cleanup(self):
        self.run_mocked("complete", "COMPLETE", "COMPLETE", False, list(d.ARMS), 0)

    def test_safe_inconclusive_cleanup_but_not_green(self):
        self.run_mocked("inconclusive", "COMPLETE", "COMPLETE", False, list(d.ARMS), 2)


if __name__ == "__main__":
    unittest.main()
