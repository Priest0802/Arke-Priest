"""Pure synthetic compiler-log tests, no build or executable launch."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import hosted_coordinated_compile_diagnostic as d


def target(name="arke_platform"):
    return {"name":name,"kind":["lib"],"crate_types":["lib"],
            "src_path":"C:\\PRIVATE\\src.rs","edition":"2024","doc":True,"doctest":False,"test":True}


def message(code, text="synthetic compiler error", name="arke_platform"):
    return {"reason":"compiler-message","target":target(name),
            "package_id":"synthetic","manifest_path":"C:\\PRIVATE\\Cargo.toml",
            "message":{"level":"error","code":None if code is None else {"code":code,"explanation":None},
                       "message":text,"spans":[],"children":[],"rendered":"C:\\Users\\PRIVATE\\file.rs: raw secret"}}


def artifact(name="arke_platform"):
    exe="C:\\PRIVATE\\synthetic.exe"
    return {"reason":"compiler-artifact","target":target(name),
            "package_id":"synthetic","manifest_path":"C:\\PRIVATE\\Cargo.toml",
            "profile":{"test":True,"opt_level":"3","debuginfo":None,"debug_assertions":False,"overflow_checks":False},
            "features":[],"filenames":[exe],"executable":exe,"fresh":False}


def build_script():
    return {"reason":"build-script-executed","package_id":"synthetic","linked_libs":[],
            "linked_paths":[],"cfgs":[],"env":[["SECRET","PRIVATE"]],"out_dir":"C:\\PRIVATE\\out"}


class Classifier(unittest.TestCase):
    def run_case(self, rows, stderr="", code=101, *, typecheck=False):
        with tempfile.TemporaryDirectory() as t:
            a,b=Path(t)/"messages.jsonl",Path(t)/"stderr.log"
            a.write_text("".join(json.dumps(x)+"\n" if type(x)!=str else x+"\n" for x in rows),encoding="utf-8")
            b.write_text(stderr,encoding="utf-8")
            return d.classify(a,b,code,typecheck=typecheck)

    def test_coded_lint_uncoded_exact_and_no_raw(self):
        r=self.run_case([message("E0308"),message("unused_must_use"),
                         message(None,"linking with synthetic tool failed"),
                         message("PRIVATE_TOKEN"),{"reason":"build-finished","success":False}],
                        "error: could not compile synthetic C:\\PRIVATE")
        self.assertEqual(r["gate"],"STOPPED")
        self.assertEqual((r["compiler_errors"],r["coded_errors"],r["lint_errors"],r["uncoded_errors"],r["other_code_errors"]),(4,1,1,1,1))
        self.assertEqual(r["platform_error_records"],4)
        self.assertEqual(r["rustc_codes"],["E0308"])
        self.assertEqual(r["lint_codes"],["unused_must_use"])
        self.assertIn("LINK_DIAGNOSTIC",r["compiler_categories"])
        self.assertIn("RUSTC_ABORT",r["stderr_categories"])
        self.assertNotIn("PRIVATE",json.dumps(r))
        self.assertNotIn("raw secret",json.dumps(r))

    def test_exact_ring_like_host_tool_failure_without_rustc_code(self):
        r=self.run_case([{"reason":"build-finished","success":False}],
            'error: failed to run custom build command for `synthetic`\n  error occurred in cc-rs: failed to find tool "lib.exe": No such file or directory')
        self.assertEqual(r["compiler_errors"],0)
        self.assertEqual(r["rustc_codes"],[])
        self.assertEqual(r["stderr_categories"],["CUSTOM_BUILD","HOST_TOOLCHAIN"])
        self.assertEqual(r["gate"],"STOPPED")

    def test_stderr_categories_are_observations_only(self):
        r=self.run_case([],"error: failed to download crate\nspurious network error\n"
            "error: lock file xxx needs to be updated\nerror: linking with synthetic tool failed\n"
            "process didn't exit successfully\nerror: no space left on device")
        self.assertEqual(r["stderr_categories"],sorted(["DEPENDENCY_FETCH","NETWORK","LOCKED_RESOLUTION",
                                                        "LINK","RESOURCE","PROCESS_EXIT"]))
        self.assertEqual(r["gate"],"STOPPED")

    def test_unknown_and_no_false_source_cause(self):
        r=self.run_case([],"something not classified",101)
        self.assertEqual(r["stderr_categories"],[d.UNKNOWN])
        self.assertEqual(r["build_finished"],"UNKNOWN")
        self.assertEqual(r["compiler_errors"],0)

    def test_exact_success_requires_artifact_and_build_finished_and_exit_zero(self):
        rows=[artifact(),{"reason":"build-finished","success":True}]
        self.assertEqual(self.run_case(rows,code=0)["gate"],"COMPILED_ONLY")
        for bad in (rows[:-1],rows[1:],rows+[artifact()],rows+[message("E0123")],
                    [artifact("other"),rows[1]],rows+["not json"]):
            self.assertEqual(self.run_case(bad,code=0)["gate"],"STOPPED")
        self.assertEqual(self.run_case(rows,code=101)["gate"],"STOPPED")
        self.assertEqual(self.run_case(rows,"error: synthetic",code=0)["gate"],"STOPPED")

    def test_malformed_json_and_unknown_reason_are_explicit(self):
        for bad in ('{"reason":"compiler-message","reason":"compiler-artifact"}',
                    "not json", '{"reason":"private arbitrary"}',
                    '{"reason":"compiler-message","message":42}',
                    '{"reason":"build-finished","success":1}',
                    '{"reason":"compiler-message","x":NaN}'):
            r=self.run_case([bad])
            self.assertEqual(r["input"],"PARTIAL_JSON_REJECTED")
            self.assertEqual(r["json_rejected"],1)
            self.assertEqual(r["gate"],"STOPPED")
        r=self.run_case([{"reason":"build-finished","success":True}]*2,code=0)
        self.assertEqual(r["input"],"PARTIAL_JSON_REJECTED")

    def test_recognized_records_require_proof_critical_shapes(self):
        from copy import deepcopy
        finished={"reason":"build-finished","success":True}
        proper=[build_script(),artifact(),finished]
        r=self.run_case(proper,code=0)
        self.assertEqual(r["gate"],"COMPILED_ONLY")
        self.assertNotIn("PRIVATE",json.dumps(r))
        malformed=[
            {"reason":"compiler-artifact"},
            {"reason":"build-script-executed"},
            {"reason":"compiler-message","message":{"level":"warning"}},
            {**artifact(),"target":{"name":"arke_platform"}},
            {**artifact(),"profile":{"test":True}},
            {**artifact(),"executable":None},
            {**artifact(),"filenames":[]},
            {**artifact(),"target":{**target(),"kind":["bin"]}},
            {**build_script(),"env":[["SECRET",42]]},
            {**build_script(),"out_dir":None},
        ]
        for bad in malformed:
            for order in ([bad,*proper],[*proper,bad]):
                with self.subTest(bad=bad,position=order.index(bad)):
                    result=self.run_case(order,code=0)
                    self.assertEqual(result["gate"],"STOPPED")
                    self.assertGreater(result["json_rejected"],0)
                    self.assertNotIn("PRIVATE",json.dumps(result))

    def test_duplicate_shadowed_hidden_value_and_events_after_finished_refused(self):
        duplicate='{"reason":"PRIVATE hidden", "reason":"build-finished","success":true}'
        r=self.run_case([artifact(),duplicate],code=0)
        self.assertEqual(r["gate"],"STOPPED")
        self.assertEqual(r["json_rejected"],1)
        self.assertNotIn("PRIVATE",json.dumps(r))
        r=self.run_case([artifact(),{"reason":"build-finished","success":True},build_script()],code=0)
        self.assertEqual(r["gate"],"STOPPED")
        self.assertEqual(r["json_rejected"],1)

    def test_typecheck_requires_exact_metadata_only_and_distinct_classification(self):
        a=artifact()
        a["executable"]=None
        a["filenames"]=["C:\\PRIVATE\\libarke_platform-a.rmeta"]
        finish={"reason":"build-finished","success":True}
        r=self.run_case([a,finish],code=0,typecheck=True)
        self.assertEqual(r["gate"],"TYPECHECKED_ONLY")
        self.assertEqual(r["classification"],"TYPECHECK_DIAGNOSTIC_ONLY")
        self.assertEqual(r["platform_test_metadata"],1)
        self.assertEqual(r["platform_test_artifacts"],0)
        self.assertNotIn("PRIVATE",json.dumps(r))
        self.assertEqual(self.run_case([a,finish],code=0)["gate"],"STOPPED")
        self.assertEqual(self.run_case([artifact(),finish],code=0,typecheck=True)["gate"],"STOPPED")

    def test_typecheck_no_false_pass_from_extra_wrong_artifact_or_partial(self):
        a={**artifact(),"executable":None,"filenames":["C:\\PRIVATE\\one.rmeta"]}
        finish={"reason":"build-finished","success":True}
        for rows in ([a],[finish],[a,a,finish],[a,finish,artifact()],
                     [{**a,"filenames":[]},finish],
                     [{**a,"filenames":["x.rmeta","x.exe"]},finish],
                     [{**a,"filenames":["x.rlib"]},finish],
                     [{**a,"target":target("other")},finish],
                     [a,message("E0308"),finish]):
            with self.subTest(rows=rows):
                self.assertEqual(self.run_case(rows,code=0,typecheck=True)["gate"],"STOPPED")
        self.assertEqual(self.run_case([a,finish],code=101,typecheck=True)["gate"],"STOPPED")

    def test_typecheck_error_category_distinct_with_no_artifact(self):
        r=self.run_case([message("E0382"),{"reason":"build-finished","success":False}],
                        code=101,typecheck=True)
        self.assertEqual(r["classification"],"TYPECHECK_DIAGNOSTIC_ONLY")
        self.assertEqual(r["rustc_codes"],["E0382"])
        self.assertEqual(r["platform_test_metadata"],0)
        self.assertEqual(r["gate"],"STOPPED")

    def test_bounds_missing_and_symlink_fail_closed(self):
        with tempfile.TemporaryDirectory() as t:
            a,b=Path(t)/"a",Path(t)/"b"
            b.write_text("normal",encoding="utf-8")
            self.assertEqual(d.classify(a,b,101)["input"],"MISSING_CHANGED_INVALID_OR_LIMIT")
            a.write_bytes(b"x"*31)
            for attr,limit in (("MAX_JSON",10),("MAX_LINE",10)):
                with patch.object(d,attr,limit):
                    self.assertEqual(d.classify(a,b,101)["input"],"MISSING_CHANGED_INVALID_OR_LIMIT")
            a.write_bytes(b"\xff")
            self.assertEqual(d.classify(a,b,101)["input"],"MISSING_CHANGED_INVALID_OR_LIMIT")
            a.write_text("{}\n{}\n",encoding="utf-8")
            with patch.object(d,"MAX_LINES",1):
                self.assertEqual(d.classify(a,b,101)["input"],"MISSING_CHANGED_INVALID_OR_LIMIT")
            with patch.object(d,"MAX_STDERR",1):
                self.assertEqual(d.classify(a,b,101)["input"],"MISSING_CHANGED_INVALID_OR_LIMIT")

    def test_code_bound_not_partial_pass(self):
        with patch.object(d,"MAX_CODES",1):
            r=self.run_case([message("E0001"),message("E0002")])
        self.assertEqual(r["input"],"MISSING_CHANGED_INVALID_OR_LIMIT")
        self.assertEqual(r["rustc_codes"],[])

if __name__=="__main__": unittest.main()
