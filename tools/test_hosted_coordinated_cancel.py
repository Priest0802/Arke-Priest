"""Portable synthetic-only checks; no native file copy or account operations."""
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import coordinated_cancel_protocol as coord
import hosted_coordinated_cancel_child as child
import hosted_coordinated_cancel_visibility as visibility
import hosted_coordinated_cancel_gate as gate
import hosted_transfer_child as shared
from test_coordinated_cancel_protocol import arms, native

A, B = "a"*64, "b"*64

class Child(unittest.TestCase):
    def test_exact_env(self):
        env = child.environment(r"C:\Windows", r"C:\Temp\unique", "synthetic", "Machine", "")
        self.assertEqual(env["ARKE_BENCH_COORDINATED_CANCEL"], "YES")
        shared.verify_environment(env, env)
        for key in ("ARKE_BENCH_COORDINATED_CANCEL", "ARKE_BENCH_BUFFER_PROFILE"):
            with self.assertRaises(ValueError):
                shared.verify_environment(dict(env, **{key:"NO"}), env)
        with self.assertRaises(ValueError):
            shared.verify_environment(dict(env, SECRET="private"), env)

    def discovery(self, root):
        for v in ("candidate", "baseline"):
            (root / ("private-discovery-"+v+".log")).write_text(coord.TEST_NAME+": test\n1 test, 0 benchmarks\n")

    def test_exact_discovery_clears_only_own_logs(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); self.discovery(root)
            child.clear_discovery(root)
            self.assertEqual(list(root.iterdir()), [])

    def test_discovery_extra_rejected_without_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); self.discovery(root)
            (root/"unexpected").write_text("tiny")
            with self.assertRaises(ValueError):
                child.clear_discovery(root)
            self.assertEqual(len(list(root.iterdir())), 3)

    def test_discovery_wrong_or_duplicate_roster_retained(self):
        for bad in ("other: test", (coord.TEST_NAME+": test\n")*2):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as d:
                root = Path(d); self.discovery(root)
                (root/"private-discovery-baseline.log").write_text(bad)
                with self.assertRaises(ValueError):
                    child.clear_discovery(root)
                self.assertEqual(len(list(root.iterdir())), 2)

    def test_four_arms_fixed_order_and_session_roster(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); rows = arms()
            def fake(session, exe, variant, workload, cache, trial, deadline, cancel, **kwargs):
                i = calls.call_count-1
                v,p = coord.PLAN[i]
                self.assertEqual((exe,variant,workload,cache,trial,cancel,kwargs),
                    (Path(v+".exe"),v,"profile-1024","as-generated",0,True,
                     {"profile_policy":p,"coordinated":True}))
                (session/(rows[i]["fixture"]+".log")).write_text("synthetic")
                return rows[i]
            with patch.object(child.bench,"run_trial",side_effect=fake) as calls:
                envelope, diag = child.run_arms(root,Path("candidate.exe"),Path("baseline.exe"),A,B)
            self.assertEqual(calls.call_count,4)
            self.assertEqual(diag,child.diagnostic("complete","SUCCESS",4))
            self.assertEqual(coord.validate_envelope(envelope,A,B)["child_verified_arms"],4)
            session, = root.iterdir()
            self.assertEqual(len(list(session.iterdir())),7)

    def test_first_failure_retains_and_never_retries(self):
        for i in range(4):
            with self.subTest(i=i), tempfile.TemporaryDirectory() as d:
                root=Path(d); rows=arms()
                def fake(session,*args,**kwargs):
                    pos=calls.call_count-1
                    if pos == i:
                        row=rows[pos]
                        (session/row["fixture"]).mkdir()
                        return dict(row, outcome="timeout", integrity=False, stop=True)
                    return rows[pos]
                with patch.object(child.bench,"run_trial",side_effect=fake) as calls:
                    env,diag=child.run_arms(root,Path("candidate.exe"),Path("baseline.exe"),A,B)
                self.assertIsNone(env)
                self.assertEqual(calls.call_count,i+1)
                self.assertEqual(diag,child.diagnostic("harness","NATIVE_CHILD_TIMEOUT",i))
                self.assertTrue(next(root.iterdir()).joinpath(rows[i]["fixture"]).is_dir())

    def test_suite_deadline_prevents_any_arm(self):
        with tempfile.TemporaryDirectory() as d, patch.object(child.bench,"run_trial") as run:
            env,diag=child.run_arms(Path(d),Path("candidate.exe"),Path("baseline.exe"),A,B,
                                   clock=iter((0,900)).__next__)
            self.assertIsNone(env); run.assert_not_called()
            self.assertEqual(diag,child.diagnostic("harness","FIXTURE_OR_SUITE_REJECTED",0))

    def test_diagnostic_typed_and_canonical(self):
        good=child.diagnostic("harness","RENDEZVOUS_TIMEOUT",2)
        self.assertEqual(child.validate_diagnostic(good),good)
        for change in ({"verified_arms":True},{"verified_prefix":["private"]},{"reason":"private"},
                       {"stage":"complete"},{"first_unverified_arm":"private"},{"extra":"private"},
                       {"schema":True}):
            with self.assertRaises(ValueError):
                child.validate_diagnostic(dict(good,**change))

    def test_terminal_reason_allowlist_and_native_identity(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); row=dict(arms()[0],outcome="error",integrity=False,stop=True,error="private")
            log=root/(row["fixture"]+".log")
            for reason in ("RENDEZVOUS_TIMEOUT","NO_SUBSEQUENT_CALLBACK","PRIVATE PATH"):
                n=native(); n["coordination"].update(status="INCONCLUSIVE",reason=reason)
                log.write_text(coord.PREFIX+json.dumps(n))
                want=reason if reason in coord.TERMINAL else "NATIVE_PROTOCOL_REJECTED"
                self.assertEqual(child.failure_reason(root,row,"candidate","existing"),want)
            n=native();n["buffer_policy"]="buffered"
            log.write_text(coord.PREFIX+json.dumps(n))
            self.assertEqual(child.failure_reason(root,row,"candidate","existing"),"NATIVE_PROTOCOL_REJECTED")
            log.write_text(coord.PREFIX+json.dumps(native()))
            self.assertEqual(child.failure_reason(root,row,"candidate","existing"),"INTEGRITY_OR_CLEANUP_REJECTED")

class Parent(unittest.TestCase):
    def evidence(self,root):
        (root/"parent-stage.txt").write_text("PARENT_COMPLETE\n")
        (root/"postverify-stage.txt").write_text("COMPLETE\n")
        (root/"standard-status.txt").write_text("PASS_COORDINATED_CANCEL\n")
        (root/"standard-diagnostics.json").write_text(json.dumps(child.diagnostic("complete","SUCCESS",4)))
        (root/"standard-coordinated-cancel.json").write_text(json.dumps(coord.validate_four(arms())))

    def test_full_pass_only_with_parent_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.evidence(root)
            good=visibility.public_record(root,"succeeded")
            self.assertEqual(good["gate"],"PASSED")
            self.assertEqual(len(good["arms"]),4)
            for parent,pv,stage in (("failed","COMPLETE","PARENT_COMPLETE"),
                                   ("succeeded","POSTVERIFY_COMPLETE","PARENT_COMPLETE"),
                                   ("succeeded","COMPLETE","PARENT_CLEANUP"),
                                   ("succeeded","ACCOUNT_CLEANUP","PARENT_CLEANUP")):
                (root/"postverify-stage.txt").write_text(pv)
                (root/"parent-stage.txt").write_text(stage)
                result=visibility.public_record(root,parent)
                self.assertEqual(result["gate"],"STOPPED")
                self.assertEqual(result["evidence"],"VALIDATED_CHILD_ONLY")

    def test_failure_status_beats_parent_complete(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.evidence(root)
            (root/"standard-status.txt").write_text("FAIL_HARNESS")
            (root/"standard-diagnostics.json").write_text(json.dumps(child.diagnostic("harness","NO_SUBSEQUENT_CALLBACK",1)))
            result=visibility.public_record(root,"succeeded")
            self.assertEqual(result["gate"],"STOPPED")
            self.assertEqual(result["verified_arms"],1)
            self.assertEqual(result["arms"],[])

    def test_duplicate_and_private_fields_never_echo(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.evidence(root)
            path=root/"standard-coordinated-cancel.json"
            raw=path.read_text()
            for bad in (raw.replace('"child_verified_arms": 4','"child_verified_arms": "SECRET", "child_verified_arms": 4'),
                        raw.replace('"attempts": 1','"attempts": true',1),
                        raw.replace('"responses": 1','"responses": 3',1),
                        raw.replace('"arm":','"private":"SECRET","arm":',1)):
                path.write_text(bad)
                result=visibility.public_record(root,"succeeded")
                self.assertEqual(result["gate"],"STOPPED")
                self.assertNotIn("SECRET",json.dumps(result))

    def test_unknown_or_wrong_status_stops(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.evidence(root)
            for name,value in (("standard-status.txt","SECRET"),("standard-diagnostics.json",'{"private":"SECRET"}')):
                self.evidence(root); (root/name).write_text(value)
                result=visibility.public_record(root,"succeeded")
                self.assertEqual(result["gate"],"STOPPED")
                self.assertNotIn("SECRET",json.dumps(result))

    def test_gate_exact_token_and_no_wrong_mode(self):
        for token in (b"", gate.READY+b"x", b"ARKE_V3_PROFILE_JOB_READY_V1\n"):
            with self.assertRaises(ValueError):
                gate.ready(io.BytesIO(token), lambda:True)
        with self.assertRaises(ValueError):
            gate.ready(io.BytesIO(gate.READY), lambda:False)
        gate.ready(io.BytesIO(gate.READY),lambda:True)
        with self.assertRaises(ValueError):
            gate.launch(io.BytesIO(gate.READY),lambda:True,["validate-only"])

if __name__ == "__main__":
    unittest.main()
