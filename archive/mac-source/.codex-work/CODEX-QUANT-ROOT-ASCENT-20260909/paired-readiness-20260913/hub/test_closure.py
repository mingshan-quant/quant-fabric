"""Actual Hub code, synthetic private input and local canonical database only."""
import ast
import asyncio
import copy
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import functools
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import resource
import signal
import sqlite3
import sys
import tempfile
import time
import unittest
import types
import uuid
from unittest.mock import patch

HUB = Path(__file__).resolve().parent
LIVE = HUB / 'live/10_scripts'
N = HUB.parent.parent / 'research-operating-20260913'
HERE = N / 'hub-paired'
MODE = os.environ.get('QF_TEST_VARIANT', 'live')
CANDIDATE = HUB / 'candidate/10_scripts'
TEMP = HUB / 'synthetic-roots'
TEMP.mkdir(exist_ok=True)
tempfile.tempdir = str(TEMP)
os.environ['QF_ROOT'] = str(TEMP / 'unbound-forbidden')
sys.path[:0] = ([str(CANDIDATE)] if MODE == 'candidate' else []) + [str(LIVE)]
import paired_research_contract as gate
import qf_paired_calibration as core
import research_program_controller as controller
import paired_program_runtime as recovery
import safe_task_ingestion as intake
import worker_dispatch_gate
import v8_canonical_kernel as kernel
import producer_attestation

def local_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

fixture_module = local_module('synthetic_engine_fixture', N / 'paired/test_paired_calibration.py')
bundle, pack, artifact = fixture_module.bundle, fixture_module.pack, fixture_module.artifact
prior_test_source = (N / 'hub-paired/test_hub_paired.py').read_text()
tree = ast.parse(prior_test_source)
fixture_nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
exec(compile(ast.Module(body=fixture_nodes, type_ignores=[]), str(N / 'hub-paired/test_hub_paired.py'), 'exec'), globals())


class FullFixture(Fixture):
    def __init__(self, root):
        super().__init__(root)
        self.db.close()
        (root / '14_ledgers/v8_canonical_core.sqlite3').unlink()
        kernel.initialize(root)
        self.db = sqlite3.connect(root / '14_ledgers/v8_canonical_core.sqlite3')
        inp = self.task['params']['paired_input']
        name = 'qf_research_artifact_synthetic.json'
        manifest = dict(schema='qf_private_paired_artifact_v1',
                        artifact_type='research_paired_calibration_input',
                        filename=name, **{k:inp[k] for k in ('sha256', 'bytes', 'pins')})
        revision = gate.sha(raw(manifest))
        folder = '11_packages/research_artifacts/private/' + revision + '/'
        self.write(folder + 'manifest.json', manifest)
        self.write(folder + name, self.bundle)
        (root / '11_packages/research_artifacts' / name).unlink()
        inp['url'] = 'https://hub.invalid/api/research-artifact/private/' + revision + '/' + name
        self.allocation['execution_intent_sha256'] = gate.digest(gate.intent(self.task, self.program['program_id']))
        self.reopen['execution_intent_sha256'] = self.allocation['execution_intent_sha256']
        self.refresh_authority()
        self.refresh_program()
        self.write('09_configs/quant_fabric_topology_v1.json', {'active_worker_nodes':['local-01']})
        self.snapshots = {
            'latest_node_state': {'workers': {'local-01': {
                'worker_version': self.identity['version'], 'package_hash': self.identity['package_hash'],
                'runtime_source_hash': self.identity['source_hash'], 'canonical_authoritative':True,
                'capabilities':[gate.CAPABILITY], 'startup_owner':'task_scheduler_worker_host',
                'timestamp':self.now.isoformat(), 'runtime_instance_id':'SYNTHETIC-RUNTIME'}}},
            'manifest': {'worker_version':self.identity['version'], 'package_hash':self.identity['package_hash'],
                         'source_hash':self.identity['source_hash'], 'capabilities':[gate.CAPABILITY]},
            'topology':{'active_worker_nodes':['local-01']}}

    def append(self, ledger, payload):
        self.seq += 1
        payload = {k:v for k,v in payload.items() if not k.startswith('_v8_')}
        receipt = kernel.submit_command('synthetic-' + str(self.seq), 'synthetic_fixture',
                    [(self.root / '14_ledgers' / ledger, payload)], root=self.root)
        return receipt['commit_seq']


class ClosureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='full-paired-')
        self.f = FullFixture(Path(self.tmp.name))
        self.stack = ExitStack()
        root = self.f.root
        for mod in (controller, intake):
            for name, value in list(vars(mod).items()):
                if isinstance(value, Path) and str(value).startswith(str(TEMP / 'unbound-forbidden')):
                    self.stack.enter_context(patch.object(mod, name, root / value.relative_to(TEMP / 'unbound-forbidden')))
        for name in ('resolve', 'build_task', 'program_runtime', 'canonical_program_rows'):
            self.stack.enter_context(patch.object(getattr(controller, name), '__defaults__', (root,)))
        self.stack.enter_context(patch.object(intake, 'evaluate_worker_dispatch', functools.partial(
            worker_dispatch_gate.evaluate_worker_dispatch, root=root, snapshots=self.f.snapshots)))

    def tearDown(self):
        self.stack.close()
        self.f.db.close()
        self.tmp.cleanup()

    def ingest(self, task):
        result = intake.ingest_tasks([task], source='SYNTHETIC-TEST-NO-REAL-GRANT',
                                    payload_label='local-synthetic-private-input', write_evidence=True)
        self.assertEqual(result['manifest']['errors'], [], result)
        self.assertTrue(result['manifest']['ingested'], result)
        self.assertTrue(all(r['ok'] for r in result['manifest']['post_write_confirmations']), result)
        tasks, _ = controller.canonical_program_rows(self.f.program, self.f.root)
        return tasks[-1]

    def test_full_private_registration_intake_claim_consumer(self):
        candidate = controller.observer_candidate()
        task = self.ingest(candidate['planned_task'])
        claim = dict(task, status='claimed', claim_id='SYNTHETIC-CLAIM',
                     worker_generation='SYNTHETIC-GEN', timestamp=self.f.now.isoformat())
        self.f.append('tasks.jsonl', claim)
        self.f.append('tasks.jsonl', dict(claim, status='completed'))
        self.f.receive(self.f.evidence(task, claim), task, claim)
        state, refs = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(state['status'], 'BUDGET_COMPLETE')
        self.assertEqual(state['charged_attempts'], 1)
        self.assertTrue(refs['paired']['development_interpretation']['recomputed'])
        self.assertFalse(refs['paired']['development_interpretation']['formal_acceptance'])
        self.assertIsNone(controller.observer_candidate())

    def test_legal_reopen_same_observed_semantic_can_admit(self):
        old = {'task_id':'SYNTHETIC-OLD-OBSERVATION', 'task_type':'freqtrade_min_backtest',
               'status':'completed','params':{'research_program_id':'SYNTHETIC-OLD-PROGRAM',
               'research_semantic_sha256':self.f.task['params']['research_semantic_sha256']}}
        self.f.append('tasks.jsonl', old)
        state, _ = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(state['status'], 'READY')
        self.ingest(controller.observer_candidate()['planned_task'])

    def test_reopen_does_not_overlap_prior_semantic_inflight(self):
        self.f.append('tasks.jsonl', {'task_id':'SYNTHETIC-OLD-ACTIVE','status':'running',
            'params':{'research_semantic_sha256':self.f.task['params']['research_semantic_sha256']}})
        state, _ = controller.program_runtime(self.f.program, self.f.root)
        self.assertNotEqual(state['status'], 'READY')
        self.assertIsNone(controller.observer_candidate())

    def test_reopen_expired_receipt_with_observed_semantic_denied(self):
        self.f.append('tasks.jsonl', {'task_id':'SYNTHETIC-OLD','status':'completed',
            'params':{'research_semantic_sha256':self.f.task['params']['research_semantic_sha256']}})
        self.f.reopen['expires_at'] = self.f.start
        self.f.refresh_authority()
        self.f.refresh_program()
        with self.assertRaisesRegex(ValueError, 'paired_legal_reopen_scope'):
            self.f.build()
        if MODE == 'live':
            self.assertIsNone(controller.observer_candidate())
        else:
            with self.assertRaises(ValueError):
                controller.observer_candidate()

    def test_reopen_never_reuses_allocation_even_with_new_program_name(self):
        self.f.append('tasks.jsonl', {'task_id':'SYNTHETIC-OTHER-ALLOCATION-USE','status':'failed',
            'params':{'research_program_id':'SYNTHETIC-OTHER',
                      'paired_execution_contract':copy.deepcopy(self.f.task['params']['paired_execution_contract'])}})
        state, _ = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(state['status'], 'ALLOCATION_ALREADY_USED')
        self.assertIsNone(controller.observer_candidate())

    def test_legacy_observed_semantic_gate_remains(self):
        program = copy.deepcopy(self.f.program)
        program['execution_task_type'] = 'freqtrade_min_backtest'
        old = {'task_id':'SYNTHETIC-OLD','status':'completed',
               'params':{'research_semantic_sha256':self.f.task['params']['research_semantic_sha256']}}
        state = controller.select_trial(program, [old], {}, self.f.now)
        self.assertEqual(state['status'], 'OBSERVED_IDENTITY_REQUIRES_SUCCESSOR')

    def test_reopen_not_dependent_on_history_row_order(self):
        old = {'task_id':'SYNTHETIC-OLD','status':'running',
               'params':{'research_semantic_sha256':self.f.task['params']['research_semantic_sha256']}}
        self.f.append('tasks.jsonl', old)
        self.f.append('tasks.jsonl', dict(old, status='completed'))
        state, _ = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(state['status'], 'READY')

    def test_same_observed_semantic_without_receipts_still_denied(self):
        self.f.append('tasks.jsonl', {'task_id':'SYNTHETIC-OLD', 'status':'completed',
            'params':{'research_semantic_sha256':self.f.task['params']['research_semantic_sha256']}})
        (self.f.root / '04_reports/synthetic/reopen.json').unlink()
        with self.assertRaises((ValueError, FileNotFoundError)):
            candidate = controller.observer_candidate()
            if candidate is None:
                raise ValueError('no_legal_governance_no_candidate')

    def test_legal_receipts_wrong_private_receiver_denied_before_intake(self):
        self.f.task['target_node'] = 'local-02'
        self.f.refresh_program()
        with self.assertRaisesRegex(ValueError, 'paired_receiver_contract'):
            controller.observer_candidate()

    def test_actual_intake_failed_attempt_spent_no_retry(self):
        task = self.ingest(controller.observer_candidate()['planned_task'])
        claim = dict(task, status='claimed', claim_id='SYNTHETIC-CLAIM',
                     worker_generation='SYNTHETIC-GEN', timestamp=self.f.now.isoformat())
        self.f.append('tasks.jsonl', claim)
        self.f.append('tasks.jsonl', dict(claim, status='failed'))
        self.f.receive(self.f.evidence(task, claim, 'TIMEOUT'), task, claim)
        state, refs = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(state['status'], 'BUDGET_COMPLETE')
        self.assertFalse(refs['paired']['development_interpretation']['economic_evidence'])
        result = intake.ingest_tasks([task], write_evidence=False)
        self.assertFalse(result['manifest']['ingested'])
        self.assertIn('BUDGET_COMPLETE', result['manifest']['errors'][0]['error'])

    def test_actual_intake_original_result_recovery(self):
        original = self.ingest(controller.observer_candidate()['planned_task'])
        claim = dict(original, status='claimed', claim_id='SYNTHETIC-CLAIM',
                     worker_generation='SYNTHETIC-GEN', timestamp=self.f.now.isoformat())
        self.f.append('tasks.jsonl', claim)
        self.f.append('tasks.jsonl', dict(claim, status='expired'))
        maintenance = self.ingest(controller.observer_candidate()['planned_task'])
        receipt_claim = dict(maintenance, status='claimed', claim_id='SYNTHETIC-RECOVERY-CLAIM',
                             worker_generation='SYNTHETIC-RESTART', timestamp=self.f.now.isoformat())
        self.f.append('tasks.jsonl', receipt_claim)
        self.f.append('tasks.jsonl', dict(receipt_claim, status='completed'))
        ev = self.f.evidence(original, claim)
        ev.update(schema='qf_paired_result_recovery_evidence_v1', task_id=maintenance['task_id'],
                  task_type=gate.RECOVERY_TYPE, original_task_id=original['task_id'],
                  original_execution_binding=ev['execution_binding'],
                  recovery_claim={k:receipt_claim[k] for k in ('task_id','claim_id','worker_generation')},
                  economic_execution_performed=False, engine_started=False)
        ev['metering'].update(scope='original_attempt_metering_in_paired_result', wall_seconds=None, execution_attempts=0)
        self.f.receive(ev, maintenance, receipt_claim)
        first = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(first[0]['status'], 'BUDGET_COMPLETE')
        self.assertEqual(first[0]['charged_attempts'], 1)
        self.assertEqual(first[1]['paired']['receipt_claim_id'], receipt_claim['claim_id'])
        self.assertEqual(first, controller.program_runtime(copy.deepcopy(self.f.program), self.f.root))

    def api_upload_fixture(self, *, wrong_token=False, wrong_runtime=False):
        task = self.ingest(controller.observer_candidate()['planned_task'])
        token = 'SYNTHETIC-NOT-A-CREDENTIAL'
        claim = dict(task, status='claimed', claim_id='SYNTHETIC-API-CLAIM',
            worker_generation='SYNTHETIC-GEN', timestamp=self.f.now.isoformat(),
            lease_fencing_required=True, lease_token_sha256=gate.sha(token.encode()), claimed_by='local-01')
        self.f.append('tasks.jsonl', claim)
        terminal = dict(claim, status='completed')
        self.f.append('tasks.jsonl', terminal)
        ev = self.f.evidence(task, claim)
        if wrong_runtime:
            ev['runtime_identity'] = {'source_hash':'f'*64}
        content = raw(ev)
        class Upload:
            filename = 'synthetic-paired-api.json'
            async def read(self):
                return content
        class HttpError(Exception):
            def __init__(self, status_code, detail):
                self.status_code, self.detail = status_code, detail
        cached = []
        canonical = dict(self.f.identity, worker_version=self.f.identity['version'],
            runtime_source_hash=self.f.identity['source_hash'], worker_generation=claim['worker_generation'])
        def write_bytes(path, data):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        def node_auth(auth, node):
            if not (auth.get('authenticated') is True and auth.get('scope') == 'node_bound' and auth.get('node_id') == node):
                raise HttpError(403, 'synthetic_auth_rejected')
            return auth
        def no_unhandled_error(*args):
            raise AssertionError('unexpected_API_error:' + repr(args))
        ns = dict(Path=Path, hashlib=hashlib, time=time, json=json, HTTPException=HttpError,
            Depends=lambda *a,**k:None, Header=lambda *a,**k:None, File=lambda *a,**k:None,
            auth_required=None, require_node_auth=node_auth,
            require_secure_bootstrap_transport=lambda *a:None,
            v8_project_pending=kernel.project_pending, PROJECT_ROOT=self.f.root,
            latest_task_states=lambda:{task['task_id']:terminal},
            find_existing_evidence=lambda *a:next(iter(cached),None),
            now_iso=lambda:self.f.now.isoformat(), EVIDENCE_INBOX=self.f.root/'03_evidence/inbox',
            atomic_write_bytes=write_bytes, latest_result_for_task_light=lambda _: {},
            latest_node_record=lambda _:canonical,
            build_producer_attestation=producer_attestation.build_producer_attestation,
            EVIDENCE_INDEX=self.f.root/'14_ledgers/evidence_index.jsonl',
            v8_submit_command=kernel.submit_command, remember_evidence_record=cached.append,
            FAILURE_PATTERNS_LEDGER=self.f.root/'14_ledgers/synthetic_failures.jsonl',
            append_jsonl=lambda p,o:self.f.write(str(p.relative_to(self.f.root)),o),
            record_api_error=no_unhandled_error)
        edges = json.loads((HUB/'api-edges.json').read_bytes())
        for name in ('evidence_identity_context','evidence_upload'):
            source = next(f['source'] for f in edges['functions'] if f['name']==name)
            exec(compile('from __future__ import annotations\n'+source, edges['path']+':'+name, 'exec'),ns)
        try:
            response = asyncio.run(ns['evidence_upload'](request=None, node_id='local-01',
                task_id=task['task_id'], evidence_type=gate.TASK_TYPE, claim_id=claim['claim_id'],
                lease_token='WRONG' if wrong_token else token, worker_generation=claim['worker_generation'],
                file=Upload(), auth={'authenticated':True,'scope':'node_bound','node_id':'local-01'}))
        except HttpError as exc:
            return {'http_status':exc.status_code}, None
        return response, cached

    def test_api_upload_actual_attestation_to_actual_consumer(self):
        response, cached = self.api_upload_fixture()
        self.assertEqual(response['producer_attestation_status'], 'VERIFIED')
        self.assertIn('hub_computed_evidence_content', cached[0]['producer_attestation']['verification_basis'])
        state, refs = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(state['status'], 'BUDGET_COMPLETE')
        self.assertTrue(refs['paired']['development_interpretation']['recomputed'])

    def test_api_upload_rejects_wrong_lease_before_custody(self):
        response, cached = self.api_upload_fixture(wrong_token=True)
        self.assertEqual(response['http_status'], 409)
        self.assertIsNone(cached)
        self.assertEqual(controller.canonical_program_rows(self.f.program,self.f.root)[1], [])

    def test_api_runtime_conflict_preserved_but_consumer_denies(self):
        response, cached = self.api_upload_fixture(wrong_runtime=True)
        self.assertEqual(response['producer_attestation_status'], 'IDENTITY_CONFLICT')
        with self.assertRaisesRegex(ValueError, 'authenticated_claim_binding'):
            controller.program_runtime(self.f.program,self.f.root)

    def api_claim(self, task):
        edges = json.loads((HUB/'api-edges.json').read_bytes())
        source = next(f['source'] for f in edges['functions'] if f['name']=='claim_task_atomically')
        candidate = HUB/'candidate/api/claim_task_atomically.py'
        if MODE == 'candidate' and candidate.exists():
            source = candidate.read_text()
        def latest():
            rows,_ = controller.canonical_program_rows(self.f.program,self.f.root)
            return {r['task_id']:r for r in rows}
        ns = dict(__file__=str(self.f.root/'api/main.py'), Path=Path, fcntl=fcntl,
            TASK_CLAIM_LOCK=self.f.root/'14_ledgers/claim.lock', latest_task_states=latest,
            task_matches_worker=lambda t,n:t.get('target_node')==n, now_iso=lambda:datetime.now(timezone.utc).isoformat(),
            uuid=uuid, secrets=types.SimpleNamespace(token_hex=lambda _: 'SYNTHETIC-CLAIM-SECRET'),
            task_lease_seconds=lambda _:1800, datetime=datetime, timezone=timezone, timedelta=timedelta,
            hashlib=hashlib, task_declared_runtime_pin_blockers=lambda *a:[],
            v8_submit_command=kernel.submit_command, TASKS_LEDGER=self.f.root/'14_ledgers/tasks.jsonl',
            PROJECT_ROOT=self.f.root)
        cache = types.SimpleNamespace(retain=lambda *a:None, prune=lambda *a:None)
        exec(compile(source, str(candidate) if MODE=='candidate' else edges['path'], 'exec'),ns)
        with patch.dict(sys.modules, {'qf_claim_reply_cache':cache}):
            return ns['claim_task_atomically'](task['task_id'],'local-01','SYNTHETIC-GEN')

    def test_final_claim_after_allocation_expiry_must_not_start(self):
        expiry=(datetime.now(timezone.utc)+timedelta(seconds=0.25)).isoformat()
        self.f.allocation['expires_at']=expiry
        self.f.refresh_authority()
        self.f.refresh_program()
        task=self.ingest(controller.observer_candidate()['planned_task'])
        time.sleep(0.26)
        response=self.api_claim(task)
        self.assertEqual(response.get('status'),'no_task',
                         {'status':response.get('status'),'task_issued':'task' in response})
        self.assertNotIn('task',response)
        rows,_=controller.canonical_program_rows(self.f.program,self.f.root)
        self.assertFalse(any(row.get('claim_id') for row in rows))

    def test_final_claim_valid_allocation_preserves_exact_params(self):
        task=self.ingest(controller.observer_candidate()['planned_task'])
        response=self.api_claim(task)
        self.assertEqual(response['task']['params'],task['params'])
        self.assertTrue(response['claim_id'])

    def test_final_claim_disabled_registry_is_revoked(self):
        task=self.ingest(controller.observer_candidate()['planned_task'])
        self.f.refresh_program(enabled=False)
        response=self.api_claim(task)
        self.assertEqual(response.get('status'),'no_task')

    def test_final_claim_mutated_owner_source_is_revoked(self):
        task=self.ingest(controller.observer_candidate()['planned_task'])
        self.f.write('04_reports/synthetic/OWNER_GRANT.txt',b'SYNTHETIC SOURCE CHANGED')
        response=self.api_claim(task)
        self.assertEqual(response.get('status'),'no_task')

    def test_final_claim_missing_reopen_is_revoked(self):
        task=self.ingest(controller.observer_candidate()['planned_task'])
        (self.f.root/'04_reports/synthetic/reopen.json').unlink()
        response=self.api_claim(task)
        self.assertEqual(response.get('status'),'no_task')

    def test_final_claim_second_claim_never_minted(self):
        task=self.ingest(controller.observer_candidate()['planned_task'])
        self.assertTrue(self.api_claim(task)['claim_id'])
        self.assertEqual(self.api_claim(task),{})


if __name__ == '__main__':
    resource.setrlimit(resource.RLIMIT_CPU, (30, 30))
    resource.setrlimit(resource.RLIMIT_FSIZE, (16 * 1024 * 1024, 16 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
    wall_start = time.monotonic()
    def resource_watchdog(signum, frame):
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        rss_bytes = rss if sys.platform == 'darwin' else rss * 1024
        if rss_bytes > 256 * 1024 * 1024 or time.monotonic() - wall_start > 30:
            os._exit(88)
    signal.signal(signal.SIGALRM, resource_watchdog)
    signal.setitimer(signal.ITIMER_REAL, 0.05, 0.05)
    # Nothing in this process can connect, launch a worker, or write outside hub/.
    def audit(event, args):
        if event in {'socket.connect','subprocess.Popen','os.system'}:
            raise RuntimeError('network_or_process_forbidden_in_synthetic_test')
        if event == 'open':
            path, mode, flags = args
            writing = (isinstance(mode, str) and any(x in mode for x in 'wax+')) or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)
            if writing and isinstance(path, (str, bytes, os.PathLike)):
                resolved = Path(os.fsdecode(path)).resolve()
                if not resolved.is_relative_to(HUB):
                    raise RuntimeError('write_outside_hub_forbidden:' + str(resolved))
    sys.addaudithook(audit)
    outdir = HUB / 'verification' / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-' + MODE)
    outdir.mkdir(parents=True)
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(HubPairedTests),
                                unittest.defaultTestLoader.loadTestsFromTestCase(ClosureTests)])
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    signal.setitimer(signal.ITIMER_REAL, 0)
    (outdir / 'tests.log').write_text(stream.getvalue())
    manifest = {'variant':MODE, 'tests_run':result.testsRun, 'failures':len(result.failures),
        'errors':len(result.errors), 'synthetic_only':True, 'real73_economic_execution':False,
        'production_writes':False, 'resource_limits':{'cpu_seconds':30,'rss_watchdog_bytes':256*1024*1024,
        'wall_watchdog_seconds':30,'watchdog_interval_seconds':0.05,
        'address_space_hard_cap':'macOS setrlimit rejects AS/DATA/RSS; sampled RSS abort instead',
        'peak_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'peak_rss_units':'bytes' if sys.platform == 'darwin' else 'KiB',
        'file_bytes':16*1024*1024,'open_files':128,'test_processes':1},
        'sources':{m.__name__:{'path':m.__file__,
        'sha256':hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()}
        for m in (gate,core,controller,recovery,intake,worker_dispatch_gate,kernel)},
        'failed_tests':[{'test':str(t),'traceback':trace} for t,trace in result.failures + result.errors]}
    (outdir / 'result.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(stream.getvalue())
    print(str(outdir))
    sys.exit(not result.wasSuccessful())
