import ast
import base64
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

X = Path(__file__).resolve().parent
sys.path[:0] = [str(X/'candidate'), str(X.parent/'export-recovery-analysis/candidate'),
               str(X/'preimage/10_scripts')]
import normal_run_recovery_custody as custody
import qf_normal_run_source_recovery as helper
from worker_recovery_methods import RecoveryMethods

probe = max(X.glob('custody-probe-*.json'), key=lambda p:p.name)
REQUEST = json.loads(probe.read_bytes())['request']
original_rows = json.loads((X.parent/'native-recovery-original-custody.json').read_bytes())['rows']


class Integration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.rows = []
        for item in original_rows:
            row = copy.deepcopy(item['body'])
            row['kernel_commit_seq'] = row['_v8_commit_seq']
            self.rows.append((item['ledger'], row))
        self.patcher = patch.object(custody, 'history', lambda *args:self.rows)
        self.patcher.start(); self.addCleanup(self.patcher.stop)
        inbox = self.root/'03_evidence/inbox';inbox.mkdir(parents=True)
        ev = next(row for path,row in self.rows if row.get('content_sha256')==REQUEST['hub_evidence']['sha256'])
        (inbox/ev['stored_as']).write_bytes(base64.b64decode(REQUEST['original_evidence_base64']))

    def test_actual_original_rebuild(self):
        got = custody.request_for(self.root, REQUEST['original_task']['task_id'], REQUEST['hub_evidence']['sha256'])
        got['operation']='recover'
        self.assertEqual(got, REQUEST)

    def test_original_authentication_mutations(self):
        for kind in ('wrong_node','wrong_claim','wrong_runtime','wrong_hash','unverified','old_order'):
            with self.subTest(kind=kind):
                rows=copy.deepcopy(self.rows)
                index=next(v for p,v in self.rows if v.get('content_sha256')==REQUEST['hub_evidence']['sha256'])
                if kind=='wrong_node': index['node_id']='local-02'
                if kind=='wrong_claim': index['producer_attestation']['lineage']['claim_id']='other'
                if kind=='wrong_runtime': index['producer_attestation']['runtime_identity']['source_hash']='0'*64
                if kind=='wrong_hash': index['content_sha256']='0'*64
                if kind=='unverified': index['producer_attestation']['attestation_status']='DECLARED'
                if kind=='old_order': index['_v8_commit_seq']=1
                with self.assertRaises((ValueError,KeyError)):
                    custody.request_for(self.root,REQUEST['original_task']['task_id'],REQUEST['hub_evidence']['sha256'])
                self.rows=rows

    def test_mutated_received_bytes_fail(self):
        ev=next(v for p,v in self.rows if v.get('content_sha256')==REQUEST['hub_evidence']['sha256'])
        (self.root/'03_evidence/inbox'/ev['stored_as']).write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'received_hash'):
            custody.request_for(self.root,REQUEST['original_task']['task_id'],REQUEST['hub_evidence']['sha256'])

    def test_worker_invalid_claim_never_reads(self):
        worker=RecoveryMethods();worker.node_id='local-01';worker.config={};worker._runtime_instance_id='new'
        with patch.object(helper,'recover_sources',side_effect=AssertionError('read forbidden')):
            value=worker._execute_normal_run_source_recovery('bad',REQUEST,{})
        self.assertEqual(value['status'],'failed')
        self.assertFalse(value['details']['recovery_read_started'])

    def test_worker_matching_claim_source_failure_truthful(self):
        worker=RecoveryMethods();worker.node_id='local-01';worker._runtime_instance_id='newgen'
        tid=helper.maintenance_task_id(REQUEST)
        task={'task_id':tid,'task_type':custody.TYPE,'params':REQUEST,'claim_id':'newclaim',
              'lease_token':'fixture_only','worker_generation':'newgen'}
        worker.config={'current_task':tid};worker._current_claim_context=task.copy()
        worker.evidence_dir=self.root
        worker._freqtrade_layout=lambda p:{'backtest_results_path':self.root}
        worker._original_export_recovery_upload_ok=lambda p:True
        worker._finalize_light_evidence=lambda tid,tt,e:{'status':e['result_status'],'details':e,'upload':{'status':'stored'}}
        with patch.object(helper,'recover_sources',side_effect=ValueError('normal_source_recovery:missing_fixture')):
            out=worker._execute_normal_run_source_recovery(tid,REQUEST,task)
        self.assertEqual(out['status'],'failed')
        self.assertEqual(out['details']['failure_reason'],'normal_source_recovery:missing_fixture')
        self.assertFalse(out['details']['economic_rerun'])

    def test_only_schema2_changes_ingestion(self):
        before=ast.parse((X/'preimage/10_scripts/safe_task_ingestion.py').read_text())
        after=ast.parse((X/'candidate/safe_task_ingestion.py').read_text())
        class Revert(ast.NodeTransformer):
            def visit_If(self,node):
                node=self.generic_visit(node)
                if 'normal_run_source_recovery_request_v2' in ast.unparse(node.test):
                    return node.orelse
                return node
        self.assertEqual(ast.dump(before),ast.dump(Revert().visit(after)))


if __name__=='__main__':
    unittest.main(verbosity=2)
