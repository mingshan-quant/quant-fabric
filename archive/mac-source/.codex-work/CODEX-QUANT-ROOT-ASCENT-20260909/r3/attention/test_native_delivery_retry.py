"""Exercise exact installed queue bodies with local SQLite and fake transport only."""
from __future__ import annotations

import ast
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from test_attention import extracted, load

HERE = Path(__file__).resolve().parent


class NativeQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        wal = types.ModuleType('hermes_state_wal')
        wal.apply_wal_with_fallback = lambda conn, **kw: conn.execute('PRAGMA journal_mode=DELETE')
        modules = patch.dict(sys.modules, {'hermes_state_wal': wal})
        modules.start()
        self.addCleanup(modules.stop)
        # Only package imports are replaced. Every queue function/SQL statement is unmodified.
        tree = ast.parse((HERE / 'reference/delivery_queue.py').read_text())
        replaced = {'agent.redact', 'cron.executions', 'hermes_cli.sqlite_util', 'hermes_constants', 'hermes_time'}
        tree.body = [node for node in tree.body if not (isinstance(node, ast.ImportFrom) and node.module in replaced)]
        self.q = dict(redact_sensitive_text=lambda value, **kw: value,
                      _owner_is_live=lambda *a: False, _process_start_time=lambda *a: 1,
                      add_column_if_missing=lambda *a: None, get_hermes_home=lambda: root,
                      _hermes_now=lambda: datetime.now(timezone.utc))
        exec(compile(tree, str(HERE / 'reference/delivery_queue.py'), 'exec'), self.q)
        self.q['DELIVERY_DB'] = root / 'deliveries.db'
        self.sent = []
        self.job = {'id': 'fixture-owner-job', 'deliver': 'qqbot:fixture-not-a-real-recipient'}
        self.content = 'CRITICAL fixture original payload generated_at=2026-09-10T01:00:00Z'

    def send_ok(self, job, content, failure):
        self.sent.append(content)
        return None

    def test_pending_survives_wait_timeout_and_later_drains_original_bytes(self):
        self.assertIsNone(self.q['enqueue_and_wait']('fixture-a', self.job, self.content, timeout=0))
        self.assertEqual(self.q['get_status']('fixture-a')['status'], 'pending')
        self.assertEqual(self.q['get_status']('fixture-a')['content'], self.content)
        self.q['drain'](self.send_ok)
        self.assertEqual(self.sent, [self.content])
        self.assertEqual(self.q['get_status']('fixture-a')['status'], 'delivered')

    def test_explicit_send_failure_is_terminal_payload_erased_no_retry(self):
        self.q['enqueue']('fixture-b', self.job, self.content)
        def fail(job, content, failure):
            self.sent.append(content)
            return 'fixture transport failure'
        self.q['drain'](fail)
        row = self.q['get_status']('fixture-b')
        self.assertEqual((row['status'], row['content'], row['job_json']), ('failed', '', '{}'))
        self.assertEqual(self.q['drain'](self.send_ok), 0)
        self.assertEqual(self.sent, [self.content])
        self.assertEqual(self.q['enqueue']('fixture-b', self.job, self.content)['status'], 'failed')

    def test_claimed_timeout_is_unknown_and_never_replayed(self):
        self.q['enqueue']('fixture-c', self.job, self.content)
        self.q['claim_next']()
        self.assertIn('unknown', self.q['_terminalize_wait_timeout']('fixture-c'))
        self.assertEqual(self.q['get_status']('fixture-c')['status'], 'unknown')
        self.assertEqual(self.q['drain'](self.send_ok), 0)

    def test_process_loss_after_claim_keeps_unknown_not_a_retry(self):
        self.q['enqueue']('fixture-d', self.job, self.content)
        self.q['claim_next']()
        self.q['_ACTIVE_DELIVERIES'].clear()
        self.assertEqual(self.q['recover_abandoned'](), 1)
        self.assertEqual(self.q['get_status']('fixture-d')['status'], 'unknown')
        self.assertEqual(self.q['drain'](self.send_ok), 0)

    def test_delivered_execution_id_cannot_be_requeued_even_after_prune(self):
        self.q['MAX_TERMINAL_DELIVERIES'] = 0
        self.q['enqueue']('fixture-e', self.job, self.content)
        self.q['drain'](self.send_ok)
        self.assertEqual(self.q['enqueue']('fixture-e', self.job, 'changed')['status'], 'delivered')
        self.assertEqual(self.q['drain'](self.send_ok), 0)
        self.assertEqual(self.sent, [self.content])

    def test_failed_queue_then_gate_quiet_clears_last_error_on_next_success(self):
        with patch.dict(os.environ, {'QF_ROOT': self.tmp.name}):
            gate = load(HERE / 'candidate/owner_attention_gate.py')
        self.assertTrue(gate.should_deliver('fixture-owner-job', self.content))
        self.q['enqueue']('fixture-f', self.job, self.content)
        self.q['drain'](lambda *a: 'fixture send failure')
        self.assertEqual(self.q['get_status']('fixture-f')['status'], 'failed')
        ns = {}
        extracted(HERE / 'reference/jobs.py', {'_record_run_outcome'}, ns)
        job = {}
        ns['_record_run_outcome'](job, True, None, 'fixture send failure', None, 'fixture first')
        self.assertEqual(job['last_status'], 'delivery_failed')
        self.assertFalse(gate.should_deliver('fixture-owner-job', self.content))
        ns['_record_run_outcome'](job, True, None, None, None, 'fixture second')
        self.assertEqual(job['last_status'], 'ok')
        self.assertIsNone(job['last_delivery_error'])
        self.assertEqual(self.q['drain'](self.send_ok), 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
