"""Offline tests: fake HTTP/socket/clock, real temporary file hash/activation.

No network, Windows access, research input or economic evaluation is used.
"""
import ast
from contextlib import ExitStack
import errno
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import socket
import ssl
import subprocess
import tempfile
import types
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('tested_transport', HERE / 'candidate/qf_research_artifact_transport.py')
t = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t)
DATA = b'offline-no-economic-fixture' * 11000
SHA = hashlib.sha256(DATA).hexdigest()
URL = 'https://hub.invalid:18080/api/research-artifact/private/' + 'b' * 64 + '/qf_research_artifact_' + SHA + '.json'
ORIGIN = 'https://hub.invalid:18080'
SECRET = 'never-export-this-credential'


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def add(self, seconds):
        self.now += seconds


class Response:
    status = 200

    def __init__(self, clock, data=DATA, headers=None, fail_at=None):
        self.clock, self.data, self.offset, self.fail_at = clock, data, 0, fail_at
        self.headers = {'Content-Length': str(len(data))} if headers is None else headers
        self.timeouts = []
        self.fp = types.SimpleNamespace(raw=types.SimpleNamespace(_sock=self))

    def settimeout(self, value):
        self.timeouts.append(value)

    def geturl(self):
        return URL

    def isclosed(self):
        return False

    def read1(self, count):
        self.clock.add(0.25)
        if self.fail_at is not None and self.offset >= self.fail_at:
            self.clock.add(30)
            raise socket.timeout(SECRET)
        data = self.data[self.offset:self.offset + count]
        self.offset += len(data)
        return data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class OfflineTransport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.clock = Clock()
        self.job = dict(url=URL, temporary=str(self.root / 'child.partial'), sha256=SHA,
                        ca_file='CA_PATH_MUST_NOT_LEAK', user_agent='fixture', max_bytes=len(DATA),
                        attempt_seconds=45, authorization='Bearer ' + SECRET, auth_origin=ORIGIN)

    def child(self, response=None, open_error=None, job=None, prepare_delay=0):
        response = response or Response(self.clock)
        def open_(req, timeout):
            self.assertEqual(req.get_header('Authorization'), 'Bearer ' + SECRET)
            self.assertLessEqual(timeout, 30)
            self.clock.add(2)
            if open_error:
                raise open_error
            return response
        def context(**kw):
            self.clock.add(prepare_delay)
            return object()
        with patch.object(t.ssl, 'create_default_context', side_effect=context), \
             patch.object(t, 'HTTPSHandler'), \
             patch.object(t, 'build_opener', return_value=types.SimpleNamespace(open=open_)), \
             patch.object(t.time, 'monotonic', self.clock):
            return t.fetch_once(job or self.job)

    def parent(self, run, **kwargs):
        options = dict(stage='manifest', ca_file='fixture', user_agent='fixture', max_bytes=len(DATA),
                       total_seconds=180, authorization='Bearer ' + SECRET, auth_origin=ORIGIN,
                       _run=run, _clock=self.clock)
        options.update(kwargs)
        return t.download_atomic(URL, self.root / 'input.json', SHA, **options)

    def child_run(self, response=None, error=None):
        def run(command, **kwargs):
            self.assertNotIn(SECRET, ' '.join(command))
            job = json.loads(kwargs['input'])
            self.assertLessEqual(kwargs['timeout'], 45)
            result = self.child(response, error, job)
            return types.SimpleNamespace(returncode=0, stdout=json.dumps(result))
        return run

    def assert_clean(self, value):
        raw = json.dumps(value)
        for secret in (SECRET, URL, 'CA_PATH_MUST_NOT_LEAK', 'private/path/secret'):
            self.assertNotIn(secret, raw)

    def test_complete_child_and_parent_rehash_activate(self):
        response = Response(self.clock, headers={'Content-Length': str(len(DATA)),
            'X-QF-API-Source-SHA256': 'a' * 64, 'X-QF-Transfer-ID': 'd' * 32,
            'X-Content-SHA256': SHA,
            'Set-Cookie': SECRET, 'X-Debug': SECRET})
        result = self.parent(self.child_run(response))
        self.assertEqual((self.root / 'input.json').read_bytes(), DATA)
        self.assertEqual(result['sha256'], SHA)
        self.assertEqual(result['attempts'], 1)
        obs = result['events'][0]['observation']
        self.assertEqual(obs['bytes_received'], len(DATA))
        self.assertEqual(obs['bytes_written'], len(DATA))
        self.assertEqual(obs['http_status'], 200)
        self.assertEqual(obs['phase_seconds']['open'], 2)
        self.assertGreater(obs['phase_seconds']['read'], 0)
        self.assertTrue(obs['integrity_verified'] and obs['fsync_completed'])
        self.assertEqual(obs['api_source_sha256'], 'a' * 64)
        self.assertEqual(obs['transfer_id'], 'd' * 32)
        self.assertEqual(obs['content_sha256'], SHA)
        self.assertFalse(result['cache_hit'])
        self.assertGreater(result['elapsed_seconds'], 2)
        self.assert_clean(result)

    def test_open_timeout_is_not_body_timeout(self):
        result = self.child(open_error=socket.timeout(SECRET))
        obs = result['observation']
        self.assertEqual((result['code'], result['phase']), ('socket_timeout', 'open'))
        self.assertFalse(obs['response_headers_received'])
        self.assertIsNone(obs['http_status'])
        self.assertEqual(obs['bytes_received'], 0)
        self.assertEqual(obs['phase_seconds']['open'], 2)
        self.assert_clean(result)

    def test_partial_body_timeout_has_exact_read_bytes(self):
        result = self.child(Response(self.clock, fail_at=t.CHUNK))
        obs = result['observation']
        self.assertEqual(result['phase'], 'read')
        self.assertEqual(obs['bytes_received'], t.CHUNK)
        self.assertEqual(obs['bytes_written'], t.CHUNK)
        self.assertEqual(obs['http_status'], 200)
        self.assertFalse(obs['response_complete'] or obs['integrity_verified'])
        self.assertGreaterEqual(obs['phase_seconds']['read'], 30)
        self.assert_clean(result)

    def test_truncated_content_length(self):
        result = self.child(Response(self.clock, DATA[:500], {'Content-Length': str(len(DATA))}))
        self.assertEqual(result['code'], 'body_truncated')
        self.assertEqual(result['observation']['bytes_received'], 500)
        self.assertFalse(result['observation']['integrity_verified'])

    def test_bad_hash_never_activates_or_retries(self):
        calls = []
        def run(*args, **kw):
            calls.append(1)
            return self.child_run(Response(self.clock, b'x' * len(DATA)))(*args, **kw)
        with self.assertRaises(t.ArtifactDownloadError) as cm:
            self.parent(run)
        self.assertEqual(cm.exception.detail['code'], 'sha256_mismatch')
        self.assertEqual(len(calls), 1)
        self.assertFalse((self.root / 'input.json').exists())
        self.assertFalse(list(self.root.glob('*.partial')))

    def test_parent_rehash_rejects_mutated_child_file(self):
        def run(command, **kw):
            job = json.loads(kw['input'])
            Path(job['temporary']).write_bytes(b'x' * len(DATA))
            return types.SimpleNamespace(returncode=0, stdout=json.dumps({'ok': True, 'phase': 'verified', 'bytes': len(DATA)}))
        with self.assertRaises(t.ArtifactDownloadError) as cm:
            self.parent(run)
        self.assertEqual(cm.exception.detail['code'], 'sha256_mismatch')
        self.assertFalse((self.root / 'input.json').exists())

    def test_hard_timeout_is_unknown_not_zero_bytes(self):
        calls = []
        def run(command, **kw):
            calls.append(kw['timeout'])
            self.clock.add(kw['timeout'])
            raise subprocess.TimeoutExpired(command, kw['timeout'], output=SECRET, stderr=SECRET)
        with self.assertRaises(t.ArtifactDownloadError) as cm:
            self.parent(run, total_seconds=50)
        self.assertEqual(calls, [45, 5])
        events = cm.exception.detail['events']
        self.assertTrue(all(x['observation'] is None for x in events))
        self.assertTrue(all(not x['child_observation_available'] for x in events))
        self.assertEqual(events[-1]['attempt_elapsed_seconds'], 5)
        self.assertEqual(cm.exception.detail['elapsed_seconds'], 50)
        self.assert_clean(cm.exception.detail)

    def test_existing_three_get_limit_not_increased(self):
        calls = []
        def run(command, **kw):
            calls.append(kw['timeout']); self.clock.add(30)
            return types.SimpleNamespace(returncode=0, stdout=json.dumps(t.failure('transport', 'socket_timeout', 'open', True)))
        with self.assertRaises(t.ArtifactDownloadError) as cm:
            self.parent(run)
        self.assertEqual(calls, [45, 45, 45])
        self.assertEqual(cm.exception.detail['attempts'], 3)
        self.assertEqual(cm.exception.detail['elapsed_seconds'], 90)

    def test_observer_consumes_total_budget_no_late_spawn(self):
        def observe(event):
            self.clock.add(20)
        with self.assertRaises(t.ArtifactDownloadError) as cm:
            self.parent(lambda *a, **k: self.fail('late spawn'), total_seconds=10, observe=observe)
        self.assertEqual(cm.exception.detail['attempts'], 0)

    def test_prepare_consumes_child_budget(self):
        result = self.child(prepare_delay=50)
        self.assertEqual(result['code'], 'attempt_deadline_exceeded')
        self.assertFalse(result['observation']['response_headers_received'])
        self.assertEqual(result['observation']['phase'], 'prepare')

    def test_internal_body_deadline_not_reported_as_socket_timeout(self):
        result = self.child(job=dict(self.job, attempt_seconds=2))
        self.assertEqual(result['code'], 'attempt_deadline_exceeded')
        self.assertEqual(result['phase'], 'read')
        self.assertTrue(result['observation']['response_headers_received'])
        self.assertEqual(result['observation']['bytes_received'], 0)

    def test_remaining_socket_timeout_shrinks(self):
        response = Response(self.clock)
        job = dict(self.job, attempt_seconds=4)
        result = self.child(response, job=job)
        self.assertTrue(result['ok'])
        self.assertTrue(all(0 < x <= 2 for x in response.timeouts))
        self.assertGreater(response.timeouts[0], response.timeouts[-1])

    def test_fsync_failure_has_complete_body_but_no_durable_success(self):
        with patch.object(t.os, 'fsync', side_effect=OSError(errno.ENOSPC, SECRET)):
            result = self.child()
        self.assertEqual(result['code'], 'local_io_no_space')
        self.assertEqual(result['observation']['phase'], 'fsync')
        self.assertTrue(result['observation']['integrity_verified'])
        self.assertFalse(result['observation']['fsync_completed'])
        self.assert_clean(result)

    def test_http401_and_redirect_do_not_retry(self):
        for status in (401, 403, 302):
            with self.subTest(status=status):
                result = self.child(open_error=HTTPError(URL, status, SECRET, {}, None))
                self.assertEqual(result['code'], 'http_' + str(status))
                self.assertFalse(result['transient'])
                self.assertTrue(result['observation']['response_headers_received'])
                self.assertEqual(result['observation']['http_status'], status)
                self.assert_clean(result)
        self.assertIsNone(t.NoRedirect().redirect_request(None, None, 302, SECRET, {}, 'https://evil.invalid'))

    def test_tls_failure_is_not_api_causation(self):
        result = self.child(open_error=ssl.SSLError(SECRET))
        self.assertEqual(result['code'], 'tls_verification_or_protocol_failed')
        self.assertFalse(result['transient'])
        self.assertFalse(result['observation']['response_headers_received'])

    def test_length_encoding_and_limit_fail_closed(self):
        for headers, code in (({'Content-Length': SECRET}, 'byte_limit_or_length_invalid'),
                              ({'Content-Length': str(len(DATA)+1)}, 'byte_limit_or_length_invalid'),
                              ({'Content-Encoding': SECRET}, 'content_encoding_not_identity')):
            with self.subTest(headers=tuple(headers)):
                result = self.child(Response(self.clock, headers=headers))
                self.assertEqual(result['code'], code)
                self.assertFalse(result['transient'])
                self.assert_clean(result)

    def test_no_length_still_requires_full_hash(self):
        result = self.child(Response(self.clock, headers={}))
        self.assertTrue(result['ok'])
        self.assertEqual(result['observation']['content_length_state'], 'absent')

    def test_byte_limit_overrun_records_received_not_written(self):
        result = self.child(Response(self.clock, DATA+b'x', {}))
        self.assertEqual(result['code'], 'byte_limit_exceeded')
        obs = result['observation']
        self.assertEqual(obs['bytes_received'], len(DATA)+1)
        self.assertLess(obs['bytes_written'], obs['bytes_received'])

    def test_malformed_child_json_types_are_bounded_failures(self):
        for raw in ('[]', 'null', '1', '"'+SECRET+'"', '{', '{"ok":true,"phase":"verified","bytes":true}'):
            with self.subTest(raw_type=raw[:1]):
                with self.assertRaises(t.ArtifactDownloadError) as cm:
                    self.parent(lambda *a, **k: types.SimpleNamespace(returncode=0, stdout=raw))
                self.assertEqual(cm.exception.detail['code'], 'download_child_result_invalid')
                self.assert_clean(cm.exception.detail)

    def test_invalid_budgets_no_spawn(self):
        for value in (True, 0, -1, float('nan'), float('inf')):
            with self.subTest(value=str(value)):
                with self.assertRaises(t.ArtifactDownloadError):
                    self.parent(lambda *a, **k: self.fail('invalid budget spawn'), total_seconds=value)

    def test_private_origin_and_missing_auth_no_spawn(self):
        for args in ({'authorization': None}, {'auth_origin': 'https://evil.invalid'}):
            with self.assertRaises(t.ArtifactDownloadError) as cm:
                self.parent(lambda *a, **k: self.fail('credential path escaped'), **args)
            self.assertEqual(cm.exception.detail['code'], 'private_auth_contract_invalid')

    def test_hash_header_is_not_arbitrary_text_or_credential(self):
        secret_hash = 'e' * 64
        job = dict(self.job, authorization='Bearer ' + secret_hash)
        response = Response(self.clock, headers={'Content-Length': str(len(DATA)),
            'X-QF-API-Source-SHA256': SECRET, 'X-Content-SHA256': secret_hash,
            'X-QF-Transfer-ID': SECRET})
        # Exercise actual fetch sanitization without weakening request auth.
        with patch.object(t.ssl, 'create_default_context', return_value=object()), \
             patch.object(t, 'HTTPSHandler'), patch.object(t.time, 'monotonic', self.clock), \
             patch.object(t, 'build_opener', return_value=types.SimpleNamespace(open=lambda *a, **k: response)):
            result = t.fetch_once(job)
        self.assertIsNone(result['observation']['api_source_sha256'])
        self.assertIsNone(result['observation']['content_sha256'])
        self.assertIsNone(result['observation']['transfer_id'])
        self.assertNotIn(secret_hash, json.dumps(result))
        self.assert_clean(result)

    def test_failure_projection_omits_extra_nested_strings(self):
        malicious = {'phase': SECRET, 'url': URL, 'headers': {'Authorization': SECRET},
            'events': [{'stage': 'manifest', 'phase': 'read', 'exception': SECRET,
                        'observation': {'schema': 'qf_artifact_attempt_observation_v1',
                            'bytes_received': 7, 'phase': 'read', 'headers': SECRET,
                            'phase_seconds': {'read': 3, 'extra': SECRET}}}],
            'elapsed_seconds': 3}
        result = t.transport_diagnostic(malicious)
        self.assertIsNone(result['phase'])
        self.assertEqual(result['events'][0]['observation']['bytes_received'], 7)
        self.assert_clean(result)

    def test_os_numbers_survive_top_and_events_only_when_bounded(self):
        for number, native in ((0,0), (110,10060), (4095,65535)):
            detail = dict(t.failure('local_io','local_io_failed','write'), errno=number, winerror=native)
            child = t.child_result(json.dumps(detail),len(DATA))
            result = t.transport_diagnostic(dict(child,events=[child]))
            self.assertEqual((result['errno'],result['winerror']),(number,native))
            self.assertEqual((result['events'][0]['errno'],result['events'][0]['winerror']),(number,native))
        for invalid in (True,-1,SECRET,{},float('nan'),float('inf')):
            detail={'errno':invalid,'winerror':invalid}
            result=t.transport_diagnostic(dict(detail,events=[detail]))
            for row in (result,result['events'][0]):
                self.assertIsNone(row['errno']); self.assertIsNone(row['winerror'])
            self.assert_clean(result)
        result=t.transport_diagnostic({'errno':4096,'winerror':65536})
        self.assertIsNone(result['errno']); self.assertIsNone(result['winerror'])


class WorkerReceipt(unittest.TestCase):
    def run_preflight(self, cache=False, fail=False, quality_fail=False):
        """Actual receipt plumbing; synthetic quality stub, not governance proof."""
        tree = ast.parse((HERE/'candidate/qf_paired_worker.py').read_bytes())
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name=='execute_live_preflight')
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            root=Path(tmp)
            raw=b'{"synthetic_transport_fixture":true}'
            digest=lambda b: hashlib.sha256(b).hexdigest()
            canonical=lambda x: json.dumps(x, sort_keys=True, separators=(',', ':')).encode()
            engine=root/'synthetic_quality.py'
            engine.write_text('def validate_bundle(raw, pins, deadline_monotonic):\n    return {"events": 0, "no_economic_results_computed": True}\n')
            if quality_fail:
                engine.write_text('def validate_bundle(raw, pins, deadline_monotonic):\n    return {"events": 0, "no_economic_results_computed": False}\n')
            claim={'task_id':'fixture', 'claim_id':'fixture-claim', 'worker_generation':'fixture-gen'}
            params={'paired_live_preflight':{'max_seconds':120}}
            source={'sha256':digest(raw), 'bytes':len(raw), 'pins':{'fixture':True}, 'url':URL}
            contract={'engine_sha256':digest(engine.read_bytes())}
            identity={'worker_version':'1.1.23.117', 'runtime_source_hash':'a'*64,
                      'package_hash':'b'*64, 'manifest_identity_hash':'c'*64}
            worker=types.SimpleNamespace(client=types.SimpleNamespace(ca_file='unused', base_url=ORIGIN), node_id='local-01')
            task={'task_id':'fixture'}
            diagnostic={'task_sha256':'d'*64, 'params_sha256':digest(canonical(params))}
            validated=(claim,params,source,contract,identity,engine)
            calls=[]
            transfer={'cache_hit':False, 'mode':'DOWNLOADED_VERIFIED', 'bytes':len(raw), 'sha256':digest(raw),
                      'events':[{'observation':{'schema':'qf_artifact_attempt_observation_v1',
                                               'http_status':200,'bytes_received':len(raw)}}]}
            def download(url, dest, expected, **kw):
                calls.append(kw)
                if fail:
                    raise t.ArtifactDownloadError(dict(t.failure('transport','socket_timeout','read',True),
                        events=[{'phase':'read','attempt':1}]))
                Path(dest).write_bytes(raw)
                return transfer
            def immutable(path, value):
                data=canonical(value)
                if path.exists():
                    self.assertEqual(path.read_bytes(),data)
                else:
                    path.write_bytes(data)
                return path
            def require(ok, code):
                if not ok:
                    raise ValueError(code)
            ns=dict(sha=digest, canonical_bytes=canonical, PREFLIGHT_SCHEMA='qf_paired_live_preflight_v1',
                TASK_TYPE='research_paired_calibration', MAX_INPUT=8*1024*1024, MAX_OUTPUT=16*1024*1024,
                _phase=lambda d,p:d.update(phase=p), _custody_directory=lambda *a:root, immutable=immutable,
                input_download_auth=lambda *a:{'authorization':'Bearer '+SECRET,'auth_origin':ORIGIN},
                download_atomic=download, require=require, read_bounded=lambda p,*a:Path(p).read_bytes(),
                transport_diagnostic=t.transport_diagnostic,
                validate_live_preflight_contract=lambda *a:params, validate=lambda *a:validated,
                diagnostic_context=lambda *a:diagnostic, original_custody_snapshot=lambda *a,**kw:{'synthetic':True},
                _safe_upload=lambda *a,**kw:{'status':'stored','file_id':'synthetic'}, confirmed_upload=lambda *a:True)
            exec(compile(ast.Module(body=[fn],type_ignores=[]),'actual-preflight-function','exec'),ns)
            if cache:
                (root/'input.json').write_bytes(raw)
            if fail:
                with self.assertRaises(t.ArtifactDownloadError):
                    ns['execute_live_preflight'](worker,task,validated,diagnostic,0,lambda:1)
                self.assertFalse((root/'evidence.json').exists())
                return None,calls
            if quality_fail:
                with self.assertRaisesRegex(ValueError,'preflight_quality_scope'):
                    ns['execute_live_preflight'](worker,task,validated,diagnostic,0,lambda:1)
                return diagnostic,calls
            result=ns['execute_live_preflight'](worker,task,validated,diagnostic,0,lambda:1)
            self.assertEqual(result['status'],'success')
            self.assertFalse(result['details']['engine_started'])
            self.assertFalse(result['details']['allocation_created'])
            self.assertEqual(result['details']['metering']['execution_attempts'],0)
            self.assertFalse(any((root/name).exists() for name in ('started.json','engine-output.json','binding.json')))
            return result,calls

    def test_executed_preflight_success_preserves_download_receipt(self):
        result,calls=self.run_preflight()
        self.assertEqual(len(calls),1)
        self.assertFalse(result['details']['transport']['cache_hit'])
        self.assertEqual(result['details']['transport']['events'][0]['observation']['http_status'],200)

    def test_executed_preflight_cache_never_claims_network(self):
        result,calls=self.run_preflight(cache=True)
        self.assertEqual(calls,[])
        self.assertEqual(result['details']['transport'],
            {'mode':'EXISTING_CUSTODY_REVERIFIED_NO_REQUEST','cache_hit':True,'attempts':0})

    def test_executed_preflight_download_failure_no_false_success(self):
        result,calls=self.run_preflight(fail=True)
        self.assertIsNone(result)
        self.assertEqual(len(calls),1)

    def test_later_quality_rejection_preserves_completed_transfer(self):
        diagnostic,calls=self.run_preflight(quality_fail=True)
        self.assertEqual(len(calls),1)
        self.assertFalse(diagnostic['transport']['cache_hit'])
        self.assertEqual(diagnostic['transport']['events'][0]['observation']['http_status'],200)

    def test_identity_authority_execution_and_recovery_functions_unchanged(self):
        original=ast.parse((HERE.parent/'source/11_packages/local-worker-client_windows_v1/qf_paired_worker.py').read_bytes())
        candidate=ast.parse((HERE/'candidate/qf_paired_worker.py').read_bytes())
        names={'validate','validate_live_preflight_contract','active_claim','input_download_auth',
               'execute','recover','verify_output','process_once','_deliver'}
        def bodies(tree):
            return {n.name:ast.dump(n,include_attributes=False) for n in tree.body
                    if isinstance(n,ast.FunctionDef) and n.name in names}
        self.assertEqual(set(bodies(original)),names)
        self.assertEqual(bodies(original),bodies(candidate))

    def test_actual_error_diagnostic_preserves_safe_transport(self):
        tree = ast.parse((HERE/'candidate/qf_paired_worker.py').read_bytes())
        node = next(x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name=='error_diagnostic')
        ns = dict(re=re, SAFE_CODE=re.compile(r'[a-z][a-z0-9_]{0,95}\Z'),
                  ArtifactDownloadError=t.ArtifactDownloadError, transport_diagnostic=t.transport_diagnostic)
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'actual-worker-error-function', 'exec'), ns)
        detail = dict(t.failure('transport', 'socket_timeout', 'read', True), attempts=1,
            events=[{'phase':'read','attempt':1,'elapsed_seconds':32,
                'observation':{'schema':'qf_artifact_attempt_observation_v1','bytes_received':65536,
                               'bytes_written':65536,'phase':'read'}}], headers={'Authorization':SECRET})
        result = ns['error_diagnostic']({'phase':'private_input_download'}, t.ArtifactDownloadError(detail))
        self.assertEqual(result['check'], 'socket_timeout')
        self.assertEqual(result['transport']['events'][0]['observation']['bytes_received'], 65536)
        self.assertNotIn(SECRET, json.dumps(result))

    def test_preflight_assigns_receipt_and_includes_it_in_evidence(self):
        tree=ast.parse((HERE/'candidate/qf_paired_worker.py').read_bytes())
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='execute_live_preflight')
        self.assertTrue(any(isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='transport' for x in n.targets)
            and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name) and n.value.func.id=='download_atomic' for n in ast.walk(fn)))
        self.assertTrue(any(isinstance(n,ast.Dict) and any(isinstance(k,ast.Constant) and k.value=='transport'
            and isinstance(v,ast.Name) and v.id=='transport' for k,v in zip(n.keys,n.values)) for n in ast.walk(fn)))
        forbidden={'process_once','_execute_locked','Popen','calculate','evaluate'}
        self.assertFalse(any(isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in forbidden for n in ast.walk(fn)))


if __name__ == '__main__':
    unittest.main(verbosity=2)
