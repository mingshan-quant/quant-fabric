"""Read-only failure projection tests; every fixture stays under this bundle."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from test_attention import HERE, load


class DeliveryReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cron = self.root / '09_configs/hermes/cron'
        self.cron.mkdir(parents=True)
        self.gate = load(HERE / 'candidate/owner_attention_gate.py')
        self.job = '563b243b25f1'
        with closing(sqlite3.connect(self.cron / 'deliveries.db')) as conn, conn:
            conn.executescript('''
                CREATE TABLE deliveries(execution_id TEXT PRIMARY KEY, status TEXT,
                    created_at TEXT, finished_at TEXT, content TEXT, job_json TEXT);
                CREATE TABLE delivery_tombstones(execution_id TEXT PRIMARY KEY,
                    terminal_status TEXT, finished_at TEXT);
            ''')
        with closing(sqlite3.connect(self.cron / 'executions.db')) as conn, conn:
            conn.execute('CREATE TABLE executions(id TEXT PRIMARY KEY, job_id TEXT, started_at TEXT, finished_at TEXT)')

    def add(self, execution='e1', status='failed', job=None, content='', tombstone=False, attributed=True):
        if attributed:
            with closing(sqlite3.connect(self.cron / 'executions.db')) as conn, conn:
                conn.execute('INSERT OR REPLACE INTO executions VALUES(?,?,?,?)',
                    (execution, job or self.job, '2026-09-10T06:35:19.100000+08:00', '2026-09-10T06:36:00+08:00'))
        with closing(sqlite3.connect(self.cron / 'deliveries.db')) as conn, conn:
            if tombstone:
                conn.execute('INSERT INTO delivery_tombstones VALUES(?,?,?)', (execution, status, '2026-09-10T06:36:00+08:00'))
            else:
                conn.execute('INSERT INTO deliveries VALUES(?,?,?,?,?,?)',
                    (execution, status, '2026-09-10T06:35:20+08:00', '2026-09-10T06:36:00+08:00',
                     content, '{"config":"DO_NOT_EXPORT_CONFIG","target":"DO_NOT_EXPORT_RECIPIENT"}'))

    def read(self, **kwargs):
        return self.gate.read_owner_delivery_failures(self.root, **kwargs)

    def test_latest_quiet_ok_cannot_erase_failed_unknown_and_allowlist_is_fixed(self):
        self.add()
        self.add('e2', 'unknown')
        self.add('e3', 'delivered')
        self.add('e4', 'pending')
        self.add('disabled', 'failed', job='8b9e9eaeca3d')
        self.add('local', 'failed', job='d786d873fc34')
        (self.cron / 'jobs.json').write_text('{"jobs":[{"id":"563b243b25f1","last_status":"ok","last_delivery_error":null}]}')
        result = self.read()
        self.assertEqual(result['counts'], {'failed': 1, 'unknown': 1, 'unresolved_total': 2})
        self.assertEqual({r['execution_id'] for r in result['records']}, {'e1', 'e2'})
        self.assertFalse(result['confirmed_sent_receipt'])
        self.assertTrue(all(r['delivery_claim'] == 'NOT_CONFIRMED' for r in result['records']))

    def test_tombstones_remain_visible_without_double_count(self):
        self.add('old', 'failed', tombstone=True)
        self.add('both', 'unknown', tombstone=True)
        self.add('both', 'unknown')
        result = self.read()
        self.assertEqual(result['counts']['unresolved_total'], 2)
        old = next(r for r in result['records'] if r['execution_id'] == 'old')
        self.assertEqual(old['native_store'], 'delivery_tombstones')

    def test_raw_message_config_and_recipient_never_leave_projection(self):
        message = 'DO_NOT_EXPORT_MESSAGE secret-fixture-only'
        self.add(content=message)
        result = self.read()
        wire = json.dumps(result)
        self.assertNotIn('DO_NOT_EXPORT', wire)
        self.assertEqual(result['records'][0]['payload_sha256'], hashlib.sha256(message.encode()).hexdigest())

    def test_pruned_payload_unknown_document_hash_not_mislabeled(self):
        self.add()
        directory = self.cron / 'output' / self.job
        directory.mkdir(parents=True)
        document = directory / '2026-09-10_06-35-19.md'
        document.write_text('DO_NOT_EXPORT_DOCUMENT fixture raw cron output')
        result = self.read()
        row = result['records'][0]
        self.assertIsNone(row['payload_sha256'])
        self.assertEqual(row['payload_hash_status'], 'UNKNOWN_NATIVE_QUEUE_PRUNED')
        self.assertEqual(row['cron_output_refs'][0]['path'], str(document))
        self.assertEqual(row['cron_output_refs'][0]['sha256'], hashlib.sha256(document.read_bytes()).hexdigest())
        self.assertIn('NOT_EXPLICIT_ID', row['cron_output_refs'][0]['binding'])
        self.assertNotIn('DO_NOT_EXPORT_DOCUMENT', json.dumps(result))

    def test_missing_output_still_has_locator_directory_and_time_window(self):
        self.add()
        row = self.read()['records'][0]
        self.assertEqual(row['output_ref_status'], 'DIRECTORY_UNAVAILABLE')
        self.assertEqual(row['cron_output_directory'], str(self.cron / 'output' / self.job))
        self.assertIsNotNone(row['output_window']['start'])

    def test_record_cap_does_not_truncate_complete_counts(self):
        for n in range(5):
            self.add(str(n), 'failed')
        result = self.read(row_limit=2)
        self.assertEqual(len(result['records']), 2)
        self.assertTrue(result['records_truncated'])
        self.assertTrue(result['counts_complete'])
        self.assertEqual(result['counts']['failed'], 5)

    def test_missing_execution_attribution_is_unknown_not_false_zero(self):
        self.add('orphan', attributed=False)
        result = self.read()
        self.assertEqual(result['status'], 'PARTIAL')
        self.assertIsNone(result['counts'])
        self.assertEqual(result['unattributed_terminal_count'], 1)

    def test_missing_store_does_not_create_db_or_return_zero(self):
        (self.cron / 'deliveries.db').unlink()
        result = self.read()
        self.assertEqual(result['status'], 'UNKNOWN')
        self.assertIsNone(result['counts'])
        self.assertFalse((self.cron / 'deliveries.db').exists())

    def test_mode_ro_query_only_and_zero_persistent_database_changes(self):
        self.add(content='fixture')
        paths = [self.cron / 'deliveries.db', self.cron / 'executions.db']
        before = [p.read_bytes() for p in paths]
        statements, calls = [], []
        real_connect = sqlite3.connect
        def connect(*args, **kwargs):
            calls.append((args, kwargs))
            conn = real_connect(*args, **kwargs)
            conn.set_trace_callback(statements.append)
            return conn
        with patch.object(self.gate.sqlite3, 'connect', side_effect=connect):
            result = self.read()
        self.assertEqual(result['status'], 'OK')
        self.assertIn('?mode=ro', calls[0][0][0])
        self.assertTrue(calls[0][1]['uri'])
        self.assertIn('PRAGMA query_only=ON', statements)
        self.assertTrue(any('ATTACH' in s and '?mode=ro' in s for s in statements))
        self.assertEqual(before, [p.read_bytes() for p in paths])
        self.assertFalse(any(s.lstrip().upper().startswith(('UPDATE', 'INSERT', 'DELETE', 'CREATE')) for s in statements))

    def test_time_limit_returns_unknown_without_clearing_failure(self):
        self.add()
        with patch.object(self.gate.time, 'monotonic', side_effect=[0] + [100] * 200):
            result = self.read(timeout_seconds=0.01)
        self.assertEqual(result['status'], 'UNKNOWN')
        self.assertEqual(result['reason'], 'TIME_BUDGET_EXCEEDED')
        self.assertIsNone(result['counts'])
        self.assertEqual(self.read()['counts']['failed'], 1)

    def test_large_payload_and_ambiguous_documents_stay_labeled(self):
        self.add(content='x' * 65537)
        directory = self.cron / 'output' / self.job
        directory.mkdir(parents=True)
        for second in ('19', '20'):
            (directory / ('2026-09-10_06-35-' + second + '.md')).write_text('fixture')
        row = self.read()['records'][0]
        self.assertIsNone(row['payload_sha256'])
        self.assertEqual(row['payload_hash_status'], 'UNKNOWN_SIZE_LIMIT')
        self.assertEqual(row['output_ref_status'], 'PARTIAL_OR_AMBIGUOUS_CANDIDATES')

    def test_repeated_reader_is_stable_without_state_or_ack_writes(self):
        self.add('e1', 'unknown')
        first, second = self.read(), self.read()
        self.assertEqual(first['reader_fingerprint'], second['reader_fingerprint'])
        self.assertFalse(first['automatic_resend_allowed'])
        self.assertFalse((self.root / '14_ledgers').exists())

    def test_source_row_cap_is_explicit_lower_bound_not_exact_total(self):
        with closing(sqlite3.connect(self.cron / 'executions.db')) as conn, conn:
            conn.executemany('INSERT INTO executions VALUES(?,?,?,?)',
                ((str(n), self.job, None, None) for n in range(10001)))
        with closing(sqlite3.connect(self.cron / 'deliveries.db')) as conn, conn:
            conn.executemany('INSERT INTO deliveries VALUES(?,?,?,?,?,?)',
                ((str(n), 'failed', None, None, '', '{}') for n in range(10001)))
        result = self.read(row_limit=1, timeout_seconds=2)
        self.assertEqual(result['status'], 'PARTIAL')
        self.assertEqual(result['reason'], 'SOURCE_ROW_LIMIT')
        self.assertIsNone(result['counts'])
        self.assertEqual(result['counts_lower_bound']['failed'], 10000)
        self.assertEqual(len(result['records']), 1)

    def test_missing_attached_store_never_created(self):
        (self.cron / 'executions.db').unlink()
        result = self.read()
        self.assertEqual(result['status'], 'UNKNOWN')
        self.assertIsNone(result['counts'])
        self.assertFalse((self.cron / 'executions.db').exists())

    def test_output_scan_is_bounded_and_does_not_follow_file_symlinks(self):
        self.add()
        directory = self.cron / 'output' / self.job
        directory.mkdir(parents=True)
        outside = self.root / 'outside'
        outside.write_text('DO_NOT_READ_EXTERNAL_FIXTURE')
        (directory / '2026-09-10_06-35-19.md').symlink_to(outside)
        self.assertEqual(self.read()['records'][0]['cron_output_refs'], [])
        for n in range(257):
            (directory / (str(n) + '.ignored')).touch()
        row = self.read()['records'][0]
        self.assertEqual(row['output_ref_status'], 'SCAN_LIMIT')
        self.assertEqual(row['cron_output_refs'], [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
