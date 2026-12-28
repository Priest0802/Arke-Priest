import copy
import json
from pathlib import Path
import tempfile
import unittest
import hosted_profile_v3_postverify_fixture_report as r


def passed():
    return {"schema":1,"classification":r.CLASSIFICATION,"gate":"PASSED","stage":"COMPLETE",
            "positive_verified":True,"negative_verified":True,"proof":dict(r.shared.PROOF)}


class Report(unittest.TestCase):
    def test_exact_positive_negative_and_parent_return(self):
        self.assertEqual(r.validate(passed(),"succeeded")["gate"],"PASSED")
        with self.assertRaises(ValueError):
            r.validate(passed(),"failed")
        d={**passed(),"gate":"STOPPED","stage":"WORK_ROOT","negative_verified":False}
        self.assertEqual(r.validate(d,"failed")["gate"],"STOPPED")

    def test_no_partial_pass_or_unknown_private_fields(self):
        for update in ({"negative_verified":False},{"positive_verified":False},{"stage":"PRIVATE"},
                       {"proof":None},{"schema":True},{"extra":"PRIVATE"},{"classification":"OTHER"},
                       {"positive_verified":1}):
            with self.assertRaises(ValueError):
                r.validate({**passed(),**update},"succeeded")
        d=copy.deepcopy(passed());d["proof"]["administrator"]=True
        with self.assertRaises(ValueError):
            r.validate(d,"succeeded")

    def test_missing_or_malformed_parent_summary_fixed_only(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);p=root/"fixture-summary.json"
            for data in (None,'{"PRIVATE":"secret"}',json.dumps({**passed(),"stage":"PRIVATE"}),
                         json.dumps(passed()),"PRIVATE"*1000):
                if p.exists():p.unlink()
                if data is not None:p.write_text(data)
                out=r.report(root,"failed")
                self.assertEqual(out["gate"],"STOPPED")
                self.assertEqual(out["stage"],"UNKNOWN")
                self.assertNotIn("PRIVATE",json.dumps(out))
            p.write_text(json.dumps(passed()))
            self.assertEqual(r.report(root,"succeeded")["gate"],"PASSED")
