"""Source-based boundary proofs only. No new receiver/grant/claim schema.

All capture reservations and recovery receipts are synthetic temporary fixtures;
no native child, Hermes chat, systemd, model, Worker, network or production path.
"""
import ast
from argparse import Namespace
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'fixtures'))
import native_run as N
import custody_contract as C
import settlement_contract as S

class Boundaries(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        for name in ['Popen','run']:
            guard=patch.object(N.subprocess,name,side_effect=AssertionError('FORBIDDEN_NATIVE_OR_NETWORK_EXECUTION'))
            guard.start();self.addCleanup(guard.stop)
    def args(self,**changes):
        fields=dict(mode='run',state_dir=str(self.root/'capture'),task_id='SYNTHETIC_NOT_MISSION_CLAIM',
            source_id='SYNTHETIC_NOT_HERMES',run_id='synthetic-A',attempt_id='synthetic-first',
            authorization_ref='SYNTHETIC_LABEL_NOT_A_GRANT',session_id=None,
            max_bytes=1024,max_line=1024,max_events=8,timeout=1,grace=.1,input_timeout=1,memory_mib=128)
        fields.update(changes);return Namespace(**fields)
    def reserve(self,args):
        with N.locked_run(args) as (binding,key,run):
            attempt,manifest=N.reserve(args,binding,key,run)
            return binding,key,run,attempt,manifest

    def test_reference_label_does_not_validate_a_governance_grant(self):
        args=self.args();_,_,_,attempt,manifest=self.reserve(args)
        self.assertEqual(manifest['binding']['authorization_ref'],'SYNTHETIC_LABEL_NOT_A_GRANT')
        self.assertTrue((attempt/'manifest.json').is_file())
        self.assertFalse((attempt/'process.json').exists());self.assertFalse((attempt/'execution.json').exists())

    def test_capture_authorization_label_is_not_a_global_resource_consumption(self):
        first=self.reserve(self.args(run_id='synthetic-A'))
        second=self.reserve(self.args(run_id='synthetic-B'))
        self.assertNotEqual(first[1],second[1])
        self.assertEqual(first[4]['binding']['authorization_ref'],second[4]['binding']['authorization_ref'])
        # This is expected for a capture wrapper, not a permission bypass to execute.
        self.assertFalse((first[3]/'process.json').exists());self.assertFalse((second[3]/'process.json').exists())

    def test_same_attempt_refused_even_with_another_label(self):
        self.reserve(self.args())
        with self.assertRaisesRegex(N.Refused,'attempt already consumed'):
            self.reserve(self.args(authorization_ref='SYNTHETIC_OTHER_LABEL'))

    def test_same_label_refused_for_a_second_attempt_in_same_run(self):
        self.reserve(self.args())
        with self.assertRaisesRegex(N.Refused,'distinct, newly authorized reference'):
            self.reserve(self.args(attempt_id='synthetic-second'))

    def test_restart_missing_termination_evidence_never_automatically_retries(self):
        self.reserve(self.args())
        with self.assertRaisesRegex(N.Refused,'lacks termination evidence; collect only'):
            self.reserve(self.args(attempt_id='synthetic-second',authorization_ref='SYNTHETIC_OTHER_LABEL'))

    def test_existing_capture_lock_refuses_concurrent_attempt(self):
        args=self.args()
        with N.locked_run(args):
            with self.assertRaisesRegex(N.Refused,'run is locked'):
                with N.locked_run(args):self.fail('concurrent lock accepted')

    def test_collect_live_wrapper_refuses_and_does_not_invent_result(self):
        args=self.args();binding,key,_,attempt,_=self.reserve(args)
        with self.assertRaisesRegex(N.Refused,'wrapper may still be alive'):
            N.collect(attempt,binding,key,args)
        self.assertFalse((attempt/'receipt.json').exists())

    def test_unknown_recovery_repeat_is_capture_only_and_retry_remains_fenced(self):
        args=self.args();binding,key,_,attempt,_=self.reserve(args)
        (attempt/'stdout.raw').write_bytes(b'');(attempt/'stderr.raw').write_bytes(b'')
        with patch.object(N,'alive',return_value=False):
            receipt=N.collect(attempt,binding,key,args);raw=(attempt/'receipt.json').read_bytes()
            repeat=N.collect(attempt,binding,key,args)
        self.assertEqual(receipt,repeat);self.assertEqual(raw,(attempt/'receipt.json').read_bytes())
        self.assertEqual(receipt['authority'],'capture_only_not_acceptance')
        self.assertEqual(receipt['execution']['reason'],'unknown_after_interruption')
        self.assertIsNone(receipt['execution']['native_exit_code']);self.assertFalse(receipt['result_available'])
        self.assertFalse((attempt/'execution.json').exists())
        with self.assertRaisesRegex(N.Refused,'collect only'):
            self.reserve(self.args(attempt_id='synthetic-second',authorization_ref='SYNTHETIC_NEW_LABEL'))

    def test_duplicate_native_results_are_issues_not_two_accepted_results(self):
        _,_,_,_,manifest=self.reserve(self.args());parser=N.Lines(manifest)
        event=N.encoded({'type':'result','session_id':'SYNTHETIC_SESSION'})
        parser.feed(event+event);parser.finish()
        self.assertEqual(parser.result_count,2);self.assertIn('duplicate_result',parser.issues)

    def test_existing_custody_request_is_not_an_engineering_command_permission(self):
        request={'schema':'quant-fabric/github-delivery-request/1','repository':C.REPO,'repository_id':C.REPO_ID,
            'task_id':'SYNTHETIC_CUSTODY_ONLY','branch':'codex/source24-loader-offline-20261003',
            'scope':'engineering_custody_only','production_execution':False,'commit':'1'*40,
            'manifest_path':'evidence/SYNTHETIC/manifest.json','manifest_sha256':'2'*64,
            'command':'SYNTHETIC_ARBITRARY_COMMAND_NOT_EXECUTED'}
        self.assertEqual(C.request(request,[request['branch']]),request)
        # Custody ignores extra fields; a review intake cannot turn them into argv.
        self.assertFalse(request['production_execution'])

    def test_settlement_epoch_rejects_engineering_custody_event(self):
        epoch={'schema_version':S.EPOCH_SCHEMA,'epoch_id':'SYNTHETIC-OLD','policy':{'path':'SYNTHETIC','sha256':'1'*64},'event':{}}
        event={'schema':'quant-fabric/github-delivery-request/1','scope':'engineering_custody_only','production_execution':False}
        with self.assertRaisesRegex(ValueError,'epoch_event_fields'):S.epoch_contract(epoch,event)

    def test_settlement_resource_limits_are_not_an_arbitrary_review_pool(self):
        with self.assertRaisesRegex(ValueError,'epoch_exact_n_plus_three'):
            S.epoch_limits({'historical_debits':65,'additional_calls':1,'global_total':66,'parallel':1,'paid_retries':0})
        # Testing a reject branch is not constructing or authorizing a new grant.

    def test_pure_fixture_functions_exact_and_capture_original_pin(self):
        self.assertEqual(hashlib.sha256((HERE/'fixtures/native_run.py').read_bytes()).hexdigest(),
                         '7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975')
        pins=json.loads((HERE/'fixtures/extraction-pins.json').read_bytes())
        for item in pins:
            tree=ast.parse((HERE/'fixtures'/item['fixture']).read_bytes())
            functions={n.name:hashlib.sha256(ast.dump(n,include_attributes=False).encode()).hexdigest()
                       for n in tree.body if isinstance(n,ast.FunctionDef)}
            self.assertEqual(functions,item['functions'])

if __name__=='__main__':unittest.main(verbosity=2)
