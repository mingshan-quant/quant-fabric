"""Real original loader/factory paths; only external signature/Root are stubs.

No epoch_source, installed, recheck, install_loader or checked_loaded success
is stubbed. All 24 module files and process mutations are disposable fixtures.
"""
import copy
import hashlib
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import test_epoch_r7 as T

AUTO = T.R34.parent.parent
SOURCE = T.R34.parent / 'source/10_scripts'


class LoaderFixture:
    def __init__(self, root):
        self.root = root
        self.factory = T.load(T.R34 / 'installed_sources34.py', 'real_factory_r6_fixture')
        assert hashlib.sha256((T.R34 / 'installed_sources34.py').read_bytes()).hexdigest() == T.BASE_G.FACTORY_REF['sha256']
        self.factory.ROOT = root
        self.G = T.load(T.CANDIDATE / 'bounded_receiver_resource34_r2.py', 'real_epoch_source_fixture')
        self.names = set(json.loads((T.R34.parent / 'predecessor-source-r35/review/manifest.json').read_bytes())
                         ['consumer_migration_scope']['replacement_source_pins'])
        self.saved_modules = {n[:-3]: sys.modules.get(n[:-3]) for n in self.names}
        assert all(v is None for v in self.saved_modules.values()), 'fresh fixture process required'
        self.saved_meta, self.saved_path = list(sys.meta_path), list(sys.path)
        scripts = root / '10_scripts'
        scripts.mkdir(parents=True)
        for name in self.names:
            if name == 'research_consumer_bootstrap.py':
                body = (SOURCE / name).read_bytes()
                assert hashlib.sha256(body).hexdigest() == self.factory.BOOTSTRAP_SHA
            elif name in self.factory.ORIGINAL_AUTHORITY:
                body = (AUTO / 'finite-migration-r13/10_scripts' / name).read_bytes()
                assert hashlib.sha256(body).hexdigest() == self.factory.ORIGINAL_AUTHORITY[name]
            elif name == 'research_development_finite_allocation.py':
                body = ('import hashlib\nfrom pathlib import Path\nREQUIRED_SOURCES = set(' + repr(sorted(self.names)) + ')\n'
                        '_LOADED_SOURCE_SHA = {n: hashlib.sha256((Path(__file__).parent/n).read_bytes()).hexdigest()'
                        ' for n in REQUIRED_SOURCES}\n').encode()
            else:
                body = b'FIXTURE_ONLY = True\n'
            (scripts / name).write_bytes(body)
        self.pins = {n: hashlib.sha256((scripts / n).read_bytes()).hexdigest() for n in self.names}
        self.bootstrap = T.load(scripts / 'research_consumer_bootstrap.py', 'real_bootstrap_fixture')
        self.owners = {'schema_version': 'research_consumer_owner_scope_v1', 'import_modules': {}, 'entrypoints': {}}
        self.manifest = dict(registry_role='CURRENT_FROZEN_DELIVERY',
            consumer_migration_scope=dict(replacement_source_pins=self.pins,
                original_source_pins=self.factory.ORIGINAL_AUTHORITY),
            consumer_owner_scope=self.owners, files=[])
        self.source = self.write('04_reports/source/manifest.json', self.manifest)
        self.root_sha = 'c' * 64
        self.signature = self.write('15_hub_acceptance/SYNTHETIC-NOT-ACCEPTANCE.json', {'active_root_sha256': self.root_sha})
        self.event = T.BASE_G.encoded({'event_id': 'synthetic-external-boundary'})
        self.calls = {'installed': 0, 'recheck': 0, 'accepted': 0}
        self.accepted_change_at = None
        ledger = root / '14_ledgers/canonical_delivery_registry.jsonl'
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_bytes(b'')
        relative = self.factory.ORIGINAL_IDENTITY
        identity_bytes = (AUTO / 'finite-migration-r13/receiver-compat/receiver_identity21.py').read_bytes()
        assert hashlib.sha256(identity_bytes).hexdigest() == self.factory.ORIGINAL_IDENTITY_SHA
        p = root / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(identity_bytes)
        self.h = types.SimpleNamespace(decode=json.loads,
            checked_ref=lambda root, ref: self.factory.bounded(root, ref['path'], ref['sha256']))
        self.registry = types.SimpleNamespace(root_sha256=lambda: self.root_sha)
        self.verifier = types.SimpleNamespace(_accepted=self.accepted)
        self.real_checked_module = self.factory.checked_module
        self.factory.checked_module = self.checked_module
        actual_installed, actual_recheck = self.factory.installed, self.factory.recheck
        def installed(*args):
            self.calls['installed'] += 1
            return actual_installed(*args)
        def recheck(*args):
            self.calls['recheck'] += 1
            return actual_recheck(*args)
        self.factory.installed, self.factory.recheck = installed, recheck
        self.original_guard = T.load(T.R34 / 'runner-fresh-process-r36/operating_resource16.readonly.py', 'real_original_guard_fixture')
        self.original_guard.module = lambda *args: self.checked_module(root, relative, self.factory.ORIGINAL_IDENTITY_SHA, 'original_identity_fixture')
        real_module = self.G.module
        self.G.module = lambda root, ref: (self.factory if ref == self.G.FACTORY_REF else
            self.original_guard if ref == dict(path=str(self.G.ORIGINAL_GUARD), sha256=self.G.ORIGINAL_GUARD_SHA) else real_module(root, ref))

    def write(self, relative, value):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        body = T.BASE_G.encoded(value)
        path.write_bytes(body)
        return dict(path=relative, sha256=hashlib.sha256(body).hexdigest())

    def checked_module(self, root, relative, pin, name):
        module = self.real_checked_module(root, relative, pin, name)
        if relative == self.factory.ORIGINAL_IDENTITY:
            # Only real external acceptance/key/Root boundary is synthetic.
            module.original = lambda root: (self.h, self.verifier)
            module.authority_registry = lambda root, value: self.registry
        return module

    def accepted(self, h, registry, root, path):
        self.calls['accepted'] += 1
        if path != root / self.source['path']:
            raise ValueError('synthetic_foreign_manifest')
        if self.accepted_change_at and self.calls['accepted'] >= self.accepted_change_at:
            return self.signature, T.BASE_G.encoded({'event_id': 'changed'})
        return self.signature, self.event

    def run(self):
        return self.G.epoch_source(self.root, self.source)

    def cleanup(self):
        # Test-only fixture disposal, never a candidate recovery strategy.
        sys.meta_path[:] = self.saved_meta
        sys.path[:] = self.saved_path
        for name, previous in self.saved_modules.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous


class LoaderPathTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='loader-proof-', dir=T.HERE)
        self.root = Path(self.temp.name).resolve()
        self.no_native = patch.object(subprocess, 'run', side_effect=AssertionError('NO_NATIVE_OR_SYSTEMD'))
        self.no_native.start()
        self.env = patch.dict(os.environ, {'QF_ROOT': str(self.root)})
        self.env.start()
        self.f = LoaderFixture(self.root)

    def tearDown(self):
        self.f.cleanup()
        self.env.stop()
        self.no_native.stop()
        self.temp.cleanup()

    def test_fresh_then_repeated_real_source_and_original_second_install_negative(self):
        a = self.f.run()
        with self.assertRaisesRegex(RuntimeError, 'module_already_loaded'):
            self.f.bootstrap.install(self.root, self.f.pins)
        for _ in range(4):
            b = self.f.run()
            self.assertIs(a['F'], b['F'])
            self.assertEqual(a['source'], b['source'])
        self.assertEqual(self.f.calls['installed'], 1)
        self.assertEqual(self.f.calls['recheck'], 4)
        self.assertEqual(len([f for f in sys.meta_path if getattr(f, 'root', None) == self.root]), 1)

    def test_bootstrap_already_present_before_any_source_import(self):
        finder = self.f.bootstrap.install(self.root, self.f.pins, {})
        a = self.f.run()
        self.assertEqual(self.f.calls['installed'], 0)
        self.assertIn(finder, sys.meta_path)
        self.assertEqual(a['source']['source_manifest'], self.f.source)

    def test_bootstrap_observer_with_partial_verified_import(self):
        self.f.bootstrap.install(self.root, self.f.pins, {})
        importlib.import_module('research_development_supply')
        a, b = self.f.run(), self.f.run()
        self.assertEqual(a['source'], b['source'])
        self.assertEqual(self.f.calls['installed'], 0)

    def test_r5_epoch_source_repeated_real_path_retained_counterexample(self):
        old = T.load(T.HERE.parent / 'future-receiver-r5/candidate/bounded_receiver_resource34_r2.py', 'frozen_r5_negative')
        old.module = self.f.G.module
        old.epoch_source(self.root, self.f.source)
        with self.assertRaisesRegex(RuntimeError, 'module_already_loaded'):
            old.epoch_source(self.root, self.f.source)
        self.f.run()
        self.assertEqual(self.f.calls['installed'], 2)

    def test_physical_source_drift_fails_recheck_without_reinstall(self):
        self.f.run()
        (self.root / '10_scripts/research_development_supply.py').write_bytes(b'DRIFT = True\n')
        with self.assertRaisesRegex(ValueError, 'source_hash'):
            self.f.run()
        self.assertEqual(self.f.calls['installed'], 1)

    def test_foreign_finder_pins_and_owners_reject_without_fallback(self):
        finder = self.f.bootstrap.install(self.root, self.f.pins, {})
        pins = finder.pins
        finder.pins = dict(pins, **{'research_development_supply.py': 'd' * 64})
        with self.assertRaisesRegex(ValueError, 'epoch_original_existing_finder'):
            self.f.run()
        finder.pins = pins
        finder.owners = {'main': {'path': '/foreign', 'sha256': 'd' * 64}}
        with self.assertRaisesRegex(ValueError, 'epoch_original_existing_finder'):
            self.f.run()
        self.assertEqual(self.f.calls['installed'], 0)

    def test_unverified_preloaded_module_fails_original_loader_guard(self):
        self.f.bootstrap.install(self.root, self.f.pins, {})
        sys.modules['research_development_supply'] = types.ModuleType('unverified')
        with self.assertRaisesRegex(ValueError, 'loaded_source'):
            self.f.run()
        self.assertEqual(self.f.calls['installed'], 0)

    def test_missing_original_finder_after_loaded_rejects_no_fallback(self):
        self.f.run()
        sys.meta_path[:] = [f for f in sys.meta_path if getattr(f, 'root', None) != self.root]
        with self.assertRaisesRegex(ValueError, 'epoch_original_existing_finder'):
            self.f.run()
        self.assertEqual(self.f.calls['installed'], 1)

    def test_foreign_proof_signature_event_root_and_manifest_substitution(self):
        a = self.f.run()
        for key, value in (('registry_event_id', 'foreign'), ('active_root_sha256', 'd' * 64),
                           ('signature', dict(path='foreign', sha256='d' * 64)),
                           ('source_manifest', dict(path=self.f.source['path'], sha256='d' * 64))):
            proof = copy.deepcopy(a['source'])
            proof[key] = value
            with self.assertRaises(ValueError):
                self.f.factory.recheck(self.root, proof)
        self.f.root_sha = 'd' * 64
        with self.assertRaisesRegex(ValueError, 'epoch_source_active_root'):
            self.f.run()

    def test_acceptance_change_during_recheck_rejects(self):
        self.f.run()
        self.f.accepted_change_at = self.f.calls['accepted'] + 2
        with self.assertRaisesRegex(ValueError, 'source_acceptance_changed'):
            self.f.run()

    def test_new_current_accepted_caller_ref_not_historical_source57(self):
        first = self.f.run()
        self.f.source = self.f.write('04_reports/later-current-source/manifest.json', self.f.manifest)
        current = self.f.run()
        self.assertEqual(current['source']['source_manifest'], self.f.source)
        self.assertNotEqual(current['source']['source_manifest'], first['source']['source_manifest'])
        self.assertIs(current['F'], first['F'])
        self.assertEqual(self.f.calls['installed'], 1)

    def test_changed_closure_requires_fresh_process_not_loaded_source_fallback(self):
        self.f.run()
        name = 'research_development_supply.py'
        body = b'NEW_CLOSURE = True\n'
        (self.root / '10_scripts' / name).write_bytes(body)
        self.f.manifest['consumer_migration_scope']['replacement_source_pins'] = dict(
            self.f.pins, **{name: hashlib.sha256(body).hexdigest()})
        self.f.source = self.f.write('04_reports/later-current-source/manifest.json', self.f.manifest)
        with self.assertRaisesRegex(ValueError, 'epoch_original_existing_finder'):
            self.f.run()
        self.assertEqual(self.f.calls['installed'], 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
