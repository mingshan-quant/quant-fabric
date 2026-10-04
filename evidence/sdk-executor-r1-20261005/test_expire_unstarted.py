"""Synthetic funding/clock, genuine original kernel, no native invocation."""
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from test_late_completion import T
from synthetic_funding_fixture import fund
import engineering_adapter as A

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.f=T.Fixture(self.tmp.name);fund(self.f,True)
        self.f.grant['sdk_executor']={'state_dir':'04_reports/native'};self.f.persist_grant();self.claim=self.f.admit()
    def expired(self):
        clock=patch.object(A,'datetime');value=clock.start();self.addCleanup(clock.stop)
        value.now.return_value=datetime.now(timezone.utc)+timedelta(hours=2);value.fromisoformat.side_effect=datetime.fromisoformat
    def test_expired_unstarted_terminal_no_refund(self):
        self.expired();done=self.f.engine.expire_unstarted(self.claim['work']);self.assertEqual(done['phase'],'EXPIRED_UNSTARTED');self.assertFalse(done['resource_refunded']);self.assertEqual(done['provider_calls'],0);self.assertEqual(self.f.calls,0)
        self.assertEqual(self.f.engine.expire_unstarted(self.claim['work']),done)
    def test_nonexpired_refused(self):
        with self.assertRaisesRegex(ValueError,'claim_not_expired'):self.f.engine.expire_unstarted(self.claim['work'])
    def test_unknown_and_dispatch_never_released(self):
        for phase in ['UNKNOWN','DISPATCH_REQUESTED']:
            record=dict(self.claim,phase=phase);self.f.engine.publish('SYNTHETIC-'+phase,record)
            self.expired();self.assertEqual(self.f.engine.expire_unstarted(self.claim['work'])['phase'],phase)
    def test_expiry_cas_rechecks_native_absence(self):
        self.expired();publish=self.f.engine.publish
        def race(ident,record,guard=None):
            from types import SimpleNamespace
            _,key=T.C.identity(SimpleNamespace(task_id=self.claim['task_id'],source_id=self.claim['source_id'],run_id=self.claim['native_review_id']))
            (self.f.root/'04_reports/native'/key).mkdir(parents=True)
            return publish(ident,record,guard)
        self.f.engine.publish=race
        with self.assertRaisesRegex(ValueError,'unstarted_capture_evidence'):self.f.engine.expire_unstarted(self.claim['work'])
        self.assertEqual(A.latest(self.f.engine.history(),self.claim['work'])['phase'],'CLAIMED')

    def test_native_directory_even_partial_refuses(self):
        from types import SimpleNamespace
        _,key=T.C.identity(SimpleNamespace(task_id=self.claim['task_id'],source_id=self.claim['source_id'],run_id=self.claim['native_review_id']))
        (self.f.root/'04_reports/native'/key).mkdir(parents=True);self.expired()
        with self.assertRaisesRegex(ValueError,'unstarted_capture_evidence'):self.f.engine.expire_unstarted(self.claim['work'])
if __name__=='__main__':unittest.main()
