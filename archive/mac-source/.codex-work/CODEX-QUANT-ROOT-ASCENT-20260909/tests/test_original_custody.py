import copy
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE/'candidate'))
import original_export_custody as subject


class Custody(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        for directory in ('14_ledgers', '11_packages', '03_evidence/inbox'):
            (self.root/directory).mkdir(parents=True)
        self.old_runtime = dict(worker_version='1.1.23.104', source_hash='a'*64,
            package_hash='b'*64, manifest_identity_hash='c'*64, runtime_instance_id='original104')
        old_identity = {k: v for k, v in self.old_runtime.items() if k not in {'worker_version', 'runtime_instance_id'}}
        old_identity['version'] = '1.1.23.104'
        self.params = dict(require_trade_cashflows=True, cashflow_evidence_contract={'evidence_class':'development'},
            research_program_id='carry-cashflow-development-20260909-v6', require_cashflow_worker_identity=old_identity,
            research_input_artifact=dict(bundle_sha256='d'*64, manifest_sha256='e'*64),
            strategy_artifact_sha256='1'*64, strategy_contract_sha256='2'*64,
            execution_contract_sha256='3'*64, strategy_class='FrozenStrategy')
        self.old = dict(task_id=subject.ORIGINAL_TASK, status='failed', claim_id=subject.OLD_CLAIM, params=self.params)
        self.result = dict(self.old, _v8_commit_seq=2566, _v8_commit_sha256=subject.ORIGINAL_RESULT_SHA,
            summary='Object of type Decimal is not JSON serializable', result_id='result:original',
            producer_attestation=dict(attestation_status='VERIFIED', runtime_identity_match=True,
                authenticated_scope='node_bound', conflicts=[], lineage={'claim_id':subject.OLD_CLAIM},
                runtime_identity=self.old_runtime))
        db = self.root/'14_ledgers/v8_canonical_core.sqlite3'
        self.connection = sqlite3.connect(db)
        self.addCleanup(self.connection.close)
        self.connection.execute('CREATE TABLE outbox(ledger_path TEXT,payload_json TEXT,commit_seq INTEGER,ordinal INTEGER)')
        self.store('tasks', self.old, 2565)
        self.store('results', self.result, 2566)
        self.manifest = dict(worker_version='V1.1.23.105', source_hash='4'*64, package_hash='5'*64,
                             capabilities=[subject.CAPABILITY])
        (self.root/'11_packages/local-worker-client_windows_v1_manifest.json').write_text(json.dumps(self.manifest))
        self.identity = dict(version='1.1.23.105', source_hash='4'*64, package_hash='5'*64,
            manifest_identity_hash=subject.digest(self.manifest))
        custody = dict(task_id=subject.ORIGINAL_TASK,node_id='local-01',claim_id=subject.OLD_CLAIM,
            result_id='result:original',result_commit_sequence=2566,result_sha256=subject.ORIGINAL_RESULT_SHA,
            finished_at='2026-09-09T08:15:43.615061Z', worker_version='1.1.23.104',
            worker_source_sha256='a'*64, worker_package_sha256='b'*64,runtime_instance_id='original104')
        request = dict(schema_version='original_export_recovery_request_v1', operation='inventory',
            original_custody=custody, original_params=copy.deepcopy(self.params),
            original_params_sha256=subject.digest(self.params), strategy='FrozenStrategy',
            original_identity=dict(strategy_artifact_sha256='1'*64,strategy_contract_sha256='2'*64,
                execution_contract_sha256='3'*64,input_bundle_sha256='d'*64,input_manifest_sha256='e'*64))
        self.task = dict(task_id=subject.TASK_PREFIX+'inventory-001',task_type=subject.TYPE,target_node='local-01',
            require_worker_version='V1.1.23.105',required_capabilities=[subject.CAPABILITY],
            recovery_worker_identity=self.identity,params=request)

    def store(self, name, value, seq):
        self.connection.execute('INSERT INTO outbox VALUES(?,?,?,0)',
            (str(self.root/'14_ledgers'/f'{name}.jsonl'),json.dumps(value),seq))
        self.connection.commit()

    def test_inventory_replay_does_not_write_canonical(self):
        before = self.connection.execute('SELECT * FROM outbox').fetchall()
        for _ in range(3):
            subject.validate_recovery_task(self.task,self.root)
        self.assertEqual(before,self.connection.execute('SELECT * FROM outbox').fetchall())

    def test_diagnostic_successor_requires_its_exact_desired_release(self):
        self.manifest['worker_version'] = 'V1.1.23.106'
        self.manifest['source_hash'] = '6'*64
        self.manifest['package_hash'] = '7'*64
        (self.root/'11_packages/local-worker-client_windows_v1_manifest.json').write_text(json.dumps(self.manifest))
        with self.assertRaises(ValueError):
            subject.validate_recovery_task(self.task, self.root)
        self.task['require_worker_version'] = 'V1.1.23.106'
        self.task['recovery_worker_identity'] = dict(version='1.1.23.106',
            source_hash='6'*64, package_hash='7'*64, manifest_identity_hash=subject.digest(self.manifest))
        subject.validate_recovery_task(self.task, self.root)
        self.task['require_worker_version'] = 'V1.1.23.107'
        with self.assertRaises(ValueError):
            subject.validate_recovery_task(self.task, self.root)

    def test_physical_commit_column_overrides_missing_payload_but_rejects_conflict(self):
        self.store('tasks', dict(task_id='test', status='claimed'), 2701)
        self.assertEqual(subject.task_rows(self.root, 'test')[0][1]['_v8_commit_seq'], 2701)
        self.store('tasks', dict(task_id='late', _v8_commit_seq=2700), 2702)
        with self.assertRaisesRegex(ValueError, 'canonical_payload_sequence_conflict'):
            subject.task_rows(self.root, 'late')

    def test_optional_attestation_fields_cannot_contradict_index(self):
        _, index, history = self.make_evidence()
        for change in ({'node_id':'local-02'}, {'artifact_binding':{'bound':False}}):
            bad = copy.deepcopy(index)
            bad['producer_attestation'].update(change)
            with self.assertRaises(ValueError):
                subject.read_received(self.root, bad, history, subject.TYPE)
        index['producer_attestation']['lineage']['evidence_id'] = 'OTHER'
        with self.assertRaises(ValueError):
            subject.read_received(self.root, index, history, subject.TYPE)

    def test_closed_fields_original_claim_and_runtime(self):
        changes = [lambda t:t.update(task_id=subject.ORIGINAL_TASK),
            lambda t:t.update(claim_id=subject.OLD_CLAIM),lambda t:t.update(worker_generation='old104'),
            lambda t:t['params'].update(path='C:\\secret'),
            lambda t:t['params']['original_custody'].update(runtime_instance_id='current105'),
            lambda t:t['recovery_worker_identity'].update(source_hash='0'*64),
            lambda t:t.update(require_worker_version='V1.1.23.104')]
        for mutate in changes:
            task = copy.deepcopy(self.task)
            mutate(task)
            with self.assertRaises(ValueError):
                subject.validate_recovery_task(task,self.root)

    def test_producer_rehash_cannot_replace_canonical(self):
        self.task['params']['original_params']['strategy_class'] = 'Changed'
        self.task['params']['original_params_sha256'] = subject.digest(self.task['params']['original_params'])
        with self.assertRaisesRegex(ValueError,'canonical_binding'):
            subject.validate_recovery_task(self.task,self.root)

    def test_missing_auth_or_development_scope(self):
        for changes in ({'authenticated_scope':None},{'conflicts':['conflict']},{'runtime_identity_match':False}):
            result = copy.deepcopy(self.result)
            result['producer_attestation'].update(changes)
            self.connection.execute("DELETE FROM outbox WHERE ledger_path LIKE '%results.jsonl'")
            self.store('results',result,2566)
            with self.assertRaisesRegex(ValueError,'original_authentication'):
                subject.validate_recovery_task(self.task,self.root)

    def make_evidence(self):
        claim = dict(self.task,claim_id='new105',worker_generation='generation105',_v8_commit_seq=2700)
        history = [(str(self.root/'14_ledgers/tasks.jsonl'),claim)]
        body = {'task_id':self.task['task_id'],'node_id':'local-01','status_ok':True}
        raw = json.dumps(body).encode()
        (self.root/'03_evidence/inbox/inventory.json').write_bytes(raw)
        runtime = dict(self.identity,worker_version='1.1.23.105',runtime_instance_id='generation105')
        index = dict(evidence_type=subject.TYPE,stored_as='inventory.json',content_sha256=hashlib.sha256(raw).hexdigest(),
            task_id=self.task['task_id'],node_id='local-01',kernel_commit_seq=2701,
            producer_attestation=dict(attestation_status='VERIFIED',runtime_identity_match=True,authenticated_scope='node_bound',
                conflicts=[],lineage=dict(task_id=self.task['task_id'],claim_id='new105'),runtime_identity=runtime))
        return body,index,history

    def test_received_new_claim_and_bytes(self):
        body,index,history = self.make_evidence()
        self.assertEqual(body,subject.read_received(self.root,index,history,subject.TYPE)[0])
        for key,value in [('content_sha256','a'*64),('task_id',subject.ORIGINAL_TASK),('kernel_commit_seq',2699),
                          ('stored_as','../outside.json')]:
            bad = copy.deepcopy(index);bad[key]=value
            with self.assertRaises(ValueError):
                subject.read_received(self.root,bad,history,subject.TYPE)

    def test_recover_requires_authenticated_inventory(self):
        task = copy.deepcopy(self.task)
        task.update(task_id=subject.TASK_PREFIX+'recover-001')
        task['params'].update(operation='recover',export_basename='any.zip',export_sha256='a'*64,local_audit_pins={})
        with self.assertRaisesRegex(ValueError,'inventory_task_required'):
            subject.validate_recovery_task(task,self.root)

    def test_empty_claim_and_generation_cannot_match_by_absence(self):
        for value in (None, '', ' '):
            _,index,history = self.make_evidence()
            history[0][1]['claim_id'] = value
            index['producer_attestation']['lineage']['claim_id'] = value
            with self.assertRaisesRegex(ValueError,'nonempty_new_claim'):
                subject.read_received(self.root,index,history,subject.TYPE)
            _,index,history = self.make_evidence()
            history[0][1]['worker_generation'] = value
            index['producer_attestation']['runtime_identity']['runtime_instance_id'] = value
            with self.assertRaisesRegex(ValueError,'nonempty_new_generation'):
                subject.read_received(self.root,index,history,subject.TYPE)


if __name__ == '__main__':
    unittest.main()
