"""Reused deployer/readiness chain plus exact269d restoration; local fixtures only."""
import ast
from contextlib import contextmanager, redirect_stdout
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import signal
import ssl
import sys
import time
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / 'api-backoff-deployer-review'
SUBJECT = HERE / 'deploy_http_health.py'
BUILD = json.loads((HERE / 'DEPLOYER_BUILD.json').read_text())
PIN = BUILD['deployer_sha256']
BASE = BUILD['restore_api_sha256']
CANDIDATE = BUILD['candidate_api_sha256']


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(name, path, expected):
    raw = path.read_bytes()
    assert sha(raw) == expected, 'test_dependency_hash_mismatch'
    module = ModuleType(name)
    module.__file__ = str(path)
    sys.modules[name] = module
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module


DEPENDENCIES = {
    PRIOR / 'test_deployer.py': '42ae28e8af05b7a45af0eae90204ac57cb94cc342cc00cf4e1bb75e4196c234e',
    PRIOR / 'test_deployer_v2.py': 'b7aa00d9704ea0d504490507ab054bf9a800618f79e666c310f4f2a7f61ad2f6',
    PRIOR / 'readiness-135541/test_readiness.py': 'bde40b5f166b75a7c68ebcc07377e536b06c4a0954014835b9992a5efd201eb0',
    HERE / 'test_health.py': '405bbed5d06c4057de8bd9bf6def91a95eb275bcdc5f225d24dca0c667ded1cd',
    HERE.parent / 'deploy_api_pin_guard.py': '48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b',
    HERE.parent / 'deploy_api_backoff.py': 'e45fbef7b306a8bcf174bed829ed0acd924d8046a81668fd78b43e87f2a4e759',
    PRIOR / 'readiness-135541/sanitized_hub_evidence.json': 'fc07d96b71469703810e3b818addb37bfc1356368a3c83dc8b9031df53ffadb3',
}
for path, expected in DEPENDENCIES.items():
    assert sha(path.read_bytes()) == expected
prior = load('test_deployer', PRIOR / 'test_deployer.py', DEPENDENCIES[PRIOR / 'test_deployer.py'])
v2 = load('test_deployer_v2', PRIOR / 'test_deployer_v2.py', DEPENDENCIES[PRIOR / 'test_deployer_v2.py'])
readiness = load('prior_readiness', PRIOR / 'readiness-135541/test_readiness.py', DEPENDENCIES[PRIOR / 'readiness-135541/test_readiness.py'])
api = load('native_http_health_tests', HERE / 'test_health.py', DEPENDENCIES[HERE / 'test_health.py'])
prior.SUBJECT, prior.SUBJECT_SHA, prior.ROOT = SUBJECT, PIN, HERE
PROOFS = {}


class HealthSignals:
    """Use real scoped alarm interruption, but never replace test-process INT/TERM."""
    def __getattr__(self, key):
        return getattr(signal, key)

    def signal(self, sig, handler):
        if sig == signal.SIGALRM:
            return signal.signal(sig, handler)
        return None


class LegacyDeployerTests(v2.RevisedDeployerTests):
    def setUp(self):
        super().setUp()
        self.clock = readiness.Clock()
        self.m.time = self.clock
        self.m.signal = HealthSignals()
        # Only generic fixture constants change; production subject pins stay frozen.
        self.m.CANDIDATE = sha(prior.NEW)
        self.m.PROOF = sha(self.proof.read_bytes())
        for name in ('14_ledgers/task_claim.lock', '14_ledgers/v8_canonical_core.sqlite3',
                     '14_ledgers/results.jsonl', '01_registry/claim-authority.json'):
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b'SENTINEL_NO_CLAIM_ROOT_OR_TASK_WRITE')
            self.immutable[path] = path.read_bytes()


class LegacyReadinessTests(readiness.ReadinessTests):
    def subject(self, revised=True, available_at=0):
        path = SUBJECT if revised else HERE.parent / 'deploy_api_backoff.py'
        expected = PIN if revised else DEPENDENCIES[path]
        raw = path.read_bytes()
        self.assertEqual(sha(raw), expected)
        names = {'health', 'ready_health', 'hard_health_budget'} if revised else {'health', 'ready_health'}
        nodes = [n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef) and n.name in names
            or revised and isinstance(n, ast.ClassDef) and n.name == 'HealthBudgetExpired']
        clock = readiness.Clock()
        calls = []

        def open_url(url, **kwargs):
            calls.append((clock.now, url, kwargs['timeout']))
            if clock.now < available_at:
                raise URLError(ConnectionRefusedError('synthetic refused'))
            return readiness.Response()

        def require(ok, code):
            if not ok:
                raise ValueError(code)

        module = ModuleType('isolated_actual_budget')
        module.__dict__.update(ROOT=HERE, time=clock, require=require, json=json, sha=sha,
            contextmanager=contextmanager, signal=HealthSignals(), HTTPError=HTTPError,
            urllib=SimpleNamespace(request=SimpleNamespace(urlopen=open_url)))
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), module.__dict__)
        return module, clock, calls


class AdditionalBudgetTests(LegacyReadinessTests):
    def test_real_alarm_interrupts_blocked_body_and_restores_timer_handler(self):
        m, clock, calls = self.subject()
        prior_handler = signal.getsignal(signal.SIGALRM)
        real_budget = m.hard_health_budget
        m.hard_health_budget = lambda _: real_budget(0.03)
        m.time = time

        class Blocked(readiness.Response):
            def read(self, length):
                time.sleep(0.5)
                return self.raw

        m.urllib.request.urlopen = lambda *a, **k: Blocked()
        started = time.monotonic()
        with self.assertRaises(m.HealthBudgetExpired):
            self.invoke(m)
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.3)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0.0, 0.0))
        self.assertIs(signal.getsignal(signal.SIGALRM), prior_handler)
        PROOFS['blocked_body_real_alarm'] = {'production_budget': 30, 'test_budget': 0.03,
                                            'observed_seconds': elapsed, 'interrupted': True}

    def test_denied_health_is_not_retried_or_followed_by_other_endpoint(self):
        for status in (401, 403, 404, 429):
            m, clock, calls = self.subject()

            def denied(url, **kwargs):
                calls.append(url)
                raise HTTPError(url, status, 'synthetic denial', None, None)

            m.urllib.request.urlopen = denied
            with self.assertRaises(HTTPError):
                self.invoke(m)
            self.assertEqual(len(calls), 1)
            self.assertEqual(clock.sleeps, [])

    def test_existing_alarm_is_preserved_and_refused(self):
        m, _, calls = self.subject()
        previous = signal.getsignal(signal.SIGALRM)
        signal.setitimer(signal.ITIMER_REAL, 60)
        try:
            with self.assertRaisesRegex(ValueError, 'existing_alarm_timer'):
                self.invoke(m)
            self.assertGreater(signal.getitimer(signal.ITIMER_REAL)[0], 50)
            self.assertIs(signal.getsignal(signal.SIGALRM), previous)
            self.assertEqual(calls, [])
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)


def native_service(raw):
    digest = sha(raw)
    assert digest in (BASE, CANDIDATE)
    harness = api.Harness(candidate=digest == CANDIDATE)
    names = api.FUNCTIONS | ({'sanitize_worker_reported_http_health'} if digest == CANDIDATE else set())
    nodes = [n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef) and n.name in names | {'health'}
        or isinstance(n, ast.ClassDef) and n.name == 'HeartbeatRequest'
        or isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in
            {'CANONICAL_FRESHNESS_FIELDS', 'VERSION'} for t in n.targets)]
    for node in nodes:
        if isinstance(node, ast.FunctionDef):
            node.decorator_list = []
    harness.ns.update(time=time, START_TIME=time.time())
    exec(compile(ast.Module(body=nodes, type_ignores=[]), 'actual-installed-api-bytes', 'exec'), harness.ns)

    def health_view():
        result = harness.ns['health']()
        return dict(result, implementation='old' if digest == BASE else 'new')

    health_view.api = harness
    health_view.source_sha256 = digest
    return health_view


class NativeRuntime(prior.Runtime):
    def __init__(self, module, old):
        with patch.object(prior, 'OLD', old):
            super().__init__(module)

    def load(self, raw):
        return native_service(raw)


class NativeRestorationTests(LegacyDeployerTests):
    def setUp(self):
        super().setUp()
        # Restore the real 269d/f91 constants; never substitute historical ee31.
        self.old = api.BASE.read_bytes()
        self.new = (HERE / 'candidate_main.py').read_bytes()
        self.assertEqual(sha(self.old), BASE)
        self.assertEqual(sha(self.new), CANDIDATE)
        self.m.BASE, self.m.CANDIDATE, self.m.PROOF = BASE, CANDIDATE, BUILD['api_behavior_proof_sha256']
        self.m.LIVE.write_bytes(self.old)
        self.candidate.write_bytes(self.new)
        self.proof.write_bytes((HERE / 'TEST_RECEIPT.json').read_bytes())
        self.runtime = NativeRuntime(self.m, self.old)
        self.m.subprocess = SimpleNamespace(run=self.runtime.run)
        self.m.urllib = SimpleNamespace(request=SimpleNamespace(urlopen=self.runtime.urlopen))

    def invoke(self, apply=True, overrides=None):
        args = ['offline', '--candidate', str(self.candidate), '--candidate-sha256', CANDIDATE,
                '--proof', str(self.proof), '--proof-sha256', BUILD['api_behavior_proof_sha256']]
        if apply:
            args.append('--apply')
        for key, value in (overrides or {}).items():
            args[args.index(key) + 1] = value
        with patch.object(sys, 'argv', args), patch.object(ssl, 'create_default_context', return_value=object()), redirect_stdout(self.output):
            self.m.main()

    def assert_native_restored(self):
        self.assertEqual(self.m.LIVE.read_bytes(), self.old)
        self.assertEqual(self.m.metadata(self.m.LIVE), self.info)
        receipt = self.receipt()
        self.assertEqual(receipt['status'], 'ROLLED_BACK')
        self.assertEqual(receipt['original_sha256'], BASE)
        self.assertEqual(sha((Path(receipt['operation']) / 'main.preimage.py').read_bytes()), BASE)
        for fn in self.runtime.loaded.values():
            self.assertEqual(fn.source_sha256, BASE)
            response, record, node = fn.api.heartbeat(api.degraded())
            self.assertEqual(response['status'], 'ack')
            self.assertTrue(record['canonical_authoritative'])
            self.assertNotIn(api.KEY, record)
            self.assertNotIn(api.KEY, node)
            self.assertNotIn('hub_http_health', fn.api.body(api.degraded()).model_dump())
            task = {'params': {'require_cashflow_worker_identity': {
                'version': '1.1.23.108', 'package_hash': 'b' * 64,
                'source_hash': 'a' * 64, 'manifest_identity_hash': 'c' * 64}}}
            self.assertIn('task_declared_runtime_version_mismatch',
                fn.api.ns['task_declared_runtime_pin_blockers'](task, 'local-01', 'd' * 32))
        self.assert_unchanged_authorities()
        PROOFS['exact_restored_api_sha256'] = BASE
        PROOFS['restored_actual_handler_projection_authority_ack_pin'] = 'PASS'

    def test_exact269_restore_when_receipt_write_fails(self):
        original = self.m.record

        def failing(path, value):
            if path.name == 'RECEIPT.json':
                for fn in self.runtime.loaded.values():
                    self.assertEqual(fn.source_sha256, CANDIDATE)
                    _, record, node = fn.api.heartbeat(api.degraded())
                    self.assertEqual(node[api.KEY]['provenance'], 'SELF_REPORTED')
                raise OSError('synthetic receipt write failure')
            return original(path, value)

        self.m.record = failing
        with self.assertRaises(OSError):
            self.invoke()
        self.assert_native_restored()

    def test_exact269_restore_when_receipt_directory_fsync_fails(self):
        original = self.m.sync_dir

        def failing(path):
            if (path / 'RECEIPT.json').exists() and not getattr(self, 'failed_once', False):
                self.failed_once = True
                raise OSError('synthetic receipt fsync failure')
            return original(path)

        self.m.sync_dir = failing
        with self.assertRaises(OSError):
            self.invoke()
        self.assert_native_restored()
        self.assertTrue(self.receipt('RECEIPT.json'))
        PROOFS['partial_success_receipt_is_superseded_by_failure_receipt'] = True

    def test_exact269_restore_after_forward_health_budget(self):
        self.runtime.fail_health = True
        with self.assertRaises(ValueError):
            self.invoke()
        self.assertEqual(self.clock.now, 30)
        self.assert_native_restored()

    def test_exact269_restore_after_partial_restart(self):
        self.runtime.fail_restart = True
        with self.assertRaises(prior.subprocess.CalledProcessError):
            self.invoke()
        self.assert_native_restored()

    def test_wrong_ee31_preimage_rejected_before_any_restart(self):
        wrong = HERE.parent / 'task-execution-pin-guard/preimage_main.py'
        self.assertEqual(sha(wrong.read_bytes()), 'ee31e46c8af33d40897c57b0c15ffb640fc6c71971f22f88c5ee4ed74bbbd780')
        self.m.LIVE.write_bytes(wrong.read_bytes())
        with self.assertRaisesRegex(ValueError, 'source_CAS'):
            self.invoke()
        self.assertEqual(self.runtime.restarts, 0)
        self.assertEqual(self.m.LIVE.read_bytes(), wrong.read_bytes())
        self.assert_unchanged_authorities()


def run_selected(cls, names=None):
    names = names or unittest.defaultTestLoader.getTestCaseNames(cls)
    suite = unittest.TestSuite(cls(name) for name in names)
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    return {'tests': result.testsRun, 'passed': result.wasSuccessful(), 'log': stream.getvalue(),
            'failures': len(result.failures), 'errors': len(result.errors)}


if __name__ == '__main__':
    assert sha(SUBJECT.read_bytes()) == PIN
    stages = {
        'original_deployer_chain': run_selected(LegacyDeployerTests),
        'original_readiness_chain': run_selected(LegacyReadinessTests),
        'new_hard_budget_and_denial': run_selected(AdditionalBudgetTests,
            [n for n in AdditionalBudgetTests.__dict__ if n.startswith('test_')]),
        'exact_native_restoration': run_selected(NativeRestorationTests,
            [n for n in NativeRestorationTests.__dict__ if n.startswith('test_')]),
        'projection_auth_ack_regression': run_selected(api.Tests),
    }
    assert stages['original_deployer_chain']['tests'] == 18
    assert stages['original_readiness_chain']['tests'] == 8
    for path, expected in DEPENDENCIES.items():
        assert sha(path.read_bytes()) == expected, 'prior_test_or_source_changed'
    assert not list(HERE.glob('fixture-*')), 'isolated_fixture_residual'
    passed = all(s['passed'] for s in stages.values())
    print(json.dumps({'at': datetime.now(timezone.utc).isoformat(), 'passed': passed,
        'tests': sum(s['tests'] for s in stages.values()), 'stages': stages, 'proofs': PROOFS,
        'deployer_sha256': PIN, 'restore_api_sha256': BASE, 'candidate_api_sha256': CANDIDATE,
        'test_source_sha256': sha(Path(__file__).read_bytes()),
        'dependency_hashes': {str(p): s for p, s in DEPENDENCIES.items()},
        'real_HTTP_calls': 0, 'real_systemctl_calls': 0, 'SSH_calls': 0,
        'production_writes': False, 'prior_sources_unchanged': True,
        'fixture_scope': str(HERE), 'fixtures_removed': True,
        'filesystem_proof': 'Real local chmod/chown/flock/replace/fsync; xattrs emulated by inode.',
        'health_budget': '30 seconds independently for preflight, forward readiness, rollback readiness; not total deployment time.',
        'no_task_claim_root_writes': 'All fixture task/claim/canonical-db/Root/package/config sentinels unchanged.'}, indent=2))
    raise SystemExit(0 if passed else 1)
