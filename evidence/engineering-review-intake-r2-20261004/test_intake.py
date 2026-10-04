"""SYNTHETIC offline permission/acceptance boundary fixtures, never real grants.

Uses original pinned native capture reserve/collect/finalize/Lines. The original sandbox submission
boundary is replaced with deterministic temporary bytes; all children blocked.
One negative uses the real default Registry and its unsigned-signature parser.
"""
import copy
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
CAPTURE = Path(os.environ.get('QF_INTAKE_CAPTURE', '/workspace/engineering-review-receiver-r1/inspection/native_run.py'))
GUARD = Path(os.environ.get('QF_INTAKE_GUARD', '/workspace/engineering-review-receiver-r1/inspection/bounded_receiver_resource34_r2.py'))
CORE_SOURCE = Path(os.environ.get('QF_INTAKE_CORE', '/workspace/quant-fabric/runtime/hub'))


def forbidden(*a, **k):
    raise AssertionError('NO_NATIVE_PROCESS_OR_NETWORK_IN_OFFLINE_TEST')


class SyntheticRegistryBoundary:
    """Explicit acceptance boundary stub; no signature/authentication is tested."""
    def __init__(self, root):
        self.root = root
        self.rows = []
        self.accept = True
        self.root_sha = 'a' * 64
    def acceptance_contract_errors(self, value):
        return [] if self.accept and value.get('SYNTHETIC_OFFLINE') is True else ['unsigned']
    def root_sha256(self):
        return self.root_sha
    def refresh(self):
        return {'canonical_accepted': copy.deepcopy(self.rows)}


class Intake(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        source = HERE / 'candidate/engineering_review_receiver.py'
        dst = self.root / '10_scripts/engineering_review_receiver.py'
        dst.parent.mkdir(parents=True); dst.write_bytes(source.read_bytes())
        spec = importlib.util.spec_from_file_location('isolated_intake', dst)
        self.R = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.R)
        self.R.physical(self.root, self.R.CAPTURE_PATH).parent.mkdir(parents=True)
        self.R.physical(self.root, self.R.CAPTURE_PATH).write_bytes(CAPTURE.read_bytes())
        for name, (path, pin) in self.R.CORE.items():
            body = (CORE_SOURCE / (name + '.py')).read_bytes()
            self.assertEqual(hashlib.sha256(body).hexdigest(), pin)
            self.R.physical(self.root, path).write_bytes(body)
        self.registry = SyntheticRegistryBoundary(self.root)
        self.request = self.make_request()
        self.real_module = self.R.module
        self.exec_count = 0
        self.submit_calls = 0
        self.upper_reserves = 0
        self.upper_reserve_result = True
        self.cost_missing = False
        self.insufficient_balance = False
        self.mod_count = 0
        self.synthetic_exit = 0
        self.duplicate_result = False
        self.defer_manifest = False
        self.submission_error = False
        self.upper_cost_missing = False
        self.upper_cost_max = 1
        self.synthetic_maximum_cost = 1
        self.original_invocation_calls = 0
        self.original_window_calls = 0
        self.R.submit_original = self.synthetic_submit
        def load(name, path):
            if name == '_original_resource_guard':
                return self.synthetic_guard()
            m = self.real_module(name, path)
            if name == '_engineering_capture':
                self.mod_count += 1
                m.execute = self.synthetic_execute
                m.alive = lambda pid: False  # Synthetic dead-wrapper recovery only.
            return m
        self.R.module = load
        self.addCleanup(patch.stopall)
        patch('subprocess.Popen', forbidden).start()
        patch('subprocess.run', forbidden).start()

    def ref(self, path, data):
        p = self.R.physical(self.root, path); p.parent.mkdir(parents=True, exist_ok=True)
        b = data if isinstance(data, bytes) else self.R.encoded(data)
        p.write_bytes(b)
        return {'path': path, 'sha256': self.R.digest(b), 'size_bytes': len(b)}

    def make_request(self, target=b'SYNTHETIC_ENGINEERING_TARGET', resource='engineering-synthetic-1'):
        target_ref = self.ref('04_reports/test/target.json', target)
        prompt = self.ref('04_reports/test/review/request.txt', b'SYNTHETIC OFFLINE review prompt; never submitted')
        code = self.ref('10_scripts/engineering_review_receiver.py', (HERE / 'candidate/engineering_review_receiver.py').read_bytes())
        notifier = self.ref('09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py', b'SYNTHETIC TRIGGER BINDING')
        cli = self.ref('10_scripts/hermes', b'SYNTHETIC CLI NEVER EXECUTED')
        capture = self.ref(self.R.CAPTURE_PATH, CAPTURE.read_bytes())
        self.permission = {
            'issuer': 'BUILDER_DISPATCH_CONFIGURATION_NOT_HERMES_GOVERNANCE_GRANT',
            'purpose': 'ENGINEERING_REVIEW_ONLY', 'actor': 'cloud-hub-01 / Hermes',
            'not_before': '2026-01-01T00:00:00Z', 'expires_at': '2099-01-01T00:00:00Z',
            'maximum_native_calls': 1, 'automatic_retry': False, 'economic_execution': False,
            'target_manifest': target_ref, 'prompt': prompt,
            'sources': {'receiver': code, 'notifier': notifier, 'native_cli': cli, 'capture': capture},
            'native_argv': [str(self.R.physical(self.root, cli['path'])), 'chat', '--provider', 'SYNTHETIC-provider', '--model', 'SYNTHETIC-model', '--query-file', str(self.root/'04_reports/test/review/request.txt')],
            'limits': {'max_bytes': 4096, 'max_line': 1024, 'max_events': 10, 'timeout': 1,
                       'grace': 0.1, 'input_timeout': 0.1, 'memory_mib': 128}, 'trigger_job_id': 'd786d873fc34',
        }
        guard = self.ref('04_reports/test/original-resource-guard.py', GUARD.read_bytes())
        rev = self.ref('04_reports/test/' + resource + '/revision.json', b'SYNTHETIC original API revision input; NOT A GRANT')
        revision_ref = {k:rev[k] for k in ('path','sha256')}
        self.permission['native_resource'] = {'guard': guard, 'revision_ref': revision_ref, 'purpose_name': 'qualification',
            'directory': '04_reports/test/call', 'intent': '04_reports/test/call/native-call-intent.json',
            'value': {'at': '2026-10-04T00:00:00Z', 'unit': 'SYNTHETIC-unit', 'authorization_ref': 'SYNTHETIC-only', 'status': 'INTENT_RECORDED'}}
        self.quote = self.ref('04_reports/test/quote.json', {'provider':'SYNTHETIC-provider', 'model':'SYNTHETIC-model','currency':'SYNTHETIC-CNY',
            'bounded_worst_case_cost':1, 'cost_basis':'BOUNDED_PROVIDER_PRICE_NOT_ESTIMATE',
            'observed_at':'2026-01-01T00:00:00Z', 'valid_until':'2099-01-01T00:00:00Z'})
        self.balance = self.ref('04_reports/test/balance.json', {'provider':'SYNTHETIC-provider','model':'SYNTHETIC-model','currency':'SYNTHETIC-CNY',
            'available_for_resource':1, 'resource_revision':revision_ref,'observed_at':'2026-01-01T00:00:00Z','valid_until':'2099-01-01T00:00:00Z'})
        return self.bind(self.permission, target_ref, prompt)

    def bind(self, p, target=None, prompt=None):
        pm = self.ref('04_reports/test/permission.json', {'engineering_review_dispatch': p})
        sig = {'SYNTHETIC_OFFLINE': True, 'active_root_sha256': self.registry.root_sha256(),
               'manifest_path': str(self.R.physical(self.root, pm['path'])), 'manifest_sha256': pm['sha256']}
        sa = self.ref('15_hub_acceptance/permission.json', sig)
        self.registry.rows = [{'canonical_accepted': True, 'source': 'signed_hub_acceptance_v3',
            'manifest_sha256': pm['sha256'], 'manifest_path': sig['manifest_path'], 'active_root_sha256': sig['active_root_sha256'],
            'acceptance_evidence_sha256': sa['sha256'], 'acceptance_evidence_path': str(self.R.physical(self.root, sa['path']))}]
        self.current_dispatch = p
        self.current_permission_manifest = pm
        self.make_invocation(p)
        return {'task_id': 'SYNTHETIC-task', 'source_id': 'SYNTHETIC-source',
                'target_manifest': target or p['target_manifest'], 'permission_manifest': pm,
                'permission_acceptance': sa, 'prompt': prompt or p['prompt']}

    def make_invocation(self, p):
        folder=self.R.physical(self.root,p['prompt']['path']).parent
        args=['/usr/bin/systemd-run','--wait','--collect','--unit=SYNTHETIC-unit',
              '--property=ProtectSystem=strict','--property=ProtectHome=yes','--property=PrivateTmp=yes',
              '--property=ReadWritePaths='+str(folder),'--property=ReadOnlyPaths='+str(self.root/'09_configs/original_synthetic_state'),
              '--property=CPUQuota=40%','--property=MemoryMax=128M','--property=RuntimeMaxSec=5','--property=TimeoutStopSec=1',
              '/usr/bin/env','-u','HERMES_YOLO','-u','HERMES_ACCEPT_HOOKS','/usr/bin/python3',
              str(self.R.physical(self.root,self.R.CAPTURE_PATH)),'run','--state-dir',str(folder/'capture'),
              '--task-id','SYNTHETIC-original-task','--source-id','SYNTHETIC-original-source',
              '--run-id','SYNTHETIC-original-review','--attempt-id','SYNTHETIC-original-attempt',
              '--authorization-ref','SYNTHETIC-original-authorization']
        for k,v in p['limits'].items():args += ['--'+k.replace('_','-'),str(v)]
        args += ['--']+p['native_argv']
        self.invocation_ref=self.ref('04_reports/test/call/invocation.json',{'args':args,'SYNTHETIC_OFFLINE':True})
        (self.root/'09_configs/original_synthetic_state').mkdir(parents=True,exist_ok=True)

    def synthetic_guard(self):
        from types import SimpleNamespace
        # Real original lock/reader helpers are exercised on isolated files only.
        original=self.real_module('_test_guard_helpers',self.R.physical(self.root,self.permission['native_resource']['guard']['path']))
        def checked(root,ref):
            return self.R.checked(root,dict(ref,size_bytes=len(self.R.raw(self.R.physical(root,ref['path'])))))
        def validate(root, revision_ref, observe=False):
            bound = {'provider':'SYNTHETIC-provider','model':'SYNTHETIC-model','currency':'SYNTHETIC-CNY',
                     'maximum_cost':self.synthetic_maximum_cost,'quote':self.quote,'balance':self.balance}
            cap={k:bound[k] for k in ('provider','model','currency')};cap['maximum_cost']=self.upper_cost_max
            upper=self.ref('04_reports/test/upper.json',{'SYNTHETIC_OFFLINE':True,'authorization':{} if self.upper_cost_missing else {'native_review_cost_bound':cap}})
            if self.insufficient_balance:
                self.balance = self.ref('04_reports/test/balance.json', {'provider':'SYNTHETIC-provider','model':'SYNTHETIC-model','currency':'SYNTHETIC-CNY',
                    'available_for_resource':0,'resource_revision':revision_ref,'observed_at':'2026-01-01T00:00:00Z','valid_until':'2099-01-01T00:00:00Z'})
                bound['balance'] = self.balance
            return {'revision':{'manifest':{k:self.current_permission_manifest[k] for k in ('path','sha256')},
                                'upper_config':{k:upper[k] for k in ('path','sha256')}},
                    'configuration':{'native_review_cost_bound':None if self.cost_missing else bound,
                                     'native_review_argv':self.current_dispatch['native_argv']}, 'purposes':{'qualification':{'SYNTHETIC':True}}}
        def invocation(root,directory,intent,value,revision_ref,context,name):
            self.original_invocation_calls+=1
            return {'revision':revision_ref,'purpose':name,'invocation':{k:self.invocation_ref[k] for k in ('path','sha256')},
                    'request':{k:self.current_dispatch['prompt'][k] for k in ('path','sha256')}}
        def reserve(root,directory,intent,value,revision_ref):
            self.upper_reserves += 1
            if self.upper_reserve_result:
                binding=invocation(root,directory,intent,value,revision_ref,None,'qualification')
                self.ref(str(intent.relative_to(root)),dict(value,resource_revision=revision_ref))
                self.ref(str((intent.parent/'reservation-binding.json').relative_to(root)),binding)
            return self.upper_reserve_result
        def window(*a):self.original_window_calls+=1
        return SimpleNamespace(validate=validate,reserve=reserve,submission_window=window,invocation=invocation,checked=checked,
                               STATE=Path('09_configs/original_synthetic_state'),physical=original.physical,locked=original.locked,
                               encoded=self.R.encoded,raw=original.raw,decode=self.R.strict,quiet=lambda *a:None)

    def synthetic_submit(self,command):
        self.submit_calls += 1
        if self.submission_error:raise OSError('SYNTHETIC_SUBMISSION_UNCERTAIN')
        # Never starts a child. Emulate only the already pinned native wrapper
        # writing its own manifest/receipt into the original frozen capture ID.
        if self.defer_manifest:
            return 999998
        self.write_native_manifest(command)
        return 999998

    def write_native_manifest(self,command=None):
        command=command or self.R.strict(self.R.checked(self.root,self.invocation_ref))['args']
        capture=self.R.module('_engineering_capture',self.R.physical(self.root,self.R.CAPTURE_PATH))
        args=capture.arguments(command[command.index(str(self.R.physical(self.root,self.R.CAPTURE_PATH)))+1:])
        with capture.locked_run(args) as (binding,key,run):
            attempt,manifest=capture.reserve(args,binding,key,run)
            manifest['input']={'bytes':0,'sha256':self.R.digest(b''),'argv_sha256':capture.sha(capture.encoded(args.command))}
            capture.write_json(attempt/'manifest.json',manifest)
            execution=capture.execute(args,attempt,manifest,b'')
            capture.write_json(attempt/'execution.json',execution)
            capture.finalize(attempt,manifest,execution)

    def synthetic_execute(self, args, attempt, manifest, data):
        self.exec_count += 1
        # These stream/process files exist only inside TemporaryDirectory.
        result = self.R.encoded({'type': 'result', 'session_id': 'SYNTHETIC-session', 'status': 'success'}) + b'\n'
        (attempt / 'stdout.raw').write_bytes(result * (2 if self.duplicate_result else 1))
        (attempt / 'stderr.raw').write_bytes(b'')
        (attempt / 'process.json').write_bytes(self.R.encoded({'pid': 999999, 'SYNTHETIC_OFFLINE': True}))
        return {'origin': 'observed_process', 'native_exit_code': self.synthetic_exit, 'reason': 'exited',
                'raw_complete': True, 'wrapper_signal': None, 'error': None}

    def handle(self, request=None):
        return self.R.handle(self.root, request or self.request, authority=self.registry)

    def state(self):
        return self.R.strict(self.R.raw(self.R.physical(self.root, self.R.STATE + '/claims.json')))

    def no_claim(self):
        self.assertFalse(self.R.physical(self.root, self.R.STATE + '/claims.json').exists())
        self.assertEqual(self.exec_count, 0)

    def test_real_registry_unsigned_permission_rejected_before_capture_import(self):
        with patch.dict(os.environ, {'QF_HUB_ACCEPTANCE_SIGNING_KEY': ''}):
            with self.assertRaisesRegex(ValueError, 'signature_contract'):
                self.R.handle(self.root, self.request)
        self.no_claim(); self.assertEqual(self.mod_count, 0)

    def test_fixture_capture_zero_does_not_mean_acceptance_and_duplicate_collect_only(self):
        a = self.handle(); self.assertEqual(a['phase'], 'CAPTURED_AWAITING_ACCEPTANCE')
        b = self.handle(); self.assertEqual(b['phase'], a['phase'])
        self.assertEqual(self.exec_count, 1)
        self.assertEqual(next(iter(self.state()['resources'].values()))['used'], 1)

    def test_global_work_identity_not_reset_by_renaming_task(self):
        self.handle(); q = copy.deepcopy(self.request); q['task_id'] = 'SYNTHETIC-renamed'
        with self.assertRaisesRegex(ValueError, 'global_duplicate_identity_conflict'): self.handle(q)
        self.assertEqual(self.exec_count, 1)

    def test_expired_not_yet_valid_and_wrong_actor_no_claim(self):
        for key, value in [('expires_at', '2026-01-02T00:00:00Z'), ('not_before', '2098-01-01T00:00:00Z'),
                           ('actor', 'SYNTHETIC-builder')]:
            p = copy.deepcopy(self.permission); p[key] = value
            with self.assertRaises(ValueError): self.handle(self.bind(p))
            self.no_claim()

    def test_wrong_root_or_absent_registry_acceptance_no_claim(self):
        self.registry.root_sha = 'b' * 64
        with self.assertRaisesRegex(ValueError, 'current_root'): self.handle()
        self.no_claim(); self.registry.root_sha = 'a' * 64; self.registry.rows = []
        with self.assertRaisesRegex(ValueError, 'registry_acceptance'): self.handle()
        self.no_claim()

    def test_source_pin_drift_and_prompt_drift_no_claim(self):
        original = self.R.physical(self.root, self.R.CAPTURE_PATH).read_bytes()
        self.R.physical(self.root, self.R.CAPTURE_PATH).write_bytes(original + b'\n')
        with self.assertRaisesRegex(ValueError, 'reference_pin'): self.handle()
        self.no_claim(); self.assertEqual(self.mod_count, 0)
        self.R.physical(self.root, self.R.CAPTURE_PATH).write_bytes(original)
        self.R.physical(self.root, self.request['prompt']['path']).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'reference_pin'): self.handle()
        self.no_claim()

    def test_multibyte_transport_boundary_is_utf8_bytes(self):
        for body, passes in [('中' * 9000, True), ('中' * 9001, False)]:
            p = copy.deepcopy(self.permission); p['prompt'] = self.ref('04_reports/test/review/request.txt', body.encode())
            req = self.bind(p)
            if passes:
                self.R.authorize(self.root, req, self.registry, self.R.stamp('2026-10-04T00:00:00Z'))
            else:
                with self.assertRaisesRegex(ValueError, 'prompt_transport_bytes'): self.handle(req)
        self.no_claim()

    def test_argv_utf16_limit_and_request_cannot_supply_command(self):
        p = copy.deepcopy(self.permission); p['native_argv'].append('中' * 29999)
        with self.assertRaisesRegex(ValueError, 'frozen_native_argv'): self.handle(self.bind(p))
        self.no_claim()
        q = copy.deepcopy(self.request); q['command'] = ['SYNTHETIC']
        with self.assertRaisesRegex(ValueError, 'request_shape'): self.handle(q)
        self.no_claim()

    def test_boolean_or_missing_native_limit_no_debit(self):
        for limits in [dict(self.permission['limits'], max_bytes=True), {}]:
            p = copy.deepcopy(self.permission); p['limits'] = limits
            with self.assertRaisesRegex(ValueError, 'native_limit_shape'): self.handle(self.bind(p))
            self.no_claim()

    def test_resource_repinned_after_spend_is_not_a_new_allowance(self):
        self.handle(); p = copy.deepcopy(self.permission); p['expires_at'] = '2098-12-31T00:00:00Z'
        with self.assertRaisesRegex(ValueError, 'global_duplicate_identity_conflict'): self.handle(self.bind(p))
        self.assertEqual(self.exec_count, 1)

    def test_uncertain_after_durable_claim_fences_every_other_request(self):
        original_atomic = self.R.atomic
        def interrupt(path, value):
            original_atomic(path, value)
            raise RuntimeError('SYNTHETIC_AFTER_DURABLE_CLAIM')
        with patch.object(self.R, 'atomic', interrupt):
            with self.assertRaises(RuntimeError): self.handle()
        self.assertEqual(self.exec_count, 0)
        self.assertEqual(next(iter(self.state()['claims'].values()))['phase'], 'RESERVING_ORIGINAL_RESOURCE')
        b = self.handle(); self.assertEqual(b['phase'], 'UNKNOWN'); self.assertEqual(self.exec_count, 0)
        q = self.make_request(b'SYNTHETIC_OTHER_TARGET', 'engineering-synthetic-2')
        with self.assertRaisesRegex(ValueError, 'unknown_global_fence'): self.handle(q)

    def test_unknown_exit_or_duplicate_result_never_accepts_or_retries(self):
        self.synthetic_exit = None
        a = self.handle(); self.assertEqual(a['phase'], 'UNKNOWN')
        self.assertEqual(self.handle()['phase'], 'UNKNOWN'); self.assertEqual(self.exec_count, 1)

    def test_duplicate_result_definite_exit_is_capture_failed(self):
        self.duplicate_result = True
        a = self.handle(); self.assertEqual(a['phase'], 'CAPTURE_FAILED')
        self.assertEqual(self.handle()['phase'], 'CAPTURE_FAILED'); self.assertEqual(self.exec_count, 1)

    def test_true_registry_result_consumer_binding_fixture_only(self):
        a = self.handle(); q = self.request
        sig = {'SYNTHETIC_OFFLINE': True, 'review_id': a['native_review_id'], 'reviewed_at': '2098-01-01T00:00:00Z',
               'active_root_sha256': self.registry.root_sha256(), 'manifest_sha256': q['target_manifest']['sha256'],
               'manifest_path': str(self.R.physical(self.root, q['target_manifest']['path']))}
        ar = self.ref('15_hub_acceptance/result.json', sig)
        row = {'canonical_accepted': True, 'source': 'signed_hub_acceptance_v3', 'manifest_sha256': q['target_manifest']['sha256'],
               'manifest_path': sig['manifest_path'], 'acceptance_evidence_path': str(self.R.physical(self.root, ar['path'])),
               'acceptance_evidence_sha256': ar['sha256']}
        self.registry.rows.append(row)
        self.assertEqual(self.handle()['phase'], 'ACCEPTED')
        self.assertEqual(self.exec_count, 1)  # Synthetic parser acceptance, no real signature or execution.

    def test_symlink_path_and_duplicate_json_keys_rejected(self):
        with self.assertRaisesRegex(ValueError, 'duplicate_json_key'): self.R.strict(b'{"x":1,"x":2}')
        p = self.R.physical(self.root, self.request['prompt']['path']);p.unlink();p.symlink_to('/dev/null')
        with self.assertRaisesRegex(ValueError, 'symlink'): self.handle()
        self.no_claim()

    def test_global_lock_rejects_concurrent_claim_before_child(self):
        with self.R.locked(self.root):
            with self.assertRaises(BlockingIOError): self.handle()
        self.no_claim()

    def test_no_current_cost_bound_or_insufficient_balance_no_claim_or_upper_debit(self):
        self.cost_missing = True
        with self.assertRaisesRegex(ValueError, 'cost_bound_missing'): self.handle()
        self.no_claim(); self.assertEqual(self.upper_reserves, 0)
        self.cost_missing = False; self.insufficient_balance = True
        with self.assertRaisesRegex(ValueError, 'remaining_balance_or_cost_cap'): self.handle()
        self.no_claim(); self.assertEqual(self.upper_reserves, 0)

    def test_builder_configuration_without_original_resource_is_not_a_grant(self):
        p = copy.deepcopy(self.permission); p['native_resource'] = {}
        with self.assertRaisesRegex(ValueError, 'applicable_resource_missing'): self.handle(self.bind(p))
        self.no_claim(); self.assertEqual(self.upper_reserves, 0)

    def test_actual_original_resource_validator_rejects_synthetic_revision(self):
        load = self.R.module
        self.R.module = lambda name, path: self.real_module(name, path) if name == '_original_resource_guard' else load(name, path)
        with self.assertRaises((ValueError, OSError)): self.handle()
        self.no_claim(); self.assertEqual(self.upper_reserves, 0)

    def test_prior_original_reservation_never_starts_another_capture(self):
        self.upper_reserve_result = False
        with self.assertRaisesRegex(ValueError, 'upstream_already_reserved_collect_only'): self.handle()
        self.assertEqual(self.exec_count, 0)
        self.assertEqual(next(iter(self.state()['claims'].values()))['phase'], 'RESERVING_ORIGINAL_RESOURCE')
        self.assertEqual(self.handle()['phase'], 'UNKNOWN')
        self.assertEqual(self.upper_reserves, 1)

    def test_existing_trigger_persists_unsigned_refusal_and_never_starts(self):
        queue = self.R.physical(self.root, self.R.STATE + '/requests');queue.mkdir(parents=True)
        (queue / 'synthetic.json').write_bytes(self.R.encoded(self.request))
        with patch.dict(os.environ, {'QF_HUB_ACCEPTANCE_SIGNING_KEY': ''}):
            out = self.R.tick(self.root)
        self.assertEqual(out[0]['phase'], 'REFUSED_OR_COLLECT_ONLY')
        self.assertIn('signature_contract', out[0]['reason'])
        self.assertFalse(out[0]['new_dispatch']);self.assertEqual(self.exec_count, 0)
        self.assertEqual(len(list(self.R.physical(self.root, self.R.STATE + '/refusals').glob('*.json'))), 1)

    def test_original_upper_cost_permission_missing_or_too_small_no_claim(self):
        self.upper_cost_missing=True
        with self.assertRaisesRegex(ValueError,'original_upper_cost_permission_missing'):self.handle()
        self.no_claim();self.assertEqual(self.upper_reserves,0)
        self.upper_cost_missing=False;self.upper_cost_max=0
        with self.assertRaisesRegex(ValueError,'cost_cap'):self.handle()
        self.no_claim();self.assertEqual(self.submit_calls,0)

    def test_provider_model_no_fallback_and_expired_price_no_claim(self):
        for flag in ('--provider','--model'):
            p=copy.deepcopy(self.permission);p['native_argv'][p['native_argv'].index(flag)+1]='SYNTHETIC_WRONG'
            with self.assertRaisesRegex(ValueError,'explicit_current_provider_model'):self.handle(self.bind(p))
            self.no_claim()
        self.request=self.bind(self.permission)
        q=self.R.strict(self.R.checked(self.root,self.quote));q['valid_until']='2026-01-02T00:00:00Z'
        self.quote=self.ref(self.quote['path'],q)
        with self.assertRaisesRegex(ValueError,'cost_quote_or_balance_expired'):self.handle()
        self.no_claim();self.assertEqual(self.upper_reserves,0)

    def test_provider_estimate_without_actual_cost_evidence_no_claim(self):
        q=self.R.strict(self.R.checked(self.root,self.quote));q['cost_basis']='DAILY_REPORT_ROLLING_ESTIMATE'
        self.quote=self.ref(self.quote['path'],q)
        with self.assertRaisesRegex(ValueError,'actual_provider_cost_evidence'):self.handle()
        self.no_claim();self.assertEqual(self.upper_reserves,0)

    def test_zero_cost_not_equivalent_to_new_external_paid_services_zero(self):
        self.synthetic_maximum_cost=self.upper_cost_max=0
        q=self.R.strict(self.R.checked(self.root,self.quote));q['bounded_worst_case_cost']=0;q['new_external_paid_services']=0
        self.quote=self.ref(self.quote['path'],q)
        with self.assertRaisesRegex(ValueError,'actual_provider_cost_evidence'):self.handle()
        self.no_claim();self.assertEqual(self.upper_reserves,0)

    def test_original_limit_refusal_translates_to_persistent_no_dispatch_reason(self):
        p=copy.deepcopy(self.permission);p['limits']['timeout']=99999
        with self.assertRaisesRegex(ValueError,'native_limits_outside_original_bounds'):self.handle(self.bind(p))
        self.no_claim();self.assertEqual(self.upper_reserves,0)

    def test_original_sandbox_rejects_broad_writes_or_missing_strict_scope_before_reserve(self):
        for replacement,reason in [(str(self.root/'09_configs/hermes'),'bounded_output_only_sandbox'),
                                   (str(self.root/'04_reports/test/review')+' '+str(self.root/'15_hub_acceptance'),'bounded_output_only_sandbox')]:
            self.make_invocation(self.permission)
            doc=self.R.strict(self.R.checked(self.root,self.invocation_ref))
            doc['args']=[('--property=ReadWritePaths='+replacement) if x.startswith('--property=ReadWritePaths=') else x for x in doc['args']]
            self.invocation_ref=self.ref(self.invocation_ref['path'],doc)
            with self.assertRaisesRegex(ValueError,reason):self.handle()
            self.no_claim();self.assertEqual(self.upper_reserves,0)
        self.make_invocation(self.permission)
        doc=self.R.strict(self.R.checked(self.root,self.invocation_ref));doc['args'].remove('--property=PrivateTmp=yes')
        self.invocation_ref=self.ref(self.invocation_ref['path'],doc)
        with self.assertRaisesRegex(ValueError,'strict_original_sandbox'):self.handle()
        self.no_claim()

    def test_original_capture_namespace_and_identity_used_no_second_root(self):
        a=self.handle()
        self.assertEqual(a['native_review_id'],'SYNTHETIC-original-review')
        self.assertTrue(a['capture_receipt']['path'].startswith('04_reports/test/review/capture/'))
        self.assertNotIn(self.R.STATE+'/capture',a['capture_receipt']['path'])
        self.assertGreaterEqual(self.original_invocation_calls,4)
        self.assertEqual(self.original_window_calls,1);self.assertEqual(self.submit_calls,1)

    def test_missing_native_manifest_recovers_late_result_without_resubmission_even_after_expiry(self):
        self.defer_manifest=True
        a=self.handle();self.assertEqual(a['phase'],'UNKNOWN');self.assertEqual(self.submit_calls,1)
        self.assertEqual(self.handle()['phase'],'UNKNOWN');self.assertEqual(self.submit_calls,1)
        self.write_native_manifest()
        b=self.R.handle(self.root,self.request,authority=self.registry,now='2100-01-01T00:00:00Z')
        self.assertEqual(b['phase'],'CAPTURED_AWAITING_ACCEPTANCE');self.assertEqual(self.submit_calls,1)
        self.assertEqual(self.exec_count,1)

    def test_interruption_after_dispatch_journal_never_submits_again(self):
        original=self.R.atomic
        def interrupted(path,ledger):
            original(path,ledger)
            if any(x['phase']=='DISPATCH_REQUESTED' for x in ledger['claims'].values()):
                raise RuntimeError('SYNTHETIC_INTERRUPTED_BEFORE_POPEN')
        with patch.object(self.R,'atomic',interrupted):
            with self.assertRaisesRegex(RuntimeError,'SYNTHETIC_INTERRUPTED_BEFORE_POPEN'):self.handle()
        self.assertEqual(self.submit_calls,0)
        self.assertEqual(self.handle()['phase'],'UNKNOWN');self.assertEqual(self.submit_calls,0)
        self.assertEqual(self.upper_reserves,1)

    def test_submission_error_is_unknown_collect_only_without_refund_or_retry(self):
        self.submission_error=True
        a=self.handle();self.assertEqual(a['phase'],'UNKNOWN');self.assertEqual(self.submit_calls,1)
        self.assertEqual(self.handle()['phase'],'UNKNOWN');self.assertEqual(self.submit_calls,1)
        self.assertEqual(self.upper_reserves,1);self.assertEqual(self.exec_count,0)

    def test_actual_native_manifest_identity_drift_not_accepted(self):
        a=self.handle();receipt=self.root/a['capture_receipt']['path'];manifest=receipt.parent/'manifest.json'
        d=self.R.strict(self.R.raw(manifest));d['binding']['run_id']='SYNTHETIC_WRONG';manifest.write_bytes(self.R.encoded(d))
        b=self.handle();self.assertEqual(b['phase'],'UNKNOWN');self.assertEqual(self.submit_calls,1)

    def test_native_manifest_command_auth_limits_mismatch_collect_only(self):
        a=self.handle();receipt=self.root/a['capture_receipt']['path'];manifest=receipt.parent/'manifest.json'
        original=manifest.read_bytes()
        for field,value in [('authorization_ref','SYNTHETIC_WRONG'),('argv_sha256','0'*64),('max_bytes',8192)]:
            d=self.R.strict(original)
            if field=='authorization_ref':d['binding'][field]=value
            elif field=='argv_sha256':d['input'][field]=value
            else:d['limits'][field]=value
            manifest.write_bytes(self.R.encoded(d))
            b=self.handle();self.assertEqual(b['phase'],'UNKNOWN');self.assertEqual(self.submit_calls,1)
        manifest.write_bytes(original)
        self.assertEqual(self.handle()['phase'],'CAPTURED_AWAITING_ACCEPTANCE');self.assertEqual(self.submit_calls,1)

    def test_foreign_prior_result_id_or_wrong_target_never_accepts_current_claim(self):
        a=self.handle();q=self.request
        sig={'SYNTHETIC_OFFLINE':True,'review_id':'SYNTHETIC_PRIOR_REVIEW','reviewed_at':'2098-01-01T00:00:00Z',
             'active_root_sha256':self.registry.root_sha256(),'manifest_sha256':q['target_manifest']['sha256'],
             'manifest_path':str(self.R.physical(self.root,q['target_manifest']['path']))}
        ref=self.ref('15_hub_acceptance/foreign-result.json',sig)
        self.registry.rows.append({'canonical_accepted':True,'source':'signed_hub_acceptance_v3','manifest_sha256':q['target_manifest']['sha256'],
            'manifest_path':sig['manifest_path'],'acceptance_evidence_path':str(self.root/ref['path']),'acceptance_evidence_sha256':ref['sha256']})
        self.assertEqual(self.handle()['phase'],'CAPTURED_AWAITING_ACCEPTANCE');self.assertEqual(self.submit_calls,1)

    def test_notifier_hook_changes_only_main_and_creates_no_scheduler(self):
        import ast
        source = HERE / 'candidate/canonical_delivery_notification_dispatch.py'
        tree = ast.parse(source.read_text())
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
        originals=json.loads(Path(os.environ.get('QF_INTAKE_NOTIFIER_SOURCES','/workspace/engineering-review-source-update-r2/inspection/turn-source-readback.json')).read_bytes())
        original=next(r['content'] for r in originals if r['sha256']=='f99a846828ff4c82516ba7b2a67c3ceb3a86637d1ba7a14564d7aabcef3fb061')
        self.assertEqual(hashlib.sha256(original.encode()).hexdigest(),'f99a846828ff4c82516ba7b2a67c3ceb3a86637d1ba7a14564d7aabcef3fb061')
        functions=lambda t:{n.name:ast.dump(n,include_attributes=False) for n in t.body if isinstance(n,ast.FunctionDef)}
        a,b=functions(ast.parse(original)),functions(tree)
        self.assertEqual(a.keys(),b.keys());self.assertEqual({n for n in a if a[n]!=b[n]},{'main'})
        self.assertEqual(sum(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'tick' for n in ast.walk(main)), 1)


if __name__ == '__main__':
    unittest.main()
