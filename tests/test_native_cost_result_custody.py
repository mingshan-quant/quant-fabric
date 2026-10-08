"""Synthetic canonical SQLite + original-source recomputation; no external I/O."""
import argparse
import ast
from copy import deepcopy
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import zipfile
import io
from types import SimpleNamespace
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / 'runtime/hub'))
spec = importlib.util.spec_from_file_location('cost_author', REPO / 'tests/test_freqtrade_cost_consumer.py')
author = importlib.util.module_from_spec(spec)
spec.loader.exec_module(author)
m = author.m
import native_cost_result_custody as hub
import native_execution_result_custody as legacy
OPTIONS = None


class CustodyTests(author.CostTests):
    @classmethod
    def setUpClass(cls):
        author.OPTIONS = OPTIONS
        super().setUpClass()
        # Match the exact shared module bytes in the real151 package, not a stub.
        Path(m.__file__).write_bytes((REPO / 'runtime/worker/qf_freqtrade_cost_consumer.py').read_bytes())
        m.__file__ = str(Path(m.__file__).resolve())

    def setUp(self):
        super().setUp()
        import qf_freqtrade_runtime_binding as binding
        import qf_freqtrade_candidate_observation as observation
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        for name in ('11_packages', '14_ledgers', '03_evidence/inbox'):
            (self.root / name).mkdir(parents=True)
        manifest = json.loads(OPTIONS.manifest.read_bytes())
        self.runtime = {'version': manifest['worker_version'].lstrip('Vv'),
            'package_hash': manifest['package_hash'], 'source_hash': manifest['source_hash'],
            'manifest_identity_hash': m.sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                                                       separators=(',', ':')).encode())}
        for path in (OPTIONS.manifest, OPTIONS.custody_package):
            shutil.copyfile(path, self.root / '11_packages' / path.name)
        workspace = str(binding._workspace(observation.IDENTITY, self.context.task_id))
        self.context = replace(self.context, workspace=workspace,
            worker_source_sha256=self.runtime['source_hash'], package_sha256=self.runtime['package_hash'])
        self.program = {'program_id': 'SYNTHETIC-PROGRAM', 'trials': [{'trial_id': 'SYNTHETIC-TRIAL'}]}
        self.params.update(runtime_profile=binding.PROFILE, require_cashflow_worker_identity=self.runtime,
            research_program_id='SYNTHETIC-PROGRAM', research_program_trial_id='SYNTHETIC-TRIAL',
            research_program_sha256=m.sha(m.canonical(self.program)),
            research_only=True, candidate_stage='discovery', live_forbidden=True, dry_run_forbidden=True)
        self.request = m.canonical(self.params)
        # A real native ZIP may retain config and metadata JSON sidecars.
        with zipfile.ZipFile(io.BytesIO(self.snapshot['archive'])) as archive:
            native_parts = {name: archive.read(name) for name in archive.namelist()}
        native_parts['backtest-result_config.json'] = b'{}'
        self.snapshot = dict(self.snapshot, archive=author.zip_bytes(native_parts))
        self.obs.update(m.context_fields(self.context))
        self.observation = m.canonical(self.obs)
        self.authority = m.SourceAuthority(**vars(self.context), archive_basename=self.snapshot['basename'],
            archive_sha256=m.sha(self.snapshot['archive']), request_sha256=m.sha(self.request),
            summary_sha256=m.sha(m.canonical(self.summary)), observation_sha256=m.sha(self.observation))
        capsule = m.make_capsule_v2(self.snapshot, m.canonical(self.audit), self.observation,
            self.sources, self.request, m.canonical(self.summary), authority=self.authority)
        plan, process, _, _ = self.producer_fixture()
        process['cwd'] = workspace
        outcome = (plan['root'] / 'outcome.json').read_text()
        report = m.canonical({'schema': m.SETTLEMENT, 'authority': m.authority_fields(self.authority),
            'capsule': {'content_sha256': m.sha(capsule), 'size_bytes': len(capsule)},
            'parent_checks_passed': True, 'process': process, 'child_outcome_raw': outcome})
        self.task_id, self.result_id = self.context.task_id, 'result:SYNTHETIC'
        self.claim = {'task_id': self.task_id, 'task_type': 'freqtrade_min_backtest',
            'target_node': 'local-01', 'claim_id': self.context.claim_id,
            'worker_generation': self.context.worker_generation, 'status': 'claimed',
            'claimed_at': '2000-01-01T00:01:38+00:00', 'params': self.params,
            'lease_fencing_required': True, '_v8_commit_seq': 10}
        self.documents = {}
        self.rows = [('tasks.jsonl', self.claim)]
        for seq, typ, raw, name in ((11, hub.SOURCE_TYPE, capsule, 'sources.zip'),
                                   (12, hub.REPORT_TYPE, report, 'settlement.json')):
            self.documents[name] = raw
            (self.root / '03_evidence/inbox' / name).write_bytes(raw)
            row = {'task_id': self.task_id, 'node_id': 'local-01', 'event': 'evidence_upload',
                'evidence_type': typ, 'evidence_id': 'evidence:' + name,
                'stored_as': name, 'content_sha256': m.sha(raw), 'size_bytes': len(raw),
                'timestamp': '2000-01-01T00:01:43+00:00', '_v8_commit_seq': seq}
            row['producer_attestation'] = self.attestation(row)
            self.rows.append(('evidence_index.jsonl', row))
        details = {'task_id': self.task_id, 'financial_status': 'HELD', 'formal_acceptance': False,
                   'runtime_authorization': False, 'structured_backtest_result': self.summary,
                   'source_authority': {'UNTRUSTED_IGNORED': True}}
        self.result = {'task_id': self.task_id, 'node_id': 'local-01', 'event': 'task_result',
            'status': 'success', 'summary': 'SYNTHETIC_ONLY', 'result_id': self.result_id,
            'details': details, 'timestamp': '2000-01-01T00:01:44+00:00', '_v8_commit_seq': 13}
        self.resign_result()
        self.rows.append(('results.jsonl', self.result))
        self.rows.append(('tasks.jsonl', dict(self.claim, status='completed', result_id=self.result_id,
            result_fence_status='lease_fence_match', _v8_commit_seq=13)))
        self.db = self.root / '14_ledgers/v8_canonical_core.sqlite3'
        with sqlite3.connect(self.db) as db:
            db.execute('CREATE TABLE outbox (ledger_path TEXT,payload_json TEXT,commit_seq INTEGER,ordinal INTEGER)')
        self.write_rows()

    def attestation(self, row):
        lineage = {'task_id': self.task_id, 'claim_id': self.context.claim_id}
        if row['event'] == 'evidence_upload':
            lineage['evidence_id'] = row['evidence_id']
            binding = {'bound': True, 'hub_computed': True, 'artifact_id': row['stored_as'],
                       'artifact_sha256': row['content_sha256']}
        else:
            lineage['result_id'] = row['result_id']
            envelope = {k: row.get(k) for k in ('node_id', 'task_id', 'status', 'summary', 'details')}
            envelope.update(claim_id=self.context.claim_id, worker_generation=self.context.worker_generation)
            binding = {'bound': True, 'hub_computed': True, 'artifact_id': 'result-envelope:' + row['result_id'],
                       'artifact_sha256': m.sha(json.dumps(envelope, ensure_ascii=False, sort_keys=True,
                                                         separators=(',', ':')).encode())}
        return {'attestation_status': 'VERIFIED', 'runtime_identity_match': True,
            'authenticated_scope': 'node_bound', 'conflicts': [], 'node_id': 'local-01',
            'lineage': lineage, 'artifact_binding': binding,
            'runtime_identity': {'runtime_instance_id': self.context.worker_generation,
                'worker_version': self.runtime['version'], **{k: self.runtime[k] for k in
                    ('package_hash', 'source_hash', 'manifest_identity_hash')}}}

    def resign_result(self):
        self.result['details_hash'] = m.sha(json.dumps(self.result['details'], ensure_ascii=False, sort_keys=True).encode())
        self.result['producer_attestation'] = self.attestation(self.result)

    def write_rows(self):
        with sqlite3.connect(self.db) as db:
            db.execute('DELETE FROM outbox')
            for index, (ledger, row) in enumerate(self.rows):
                db.execute('INSERT INTO outbox VALUES (?,?,?,?)', (str(self.root / '14_ledgers' / ledger),
                    json.dumps(row), row['_v8_commit_seq'], index))

    def consume(self):
        return hub.recompute_result(self.root, self.task_id, self.result_id)

    def test_hub_exact_shared_recompute_and_recovery_identity(self):
        before = self.db.read_bytes()
        value = self.consume()
        self.assertTrue(value['hub_recomputed'])
        self.assertEqual(value['report']['cashflow'], self.summary['trade_cashflow_evidence'])
        self.assertEqual(value['source_authority'], m.authority_fields(self.authority))
        self.assertFalse(value['formal_acceptance'])
        self.assertFalse(value['economic_promotion'])
        self.assertEqual(value, self.consume())
        self.assertEqual(self.db.read_bytes(), before)
        # A later active generation is not substituted into historical recovery.
        self.rows.append(('tasks.jsonl', dict(self.claim, status='claimed', claim_id='LATER',
            worker_generation='LATER-GEN', _v8_commit_seq=20)))
        self.write_rows()
        self.assertEqual(value, self.consume())

    def test_hub_authentication_mutations(self):
        original = deepcopy(self.rows)
        mutations = [('attestation_status', 'UNVERIFIED'), ('authenticated_scope', 'bootstrap'),
                     ('runtime_identity_match', False), ('conflicts', ['mismatch'])]
        for index in (1, 2, 3):
            for key, value in mutations:
                with self.subTest(row=index, key=key):
                    self.rows = deepcopy(original)
                    self.rows[index][1]['producer_attestation'][key] = value
                    self.write_rows()
                    with self.assertRaises(ValueError):
                        self.consume()
            for key in ('runtime_instance_id', 'source_hash', 'package_hash', 'manifest_identity_hash'):
                with self.subTest(row=index, runtime_key=key):
                    self.rows = deepcopy(original)
                    self.rows[index][1]['producer_attestation']['runtime_identity'][key] = 'OTHER'
                    self.write_rows()
                    with self.assertRaises(ValueError):
                        self.consume()

    def assert_result_node_rejected(self, location, value):
        original = deepcopy(self.rows)
        for status in ('success', 'partial'):
            with self.subTest(location=location, node=value, status=status):
                self.rows = deepcopy(original)
                self.result = self.rows[3][1]
                self.result['status'] = status
                self.rows[4][1]['status'] = 'completed' if status == 'success' else 'partial'
                self.resign_result()
                att = self.result['producer_attestation']
                att['lineage']['node_id'] = self.claim['target_node']
                self.write_rows()
                self.assertTrue(self.consume()['hub_recomputed'])
                valid = deepcopy(self.rows)
                target = att if location == 'attestation' else att['lineage']
                target['node_id'] = value
                self.assertEqual(self.result['node_id'], self.claim['target_node'])
                self.assertEqual(self.result['details_hash'], valid[3][1]['details_hash'])
                self.assertEqual(att['artifact_binding'], valid[3][1]['producer_attestation']['artifact_binding'])
                unchanged = deepcopy(self.rows)
                restored = unchanged[3][1]['producer_attestation']
                if location == 'lineage':
                    restored = restored['lineage']
                restored['node_id'] = self.claim['target_node']
                self.assertEqual(unchanged, valid)
                self.write_rows()
                before = self.db.read_bytes()
                with self.assertRaisesRegex(ValueError, 'versioned_result_node'):
                    self.consume()
                self.assertEqual(self.db.read_bytes(), before)

    def test_hub_result_attestation_node_contradiction_rejected(self):
        self.assert_result_node_rejected('attestation', 'OTHER_NODE')

    def test_hub_result_lineage_node_contradiction_rejected(self):
        self.assert_result_node_rejected('lineage', 'OTHER_NODE')

    def test_hub_result_present_invalid_nodes_rejected(self):
        for location in ('attestation', 'lineage'):
            for value in (None, '', False):
                self.assert_result_node_rejected(location, value)

    def test_hub_result_optional_nodes_without_upload_receipt_fields(self):
        original = deepcopy(self.rows)
        for status in ('success', 'partial'):
            for att_present in (False, True):
                for lineage_present in (False, True):
                    with self.subTest(status=status, attestation=att_present, lineage=lineage_present):
                        self.rows = deepcopy(original)
                        self.result = self.rows[3][1]
                        self.result['status'] = status
                        self.rows[4][1]['status'] = 'completed' if status == 'success' else 'partial'
                        self.resign_result()
                        att = self.result['producer_attestation']
                        if not att_present:
                            del att['node_id']
                        if lineage_present:
                            att['lineage']['node_id'] = self.claim['target_node']
                        for key in ('stored_as', 'evidence_id', 'content_sha256', 'size_bytes'):
                            self.assertNotIn(key, self.result)
                        self.assertNotIn('evidence_id', att['lineage'])
                        self.assertEqual(att['artifact_binding']['artifact_id'], 'result-envelope:' + self.result_id)
                        self.write_rows()
                        before = self.db.read_bytes()
                        value = self.consume()
                        self.assertTrue(value['hub_recomputed'])
                        self.assertEqual(value['source_authority'], m.authority_fields(self.authority))
                        self.assertEqual(value['financial_status'], 'HELD')
                        self.assertFalse(value['formal_acceptance'])
                        self.assertFalse(value['runtime_authorization'])
                        self.assertEqual(self.db.read_bytes(), before)

    def test_hub_missing_conflicting_receipts_order_and_paths(self):
        original = deepcopy(self.rows)
        for case in ('missing_zip', 'missing_report', 'duplicate', 'order', 'size', 'path', 'fence', 'claim'):
            with self.subTest(case=case):
                self.rows = deepcopy(original)
                if case == 'missing_zip': self.rows.pop(1)
                elif case == 'missing_report': self.rows.pop(2)
                elif case == 'duplicate': self.rows.append(deepcopy(self.rows[1]))
                elif case == 'order': self.rows[1][1]['_v8_commit_seq'] = 12
                elif case == 'size': self.rows[1][1]['size_bytes'] = True
                elif case == 'path': self.rows[1][1]['stored_as'] = '../sources.zip'
                elif case == 'fence': self.rows[4][1]['result_fence_status'] = 'task_not_active'
                elif case == 'claim': self.rows[0][1]['worker_generation'] = 'OTHER'
                self.write_rows()
                with self.assertRaises(ValueError): self.consume()

    def test_hub_canonical_summary_not_capsule_selfauthority(self):
        self.result['details']['structured_backtest_result'] = dict(self.summary, profit_total_abs=999)
        self.resign_result()
        self.write_rows()
        with self.assertRaisesRegex(ValueError, 'request_summary_originals'):
            self.consume()

    def test_hub_original_bytes_and_package_missing_fail(self):
        path = self.root / '03_evidence/inbox/settlement.json'
        path.write_bytes(b'{}')
        with self.assertRaises(ValueError): self.consume()
        path.write_bytes(self.documents['settlement.json'])
        path.unlink()
        path.symlink_to(self.root / '03_evidence/inbox/sources.zip')
        with self.assertRaises(ValueError): self.consume()
        path.unlink()
        path.write_bytes(self.documents['settlement.json'])
        (self.root / '11_packages' / OPTIONS.manifest.name).unlink()
        with self.assertRaises(OSError): self.consume()

    def test_hub_time_and_canonical_task_mutation(self):
        original = deepcopy(self.rows)
        for case in ('claim_time', 'source_time', 'report_time', 'task_mutation', 'summary_hash', 'envelope'):
            with self.subTest(case=case):
                self.rows = deepcopy(original)
                if case == 'claim_time': self.rows[0][1]['claimed_at'] = '2000-01-02T00:00:00+00:00'
                elif case == 'source_time': self.rows[1][1]['timestamp'] = '1999-01-01T00:00:00+00:00'
                elif case == 'report_time': self.rows[2][1]['timestamp'] = '1999-01-01T00:00:00+00:00'
                elif case == 'task_mutation': self.rows[4][1]['params'] = dict(self.params, stake_amount=999)
                elif case == 'summary_hash': self.rows[3][1]['details_hash'] = '0' * 64
                elif case == 'envelope': self.rows[3][1]['producer_attestation']['artifact_binding']['artifact_sha256'] = '0' * 64
                self.write_rows()
                with self.assertRaises(ValueError): self.consume()

    def test_hub_bound_history_and_noncanonical_selectors(self):
        with self.assertRaisesRegex(ValueError, 'deadline'):
            hub.recompute_result(self.root, self.task_id, self.result_id, deadline_monotonic=0)
        with self.assertRaises(ValueError): hub.recompute_result(self.root, '../task', self.result_id)
        with self.assertRaises(ValueError): hub.recompute_result(self.root, self.task_id, 'result:OTHER')
        for index in range(260):
            self.rows.append(('tasks.jsonl', dict(self.claim, status='running', _v8_commit_seq=20 + index)))
        self.write_rows()
        with self.assertRaisesRegex(ValueError, 'history_bound'): self.consume()

    def test_hub_partial_result_does_not_need_current_manifest_or_forged_ACK(self):
        # Both canonical receipts precede the original partial result. Its local
        # queued/duplicate ACK claims have no authority over actual stored bytes.
        self.result['status'] = 'partial'
        self.result['details'].update(status_ok=False, capsule_upload={'status': 'queued'},
                                     report_upload={'file_id': 'duplicate_local'})
        self.rows[4][1]['status'] = 'partial'
        self.resign_result()
        self.write_rows()
        (self.root / '11_packages/local-worker-client_windows_v1_manifest.json').write_bytes(b'{"CURRENT":"OTHER"}')
        self.assertTrue(self.consume()['hub_recomputed'])

    def test_hub_process_failure_and_unknown_tree_stay_held(self):
        original = self.documents['settlement.json']
        row = self.rows[2][1]
        for key, value in (('provider_returned', False), ('returncode', 1), ('tree_exit_confirmed', None)):
            report = m.decode(original)
            report['process'][key] = value
            raw = m.canonical(report)
            (self.root / '03_evidence/inbox/settlement.json').write_bytes(raw)
            row.update(content_sha256=m.sha(raw), size_bytes=len(raw))
            row['producer_attestation'] = self.attestation(row)
            self.write_rows()
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'shared_settlement'):
                self.consume()

    def test_hub_program_results_actual_canonical_ingress(self):
        outcomes, refs = hub.program_results({'program_id': 'SYNTHETIC-PROGRAM'}, [self.claim], self.root)
        self.assertEqual(outcomes, {'SYNTHETIC-TRIAL': self.summary['trade_cashflow_evidence']})
        self.assertTrue(refs['SYNTHETIC-TRIAL']['hub_recomputed'])
        # Execute the complete actual controller observation function. Its input
        # reader is doubled; the new ingress reads the real synthetic SQLite.
        tree = ast.parse((REPO / 'runtime/hub/research_program_controller.py').read_bytes())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_program_runtime')
        env = {'ROOT': self.root, 'canonical_program_rows': lambda *a, **k: ([self.claim], []),
               'compatibility_parent': lambda *a: None, 'digest': lambda value: m.sha(m.canonical(value))}
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'actual-controller', 'exec'), env)
        selection, observed = env['_program_runtime'](self.program, self.root, evidence_only=True)
        self.assertIsNone(selection)
        self.assertEqual(observed, refs)
        params = deepcopy(self.params)
        params['stake_amount'] = 999
        with self.assertRaises(ValueError):
            hub.program_results({'program_id': 'SYNTHETIC-PROGRAM'}, [dict(self.claim, params=params)], self.root)

    def test_hub_v1_custody_and_artifact_functions_preserved(self):
        old = (OPTIONS.fixtures.parent.parent / 'cost-hub-custody-r1/preimages/native_execution_result_custody.py').read_bytes()
        new = (REPO / 'runtime/hub/native_execution_result_custody.py').read_bytes()
        old_tree, new_tree = ast.parse(old), ast.parse(new)
        old_fn = next(n for n in old_tree.body if isinstance(n, ast.FunctionDef) and n.name == 'recompute_received')
        new_fn = next(n for n in new_tree.body if isinstance(n, ast.FunctionDef) and n.name == 'recompute_received')
        self.assertEqual(ast.dump(ast.Module(body=old_fn.body, type_ignores=[])),
                         ast.dump(ast.Module(body=new_fn.body[2:], type_ignores=[])))
        with self.assertRaisesRegex(ValueError, 'not_requested'):
            legacy.recompute_received({}, {}, [], {}, {}, self.root)
        value = legacy.recompute_received({}, {'task_id': self.task_id, 'result_id': self.result_id},
                                         [], self.params, {'worker_generation': 'FORGED'}, self.root)
        self.assertEqual(value['source_authority']['worker_generation'], self.context.worker_generation)
        self.assertEqual((REPO / 'runtime/hub/qf_native_execution_artifact.py').read_bytes(),
                         (REPO / 'runtime/worker/qf_native_execution_artifact.py').read_bytes())


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--fixtures', type=Path, required=True)
    parser.add_argument('--worker-package', type=Path, required=True)
    parser.add_argument('--preimages', type=Path, required=True)
    parser.add_argument('--custody-package', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    OPTIONS = parser.parse_args()
    suite = unittest.TestSuite(CustodyTests(name) for name in CustodyTests.__dict__ if name.startswith('test_hub_'))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
