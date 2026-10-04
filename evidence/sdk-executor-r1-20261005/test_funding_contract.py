"""Synthetic issuer/Owner/funds statements; actual canonical SQLite registration."""
import tempfile
import unittest
from datetime import datetime,timezone
from unittest.mock import patch
from test_late_completion import T
from synthetic_funding_fixture import fund

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.f=T.Fixture(self.tmp.name)
        patch('subprocess.Popen',side_effect=AssertionError('NO_PROCESS')).start();self.addCleanup(patch.stopall)
    def resource(self):
        return self.f.engine.resource(self.f.request_ref,self.f.grant_ref,self.f.accept_ref,datetime.now(timezone.utc),True)
    def test_initial_governance_does_not_need_own_future_capture(self):
        fund(self.f,True);del self.f.grant['governance_capture'];del self.f.grant['governance_decision'];self.f.persist_grant()
        claim=self.f.admit();self.assertEqual(claim['phase'],'CLAIMED');self.assertEqual(self.f.calls,0)
    def test_technical_acceptance_v1_cannot_authorize_new_spending(self):
        with self.assertRaisesRegex(ValueError,'legacy_v1_no_new_spending'):self.f.admit()
        self.assertEqual(self.f.engine.history(),[])
    def test_missing_financial_allocation_is_not_technical_go(self):
        self.f.grant['schema']='quant-fabric/engineering-native-resource/2';self.f.persist_grant()
        with self.assertRaises(KeyError):self.resource()
    def test_missing_or_changed_original_registration(self):
        fund(self.f,True)
        import sqlite3
        with sqlite3.connect(self.f.root/'14_ledgers'/self.f.engine.kernel.DB_NAME) as c:
            c.execute("UPDATE commands SET payload_json='{}' WHERE command_type='engineering_funding_allocation_v1'")
        with self.assertRaises(KeyError):self.resource()
    def test_original_inventory_missing_or_stale(self):
        fund(self.f,True)
        import sqlite3
        with sqlite3.connect(self.f.root/'14_ledgers'/self.f.engine.kernel.DB_NAME) as c:
            c.execute("UPDATE commands SET command_type='SYNTHETIC_REMOVED' WHERE command_id='SYNTHETIC-INVENTORY'")
        with self.assertRaisesRegex(ValueError,'funding_original_inventory'):self.f.admit()

    def test_source_drift_in_upper_fails_before_claim(self):
        allocation=fund(self.f,True)
        (self.f.root/allocation['upper_available_resource']['path']).write_text('{}')
        with self.assertRaisesRegex(ValueError,'ref_pin'):self.f.admit()
        self.assertEqual(self.f.engine.history(),[])
    def test_financial_signature_rejected(self):
        fund(self.f,True);self.f.errors=['SYNTHETIC_SIGNATURE_INVALID']
        with self.assertRaisesRegex(ValueError,'real_signature_contract'):self.f.admit()
    def test_same_upper_cannot_refill_changed_target(self):
        fund(self.f,True);self.f.admit()
        # Fresh Builder identity alone never resets durable upper pool. The
        # signed allocation is request-pinned as well, so this drift fails first.
        self.f.request['target_manifest']=self.f.ref('04_reports/target2.json',{'synthetic':'new'});self.f.request_ref=self.f.ref('04_reports/request.json',self.f.request);self.f.grant['request']=self.f.request_ref;self.f.persist_grant()
        with self.assertRaisesRegex(ValueError,'funding_scope'):self.f.admit()
        self.assertEqual(self.f.calls,0)
if __name__=='__main__':unittest.main()
