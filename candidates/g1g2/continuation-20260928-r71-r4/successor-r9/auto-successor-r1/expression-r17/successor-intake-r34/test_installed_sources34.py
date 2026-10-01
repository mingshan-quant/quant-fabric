"""Synthetic source-validation tests; not signature or deployment evidence."""
import ast
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import installed_sources34 as S


class SourceTests(unittest.TestCase):
    def fixture(self):
        pins = dict(S.ORIGINAL_AUTHORITY)
        pins['research_consumer_bootstrap.py'] = S.BOOTSTRAP_SHA
        pins.update({'consumer_%02d.py' % n: 'a' * 64 for n in range(21)})
        return {'registry_role': 'CURRENT_FROZEN_DELIVERY',
                'consumer_migration_scope': {'replacement_source_pins': pins,
                                             'original_source_pins': dict(pins)},
                'files': [{'path': '10_scripts/' + n, 'sha256': p} for n, p in pins.items()],
                'consumer_owner_scope': {'schema_version': 'research_consumer_owner_scope_v1',
                                         'import_modules': {}}}

    def scope(self, value):
        raw = json.dumps(value).encode()
        return S.source_scope(value, raw, S.digest(raw))

    def test_exact24_source_identity_only(self):
        pins, owners = self.scope(self.fixture())
        self.assertEqual(len(pins), 24)
        self.assertEqual(owners['import_modules'], {})

    def test_wrong_fixed_manifest_rejected(self):
        with self.assertRaisesRegex(ValueError, 'exact_source_manifest'):
            S.source_scope(self.fixture(), b'{}', 'a' * 64)

    def test_old21_and_added25_not_accepted(self):
        for count in (21, 25):
            v = self.fixture()
            p = v['consumer_migration_scope']['replacement_source_pins']
            if count == 21:
                for n in range(3):
                    del p['consumer_%02d.py' % n]
            else:
                p['extra.py'] = 'b' * 64
            with self.assertRaisesRegex(ValueError, 'exact_source24_closure'):
                self.scope(v)

    def test_original_authority_change_rejected(self):
        v = self.fixture()
        v['consumer_migration_scope']['replacement_source_pins']['active_root_contract.py'] = 'b' * 64
        with self.assertRaisesRegex(ValueError, 'original_authority_unchanged'):
            self.scope(v)

    def test_loader_change_rejected(self):
        v = self.fixture()
        v['consumer_migration_scope']['replacement_source_pins']['research_consumer_bootstrap.py'] = 'b' * 64
        with self.assertRaisesRegex(ValueError, 'original_verified_loader'):
            self.scope(v)

    def test_path_escape_rejected(self):
        v = self.fixture()
        p = v['consumer_migration_scope']['replacement_source_pins']
        p['../evil.py'] = p.pop('consumer_00.py')
        previous = v['consumer_migration_scope']['original_source_pins']
        previous['../evil.py'] = previous.pop('consumer_00.py')
        with self.assertRaisesRegex(ValueError, 'source_names_and_pins'):
            self.scope(v)

    def test_source_ref_duplicate_and_mutation_rejected(self):
        for kind in ('duplicate', 'mutation'):
            v = self.fixture()
            if kind == 'duplicate':
                v['files'].append(copy.deepcopy(v['files'][0]))
            else:
                v['files'][0]['sha256'] = 'b' * 64
            with self.assertRaises(ValueError):
                self.scope(v)

    def test_reused_source_metadata_still_has_exact_replacement_closure(self):
        v = self.fixture()
        v['files'].pop()
        pins, _ = self.scope(v)
        self.assertEqual(len(pins), 24)
        v['consumer_migration_scope']['original_source_pins']['consumer_20.py'] = 'b' * 64
        pins, _ = self.scope(v)
        self.assertEqual(pins['consumer_20.py'], 'a' * 64)
        # These fixtures test metadata only. They do not substitute for the
        # actual unchanged signature verifier and every live file hash check.

    def test_owner_scope_or_noncurrent_manifest_rejected(self):
        for key in ('owner', 'role'):
            v = self.fixture()
            if key == 'owner':
                v['consumer_owner_scope']['schema_version'] = 'untrusted'
            else:
                v['registry_role'] = 'AUDIT_ONLY'
            with self.assertRaises(ValueError):
                self.scope(v)

    def test_file_hash_size_and_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            (root / 'real').write_bytes(b'abc')
            (root / 'alias').symlink_to(root / 'real')
            self.assertEqual(S.bounded(root, 'real', S.digest(b'abc'), 3), b'abc')
            for rel, pin, limit in [('real', 'b' * 64, 3), ('real', None, 2),
                                    ('alias', None, 3), ('../real', None, 3)]:
                with self.assertRaises(ValueError):
                    S.bounded(root, rel, pin, limit)

    def test_fixture_root_cannot_be_production(self):
        with self.assertRaisesRegex(ValueError, 'actual_root_only'):
            S.installed(Path('/tmp/pretend-production'), Path('/tmp/manifest'), 'a' * 64)

    def test_manifest_path_must_be_physical_hub_report(self):
        for path in ('/tmp/manifest', '/opt/quant-fabric/04_reports/../fake'):
            with self.assertRaisesRegex(ValueError, 'accepted_report_manifest_scope'):
                S.installed(S.ROOT, Path(path), 'a' * 64)

    def test_explicit_manifest_version_cannot_escape_integrity(self):
        value = self.fixture()
        raw = json.dumps(value).encode()
        for pin in (None, '', 'A' * 64, 'z' * 64, 'a' * 63, 'a' * 64):
            with self.subTest(pin=pin), self.assertRaisesRegex(ValueError, 'exact_source_manifest'):
                S.source_scope(value, raw, pin)

    def test_metadata_without_original_signature_is_not_installed_proof(self):
        tree = ast.parse(Path(S.__file__).read_text())
        installed = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'installed')
        calls = [n for n in ast.walk(installed) if isinstance(n, ast.Call)]
        accepted = [n for n in calls if isinstance(n.func, ast.Attribute) and n.func.attr == '_accepted']
        self.assertEqual(len(accepted), 2)
        self.assertNotIn('research_programs_v1.json', Path(S.__file__).read_text())
        self.assertNotIn('SOURCE_MANIFEST_SHA', Path(S.__file__).read_text())

    def test_recheck_is_not_a_second_installed_call(self):
        tree = ast.parse(Path(S.__file__).read_text())
        recheck = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'recheck')
        calls = [n for n in ast.walk(recheck) if isinstance(n, ast.Call)]
        self.assertFalse(any(isinstance(n.func, ast.Name) and n.func.id == 'installed' for n in calls))
        self.assertFalse(any(isinstance(n.func, ast.Attribute)
                             and isinstance(n.func.value, ast.Name) and n.func.value.id == 'bootstrap'
                             and n.func.attr == 'install' for n in calls))
        self.assertEqual(sum(isinstance(n.func, ast.Attribute) and n.func.attr == '_accepted' for n in calls), 2)

    def test_source_identity_does_not_read_or_resolve_policy_epoch(self):
        tree = ast.parse(Path(S.__file__).read_text())
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
        self.assertFalse(any(isinstance(n.func, ast.Attribute)
                             and n.func.attr in {'resolve', 'register', 'prepare', 'reconcile'}
                             for n in calls if not (isinstance(n.func, ast.Attribute)
                                                    and n.func.attr == 'resolve'
                                                    and isinstance(n.func.value, ast.Name)
                                                    and n.func.value.id in {'root', 'path', 'ledger', 'manifest_path'})))
        self.assertNotIn('research_programs_v1.json', Path(S.__file__).read_text())


if __name__ == '__main__':
    unittest.main()
