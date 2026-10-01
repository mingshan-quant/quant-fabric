import ast
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
import reporting_snapshot as p
import operating_report as report

NOW = p.stamp('2026-09-12T22:00:00Z')


def row(**changes):
    value = dict(task_id='diagnostic', task_type='deepseek_harness_attestation',
        parent_mission=p.MISSION, authorization_scope='read_only_diagnostic_no_model_no_trade',
        status='completed', result_status='failed', result_id='result-1', claim_id='claim-1',
        completed_at=p.iso(NOW-timedelta(hours=2)), timestamp=p.iso(NOW-timedelta(hours=2)),
        committed_at=p.iso(NOW-timedelta(hours=2)), commit_seq=1, payload_sha256='a'*64,
        ledger='tasks.jsonl')
    value.update(changes)
    return value


class ScopeTests(unittest.TestCase):
    def test_wrong_mission_and_scope_fail_closed(self):
        for change in [dict(parent_mission='other'), dict(authorization_scope='execute'),
                       dict(parent_mission=None)]:
            self.assertIsNone(p.non_economic_kind(row(**change)))

    def test_legacy_requires_input_binding_not_name(self):
        tid = next(iter(p.LEGACY_DISCOVERY_INPUTS))
        value = row(task_id=tid, parent_mission=None, task_type='deepseek_harness_blind_hypothesis')
        self.assertIsNone(p.non_economic_kind(value))
        value['input_sha256'] = p.LEGACY_DISCOVERY_INPUTS[tid]
        self.assertEqual(p.non_economic_kind(value), 'discovery_task')

    def test_metadata_completed_never_means_acceptance(self):
        events, _, gaps = p.project_events([row()])
        self.assertFalse(gaps)
        self.assertEqual(events[0]['result_status'], 'failed')
        self.assertIsNone(events[0]['economic'])
        self.assertEqual(events[0]['independent_acceptance'], 'UNKNOWN')

    def test_replay_dedup_and_economic_separation(self):
        events, _, _ = p.project_events([row(), row()])
        self.assertEqual(len(events), 1)
        snap = dict(schema_version=p.SCHEMA, window=p.window_for(NOW), report_id=p.report_id(NOW),
            source_observed_at=p.iso(NOW), source_identity='a'*64, source_watermarks={},
            coverage_complete=True, events=events, current_state={}, identities={}, gaps=[])
        result = report.project_report(snap, as_of=NOW, generated_at=NOW)
        self.assertEqual(result['metrics']['economic_runs']['value'], 0)
        self.assertEqual(result['metrics']['readonly_attestations']['value'], 1)

    def test_future_or_missing_identity_not_counted(self):
        for changes in [dict(claim_id=None), dict(result_id=None), dict(completed_at=p.iso(NOW))]:
            events, _, gaps = p.project_events([row(**changes)])
            self.assertFalse(events)
            self.assertTrue(gaps)

    def test_sql_metadata_works_without_old_economic_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'14_ledgers').mkdir()
            c = sqlite3.connect(root/'14_ledgers/v8_canonical_core.sqlite3')
            c.executescript('CREATE TABLE commits(commit_seq INTEGER,commit_sha256 TEXT,created_at TEXT);'
                'CREATE TABLE kernel_meta(key TEXT,value TEXT);'
                'CREATE TABLE outbox(commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_sha256 TEXT,payload_json TEXT);')
            c.execute('INSERT INTO commits VALUES(1,?,?)', ('a'*64, p.iso(NOW-timedelta(days=2))))
            task = row()
            task['params'] = dict(parent_mission=task['parent_mission'], authorization_scope=task['authorization_scope'])
            task['details'] = {'protected_outcome': 'DO_NOT_READ'}
            c.execute('INSERT INTO outbox VALUES(1,0,?,?,?)',
                (str(root/'14_ledgers/tasks.jsonl'), 'b'*64, json.dumps(task)))
            c.commit()
            c.close()
            rows, source = p.read_canonical(root, NOW)
            self.assertEqual(source['status'], 'READ')
            self.assertEqual(len(rows), 1)
            self.assertNotIn('DO_NOT_READ', json.dumps(rows))
            self.assertNotIn('net', rows[0])
            self.assertEqual(len(p.project_events(rows)[0]), 1)


class FreshnessTests(unittest.TestCase):
    def test_history_label_preserves_json_compatibility(self):
        tree = ast.parse(Path(__file__).with_name('daily_control_plane.py').read_text())
        constants = [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)]
        self.assertIn('| 维度 | Score | Δ历史源 | 今日核心证据 | 当前阻断项 | 下一档提升条件 |', constants)
        self.assertFalse(any(isinstance(value, str) and '| Δ1d |' in value for value in constants))
        snapshot = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'canonical_snapshot')
        keys = [key.value for node in ast.walk(snapshot) if isinstance(node, ast.Dict)
                for key in node.keys if isinstance(key, ast.Constant)]
        self.assertIn('delta_1d', keys)

    def test_freshness_is_source_not_projection_time(self):
        tree = ast.parse(Path(__file__).with_name('daily_control_plane.py').read_text())
        fn = next(x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name == 'metrics_freshness')
        ns = dict(datetime=datetime, timezone=timezone)
        exec(compile(ast.Module(body=[fn], type_ignores=[]), '<isolated-function>', 'exec'), ns)
        for source, expected in [({}, 'UNKNOWN'), ({'date': '2026-09-12'}, 'UNKNOWN'),
                ({'timestamp': '2026-09-12T21:00:00'}, 'UNKNOWN'),
                ({'generated_at': '2026-09-10T22:00:00Z'}, 'STALE'),
                ({'timestamp': '2026-09-13T00:00:00Z'}, 'INVALID_FUTURE'),
                ({'generated_at': '2026-09-12T21:00:00Z'}, 'FRESH')]:
            with self.subTest(source=source):
                self.assertEqual(ns['metrics_freshness'](source, NOW)['status'], expected)


if __name__ == '__main__':
    unittest.main()
