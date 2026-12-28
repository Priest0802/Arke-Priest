import io
from pathlib import Path
import tempfile
import unittest
import hosted_profile_v3_postverify_fixture_child as fixture


class Tiny(unittest.TestCase):
    def test_gate_exact_token_eof_and_job(self):
        fixture.ready(io.BytesIO(fixture.READY),lambda:True)
        for packet,member in [(b"",True),(fixture.READY,False),(fixture.READY+b"x",True)]:
            with self.assertRaises(ValueError):
                fixture.ready(io.BytesIO(packet),lambda:member)

    def test_expected_environment_no_real_optin(self):
        env=fixture.expected_env(r"C:\Windows",r"C:\owned","Synthetic","VM","")
        self.assertEqual(env["ARKE_BENCH_DISPOSABLE_VM"],"NO")
        self.assertEqual(env[fixture.OPT_IN],"YES")
        self.assertNotIn("ARKE_BENCH_BUFFER_PROFILE",env)
        self.assertNotIn("ARKE_HOSTED_STANDARD_OPT_IN",env)

    def test_exact_tiny_roster_exclusive_no_real_claim(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t).resolve()
            work,out=root/"work",root/"out"
            work.mkdir();out.mkdir()
            fixture.write_fixture(work,out)
            session=next(work.iterdir())
            self.assertEqual(len(list(work.iterdir())),1)
            self.assertEqual(len(list(session.iterdir())),7)
            self.assertTrue(all(p.is_file() and p.stat().st_size<4096 for p in session.iterdir()))
            self.assertEqual(set(p.name for p in out.iterdir()),
                             {"diagnostics.json","private-report.json","standard-status.txt"})
            self.assertEqual((out/"standard-status.txt").read_bytes(),fixture.STATUS)
            self.assertNotIn(b"PASS_PROFILE_CANCEL",(out/"standard-status.txt").read_bytes())
            with self.assertRaises(ValueError):
                fixture.write_fixture(work,out)
            self.assertEqual(len(list(session.iterdir())),7)
