"""Local fixtures only. Installed consumer bodies are AST-extracted, not imported."""
from __future__ import annotations

import ast
import contextlib
import io
import importlib.util
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
VARIANT = os.environ.get('ATTENTION_VARIANT', 'candidate')


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def extracted(path, names, namespace):
    tree = ast.parse(path.read_text())
    body = [ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0)]
    body += [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert len(body) == len(names) + 1
    exec(compile(ast.fix_missing_locations(ast.Module(body=body, type_ignores=[])), str(path), 'exec'), namespace)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        with patch.dict(os.environ, {'QF_ROOT': self.tmp.name}):
            self.gate = load(HERE / VARIANT / 'owner_attention_gate.py')
        self.now = datetime(2026, 9, 10, 2, 0, tzinfo=timezone.utc)
        self.gate.now_iso = lambda: self.now.isoformat()

    def message(self, **changes):
        fields = dict(generated_at=self.now.isoformat(), mode='LOW_COST_WAIT',
                      reason='NO_UNOBSERVED_EXECUTABLE_TYPED_OPPORTUNITY',
                      runtime_condition='RUNTIME_HEALTHY', research_supply_state='HEALTHY_WAIT',
                      research_supply_attention='false', research_supply_action='CONTINUE_LOW_COST_OBSERVATION',
                      research_supply_fingerprint='29ac8fe0a568525c', worker_dispatch_allowed='true',
                      worker_dispatch_decision='ALLOW', worker_dispatch_blocker_count='0',
                      next_check=self.now.isoformat())
        fields.update(changes)
        return 'AUTONOMY_READ_ONLY_ALERT ' + ' '.join(f'{k}={v}' for k, v in fields.items())

    def offline(self, **changes):
        return self.message(**dict(mode='WAIT_FOR_WORKER_RECOVERY', reason='WORKER_UNREACHABLE',
            runtime_condition='WORKER_UNREACHABLE', research_supply_state='RUNTIME_CAPABILITY_BLOCKED', **changes))

    def decide(self, text):
        return self.gate.should_deliver('worker-sleep-sentinel', text, 'autonomy')

    def test_stable_wait_and_changed_health_counters_quiet(self):
        for n in range(10):
            self.now += timedelta(minutes=10)
            self.assertFalse(self.decide(self.message(research_supply_fingerprint=f'{n:016x}')))

    def test_real_incident_not_a_recovery(self):
        self.assertEqual(self.gate.severity(self.offline(), 'autonomy'), 'TRANSIENT_DISCONNECT')

    def test_replay_actual_0635_and_0706_consumer_documents_quiet(self):
        evidence = json.loads((HERE / 'evidence/hub-readonly.json').read_text())
        for suffix in ('2026-09-10_06-35-19.md', '2026-09-10_07-06-24.md'):
            doc = next(x['text'] for x in evidence['outputs'] if x['path'].endswith(suffix))
            message = next(line for line in doc.splitlines() if line.startswith('AUTONOMY_READ_ONLY_ALERT '))
            source = re.search(r'generated_at=(\S+)', message).group(1)
            self.now = datetime.fromisoformat(source) + timedelta(seconds=30)
            self.assertFalse(self.decide(message))

    def test_short_disconnect_then_healthy_is_entirely_quiet(self):
        self.assertFalse(self.decide(self.offline()))
        self.now += timedelta(minutes=30)
        self.assertFalse(self.decide(self.message()))

    def test_two_distinct_fresh_observations_confirm_then_dedup_recover(self):
        self.assertFalse(self.decide(self.offline()))
        self.now += timedelta(minutes=30)
        self.assertTrue(self.decide(self.offline(research_supply_fingerprint='abcdabcdabcdabcd')))
        self.now += timedelta(minutes=30)
        self.assertFalse(self.decide(self.offline()))
        self.now += timedelta(minutes=30)
        self.assertTrue(self.decide(self.message()))
        self.assertFalse(self.decide(self.message()))
        self.assertFalse(self.decide(self.offline()))

    def test_same_source_not_confirmation_then_stale_is_visible(self):
        message = self.offline()
        self.assertFalse(self.decide(message))
        self.now += timedelta(minutes=1)
        self.assertFalse(self.decide(message))
        self.now += timedelta(minutes=35)
        self.assertTrue(self.decide(message))
        self.assertEqual(json.loads(self.gate.STATE.read_text())['observations']['autonomy:worker-sleep-sentinel']['severity'], 'ERROR')
        self.assertFalse(self.decide(message))

    def test_future_and_missing_projection_times_visible(self):
        self.assertTrue(self.decide(self.message(generated_at=(self.now + timedelta(minutes=5)).isoformat())))
        self.assertTrue(self.decide(self.message(generated_at='UNKNOWN', reason='MISSING_SOURCE')))

    def test_identity_error_overrides_supply_wait(self):
        message = self.message(runtime_condition='IDENTITY_MISMATCH', mode='ENGINEERING_DEGRADED')
        self.assertTrue(self.decide(message))
        self.assertFalse(self.decide(message))

    def test_owner_action_bypasses_pending_disconnect(self):
        self.decide(self.offline())
        self.assertTrue(self.decide(self.message(runtime_condition='HUMAN_RECOVERY_REQUIRED',
                                               mode='BLOCKED_EXTERNAL', reason='WORKER_ADMIN_RECOVERY_REQUIRED')))

    def test_critical_literal_is_not_lost_from_fingerprint(self):
        self.decide(self.message())
        self.assertTrue(self.decide(self.message() + ' CRITICAL'))
        self.assertFalse(self.decide(self.message() + ' CRITICAL'))
        self.assertTrue(self.decide(self.message() + ' OWNER_ACTION_REQUIRED'))

    def test_material_attention_identity_not_erased(self):
        self.assertTrue(self.decide(self.message(research_supply_attention='true')))
        self.assertFalse(self.decide(self.message(research_supply_attention='true')))
        self.assertFalse(self.decide(self.message(research_supply_attention='true', research_supply_fingerprint='cc5a5fef865968d6')))
        self.assertTrue(self.decide(self.message(research_supply_attention='true', research_supply_action='OWNER_ACTION_REQUIRED')))

    def test_nonblocking_durable_proof_debt_is_internal_wait(self):
        message = self.message(runtime_condition='DURABLE_PROOF_PENDING')
        self.assertEqual(self.gate.severity(message, 'autonomy'), 'NORMAL_WAIT')
        decision = {}
        self.assertFalse(self.gate.should_deliver('worker-sleep-sentinel', message, 'autonomy', decision=decision))
        self.assertFalse(decision['owner_action_required'])
        self.assertEqual(decision['receiver'], 'owner_attention_gate:worker-sleep-sentinel')

    def test_durable_proof_debt_with_dispatch_blocker_is_attention(self):
        message = self.message(runtime_condition='DURABLE_PROOF_PENDING', worker_dispatch_allowed='false',
                               worker_dispatch_decision='BLOCK', worker_dispatch_blocker_count='1')
        self.assertEqual(self.gate.severity(message, 'autonomy'), 'ATTENTION')
        self.assertTrue(self.decide(message))

    def test_explicit_recovery_then_normal_no_second_notice(self):
        gate = self.gate.should_deliver
        self.assertTrue(gate('test', 'ERROR link failed'))
        self.assertTrue(gate('test', 'RECOVERY link restored'))
        self.assertFalse(gate('test', ''))
        self.assertTrue(gate('test', 'ERROR link failed'))

    def test_cold_line_does_not_hide_mixed_ranking_alert(self):
        gate = self.gate.should_deliver
        self.assertFalse(gate('ranking', '[COLD_SILENT] legacy non-BNB gap', 'ranking'))
        self.assertTrue(gate('ranking', '[COLD_SILENT] legacy non-BNB gap\nBNB ranking completeness alert', 'ranking'))

    def test_generic_error_recovery_and_internal_regression(self):
        gate = self.gate.should_deliver
        self.assertTrue(gate('test', 'ERROR critical subsystem'))
        self.assertFalse(gate('test', 'ERROR critical subsystem'))
        self.assertTrue(gate('test', ''))
        self.assertFalse(gate('test', ''))
        self.assertFalse(gate('dual', 'WROTE /tmp/dual_machine_flow.txt lines 44', 'dual_machine_flow'))
        self.assertFalse(gate('dual', 'WROTE /tmp/dual_machine_flow.txt lines 45', 'dual_machine_flow'))

    def test_audit_failure_fails_open(self):
        with patch.object(self.gate, '_append', side_effect=OSError('fixture')):
            self.assertTrue(self.decide(self.message()))

    def test_audit_failure_emit_keeps_owner_action_without_fake_recovery(self):
        action = self.message(runtime_condition='HUMAN_RECOVERY_REQUIRED', mode='BLOCKED_EXTERNAL')
        for text, requires_action in ((self.message(), False), (action, True)):
            output = io.StringIO()
            with patch.object(self.gate, '_append', side_effect=OSError('fixture')), \
                    patch.object(sys, 'argv', ['gate', '--job-id', 'fixture', '--category', 'autonomy', '--emit', '--text', text]), \
                    contextlib.redirect_stdout(output):
                self.assertEqual(self.gate.main(), 0)
            self.assertNotIn('已恢复正常', output.getvalue())
            self.assertEqual('唯一请求' in output.getvalue(), requires_action)

    def test_restart_preserves_pending_and_counters(self):
        self.assertFalse(self.decide(self.offline()))
        with patch.dict(os.environ, {'QF_ROOT': self.tmp.name}):
            self.gate = load(HERE / VARIANT / 'owner_attention_gate.py')
        self.now += timedelta(minutes=30)
        self.gate.now_iso = lambda: self.now.isoformat()
        self.assertTrue(self.decide(self.offline()))
        state = json.loads(self.gate.STATE.read_text())['observations']['autonomy:worker-sleep-sentinel']
        self.assertEqual((state['observation_count'], state['suppressed_count']), (2, 1))

    def test_native_health_categories_stay_quiet(self):
        for state in ('HEALTHY_WAIT', 'HEALTHY_EVIDENCE_WAIT', 'HISTORICAL_DEPTH_WAIT',
                      'TRIAL_ELIGIBLE', 'ACTIVE_RESEARCH'):
            self.assertFalse(self.decide(self.message(research_supply_state=state)))
        self.assertFalse(self.gate.should_deliver('cfb', '=== CFB-025 4h absorption @ 2026-09-10 ===', 'cfb025_evidence_absorption'))
        self.assertTrue(self.gate.should_deliver('cfb', '=== CFB-025 4h absorption @ 2026-09-10 ===\nWARN: absorber failed', 'cfb025_evidence_absorption'))


class InstalledConsumerTests(unittest.TestCase):
    def setUp(self):
        self.ns = dict(json=json, re=re, Path=Path, logger=logging.getLogger('fixture'), SILENT_MARKER='[SILENT]')
        extracted(HERE / 'reference/scheduler_prompt.py', {'_parse_wake_gate'}, self.ns)
        extracted(HERE / 'reference/scheduler.py', {'_run_no_agent_job', '_job_doc_header', '_resolve_job_workdir'}, self.ns)
        extracted(HERE / 'reference/scheduler.py', {'_compose_run_delivery'}, self.ns)
        extracted(HERE / 'reference/scheduler_delivery.py', {'_result_field', '_confirm_adapter_delivery'}, self.ns)
        self.filters = load(HERE / 'reference/response_filters.py')
        self.ns['_hermes_now'] = lambda: datetime.now(timezone.utc)
        self.ns['_get_hermes_home'] = lambda: HERE

    def consume(self, ok, output):
        self.ns['_run_job_script_with_claim_heartbeat'] = lambda *a, **kw: (ok, output)
        # Only the environment loader is unavailable; the installed consumer catches that import.
        return self.ns['_run_no_agent_job']({'script': 'fixture'}, 'fixture', 'fixture', None)

    def test_no_agent_empty_stdout_is_silent_success_with_audit_doc(self):
        success, doc, response, error = self.consume(True, '')
        self.assertTrue(success)
        self.assertIn('silent (empty output)', doc)
        self.assertTrue(self.filters.is_autonomous_silence_response(response))
        self.assertIsNone(error)

    def test_no_agent_wake_false_supported(self):
        success, doc, response, _ = self.consume(True, 'retained script observation\n{"wakeAgent":false}')
        self.assertTrue(success)
        self.assertIn('wakeAgent=false', doc)
        self.assertEqual(response, '[SILENT]')

    def test_failure_even_with_silent_marker_not_silent_success(self):
        success, doc, response, error = self.consume(False, 'Script exited with code 2\n[SILENT]')
        self.assertFalse(success)
        self.assertIn('script failed', doc)
        self.assertIn('script failed', response)
        self.assertIsNotNone(error)

    def test_daily_success_remains_verbatim_not_gate_filtered(self):
        text = 'Daily fixture report: healthy and WAIT, not a real delivery'
        success, _, response, _ = self.consume(True, text)
        self.assertTrue(success)
        self.assertEqual(response, text)
        self.assertFalse(self.filters.is_autonomous_silence_response(response))

    def test_adapter_receipt_false_missing_unverified_and_real_shapes(self):
        confirm = self.ns['_confirm_adapter_delivery']
        for result in (None, {}, {'success': False}, {'success': True, 'delivered': False}):
            self.assertFalse(confirm(result))
        unverified = []
        self.assertTrue(confirm({'success': True}, unverified=unverified))
        self.assertEqual(unverified, [True])
        verified = []
        self.assertTrue(confirm({'success': True, 'message_id': 'fixture-provider-receipt'}, unverified=verified))
        self.assertEqual(verified, [])

    def test_native_failure_lane_only_quiet_after_incident_ack(self):
        self.ns.update(BLOCKED_CONFIG_MARKER='[blocked_config]', BLOCKED_CONFIG_SILENT_MARKER='[blocked_config_silent]',
                       DRIFT_SKIP_MARKER='[drift_skip]', DRIFT_SKIP_SILENT_MARKER='[drift_skip_silent]',
                       _summarize_cron_failure_for_delivery=lambda *a: 'fixture failure summary',
                       _failure_streak_nudge=lambda *a: '')
        for acked in (False, True):
            self.ns['_upsert_incident_for_failure'] = lambda *a, **kw: (acked, 'fixture')
            out = self.ns['_compose_run_delivery']({'id': 'fixture'}, success=False,
                error='script exited 2 [SILENT]', final_response='[SILENT]', output_file=None)
            self.assertEqual(out[0], '' if acked else 'fixture failure summary')


class WrapperTests(unittest.TestCase):
    def test_evolution_projection_does_not_swallow_gate_process_failure(self):
        with tempfile.TemporaryDirectory(dir=HERE) as temp:
            root = Path(temp)
            output = root / 'output'
            output.write_text('ERROR fixture ledger missing\n')
            tail = (HERE / VARIANT / 'evolution_sentinel.sh').read_text().split('exec >&3\n', 1)[1]
            command = 'exec 3>&1\n' + tail
            env = dict(os.environ, OUTPUT=str(output), PYTHON=sys.executable,
                       ATTENTION_GATE=str(root / 'missing.py'), QF_ROOT=str(root))
            out = subprocess.run(['bash', '-c', command], env=env, capture_output=True, text=True, timeout=10)
            self.assertNotEqual(out.returncode, 0)
            self.assertIn('OWNER_ATTENTION_GATE_FAILED', out.stderr)

    def test_local_core_quiet_error_and_gate_process_failure(self):
        with tempfile.TemporaryDirectory(dir=HERE) as temp:
            root = Path(temp)
            ledger = root / '14_ledgers'
            ledger.mkdir()
            state = ledger / 'autonomy_sleep_wake_state.json'
            payload = dict(generated_at=datetime.now(timezone.utc).isoformat(), mode='LOW_COST_WAIT',
                           reason='NO_UNOBSERVED_EXECUTABLE_TYPED_OPPORTUNITY', runtime_condition='RUNTIME_HEALTHY',
                           research_supply={'state': 'HEALTHY_WAIT', 'owner_attention_required': False})
            state.write_text(json.dumps(payload))
            original = (HERE / VARIANT / 'worker_sleep_sentinel.sh').read_text()
            # Mechanical relocation only. Never execute the installed Hub path.
            script = re.sub(r'^PY=.*$', 'PY=' + sys.executable, original, flags=re.M)
            script = re.sub(r'^STATE=.*$', 'STATE=' + str(state), script, flags=re.M)
            script = re.sub(r'^GATE=.*$', 'GATE=' + str(HERE / VARIANT / 'owner_attention_gate.py'), script, flags=re.M)
            shell = root / 'core.sh'
            shell.write_text(script)
            env = dict(os.environ, QF_ROOT=str(root), PYTHONDONTWRITEBYTECODE='1')
            def run():
                return subprocess.run(['bash', str(shell)], env=env, capture_output=True, text=True, timeout=10)
            quiet = run()
            self.assertEqual((quiet.returncode, quiet.stdout), (0, ''))
            payload.update(runtime_condition='HUMAN_RECOVERY_REQUIRED', mode='BLOCKED_EXTERNAL')
            state.write_text(json.dumps(payload))
            alert = run()
            self.assertEqual(alert.returncode, 0)
            self.assertTrue(alert.stdout.strip())
            self.assertEqual(run().stdout, '')
            shell.write_text(re.sub(r'^GATE=.*$', 'GATE=' + str(root / 'missing.py'), script, flags=re.M))
            failed = run()
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn('OWNER_ATTENTION_GATE_FAILED', failed.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
