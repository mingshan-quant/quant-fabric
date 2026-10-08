"""Isolated transaction and entry counterexamples; no real acceptance or database."""
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

import namespace_installer as n
import readonly_entry_template as entry

W = Path('/workspace')
HERE = Path(__file__).resolve().parent


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='qf-ns-offline-')
        self.root = Path(self.temp.name)
        self.parent = self.root / n.PARENT
        self.parent.mkdir(parents=True, mode=0o700)
        (self.root / '09_configs').mkdir()
        (self.root / '09_configs/research_programs_v1.json').write_text('{"development_supply":{}}')
        self.members = {'source/a.py': b'# explicitly synthetic source\n', 'readonly_binding.json': b'{}\n'}
        self.pins = {k: n.sha(v) for k, v in self.members.items()}
        self.expected = n.parent_identity(self.parent)

    def tearDown(self):
        self.temp.cleanup()

    def stage(self):
        return n.stage(self.root, self.members, self.pins, self.expected)

    def test_stage_inspect_retire_no_delete(self):
        result = self.stage()
        self.assertEqual(result['state'], 'STAGED_NOT_ACCEPTED')
        self.assertEqual(n.inspect(self.root, result['journal']), result)
        retired = n.retire(self.root, result['journal'])
        self.assertEqual(retired['state'], 'RETIRED_CUSTODY_ONLY')
        self.assertEqual(n.inspect(self.root, result['journal']), retired)
        self.assertFalse((self.parent / n.TARGET).exists())
        self.assertEqual((self.parent / result['journal'] / 'retired/source/a.py').read_bytes(), self.members['source/a.py'])

    def test_existing_target_and_no_retry(self):
        result = self.stage()
        with self.assertRaisesRegex(ValueError, 'target_not_absent'):
            self.stage()
        self.assertEqual(n.inspect(self.root, result['journal']), result)

    def test_atomic_absent_cas_external_writer(self):
        original = n.no_replace
        def race(source, target):
            target.mkdir()
            (target / 'foreign').write_bytes(b'new unknown bytes')
            original(source, target)
        with patch.object(n, 'no_replace', race), self.assertRaises(FileExistsError):
            self.stage()
        self.assertEqual((self.parent / n.TARGET / 'foreign').read_bytes(), b'new unknown bytes')
        journals = list(self.parent.glob('.cost-ns-journal-*'))
        self.assertTrue((journals[0] / 'body/source/a.py').exists())

    def test_empty_target_is_not_replaced(self):
        (self.parent / 'before').mkdir()
        (self.parent / n.TARGET).mkdir()
        with self.assertRaises(FileExistsError):
            n.no_replace(self.parent / 'before', self.parent / n.TARGET)
        self.assertTrue((self.parent / 'before').exists())

    def test_symlink_parent_and_target(self):
        (self.root / 'alias').symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            n.stage(self.root / 'alias', self.members, self.pins, self.expected)
        (self.parent / n.TARGET).symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'target_not_absent'):
            self.stage()

    def test_pin_path_size_and_parent_rejected_before_write(self):
        for members, pins, parent in [
            (self.members, dict(self.pins, **{'source/a.py': '0' * 64}), self.expected),
            ({'source/../bad': b'x'}, {'source/../bad': n.sha(b'x')}, self.expected),
            ({'10_scripts/x.py': b'x'}, {'10_scripts/x.py': n.sha(b'x')}, self.expected),
            ({'source/x.py': b'x' * (n.MAX_FILE + 1)}, {'source/x.py': n.sha(b'x' * (n.MAX_FILE + 1))}, self.expected),
            (self.members, self.pins, [0] * 5)]:
            with self.assertRaises(ValueError):
                n.stage(self.root, members, pins, parent)
        self.assertFalse((self.parent / n.TARGET).exists())

    def test_busy_lock(self):
        with n.locked(self.parent, self.expected):
            with self.assertRaises(BlockingIOError):
                self.stage()

    def test_unconfirmed_publish_stays_unknown(self):
        original = n.durable
        cancel = KeyboardInterrupt('SYNTHETIC_AFTER_PUBLISH')
        def fail(path, raw):
            if path.name == 'COMMITTED.json':
                raise cancel
            return original(path, raw)
        with patch.object(n, 'durable', fail):
            with self.assertRaises(KeyboardInterrupt) as caught:
                self.stage()
        self.assertIs(caught.exception, cancel)
        journal = next(self.parent.glob('.cost-ns-journal-*'))
        self.assertEqual(n.inspect(self.root, journal.name)['state'], 'UNKNOWN')
        self.assertTrue((self.parent / n.TARGET / 'source/a.py').exists())

    def test_rollback_drift_preserves_new_bytes(self):
        result = self.stage()
        path = self.parent / n.TARGET / 'source/a.py'
        path.write_bytes(b'# newer noncooperating writer\n')
        with self.assertRaises(ValueError):
            n.retire(self.root, result['journal'])
        self.assertEqual(path.read_bytes(), b'# newer noncooperating writer\n')
        self.assertFalse((self.parent / result['journal'] / 'retired').exists())

    def test_active_namespace_blocks_retirement(self):
        result = self.stage()
        (self.root / '09_configs/research_programs_v1.json').write_text('{"development_supply":{"consumer_source_namespace":{}}}')
        with self.assertRaisesRegex(ValueError, 'active_namespace'):
            n.retire(self.root, result['journal'])

    def test_late_read_modifies_first_file(self):
        result = self.stage()
        tree = self.parent / n.TARGET
        original = n.plain
        count = 0
        def mutate(path, limit=n.MAX_FILE):
            nonlocal count
            answer = original(path, limit)
            count += 1
            if count == 2:
                (tree / 'readonly_binding.json').write_bytes(b'{"drift":true}\n')
            return answer
        with patch.object(n, 'plain', mutate), self.assertRaises(ValueError):
            n.inventory(tree, self.pins)

    def test_actual42_stage_then_genuine_r3_prepare(self):
        # Actual published sources, synthetic Root/policy context, no acceptance.
        generated = HERE / 'generated'
        graph = json.loads((generated / 'INTEGRATION_DEFINITION.json').read_bytes())
        members = {}
        runtime = W / 'source-namespace-compat-r3-20261008/delivery/runtime/hub'
        support = W / 'source-namespace-compat-r2-20261008/inputs'
        actual = W / 'source-namespace-compat-r2-20261008/actual-sources'
        math = W / 'freqtrade-cashflow-v2-r1-20261007/delivery/runtime/worker'
        for row in graph['source_rows']:
            name = row['name']
            folder = runtime if name in {'research_supply_migration.py', 'research_supply_versions.py'} else support if row['role'] == 'EAGER_EXECUTION_SUPPORT' else math if row['role'] == 'SHARED_MATH' else actual
            raw = (folder / (Path(name).name if row['role'] == 'SHARED_MATH' else name)).read_bytes()
            self.assertEqual(n.sha(raw), row['sha256'])
            members['source/' + name] = raw
        for name in ('consumer_version', 'owner_scope', 'consumer_migration_scope'):
            members['source-control/' + name + '.json'] = (generated / 'source-control' / (name + '.json')).read_bytes()
        for name in ('readonly_entry.py', 'readonly_binding.json', 'lock-contract.json'):
            members[name] = (generated / name).read_bytes()
        members['namespace_installer.py'] = (HERE / 'namespace_installer.py').read_bytes()
        self.members, self.pins = members, {k: n.sha(v) for k, v in members.items()}
        result = self.stage()
        self.assertEqual(len(result['inventory']), 49)
        scope = dict(graph['consumer_migration_scope'], source_root=str(self.parent / n.TARGET / 'source'))
        base = json.loads((W / 'source-namespace-compat-r1-20261008/inputs/LIVE-SCOPE24.json').read_bytes())
        descriptor_rows = json.loads((W / 'source-namespace-integration-r1-20261009/delivery/INPUT_BINDINGS.json').read_bytes())['original_descriptors']
        for row in descriptor_rows:
            path = self.root / row['path']; path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((W / 'source24-pr4-offline' / row['git_path']).read_bytes())
        source = self.parent / n.TARGET / 'source/research_supply_migration.py'
        spec = importlib.util.spec_from_file_location('actual_r3_prepare_only', source)
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        before = list(sys.meta_path)
        try:
            finder = m.prepare_namespace_loader(self.root, {'policy_id': base['policy_id']}, base, scope['base_migration'], scope)
            self.assertIn(finder, sys.meta_path)
            self.assertFalse(any(name[:-3] in sys.modules for name in scope['replacement_source_pins']))
        finally:
            sys.meta_path[:] = before


class EntryTests(unittest.TestCase):
    def test_strict_parser_and_real_cli(self):
        for text in ('{"a":1,"a":2}', '{"a":NaN}'):
            with self.assertRaises(ValueError):
                entry.decode(text)
        with patch.object(sys, 'argv', ['entry.py', '--arbitrary', 't_1']):
            with self.assertRaisesRegex(ValueError, 'fixed_cli'):
                entry.main()

    def test_plain_file_pin_and_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'file'; p.write_bytes(b'x')
            with self.assertRaisesRegex(ValueError, 'file_pin'):
                entry.read(p, expected='0' * 64)
            q = Path(d) / 'link'; q.symlink_to(p)
            with self.assertRaises(ValueError):
                entry.read(q)

    def test_entry_closes_earlier_reads_even_after_byte_restore(self):
        with tempfile.TemporaryDirectory() as d, patch.object(entry, 'READ_SNAPSHOTS', {}):
            p = Path(d) / 'first'; p.write_bytes(b'original')
            entry.read(p)
            p.write_bytes(b'changed'); p.write_bytes(b'original')
            with self.assertRaisesRegex(ValueError, 'earlier_read_changed'):
                entry.close_reads()

    def test_missing_activation_before_loader_or_actor(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); dest = root / n.PARENT / n.TARGET
            dest.mkdir(parents=True)
            (root / '09_configs').mkdir()
            (root / '09_configs/research_programs_v1.json').write_text('{"development_supply":{"enabled":true,"consumer_migration":{"path":"base.json","sha256":"' + n.sha(b'{"scope":{}}') + '"}}}')
            (root / 'base.json').write_bytes(b'{"scope":{}}')
            (root / 'policy.json').write_bytes(b'{}')
            base = {'path': 'base.json', 'sha256': n.sha((root / 'base.json').read_bytes())}
            scope = {'source_root': str(dest / 'source'), 'base_migration': base,
                     'loader': {'path': str((dest / 'source/research_supply_migration.py').relative_to(root)), 'sha256': entry.MIGRATION_SHA}}
            binding = {'schema': 'qf_readonly_cost_binding_v1', 'root': str(root), 'source_root': str(dest / 'source'),
                'scope': scope, 'base_migration': base, 'policy': {'path': 'policy.json', 'sha256': n.sha(b'{}')}, 'active_root': []}
            raw = n.encoded(binding); (dest / 'readonly_binding.json').write_bytes(raw)
            with patch.object(entry, 'ROOT', root), patch.object(entry, 'DEST', dest), patch.object(entry, '__file__', str(dest / 'readonly_entry.py')), patch.object(entry, 'BINDING_SHA', n.sha(raw)), patch.object(entry, 'READ_SNAPSHOTS', None):
                with patch.object(entry.importlib.util, 'spec_from_file_location') as loader:
                    with self.assertRaisesRegex(ValueError, 'namespace_not_activated'):
                        entry.run('t_fixture_only')
                    loader.assert_not_called()


if __name__ == '__main__':
    unittest.main()
