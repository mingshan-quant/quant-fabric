"""Synthetic custody attacks; native field/ZIP semantics have separate tests."""
import copy
import hashlib
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'candidate'))
from native_execution_result_custody import recompute_received


class NativeCustodyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.raw = b'SYNTHETIC_CAPSULE_NATIVE_PARSER_TESTED_SEPARATELY'
        path = self.root/'03_evidence/inbox/capsule.zip'
        path.parent.mkdir(parents=True)
        path.write_bytes(self.raw)
        self.runtime = {'version':'1.1.23.108','package_hash':'p','source_hash':'s','manifest_identity_hash':'m'}
        self.att = {'attestation_status':'VERIFIED','runtime_identity_match':True,
            'authenticated_scope':'node_bound','conflicts':[],
            'lineage':{'task_id':'t','claim_id':'c'},
            'runtime_identity':{'worker_version':'1.1.23.108','runtime_instance_id':'g',
                                'package_hash':'p','source_hash':'s','manifest_identity_hash':'m'}}
        self.claim = {'task_id':'t','target_node':'local-01','claim_id':'c','_v8_commit_seq':1,
                      'worker_generation':'g','claimed_at':'1970-01-01T00:00:09+00:00'}
        self.result = {'task_id':'t','node_id':'local-01','kernel_commit_seq':4,'producer_attestation':copy.deepcopy(self.att)}
        self.source = {'task_id':'t','kernel_commit_seq':3,'producer_attestation':copy.deepcopy(self.att),
            'node_id':'local-01','timestamp':'1970-01-01T00:00:21+00:00',
            'stored_as':'capsule.zip','content_sha256':hashlib.sha256(self.raw).hexdigest(),
            'evidence_type':'freqtrade_native_execution_sources','evidence_id':'e'}
        self.params = {'require_native_execution_contract_v1':True,'research_only':True,
            'candidate_stage':'discovery','live_forbidden':True,'dry_run_forbidden':True,
            'require_cashflow_worker_identity':self.runtime}
        self.report = {'conformant':True, 'test_only':True}
        self.ev = {'backtest_command':{'test_window':[10,20]},'structured_backtest_result':{
            'native_execution_conformance':{'schema_version':'native_execution_conformance_v1',
                'requested':True,'producer_claim':{'task_id':'t','claim_id':'c','worker_generation':'g'},
                'report':copy.deepcopy(self.report)}}}
        self.module = types.ModuleType('qf_native_execution_artifact')
        self.module.ARCHIVE_TYPE = 'freqtrade_native_execution_sources'
        self.module.SCHEMA = 'native_execution_conformance_v1'
        self.module.CAPSULE_LIMIT = 1024
        self.module.sha = lambda raw: hashlib.sha256(raw).hexdigest()
        self.module.execution_window = lambda command: command['test_window']
        self.module.read_bounded = lambda path, limit, role: path.read_bytes()
        self.module.recompute_native_execution = lambda *args: copy.deepcopy(self.report)

    def run_state(self, sources=None):
        with patch.dict(sys.modules, {'qf_native_execution_artifact':self.module}):
            return recompute_received(self.ev,self.result,[self.source] if sources is None else sources,
                                      self.params,self.claim,self.root)

    def test_authenticated_sources_recompute_not_accept(self):
        value = self.run_state()
        self.assertTrue(value['hub_recomputed'])
        self.assertFalse(value['formal_acceptance'])
        self.assertFalse(value['economic_promotion'])

    def test_worker_ack_without_canonical_receipt_is_not_evidence(self):
        with self.assertRaisesRegex(ValueError,'source_receipt_missing'):
            self.run_state([])

    def test_raw_mutation(self):
        (self.root/'03_evidence/inbox/capsule.zip').write_bytes(b'mutated')
        with self.assertRaisesRegex(ValueError,'received_bytes_mutated'):
            self.run_state()

    def test_cross_claim_generation_source_runtime_and_authority(self):
        changes = [('runtime_instance_id','stale'),('source_hash','wrong'),('worker_version','1.1.23.107')]
        for key, value in changes:
            old = copy.deepcopy(self.source)
            self.source['producer_attestation']['runtime_identity'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.run_state()
            self.source = old
        self.source['producer_attestation']['lineage']['claim_id'] = 'other'
        with self.assertRaisesRegex(ValueError,'source_receipt_missing'):
            self.run_state()

    def test_self_promoted_source_rejected(self):
        for key, value in [('attestation_status','DECLARED'),('runtime_identity_match',False),
                           ('authenticated_scope',None),('conflicts',['conflict'])]:
            old = copy.deepcopy(self.source)
            self.source['producer_attestation'][key] = value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError,'source_not_authenticated'):
                self.run_state()
            self.source = old

    def test_late_or_preclaim_capsule_rejected(self):
        for seq in (0,1,4,5):
            self.source['kernel_commit_seq'] = seq
            with self.subTest(seq=seq), self.assertRaises(ValueError):
                self.run_state()

    def test_canonical_claim_generation_and_time_bound(self):
        for value in (None, '', 'wrong'):
            self.claim['worker_generation'] = value
            with self.subTest(generation=value), self.assertRaises(ValueError):
                self.run_state()
        self.claim['worker_generation'] = 'g'
        self.claim['claimed_at'] = '1970-01-01T00:05:00+00:00'
        with self.assertRaisesRegex(ValueError,'execution_predates_claim'):
            self.run_state()
        self.claim['claimed_at'] = '1970-01-01T00:00:09'
        with self.assertRaises(ValueError):
            self.run_state()

    def test_future_command_after_hub_receipt(self):
        self.ev['backtest_command']['test_window'][1] = 120
        with self.assertRaisesRegex(ValueError,'execution_after_source_receipt'):
            self.run_state()

    def test_receipt_node_evidence_and_hash_contradictions(self):
        original = copy.deepcopy(self.source)
        for update in ({'node_id':'other'}, {'lineage':{'task_id':'t','claim_id':'c','evidence_id':'other'}},
                       {'artifact_binding':{'bound':True,'hub_computed':True,'artifact_id':'capsule.zip','artifact_sha256':'wrong'}}):
            self.source['producer_attestation'].update(update)
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.run_state()
            self.source = copy.deepcopy(original)

    def test_path_escape_and_conflicting_replay(self):
        other = copy.deepcopy(self.source)
        other['content_sha256'] = 'different'
        with self.assertRaisesRegex(ValueError,'conflicting_current_claim_capsules'):
            self.run_state([self.source,other])
        self.source['stored_as'] = '../capsule.zip'
        with self.assertRaisesRegex(ValueError,'source_path'):
            self.run_state()

    def test_claimed_pass_must_reproduce(self):
        self.report['conformant'] = False
        with self.assertRaisesRegex(ValueError,'producer_report_not_reproduced'):
            self.run_state()
        self.ev['structured_backtest_result']['native_execution_conformance']['report'] = self.report
        with self.assertRaisesRegex(ValueError,'resolved_contract_not_conformant'):
            self.run_state()

    def test_replay_determinism(self):
        self.assertEqual(self.run_state(),self.run_state())
        value = self.run_state([self.source,copy.deepcopy(self.source)])
        self.assertEqual(value['report'],self.report)
        self.assertFalse(value['economic_promotion'])
        late = copy.deepcopy(self.source)
        late['kernel_commit_seq'] = 5
        self.assertEqual(self.run_state([self.source,late]),self.run_state())


if __name__ == '__main__':
    unittest.main()
