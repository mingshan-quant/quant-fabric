"""Builder tests only; use the existing controller suite and actual failed body."""
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
D = HERE.parents[1]
sys.path[:0] = [str(HERE/'candidate'),str(D/'candidate'),str(D/'tests')]
import research_program_recovery as recovery
import research_program_controller as controller

spec = importlib.util.spec_from_file_location('original_program_tests',D/'tests/test_research_program.py')
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)
raw = (D/'research/v8-result.json').read_bytes()
assert hashlib.sha256(raw).hexdigest() == 'ea57f419b9adfdf17a36754bf2a3559a4cf508d9014097b0c3dad1cd0974aafa'
evidence = json.loads(raw)


class FailureTests(unittest.TestCase):
    def test_actual_failure_classified_without_retry_or_outcome(self):
        self.assertTrue(recovery.pre_execution_local_materialization_failure(evidence))
        self.assertFalse(recovery.pre_execution_transport_failure(evidence))

    def test_each_required_top_field_missing_fails_closed(self):
        for key in evidence:
            if key not in {'status_ok','engine_started','economic_outcome','external_fetch_allowed',
                           'no_trading_started','structured_backtest_result','backtest_result_file',
                           'backtest_command','data_prepare','research_input_artifact'}:
                continue
            with self.subTest(key=key):
                changed=copy.deepcopy(evidence);changed.pop(key)
                self.assertFalse(recovery.pre_execution_local_materialization_failure(changed))

    def test_outcome_or_engine_visible_is_not_reopen(self):
        for key,value in [('status_ok',True),('engine_started',True),('economic_outcome',True),
                          ('structured_backtest_result',{'profit_abs':0}),('backtest_result_file','native.zip')]:
            with self.subTest(key=key):
                changed=copy.deepcopy(evidence);changed[key]=value
                self.assertFalse(recovery.pre_execution_local_materialization_failure(changed))

    def test_metadata_or_hash_error_is_not_local_repair(self):
        for field,value in [('failure_family','integrity'),('failure_stage','manifest_validation'),
                            ('errors',['artifact_manifest_hash_mismatch'])]:
            changed=copy.deepcopy(evidence);changed['research_input_artifact'][field]=value
            self.assertFalse(recovery.pre_execution_local_materialization_failure(changed))

    def test_no_policy_means_old_pending_failure_stays_blocked(self):
        program=old.fixture()
        task=old.task(program,'carry','failed')
        self.assertEqual(controller.select_trial(program,[task],{},old.datetime(2026,9,9,tzinfo=old.timezone.utc))['status'],
                         'WAIT_RESULT_CUSTODY_OR_REPAIR')

    def test_exact_economic_intent_and_repair_capability_required(self):
        previous={'task_type':'freqtrade_min_backtest','target_node':'local-01',
                  'params':{'fee':0.0005,'require_cashflow_worker_identity':{
                      'version':'1.1.23.108','source_hash':'a'*64,'package_hash':'b'*64,'manifest_identity_hash':'c'*64}}}
        successor=copy.deepcopy(previous)
        target={'version':'1.1.23.109','source_hash':'d'*64,'package_hash':'e'*64,'manifest_identity_hash':'f'*64}
        cap='research_artifact_compact_workspace_v1'
        successor['params']['require_cashflow_worker_identity']=target
        successor['required_capabilities']=[cap]
        successor['require_worker_version']='V1.1.23.109'
        reference={'repair':{'schema':'explicit_local_materialization_repair_v1',
                            'required_capability':cap,'target_worker_identity':target}}
        recovery.validate_materialization_repair(reference,previous,successor)
        for altered in ('cost','capability','identity'):
            changed=copy.deepcopy(successor)
            if altered=='cost':changed['params']['fee']=0
            elif altered=='capability':changed['required_capabilities']=[]
            else:changed['params']['require_cashflow_worker_identity']=previous['params']['require_cashflow_worker_identity']
            with self.assertRaises(ValueError):recovery.validate_materialization_repair(reference,previous,changed)


suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromModule(old),
                         unittest.defaultTestLoader.loadTestsFromTestCase(FailureTests)])
output=io.StringIO()
result=unittest.TextTestRunner(stream=output,verbosity=2).run(suite)
receipt={'tests':result.testsRun,'passed':result.wasSuccessful(),'output':output.getvalue(),
         'scope':'Builder original-controller regression and actual local-I/O failure',
         'candidate':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (HERE/'candidate').glob('*.py')},
         'canonical_writes':0,'research_executions':0,'formal_acceptance':False}
print(json.dumps(receipt,indent=2))
raise SystemExit(0 if result.wasSuccessful() else 1)
