"""Focused offline readiness tests; original and proposed functions execute."""
import ast
import hashlib
import io
import json
from pathlib import Path
import ssl
from types import ModuleType, SimpleNamespace
import unittest
import urllib.error
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
SUBJECT = ROOT.parent.parent / 'deploy_api_backoff.py'
PIN = 'e45fbef7b306a8bcf174bed829ed0acd924d8046a81668fd78b43e87f2a4e759'


class Clock:
    def __init__(self):
        self.now = 0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, delay):
        self.sleeps.append(delay)
        self.now += delay


class Response:
    status = 200

    def __init__(self, raw=b'{"status":"ok"}'):
        self.raw = raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, length):
        return self.raw[:length]


class ReadinessTests(unittest.TestCase):
    def subject(self, revised=True, available_at=0):
        raw = SUBJECT.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), PIN)
        source = (ROOT / 'readiness_candidate.py').read_bytes() if revised else raw
        names = {'health', 'ready_health'}
        funcs = [node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef) and node.name in names]
        self.assertEqual(len(funcs), 2)
        clock = Clock()
        calls = []
        def open_url(url, **kwargs):
            calls.append((clock.now, url, kwargs['timeout']))
            if clock.now < available_at:
                raise urllib.error.URLError(ConnectionRefusedError('synthetic refused'))
            return Response()
        module = ModuleType('isolated_readiness')
        def require(ok, code):
            if not ok:
                raise ValueError(code)
        module.__dict__.update(ROOT=ROOT, time=clock, require=require, json=json,
            sha=lambda raw: hashlib.sha256(raw).hexdigest(),
            urllib=SimpleNamespace(request=SimpleNamespace(urlopen=open_url)))
        exec(compile(ast.Module(body=funcs, type_ignores=[]), 'reviewed_readiness_functions', 'exec'), module.__dict__)
        return module, clock, calls

    def invoke(self, module):
        with patch.object(ssl, 'create_default_context', return_value=object()):
            return module.ready_health()

    def test_observed_six_second_startup_old_fails_new_succeeds(self):
        old, clock, calls = self.subject(False, available_at=6)
        with self.assertRaises(urllib.error.URLError):
            self.invoke(old)
        self.assertEqual(clock.now, 3)
        self.assertEqual(len(calls), 3)
        new, clock, calls = self.subject(True, available_at=6)
        self.assertEqual(len(self.invoke(new)), 2)
        self.assertEqual(clock.now, 6)
        self.assertEqual([call[1].startswith('https:') for call in calls[-2:]], [False, True])

    def test_immediate_ready_checks_both_endpoints_without_sleep(self):
        m, c, calls = self.subject()
        self.assertEqual(len(self.invoke(m)), 2)
        self.assertEqual(c.sleeps, [])
        self.assertEqual(len(calls), 2)

    def test_permanent_refusal_stops_at_deadline(self):
        m, c, calls = self.subject(available_at=100)
        with self.assertRaisesRegex(ValueError, 'health_deadline_exhausted'):
            self.invoke(m)
        self.assertEqual(c.now, 30)
        self.assertEqual(len(calls), 30)
        self.assertTrue(all(0 < timeout <= min(12, 30-at) for at, _, timeout in calls))

    def test_slow_requests_recompute_each_endpoint_remaining_budget(self):
        m, c, calls = self.subject()
        def slow(url, **kwargs):
            calls.append((c.now, url, kwargs['timeout']))
            c.now += kwargs['timeout']
            raise urllib.error.URLError(TimeoutError('synthetic timeout'))
        m.urllib.request.urlopen = slow
        with self.assertRaises(urllib.error.URLError):
            self.invoke(m)
        self.assertEqual(c.now, 30)
        self.assertEqual([timeout for _, _, timeout in calls], [12, 12, 4])

    def test_second_endpoint_cannot_succeed_after_deadline(self):
        m, c, calls = self.subject()
        def late(url, **kwargs):
            if url.startswith('https:'):
                c.now = 31
            return Response()
        m.urllib.request.urlopen = late
        with self.assertRaisesRegex(ValueError, 'health_deadline_exhausted'):
            self.invoke(m)
        self.assertEqual(c.sleeps, [])

    def test_second_endpoint_failure_does_not_qualify_first_health(self):
        m, c, calls = self.subject()
        def split(url, **kwargs):
            if url.startswith('https:'):
                raise urllib.error.URLError(ConnectionRefusedError())
            return Response()
        m.urllib.request.urlopen = split
        with self.assertRaisesRegex(ValueError, 'health_deadline_exhausted'):
            self.invoke(m)
        self.assertEqual(c.now, 30)

    def test_health_semantic_and_size_checks_are_retained(self):
        for raw in (b'{"status":"failed"}', b'[]', b'bad-json', b'x' * 65537):
            with self.subTest(raw_size=len(raw)):
                m, c, calls = self.subject()
                m.urllib.request.urlopen = lambda *args, **kwargs: Response(raw)
                with self.assertRaises(ValueError):
                    self.invoke(m)
                self.assertEqual(c.now, 30)

    def test_pinned_journals_show_startup_complete_after_rollback_began(self):
        evidence = json.loads((ROOT / 'sanitized_hub_evidence.json').read_bytes())
        for unit, pid in [('cloud-hub-api.service', '412418'), ('cloud-hub-api-tls.service', '412419')]:
            events = evidence['journals'][unit]['events']
            self.assertFalse(evidence['journals'][unit]['limit_reached'])
            startup = next(row['at'] for row in events if row.get('pid') == pid and row.get('event') == 'Application startup complete')
            self.assertGreater(startup, '2026-09-09T13:55:45.038723+00:00')
            self.assertFalse(any(row.get('error_classes') or row.get('event') == 'Traceback' for row in events))
        self.assertTrue(all(row['unchanged_from_preimage'] for row in evidence['startup_functions']))


if __name__ == '__main__':
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ReadinessTests))
    text = stream.getvalue()
    report = {'tests': result.testsRun, 'passed': result.wasSuccessful(),
        'failures': len(result.failures), 'errors': len(result.errors), 'deployer_base_sha256': PIN,
        'proposal_sha256': hashlib.sha256((ROOT / 'readiness_candidate.py').read_bytes()).hexdigest(),
        'real_HTTP_calls': 0, 'systemctl_calls': 0, 'Hub_writes': False,
        'scope': 'two readiness functions and exact saved startup timeline only'}
    for name, raw in [('TEST_OUTPUT.txt', text.encode()), ('tests.json', (json.dumps(report, indent=2)+'\n').encode())]:
        with (ROOT/name).open('xb') as handle:
            handle.write(raw)
    print(text)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
