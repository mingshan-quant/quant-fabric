"""Bounded real-resolve parser tests. Synthetic receipt stubs never qualify code.

Only two pinned, side-effect-free dependencies are imported. Governance and all
24 source bodies are read as bytes; full-closure imports are inert test doubles.
Real-data tests stop before Source60 authentication. No Hub/launcher execution.
"""
import ast
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from contextlib import ExitStack
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
P = HERE.parents[1]
BASE = P / 'transport-qualified-r1'
REPO = next(parent for parent in HERE.parents
            if (parent / 'runtime/hub/research_development_supply_contract.py').is_file())
RUNTIME = Path(os.environ.get('QF_REFERENCE_RUNTIME', str(REPO / 'runtime/hub')))


def load(name, path, pin=None):
    raw = path.read_bytes()
    if pin and hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError('test_reference:dependency_pin:' + str(path))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


C = load('research_development_supply_contract', RUNTIME / 'research_development_supply_contract.py',
         'e5f2131c0579caa3cfd62c67500d225ffe01c44f1c6776154935933580812259')
V = load('research_supply_versions', RUNTIME / 'research_supply_versions.py',
         '2918dc49875cbbf71e2c7c9860a7bf90927a0ad14ef031e73904a8991f7a1c02')
OLD = load('_reference_parent_migration', BASE / 'candidate/research_supply_migration.py',
           '4732b76090c0abd08818ce9397d81905ba4cc1b004957e95d92ea1048cdd40eb')
M = load('_reference_candidate_migration', HERE / 'candidate/research_supply_migration.py')
B = load('_reference_review_builder', HERE / 'build_review.py')


class Fixture:
    """Exactly24 inert files, fixed policy, explicit NONACCEPTED receipt."""
    def __init__(self, root):
        self.root, self.events = root, []
        names = sorted(M.INITIAL_TRANSPORT_CHANGED)
        names += ['active_root_contract.py', 'canonical_delivery_registry.py', 'research_consumer_bootstrap.py']
        names += ['synthetic_reference_%02d.py' % i for i in range(18)]
        self.before, self.after = {}, {}
        for name in names:
            if name == 'research_supply_migration.py':
                raw = (HERE / 'candidate' / name).read_bytes()
            elif name in {'active_root_contract.py', 'canonical_delivery_registry.py', 'research_consumer_bootstrap.py'}:
                raw = (REPO / 'runtime/hub' / name).read_bytes()  # fixed Root bytes; never import
            else:
                raw = ('# SYNTHETIC inert ' + name + '\n').encode()
            self.write('10_scripts/' + name, raw)
            self.after[name] = C.sha(raw)
            self.before[name] = C.sha(b'SYNTHETIC_OLD_' + raw) if name in M.INITIAL_TRANSPORT_CHANGED else C.sha(raw)
        self.original, self.replacement = {}, {}
        for key in M.DESCRIPTORS:
            def desc(pins):
                return {'schema_version': 'SYNTHETIC_' + key,
                        'sources': [{'path': '10_scripts/' + n, 'sha256': h} for n, h in pins.items()]}
            self.original[key] = self.ref('fixture/old-' + key + '.json', desc(self.before))
            self.replacement[key] = self.ref('fixture/new-' + key + '.json', desc(self.after))
        self.policy = {'policy_id': 'SYNTHETIC_REFERENCE_POLICY', 'budget': {'max_proposals': 2}, **self.original}
        self.policy_ref = self.ref('fixture/policy.json', self.policy)
        prior = '11_packages/research_supply/' + self.policy['policy_id'] + '/requests/001/'
        context = {'synthetic': 'not original001'}
        request = self.ref(prior + 'request.json', {'sequence': 1, 'policy_sha256': C.digest(self.policy),
            'context': context, 'context_sha256': C.digest(context), 'task': {'task_id': self.policy['policy_id'] + '-idea-01'}})
        decision = self.ref(prior + 'decision.json', {'status': 'PROPOSAL_REJECTED'})
        self.acceptance = self.ref('fixture/NONACCEPTED.json', {'synthetic': True, 'acceptance': 'NONE'})
        self.scope = {'schema_version': M.INITIAL_TRANSPORT_SCHEMA,
            'policy': dict(self.policy_ref, bytes=len((root / self.policy_ref['path']).read_bytes())),
            'policy_id': self.policy['policy_id'], 'original_descriptors': self.original,
            'replacement_descriptors': self.replacement, 'original_source_pins': self.before,
            'replacement_source_pins': self.after,
            'effects': {**M.EFFECTS, 'historical_negative_interpretation': 'verified_format_rejected_semantic_abstention_v2'},
            'source_authority': {'manifest': M.SOURCE60_MANIFEST, 'signature': M.SOURCE60_SIGNATURE, 'registry_event_id': M.SOURCE60_EVENT_ID},
            'prior_rejection': {'request': request, 'decision': decision}}
        self.save()

    def write(self, name, raw):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    def ref(self, name, value):
        raw = C.encoded(value)
        self.write(name, raw)
        return {'path': name, 'sha256': C.sha(raw)}

    def save(self, schema=None):
        ref = self.ref('fixture/migration.json', {'schema_version': schema or M.INITIAL_TRANSPORT_SCHEMA,
                       'scope': self.scope, 'acceptance': self.acceptance})
        self.ref('09_configs/research_programs_v1.json', {'development_supply': {
            **self.policy_ref, 'enabled': True, 'consumer_migration': ref,
            'initial_transport_admission_enabled': False}})

    def imports(self, name):
        self.events.append('IMPORT:' + name)
        return types.SimpleNamespace(__file__=str(self.root / '10_scripts' / (name + '.py')),
            _QF_VERIFIED_SOURCE_SHA=self.after[name + '.py'])

    def conditional(self, stack, signed=True, importer=None):
        # Authentication success is a boundary stub, not a synthetic signature.
        stack.enter_context(patch.object(M, 'accepted_source60', return_value=self.before))
        if signed:
            stack.enter_context(patch.object(M, 'signed_receipt', side_effect=lambda *a: self.events.append('STUB_ACCEPTANCE_NO_SIGNATURE')))
        stack.enter_context(patch.object(M.importlib, 'import_module', side_effect=importer or self.imports))


class Reference(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.f = Fixture(Path(self.tmp.name).resolve())

    def reject_policy(self, value):
        f = self.f
        f.scope['policy'] = value
        f.save()
        with patch.object(M, 'accepted_source60') as source, patch.object(M, 'signed_receipt') as receipt, patch.object(M.importlib, 'import_module') as imports:
            with self.assertRaisesRegex(ValueError, 'consumer_migration:policy_and_effects'):
                M.resolve(f.root, f.policy)
            source.assert_not_called()
            receipt.assert_not_called()
            imports.assert_not_called()

    def test_actual_policy_capture_regression_and_candidate_checkpoint(self):
        f = self.f
        scope = json.loads((BASE / 'review-v2/consumer_migration_scope.json').read_bytes())
        policy_raw = (BASE / 'inputs/policy.json').read_bytes()
        self.assertEqual(len(policy_raw), 5261)
        self.assertEqual(C.sha(policy_raw), scope['policy']['sha256'])
        policy = json.loads(policy_raw)
        f.write(scope['policy']['path'], policy_raw)
        f.scope = scope
        f.policy_ref = {k: scope['policy'][k] for k in ('path', 'sha256')}
        f.save()
        with patch.object(OLD, 'accepted_source60') as authority:
            with self.assertRaisesRegex(ValueError, 'consumer_migration:policy_and_effects'):
                OLD.resolve(f.root, policy)
            authority.assert_not_called()
        with patch.object(M, 'accepted_source60', side_effect=RuntimeError('CHECKPOINT_BEFORE_AUTHENTICATION')) as authority, patch.object(M, 'signed_receipt') as receipt, patch.object(M.importlib, 'import_module') as imports:
            with self.assertRaisesRegex(RuntimeError, 'CHECKPOINT_BEFORE_AUTHENTICATION'):
                M.resolve(f.root, policy)
            authority.assert_called_once_with(f.root, scope['source_authority'])
            receipt.assert_not_called()
            imports.assert_not_called()

    def test_legacy_two_key_and_capture_three_key_full_resolve_conditional(self):
        f = self.f
        for ref in (dict(f.scope['policy']), dict(f.policy_ref)):
            with self.subTest(ref=ref), ExitStack() as stack:
                f.scope['policy'] = ref
                f.save()
                f.events.clear()
                f.conditional(stack)
                self.assertEqual(M.resolve(f.root, f.policy), f.scope)
                self.assertEqual(f.events[0], 'STUB_ACCEPTANCE_NO_SIGNATURE')
                self.assertEqual(len(f.events), 25)

    def test_bad_bytes_type_count_and_extra_keys_fail_before_authentication(self):
        for size in (True, False, -1, 0, 1, '5261', 1.0, None, 1048577):
            with self.subTest(bytes=size):
                self.reject_policy(dict(self.f.policy_ref, bytes=size))
        self.reject_policy(dict(self.f.policy_ref, bytes=5261, extra='not allowed'))
        self.reject_policy({'path': self.f.policy_ref['path']})
        self.reject_policy(None)

    def test_path_or_hash_identity_cannot_be_normalized_away(self):
        f = self.f
        size = len((f.root / f.policy_ref['path']).read_bytes())
        for path in ('../fixture/policy.json', '/fixture/policy.json', 'fixture/other-policy.json'):
            with self.subTest(path=path):
                self.reject_policy(dict(f.policy_ref, path=path, bytes=size))
        self.reject_policy(dict(f.policy_ref, sha256='0' * 64, bytes=size))

    def test_policy_file_drift_fails_strict_reader(self):
        f = self.f
        f.write(f.policy_ref['path'], (f.root / f.policy_ref['path']).read_bytes() + b' ')
        with patch.object(M, 'accepted_source60') as authority:
            with self.assertRaisesRegex(V.VersionDrift, 'reference_hash'):
                M.resolve(f.root, f.policy)
            authority.assert_not_called()

    def test_read_between_hash_and_byte_check_drift_fails_closed(self):
        f = self.f
        original = V.raw_file
        reads = 0
        def changed(path, limit=1048576):
            nonlocal reads
            raw = original(path, limit)
            if Path(path) == f.root / f.policy_ref['path']:
                reads += 1
                if reads == 3:
                    return b'x' * len(raw)
            return raw
        with patch.object(V, 'raw_file', side_effect=changed), patch.object(M, 'accepted_source60') as authority:
            with self.assertRaisesRegex(ValueError, 'policy_and_effects'):
                M.resolve(f.root, f.policy)
            authority.assert_not_called()
        self.assertEqual(reads, 3)

    def test_descriptor_references_remain_strict_and_real_three_descriptors_readable(self):
        scope = json.loads((BASE / 'review-v2/consumer_migration_scope.json').read_bytes())
        for key in M.DESCRIPTORS:
            ref = scope['replacement_descriptors'][key]
            self.assertEqual(set(ref), {'path', 'sha256'})
            self.assertEqual(set(scope['original_descriptors'][key]), {'path', 'sha256'})
            body = (BASE / ('review-v2/' + key + '.json')).read_bytes()
            self.f.write(ref['path'], body)
            self.assertEqual(M.reference(self.f.root, ref), json.loads(body))
            with self.assertRaisesRegex(V.VersionDrift, 'reference_shape'):
                M.reference(self.f.root, dict(ref, bytes=len(body)))

    def test_nontransport_schema_does_not_accept_capture_metadata(self):
        f = self.f
        f.scope['schema_version'] = M.SCHEMA
        del f.scope['source_authority']
        del f.scope['prior_rejection']
        f.scope['effects'] = M.EFFECTS
        f.save(schema=M.SCHEMA)
        with self.assertRaisesRegex(ValueError, 'policy_and_effects'):
            M.resolve(f.root, f.policy)

    def test_source_pin_drift_precedes_signed_receipt_and_import(self):
        f = self.f
        f.write('10_scripts/research_supply_migration.py', b'# DRIFT\n')
        with patch.object(M, 'accepted_source60', return_value=f.before), patch.object(M, 'signed_receipt') as receipt, patch.object(M.importlib, 'import_module') as imports:
            with self.assertRaisesRegex(ValueError, 'source_before_import:research_supply_migration.py'):
                M.resolve(f.root, f.policy)
            receipt.assert_not_called()
            imports.assert_not_called()

    def test_new_candidate_not_authorized_by_old_source_pin(self):
        f = self.f
        f.after['research_supply_migration.py'] = B.OLD_MIGRATION
        for ref in f.replacement.values():
            value = json.loads((f.root / ref['path']).read_bytes())
            for row in value['sources']:
                row['sha256'] = f.after[Path(row['path']).name]
            ref.update(f.ref(ref['path'], value))
        f.save()
        with patch.object(M, 'accepted_source60', return_value=f.before), patch.object(M, 'signed_receipt') as receipt, patch.object(M.importlib, 'import_module') as imports:
            with self.assertRaisesRegex(ValueError, 'source_before_import:research_supply_migration.py'):
                M.resolve(f.root, f.policy)
            receipt.assert_not_called()
            imports.assert_not_called()

    def test_unsigned_receipt_real_parser_blocks_import_after_valid_policy(self):
        f = self.f
        with ExitStack() as stack:
            f.conditional(stack, signed=False)
            with self.assertRaisesRegex(ValueError, 'acceptance_receipt'):
                M.resolve(f.root, f.policy)
            self.assertEqual(f.events, [])

    def test_incorrect_verified_marker_remains_failure_after_receipt(self):
        f = self.f
        def wrong_marker(name):
            module = f.imports(name)
            module._QF_VERIFIED_SOURCE_SHA = '0' * 64
            return module
        with ExitStack() as stack:
            f.conditional(stack, importer=wrong_marker)
            with self.assertRaisesRegex(ValueError, 'loaded_source'):
                M.resolve(f.root, f.policy)
        self.assertEqual(f.events[0], 'STUB_ACCEPTANCE_NO_SIGNATURE')
        self.assertEqual(len(f.events), 2)

    def test_runtime_held_guard_is_still_required(self):
        with self.assertRaisesRegex(ValueError, 'transport_admission_held'):
            M.transport_admission(self.f.root, self.f.policy, 2)

    def test_unsigned_review_repins_only_migration_and_three_descriptors(self):
        outputs = B.build()
        old = json.loads((BASE / 'review-v2/consumer_migration_scope.json').read_bytes())
        new = json.loads(outputs['review/scope.json'])
        self.assertEqual(new['policy'], old['policy'])
        self.assertEqual(new['prior_rejection'], old['prior_rejection'])
        self.assertEqual({n for n in new['replacement_source_pins'] if new['replacement_source_pins'][n] != old['replacement_source_pins'][n]}, {'research_supply_migration.py'})
        for key in M.DESCRIPTORS:
            original = json.loads((BASE / ('review-v2/' + key + '.json')).read_bytes())
            replacement = json.loads(outputs['review/' + key + '.json'])
            for row in original['sources']:
                row['sha256'] = new['replacement_source_pins'][Path(row['path']).name]
            self.assertEqual(original, replacement)
        definition = json.loads(outputs['qualification-migration-definition.json'])
        self.assertFalse(definition['acceptance_provided'])
        self.assertFalse(definition['runtime_qualification_provided'])
        self.assertEqual(len(definition['replacement_source_pins']), 24)

    def test_all_other_functions_exact_ast_unchanged_including_signed_scope(self):
        def functions(path):
            return {node.name: ast.dump(node, include_attributes=False)
                    for node in ast.parse(path.read_bytes()).body if isinstance(node, ast.FunctionDef)}
        old = functions(BASE / 'candidate/research_supply_migration.py')
        new = functions(HERE / 'candidate/research_supply_migration.py')
        self.assertEqual(set(new) - set(old), {'transport_policy_reference_matches'})
        for name in old:
            if name != 'resolve':
                self.assertEqual(old[name], new[name], name)


if __name__ == '__main__':
    unittest.main()
