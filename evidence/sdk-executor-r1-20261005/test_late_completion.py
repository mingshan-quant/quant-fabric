"""New bounded race, real original kernel/capture, explicit acceptance double."""
import importlib.util
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import engineering_adapter as A
from synthetic_funding_fixture import fund
p=os.environ.get('QF_ORIGINAL_ADAPTER_TEST','/workspace/engineering-adapter-r1/test_adapter.py')
spec=importlib.util.spec_from_file_location('_original_fixture',p);T=importlib.util.module_from_spec(spec);spec.loader.exec_module(T);T.A=A
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.f=T.Fixture(self.tmp.name);fund(self.f)
        patch('subprocess.Popen',side_effect=AssertionError('NO PROCESS')).start();self.addCleanup(patch.stopall)
    def accept(self,work):
        return self.f.engine.consume_result(work,SimpleNamespace(associate=lambda *a:{'SYNTHETIC_ACCEPTANCE_BOUNDARY':True}))
    def late(self,exception):
        claim=self.f.admit();original=self.f.executor.run_captured
        def during(*args):
            ref=original(*args);self.f.engine.recover(claim['work'],ref);accepted=self.accept(claim['work']);self.assertEqual(accepted['phase'],'ACCEPTED')
            if exception:raise OSError('synthetic late executor error')
            return ref
        self.f.executor.run_captured=during
        result=self.f.engine.start(claim['work']);self.assertEqual(result['phase'],'ACCEPTED');self.assertEqual(A.latest(self.f.engine.history(),claim['work'])['phase'],'ACCEPTED')
        self.assertEqual(self.f.engine.start(claim['work'])['phase'],'ACCEPTED');self.assertEqual(self.f.calls,1)
    def test_late_success_keeps_accepted(self):self.late(False)
    def test_late_error_keeps_accepted(self):self.late(True)
    def test_transaction_race_keeps_accepted(self):
        claim=self.f.admit();publish=self.f.engine.publish
        def raced(ident,record,guard=None):
            if ident.startswith('engineering-completion:'):
                self.f.engine.recover(claim['work'],record['capture_receipt']);self.accept(claim['work'])
            return publish(ident,record,guard)
        self.f.engine.publish=raced
        self.assertEqual(self.f.engine.start(claim['work'])['phase'],'ACCEPTED');self.assertEqual(self.f.calls,1)
if __name__=='__main__':unittest.main()
