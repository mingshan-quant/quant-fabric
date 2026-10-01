"""Offline monitor tests against the existing canonical projection adapter."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(sys.argv.pop(1))
spec = importlib.util.spec_from_file_location('monitor_under_test', SOURCE)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
import safe_task_ingestion as ingestion


def row(status='pending_activation', legacy=False, version='1.1.23.111'):
    return {'task_id': 'fixture-update', 'task_type': 'worker_self_update',
            'target_node': 'local-01', 'status': status,
            'params': {('target_worker_version' if legacy else 'target_version'): version,
                       ('package_hash' if legacy else 'package_sha256'): 'a' * 64,
                       'source_hash': 'b' * 64, 'manifest_identity_hash': 'c' * 64}}


def reconcile(states):
    return m.supersede_obsolete_update_tasks(states, 'local-01', '1.1.23.111',
        'a' * 64, 'b' * 64, 'c' * 64, '2026-09-12T00:00:00+00:00')


class MonitorTests(unittest.TestCase):
    def test_shared_canonical_adapter(self):
        self.assertIs(m.append_jsonl, ingestion.append_jsonl)
        states = {'fixture-update': row(legacy=True, version='1.1.23.86')}
        with patch.object(ingestion, 'v8_submit_single_projection') as canonical:
            self.assertEqual(reconcile(states), ['fixture-update'])
        canonical.assert_called_once()
        args, kwargs = canonical.call_args
        self.assertEqual(args[0], Path(m.TASKS_14))
        self.assertEqual(args[1]['previous_status'], 'pending_activation')
        self.assertEqual(args[1]['status'], 'superseded')
        self.assertTrue(args[1]['append_only_correction'])
        self.assertEqual(kwargs['command_type'], 'safe_task_ingestion_ledger_append')

    def test_current_identity_all_statuses_and_aliases(self):
        for legacy in (True, False):
            for status in m.ACTIVE_TASK_STATUSES:
                with self.subTest(legacy=legacy, status=status), patch.object(m, 'append_jsonl') as write:
                    self.assertEqual(reconcile({'fixture-update': row(status, legacy)}), [])
                    write.assert_not_called()

    def test_terminal_and_other_node_untouched(self):
        states = {s: row(s, True, '1.1.23.86') for s in ('completed', 'failed', 'superseded')}
        other = row(version='1.1.23.86'); other['target_node'] = 'audit-only'
        states['other'] = other
        with patch.object(m, 'append_jsonl') as write:
            self.assertEqual(reconcile(states), [])
            write.assert_not_called()

    def test_restart_replay_uses_last_append_only_state(self):
        original = row(legacy=True, version='1.1.23.86')
        states = {'fixture-update': original.copy()}
        with tempfile.TemporaryDirectory() as temp:
            ledger = Path(temp) / 'fixture.jsonl'
            ledger.write_text(json.dumps(original) + '\n')
            def append(path, obj):
                with ledger.open('a') as f:
                    f.write(json.dumps(obj) + '\n')
            with patch.object(m, 'append_jsonl', append):
                self.assertEqual(reconcile(states), ['fixture-update'])
            restarted = m.load_latest_task_states(ledger)
            with patch.object(m, 'append_jsonl') as write:
                self.assertEqual(reconcile(restarted), [])
                write.assert_not_called()
            self.assertEqual(len(ledger.read_text().splitlines()), 2)
            self.assertEqual(json.loads(ledger.read_text().splitlines()[0]), original)

    def test_canonical_failure_visible_and_not_marked_success(self):
        states = {'fixture-update': row(version='1.1.23.86')}
        with patch.object(m, 'append_jsonl', side_effect=RuntimeError('fixture write refused')):
            with self.assertRaisesRegex(RuntimeError, 'write refused'):
                reconcile(states)
        self.assertEqual(states['fixture-update']['status'], 'pending_activation')

    def test_matching_worker_never_dispatches(self):
        import hashlib
        manifest = {'worker_version': '1.1.23.111', 'package_hash': 'a' * 64, 'source_hash': 'b' * 64}
        identity = hashlib.sha256(json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                                            separators=(',', ':')).encode()).hexdigest()
        node = {'workers': {'local-01': {'worker_version': '1.1.23.111',
                'package_hash': 'a' * 64, 'runtime_source_hash': 'b' * 64,
                'manifest_identity_hash': identity, 'current_task': ''}}}
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp); (p/'manifest').write_text(json.dumps(manifest)); (p/'nodes').write_text(json.dumps(node))
            with patch.object(m, 'MANIFEST', str(p/'manifest')), patch.object(m, 'NODE_STATE', str(p/'nodes')), \
                 patch.object(m, 'load_latest_task_states', return_value={}), \
                 patch.object(m, 'load_upgrade_interventions', return_value={}), \
                 patch.object(m, 'active_worker_nodes', return_value=['local-01']), \
                 patch.object(m, 'ingest_tasks') as admit, contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(m.main(), 0)
                self.assertEqual(output.getvalue().strip(), 'NO_DISPATCH local-01:match')
                admit.assert_not_called()


if __name__ == '__main__':
    unittest.main()
