"""Network-free old/new API counterfactual with actual ASGI and private reader."""
import ast
import asyncio
from datetime import datetime, timezone
import hashlib
import hmac
import importlib.metadata
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
from typing import Optional
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
from fastapi import FastAPI, Depends, Header, HTTPException
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware
import anyio
import httpx
import starlette.responses
import fastapi.routing
import fastapi.dependencies.utils

HERE = Path(__file__).resolve().parent
N = HERE.parent
OLD = N.parent / 'live-preflight-20260913/hub/candidate/06_services/cloud-hub-api/main.py'
NEW = N / 'source/06_services/cloud-hub-api/main.py'
HELPER = N / 'source/10_scripts/private_paired_artifact.py'
FACTS = N / 'transport-facts.json'
PROOF = []


def identity(path):
    return {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'bytes': path.stat().st_size}


def network_free(event, args):
    if event in {'socket.connect', 'socket.bind', 'subprocess.Popen', 'os.system', 'urllib.Request'}:
        raise RuntimeError('network/external execution forbidden in server-sidecar')
    if event == 'open':
        path, mode, flags = args
        writing = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
        if writing and isinstance(path, (str, bytes, os.PathLike)):
            assert Path(os.fsdecode(path)).resolve().is_relative_to(HERE), 'outside isolated sidecar'


def functions(path):
    return {n.name: n for n in ast.parse(path.read_bytes()).body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


SELECTED = {'worker_credential_registry', 'active_worker_nodes', 'derive_node_bound_token', 'credential_id',
            'verify_token', 'auth_required', 'require_node_auth', 'private_research_artifact_download'}


class Counterfactual(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='synthetic-', dir=HERE)
        self.root = Path(self.tmp.name)
        self.token = 'SYNTHETIC-LOCAL-TEST-NOT-A-CREDENTIAL'
        prefix, suffix = b'{"synthetic":true,"padding":"', b'"}'
        self.raw = prefix + b'x' * (268972 - len(prefix) - len(suffix)) + suffix
        digest = hashlib.sha256(self.raw).hexdigest()
        self.filename = 'qf_research_artifact_' + digest + '.json'
        pins = {name: 'a' * 64 for name in ('bundle_sha256', 'spec_sha256', 'schedule_sha256',
                'cost_spec_sha256', 'semantic_sha256', 'lineage_sha256')}
        pins.update(bundle_sha256=digest, research_id='synthetic-no-economic-lineage', consumer_node='local-01')
        manifest = {'schema': 'qf_private_paired_artifact_v1', 'artifact_type': 'research_paired_calibration_input',
                    'filename': self.filename, 'sha256': digest, 'bytes': len(self.raw), 'pins': pins}
        raw_manifest = json.dumps(manifest, sort_keys=True).encode()
        self.revision = hashlib.sha256(raw_manifest).hexdigest()
        self.directory = self.root / 'artifacts/private' / self.revision
        self.directory.mkdir(parents=True)
        (self.directory / 'manifest.json').write_bytes(raw_manifest)
        (self.directory / self.filename).write_bytes(self.raw)
        self.registry = self.root / 'synthetic-registry.json'
        self.registry.write_text(json.dumps({'nodes': {'local-01': {'status': 'active',
            'token_sha256': hashlib.sha256(self.token.encode()).hexdigest(), 'credential_id': 'synthetic'}}}))
        self.topology = self.root / 'synthetic-topology.json'
        self.topology.write_text(json.dumps({'active_worker_nodes': ['local-01']}))
        spec = importlib.util.spec_from_file_location('private_paired_artifact', HELPER)
        self.reader = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.reader)
        self.modules = patch.dict(sys.modules, private_paired_artifact=self.reader)
        self.modules.start()
        self.path = '/api/research-artifact/private/' + self.revision + '/' + self.filename

    async def asyncTearDown(self):
        self.modules.stop()
        self.tmp.cleanup()

    def application(self, source):
        app = FastAPI()
        app.add_middleware(CORSMiddleware, allow_origins=['*'], allow_credentials=True,
                           allow_methods=['*'], allow_headers=['*'])
        ns = {'app': app, 'Depends': Depends, 'Header': Header, 'HTTPException': HTTPException,
              'Response': Response, 'Optional': Optional, 'hashlib': hashlib, 'hmac': hmac,
              'json': json, 'Path': Path, 're': re, 'WORKER_API_TOKEN': 'synthetic-admin-not-used',
              'WORKER_BOOTSTRAP_TOKEN_ACCEPT': False, 'WORKER_BOOTSTRAP_TOKEN': None,
              'WORKER_DERIVED_NODE_TOKEN_ACCEPT': False, 'WORKER_NODE_IDS': {'local-01'},
              'WORKER_NODE_CREDENTIALS': self.registry, 'TOPOLOGY_POLICY': self.topology,
              '_WORKER_CREDENTIAL_CACHE': {}, '_WORKER_CREDENTIAL_CACHE_STAT': None,
              'RESEARCH_ARTIFACT_DIR': self.root / 'artifacts'}
        tree = ast.parse(source.read_bytes())
        selected = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in SELECTED]
        assert len(selected) == len(SELECTED)
        exec(compile(ast.Module(body=selected, type_ignores=[]), str(source), 'exec'), ns)
        return app, ns

    async def get(self, app, token=True):
        headers = {'Authorization': 'Bearer ' + self.token} if token else {}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://isolated.invalid') as client:
            return await client.get(self.path, headers=headers)

    async def test_exact_source_delta_not_private_or_auth_code(self):
        a, b = functions(OLD), functions(NEW)
        changed = sorted(name for name in a.keys() & b.keys() if ast.dump(a[name]) != ast.dump(b[name]))
        self.assertEqual(changed, ['claim_task_atomically'])
        self.assertEqual(set(b) - set(a), {'paired_claim_rejection_diagnostic'})
        for name in SELECTED:
            self.assertEqual(ast.dump(a[name]), ast.dump(b[name]))
        self.assertIsInstance(b['private_research_artifact_download'], ast.FunctionDef)
        self.assertNotIsInstance(b['private_research_artifact_download'], ast.AsyncFunctionDef)
        PROOF.append({'case': self.id(), 'changed_functions': changed,
                      'unchanged_private_auth_dependency_functions': sorted(SELECTED)})

    async def test_old_and_final_authenticated_full_body_hash_length_equal(self):
        outputs = []
        for source in (OLD, NEW):
            app, _ = self.application(source)
            started = time.perf_counter()
            response = await self.get(app)
            elapsed = time.perf_counter() - started
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content, self.raw)
            self.assertEqual(int(response.headers['content-length']), len(self.raw))
            self.assertEqual(response.headers['x-content-sha256'], hashlib.sha256(self.raw).hexdigest())
            self.assertEqual(response.headers['cache-control'], 'private, no-store')
            outputs.append((response.content, dict(response.headers)))
            PROOF.append({'case': self.id(), 'source_sha256': identity(source)['sha256'],
                          'bytes': len(response.content), 'elapsed_seconds': elapsed,
                          'fixture': 'SYNTHETIC_268972_BYTES_NOT_REAL_INPUT', 'scope': 'IN_PROCESS_ASGI_NOT_NETWORK'})
        self.assertEqual(outputs[0], outputs[1])

    async def test_401_never_enters_private_reader(self):
        for source in (OLD, NEW):
            app, _ = self.application(source)
            with patch.object(self.reader, 'read_private', side_effect=AssertionError('must not read')):
                response = await self.get(app, token=False)
                self.assertEqual(response.status_code, 401)

    async def test_wrong_receiver_and_mutation_reject_before_200(self):
        for source in (OLD, NEW):
            app, _ = self.application(source)
            with patch.object(self.reader, 'read_private', side_effect=self.reader.PrivateArtifactError('private_receiver')):
                response = await self.get(app)
                self.assertEqual(response.status_code, 404)
                self.assertNotIn('private_receiver', response.text)
        (self.directory / self.filename).write_bytes(self.raw[:-1] + b'X')
        for source in (OLD, NEW):
            app, _ = self.application(source)
            self.assertEqual((await self.get(app)).status_code, 404)

    async def test_response_start_200_is_not_body_completion(self):
        for source in (OLD, NEW):
            _, ns = self.application(source)
            response = ns['private_research_artifact_download'](self.revision, self.filename,
                         {'authenticated': True, 'scope': 'node_bound', 'node_id': 'local-01'})
            frames = []
            async def send(message):
                if message['type'] == 'http.response.start':
                    frames.append({'type': message['type'], 'status': message['status']})
                else:
                    self.assertEqual(message['body'], self.raw)
                    raise TimeoutError('synthetic ASGI send stall, not a real socket')
            with self.assertRaises(TimeoutError):
                await response({'type': 'http', 'method': 'GET'}, lambda: None, send)
            self.assertEqual(frames, [{'type': 'http.response.start', 'status': 200}])
            PROOF.append({'case': self.id(), 'source_sha256': identity(source)['sha256'],
                          'start_200_observed': True, 'body_send_completed': False,
                          'injected': True, 'incident_root_cause_proven': False})

    async def test_response_single_body_complete_is_distinct_evidence(self):
        for source in (OLD, NEW):
            _, ns = self.application(source)
            response = ns['private_research_artifact_download'](self.revision, self.filename,
                         {'authenticated': True, 'scope': 'node_bound', 'node_id': 'local-01'})
            frames = []
            async def send(message):
                frames.append(message)
            await response({'type': 'http', 'method': 'GET'}, lambda: None, send)
            self.assertEqual([f['type'] for f in frames], ['http.response.start', 'http.response.body'])
            self.assertEqual(frames[-1]['body'], self.raw)
            self.assertFalse(frames[-1].get('more_body', False))

    async def test_sync_private_reader_does_not_block_event_loop(self):
        loop_thread = threading.get_ident()
        for source in (OLD, NEW):
            app, _ = self.application(source)
            entered, release = threading.Event(), threading.Event()
            actual = self.reader.read_private
            threads = []
            def blocked(*args, **kwargs):
                threads.append(threading.get_ident()); entered.set()
                if not release.wait(1.0):
                    raise RuntimeError('bounded synthetic blocker not released')
                return actual(*args, **kwargs)
            with patch.object(self.reader, 'read_private', blocked):
                task = asyncio.create_task(self.get(app))
                try:
                    async with asyncio.timeout(1.5):
                        while not entered.is_set():
                            await asyncio.sleep(.001)
                        ticks = 0
                        for _ in range(5):
                            await asyncio.sleep(.002); ticks += 1
                        self.assertFalse(task.done())
                        self.assertNotEqual(threads[0], loop_thread)
                finally:
                    release.set()
                self.assertEqual((await task).status_code, 200)
            PROOF.append({'case': self.id(), 'source_sha256': identity(source)['sha256'],
                          'loop_ticks_during_block': ticks, 'reader_in_worker_thread': True,
                          'injected_file_delay': True})

    async def test_shared_threadpool_queue_reproducible_on_both_versions(self):
        limiter = anyio.to_thread.current_default_thread_limiter()
        initial_tokens = limiter.total_tokens
        for source in (OLD, NEW):
            app, _ = self.application(source)
            entered, release = threading.Event(), threading.Event()
            def occupy():
                entered.set()
                if not release.wait(1.0):
                    raise RuntimeError('bounded synthetic pool blocker')
            limiter.total_tokens = 1
            occupied = asyncio.create_task(anyio.to_thread.run_sync(occupy))
            request = None
            try:
                async with asyncio.timeout(1.5):
                    while not entered.is_set():
                        await asyncio.sleep(.001)
                    request = asyncio.create_task(self.get(app))
                    await asyncio.sleep(.03)
                    self.assertFalse(request.done())
                    self.assertEqual(limiter.borrowed_tokens, 1)
                    release.set()
                    await occupied
                    self.assertEqual((await request).status_code, 200)
                PROOF.append({'case': self.id(), 'source_sha256': identity(source)['sha256'],
                              'injected_capacity': 1, 'local_default_capacity': initial_tokens,
                              'queued_until_capacity_released': True, 'hub_starvation_proven': False})
            finally:
                release.set()
                await occupied
                if request is not None:
                    await request
                limiter.total_tokens = initial_tokens


if __name__ == '__main__':
    sys.addaudithook(network_free)
    sources = [OLD, NEW, HELPER, FACTS, N / 'OWNER_CONTINUATION.txt', Path(__file__).resolve()]
    before = [identity(path) for path in sources]
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Counterfactual))
    versions = {name: importlib.metadata.version(name) for name in ('fastapi', 'starlette', 'anyio', 'httpx')}
    libraries = [identity(Path(module.__file__)) for module in (starlette.responses, fastapi.routing, fastapi.dependencies.utils)]
    receipt = {'at': datetime.now(timezone.utc).isoformat(), 'tests': result.testsRun,
        'pass': result.wasSuccessful(), 'failures': len(result.failures), 'errors': len(result.errors),
        'raw_output': stream.getvalue(), 'proof': PROOF, 'source_identities': before,
        'source_unchanged': before == [identity(path) for path in sources],
        'local_library_versions_not_hub_attestation': versions, 'library_sources': libraries,
        'network_calls': 0, 'hub_writes': False, 'protected_credentials_read': False,
        'production_dispatch': False, 'independent_acceptance': False,
        'limits': ['No TLS/proxy/real Worker transport exercised', 'No production load or threadpool telemetry',
                   'Synthetic bytes same length as actual input; not actual research artifact',
                   'No claim that ASGI send completion means peer receipt']}
    path = HERE / ('test-receipt-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    with path.open('x') as out:
        json.dump(receipt, out, indent=2)
    print(stream.getvalue()); print(json.dumps(identity(path)))
    raise SystemExit(0 if receipt['pass'] and receipt['source_unchanged'] else 1)
