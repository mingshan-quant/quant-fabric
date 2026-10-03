"""Only new finder-overlap cases; inert temporary Source24 closure.

Uses hash-bound original bootstrap/identity bodies from immutable r1 fixtures.
Never invokes a finder to classify it and never runs R14 or authority checks.
"""
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest

HERE = Path(__file__).resolve().parent
R1 = HERE.parent / 'loader-reentry-r1'
BOOTSTRAP_SHA = '38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b'
IDENTITY_SHA = 'f6f23b0c188b51298848a94823890efd3d7ffc90cae4047e7bbc4723b9fb3d70'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def module(path, pin=None):
    raw = path.read_bytes()
    assert pin is None or digest(raw) == pin
    value = types.ModuleType('_offline_' + path.stem)
    value.__file__ = str(path)
    exec(compile(raw, str(path), 'exec', dont_inherit=True), value.__dict__)
    return value


def scenario(version, kind, order):
    with tempfile.TemporaryDirectory(prefix='source24-finder-overlap-') as tmp:
        parent = Path(tmp).resolve()
        root = parent / 'verified'
        scripts = root / '10_scripts'
        scripts.mkdir(parents=True)
        marker = parent / 'UNVERIFIED_EXECUTED'
        bootstrap_raw = (R1 / 'fixtures/research_consumer_bootstrap.py').read_bytes()
        assert digest(bootstrap_raw) == BOOTSTRAP_SHA
        (scripts / 'research_consumer_bootstrap.py').write_bytes(bootstrap_raw)
        names = ['active_root_contract.py', 'research_consumer_bootstrap.py',
                 'research_development_finite_allocation.py',
                 *['offline_source_%02d.py' % n for n in range(21)]]
        for name in names:
            if name != 'research_consumer_bootstrap.py':
                (scripts / name).write_bytes(b'OFFLINE_SYNTHETIC = True\n')
        target = 'offline_source_00'
        # Same bytes/pins in both roots; only a load from the unbound root
        # writes this inert temporary sentinel. This isolates root identity.
        root_body = ("from pathlib import Path\n"
                     "if Path(__file__).parents[1].name == 'conflict':\n"
                     "    Path(" + repr(str(marker)) + ").write_text('ROOT')\n"
                     "OFFLINE_SYNTHETIC = True\n").encode()
        (scripts / (target + '.py')).write_bytes(root_body)
        pins = {n: digest((scripts / n).read_bytes()) for n in names}
        assert len(pins) == 24
        owner = root / '06_services/owner.py'
        owner.parent.mkdir()
        owner.write_bytes(b'OFFLINE_SYNTHETIC_OWNER = True\n')
        owners = {'main': {'path': str(owner), 'sha256': digest(owner.read_bytes())}}
        bootstrap = module(scripts / 'research_consumer_bootstrap.py', BOOTSTRAP_SHA)
        identity = module(R1 / 'fixtures/receiver_identity21.py', IDENTITY_SHA)
        candidate = module((R1 if version == 'r1' else HERE) / 'installed_sources34.py')
        valid = candidate.install_source_loader(identity, bootstrap, root, pins, owners)
        active = importlib.import_module('active_root_contract')
        other_root, other_pins, other_owners = root, dict(pins), dict(owners)
        if kind == 'pins':
            other_pins[target + '.py'] = '0' * 64
        elif kind == 'owners':
            bad_owner = root / '06_services/conflicting_owner.py'
            bad_owner.write_bytes(("from pathlib import Path\nPath(" + repr(str(marker)) +
                                   ").write_text('OWNER')\n").encode())
            other_owners = {'main': {'path': str(bad_owner), 'sha256': digest(bad_owner.read_bytes())}}
            target = 'main'
        elif kind == 'root':
            other_root = parent / 'conflict'
            (other_root / '10_scripts').mkdir(parents=True)
            for name in names:
                (other_root / '10_scripts' / name).write_bytes((scripts / name).read_bytes())
            assert other_pins == pins
        elif kind == 'unrelated':
            other_root = parent / 'unrelated'
            (other_root / '10_scripts').mkdir(parents=True)
            body = b'UNRELATED_INERT = True\n'
            (other_root / '10_scripts/unrelated_offline.py').write_bytes(body)
            other_pins = {'unrelated_offline.py': digest(body)}
            other_owners = {}
        else:
            raise AssertionError(kind)
        conflict = bootstrap.VerifiedFinder(other_root, other_pins, other_owners)
        if order == 'before':
            sys.meta_path.insert(0, conflict)
        else:
            sys.meta_path.insert(sys.meta_path.index(valid) + 1, conflict)
        original_stack = tuple(sys.meta_path)
        try:
            returned = candidate.install_source_loader(identity, bootstrap, root, pins, owners)
        except (ValueError, RuntimeError) as error:
            assert tuple(sys.meta_path) == original_stack
            assert sys.modules['active_root_contract'] is active
            return {'guard': 'REJECTED', 'error': str(error), 'phase': 'reentry_guard',
                    'unverified_executed': marker.exists(), 'target_imported': target in sys.modules,
                    'stack_preserved': True}
        assert returned is valid and tuple(sys.meta_path) == original_stack
        try:
            value = importlib.import_module(target)
        except (ValueError, RuntimeError) as error:
            return {'guard': 'ADMITTED', 'later_import': 'REJECTED', 'error': str(error),
                    'phase': 'later_import', 'unverified_executed': marker.exists()}
        expected = owner if target == 'main' else scripts / (target + '.py')
        return {'guard': 'ADMITTED', 'later_import': 'IMPORTED',
                'phase': 'later_import', 'source_path_matches': Path(value.__file__) == expected,
                'unverified_executed': marker.exists(), 'stack_preserved': True}


class FinderConflictTests(unittest.TestCase):
    pass


def make_test(version, kind, order):
    def test(self):
        run = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()),
                              '--scenario', version, kind, order],
                             text=True, capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        result = json.loads(run.stdout)
        if kind == 'unrelated':
            self.assertEqual(result['guard'], 'ADMITTED')
            self.assertTrue(result['source_path_matches'])
            self.assertFalse(result['unverified_executed'])
        elif version == 'r2':
            self.assertEqual(result['guard'], 'REJECTED')
            self.assertIn('installed_sources34:conflicting_source_finder', result['error'])
            self.assertEqual(result['phase'], 'reentry_guard')
            self.assertFalse(result['unverified_executed'])
            self.assertFalse(result['target_imported'])
            self.assertTrue(result['stack_preserved'])
        else:
            self.assertEqual(result['guard'], 'ADMITTED')
            if order == 'before' and kind in ('root', 'owners'):
                self.assertTrue(result['unverified_executed'])
                self.assertFalse(result['source_path_matches'])
            elif order == 'before' and kind == 'pins':
                self.assertEqual(result['later_import'], 'REJECTED')
                self.assertIn('research_bootstrap:source_identity:', result['error'])
                self.assertFalse(result['unverified_executed'])
            else:
                self.assertTrue(result['source_path_matches'])
                self.assertFalse(result['unverified_executed'])
    return test


for version in ('r1', 'r2'):
    for kind in ('pins', 'owners', 'root', 'unrelated'):
        for order in ('before', 'after'):
            setattr(FinderConflictTests, 'test_' + '_'.join((version, kind, order)),
                    make_test(version, kind, order))


if __name__ == '__main__':
    if sys.argv[1:2] == ['--scenario']:
        print(json.dumps(scenario(*sys.argv[2:5]), sort_keys=True))
    else:
        unittest.main()
