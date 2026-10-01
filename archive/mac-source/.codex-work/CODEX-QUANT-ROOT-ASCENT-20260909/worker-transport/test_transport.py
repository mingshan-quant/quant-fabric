import ast
import hashlib
import http.server
import importlib.util
import json
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import qf_research_artifact_transport as transport
import local_worker_client as worker


def sha(data):
    return hashlib.sha256(data).hexdigest()


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.root = Path(self.tmp.name)
        self.dest = self.root / 'result'
        self.dest.write_bytes(b'old')
        self.jobs = []
        self.now = 0

    def tearDown(self):
        self.tmp.cleanup()

    def invoke(self, results, **kwargs):
        def run(argv, **kw):
            job = json.loads(kw['input'])
            self.jobs.append(job)
            result = results[len(self.jobs) - 1]
            if isinstance(result, Exception):
                Path(job['temporary']).write_bytes(b'part')
                raise result
            if result.get('ok'):
                Path(job['temporary']).write_bytes(result.pop('payload', b'complete'))
            else:
                Path(job['temporary']).write_bytes(b'part')
            self.now += result.pop('elapsed', 0)
            return subprocess.CompletedProcess(argv, 0, json.dumps(result), '')
        options = dict(stage='manifest', ca_file='pinned.pem', user_agent='worker/v104',
                       max_bytes=100, total_seconds=120, _run=run, _clock=lambda: self.now)
        options.update(kwargs)
        return transport.download_atomic('https://hub/api/research-artifact/a.json',
                                         self.dest, sha(b'complete'), **options)

    def clean(self):
        self.assertEqual(list(self.root.glob('*.partial')), [])

    def test_partial_timeout_then_atomic_success_identical_get(self):
        result = self.invoke([transport.failure('transport', 'socket_timeout', 'read', True),
                              {'ok': True}])
        self.assertEqual(self.dest.read_bytes(), b'complete')
        self.assertEqual(result['attempts'], 2)
        for key in ('url', 'sha256', 'max_bytes', 'ca_file', 'user_agent'):
            self.assertEqual(self.jobs[0][key], self.jobs[1][key])
        self.clean()

    def test_max_three_and_old_file_preserved(self):
        with self.assertRaises(transport.ArtifactDownloadError) as ctx:
            self.invoke([transport.failure('transport', 'socket_timeout', 'read', True)] * 3)
        self.assertEqual(ctx.exception.detail['attempts'], 3)
        self.assertEqual(self.dest.read_bytes(), b'old')
        self.clean()

    def test_shared_total_budget(self):
        failure = transport.failure('transport', 'socket_timeout', 'read', True)
        failure['elapsed'] = 120
        with self.assertRaises(transport.ArtifactDownloadError):
            self.invoke([failure])
        self.assertEqual(len(self.jobs), 1)

    def test_success_after_deadline_cannot_activate(self):
        with self.assertRaises(transport.ArtifactDownloadError):
            self.invoke([{'ok': True, 'elapsed': 121}])
        self.assertEqual(self.dest.read_bytes(), b'old')

    def test_subprocess_timeout_is_retryable_and_clean(self):
        self.invoke([subprocess.TimeoutExpired('secret://do-not-print', 45), {'ok': True}])
        self.clean()

    def test_hash_mismatch_never_retries(self):
        with self.assertRaises(transport.ArtifactDownloadError) as ctx:
            self.invoke([{'ok': True, 'payload': b'wrong'}])
        self.assertEqual(ctx.exception.detail['family'], 'integrity')
        self.assertEqual(len(self.jobs), 1)
        self.assertEqual(self.dest.read_bytes(), b'old')
        self.clean()

    def test_parent_size_check_no_retry(self):
        with self.assertRaises(transport.ArtifactDownloadError):
            self.invoke([{'ok': True}], max_bytes=2)
        self.assertEqual(len(self.jobs), 1)
        self.clean()

    def test_http_and_tls_policy_redacted(self):
        for code in (500, 502, 503, 504, 400, 401, 403, 404, 429, 302):
            result = transport.classify(HTTPError('https://secret', code, 'token=SECRET', {}, None), 'open')
            self.assertEqual(result['transient'], code in transport.RETRY_HTTP)
            self.assertNotIn('SECRET', json.dumps(result))
        self.assertFalse(transport.classify(ssl.SSLError('SECRET'), 'read')['transient'])
        self.assertFalse(transport.classify(ValueError('SECRET'), 'read')['transient'])

    def test_child_strict_limit_truncation_and_hash(self):
        for payload, length, maximum, expected in (
            (b'complete', '8', 8, 'ok'), (b'complete', '8', 7, 'byte_limit_or_length_invalid'),
            (b'complete', None, 7, 'byte_limit_exceeded'),
            (b'part', '8', 8, 'body_truncated'), (b'wrong', '5', 8, 'sha256_mismatch')):
            response = Mock()
            response.__enter__ = Mock(return_value=response)
            response.__exit__ = Mock(return_value=False)
            response.status = 200
            response.geturl.return_value = 'https://hub/artifact'
            response.headers = {} if length is None else {'Content-Length': length}
            response.read1.side_effect = [payload, b'']
            temporary = self.root / ('child-' + expected)
            job = dict(url='https://hub/artifact', ca_file='pinned', user_agent='test',
                       attempt_seconds=1, max_bytes=maximum, temporary=str(temporary),
                       sha256=sha(b'complete'))
            with patch.object(transport.ssl, 'create_default_context'), patch.object(
                    transport, 'build_opener') as opener:
                opener.return_value.open.return_value = response
                actual = transport.fetch_once(job)
            self.assertEqual('ok' if actual.get('ok') else actual['code'], expected)

    def test_generic_download_and_economic_gate_ast_unchanged(self):
        def functions(path):
            tree = ast.parse(path.read_text())
            return {node.name: ast.dump(node, include_attributes=False)
                    for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
        old = functions(ROOT.parent / 'worker-candidate/local_worker_client.py')
        new = functions(ROOT / 'local_worker_client.py')
        for name in ('_download_url_to_file', '_decision_from_structured_backtest'):
            self.assertEqual(old[name], new[name])
        self.assertEqual(worker.VERSION, '1.1.23.104')

    def test_real_child_hard_budget_reaped(self):
        started = time.monotonic()
        def stall(argv, **kw):
            return subprocess.run([sys.executable, '-c', 'import time;time.sleep(10)'], **kw)
        with self.assertRaises(transport.ArtifactDownloadError):
            transport.download_atomic('https://hub/artifact', self.dest, sha(b'complete'),
                                      stage='manifest', ca_file='unused', user_agent='test',
                                      max_bytes=100, total_seconds=.15, _run=stall)
        self.assertLess(time.monotonic() - started, 1.5)
        self.clean()

    def test_real_pinned_tls_partial_then_success(self):
        key, cert = self.root / 'synthetic.key', self.root / 'synthetic.pem'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                        '-keyout', str(key), '-out', str(cert), '-days', '1',
                        '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost'],
                       capture_output=True, check=True, timeout=10)
        requests = []
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append((self.command, self.path, dict(self.headers)))
                self.send_response(200)
                self.send_header('Content-Length', '8')
                self.end_headers()
                self.wfile.write(b'part' if len(requests) == 1 else b'complete')
                self.wfile.flush()
                self.close_connection = True
            def log_message(self, *args):
                pass
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        class Server(http.server.ThreadingHTTPServer):
            def get_request(self):
                connection, address = self.socket.accept()
                connection.settimeout(2)
                return context.wrap_socket(connection, server_side=True), address
        server = Server(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = transport.download_atomic(
                'https://localhost:%d/artifact' % server.server_port,
                self.dest, sha(b'complete'), stage='manifest', ca_file=str(cert),
                user_agent='test/v104', max_bytes=8, total_seconds=5)
            self.assertEqual(result['attempts'], 2)
            self.assertEqual(requests[0], requests[1])
            self.assertEqual(self.dest.read_bytes(), b'complete')
            self.clean()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


class PipelineTests(unittest.TestCase):
    def test_failure_contract_matches_main_and_preserves_first_cause(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            instance = worker.LocalWorker.__new__(worker.LocalWorker)
            instance.work_dir = Path(tmp)
            instance.api_url = 'https://hub'
            instance.node_id = 'local-01'
            instance.client = Mock(ca_file='pinned.pem')
            identity = {'candidate_id': 'synthetic-only'}
            spec = dict(source_mode='hub_prepared_offline', artifact_id='test-artifact',
                        artifact_version='1', research_identity=identity,
                        bundle_url='https://hub/api/research-artifact/qf_research_artifact_test.zip',
                        manifest_url='https://hub/api/research-artifact/qf_research_artifact_test.json',
                        bundle_sha256='a'*64, manifest_sha256='b'*64)
            params = dict(identity, research_input_artifact=spec, required_components=['ohlcv'],
                          require_trade_cashflows=True)
            detail = dict(transport.failure('transport', 'socket_timeout', 'read', True), attempts=3)
            instance._freqtrade_layout = Mock(side_effect=AssertionError('must stop before layout'))
            instance._run_process = Mock(side_effect=AssertionError('must not execute'))
            with patch.object(transport, 'download_atomic', side_effect=transport.ArtifactDownloadError(detail)):
                evidence = instance._run_structured_backtest('synthetic-only', params)
            self.assertEqual(evidence['failure_reason'], 'research_input_artifact_invalid')
            self.assertEqual(evidence['structured_backtest_result'], {})
            self.assertFalse(any(v for k, v in evidence['promotion_decision'].items() if k != 'decision_reason'))
            module_spec = importlib.util.spec_from_file_location('recovery', ROOT.parent / 'candidate/research_program_recovery.py')
            recovery = importlib.util.module_from_spec(module_spec)
            module_spec.loader.exec_module(recovery)
            self.assertTrue(recovery.pre_execution_transport_failure(evidence))
            artifact = evidence['research_input_artifact']
            self.assertEqual(artifact['transport_failure']['error_code'], 'read_timeout')
            self.assertEqual(artifact['errors'], ['artifact_transport_retry_exhausted'])
            for family, code in [('integrity', 'sha256_mismatch'), ('policy', 'http_403')]:
                detail = transport.failure(family, code, 'hash')
                with patch.object(transport, 'download_atomic', side_effect=transport.ArtifactDownloadError(detail)):
                    rejected = instance._run_structured_backtest('synthetic-only', params)
                self.assertFalse(recovery.pre_execution_transport_failure(rejected))


if __name__ == '__main__':
    unittest.main(verbosity=2)
