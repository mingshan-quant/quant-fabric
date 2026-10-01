#!/usr/bin/env python3
"""Pinned native protocol tests; all execution/auth/ledger calls are inert doubles."""
import ast
import builtins
import contextlib
import copy
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from types import SimpleNamespace
from typing import Optional
import unittest
from unittest.mock import Mock

from diagnose_notification import HERE, NATIVE_PINS, SOURCE_PIN, diagnose, verify_sources


def native_functions(filename, names, env):
    raw = (HERE / filename).read_bytes()
    if hashlib.sha256(raw).hexdigest() != NATIVE_PINS[filename]:
        raise ValueError('NATIVE_SOURCE_REBASE_REQUIRED')
    nodes = [n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef) and n.name in names]
    if {n.name for n in nodes} != set(names):
        raise ValueError('NATIVE_FUNCTION_MISSING')
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(HERE / filename), 'exec'), env)
    return env


class NativeProtocolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='.test-', dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.actions = []
        self.ack = self.root / 'cron/external-workers/fixture.ready'
        self.job = {'id': 'fixture-job', 'execution_id': 'fixture'}
        self.proc = SimpleNamespace(poll=lambda: 1)
        self.popen = Mock(side_effect=lambda *a, **kw: self.proc)
        self.wait = Mock(return_value=True)
        self.adopt = Mock(return_value={'status': 'claimed'})
        self.modules = {
            'agent.secret_scope': SimpleNamespace(
                is_multiplex_active=lambda: False,
                build_profile_secret_scope=lambda home: 'INERT_TEST_SCOPE',
                reset_secret_scope=Mock(), set_multiplex_active=Mock(),
                set_secret_scope=lambda value: 'INERT_TEST_TOKEN'),
            'tools.environments.local': SimpleNamespace(build_subprocess_env=lambda **kw: {}),
            'tools.process_registry': SimpleNamespace(restart_safe_gateway_child_argv=lambda command, **kw: ['INERT_SCOPE'] + command),
            'cron.executions': SimpleNamespace(adopt_claimed_execution=self.adopt),
            'hermes_cli.env_loader': SimpleNamespace(hydrate_profile_secret_sources=Mock()),
            'hermes_constants': SimpleNamespace(reset_hermes_home_override=Mock(), set_hermes_home_override=lambda home: 'INERT_HOME'),
        }
        safe_builtins = dict(vars(builtins))
        safe_builtins['__import__'] = self.fake_import
        self.fake_os = SimpleNamespace(
            open=os.open, fdopen=os.fdopen, fsync=os.fsync, getpid=os.getpid,
            O_WRONLY=os.O_WRONLY, O_CREAT=os.O_CREAT, O_EXCL=os.O_EXCL, environ={})
        self.env = {
            '__builtins__': safe_builtins, '__file__': str(HERE / 'scheduler.py'),
            'Path': Path, 'Optional': Optional, 'json': json, 'os': self.fake_os,
            'sys': SimpleNamespace(executable='INERT_NATIVE_PYTHON'),
            'subprocess': SimpleNamespace(Popen=self.popen, DEVNULL=subprocess.DEVNULL),
            'time': SimpleNamespace(monotonic=lambda: 0, sleep=lambda value: None),
            'logger': Mock(), '_get_hermes_home': lambda: self.root,
            '_ensure_cron_dir': lambda path: path.mkdir(parents=True, exist_ok=True),
            'mark_execution_handoff_pending': Mock(return_value={}),
            '_running_lock': threading.Lock(), '_restart_safe_waiter_job_ids': set(),
            'windows_hide_flags': lambda: 0,
            '_wait_for_external_cron_worker': self.wait,
            'use_cron_store': lambda home: contextlib.nullcontext(),
            'run_one_job': self.inert_job,
        }
        native_functions('scheduler.py', {'_launch_external_cron_worker', '_run_external_worker_payload'}, self.env)

    def fake_import(self, name, *args, **kwargs):
        if name not in self.modules:
            raise AssertionError('UNEXPECTED_IMPORT:' + name)
        return self.modules[name]

    def inert_job(self, job, **kwargs):
        self.assertTrue(self.ack.is_file(), 'worker must ACK ownership before job execution')
        self.actions.append('NOTIFICATION_BODY_INERT_DOUBLE')
        return True

    def payload(self):
        self.ack.parent.mkdir(parents=True, exist_ok=True)
        path = self.ack.with_suffix('.json')
        path.write_text(json.dumps({'job': self.job, 'profile_home': str(self.root), 'multiplex_active': False}))
        return path

    def test_observed_exit1_reproduces_before_body_and_no_fallback(self):
        with self.assertRaisesRegex(RuntimeError, 'before ownership acknowledgement \\(exit 1\\)'):
            self.env['_launch_external_cron_worker'](self.job)
        self.assertEqual(self.actions, [])
        self.assertEqual(self.popen.call_count, 1)
        self.wait.assert_not_called()
        self.assertFalse(self.ack.with_suffix('.json').exists())

    def test_native_child_stdio_is_discarded_not_in_notification_receipt(self):
        with self.assertRaises(RuntimeError):
            self.env['_launch_external_cron_worker'](self.job)
        kw = self.popen.call_args.kwargs
        self.assertEqual(kw['stdout'], subprocess.DEVNULL)
        self.assertEqual(kw['stderr'], subprocess.DEVNULL)

    def test_valid_handoff_waits_for_owned_worker_without_duplicate(self):
        def spawn(*args, **kwargs):
            self.ack.write_text(json.dumps({'execution_id': 'fixture', 'pid': 123}))
            return self.proc
        self.popen.side_effect = spawn
        self.assertTrue(self.env['_launch_external_cron_worker'](self.job))
        self.assertEqual(self.popen.call_count, 1)
        self.wait.assert_called_once()
        self.assertEqual(self.actions, [])

    def test_mismatched_ack_stays_ownership_uncertain_without_fallback(self):
        def spawn(*args, **kwargs):
            self.ack.write_text(json.dumps({'execution_id': 'WRONG'}))
            return self.proc
        self.popen.side_effect = spawn
        self.assertTrue(self.env['_launch_external_cron_worker'](self.job))
        self.wait.assert_called_once()
        self.assertEqual(self.actions, [])

    def test_unreadable_ack_waits_without_second_spawn(self):
        def spawn(*args, **kwargs):
            self.ack.write_text('NOT_JSON')
            return self.proc
        self.popen.side_effect = spawn
        self.assertTrue(self.env['_launch_external_cron_worker'](self.job))
        self.wait.assert_called_once()
        self.assertEqual(self.popen.call_count, 1)

    def test_ack_timeout_retains_owned_claim_and_waits(self):
        times = iter((0, 6))
        self.env['time'].monotonic = lambda: next(times)
        self.assertTrue(self.env['_launch_external_cron_worker'](self.job))
        self.wait.assert_called_once()
        self.assertTrue(self.ack.with_suffix('.json').exists())
        self.assertEqual(self.actions, [])

    def test_changed_claim_prevents_spawn(self):
        self.env['mark_execution_handoff_pending'].return_value = None
        with self.assertRaisesRegex(RuntimeError, 'claim changed'):
            self.env['_launch_external_cron_worker'](self.job)
        self.popen.assert_not_called()

    def test_worker_rejects_failed_ownership_before_notification(self):
        path = self.payload()
        self.adopt.return_value = None
        self.assertFalse(self.env['_run_external_worker_payload'](path, self.ack))
        self.assertFalse(self.ack.exists())
        self.assertFalse(path.exists())
        self.assertEqual(self.actions, [])

    def test_worker_acknowledges_before_inert_job(self):
        self.assertTrue(self.env['_run_external_worker_payload'](self.payload(), self.ack))
        self.assertEqual(self.actions, ['NOTIFICATION_BODY_INERT_DOUBLE'])
        self.assertEqual(self.fake_os.environ, {})

    def test_failed_ack_creation_prevents_job(self):
        path = self.payload()
        self.ack.write_text('EXISTING_ACK')
        self.assertFalse(self.env['_run_external_worker_payload'](path, self.ack))
        self.assertEqual(self.actions, [])

    def test_malformed_payload_fails_before_auth_or_notification(self):
        path = self.payload()
        path.write_text('{}')
        self.assertFalse(self.env['_run_external_worker_payload'](path, self.ack))
        self.modules['hermes_cli.env_loader'].hydrate_profile_secret_sources.assert_not_called()
        self.assertEqual(self.actions, [])


class EntrypointAndEvidenceTests(unittest.TestCase):
    def setUp(self):
        verify_sources()
        self.failure = json.loads((HERE / 'failure_snapshot.json').read_text())
        self.context = json.loads((HERE / 'context_snapshot.json').read_text())
        spec = importlib.util.spec_from_file_location('inert_native_argparse', HERE / '_parser.py')
        self.parser_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.parser_module)
        self.parser = self.parser_module.build_top_level_parser()[0]

    def test_native_readonly_parser_supports_bounded_receiver_argv(self):
        args = self.parser.parse_args(['chat', '--query-file', '/INERT/request.md', '--oneshot', '--quiet', '--max-turns', '8', '--run-budget', '240'])
        self.assertEqual(args.query_file, '/INERT/request.md')
        self.assertTrue(args.oneshot_exit)
        self.assertTrue(args.quiet)
        self.assertEqual(args.max_turns, 8)
        self.assertEqual(args.run_budget, 240)
        self.assertIsNone(args.resume)
        self.assertFalse(args.yolo)

    def test_chat_does_not_offer_transport_json_as_acceptance_api(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.parser.parse_args(['chat', '--query-file', '/INERT/request.md', '--json'])

    def test_query_and_query_file_are_mutually_exclusive(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.parser.parse_args(['chat', '-q', 'INERT', '--query-file', '/INERT/request.md'])

    def test_real_evidence_reports_preack_failure_and_natural_recovery(self):
        result = diagnose(self.failure, self.context)
        self.assertEqual(len(result['matching_failures']), 5)
        self.assertTrue(result['natural_recovery_observed'])
        self.assertFalse(result['notification_body_failure_evidenced'])
        self.assertFalse(result['recovery_causally_attributed_to_our_repair'])

    def test_changed_notification_source_fails_closed(self):
        self.failure['notification_source']['sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'REBASE_REQUIRED'):
            diagnose(self.failure, self.context)

    def test_wrong_job_is_not_accepted_as_evidence(self):
        self.failure['job']['id'] = 'FOREIGN'
        with self.assertRaisesRegex(ValueError, 'JOB_CONTRACT_CHANGED'):
            diagnose(self.failure, self.context)

    def test_no_failure_evidence_does_not_invent_cause(self):
        self.context['journal']['messages'] = []
        with self.assertRaisesRegex(ValueError, 'NOT_EVIDENCED'):
            diagnose(self.failure, self.context)

    def test_current_criteria_are_not_generic_s1_benchmark(self):
        criteria = self.context['criteria']['contract']
        self.assertEqual(criteria['delivery_scope'], 'V9-R2 COMPATIBILITY REPAIR ONLY')
        self.assertTrue(any('read-only QQ notification consumer' in p for p in criteria['required_proofs']))
        self.assertIn('self-declared canonical acceptance', criteria['forbidden_outcomes'])
        self.assertFalse(diagnose(self.failure, self.context)['generic_s1_canonical_acceptance_eligible_under_current_criteria'])

    def test_old_completion_cannot_prove_recent_recovery(self):
        self.failure['execution_history'] = [r for r in self.failure['execution_history']
                                             if r['finished_at'] < '2026-09-09T18:00:00']
        self.assertFalse(diagnose(self.failure, self.context)['natural_recovery_observed'])

    def test_changed_criteria_cannot_inherit_eligibility_result(self):
        self.context['criteria']['sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'CRITERIA_SCOPE_REBASE_REQUIRED'):
            diagnose(self.failure, self.context)


class NotificationBodyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='.test-', dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.run = Mock(return_value=subprocess.CompletedProcess([], 0, 'INERT_SUCCESS', ''))
        self.ack = Mock()
        self.refresh = Mock(return_value={'pending_notifications': [], 'pending_notification_count': 0})
        source = (HERE.parent / 'source/canonical_delivery_notification_dispatch.py').read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(), SOURCE_PIN)
        names = {'now_iso', 'atomic_json', 'append_receipt', 'message_for', 'main'}
        nodes = [n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name in names]
        self.env = {
            'Path': Path, 'json': json, 'fcntl': fcntl, 'datetime': datetime, 'timezone': timezone,
            'os': SimpleNamespace(getpid=os.getpid, replace=os.replace, fsync=os.fsync, environ={}),
            'subprocess': SimpleNamespace(run=self.run),
            'tempfile': SimpleNamespace(NamedTemporaryFile=lambda **kw: tempfile.NamedTemporaryFile(dir=self.root, **kw)),
            'LOCK': self.root / 'ledgers/notification.lock', 'RECEIPTS': self.root / 'ledgers/receipts.jsonl',
            'REPORT': self.root / 'reports/latest.json', 'HERMES': 'INERT_HERMES',
            'HERMES_HOME': self.root / 'profile', 'DEFAULT_TARGET': 'INERT_NO_NETWORK',
            'refresh': self.refresh, 'acknowledge_notification': self.ack,
        }
        exec(compile(ast.Module(body=nodes, type_ignores=[]), '<pinned-notification>', 'exec'), self.env)

    def call(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.env['main']()

    def pending(self):
        return {'pending_notifications': [{'delivery_id': 'INERT_PARTIAL_S1', 'delivery_identity': 'b' * 64,
                                            'manifest_path': '/INERT/frozen_manifest.json',
                                            'manifest_sha256': 'c' * 64, 'active_root_sha256': 'a' * 64}]}

    def test_no_pending_does_not_send_or_accept(self):
        self.assertEqual(self.call(), 0)
        self.run.assert_not_called()
        self.ack.assert_not_called()
        report = json.loads(self.env['REPORT'].read_text())
        self.assertEqual(report['status'], 'NO_PENDING_NOTIFICATION')
        self.assertFalse(report['canonical_acceptance_changed'])

    def test_successful_send_ack_and_readback_is_not_acceptance(self):
        self.refresh.side_effect = [self.pending(), {'pending_notifications': [], 'pending_notification_count': 0}]
        self.assertEqual(self.call(), 0)
        self.ack.assert_called_once_with('b' * 64)
        self.assertEqual(self.refresh.call_count, 2)
        report = json.loads(self.env['REPORT'].read_text())
        self.assertEqual(report['status'], 'NOTIFICATION_SENT_AND_ACK_VERIFIED')
        self.assertFalse(report['canonical_acceptance_changed'])
        self.assertEqual(list(self.root.glob('canonical-delivery-*.txt')), [])

    def test_nonzero_send_never_acknowledges(self):
        self.refresh.return_value = self.pending()
        self.run.return_value = subprocess.CompletedProcess([], 1, '', 'INERT_SEND_FAILURE')
        self.assertEqual(self.call(), 1)
        self.ack.assert_not_called()
        self.assertEqual(json.loads(self.env['REPORT'].read_text())['status'], 'DELIVERY_SEND_FAILED')

    def test_failed_ack_readback_is_not_reported_success(self):
        self.refresh.side_effect = [self.pending(), self.pending()]
        self.assertEqual(self.call(), 1)
        report = json.loads(self.env['REPORT'].read_text())
        self.assertEqual(report['status'], 'DELIVERY_NOTIFICATION_ACK_FAILED')
        self.assertFalse(report['canonical_acceptance_changed'])


if __name__ == '__main__':
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c)
                               for c in (NativeProtocolTests, EntrypointAndEvidenceTests, NotificationBodyTests))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {'checked_at': datetime.now(timezone.utc).isoformat(),
              'status': 'PASS' if result.wasSuccessful() else 'FAIL',
              'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
              'hub_invocations': 0, 'real_process_spawns': 0, 'auth_or_signer_calls': 0,
              'temporary_fixtures_removed': not any(HERE.glob('.test-*')),
              'scope': 'PINNED_NATIVE_PROTOCOL_AND_DIAGNOSIS_NOT_COMPONENT_ACCEPTANCE'}
    (HERE / 'test_results.json').write_text(json.dumps(report, indent=2) + '\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
