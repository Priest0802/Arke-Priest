import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import hosted_profile_cancel_child as child
import hosted_profile_cancel_v3_summary as bridge
import transfer_buffer_profile as profile
from test_hosted_profile_cancel_child import envelope


def good():
    data = envelope()
    for row in data["rows"][::2]:
        row["copyfile2"].update(matched_cancel_callbacks=2, observed_cancel_callbacks=2,
                                claimed_return_cancel_callbacks=2)
    data["summary"] = profile.summarize(data["rows"],"cancel",child.SIZE,child.CACHE)
    return copy.deepcopy(child.validate_report(data,"a"*64,"b"*64))


class Summary(unittest.TestCase):
    def test_all_four_exact_fixed_counts_and_no_private_values(self):
        result = bridge.summary(good(),"a"*64,"b"*64)
        self.assertEqual(result["schema"],3)
        self.assertEqual(result["verified_arms"],4)
        self.assertEqual([r["responses"] for r in result["arms"]],[2,1,2,1])
        self.assertEqual([r["arm"] for r in result["arms"]],
                         [v+"/"+p for _,v,p in child.PLAN])
        self.assertEqual([r["unbuffered_calls"] for r in result["arms"]],[1,0,1,0])
        self.assertTrue(all(r["native_return"]=="CLAIMED_REQUEST_ABORTED" for r in result["arms"]))
        text=json.dumps(result)
        for value in ("sha256","cancel_latency_seconds","cancel_progress_bytes","elapsed_seconds","fixture","PRIVATE"):
            self.assertNotIn(value,text)

    def test_no_partial_pass_or_wrong_arm(self):
        for mutation in (lambda r:r.update(verified_arms=3),lambda r:r["arms"].pop(),
                         lambda r:r["arms"].reverse(),lambda r:r["arms"][0].update(variant="private"),
                         lambda r:r["arms"][0].update(cancel_gate="INCONCLUSIVE_COMPLETED"),
                         lambda r:r["arms"][0].update(error="PRIVATE"),
                         lambda r:r["proof"].update(administrator=True),
                         lambda r:r.update(secret="PRIVATE")):
            r=good()
            mutation(r)
            with self.assertRaises(ValueError):
                bridge.summary(r,"a"*64,"b"*64)

    def test_wrong_counts_actual_return_and_integrity_rejected(self):
        for updates in ({"matched_cancel_callbacks":0},{"matched_cancel_callbacks":3},
                        {"claimed_return_cancel_callbacks":1},{"lifecycle_invalid":1},
                        {"fallback_attempts":1},{"successes_with_unbuffered":1},
                        {"claimed_request_aborted_returns":0},{"unmatched_cancel_callbacks":1},
                        {"scoped_attempts_started":2},{"unmatched_invalid_message_type":1}):
            r=good()
            r["arms"][0]["copyfile2"].update(updates)
            with self.assertRaises(ValueError):
                bridge.summary(r,"a"*64,"b"*64)
        for updates in ({"integrity":False},{"partial_files":1},{"complete_files":1},
                        {"cancel_trigger":"preparation_deadline"},{"cancel_latency_seconds":True},
                        {"cancel_progress_bytes":0}):
            r=good()
            r["arms"][0].update(updates)
            with self.assertRaises(ValueError):
                bridge.summary(r,"a"*64,"b"*64)

    def test_cli_exact_one_line_or_no_output_on_rejection(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/"synthetic-validated-report.json"
            path.write_text(json.dumps(good()),encoding="utf-8")
            command=[sys.executable,"-I","-S","-B",str(Path(bridge.__file__)),
                     "--input",str(path),"--candidate-hash","a"*64,"--baseline-hash","b"*64]
            r=subprocess.run(command,capture_output=True,text=True,timeout=10)
            self.assertEqual(r.returncode,0)
            self.assertEqual(r.stderr,"")
            self.assertEqual(len(r.stdout.splitlines()),1)
            self.assertTrue(r.stdout.startswith(bridge.PREFIX))
            self.assertEqual(json.loads(r.stdout[len(bridge.PREFIX):])["verified_arms"],4)
            self.assertNotIn(str(path),r.stdout)
            bad=good()
            bad["private"]="PRIVATE_SECRET"
            path.write_text(json.dumps(bad),encoding="utf-8")
            r=subprocess.run(command,capture_output=True,text=True,timeout=10)
            self.assertEqual(r.returncode,2)
            self.assertEqual(r.stdout,"")
            self.assertEqual(r.stderr,"")
