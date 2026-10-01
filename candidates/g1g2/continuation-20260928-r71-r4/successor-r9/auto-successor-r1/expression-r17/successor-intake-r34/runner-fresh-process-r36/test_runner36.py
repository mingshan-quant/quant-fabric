"""Local synthetic subprocess tests. All scratch writes remain under HERE."""
import ast
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
RUNNER = HERE / 'research_settlement_runner_r36.py'
RELAY = HERE / 'research_settlement_relay.readonly.py'
CHOICES = HERE / 'choices_contract22.readonly.py'

HELPER = r'''
import os, sys, types
import research_settlement_relay as R
from pathlib import Path
INSTALLED_SOURCES34_SHA256 = FACTORY_PIN
def loaded():
    R.require('_synthetic_loaded_proof' not in sys.modules, 'synthetic_factory_requires_fresh')
    sys.modules['_synthetic_loaded_proof'] = types.ModuleType('_synthetic_loaded_proof')
def prepare(root, out, release, sha, evidence_index, template, code_root=None):
    loaded()
    R.require(template == root / '04_reports/template.json' and template.read_bytes() == b'{}\n',
              'synthetic_exact_required_template')
    R.require(code_root is None, 'no_staged_fallback')
    intake = dict(predecessor_policy=R.decode(R.raw(root / 'event-copy.json'))['policy'],
        release=dict(path=str(release.relative_to(root)), sha256=sha),
        helper_sha256=R.sha(R.raw(Path(__file__))),
        reviewed_policy_template=dict(path=str(template.relative_to(root)), sha256=R.sha(R.raw(template))),
        source_pins={'research_development_finite_allocation.py': '45a32f83b75a0c3ab49d5ab0a5c53184a58fba652f1b2fde88600e5867c873dc'},
        evidence=[{'id':'governance_candidates:1', 'role':'governance_candidates'}],
        skeletons={'policy': {'research_profile': {'policy': {'timeout_seconds':60, 'max_tokens':100}},
                             'template':dict(path=str(template.relative_to(root)), sha256=R.sha(R.raw(template)))}})
    R.freeze(out / 'intake.json', intake)
    R.freeze(out / 'request.draft.txt', b'synthetic request')
    R.freeze(out / 'prepare-pid.json', {'pid':os.getpid(), 'template':str(template)})
    return {'native_called':False, 'signed':False, 'registered':False}
def installed(root, release, sha):
    loaded()
    R.require(R.sha(R.raw(release)) == sha, 'synthetic_release_hash')
    return types.SimpleNamespace(), {}
def current(root, F, intake):
    R.require('_synthetic_loaded_proof' in sys.modules, 'synthetic_current_requires_loaded')
    R.freeze(root / 'current-pid.json', {'pid':os.getpid()})
def pack(intake, sha, choices, receipt, receipt_sha):
    loaded()
    R.require(R.sha(R.raw(intake)) == sha and R.sha(R.raw(receipt)) == receipt_sha,
              'synthetic_exact_pack_inputs')
    result={'status':'NATIVE_BODY_PACKED_NOT_SIGNED_NOT_REGISTERED', 'pid':os.getpid()}
    R.freeze(intake.parent / 'native/packing-receipt.json', result)
    return result
'''

ADAPTER = r'''
import os, sys, types
from pathlib import Path
import research_settlement_relay as R
def loaded():
    R.require('_synthetic_loaded_proof' not in sys.modules, 'synthetic_adapter_requires_fresh')
    sys.modules['_synthetic_loaded_proof'] = types.ModuleType('_synthetic_loaded_proof')
def prepare(root, out, packed, engineering):
    loaded()
    R.raw(packed); R.raw(engineering)
    R.freeze(out / 'manifest.json', {'pid':os.getpid()})
    R.freeze(out / 'request.txt', b'synthetic review')
    return {'status':'PREPARED_NOT_SIGNED_NOT_REGISTERED', 'pid':os.getpid()}
def register(root, manifest, signature, event_id):
    loaded()
    R.raw(manifest); R.raw(signature)
    return {'status':'REGISTERED_READ_BACK_NOT_ACCEPTANCE', 'pid':os.getpid(),
            'replay':False, 'registry_mutated':False}
'''

GUARD = r'''
import research_settlement_relay as R
def validate(root, revision):
    R.checked(root, revision)
    R.freeze(root / 'guard-validated.json', {'called': True})
def reserve(root, directory, intent, value, revision):
    validate(root, revision)
    if intent.exists():
        return False
    R.freeze(intent, value)
    return True
def submission_window(root, directory, intent, value, revision):
    validate(root, revision)
    R.freeze(root / 'guard-submission.json', {'called':True})
'''


def load(path, name):
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return module


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='synthetic-', dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.fixture = self.root / 'fixtures'
        self.fixture.mkdir()
        relay_source = RELAY.read_text().replace("ROOT = Path('/opt/quant-fabric')",
                                                 "ROOT = Path(" + repr(str(self.root)) + ")")
        # Synthetic event projection only; no real platform state is consulted.
        relay_source += "\ndef event(root):\n    return decode(raw(root / 'event-copy.json'))\n"
        relay_source += "\nCONTINUATION = 'receiver-source-r34'\nCONTINUATION_SCHEMA = 'settlement_receiving_continuation37_v1'\ndef continuation_context(*args, **kwargs):\n    raise ValueError('synthetic_unsigned_continuation')\n"
        relay_path = self.fixture / 'research_settlement_relay.py'
        relay_path.write_text(relay_source)
        versioned_relay = self.root / '04_reports/research_settlement_relay_r37.py'
        versioned_relay.parent.mkdir()
        versioned_relay.write_text(relay_source)
        self.r = load(versioned_relay, 'synthetic_relay')
        self.env = patch.dict(os.environ, {'PYTHONPATH':str(self.fixture), 'TMPDIR':str(self.root)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.modules_patch = patch.dict(sys.modules, {'research_settlement_relay': self.r})
        self.modules_patch.start()
        self.addCleanup(self.modules_patch.stop)
        self.runner = load(RUNNER, 'runner36_synthetic_test')
        self.runner.R = self.r
        # Use a real new interpreter and an exact byte copy of candidate source.
        self.entry = self.root / '04_reports/candidate.py'
        # Test-only pins and root. Production has no environment bypass.
        entry_source = RUNNER.read_text().replace(self.runner.R37_SHA256, self.r.sha(versioned_relay.read_bytes()))
        entry_source = entry_source.replace("root = Path('/opt/quant-fabric')", "root = Path(" + repr(str(self.root)) + ")")
        self.r.freeze(self.entry, entry_source.encode())
        self.runner.__file__ = str(self.entry)
        self.event = {'event_id':'a' * 64,
                      'policy':{'path':'11_packages/research_supply/economic-loop-c01-finite-old/policy.json',
                                'sha256':'b' * 64}}
        self.directory = self.root / self.r.STATE / self.event['event_id']
        self.runner.protected(self.root, self.directory)
        self.r.freeze(self.directory / 'event.json', self.event)
        self.r.freeze(self.root / 'event-copy.json', self.event)
        self.report = self.root / '04_reports/events' / self.event['event_id']
        refs = {}
        for key, filename, data in (
            ('runner', 'candidate.py', self.entry.read_bytes()),
            ('policy_template', 'template.json', b'{}\n'),
            ('source_factory', 'factory.py', b'# synthetic factory fixture\n'),
            ('a1_qualification', 'a1.json', b'{}\n'),
            ('release', 'release.json', b'{}\n'),
            ('choices_contract', 'choices_contract22.py', CHOICES.read_bytes()),
            ('operating_resource_guard', 'guard.py', GUARD.encode()),
            ('operating_resource_revision', 'revision.json', b'{}\n'),
            ('evidence_index', 'evidence.json', b'{}\n'),
            ('research_feedback', 'feedback.txt', b'synthetic feedback')):
            target = self.root / '04_reports' / filename
            self.r.freeze(target, data)
            refs[key] = self.runner.reference(self.root, target)
        refs['relay'] = self.runner.reference(self.root, versioned_relay)
        helper = HELPER.replace('FACTORY_PIN', repr(refs['source_factory']['sha256']))
        for key, filename, data in (('intake_helper', 'helper.py', helper.encode()),
                                     ('qualification_adapter', 'adapter.py', ADAPTER.encode())):
            target = self.root / '04_reports' / filename
            self.r.freeze(target, data)
            refs[key] = self.runner.reference(self.root, target)
        scope = {key:refs[key] for key in ('intake_helper', 'source_factory', 'qualification_adapter',
                                         'a1_qualification', 'policy_template')}
        scope['source_manifest'] = refs['release']
        eng = self.root / '04_reports/engineering.json'
        self.r.freeze(eng, {'finite_receiver_source_binding_v2':scope, 'files':list(scope.values())})
        refs['engineering_manifest'] = self.runner.reference(self.root, eng)
        self.config = dict(refs, reports='04_reports/events', pinned_inputs=list(refs.values()),
            schema_version='research_settlement_receiver_v1', enabled=True,
            eligible_predecessors=[self.event['policy']],
            expires_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
            authorization={'native_max_calls':6, 'automatic_paid_retries':0, 'parallel':1})
        self.r.freeze(self.directory / 'config.json', self.config)
        self.r.freeze(self.directory / 'received.json',
            {'event_id':self.event['event_id'], 'config_sha256':self.r.sha(self.r.raw(self.directory / 'config.json'))})
        self.r.freeze(self.report / 'evidence-index.json', {})
        self.receipt = self.report / 'governance/capture/x/y/receipt.json'
        self.r.freeze(self.receipt, {'synthetic':True})
        self.r.freeze(self.report / 'intake/choices.json', {})

    def phase(self, name, **kwargs):
        return self.runner.fresh_phase(self.root, self.directory, self.config,
                                       self.event, self.report, name, **kwargs)

    def prepare(self):
        self.phase('prepare')

    def failures(self, phase):
        path = self.directory / 'fresh-phases' / phase / 'attempt-1'
        self.assertTrue((path / 'launch-intent.json').is_file())
        exit_value = self.r.decode(self.r.raw(path / 'exit.json'))
        self.assertNotEqual(exit_value['returncode'], 0)
        return self.r.raw(path / 'stderr.raw').decode()

    def test_five_real_interpreters_required_template_and_no_parent_proof(self):
        self.prepare()
        self.phase('current')
        packed = self.phase('pack', receipt=self.receipt)
        prepared = self.phase('adapter-prepare')
        signature = self.root / '04_reports/synthetic-signature.json'
        self.r.freeze(signature, {'synthetic_not_signature':True})
        final = self.report / 'independent-final.txt'
        self.r.freeze(final, {'signature_path':str(signature), 'registry_event_id':'synthetic-event'})
        result = self.runner.finish_registration(self.root, self.report, self.config,
                                                 self.event, self.directory)
        self.assertEqual(result['status'], 'REGISTERED_AWAITING_ORIGINAL_OBSERVER')
        registered = self.r.decode(self.r.raw(self.directory / 'registration-result.json'))
        prepare_pid = self.r.decode(self.r.raw(self.report / 'intake/prepare-pid.json'))
        self.assertEqual(prepare_pid['template'], str(self.root / self.config['policy_template']['path']))
        pids = {prepare_pid['pid'], self.r.decode(self.r.raw(self.root / 'current-pid.json'))['pid'],
                packed['pid'], prepared['pid'], registered['pid']}
        self.assertEqual(len(pids), 5)
        self.assertNotIn(os.getpid(), pids)
        self.assertNotIn('_synthetic_loaded_proof', sys.modules)
        self.assertNotIn('replay', registered)

    def test_same_interpreter_reproduces_factory_collision(self):
        with patch.dict(sys.modules, {'research_settlement_relay':self.r}):
            helper = self.runner.module(self.root, self.config['intake_helper'], 'test_helper')
        try:
            helper.installed(self.root, self.root / self.config['release']['path'],
                             self.config['release']['sha256'])
            with self.assertRaisesRegex(ValueError, 'synthetic_factory_requires_fresh'):
                helper.installed(self.root, self.root / self.config['release']['path'],
                                 self.config['release']['sha256'])
        finally:
            sys.modules.pop('_synthetic_loaded_proof', None)

    def test_template_missing_pin_stops_before_launch(self):
        self.config['pinned_inputs'].remove(self.config['policy_template'])
        self.refreeze_config()
        with self.assertRaisesRegex(ValueError, 'explicit_interface_pin:policy_template'):
            self.phase('prepare')
        self.assertFalse((self.directory / 'fresh-phases').exists())

    def test_required_template_config_field_cannot_be_omitted(self):
        self.config.pop('policy_template')
        self.refreeze_config()
        with self.assertRaisesRegex(ValueError, 'explicit_interface_pin:policy_template'):
            self.phase('prepare')
        self.assertFalse((self.directory / 'fresh-phases').exists())

    def test_intent_and_request_exist_before_real_child_starts(self):
        popen = self.runner.subprocess.Popen
        def spawn(args, **kwargs):
            request = Path(args[args.index('--fresh-phase') + 1])
            intent = self.r.decode(self.r.raw(request.parent / 'launch-intent.json'))
            self.assertEqual(intent['args'], args)
            self.assertEqual(intent['request_sha256'], self.r.sha(self.r.raw(request)))
            return popen(args, **kwargs)
        with patch.object(self.runner.subprocess, 'Popen', side_effect=spawn) as started:
            self.prepare()
        self.assertEqual(started.call_count, 1)

    def test_os_spawn_failure_persists_exit_without_internal_retry(self):
        with patch.object(self.runner.subprocess, 'Popen', side_effect=OSError('synthetic_spawn_error')) as spawn:
            with self.assertRaises(self.runner.RecoveryPending):
                self.phase('prepare')
        self.assertEqual(spawn.call_count, 1)
        attempt = self.directory / 'fresh-phases/prepare/attempt-1'
        value = self.r.decode(self.r.raw(attempt / 'exit.json'))
        self.assertIsNone(value['returncode'])
        self.assertIn('synthetic_spawn_error', value['error'])

    def test_r34_actual_source_api_signatures_readonly(self):
        expected = {
            'prepare_native_intake34.py': {
                'prepare':['root', 'out', 'release', 'release_sha', 'evidence_index', 'template', 'code_root'],
                'installed':['root', 'release', 'release_sha', 'code_root'],
                'current':['root', 'F', 'intake'],
                'pack':['intake_path', 'intake_sha', 'choices_path', 'capture_path', 'capture_sha']},
            'installed_sources34.py': {
                'installed':['root', 'manifest_path', 'manifest_sha'], 'recheck':['root', 'proof']},
            'qualification_adapter34.py': {
                'prepare':['root', 'out', 'packed_path', 'engineering_manifest_path'],
                'register':['root', 'manifest_path', 'signature_path', 'event_id']}}
        for filename, methods in expected.items():
            tree = ast.parse((HERE.parent / filename).read_bytes())
            functions = {n.name:n for n in tree.body if isinstance(n, ast.FunctionDef)}
            for name, parameters in methods.items():
                with self.subTest(file=filename, function=name):
                    self.assertEqual([a.arg for a in functions[name].args.args], parameters)
            if filename == 'prepare_native_intake34.py':
                self.assertEqual(len(functions['prepare'].args.defaults), 1)

    def test_receiver_template_mismatch_failclosed(self):
        template = self.root / self.config['policy_template']['path']
        template.write_bytes(b'{"changed":true}\n')
        self.config['policy_template'] = self.runner.reference(self.root, template)
        # Even with an internally consistent config, the frozen receiver ref differs.
        self.config['pinned_inputs'] = [r for r in self.config['pinned_inputs'] if r['path'] != '04_reports/template.json']
        self.config['pinned_inputs'].append(self.config['policy_template'])
        self.refreeze_config()
        with self.assertRaises(self.runner.RecoveryPending):
            self.phase('prepare')
        self.assertIn('exact_receiver_config_binding', self.failures('prepare'))
        self.assertFalse((self.report / 'intake/intake.json').exists())

    def refreeze_config(self):
        for name in ('config.json', 'received.json'):
            (self.directory / name).unlink()
        self.r.freeze(self.directory / 'config.json', self.config)
        self.r.freeze(self.directory / 'received.json',
            {'event_id':self.event['event_id'], 'config_sha256':self.r.sha(self.r.raw(self.directory / 'config.json'))})

    def test_config_source_mismatch_cannot_pack_intake_release(self):
        self.prepare()
        intake = self.report / 'intake/intake.json'
        value = self.r.decode(self.r.raw(intake))
        value['release']['sha256'] = '0' * 64
        intake.write_bytes(self.r.encoded(value))
        with self.assertRaises(self.runner.RecoveryPending):
            self.phase('pack', receipt=self.receipt)
        self.assertIn('exact_config_intake_binding', self.failures('pack'))

    def test_hash_drift_stops_before_child(self):
        self.prepare()
        (self.root / self.config['intake_helper']['path']).write_bytes(b'raise RuntimeError("tampered")')
        with self.assertRaisesRegex(ValueError, 'hash:'):
            self.phase('current')
        self.assertFalse((self.directory / 'fresh-phases/current').exists())

    def test_real_typed_guards_preserved_and_source35_fails_old_identity(self):
        self.prepare()
        self.runner.configure_interfaces(self.root, self.config)
        c = self.runner.C
        intake = self.r.decode(self.r.raw(self.report / 'intake/intake.json'))
        now = datetime.now(timezone.utc)
        choices = dict(allocate=True, exclusive_new_reservation=True,
            policy_id='economic-loop-c01-finite-new', decision_id='new-decision', resource_id='new-resource',
            at_utc=(now - timedelta(seconds=2)).isoformat(),
            not_before=(now - timedelta(seconds=1)).isoformat(),
            expires_at=(now + timedelta(minutes=1)).isoformat(), resource_source_ids=['governance_candidates:1'],
            caps={'max_proposals':1, 'max_economic_executions':0, 'max_model_seconds':60,
                  'max_task_seconds':60, 'max_concurrent_executions':1, 'max_output_tokens_per_call':100})
        c.validate(intake, choices)
        for change, error in (({'policy_id':'economic-loop-c01-finite-old'}, 'new_policy_not_predecessor'),
                              ({'decision_id':'d'*82}, 'decision_id'),
                              ({'expires_at':(now - timedelta(minutes=1)).isoformat()}, 'absolute_window')):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                c.validate(intake, dict(choices, **change))
        bad = dict(choices, caps=dict(choices['caps'], max_proposals=True))
        with self.assertRaisesRegex(ValueError, 'cap:max_proposals'):
            c.validate(intake, bad)
        intake['source_pins']['research_development_finite_allocation.py'] = 'faea522e5393ae78e0b8eb7d8b0fd577bce411063dcef6cd588c48259a78238c'
        with self.assertRaisesRegex(ValueError, 'accepted_source21_F_pin'):
            c.prompt(intake)

    def test_resource_hooks_are_bound_to_explicit_config(self):
        self.runner.configure_interfaces(self.root, self.config)
        intent = self.directory / 'native-attempts/governance/launch-intent.json'
        self.assertTrue(self.runner.reserve_native(self.root, self.directory, intent, {'synthetic':True}))
        self.runner.check_native_window(self.directory)
        self.assertTrue((self.root / 'guard-validated.json').is_file())
        self.assertTrue((self.root / 'guard-submission.json').is_file())
        self.assertFalse(self.runner.reserve_native(self.root, self.directory, intent, {'synthetic':True}))

    def test_revision_ref_need_not_create_manifest_hash_cycle(self):
        self.config['pinned_inputs'].remove(self.config['operating_resource_revision'])
        self.refreeze_config()
        self.runner.configure_interfaces(self.root, self.config)
        self.phase('event')

    def test_event_guard_uses_fresh_installed_config_closure(self):
        self.phase('event')
        self.prepare()
        attempt = self.directory / 'fresh-phases/event/attempt-1'
        result = self.r.decode(self.r.raw(attempt / 'result.json'))
        self.assertEqual(result['result']['status'], 'EVENT_CHECKED_NOT_AUTHORITY')
        self.assertNotIn('_synthetic_loaded_proof', sys.modules)

    def test_existing_native_intent_never_submits_again_on_capture_failure(self):
        self.runner.configure_interfaces(self.root, self.config)
        template_path = self.root / '04_reports/native-template.json'
        args = ['systemd-run', '--unit=old-unit', '--property=ProtectSystem=strict',
                '--property=ProtectHome=yes', '/usr/bin/env',
                '-u', 'HERMES_YOLO', '-u', 'HERMES_ACCEPT_HOOKS', 'synthetic-never-executed',
                '--task-id', 'mission', '--source-id', 'source', '--run-id', 'old',
                '--attempt-id', 'old', '--authorization-ref', 'old',
                '--query-file', str(self.root / 'old/request.txt'),
                '--state-dir', str(self.root / 'old/capture'), '--']
        self.r.freeze(template_path, {'args':args})
        template_ref = self.runner.reference(self.root, template_path)
        intent = self.directory / 'native-attempts/governance/launch-intent.json'
        self.r.freeze(intent, {'synthetic_existing_unknown_submission':True})
        with patch.object(self.runner.subprocess, 'run', side_effect=AssertionError('no native submit')) as submit:
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, 'native_capture_schema'):
                    self.runner.native(self.root, self.report / 'governance', template_ref,
                        'synthetic exact request', 'intake-sha256:synthetic',
                        self.event['event_id'][:20] + '-gov', control_dir=self.directory)
            submit.assert_not_called()
        self.assertTrue(intent.exists())

    def test_process_allocation_routes_every_loaded_proof_to_child(self):
        (self.report / 'intake/choices.json').unlink()
        self.config.update(governance_invocation=self.config['evidence_index'],
                           acceptor_invocation=self.config['evidence_index'])
        self.refreeze_config()
        now = datetime.now(timezone.utc)
        choices = dict(allocate=True, exclusive_new_reservation=True,
            policy_id='economic-loop-c01-finite-new', decision_id='new-decision', resource_id='new-resource',
            at_utc=(now - timedelta(seconds=2)).isoformat(),
            not_before=(now - timedelta(seconds=1)).isoformat(),
            expires_at=(now + timedelta(minutes=1)).isoformat(), resource_source_ids=['governance_candidates:1'],
            caps={'max_proposals':1, 'max_economic_executions':0, 'max_model_seconds':60,
                  'max_task_seconds':60, 'max_concurrent_executions':1, 'max_output_tokens_per_call':100})
        signature = self.root / '04_reports/synthetic-signature.json'
        self.r.freeze(signature, {'not_a_real_signature':True})
        review = dict(signature_path=str(signature), registry_event_id='synthetic-event')
        # Native is not executed in this test. Helpers/adapters are explicit synthetic fixtures.
        with patch.object(self.runner, 'native', side_effect=[
                (self.receipt, json.dumps(choices)), (self.receipt, json.dumps(review))]) as native:
            result = self.runner.process(self.root, self.directory / 'event.json', self.config)
        self.assertEqual(native.call_count, 2)
        self.assertEqual(result['status'], 'REGISTERED_AWAITING_ORIGINAL_OBSERVER')
        self.assertEqual({p.name for p in (self.directory / 'fresh-phases').iterdir()},
                         self.runner.FRESH_PHASES)
        self.assertNotIn('_synthetic_loaded_proof', sys.modules)

    def test_registration_failure_retains_intent_and_no_internal_retry(self):
        self.prepare()
        self.phase('pack', receipt=self.receipt)
        self.phase('adapter-prepare')
        adapter_path = self.root / self.config['qualification_adapter']['path']
        data = adapter_path.read_text().replace("loaded()\n    R.raw(manifest)",
            "loaded()\n    R.freeze(root / 'synthetic-registration-effect.json', {'unknown':True})\n    raise RuntimeError('register_after_effect')\n    R.raw(manifest)", 1)
        old = self.config['qualification_adapter']
        adapter_path.write_text(data)
        new = self.runner.reference(self.root, adapter_path)
        self.config['qualification_adapter'] = new
        self.config['pinned_inputs'] = [new if r == old else r for r in self.config['pinned_inputs']]
        self.refreeze_config()
        signature = self.root / '04_reports/synthetic-signature.json'
        self.r.freeze(signature, {'not_a_signature':True})
        self.r.freeze(self.report / 'independent-final.txt',
            dict(signature_path=str(signature), registry_event_id='synthetic-event'))
        with self.assertRaises(self.runner.RecoveryPending) as raised:
            self.runner.finish_registration(self.root, self.report, self.config,
                                             self.event, self.directory)
        self.assertEqual(raised.exception.status, 'REGISTRATION_OUTCOME_UNKNOWN')
        self.assertTrue((self.directory / 'registration-intent.json').is_file())
        self.assertTrue((self.root / 'synthetic-registration-effect.json').is_file())
        self.assertIn('register_after_effect', self.failures('adapter-register'))
        self.assertEqual(len(list((self.directory / 'fresh-phases/adapter-register').glob('attempt-*'))), 1)

    def test_child_nonzero_early_artifact_retained_no_internal_retry(self):
        helper_path = self.root / self.config['intake_helper']['path']
        data = helper_path.read_text().replace("loaded()\n    R.require(template", "loaded()\n    R.freeze(root / 'early-artifact.json', {'retained':True})\n    raise ValueError('synthetic_failclosed')\n    R.require(template", 1)
        self.rebind_helper(data)
        with self.assertRaises(self.runner.RecoveryPending):
            self.phase('prepare')
        self.assertTrue((self.root / 'early-artifact.json').exists())
        self.assertIn('synthetic_failclosed', self.failures('prepare'))
        self.assertEqual(len(list((self.directory / 'fresh-phases/prepare').glob('attempt-*'))), 1)

    def rebind_helper(self, data):
        helper_path = self.root / self.config['intake_helper']['path']
        helper_path.write_text(data)
        old = self.config['intake_helper']
        new = self.runner.reference(self.root, helper_path)
        self.config['intake_helper'] = new
        self.config['pinned_inputs'] = [new if ref == old else ref for ref in self.config['pinned_inputs']]
        eng = self.root / self.config['engineering_manifest']['path']
        value = self.r.decode(self.r.raw(eng))
        value['finite_receiver_source_binding_v2']['intake_helper'] = new
        value['files'] = [new if ref == old else ref for ref in value['files']]
        eng.write_bytes(self.r.encoded(value))
        old_eng = self.config['engineering_manifest']
        new_eng = self.runner.reference(self.root, eng)
        self.config['engineering_manifest'] = new_eng
        self.config['pinned_inputs'] = [new_eng if ref == old_eng else ref for ref in self.config['pinned_inputs']]
        self.refreeze_config()

    def test_timeout_child_reaped_exit_persisted(self):
        helper_path = self.root / self.config['intake_helper']['path']
        data = helper_path.read_text().replace("loaded()\n    R.require(template", "loaded()\n    import time\n    R.freeze(root / 'early-artifact.json', {'retained':True})\n    time.sleep(10)\n    R.require(template", 1)
        self.rebind_helper(data)
        self.runner.PHASE_TIMEOUT_SECONDS = 0.4
        with self.assertRaises(self.runner.RecoveryPending):
            self.phase('prepare')
        attempt = self.directory / 'fresh-phases/prepare/attempt-1'
        value = self.r.decode(self.r.raw(attempt / 'exit.json'))
        self.assertTrue(value['timed_out'])
        self.assertEqual(value['returncode'], -9)
        pid = self.r.decode(self.r.raw(attempt / 'started.json'))['pid']
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        self.assertTrue((self.root / 'early-artifact.json').exists())

    def test_phase_attempt_limit(self):
        self.prepare()
        for _ in range(3):
            # current fixture writes an immutable PID, so later attempts fail closed.
            try:
                self.phase('current')
            except self.runner.RecoveryPending:
                pass
        with self.assertRaisesRegex(ValueError, 'finite_phase_attempt_bound'):
            self.phase('current')

    def test_unknown_operation_never_launches(self):
        with self.assertRaisesRegex(ValueError, 'finite_phase_operation'):
            self.phase('native')
        self.assertFalse((self.directory / 'fresh-phases').exists())

    def source_context_fixture(self, name='receiver-source-r34'):
        directory = self.directory / 'repairs' / name
        self.r.freeze(directory / 'event.json', self.r.raw(self.directory / 'event.json'))
        self.r.freeze(directory / 'config.json', self.config)
        self.r.freeze(directory / 'received.json',
            dict(event_id=self.event['event_id'],
                 config_sha256=self.r.sha(self.r.raw(directory / 'config.json')),
                 original_event=self.runner.reference(self.root, self.directory / 'event.json'),
                 original_received=self.runner.reference(self.root, self.directory / 'received.json'),
                 authorization='ONE_EXPLICIT_DECISION_ID_CORRECTION', accepted=True))
        return directory

    def test_source_continuation_reserved_but_unsigned_scope_never_runs(self):
        directory = self.source_context_fixture()
        old_config = self.r.raw(self.directory / 'config.json')
        old_received = self.r.raw(self.directory / 'received.json')
        with patch.object(self.runner.subprocess, 'Popen', side_effect=AssertionError('no child')) as spawn:
            with self.assertRaises(self.runner.RecoveryPending) as raised:
                self.runner.fresh_phase(self.root, directory, self.config, self.event,
                                         self.report, 'prepare')
            self.assertEqual(raised.exception.status, 'SOURCE_CONTINUATION_INTERFACE_PENDING')
            spawn.assert_not_called()
        self.assertFalse((directory / 'fresh-phases').exists())
        self.assertEqual(self.r.raw(self.directory / 'config.json'), old_config)
        self.assertEqual(self.r.raw(self.directory / 'received.json'), old_received)

    def test_arbitrary_repair_is_not_a_source_continuation(self):
        directory = self.source_context_fixture('some-other-repair')
        with self.assertRaisesRegex(ValueError, 'phase_repair_scope'):
            self.runner.phase_context(self.root, directory, self.config, self.event, self.report)

    def test_source_continuation_cli_reports_pending_nonzero_and_no_effects(self):
        directory = self.source_context_fixture()
        result = self.runner.subprocess.run(
            [sys.executable, '-B', str(self.entry), '--source-continuation', str(directory),
             '--event', str(directory / 'event.json'), '--config', str(directory / 'config.json')],
            capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 75)
        self.assertEqual(json.loads(result.stdout)['status'], 'SOURCE_CONTINUATION_INTERFACE_PENDING')
        self.assertFalse((directory / 'fresh-phases').exists())

    def test_source_context_cannot_recover_native_before_signed_interface_gate(self):
        directory = self.source_context_fixture()
        self.r.freeze(directory / 'native-attempts/acceptor/launch-intent.json',
                      {'synthetic_existing_intent':True})
        with patch.object(self.runner, 'recover_native', side_effect=AssertionError('no native recovery')) as recover:
            with self.assertRaises(self.runner.RecoveryPending) as raised:
                self.runner.process(self.root, directory / 'event.json', self.config)
            self.assertEqual(raised.exception.status, 'SOURCE_CONTINUATION_INTERFACE_PENDING')
            recover.assert_not_called()
        self.assertFalse((directory / 'registration-intent.json').exists())

    def test_preserved_functions_ast_equal_original_native_and_guards(self):
        old_tree = ast.parse((HERE / 'research_settlement_runner_r1.readonly.py').read_bytes())
        new_tree = ast.parse(RUNNER.read_bytes())
        old = {n.name:ast.dump(n, include_attributes=False) for n in old_tree.body if isinstance(n, ast.FunctionDef)}
        new = {n.name:ast.dump(n, include_attributes=False) for n in new_tree.body if isinstance(n, ast.FunctionDef)}
        for name in ('native', 'recover_native', 'reserve_native', 'check_native_window',
                     'repair_context', 'protected', 'preserve_partial', 'main'):
            with self.subTest(name=name):
                self.assertEqual(new[name], old[name])


if __name__ == '__main__':
    unittest.main(verbosity=2)
