"""R7 delta only: synthetic ledger/authority, read-only recovery, benign children."""
from datetime import datetime, timedelta
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
CANDIDATE = HERE.parent / 'cloud-cost-review-r7'
EXPECTED = '641f8e249bc9878ed6c45d249e8737c69b7673d96096329d34e8ff82e94f6325'
OBSERVED = {}


def freeze_check():
    raw = (CANDIDATE / 'manifest.json').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == EXPECTED
    manifest = json.loads(raw)
    for row in manifest['files']:
        path = CANDIDATE / row['path'].removeprefix(manifest['namespace'] + '/')
        body = path.read_bytes()
        assert len(body) == row['size_bytes'] and hashlib.sha256(body).hexdigest() == row['sha256']
    assert len(manifest['files']) == 32
    assert sum(row['size_bytes'] for row in manifest['files']) == 697673
    return manifest


def audit(event, args):
    if event.startswith('socket.') or event in ('os.system', 'os.posix_spawn', 'os.exec'):
        raise RuntimeError('review prohibits network/shell')
    if event == 'subprocess.Popen':
        executable, argv, cwd, env = args
        assert executable == sys.executable and argv[1:4] == ['-I', '-B', '-c']
        assert len(argv) == 5 and Path(cwd).resolve().is_relative_to(HERE / 'tmp')
        assert env == {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'}
    if event == 'open':
        path, mode, flags = args
        if isinstance(path, (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(path)).absolute()
            assert not str(path).startswith('/opt/quant-fabric')
            if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
                assert path.is_relative_to(HERE) or str(path) == os.devnull


def synthetic_wire(guard, **changes):
    # Only a data object for guard.reserve, never an HTTP client/SDK/request send.
    body = {'model': 'deepseek-flash', 'messages': [{'role': 'system', 'content': 'SYNTHETIC_ONLY'},
            {'role': 'user', 'content': guard.expected_user}], 'max_tokens': 16384,
            'tools': [], 'stream': False}
    body.update(changes)
    raw = json.dumps(body).encode()
    url = types.SimpleNamespace(scheme='https', host='api.deepseek.com', port=None,
                                path='/chat/completions', query='', username='', password='')
    return types.SimpleNamespace(method='POST', url=url, read=lambda: raw,
        extensions={'timeout': {k: min(30, guard.max_seconds) for k in ('connect', 'read', 'write', 'pool')}})


class Delta(unittest.TestCase):
    def setUp(self):
        self.fixture = author.Scoped('test_cash_scope_actual_bodies_only')
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.fixture.wire_request = synthetic_wire

    def test_mature_union_full_source_controls_root_and_no_future_first(self):
        f = self.fixture
        f.choose('cost-mature-review-r7')
        scope, bodies, raw = r.load_scope(f.d, f.scope_ref)
        request = r.build_request(scope, bodies, raw)
        expected = {'research_development_publication.py', 'research_development_supply.parent-r4.py',
                    'research_development_supply_contract.py', 'qf_research_cashflow.py',
                    'qf_native_execution_contract.py'}
        self.assertEqual(set(r.selected_sources(scope)), expected)
        self.assertEqual([t['role'] for t in scope['acceptance_targets']],
                         ['historical-parent-source-epoch', 'historical-cashflow-replay'])
        for name, body in bodies.items():
            self.assertIn(('FIXED_SOURCE ' + name + ' SHA256=' + r.h(body)).encode(), request)
            self.assertIn(body, request)
        self.assertIn('original-current-root', bodies)
        self.assertIn('original-authority-observation', bodies)
        self.assertIn('original-consumer-semantic-verification', bodies)
        self.assertNotIn('first-initial-transport.manifest', bodies)
        self.assertNotIn('research_material_projection.py', bodies)
        self.assertLessEqual(len(request), 614400)
        OBSERVED['mature_source_closure'] = {'modules': sorted(expected),
            'module_bytes': sum(len(bodies[n]) for n in expected),
            'request_bytes_fixture_only': len(request), 'all_loaded_bodies_preserved': True}
        del f.scope['modules']['research_development_supply_contract.py']
        f.scope_ref = put(f.d, 'scope-r7.fixture', f.scope)
        with self.assertRaisesRegex(ValueError, 'review_exact_affected_sources'):
            r.load_scope(f.d, f.scope_ref)

    def test_same_journal_retains_6619136_and_off_new_stage_once(self):
        f = self.fixture
        f.reserve()
        f.l.physical('governance', '1' * 64)
        f.l.terminal('governance', 'UNKNOWN', local_sdk_closed=True)
        # Synthetic remainder models retained historical amount, not a real bill/history.
        f.l.external('SYNTHETIC_OLD_RISK_REMAINDER', 6619136 - a.PER_SEND, '2' * 64)
        before = f.l.path.read_bytes()
        self.assertEqual(f.l.status()['reserved_or_committed_risk_micro_cny'], 6619136)
        f.choose('cost-mature-review-r7', 'THINKING_DISABLED_V1')
        r.prepare(f.d, f.scope_ref)
        guard = f.new_guard()
        guard.start_execution()
        self.assertEqual(guard.reasoning_profile, 'THINKING_DISABLED_V1')
        guard.reserve(synthetic_wire(guard, thinking={'type': 'disabled'}))
        self.assertTrue(f.l.path.read_bytes().startswith(before))
        self.assertEqual(f.l.status()['reserved_or_committed_risk_micro_cny'], 8847360)
        after = f.l.path.read_bytes()
        with self.assertRaisesRegex(RuntimeError, 'second_send'):
            guard.reserve(synthetic_wire(guard, thinking={'type': 'disabled'}))
        self.assertEqual(f.l.path.read_bytes(), after)
        with self.assertRaises(RuntimeError):
            guard.start_execution()
        self.assertEqual(f.l.path.read_bytes(), after)
        OBSERVED['financial_fixture'] = {'old_risk_micro_cny': 6619136, 'new_reservation_micro_cny': 2228224,
            'total_micro_cny': 8847360, 'original_journal_prefix_unchanged': True,
            'second_send_and_replay_rejected': True, 'provider_calls': 0,
            'not_actual_financial_history_or_sdk_qualification': True}

    def test_reproduces_readonly_recovery_expiry_before_readback(self):
        f = self.fixture
        root, state, attempt = f.recovery_fixture()
        journal_before = f.l.path.read_bytes()
        intent_before = (attempt / 'review-consumption-intent.json').read_bytes()
        registry_before = state.read_bytes()
        acceptance_path = next((root / '15_hub_acceptance').iterdir())
        acceptance_before = acceptance_path.read_bytes()
        real_datetime = a.datetime
        after_deadline = a.stamp(f.v['deadline_utc']) + timedelta(seconds=1)

        class ExpiredClock(real_datetime):
            @classmethod
            def now(cls, tz=None):
                return after_deadline if tz is not None else after_deadline.replace(tzinfo=None)

        with patch.object(r, 'ROOT', root), patch.object(r, 'consumer_paths', return_value={}), \
             patch.object(g, 'terminal_qualified', return_value=True), \
             patch.object(g, 'read_provider_observation', return_value={'synthetic_only': True}), \
             patch.object(r, 'run_original', side_effect=AssertionError('NO_SIGN_OR_REFRESH')) as invoke:
            good = r.recover_readonly(f.d, f.stage)
            self.assertTrue(good['all_current_targets_consumed'])
            with patch.object(a, 'datetime', ExpiredClock), patch.object(r, 'original_record', wraps=r.original_record) as reads:
                with self.assertRaisesRegex(ValueError, 'finite_task_interval') as caught:
                    r.recover_readonly(f.d, f.stage)
                self.assertEqual(reads.call_count, 0)
            invoke.assert_not_called()
        self.assertEqual(f.l.path.read_bytes(), journal_before)
        self.assertEqual((attempt / 'review-consumption-intent.json').read_bytes(), intent_before)
        self.assertEqual(state.read_bytes(), registry_before)
        self.assertEqual(acceptance_path.read_bytes(), acceptance_before)
        OBSERVED['readonly_recovery_expiry'] = {
            'before_expiry': good['status'], 'after_expiry': str(caught.exception),
            'expired_registry_or_acceptance_reads': 0,
            'only_change': 'Fixture task_authority datetime.now moved to deadline+1s',
            'ledger_intent_registry_acceptance_unchanged': True,
            'actual_signature_verified': False, 'provider_or_signer_or_registry_calls': 0,
            'scope': 'Reused author synthetic acceptance/terminal doubles, not real permission or signatures'}


def main():
    freeze_check()
    (HERE / 'tmp').mkdir(mode=0o700, exist_ok=True)
    tempfile.tempdir = str(HERE / 'tmp')
    sys.addaudithook(audit)
    sys.path[:0] = [str(CANDIDATE / 'runtime'), str(CANDIDATE / 'tests')]
    global author, a, g, r, put
    import test_r7_changes as author
    import task_authority as a
    import shared_peak_send as g
    import cost_review_scope as r
    from state_fixture import put
    suites = [('author_explicit_wire', unittest.defaultTestLoader.loadTestsFromTestCase(author.Wire)),
              ('author_capture_delta', unittest.TestSuite(author.Capture(name) for name in (
                  'test_registry_two_mib_actual_boundary', 'test_late_bound_after_synthetic_effect_not_retry',
                  'test_capture_fsync_failure_unknown_even_after_exit', 'test_first_cancel_survives_cleanup_second_cancel'))),
              ('independent_delta', unittest.defaultTestLoader.loadTestsFromTestCase(Delta))]
    output = io.StringIO()
    result_rows = {}
    for name, suite in suites:
        result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
        result_rows[name] = {'tests_run': result.testsRun, 'failures': len(result.failures),
                            'errors': len(result.errors), 'skipped': len(result.skipped), 'successful': result.wasSuccessful()}
    freeze_check()
    report = {'manifest_sha256': EXPECTED, 'frozen_files_unchanged': True, 'tests': result_rows,
              'observations': OBSERVED, 'provider_calls': 0, 'sdk_constructs': 0,
              'actual_signer_or_registry_calls': 0, 'production_access': False,
              'httpx_installed_or_used': False, 'fixture_request_is_data_object_not_actual_wire': True,
              'author_full_23_tests_reused_not_rerun': True}
    (HERE / 'CHECKS.json').write_text(json.dumps(report, indent=2) + '\n')
    (HERE / 'TEST_OUTPUT.txt').write_text(output.getvalue())
    print(json.dumps(report, indent=2))
    print(output.getvalue())
    return 0 if all(row['successful'] for row in result_rows.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
