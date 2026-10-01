"""Offline affected suite; all fixture IO is in memory, no deletion or Hub IO."""
import ast
import contextlib
import copy
import hashlib
import io
import json
from pathlib import Path
import stat
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

import build_uv_reference_candidate as B
import uv_reference_fields as F


def sha(value):
    return hashlib.sha256(value).hexdigest()


def encoded(value):
    return json.dumps(value, sort_keys=True).encode()


def module(name, source, path):
    result = ModuleType(name)
    result.__file__ = str(path)
    sys.modules[name] = result
    exec(compile(source, str(path), 'exec'), result.__dict__)
    return result


class FieldTypingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.originals = {key: B.original(key) for key in ('semantic', 'maintenance', 'guard', 'registry')}
        cls.candidates = {key: B.candidate(key) for key in ('semantic', 'maintenance')}

    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root = Path('/opt/quant-fabric')
        self.target = Path(F.OLD_CACHE_ROOTS[0])
        self.reader = self.root / '10_scripts/fixture_reader.py'
        self.application = self.reader
        self.data = self.root / '04_reports/fixture-audit.json'
        self.fs, self.reads = {}, []
        self.guard = module('pre_mutation_consumer_proof', self.originals['guard'], B.HERE / 'fixture_guard.py')
        self.semantic = module('semantic_edges', self.candidates['semantic'], B.HERE / 'fixture_semantic.py')
        old_path = sys.path[:]
        self.maintenance = module('fixture_maintenance', self.candidates['maintenance'], B.HERE / 'fixture_maintenance.py')
        sys.path[:] = old_path
        self.fs[Path(self.guard.__file__)] = self.originals['guard'].encode()
        self.fs[Path(self.semantic.__file__)] = self.candidates['semantic'].encode()
        self.fs[Path(F.__file__).resolve()] = Path(F.__file__).read_bytes()
        self.fs[self.reader] = ('audit_path = %r\n' % str(self.data)).encode()
        self.roots = [self.reader]

        def p(obj, name, new):
            stack.enter_context(patch.object(obj, name, new))

        def read_bytes(path):
            self.reads.append(path)
            if path not in self.fs:
                raise FileNotFoundError(str(path))
            return self.fs[path]

        def exists(path):
            return path in self.fs or str(path) in F.OLD_CACHE_ROOTS or any(path in p.parents for p in self.fs)

        def open_file(path, mode='r', **kwargs):
            if any(c in mode for c in 'wax+'):
                raise AssertionError('no_fixture_or_host_writes')
            value = read_bytes(path)
            return io.BytesIO(value) if 'b' in mode else io.StringIO(value.decode('utf-8'))

        def pinned(path, expected, limit):
            data = read_bytes(Path(path))
            if sha(data) != expected or len(data) > limit:
                raise ValueError('pin_hash_or_bound_mismatch')
            return data

        def seed(records, unknowns):
            for path in self.roots:
                self.guard._add_file(records, path, unknowns, 'fixture_control_root')

        p(Path, 'read_bytes', read_bytes)
        p(Path, 'read_text', lambda path, **kw: read_bytes(path).decode('utf-8', 'strict'))
        p(Path, 'open', open_file)
        p(Path, 'exists', exists)
        p(Path, 'is_file', lambda path: path in self.fs)
        p(Path, 'is_symlink', lambda path: False)
        p(Path, 'resolve', lambda path, **kw: path)
        p(Path, 'stat', lambda path: SimpleNamespace(st_mode=stat.S_IFREG if path in self.fs else stat.S_IFDIR,
                                                    st_size=len(self.fs.get(path, b'')), st_dev=1, st_ino=hash(path)))
        p(Path, 'unlink', lambda *a, **k: self.fail('no deletion'))
        p(Path, 'mkdir', lambda *a, **k: self.fail('no mkdir'))
        p(Path, 'glob', lambda *a, **k: self.fail('no broad graph discovery'))
        p(Path, 'rglob', lambda *a, **k: self.fail('no broad graph discovery'))
        p(self.semantic, '_read_pinned', pinned)
        p(self.guard, '_sha256_file', lambda path: sha(read_bytes(path)))
        p(self.guard, '_system_control_files', seed)
        p(self.guard, '_hermes_job_files', lambda *a: None)
        p(self.guard, 'snapshot', lambda path: {'path': str(path), 'exists': True, 'asset_pin': 'unchanged-fixture-generation'})
        for name in ('_process_references', '_open_references', '_symlink_references'):
            p(self.guard, name, lambda *a: ([], []))
        stack.enter_context(patch('subprocess.Popen', side_effect=AssertionError('no subprocess')))
        stack.enter_context(patch('socket.socket.connect', side_effect=AssertionError('no network')))
        self.payload = {'legacy_duplicate_suppression_pending_revalidation': [
            {'path': str(self.target), 'past_note': 'rollback audit only'}], 'unrelated': 1}
        self.fields = [{'pointer': '/legacy_duplicate_suppression_pending_revalidation/0/path', 'value': str(self.target)}]
        self.trust = self.policy()

    def ref(self, path):
        return {'path': str(path), 'sha256': sha(self.fs[path])}

    def policy(self, edit=None, uses=None, mode=None):
        self.fs[self.data] = encoded(self.payload)
        evidence_path = self.root / '04_reports/fixture-behavior.json'
        policy_path = self.root / '09_configs/fixture-policy.json'
        review_path = self.root / '09_configs/fixture-review.json'
        source_path = self.root / '10_scripts/fixture_reviewer.py'
        self.fs[source_path] = b'# SYNTHETIC reviewer, not production acceptance\n'
        modes = ['default', '--refresh', '--initialize', '--ack-notification']
        behavior = {'schema_version': 'cache_field_behavior_v1', 'status': 'PASS', 'modes': modes,
                    'reader': self.ref(self.reader), 'application_reader': self.ref(self.application),
                    'data': self.ref(self.data), 'observations': [dict(f, uses=uses or ['READ_MANIFEST_METADATA_OR_HASH'], modes=modes)
                                                               for f in self.fields]}
        self.fs[evidence_path] = encoded(behavior)
        entry = {'reader': self.ref(self.reader), 'application_reader': self.ref(self.application),
                 'data': self.ref(self.data), 'mode': mode or F.MODE, 'reader_contract': F.CONTRACT,
                 'fields': copy.deepcopy(self.fields), 'reviewed_callsite': 'synthetic test reader; no acceptance',
                 'reviewed_modes': modes, 'behavior_evidence': self.ref(evidence_path), 'semantic_dependencies': []}
        policy = {'schema_version': self.semantic.POLICY_SCHEMA, 'allowed_mutations': [
            {'target': p, 'operation': 'remove_tree', 'classification': 'CACHE'} for p in F.OLD_CACHE_ROOTS], 'edges': [entry]}
        if edit:
            edit(policy)
        self.fs[policy_path] = encoded(policy)
        self.fs[review_path] = encoded({'schema_version': self.semantic.REVIEW_SCHEMA,
            'verdict': 'APPROVED_FOR_EXACT_AUDIT_EDGES', 'independent_review': True,
            'reviewer_id': 'SYNTHETIC_REVIEWER', 'builder_id': 'SYNTHETIC_BUILDER',
            'policy_sha256': sha(self.fs[policy_path]), 'reviewer_source': self.ref(source_path),
            'audit_only_data_reviewed': True, 'all_reader_modes_reviewed': True,
            'no_live_preservation_or_execution_obligations': True, 'semantic_dependencies_complete': True})
        return self.semantic.SemanticTrust(str(policy_path), sha(self.fs[policy_path]), str(review_path),
                                          sha(self.fs[review_path]), str(source_path), sha(self.fs[source_path]))

    def proof(self, trust=True, path=None):
        return self.guard.prove_before_mutate(path or self.target, 'remove_tree', self.root, classification='CACHE',
                                              semantic_trust=self.trust if trust else None)

    def test_diagnosis_needs_no_trust_and_does_not_claim_no_dependency(self):
        before = copy.deepcopy(self.payload)
        result = F.inspect_literals(self.payload)
        self.assertEqual(result[0]['dependency_class'], 'PATH_LITERAL_ONLY')
        self.assertFalse(result[0]['dereference_proven'])
        self.assertEqual(self.payload, before)
        self.assertNotIn('safe', result[0])
        self.assertFalse(self.proof(trust=False)['safe'])

    def test_known_history_keyword_fixture_no_longer_permanent_runtime_veto(self):
        original = module('fixture_old_semantic', self.originals['semantic'], B.HERE / 'fixture_old_semantic.py')
        with self.assertRaisesRegex(ValueError, 'mixed_audit_control_field'):
            original._audit_only(self.payload)
        result = self.proof()
        self.assertTrue(result['safe'], result)
        self.assertEqual(result['target_snapshot']['asset_pin'], 'unchanged-fixture-generation')
        self.assertEqual(json.loads(self.fs[self.data]), self.payload)

    def test_default_whole_data_veto_is_unchanged(self):
        self.trust = self.policy(edit=lambda p: p['edges'][0].update(reader_contract='ALL_USES_OF_EXACT_DATA_ARE_AUDIT_ONLY'),
                                 mode=self.semantic.MODE)
        result = self.proof()
        self.assertFalse(result['safe'])
        self.assertIn('mixed_audit_control', str(result['unknowns']))

    def test_legacy_whole_data_rule_still_accepts_its_original_scope(self):
        self.payload = {'observations': [{'path': str(self.target)}]}
        self.fields = [{'pointer': '/observations/0/path', 'value': str(self.target)}]
        self.trust = self.policy(edit=lambda p: p['edges'][0].update(reader_contract='ALL_USES_OF_EXACT_DATA_ARE_AUDIT_ONLY'),
                                 mode=self.semantic.MODE)
        self.assertTrue(self.proof()['safe'])

    def test_whole_data_reader_does_not_erase_other_readers_unmasked_field(self):
        self.payload = {'observations': [{'path': str(self.target)}], 'other_path': str(self.target)}
        self.fields = [{'pointer': '/observations/0/path', 'value': str(self.target)}]
        other = self.root / '10_scripts/whole_data_reader.py'
        self.fs[other] = self.fs[self.reader]

        def add_whole(policy):
            entry = copy.deepcopy(policy['edges'][0])
            entry.update(reader=self.ref(other), mode=self.semantic.MODE,
                         reader_contract='ALL_USES_OF_EXACT_DATA_ARE_AUDIT_ONLY')
            policy['edges'].append(entry)

        self.trust = self.policy(edit=add_whole)
        for order in ([other, self.reader], [self.reader, other]):
            self.roots = order
            result = self.proof()
            self.assertFalse(result['safe'])
            self.assertEqual(result['unknowns'], [])

    def test_unselected_restore_open_import_or_inflight_field_stays_strong(self):
        for key in ('restore_recipe', 'open_path', 'import_path', 'inflight_job'):
            with self.subTest(key=key):
                self.payload[key] = str(self.target / 'unique.whl')
                self.trust = self.policy()
                result = self.proof()
                self.assertFalse(result['safe'])
                self.assertIn(str(self.data), result['consumers']['text'])
                del self.payload[key]

    def test_behavior_positive_or_unresolved_rejects_field_downgrade(self):
        for use in ('CACHE_OPEN', 'IMPORT', 'RESTORE_OR_REBUILD_INPUT', 'INFLIGHT', 'UNRESOLVED'):
            with self.subTest(use=use):
                self.trust = self.policy(uses=['PATH_LITERAL_ONLY', use])
                self.assertFalse(self.proof()['safe'])

    def test_live_open_process_and_alias_remain_independent_vetoes(self):
        for collector, consumer in (('_open_references', 'open_files'), ('_process_references', 'processes'),
                                    ('_symlink_references', 'symlinks')):
            with self.subTest(collector=collector), patch.object(self.guard, collector, return_value=(['live-fixture'], [])):
                result = self.proof()
                self.assertFalse(result['safe'])
                self.assertEqual(result['consumers'][consumer], ['live-fixture'])

    def test_visibility_unknowns_are_not_masked(self):
        with patch.object(self.guard, '_open_references', return_value=([], [{'origin': 'proc', 'reason': 'denied'}])):
            self.assertEqual(self.proof()['status'], 'ABSTAIN_UNKNOWN')

    def test_another_reader_wins_in_both_orders(self):
        other = self.root / '10_scripts/live_restore.py'
        self.fs[other] = ('restore_manifest = %r\n' % str(self.data)).encode()
        for order in ([self.reader, other], [other, self.reader]):
            with self.subTest(order=order):
                self.roots = order
                result = self.proof()
                self.assertFalse(result['safe'])
                self.assertIn(str(self.data), result['consumers']['text'])

    def test_late_strong_reader_reexpands_masked_graph(self):
        intermediate = self.root / '09_configs/fixture-bridge.json'
        late = self.root / '10_scripts/late_reader.py'
        self.fs[self.reader] += ('bridge = %r\n' % str(intermediate)).encode()
        self.fs[intermediate] = encoded({'next': str(late)})
        self.fs[late] = ('active_manifest = %r\n' % str(self.data)).encode()
        self.trust = self.policy()
        self.assertFalse(self.proof()['safe'])

    def test_actual_import_edge_cannot_be_downgraded(self):
        self.fs[self.reader] += b'import fixture_module\n'
        self.trust = self.policy()
        with patch.object(self.guard, '_resolve_import', return_value=self.data):
            result = self.proof()
        self.assertFalse(result['safe'])
        self.assertIn(str(self.data), result['consumers']['text'])

    def test_root_json_is_not_masked_by_an_incoming_rule(self):
        self.roots.append(self.data)
        self.assertFalse(self.proof()['safe'])

    def test_pins_must_be_fresh_at_revalidation(self):
        for path in (self.reader, self.data, Path(self.trust.policy_path), Path(self.trust.review_path),
                     self.root / '04_reports/fixture-behavior.json', Path(self.trust.reviewer_source_path)):
            with self.subTest(path=path):
                before = self.proof()
                self.assertTrue(before['safe'], before)
                original = self.fs[path]
                self.fs[path] += b' '
                checked = self.guard.revalidate_before_mutate(before, self.root, semantic_trust=self.trust)
                self.assertFalse(checked['safe'])
                self.fs[path] = original

    def test_omitted_trust_on_revalidation_fails_closed(self):
        self.assertFalse(self.guard.revalidate_before_mutate(self.proof(), self.root)['safe'])

    def test_read_required_inputs_and_asset_drift_remain_protected(self):
        for path in (self.data, self.reader, self.root / '04_reports/fixture-behavior.json'):
            result = self.proof(path=path)
            self.assertFalse(result['safe'])
            self.assertIn(str(path), result['consumers']['read_required'])
        proof = self.proof()
        with patch.object(self.guard, 'snapshot', return_value={'exists': True, 'asset_pin': 'changed'}):
            self.assertFalse(self.guard.revalidate_before_mutate(proof, self.root, semantic_trust=self.trust)['safe'])

    def test_unreviewed_pointer_and_scope_changes_fail(self):
        for change in (lambda p: p['edges'][0]['fields'][0].update(pointer='/missing'),
                       lambda p: p['edges'][0]['fields'][0].update(value=F.OLD_CACHE_ROOTS[1]),
                       lambda p: p['edges'][0].update(reviewed_modes=['new-mode']),
                       lambda p: p['allowed_mutations'][0].update(target='/opt/quant-fabric/other-cache')):
            self.trust = self.policy(edit=change)
            self.assertFalse(self.proof()['safe'])

    def test_json_parsing_and_budgets_fail_closed(self):
        for raw in (b'\xff', b'{', b'{"x": 1, "x": 2}', b'NaN'):
            with self.assertRaises(ValueError):
                self.semantic._json(raw)
            self.trust = self.policy()
            self.fs[self.data] = raw
            self.assertFalse(self.proof()['safe'])
        with patch.object(F, 'MAX_NODES', 1):
            self.trust = self.policy()
            self.assertFalse(self.proof()['safe'])

    def test_maintenance_passes_same_explicit_trust_to_original_proof_and_revalidation(self):
        target = {'path': str(self.target), 'kind': 'remove_tree', 'classification': 'CACHE', 'key': 'old-upgrade-uv'}
        with patch.object(self.maintenance, 'record_path', return_value={'exists': True, 'bytes': 1}), \
             patch.object(self.maintenance, 'prove_before_mutate', wraps=self.guard.prove_before_mutate) as prove:
            prepared = self.maintenance.prepare_target(target, semantic_trust=self.trust)
        self.assertEqual(prepared['decision'], 'READY')
        self.assertIs(prove.call_args.kwargs['semantic_trust'], self.trust)
        with patch.object(self.maintenance, 'revalidate_before_mutate', return_value={'safe': False}) as revalidate:
            result = self.maintenance.execute_prepared(prepared, semantic_trust=self.trust)
        self.assertIs(revalidate.call_args.kwargs['semantic_trust'], self.trust)
        self.assertEqual(result['action'], 'BLOCKED_REVALIDATION')
        with self.assertRaisesRegex(ValueError, 'exact_old_cache_scope'):
            F.maintenance_options(dict(target, path='/opt/quant-fabric/other'), self.trust)

    def test_two_qualified_readers_use_field_intersection_not_union(self):
        self.payload['second_path'] = str(self.target)
        other = self.root / '10_scripts/other_metadata_reader.py'
        self.fs[other] = self.fs[self.reader]
        def second_rule(policy):
            entry = copy.deepcopy(policy['edges'][0])
            entry['reader'] = entry['application_reader'] = self.ref(other)
            entry['fields'] = [{'pointer': '/second_path', 'value': str(self.target)}]
            evidence = json.loads(self.fs[Path(entry['behavior_evidence']['path'])])
            evidence.update(reader=self.ref(other), application_reader=self.ref(other), observations=[
                dict(entry['fields'][0], uses=['PATH_LITERAL_ONLY'], modes=entry['reviewed_modes'])])
            evidence_path = self.root / '04_reports/second-behavior.json'
            self.fs[evidence_path] = encoded(evidence)
            entry['behavior_evidence'] = self.ref(evidence_path)
            policy['edges'].append(entry)

        self.trust = self.policy(edit=second_rule)
        for order in ([self.reader, other], [other, self.reader]):
            self.roots = order
            result = self.proof()
            self.assertFalse(result['safe'])
            self.assertEqual(result['unknowns'], [])
            self.assertIn(str(self.data), result['consumers']['text'])

    def test_json_parent_edge_requires_pinned_real_application_reader(self):
        self.reader = self.root / '04_reports/fixture-parent.json'
        self.fs[self.reader] = encoded({'manifest': str(self.data)})
        self.roots = [self.reader]
        self.trust = self.policy()
        self.assertTrue(self.proof()['safe'])
        self.fs[self.application] += b'# new application mode\n'
        self.assertFalse(self.proof()['safe'])

    def test_data_drift_between_policy_read_and_graph_read_is_not_hidden(self):
        add = self.guard._add_file

        def change(records, path, unknowns, origin):
            if path == self.data:
                self.fs[path] += b' '
            return add(records, path, unknowns, origin)

        with patch.object(self.guard, '_add_file', side_effect=change):
            result = self.proof()
        self.assertFalse(result['safe'])
        self.assertIn('field_data_changed_after_pin', str(result['unknowns']))

    def test_pointer_escaping_exact_scope_and_original_bytes(self):
        value = {'a/b': [{'~key': str(self.target)}], 'still_live': str(self.target)}
        view = json.loads(F.field_view(value, [{'pointer': '/a~1b/0/~0key', 'value': str(self.target)}],
                                     [{'target': str(self.target)}]))
        self.assertIsNone(view['a/b'][0]['~key'])
        self.assertEqual(view['still_live'], str(self.target))
        self.assertEqual(value['a/b'][0]['~key'], str(self.target))
        for invalid in ('/a~2b/0/~0key', '', '/a~1b/00/~0key'):
            with self.assertRaises(ValueError):
                F.field_view(value, [{'pointer': invalid, 'value': str(self.target)}], [{'target': str(self.target)}])


class ActualRegistryReaderTests(unittest.TestCase):
    def test_pinned_registry_metadata_reader_does_not_open_embedded_cache(self):
        source = B.original('registry')
        tree = ast.parse(source)
        names = {'manifest_identity', 'manifest_id', 'valid_sha256', 'declared_root_sha256', 'stable_hash',
                 'project', 'delivery_key'}
        selected = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
        namespace = {'Path': Path, 'Any': object, 'hashlib': hashlib, 'json': json,
                     'SCHEMA_VERSION': 'fixture', 'LEDGER': Path('/fixture/ledger')}
        calls = []
        namespace.update(read_json=lambda p: calls.append(('manifest_read', str(p))) or {
            'manifest_id': 'fixture', 'active_root_sha256': 'a' * 64, 'items': [{'path': F.OLD_CACHE_ROOTS[0]}]},
            sha256_file=lambda p: calls.append(('manifest_hash', str(p))) or 'b' * 64,
            root_sha256=lambda: 'a' * 64, now_iso=lambda: 'fixture')
        exec(compile(ast.Module(body=selected, type_ignores=[]), 'pinned_registry_functions', 'exec'), namespace)
        identity = namespace['manifest_identity'](Path('/fixture/pre-delete-manifest.json'))
        row = dict(identity, status='LEGACY_ACCEPTANCE_ASSERTION', path=F.OLD_CACHE_ROOTS[0])
        result = namespace['project']([row], 0)
        self.assertEqual(result['legacy_duplicate_suppression_pending_revalidation'], [row])
        self.assertEqual(calls, [('manifest_read', '/fixture/pre-delete-manifest.json'),
                                 ('manifest_hash', '/fixture/pre-delete-manifest.json')])
        self.assertEqual(row['path'], F.OLD_CACHE_ROOTS[0])


if __name__ == '__main__':
    unittest.main()
