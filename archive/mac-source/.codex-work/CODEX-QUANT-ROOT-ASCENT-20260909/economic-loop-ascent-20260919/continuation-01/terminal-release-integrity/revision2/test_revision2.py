"""Local builder tests: exact producer AST and real SQLite, never live ledgers."""
import ast
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

R = Path(__file__).resolve().parent
B = R.parent
API = Path('06_services/cloud-hub-api/main.py')
REPORT = Path('10_scripts/reporting_snapshot.py')
spec = importlib.util.spec_from_file_location('original_integrity_tests', B/'test_integrity.py')
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)


def functions(path):
    return {n.name: ast.dump(n) for n in ast.parse(path.read_text()).body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


class Producer(base.Integrity):
    def setUp(self):
        super().setUp()
        self.ns, self.rows = base.load(R/'candidate'/API, self.root)
        node = next(n for n in ast.parse((R/'candidate'/API).read_text()).body
                    if isinstance(n, ast.FunctionDef) and n.name == 'result_from_task_lifecycle')
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'exact_result_fallback', 'exec'), self.ns)

    def test_scope_ast_only_new_writer_and_recovery_producer(self):
        old, new = functions(R/'preimage'/API), functions(R/'candidate'/API)
        self.assertEqual({k for k in old.keys() | new.keys() if old.get(k) != new.get(k)},
                         {'write_recovery_evidence', 'publish_recovery_evidence_bytes',
                          'recover_stale_current_task_if_needed'})

    def release(self, status='failed', result_status='failed', *, old=False, include_result=True):
        ns, rows = (base.load(R/'preimage'/API, self.root/'old') if old else (self.ns, self.rows))
        task = {'task_id': 'synthetic-diagnostic', 'task_type': 'diagnostic', 'status': status,
                'timestamp': base.FIXED, 'completed_at': base.FIXED, 'completed_by': 'local-01',
                'claim_id': 'fixture-claim', 'result_summary': 'fixture explicit failure stage',
                'result_details_hash': 'a'*64}
        if include_result:
            task.update(result_status=result_status, result_id='result:fixture')
        stamp = datetime.fromisoformat(base.FIXED)
        ns.update(worker_state_info=lambda node: {}, latest_task_states=lambda: {task['task_id']: task},
                  task_completion_truth=lambda *a: {'release_current_task': True, 'truth_source': 'result',
                      'release_status': 'completed' if result_status == 'success' else status},
                  parse_iso=lambda s: datetime.fromisoformat(s) if s else None,
                  latest_result_time=lambda *a: stamp, latest_evidence_time=lambda *a: stamp,
                  task_latest_result=lambda *a: {'status': result_status}, task_has_evidence=lambda *a: True,
                  INSTALL_TASK_TYPES=set(), STALE_CURRENT_TASK_SECONDS=600,
                  TASKS_LEDGER=self.root/'tasks.jsonl', WORKER_STATE_LEDGER=self.root/'worker_state.jsonl')
        ns['recover_stale_current_task_if_needed']('local-01',
            {'raw_current_task': task['task_id'], 'heartbeat_ok': True})
        return task, next(row for p, row in rows if p == ns['TASKS_LEDGER'])

    def test_preimage_clobber_reproduces_missing_fallback(self):
        task, row = self.release(old=True)
        self.assertEqual(row['result_id'], task['result_id'])
        self.assertEqual(row['result_status'], 'current_task_released_result_evidence_truth')
        self.assertEqual(self.ns['result_from_task_lifecycle'](task['task_id'], row), {})

    def test_failed_partial_success_preserve_real_result_identity_and_fallback(self):
        for status, result_status in [('failed', 'failed'), ('partial', 'partial'), ('completed', 'success')]:
            with self.subTest(status=status):
                self.rows.clear()
                task, row = self.release(status, result_status)
                for key in ('result_id', 'result_status', 'result_summary', 'result_details_hash',
                            'completed_at', 'completed_by', 'claim_id'):
                    self.assertEqual(row[key], task[key])
                self.assertEqual(row['current_task_release_status'], 'current_task_released_result_evidence_truth')
                result = self.ns['result_from_task_lifecycle'](task['task_id'], row)
                self.assertEqual(result['status'], result_status)
                self.assertEqual(result['summary'], task['result_summary'])
                self.assertEqual(result['timestamp'], task['completed_at'])

    def test_terminal_lifecycle_state_decisions_remain_preimage_behavior(self):
        for status, result_status in [('failed', 'failed'), ('partial', 'partial'),
                                     ('pending_activation', 'success'),
                                     ('need_worker_upgrade', 'worker_version_mismatch')]:
            with self.subTest(status=status):
                self.rows.clear()
                task, row = self.release(status, result_status)
                _, prior = self.release(status, result_status, old=True)
                self.assertEqual(row['status'], prior['status'])
                self.assertEqual(row['result_status'], result_status)

    def test_no_result_identity_or_status_invented(self):
        task, row = self.release(include_result=False)
        self.assertNotIn('result_id', row)
        self.assertNotIn('result_status', row)

    def test_existing_release_short_circuits_without_second_event(self):
        self.assertIsNone(self.ns['recover_stale_current_task_if_needed']('local-01',
            {'raw_current_task': 'fixture', 'current_task_release_id': 'prior'}))
        self.assertEqual(self.rows, [])


def report_module(directory):
    path = R/directory/REPORT
    ns = {'__name__': '_isolated_report_reader', '__file__': str(path)}
    exec(compile(path.read_bytes(), str(path), 'exec'), ns)
    ns['read_development_bindings'] = lambda root: ({}, {'status': 'READ', 'test_fixture': True})
    ns['development_binding'] = lambda row, bindings: False
    return ns


class ReportReader(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=R, prefix='fixture-')
        self.root = Path(self.temp.name)
        self.path = self.root/'14_ledgers/v8_canonical_core.sqlite3'
        self.path.parent.mkdir()
        with sqlite3.connect(self.path) as conn:
            conn.executescript('CREATE TABLE commands(command_id TEXT, command_type TEXT);'
                'CREATE TABLE commits(commit_seq INTEGER, created_at TEXT, command_id TEXT);'
                'CREATE TABLE outbox(commit_seq INTEGER, ordinal INTEGER, ledger_path TEXT, payload_json TEXT);')
        self.module = report_module('candidate')

    def tearDown(self):
        self.temp.cleanup()

    def add(self, seq, task=None, *, result=None, kind='task_result_acceptance', duplicate_task=False):
        task = task or {'task_id': f'task-{seq}', 'task_type': 'deepseek_harness_attestation',
            'status': 'failed', 'result_status': 'failed', 'result_id': f'result:{seq}'}
        if result is None:
            result = {'task_id': task['task_id'], 'result_id': task['result_id'],
                      'status': 'success' if task['status'] == 'pending_activation' else task['result_status']}
        with sqlite3.connect(self.path) as conn:
            conn.execute('INSERT INTO commands VALUES(?,?)', (str(seq), kind))
            conn.execute('INSERT INTO commits VALUES(?,?,?)',
                         (seq, '2026-09-19T21:00:00+00:00', str(seq)))
            rows = [('tasks.jsonl', task)] + ([('tasks.jsonl', task)] if duplicate_task else [])
            if result is not False:
                rows.append(('results.jsonl', result))
            for ordinal, (ledger, row) in enumerate(rows):
                conn.execute('INSERT INTO outbox VALUES(?,?,?,?)',
                    (seq, ordinal, str(self.root/'14_ledgers'/ledger), json.dumps(row)))

    def pending(self, seq=1):
        return {'task_id': f'update-{seq}', 'task_type': 'worker_self_update',
                'status': 'pending_activation', 'result_status': 'success', 'result_id': f'result:{seq}'}

    def run_reader(self, directory=None):
        ns = report_module(directory) if directory else self.module
        before = self.path.read_bytes()
        out = ns['_read_execution_separations_once'](self.root,
            datetime(2026, 9, 18, 22, tzinfo=timezone.utc),
            datetime(2026, 9, 19, 22, tzinfo=timezone.utc),
            datetime(2026, 9, 19, 22, 1, tzinfo=timezone.utc))
        self.assertEqual(self.path.read_bytes(), before)
        return out

    def test_preimage_reproduces_pending_activation_whole_report_unknown(self):
        self.add(1, self.pending())
        out = self.run_reader('preimage')
        self.assertEqual(out['status'], 'UNKNOWN')
        self.assertIn('RESULT_TERMINAL_COMMIT_BINDING', out['reason'])

    def test_valid_receipt_kept_separate_never_counted_as_terminal_or_economic(self):
        self.add(1, self.pending()); self.add(2)
        out = self.run_reader()
        self.assertEqual(out['status'], 'READ')
        self.assertEqual(out['buckets'], {'research_run_non_economic': 1})
        self.assertEqual(out['nonterminal_receipt_count'], 1)
        self.assertEqual(out['nonterminal_receipts'][0]['lifecycle_status'], 'pending_activation')
        self.assertEqual(len(out['items']), 1)

    def test_later_release_is_not_read_as_result_acceptance(self):
        self.add(1)
        self.add(2, {'task_id': 'task-1', 'task_type': 'deepseek_harness_attestation',
            'status': 'failed', 'result_status': 'current_task_released_result_evidence_truth',
            'result_id': 'result:1'}, kind='single_projection')
        out = self.run_reader('preimage')
        self.assertEqual(out['status'], 'READ')
        self.assertEqual(out['buckets'], {'research_run_non_economic': 1})

    def test_missing_actual_result_fails_closed(self):
        self.add(1, self.pending(), result=False)
        self.assertIn('RESULT_NONTERMINAL_COMMIT_BINDING', self.run_reader()['reason'])

    def test_wrong_result_identity_fails_closed(self):
        self.add(1, self.pending(), result={'task_id': 'update-1', 'result_id': 'wrong', 'status': 'success'})
        self.assertEqual(self.run_reader()['status'], 'UNKNOWN')

    def test_wrong_result_task_fails_closed(self):
        self.add(1, self.pending(), result={'task_id': 'wrong', 'result_id': 'result:1', 'status': 'success'})
        self.assertEqual(self.run_reader()['status'], 'UNKNOWN')

    def test_failed_result_cannot_be_successful_activation_receipt(self):
        self.add(1, self.pending(), result={'task_id': 'update-1', 'result_id': 'result:1', 'status': 'failed'})
        self.assertEqual(self.run_reader()['status'], 'UNKNOWN')

    def test_unrelated_task_cannot_claim_pending_activation(self):
        row = self.pending(); row['task_type'] = 'freqtrade_min_backtest'; self.add(1, row)
        self.assertEqual(self.run_reader()['status'], 'UNKNOWN')

    def test_unknown_lifecycle_not_silently_ignored(self):
        row = self.pending(); row['status'] = 'invented'; self.add(1, row)
        self.assertEqual(self.run_reader()['status'], 'UNKNOWN')

    def test_duplicate_same_commit_task_not_silently_ignored(self):
        self.add(1, self.pending(), duplicate_task=True)
        self.assertEqual(self.run_reader()['status'], 'UNKNOWN')

    def test_need_worker_upgrade_remains_nonterminal(self):
        row = self.pending(); row.update(status='need_worker_upgrade', result_status='worker_version_mismatch')
        self.add(1, row, result={'task_id': row['task_id'], 'result_id': row['result_id'], 'status': 'success'})
        out = self.run_reader()
        self.assertEqual(out['status'], 'READ'); self.assertEqual(out['buckets'], {})
        self.assertEqual(out['nonterminal_receipt_count'], 1)

    def test_restart_read_is_deterministic_without_mutation(self):
        self.add(1, self.pending()); self.add(2)
        first, second = self.run_reader(), self.run_reader('candidate')
        for key in ('status', 'buckets', 'items', 'nonterminal_receipts', 'nonterminal_receipt_count'):
            self.assertEqual(first[key], second[key])

    def test_receipt_details_are_not_exposed(self):
        self.add(1, self.pending(), result={'task_id': 'update-1', 'result_id': 'result:1',
            'status': 'success', 'details': {'private': 'NEVER_PROJECT_THIS_FIXTURE'}})
        self.assertNotIn('NEVER_PROJECT_THIS_FIXTURE', json.dumps(self.run_reader()))

    def test_scope_only_execution_separation_reader_changed(self):
        old, new = functions(R/'preimage'/REPORT), functions(R/'candidate'/REPORT)
        self.assertEqual({k for k in old if old[k] != new[k]}, {'_read_execution_separations_once'})

    def test_rollback_preimage_keeps_healthy_behavior(self):
        self.add(1)
        before, after = self.run_reader('preimage'), self.run_reader('candidate')
        self.assertEqual(before['status'], 'READ')
        self.assertEqual(before['buckets'], after['buckets'])
        self.assertEqual(before['items'], after['items'])


if __name__ == '__main__':
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c)
                               for c in (Producer, ReportReader))
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    for rel in (API, REPORT):
        compile((R/'candidate'/rel).read_bytes(), str(rel), 'exec')
    record = {'builder_test_only': True, 'tests': result.testsRun, 'errors': len(result.errors),
              'failures': len(result.failures), 'stdout': output.getvalue(),
              'source_hashes': {str(rel): hashlib.sha256((R/'candidate'/rel).read_bytes()).hexdigest()
                                for rel in (API, REPORT)},
              'scope': 'exact AST/local filesystem/SQLite with synthetic non-economic records',
              'remote_writes': False, 'production_deployment': False, 'independent_acceptance': False}
    (R/'test-results.json').write_text(json.dumps(record, indent=2)+'\n')
    print(json.dumps({k: v for k, v in record.items() if k != 'stdout'}, indent=2))
    if not result.wasSuccessful():
        print(output.getvalue())
    raise SystemExit(not result.wasSuccessful())
