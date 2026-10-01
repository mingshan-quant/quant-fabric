"""Synthetic adapter guards; acceptance mocks are never production evidence."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

import qualification_adapter34 as Q

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parents[1] / 'intake-identity-r15/qualification_adapter22.py'


class QualificationGuards(unittest.TestCase):
    def fixture(self, root):
        prefix = Q.HUB / 'auto-successor-r1/expression-r17/successor-intake-r34'
        scope = {}
        for key, name in (('intake_helper', 'prepare_native_intake34.py'),
                          ('source_factory', 'installed_sources34.py'),
                          ('qualification_adapter', 'qualification_adapter34.py'),
                          ('a1_qualification', 'engineering-source.json'),
                          ('policy_template', 'template.json'), ('source_manifest', 'source-manifest.json')):
            target = root / prefix / name
            target.parent.mkdir(parents=True, exist_ok=True)
            data = json.dumps({'fixture': key}).encode()
            target.write_bytes(data)
            scope[key] = {'path': str(target.relative_to(root)), 'sha256': hashlib.sha256(data).hexdigest()}
        engineering = root / prefix / 'receiver-manifest.json'
        value = {'registry_role': 'CURRENT_FROZEN_DELIVERY', 'finite_receiver_source_binding_v2': scope,
                 'files': list(copy.deepcopy(scope).values())}
        self.engineering = engineering
        self.write = lambda: engineering.write_bytes(json.dumps(value).encode())
        self.write()
        signature = root / '15_hub_acceptance/signature.json'
        signature.parent.mkdir(parents=True, exist_ok=True)

        def accepted(*_):
            signature.write_bytes(json.dumps({'manifest_sha256': hashlib.sha256(
                engineering.read_bytes()).hexdigest()}).encode())
            return reference(root, signature), b'event'

        def reference(r, path):
            return {'path': str(path.relative_to(r)), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}

        def checked(r, ref):
            data = (r / ref['path']).read_bytes()
            Q.require(hashlib.sha256(data).hexdigest() == ref['sha256'], 'fixture_ref_hash')
            return data

        h = types.SimpleNamespace(read=lambda path: path.read_bytes(), decode=json.loads,
                                  reference=reference, checked_ref=checked)
        identity = types.SimpleNamespace(original=lambda _: (h, None),
                                         authority_registry=lambda *_: object())
        proof = {'source_manifest': scope['source_manifest'], 'source_pins': {'fixture.py': 'a' * 64}}
        helper = types.SimpleNamespace(INSTALLED_SOURCES34_SHA256=scope['source_factory']['sha256'],
                                       installed_source_binding=Mock(return_value=(object(), proof)))
        self.helper = helper
        self.proof = proof

        def module(path, pin):
            if path == root / Q.IDENTITY_PATH:
                self.assertEqual(pin, Q.IDENTITY_SHA)
                return identity
            self.assertEqual(path, root / scope['intake_helper']['path'])
            self.assertEqual(pin, scope['intake_helper']['sha256'])
            return helper

        self.accepted = accepted
        self.patchers = [patch.object(Q, '_module', side_effect=module),
                         patch.object(Q, '_accepted', side_effect=accepted),
                         patch.object(Q.importlib, 'import_module', return_value=object()),
                         patch.object(Q, '__file__', str(root / scope['qualification_adapter']['path']))]
        for p in self.patchers:
            p.start()
            self.addCleanup(p.stop)
        return value, scope

    def run_fixture(self, mutate=None):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            value, scope = self.fixture(root)
            if mutate:
                mutate(value, scope, root)
                self.write()
            return Q._runtime(root, self.engineering)

    def test_mock_signed_receiver_then_single_current_source_initialization(self):
        runtime = self.run_fixture()
        self.assertEqual(len(runtime), 6)
        self.helper.installed_source_binding.assert_called_once()

    def test_noncurrent_role_rejected_before_source_initialization(self):
        with self.assertRaisesRegex(ValueError, 'accepted_receiver_role'):
            self.run_fixture(lambda v, *_: v.update(registry_role='AUDIT_ONLY'))
        self.helper.installed_source_binding.assert_not_called()

    def test_old_missing_or_extra_binding_rejected(self):
        for kind in ('old', 'extra'):
            with self.subTest(kind=kind):
                def mutate(v, s, _):
                    if kind == 'old':
                        s.pop('policy_template')
                    else:
                        s['release21'] = s['source_manifest']
                with self.assertRaisesRegex(ValueError, 'receiver_scope'):
                    self.run_fixture(mutate)

    def test_wrong_named_intake_rejected(self):
        def mutate(v, s, _):
            s['intake_helper']['path'] = s['intake_helper']['path'].replace('34.py', '22.py')
        with self.assertRaisesRegex(ValueError, 'named_receiver_entry'):
            self.run_fixture(mutate)

    def test_mutated_or_duplicate_receiver_file_rejected(self):
        for kind in ('mutate', 'duplicate'):
            with self.subTest(kind=kind):
                def change(v, s, root):
                    if kind == 'mutate':
                        (root / s['policy_template']['path']).write_bytes(b'mutated')
                    else:
                        v['files'].append(copy.deepcopy(s['source_factory']))
                with self.assertRaises(ValueError):
                    self.run_fixture(change)

    def test_wrong_helper_factory_pin_rejected(self):
        def change(*_):
            self.helper.INSTALLED_SOURCES34_SHA256 = 'f' * 64
        with self.assertRaisesRegex(ValueError, 'factory_helper_binding'):
            self.run_fixture(change)

    def test_wrong_explicit_source_manifest_rejected(self):
        def change(*_):
            self.proof['source_manifest'] = {'path': 'different', 'sha256': 'f' * 64}
        with self.assertRaisesRegex(ValueError, 'explicit_current_source_manifest'):
            self.run_fixture(change)

    def test_original_acceptance_refusal_stops_before_source_initialization(self):
        def change(*_):
            Q._accepted.side_effect = ValueError('original_signature_refused')
        with self.assertRaisesRegex(ValueError, 'original_signature_refused'):
            self.run_fixture(change)
        self.helper.installed_source_binding.assert_not_called()

    def test_acceptance_changed_after_source_initialization_rejected(self):
        def change(*_):
            calls = []
            def accepted(*args):
                sig, event = self.accepted(*args)
                calls.append(event)
                return sig, event if len(calls) == 1 else b'different_event'
            Q._accepted.side_effect = accepted
        with self.assertRaisesRegex(ValueError, 'receiver_acceptance_changed'):
            self.run_fixture(change)
        self.helper.installed_source_binding.assert_called_once()

    def test_scope_snapshot_replaced_before_acceptance_never_executes_helper(self):
        def change(v, s, root):
            def accepted(*args):
                replacement = copy.deepcopy(v)
                replacement['finite_receiver_source_binding_v2']['source_manifest']['sha256'] = 'f' * 64
                self.engineering.write_bytes(json.dumps(replacement).encode())
                return self.accepted(*args)
            Q._accepted.side_effect = accepted
        with self.assertRaisesRegex(ValueError, 'authenticated_receiver_snapshot'):
            self.run_fixture(change)
        self.helper.installed_source_binding.assert_not_called()
        self.assertEqual(Q._module.call_count, 1)

    def test_mismatched_signed_manifest_hash_never_executes_helper(self):
        def change(v, s, root):
            def accepted(*args):
                sig, event = self.accepted(*args)
                path = root / sig['path']
                path.write_bytes(json.dumps({'manifest_sha256': '0' * 64}).encode())
                return {'path': sig['path'], 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}, event
            Q._accepted.side_effect = accepted
        with self.assertRaisesRegex(ValueError, 'authenticated_receiver_snapshot'):
            self.run_fixture(change)
        self.helper.installed_source_binding.assert_not_called()
        self.assertEqual(Q._module.call_count, 1)

    def test_projection_never_allocates_or_executes(self):
        value = Q.engineering_projection({'path': 'source', 'sha256': 'a' * 64}, {})
        for key in ('economic_execution', 'independent_acceptance', 'new_allocation', 'refund', 'refill'):
            self.assertIs(value[key], False)

    def test_original_acceptance_verifier_and_freezer_unchanged(self):
        original = ast.parse(ORIGINAL.read_bytes())
        candidate = ast.parse(Path(Q.__file__).read_bytes())
        for name in ('require', '_module', '_freeze', '_accepted'):
            def func(tree):
                return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
            self.assertEqual(ast.dump(func(original)), ast.dump(func(candidate)), name)

    def test_runtime_call_sites_supply_engineering_identity(self):
        tree = ast.parse(Path(Q.__file__).read_bytes())
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Name) and n.func.id == '_runtime']
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(len(n.args) == 2 for n in calls))


if __name__ == '__main__':
    unittest.main()
