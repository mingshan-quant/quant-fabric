"""Focused re-entry tests: fresh subprocesses; real pinned loader and identity gate.

Closure/owner bodies are inert synthetic fixtures. No authority verifier is stubbed
or called. This tests the actual loader boundary, not accepted R14 execution.
"""
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest

HERE = Path(__file__).resolve().parent
BOOTSTRAP_SHA = '38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b'
IDENTITY_SHA = 'f6f23b0c188b51298848a94823890efd3d7ffc90cae4047e7bbc4723b9fb3d70'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def module(path, pin=None):
    raw = path.read_bytes()
    if pin is not None:
        assert digest(raw) == pin
    value = types.ModuleType('_offline_' + path.stem)
    value.__file__ = str(path)
    exec(compile(raw, str(path), 'exec', dont_inherit=True), value.__dict__)
    return value


def scenario(name):
    with tempfile.TemporaryDirectory(prefix='source24-loader-reentry-fixture-') as tmp:
        root = Path(tmp).resolve()
        scripts = root / '10_scripts'
        scripts.mkdir()
        bootstrap_bytes = (HERE / 'fixtures/research_consumer_bootstrap.py').read_bytes()
        assert digest(bootstrap_bytes) == BOOTSTRAP_SHA
        (scripts / 'research_consumer_bootstrap.py').write_bytes(bootstrap_bytes)
        names = ['active_root_contract.py', 'research_consumer_bootstrap.py',
                 'research_development_finite_allocation.py',
                 *['offline_source_%02d.py' % n for n in range(21)]]
        for source_name in names:
            if source_name != 'research_consumer_bootstrap.py':
                (scripts / source_name).write_bytes(b'OFFLINE_SYNTHETIC = True\n')
        pins = {n: digest((scripts / n).read_bytes()) for n in names}
        assert len(pins) == 24
        owner = root / '06_services/owner.py'
        owner.parent.mkdir()
        owner.write_bytes(b'OFFLINE_SYNTHETIC_OWNER = True\n')
        owners = {'main': {'path': str(owner), 'sha256': digest(owner.read_bytes())}}
        bootstrap = module(scripts / 'research_consumer_bootstrap.py', BOOTSTRAP_SHA)
        identity = module(HERE / 'fixtures/receiver_identity21.py', IDENTITY_SHA)
        candidate = module(HERE / 'installed_sources34.py')
        install = lambda: candidate.install_source_loader(identity, bootstrap, root, pins, owners)

        if name == 'preloaded_unrelated':
            # An ordinary, unverified Python loader must remain forbidden.
            spec = importlib.util.spec_from_file_location('active_root_contract', scripts / 'active_root_contract.py')
            ordinary = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(ordinary)
            sys.modules['active_root_contract'] = ordinary
            install()
            raise AssertionError('preloaded ordinary module accepted')

        first = install()
        active = importlib.import_module('active_root_contract')
        if name == 'baseline_failure':
            bootstrap.install(root, pins, owners)
            raise AssertionError('original bootstrap re-entry unexpectedly passed')
        if name == 'same_partial':
            before = tuple(sys.meta_path)
            assert install() is first and tuple(sys.meta_path) == before
            assert sys.modules['active_root_contract'] is active
            return {'same_module': True, 'same_finder': True, 'partial_closure': True}
        if name == 'different_root':
            other = root / 'other'
            (other / '10_scripts').mkdir(parents=True)
            for n in names:
                (other / '10_scripts' / n).write_bytes((scripts / n).read_bytes())
            candidate.install_source_loader(identity, bootstrap, other, pins, {})
            raise AssertionError('different root accepted')
        for n in names:
            importlib.import_module(n[:-3])
        importlib.import_module('main')
        before_modules = {n[:-3]: sys.modules[n[:-3]] for n in names}
        before_finders = tuple(sys.meta_path)
        if name == 'same_complete':
            assert install() is first and tuple(sys.meta_path) == before_finders
            assert all(sys.modules[n] is m for n, m in before_modules.items())
            assert (root / '14_ledgers').exists() is False
            return {'same_module': True, 'same_finder': True, 'complete_closure': True,
                    'source_count': len(pins), 'owner_verified': True}
        if name == 'different_pins':
            path = scripts / 'active_root_contract.py'
            path.write_bytes(b'OFFLINE_SYNTHETIC = 2\n')
            pins['active_root_contract.py'] = digest(path.read_bytes())
        elif name == 'changed_bytes':
            (scripts / 'active_root_contract.py').write_bytes(b'OFFLINE_SYNTHETIC = 2\n')
        elif name == 'wrong_marker':
            active._QF_VERIFIED_SOURCE_SHA = '0' * 64
        elif name == 'polluted_loader':
            active.__loader__ = object()
        elif name == 'missing_finder':
            sys.meta_path.remove(first)
        elif name == 'duplicate_finder':
            sys.meta_path.insert(0, first)
        elif name == 'owner_pins':
            owners = {'main': {**owners['main'], 'sha256': '0' * 64}}
        elif name == 'owner_bytes':
            owner.write_bytes(b'OFFLINE_SYNTHETIC_OWNER = 2\n')
        elif name == 'owner_loader':
            sys.modules['main'].__loader__ = object()
        elif name == 'owner_marker':
            sys.modules['main']._QF_VERIFIED_SOURCE_SHA = '0' * 64
        elif name == 'closure_changed':
            pins = {**pins, 'new_offline_source.py': digest(b'OFFLINE = True\n')}
            (scripts / 'new_offline_source.py').write_bytes(b'OFFLINE = True\n')
        elif name == 'source_symlink':
            original = scripts / 'active_root_contract.py'
            target = root / 'inert.py'
            target.write_bytes(original.read_bytes())
            original.unlink()
            original.symlink_to(target)
        else:
            raise AssertionError('unknown scenario:' + name)
        candidate.install_source_loader(identity, bootstrap, root, pins, owners)
        raise AssertionError('counterexample unexpectedly accepted:' + name)


CASES = {
    'baseline_failure': 'research_bootstrap:module_already_loaded:active_root_contract.py',
    'same_partial': None,
    'same_complete': None,
    'preloaded_unrelated': 'receiver21:loaded_source:active_root_contract.py',
    'different_root': 'receiver21:loaded_source:active_root_contract.py',
    'different_pins': 'receiver21:loaded_source:active_root_contract.py',
    'changed_bytes': 'receiver21:source_hash:',
    'wrong_marker': 'receiver21:loaded_source:active_root_contract.py',
    'polluted_loader': 'receiver21:checked_loader_missing:active_root_contract.py',
    'missing_finder': 'receiver21:checked_finder_missing',
    'duplicate_finder': 'installed_sources34:exact_owner_finder',
    'owner_pins': 'installed_sources34:exact_owner_finder',
    'owner_bytes': 'research_bootstrap:source_identity:',
    'owner_loader': 'installed_sources34:checked_owner_loader:main',
    'owner_marker': 'installed_sources34:checked_owner_loader:main',
    'closure_changed': 'receiver21:checked_finder_missing',
    'source_symlink': 'receiver21:physical_bounded_source',
}


class LoaderReentryTests(unittest.TestCase):
    pass


def test_case(name, expected):
    def test(self):
        result = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), '--scenario', name],
                                capture_output=True, text=True, timeout=10, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        outcome = json.loads(result.stdout)
        if expected is None:
            self.assertEqual(outcome['status'], 'PASS')
        else:
            self.assertEqual(outcome['status'], 'REJECTED')
            self.assertIn(expected, outcome['error'])
    return test


for case_name, expected_error in CASES.items():
    setattr(LoaderReentryTests, 'test_' + case_name, test_case(case_name, expected_error))


if __name__ == '__main__':
    if sys.argv[1:2] == ['--scenario']:
        try:
            data = scenario(sys.argv[2])
        except (ValueError, RuntimeError) as error:
            print(json.dumps({'status': 'REJECTED', 'error': str(error)}))
        else:
            print(json.dumps({'status': 'PASS', 'result': data}))
    else:
        unittest.main()
