import io
import json
import unittest
import direct_copyfile2_contract as d
import direct_copyfile2_host_boundary as h


def wire(report):
    return (d.PREFIX + json.dumps(report) + "\n").encode("ascii")


def report():
    rows = []
    for arm in d.ARMS:
        o = d.Observer(arm)
        o.observe(True, d.CHUNK_FINISHED, d.TOTAL, 1)
        rows.append(d.classify(o.row(d.ABORTED), arm, True, True))
    return {"schema": 1, "status": "COMPLETE", "reason": "COMPLETE", "proof": d.shared.PROOF, "rows": rows}


class Boundary(unittest.TestCase):
    def test_gate_must_receive_exact_token_and_job(self):
        h.ready(io.BytesIO(h.READY), lambda: True)
        for data, job in [(b"", True), (h.READY, False), (b"wrong\n", True), (h.READY[:-1], True), (h.READY + b"extra", True)]:
            with self.assertRaises(ValueError):
                h.ready(io.BytesIO(data), lambda: job)

    def test_exact_report_crosschecks_exit(self):
        r = report()
        self.assertEqual(h.validate_output(wire(r), 0)["child"], r)
        for code in (1, 2, True, -1):
            with self.assertRaises(ValueError):
                h.validate_output(wire(r), code)

    def test_safe_inconclusive_only_exit_two(self):
        r = report()
        o = d.Observer("unbuffered")
        o.observe(True, d.CHUNK_FINISHED, d.TOTAL, d.TOTAL)
        r["rows"][-1] = d.classify(o.row(0), "unbuffered", True, False)
        self.assertEqual(h.validate_output(wire(r), 2)["child_exit"], 2)
        with self.assertRaises(ValueError):
            h.validate_output(wire(r), 0)

    def test_stopped_only_exit_one(self):
        r = report()
        r.update(status="STOPPED", reason="WORKER_TIMEOUT", rows=r["rows"][:1])
        self.assertEqual(h.validate_output(wire(r), 1)["child_exit"], 1)
        with self.assertRaises(ValueError):
            h.validate_output(wire(r), 0)

    def test_exact_boundary_rejection(self):
        r = {"schema": 1, "status": "BOUNDARY_REJECTED"}
        self.assertEqual(h.validate_output(wire(r), 1)["child"], r)
        for bad in [{**r, "schema": True}, {**r, "path": "private"}, {**r, "schema": 2}]:
            with self.assertRaises(ValueError):
                h.validate_output(wire(bad), 1)

    def test_rejects_unknown_framing_and_sensitive_output(self):
        good = wire(report())
        for bad in [b"", b"private\n" + good, good + good, good + b"\n", b"x" * (h.LIMIT + 1),
                    d.PREFIX.encode() + b'{"schema":1,"schema":1,"status":"BOUNDARY_REJECTED"}',
                    good.replace(b'"source_integrity": true', b'"source_integrity": "secret"')]:
            with self.assertRaises((ValueError, UnicodeError)):
                h.validate_output(bad, 0)

    def test_crlf_valid(self):
        good = wire(report()).replace(b"\n", b"\r\n")
        self.assertEqual(h.validate_output(good, 0)["child_exit"], 0)
