import io
import sys
import unittest
from unittest.mock import Mock
import hosted_profile_cancel_v3_gate as gate


class Gate(unittest.TestCase):
    def test_exact_ready_and_eof(self):
        gate.ready(io.BytesIO(gate.READY), lambda: True)
        for packet, membership in [(b"", True),(gate.READY, False),(b"wrong\n",True),
                                   (gate.READY[:-1],True),(gate.READY+b"extra",True)]:
            with self.assertRaises(ValueError):
                gate.ready(io.BytesIO(packet), lambda: membership)

    def test_refusal_never_executes_child(self):
        execute = Mock()
        for packet, membership, args in [(b"",True,["run"]),(gate.READY,False,["run"]),
                                          (gate.READY,True,["validate-only"])]:
            with self.assertRaises(ValueError):
                gate.launch(io.BytesIO(packet),lambda:membership,args,execute)
        execute.assert_not_called()

    def test_only_existing_child_run_after_gate(self):
        execute = Mock(side_effect=SystemExit(0))
        old = sys.argv[:]
        try:
            with self.assertRaises(SystemExit):
                gate.launch(io.BytesIO(gate.READY),lambda:True,["run","--stage","synthetic"],execute)
            self.assertTrue(sys.argv[0].endswith("hosted_profile_cancel_child.py"))
            self.assertEqual(sys.argv[1:],["run","--stage","synthetic"])
            execute.assert_called_once_with(sys.argv[0],run_name="__main__")
        finally:
            sys.argv[:] = old
