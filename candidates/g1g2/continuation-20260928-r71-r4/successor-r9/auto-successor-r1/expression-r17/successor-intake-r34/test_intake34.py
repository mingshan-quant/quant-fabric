"""Synthetic offline integration tests, never independent qualification."""
import ast
from contextlib import nullcontext
import copy
import hashlib
import importlib.util
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parent.parent / 'intake-identity-r15/prepare_native_intake22.py'
ORIGINAL_SHA = '3562bab82685d8389af94d10f6cf11a0d0ca70e61331a0f4077aa942c400aac9'
spec = importlib.util.spec_from_file_location('intake34_under_test', HERE / 'prepare_native_intake34.py')
H = importlib.util.module_from_spec(spec)
spec.loader.exec_module(H)
FACTORY_SOURCE = b'from intake34_test_factory import installed, recheck\n'


class Layout:
    def __init__(self, root):
        self.root = root
        self.calls = []
        self.factory_calls = []
        self.recheck_calls = []
        self.checked_templates = []
        self.registry_sha = 'a' * 64
        self.renderer = self.write('10_scripts/deterministic_hypothesis_dsl.py', b'# synthetic renderer\n')
        self.pins = {'deterministic_hypothesis_dsl.py': self.renderer['sha256']}
        self.release = root / '04_reports/current-source/manifest.json'
        self.write('04_reports/current-source/manifest.json', H.encoded({'synthetic': True}))
        self.release_sha = H.sha(H.raw(self.release))
        self.signature = self.write('04_reports/current-source/signature.json', H.encoded({'synthetic': True}))
        self.old_template = self.write('04_reports/old/template.json', H.encoded({
            'materializer': {'dsl_source': {'path': '10_scripts/old.py', 'sha256': 'b' * 64}}}))
        self.template = root / '04_reports/reviewed/template.json'
        self.template_ref = self.write('04_reports/reviewed/template.json', H.encoded({
            'materializer': {'dsl_source': self.renderer}}))
        self.parent = self.write('04_reports/old/parent.json', H.encoded({'expires_at': '2000-01-01T00:00:00+00:00'}))
        source = self.write('04_reports/old/source.json', H.encoded({'synthetic': True}))
        self.qualification_refs = [self.write('04_reports/old/q%d.json' % i, H.encoded({'q': i}))
                                   for i in range(7)]
        self.material = dict(source_inputs={'source': source}, specification_reference=source,
                             projection_reference=source, qualification_references=self.qualification_refs)
        self.old = {key: 'retained:' + key for key in H.SAFE_FIELDS}
        self.old.update(template=self.old_template, mission_source=source, sop_source=source,
                        worker_identity='existing-worker', batch_id='old-batch',
                        operational_allocation={'predecessor_envelope': self.parent})
        self.old_ref = self.write('04_reports/old/policy.json', H.encoded(self.old))
        self.write('04_reports/old/registration-intent.json', H.encoded({'bindings': {'material': self.material}}))
        self.registry = {'development_supply': dict(self.old_ref, initial_material=source)}
        self.write('14_ledgers/supply.json', H.encoded(self.registry))
        self.evidence_path = root / '04_reports/evidence/index.json'
        self.write('04_reports/evidence/index.json', H.encoded({
            'governance_candidates': [source], 'jev_scope_only': [], 'context_only': []}))
        self.proof = dict(schema_version='installed_source_closure34_readback_v1',
                          source_manifest=H.ref(root, self.release), signature=self.signature,
                          registry_event_id='synthetic-event', registry_event_sha256='c' * 64,
                          active_root_sha256=self.registry_sha, source_pins=self.pins,
                          policy_epoch_used_for_source_identity=False,
                          candidate_independently_accepted=False, new_allocation=False,
                          resource_reset=False, registered=False,
                          remaining_gate='Synthetic only; independent qualification still required.')
        legacy = types.SimpleNamespace(read_reference=self.read_reference, decode=H.decode,
                                       canonical_floor=lambda root: 17)
        self.F = types.SimpleNamespace(
            legacy=legacy, BATCH='new-batch', SCHEMA='finite-v1', RESOURCE_SCHEMA='resource-v1',
            DECISION_SCHEMA='decision-v1', ROLE='research', MISSION='same-mission', REGISTRY='14_ledgers/supply.json',
            physical=lambda root, name: root / name,
            old07=lambda root: copy.deepcopy(self.old_ref),
            read_registry=lambda root: H.raw(root / '14_ledgers/supply.json'),
            settled_predecessor=lambda *args: self.calls.append('settled_predecessor'),
            quiescent=lambda *args: self.calls.append('quiescent'),
            object_ref=lambda root, reference: H.decode(self.read_reference(root, reference)),
            timestamp=lambda value: H.datetime.fromisoformat(value),
            directory=lambda policy: self.calls.append('directory'),
            validate_policy=lambda *args: self.calls.append('validate_policy'),
            read_decision=lambda root, bindings: H.decode(self.read_reference(root, bindings['decision'])),
            resource=lambda *args: self.calls.append('resource'),
            material=lambda *args: self.calls.append('material'))
        self.modules = {
            'intake34_test_factory': types.SimpleNamespace(installed=self.installed, recheck=self.recheck),
            'research_development_supply': types.SimpleNamespace(lock=self.lock),
            'research_development_material_reopen': types.SimpleNamespace(
                initial_material=lambda *args: {'descriptor': copy.deepcopy(self.material)}),
            'research_development_governance': types.SimpleNamespace(desired_worker_identity=lambda root: 'existing-worker'),
            'research_proposal_interface': types.SimpleNamespace(interface_descriptor=lambda root: {'synthetic': 'interface'}),
            'research_supply_versions': types.SimpleNamespace(
                consumer_descriptor=lambda root: {'synthetic': 'consumer'},
                verify_current=lambda *args: self.calls.append('verify_current')),
            'research_material_contract': types.SimpleNamespace(
                descriptor=lambda root: {'synthetic': 'contract'}, verify_binding=self.verify_binding),
            'canonical_delivery_registry': types.SimpleNamespace(root_sha256=lambda: self.registry_sha),
        }

    def write(self, relative, value):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
        return H.ref(self.root, path)

    def read_reference(self, root, reference):
        data = H.raw(root / reference['path'])
        H.require(H.sha(data) == reference['sha256'], 'synthetic_reference_hash')
        return data

    def installed(self, root, release, release_sha):
        self.factory_calls.append((root, release, release_sha))
        H.require(root == self.root and release == self.release and release_sha == self.release_sha,
                  'synthetic_factory_arguments')
        return self.F, copy.deepcopy(self.proof)

    def lock(self, path):
        self.calls.append('lock:' + path.name)
        return nullcontext()

    def recheck(self, root, binding):
        self.recheck_calls.append((root, copy.deepcopy(binding)))
        H.require(root == self.root, 'synthetic_recheck_root')
        return copy.deepcopy(self.proof)

    def verify_binding(self, root, policy):
        self.checked_templates.append(copy.deepcopy(policy['template']))
        template = H.decode(self.read_reference(root, policy['template']))
        renderer = template['materializer']['dsl_source']
        H.require(renderer == self.renderer, 'synthetic_current_renderer')
        self.read_reference(root, renderer)


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='intake34-synthetic-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.layout = Layout(self.root)
        original_raw = H.raw

        def source_raw(path, limit=1048576):
            if Path(path) == HERE / 'installed_sources34.py':
                return FACTORY_SOURCE
            return original_raw(path, limit)

        for context in (patch.dict(sys.modules, self.layout.modules),
                        patch.object(H, 'raw', side_effect=source_raw),
                        patch.object(H, 'INSTALLED_SOURCES34_SHA256', H.sha(FACTORY_SOURCE))):
            context.start()
            self.addCleanup(context.stop)
        self.out = self.root / '04_reports/intake'

    def prepare(self, template=None, code_root=None):
        return H.prepare(self.root, self.out, self.layout.release, self.layout.release_sha,
                         self.layout.evidence_path, template or self.layout.template, code_root)

    def ready_pack(self):
        result = self.prepare()
        intake_path = self.root / result['intake']['path']
        choices = dict(allocate=True, exclusive_new_reservation=True, policy_id='synthetic-policy',
                       decision_id='synthetic-decision', resource_id='synthetic-resource',
                       at_utc='2026-10-01T00:00:00+00:00', not_before='2026-10-01T00:00:00+00:00',
                       expires_at='2026-10-02T00:00:00+00:00',
                       resource_source_ids=['governance_candidates:1'],
                       caps={key: 1 for key in H.CAPS})
        choices_path = self.out / 'choices.json'
        choices_path.write_bytes(H.encoded(choices))
        return intake_path, result['intake']['sha256'], choices_path, self.out / 'capture.json', 'd' * 64

    def test_prepare_current_source_and_new_template(self):
        before = H.raw(self.root / self.layout.old_ref['path'])
        result = self.prepare()
        intake = H.decode(H.raw(self.root / result['intake']['path']))
        self.assertEqual(intake['schema_version'], 'finite_native_intake_v2')
        self.assertEqual(intake['helper_sha256'], H.sha(H.raw(HERE / 'prepare_native_intake34.py')))
        self.assertEqual(intake['release'], self.layout.proof['source_manifest'])
        self.assertEqual(intake['source_acceptance_binding'], self.layout.proof)
        self.assertEqual(intake['reviewed_policy_template'], self.layout.template_ref)
        self.assertEqual(intake['skeletons']['policy']['template'], self.layout.template_ref)
        self.assertEqual(intake['skeletons']['decision']['policy']['template'], self.layout.template_ref)
        self.assertEqual(H.raw(self.root / self.layout.old_ref['path']), before)
        self.assertEqual(len(self.layout.factory_calls), 1)
        self.assertEqual(len(self.layout.recheck_calls), 1)
        self.assertTrue(all(call == (self.root, self.layout.release, self.layout.release_sha)
                            for call in self.layout.factory_calls))
        self.assertEqual(self.layout.checked_templates, [self.layout.template_ref])
        self.assertEqual(sum(call.startswith('lock:') for call in self.layout.calls), 2)
        self.assertEqual(intake['unresolved']['allocate'], None)
        self.assertTrue(all(value is None for value in intake['unresolved']['caps'].values()))

    def test_pack_current_source_revalidated_and_guards_called(self):
        args = self.ready_pack()
        before = len(self.layout.factory_calls)
        capture = dict(authority='capture_only_not_acceptance', files={})
        with patch.object(H, 'native_capture', return_value=capture) as native:
            receipt = H.pack(*args)
        native.assert_called_once_with(self.root, args[3], args[4], args[1], H.raw(args[2]), self.layout.F.MISSION)
        self.assertEqual(len(self.layout.factory_calls) - before, 1)
        self.assertEqual(len(self.layout.recheck_calls), 3)
        self.assertEqual(receipt['source_acceptance_binding'], self.layout.proof)
        self.assertEqual(receipt['source_pins'], self.layout.pins)
        self.assertFalse(receipt['acceptance'])
        self.assertFalse(receipt['registered'])
        self.assertFalse(receipt['signed'])
        self.assertIn('material', self.layout.calls)
        self.assertIn('resource', self.layout.calls)
        self.assertIn('verify_current', self.layout.calls)
        self.assertEqual(sum(call.startswith('lock:') for call in self.layout.calls), 4)
        policy = H.decode(H.raw(self.root / receipt['policy']['path']))
        self.assertEqual(policy['template'], self.layout.template_ref)
        self.assertEqual(policy['resource_bound']['maximum_reserved_worker_seconds'], 2)

    def test_wrong_factory_hash_prepare_and_pack(self):
        args = self.ready_pack()
        with patch.object(H, 'INSTALLED_SOURCES34_SHA256', '0' * 64):
            with self.assertRaisesRegex(ValueError, 'installed_sources34_pin'):
                self.prepare()
            with self.assertRaisesRegex(ValueError, 'installed_sources34_pin'):
                H.pack(*args)

    def test_staged_sources_refused(self):
        with self.assertRaisesRegex(ValueError, 'no_staged_or_17_source_fallback'):
            self.prepare(code_root=self.root)
        args = self.ready_pack()
        intake = H.decode(H.raw(args[0]))
        intake['source_identity_status'] = 'STAGED_NOT_INSTALLED'
        args[0].write_bytes(H.encoded(intake))
        with self.assertRaisesRegex(ValueError, 'source_status'):
            H.pack(args[0], H.sha(H.raw(args[0])), *args[2:])

    def test_wrong_source_manifest_binding(self):
        self.layout.proof['source_manifest']['sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'source_manifest_binding'):
            self.prepare()

    def test_wrong_source_proof_schema(self):
        self.layout.proof['schema_version'] = 'legacy-policy-epoch'
        with self.assertRaisesRegex(ValueError, 'source_acceptance_binding'):
            self.prepare()

    def test_prepare_and_pack_factory_fresh_process_only(self):
        original = self.layout.installed

        def once(*args):
            H.require(not self.layout.factory_calls, 'synthetic_bootstrap_already_loaded')
            return original(*args)

        with patch.object(self.layout.modules['intake34_test_factory'], 'installed', side_effect=once):
            self.prepare()
        self.assertEqual(len(self.layout.factory_calls), 1)

    def test_pack_factory_fresh_process_only(self):
        args = self.ready_pack()
        original = self.layout.installed
        self.layout.factory_calls.clear()

        def once(*factory_args):
            H.require(not self.layout.factory_calls, 'synthetic_bootstrap_already_loaded')
            return original(*factory_args)

        with patch.object(self.layout.modules['intake34_test_factory'], 'installed', side_effect=once), \
                patch.object(H, 'native_capture', return_value={'files': {}}):
            H.pack(*args)
        self.assertEqual(len(self.layout.factory_calls), 1)

    def test_prepare_recheck_mismatch(self):
        changed = copy.deepcopy(self.layout.proof)
        changed['registry_event_id'] = 'changed-under-lock'
        with patch.object(self.layout.modules['intake34_test_factory'], 'recheck', return_value=changed):
            with self.assertRaisesRegex(ValueError, 'source_acceptance_changed'):
                self.prepare()
        self.assertFalse((self.out / 'intake.json').exists())

    def test_pack_final_recheck_mismatch(self):
        args = self.ready_pack()
        changed = copy.deepcopy(self.layout.proof)
        changed['registry_event_id'] = 'changed-after-pack'
        with patch.object(self.layout.modules['intake34_test_factory'], 'recheck',
                          side_effect=[copy.deepcopy(self.layout.proof), changed]), \
                patch.object(H, 'native_capture', return_value={'files': {}}):
            with self.assertRaisesRegex(ValueError, 'source_acceptance_changed'):
                H.pack(*args)
        self.assertFalse((self.out / 'native/packing-receipt.json').exists())

    def test_recheck_factory_hash(self):
        with patch.object(H, 'INSTALLED_SOURCES34_SHA256', '0' * 64):
            with self.assertRaisesRegex(ValueError, 'installed_sources34_pin'):
                H.recheck_source_binding(self.root, self.layout.proof)

    def test_source_proof_not_candidate_acceptance(self):
        for key in ('candidate_independently_accepted', 'policy_epoch_used_for_source_identity'):
            with self.subTest(key=key):
                self.layout.proof[key] = True
                with self.assertRaisesRegex(ValueError, 'source_only_proof'):
                    H.installed(self.root, self.layout.release, self.layout.release_sha)
                self.layout.proof[key] = False

    def test_pack_each_source_binding_field_mismatch(self):
        args = self.ready_pack()
        original = copy.deepcopy(self.layout.proof)
        for key in ('registry_event_id', 'registry_event_sha256', 'active_root_sha256',
                    'signature', 'source_pins'):
            with self.subTest(key=key):
                self.layout.proof = copy.deepcopy(original)
                self.layout.proof[key] = ({'path': '04_reports/other.json', 'sha256': 'e' * 64}
                                          if key == 'signature' else {'other.py': 'e' * 64}
                                          if key == 'source_pins' else 'e' * 64)
                with self.assertRaisesRegex(ValueError, 'source_acceptance_changed'):
                    H.pack(*args)
                self.assertFalse((self.out / 'native').exists())

    def test_template_must_be_new_and_current(self):
        with self.assertRaisesRegex(ValueError, 'new_reviewed_template_required'):
            self.prepare(template=self.root / self.layout.old_template['path'])
        wrong = self.root / '04_reports/wrong-template.json'
        self.layout.write('04_reports/wrong-template.json', H.encoded({
            'materializer': {'dsl_source': {'path': self.layout.renderer['path'], 'sha256': '0' * 64}}}))
        with self.assertRaisesRegex(ValueError, 'current_template_renderer'):
            self.prepare(template=wrong)
        self.assertFalse(self.out.exists())

    def test_pack_template_metadata_mismatch(self):
        args = self.ready_pack()
        intake = H.decode(H.raw(args[0]))
        intake['reviewed_policy_template'] = self.layout.old_template
        args[0].write_bytes(H.encoded(intake))
        with self.assertRaisesRegex(ValueError, 'reviewed_template_binding'):
            H.pack(args[0], H.sha(H.raw(args[0])), *args[2:])

    def test_pack_template_bytes_tampered(self):
        args = self.ready_pack()
        self.layout.template.write_bytes(b'{}\n')
        with self.assertRaisesRegex(ValueError, 'synthetic_reference_hash'):
            H.pack(*args)
        self.assertFalse((self.out / 'native').exists())

    def test_original_contract_verifier_is_called(self):
        with patch.object(self.layout.modules['research_material_contract'], 'verify_binding',
                          side_effect=ValueError('contract_rejected')):
            with self.assertRaisesRegex(ValueError, 'contract_rejected'):
                self.prepare()

    def test_cli_template_required(self):
        with patch.object(sys, 'argv', ['helper', 'prepare', '--out', '/x', '--release', '/y',
                                      '--release-sha256', 'z', '--evidence-index', '/q']):
            with self.assertRaises(SystemExit) as error:
                H.main()
        self.assertEqual(error.exception.code, 2)

    def test_native_capture_requires_observed_exit0(self):
        directory = self.root / '04_reports/capture'
        execution = dict(raw_complete=True, native_exit_code=1, origin='observed_process',
                         reason='exited', error=None, wrapper_signal=None)
        manifest = H.encoded({'synthetic': True})
        self.layout.write('04_reports/capture/manifest.json', manifest)
        self.layout.write('04_reports/capture/execution.json', H.encoded(execution))
        receipt_ref = self.layout.write('04_reports/capture/receipt.json', H.encoded(dict(
            schema='native-run/v1', authority='capture_only_not_acceptance',
            manifest_sha256=H.sha(manifest), execution=execution)))
        with self.assertRaisesRegex(ValueError, 'native_not_finished_exit0'):
            H.native_capture(self.root, directory / 'receipt.json', receipt_ref['sha256'],
                             'f' * 64, b'{}', 'same-mission')


class FrozenTests(unittest.TestCase):
    def test_original_byte_identical(self):
        self.assertEqual(hashlib.sha256(ORIGINAL.read_bytes()).hexdigest(), ORIGINAL_SHA)

    def test_retained_functions_ast_and_top_level(self):
        old = ast.parse(ORIGINAL.read_bytes())
        new = ast.parse((HERE / 'prepare_native_intake34.py').read_bytes())
        old_functions = {node.name: node for node in old.body if isinstance(node, ast.FunctionDef)}
        new_functions = {node.name: node for node in new.body if isinstance(node, ast.FunctionDef)}
        allowed = {'installed', 'prepare', 'pack', 'main'}
        self.assertEqual(set(new_functions) - set(old_functions),
                         {'source_factory34', 'installed_source_binding', 'recheck_source_binding'})
        self.assertEqual(set(old_functions) - set(new_functions), set())
        changed = {name for name in old_functions
                   if ast.dump(old_functions[name], include_attributes=False)
                   != ast.dump(new_functions[name], include_attributes=False)}
        self.assertEqual(changed, allowed)
        old_other = [ast.dump(node) for node in old.body if not isinstance(node, ast.FunctionDef)]
        new_other = [ast.dump(node) for node in new.body if not isinstance(node, ast.FunctionDef)
                     and not (isinstance(node, ast.Assign) and any(
                         isinstance(target, ast.Name) and target.id == 'INSTALLED_SOURCES34_SHA256'
                         for target in node.targets))]
        self.assertEqual(new_other, old_other)

    def test_actual_sibling_factory_pin(self):
        self.assertEqual(H.sha((HERE / 'installed_sources34.py').read_bytes()), H.INSTALLED_SOURCES34_SHA256)


if __name__ == '__main__':
    unittest.main(verbosity=2)
