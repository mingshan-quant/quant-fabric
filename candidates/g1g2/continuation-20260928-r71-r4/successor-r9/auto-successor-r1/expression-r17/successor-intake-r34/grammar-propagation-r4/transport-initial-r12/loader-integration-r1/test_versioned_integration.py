"""Isolated new integration tests, never production or an acceptance replay.

Authority, missing historical materials and factory.installed's /opt/accepted
material boundary are MOCKED. Selection/pins, adapter binding checks, original
bootstrap and identity.install_loader, and r2 reentry guard are REAL. Synthetic
signature-shaped objects are only parser fixtures, not valid signatures.
"""
import ast
import contextlib
import hashlib
import importlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest

HERE = Path(__file__).resolve().parent
R1 = HERE.parent / 'loader-reentry-r1'
SOURCE = HERE.parent / 'offline-loader-20261003/source60-supplement/source60-manifest.json'
BOOTSTRAP_SHA = '38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b'
IDENTITY_SHA = 'f6f23b0c188b51298848a94823890efd3d7ffc90cae4047e7bbc4723b9fb3d70'


def digest(body):
    return hashlib.sha256(body).hexdigest()


def module(path, pin=None):
    raw = path.read_bytes()
    assert pin is None or digest(raw) == pin
    value = types.ModuleType('_integration_' + path.stem)
    value.__file__ = str(path)
    exec(compile(raw, str(path), 'exec', dont_inherit=True), value.__dict__)
    return value


def scenario(kind):
    builder = module(HERE / 'build_loader_binding.py')
    with tempfile.TemporaryDirectory(prefix='source24-versioned-integration-') as tmp:
        root = Path(tmp).resolve()
        namespace = root / builder.NAMESPACE
        namespace.mkdir(parents=True)
        for name in builder.FILES.values():
            (namespace / name).write_bytes((HERE / name).read_bytes())
        helper_module = module(namespace / 'loader_custody_helper.py')
        original = root / helper_module.ORIGINAL_HELPER
        original.parent.mkdir(parents=True)
        original.write_bytes((HERE / 'fixtures/original_custody_helper.py').read_bytes())
        engineer = root / builder.ENGINEERING_PATH
        engineer.parent.mkdir(parents=True)
        engineer.write_bytes((HERE / 'fixtures/original-engineering-manifest.json').read_bytes())
        binding = builder.build(engineer, namespace)
        binding_path = namespace / 'loader-binding-manifest.json'
        binding_path.write_bytes(builder.encoded(binding))
        binding_ref = dict(path=str(binding_path.relative_to(root)), sha256=digest(binding_path.read_bytes()))
        oldscope = binding['original_source_binding']
        release = root / oldscope['source_manifest']['path']
        release.parent.mkdir(parents=True)
        release.write_bytes(SOURCE.read_bytes())
        assert digest(release.read_bytes()) == oldscope['source_manifest']['sha256']
        scripts = root / '10_scripts'
        scripts.mkdir()
        bootstrap_body = (R1 / 'fixtures/research_consumer_bootstrap.py').read_bytes()
        assert digest(bootstrap_body) == BOOTSTRAP_SHA
        (scripts / 'research_consumer_bootstrap.py').write_bytes(bootstrap_body)
        names = ['active_root_contract.py', 'research_consumer_bootstrap.py',
                 'research_development_finite_allocation.py', 'canonical_delivery_registry.py',
                 *['integration_source_%02d.py' % n for n in range(20)]]
        for name in names:
            if name != 'research_consumer_bootstrap.py':
                (scripts / name).write_bytes(b'OFFLINE_SYNTHETIC = True\n')
        pins = {name: digest((scripts / name).read_bytes()) for name in names}
        assert len(pins) == 24
        owner = root / '06_services/owner.py'
        owner.parent.mkdir()
        owner.write_bytes(b'OFFLINE_SYNTHETIC_OWNER = True\n')
        owners = {'main': dict(path=str(owner), sha256=digest(owner.read_bytes()))}
        bootstrap = module(scripts / 'research_consumer_bootstrap.py', BOOTSTRAP_SHA)
        identity = module(R1 / 'fixtures/receiver_identity21.py', IDENTITY_SHA)
        selected, installed, accept_calls = [], [], []

        class MaterialMock:
            decode = staticmethod(json.loads)

            def read(self, path):
                return Path(path).read_bytes()

            def reference(self, root, path):
                path = Path(path)
                return dict(path=str(path.relative_to(root)), sha256=digest(path.read_bytes()))

            def checked_ref(self, root, ref):
                # Missing original A1/template/old code is an explicit seam.
                # Every NEW binding/code entry is physically read and pinned.
                if ref in oldscope.values() and ref != oldscope['source_manifest']:
                    return b'OFFLINE_MISSING_HISTORICAL_MATERIAL_MOCK'
                body = (root / ref['path']).read_bytes()
                if digest(body) != ref['sha256']:
                    raise ValueError('offline_material_mock:pin_drift')
                return body

        h = MaterialMock()
        identity.original = lambda root: (h, None)
        identity.authority_registry = lambda *args: types.SimpleNamespace(OFFLINE_SYNTHETIC=True)

        def accepted(h, authority, root, path, *args):
            accept_calls.append(str(path))
            if path == root / '04_reports/OFFLINE_R14_MISSING':
                raise ValueError('OFFLINE_R14_MATERIAL_STOP')
            if path == binding_path and kind == 'nonaccepted':
                raise ValueError('offline_authority_mock:NONACCEPTED_NEW_BINDING')
            if path.name == 'manifest.json' and '/qualification/' in str(path):
                o = bound.original
                return dict(path=str(o.SIGNATURE), sha256=o.SIGNATURE_PIN), json.dumps(
                    dict(offline_synthetic=True, event_id=o.ACCEPTED_EVENT)).encode()
            signature = namespace / ('synthetic-' + digest(str(path).encode()) + '.json')
            signature.write_text(json.dumps(dict(offline_synthetic=True,
                                                 manifest_sha256=digest(path.read_bytes()))))
            return h.reference(root, signature), b'{"offline_synthetic":true}'

        def factory_material_boundary(factory):
            def installed_fixture(root, release, release_sha):
                # Only factory.installed's authority/material boundary is a seam;
                # loader implementation and original identity checks stay real.
                finder = factory.install_source_loader(identity, bootstrap, root, pins, owners)
                installed.append(finder)
                for name in names:
                    importlib.import_module(name[:-3])
                proof = dict(schema_version='installed_source_closure34_readback_v1',
                             source_manifest=oldscope['source_manifest'], source_pins=pins,
                             signature=dict(path='OFFLINE_SYNTHETIC_ONLY', sha256='0' * 64),
                             registry_event_id='OFFLINE_SYNTHETIC_ONLY',
                             registry_event_sha256='0' * 64, active_root_sha256='0' * 64,
                             **{key: False for key in ('policy_epoch_used_for_source_identity',
                             'candidate_independently_accepted', 'new_allocation', 'resource_reset', 'registered')})
                return types.SimpleNamespace(OFFLINE_SYNTHETIC=True), proof
            factory.installed = installed_fixture
            return factory

        caller = module(namespace / 'prewrite_r14.py')
        caller.LOADER_BINDING_REF = binding_ref
        bound = caller.load_helper(root)  # REAL caller -> exact new helper -> exact original helper
        original_module = bound.original.module
        original_raw = bound.original.raw

        def route(root, path, pin):
            adapter = original_module(root, path, pin)  # REAL pinned adapter load
            actual_module = adapter._module

            def source_module(path, pin):
                if path == root / adapter.IDENTITY_PATH:
                    return identity  # Original identity body; authority methods mocked above.
                intake = actual_module(path, pin)  # REAL selected/pinned intake
                source_factory = intake.source_factory34

                def pinned_factory():
                    factory = source_factory()  # REAL hash-bound sibling factory selection
                    selected.append(dict(path=factory.__file__, sha256=digest(Path(factory.__file__).read_bytes())))
                    return factory_material_boundary(factory)
                intake.source_factory34 = pinned_factory
                return intake

            adapter._module = source_module
            adapter._accepted = accepted  # Explicit synthetic authority seam
            return adapter

        bound.original.module = route

        def historical_raw(root, path, pin=None):
            if Path(path) == bound.original.REPORT / 'qualification/manifest.json':
                return b'OFFLINE_MISSING_H63_MATERIAL_MOCK'
            return original_raw(root, path, pin)
        bound.original.raw = historical_raw
        if kind == 'scope':
            binding = json.loads(builder.encoded(binding))
            binding['original_source_binding']['qualification_adapter'] = dict(path='changed', sha256='0' * 64)
            binding_path.write_bytes(builder.encoded(binding))
            bound.reference['sha256'] = digest(binding_path.read_bytes())
        if kind == 'pin':
            with (namespace / 'installed_sources34.py').open('ab') as stream:
                stream.write(b'\n# pin drift\n')
        if kind == 'caller':
            # Execute the ORIGINAL exact_scope/recheck bodies through both real
            # loader entries. Stop at unavailable R14 materials afterward.
            # All pre-authority R14 physical/hash/inventory inputs in recheck
            # below are explicit material mocks, never acceptance evidence.
            caller.load_helper = lambda root: bound
            try:
                caller.exact_scope(root, '04_reports/OFFLINE_R14_MISSING',
                                   '15_hub_acceptance/OFFLINE.json', 'OFFLINE',
                                   caller.OWNED / 'retire_epoch_r14.py')
            except ValueError as error:
                assert str(error) == 'OFFLINE_R14_MATERIAL_STOP', str(error)
            else:
                raise AssertionError('Missing R14 material did not stop exact_scope')
            assert len(installed) == 1
            before = caller.encode(dict(operating_resource_guard=dict(path='OFFLINE_GUARD', sha256='0' * 64)))
            material_hashes = {}
            def mock_read(path, *args):
                relative = Path(path).relative_to(root)
                if relative in (caller.ACTIVE, caller.CONTROL / 'config.json'):
                    return before
                raw = ('OFFLINE_MATERIAL:' + str(relative)).encode()
                if str(relative) == str(caller.LIVE):
                    material_hashes[raw] = caller.AFTER_REGISTRY
                elif relative == bound.SIGNATURE:
                    material_hashes[raw] = bound.SIGNATURE_PIN
                elif str(relative) == caller.UNKNOWN['path']:
                    material_hashes[raw] = caller.UNKNOWN['sha256']
                elif relative == bound.POLICY / 'publication.json':
                    material_hashes[raw] = 'OFFLINE_PUBLICATION_HASH'
                return raw
            caller.read = mock_read
            caller.digest = lambda body: material_hashes.get(body, digest(body))
            guard = types.SimpleNamespace(ORIGINAL_GUARD='OFFLINE_OLD_GUARD', ORIGINAL_GUARD_SHA='0' * 64)
            guard.module = lambda *args: types.SimpleNamespace(inventory=lambda *args: [])
            bound.original.module = lambda root, path, pin: guard if str(path) == 'OFFLINE_GUARD' else route(root, path, pin)
            caller.exact_native_inventory = lambda *args: None
            # The reference below intentionally does not exist. Original
            # helper.checked must fail after the second authority/loader call.
            plan = dict(original_F_publication=dict(sha256='OFFLINE_PUBLICATION_HASH'),
                        qualification=dict(consumption_chain=[],
                            manifest=dict(path='04_reports/OFFLINE_R14_MISSING', sha256='0' * 64),
                            signature=dict(path='15_hub_acceptance/OFFLINE.json', sha256='0' * 64)))
            try:
                caller.recheck(root, bound, dict(immutable_proof=[], retained_native_intents=[]),
                               plan, before, b'{}', allow_after=False)
            except ValueError as error:
                assert 'physical_file' in str(error), str(error)
            else:
                raise AssertionError('Missing R14 material did not stop recheck')
            assert len(installed) == 2 and installed[0] is installed[1]
            return dict(status='ORIGINAL_CALLER_TWO_ENTRIES_THEN_MATERIAL_STOP',
                        loader_calls=2, r14_materials_mocked=True, production_execution=False)
        try:
            first = bound.original_authority(root)
            active = sys.modules['active_root_contract']
            if kind == 'conflict':
                wrong = dict(pins)
                wrong['integration_source_00.py'] = '0' * 64
                sys.meta_path.append(bootstrap.VerifiedFinder(root, wrong, owners))
            second = bound.original_authority(root)
        except ValueError as error:
            return dict(status='REJECTED', error=str(error), loader_calls=len(installed),
                        factory_selections=len(selected), accepts=len(accept_calls), production_execution=False)
        assert installed[0] is installed[1]
        assert sys.modules['active_root_contract'] is active
        assert first[1][5]['scope'] == second[1][5]['scope'] == oldscope
        assert not hasattr(bound, 'register')
        return dict(status='TWO_REAL_LOADER_ENTRIES', loader_calls=len(installed),
                    factory_selections=len(selected), same_finder=True, same_active_module=True,
                    selected=selected, production_execution=False, authorities_mocked=True)


class VersionedIntegrationTests(unittest.TestCase):
    def run_case(self, kind):
        run = subprocess.run([sys.executable, '-B', str(HERE / 'test_versioned_integration.py'),
                              '--scenario', kind], text=True, capture_output=True, timeout=15)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        return json.loads(run.stdout)

    def test_two_entries_select_exact_r2_without_bootstrap_reinstall(self):
        result = self.run_case('good')
        self.assertEqual(result['status'], 'TWO_REAL_LOADER_ENTRIES')
        self.assertEqual(result['factory_selections'], 2)
        self.assertTrue(result['same_finder'] and result['same_active_module'])
        self.assertTrue(all(row['sha256'] == 'c367980c16a754e0eac664be6b2fe2a1cbe5a8052ebe9d7999c502c0d19c9def'
                            for row in result['selected']))

    def test_nonaccepted_new_binding_stops_before_intake_import(self):
        result = self.run_case('nonaccepted')
        self.assertIn('NONACCEPTED_NEW_BINDING', result['error'])
        self.assertEqual(result['factory_selections'], 0)

    def test_actual_original_scope_and_recheck_reach_both_real_loader_entries(self):
        result = self.run_case('caller')
        self.assertEqual(result['status'], 'ORIGINAL_CALLER_TWO_ENTRIES_THEN_MATERIAL_STOP')
        self.assertEqual(result['loader_calls'], 2)

    def test_old_binding_cannot_be_repinned(self):
        result = self.run_case('scope')
        self.assertIn('original_binding_unchanged', result['error'])
        self.assertEqual(result['factory_selections'], 0)

    def test_new_factory_drift_stops_before_selection(self):
        result = self.run_case('pin')
        self.assertIn('pin_drift', result['error'])
        self.assertEqual(result['factory_selections'], 0)

    def test_second_integration_entry_rejects_overlapping_finder(self):
        result = self.run_case('conflict')
        self.assertIn('conflicting_source_finder', result['error'])
        self.assertEqual(result['loader_calls'], 1)

    def test_unsigned_proposal_constructible_without_receipt(self):
        builder = module(HERE / 'build_loader_binding.py')
        value = builder.build(HERE / 'fixtures/original-engineering-manifest.json', HERE)
        self.assertEqual(builder.encoded(value), (HERE / 'loader-binding-manifest.json').read_bytes())
        self.assertEqual(value['status'], 'PROPOSED_UNSIGNED')
        self.assertEqual(len(value['files']), 5)
        self.assertNotIn('signature', value)

    def test_original_caller_gate_functions_unchanged(self):
        def functions(path):
            return {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(path.read_bytes()).body
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        old = functions(HERE / 'fixtures/original_retire_epoch_r14.py')
        new = functions(HERE / 'prewrite_r14.py')
        self.assertEqual(set(old), set(new))
        for name in old.keys() - {'load_helper', 'main'}:
            self.assertEqual(old[name], new[name], name)
        for name in ('exact_scope', 'recheck'):
            self.assertIn("attr='original_authority'", new[name])

    def test_caller_cli_stops_after_fenced_recheck_and_recheck_failure(self):
        # R14 materials/fences are explicitly mocked here. This tests control
        # flow only; it does not claim execution of the original full R14 gates.
        caller = module(HERE / 'prewrite_r14.py')
        with tempfile.TemporaryDirectory(prefix='source24-main-control-') as tmp:
            root = Path(tmp).resolve()
            caller.ROOT = root
            caller.HERE = root / caller.LOADER_NAMESPACE
            caller.HERE.mkdir(parents=True)
            caller.fenced_baseline = lambda *args: {'offline_synthetic': True}
            proof = caller.fenced_baseline()
            plan = dict(proof_sha256=caller.digest(caller.encode(proof)), config_before_sha256='OFFLINE')
            caller.exact_scope = lambda *args: (object(), dict(expected_config_sha256='OFFLINE'), {})
            caller.make_plan = lambda *args: (plan, proof, b'{}', b'{}', b'{}', b'{}')
            caller.wrapper_quiet = lambda *args: None
            caller.fences = contextlib.nullcontext
            calls = []
            caller.recheck = lambda *args, **kwargs: calls.append('recheck')
            def forbidden(*args, **kwargs):
                self.fail('retirement/write API called')
            caller.phase_write = caller.restore_config_only = caller.append_exact = caller.atomic_exact = forbidden
            argv = sys.argv
            sys.argv = ['prewrite_r14.py', '--qualified-manifest', 'MOCK', '--qualified-signature', 'MOCK',
                        '--qualified-event-id', 'MOCK', '--loader-binding-path', 'MOCK',
                        '--loader-binding-sha256', '0' * 64]
            try:
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    caller.main()
                result = json.loads(output.getvalue())
                self.assertEqual(calls, ['recheck'])
                self.assertFalse(result['phase_write_executed'])
                def reject(*args, **kwargs):
                    raise ValueError('OFFLINE_RECHECK_REJECTED')
                caller.recheck = reject
                with self.assertRaisesRegex(ValueError, 'OFFLINE_RECHECK_REJECTED'):
                    caller.main()
            finally:
                sys.argv = argv


if __name__ == '__main__':
    if sys.argv[1:2] == ['--scenario']:
        print(json.dumps(scenario(sys.argv[2]), sort_keys=True))
    else:
        unittest.main()
