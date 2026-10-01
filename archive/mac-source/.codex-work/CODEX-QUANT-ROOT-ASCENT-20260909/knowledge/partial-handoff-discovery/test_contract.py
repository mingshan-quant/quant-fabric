#!/usr/bin/env python3
"""Exercise pinned pure registry code with local fixtures, never acceptance authority."""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
from typing import Any
import unittest

HERE = Path(__file__).resolve().parent
SOURCE = HERE / 'source/canonical_delivery_registry.py'
PIN = '60bb74b00cbb574ef588708782092525a13961ce138512bb25cb2352d35ed0d8'
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
ROOT_HASH = 'a' * 64  # Synthetic identity, not the live Root.
FUNCTIONS = {
    'stable_hash', 'manifest_id', 'declared_root_sha256', 'prior_root_binding',
    'manifest_identity', 'manifest_paths', 'manifest_role', 'role_policy',
    'delivery_key', 'mutable_snapshot_manifest', 'valid_sha256',
    'semantic_snapshot_value', 'mutable_snapshot_semantic_hash',
    'acceptance_projection_fields', 'stale_acceptance_rejection',
    'discover_new', 'project', 'acceptance_already_consumed',
}
CONSTANTS = {
    'SCHEMA_VERSION', 'ACCEPTANCE_PROJECTION_FIELDS', 'CURRENT_DELIVERY_TASK_ID',
    'PACKAGE_MANIFEST_SCHEMA', 'HISTORICAL_ATTACHMENT_MARKERS',
    'MUTABLE_SNAPSHOT_VOLATILE_FIELDS',
    'ACCEPTANCE_REQUIRED_FIELDS', 'ACCEPTANCE_OPTIONAL_FIELDS',
}


def load_pure_source(path=SOURCE):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError('SOURCE_REBASE_REQUIRED')
    tree = ast.parse(raw)
    selected = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in FUNCTIONS:
            selected.append(node)
        elif isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id in CONSTANTS
                for target in node.targets):
            # Only literals, optionally wrapped in the builtin frozenset, are safe.
            value = node.value
            if isinstance(value, ast.Call):
                if not (isinstance(value.func, ast.Name) and value.func.id == 'frozenset'
                        and len(value.args) == 1 and not value.keywords):
                    raise ValueError('NON_LITERAL_CONSTANT')
                value = value.args[0]
            ast.literal_eval(value)
            selected.append(node)
    found = {n.name for n in selected if isinstance(n, ast.FunctionDef)}
    if found != FUNCTIONS:
        raise ValueError('PURE_CONTRACT_FUNCTION_MISSING')
    env = {'Any': Any, 'Path': Path, 'hashlib': hashlib, 'json': json}
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), 'exec'), env)
    return env


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='.contract-test-', dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.reports = self.root / 'reports'
        self.reports.mkdir()
        self.env = load_pure_source()
        self.events = []
        self.env.update(
            ROOT=self.root, REPORTS=self.reports, LEDGER=self.root / 'NOT_WRITTEN.jsonl',
            read_json=lambda path: json.loads(path.read_text()),
            sha256_file=lambda path: hashlib.sha256(path.read_bytes()).hexdigest(),
            root_sha256=lambda: ROOT_HASH,
            load_active_root=lambda root: {'sha256': ROOT_HASH},
            now_iso=lambda: '2026-09-09T00:00:00+00:00',
            append_event=self.append_memory_event,
        )

    def append_memory_event(self, event, *, known_ids):
        self.events.append(dict(event))
        return True

    def fixture(self, *, filename='partial_handoff_S1_manifest.json', **overrides):
        data = {
            'manifest_id': MISSION, 'task_id': MISSION, 'delivery_revision': 'S1',
            'registry_role': 'CURRENT_FROZEN_DELIVERY',
            'immutable_delivery_manifest': True, 'active_root_sha256': ROOT_HASH,
            'mission_complete': False, 'completion_scope': 'PARTIAL_SUPPORT_ONLY',
        }
        data.update(overrides)
        path = self.reports / filename
        path.write_text(json.dumps(data, sort_keys=True))
        return path, data

    def discover(self, rows=None):
        rows = rows or []
        self.env['discover_new'](set(), rows)
        return self.env['project'](rows + self.events, len(self.events))

    def test_exact_source_pin(self):
        self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(), PIN)

    def test_unexpected_source_fails_closed(self):
        changed = self.root / 'changed.py'
        changed.write_bytes(SOURCE.read_bytes() + b'\n')
        with self.assertRaisesRegex(ValueError, 'SOURCE_REBASE_REQUIRED'):
            load_pure_source(changed)

    def test_no_authority_function_loaded(self):
        self.assertTrue({'refresh', 'consume_acceptances', 'expected_acceptance_signature',
                         'acknowledge_notification'}.isdisjoint(self.env))

    def test_same_task_explicit_s1_is_new_unreviewed_not_accepted(self):
        self.fixture()
        state = self.discover()
        self.assertEqual(state['pending_notification_count'], 1)
        row = state['pending_notifications'][0]
        self.assertEqual(row['delivery_id'], MISSION)
        self.assertEqual(row['status'], 'NEW_UNREVIEWED')
        self.assertFalse(row['canonical_accepted'])
        self.assertEqual(row['active_root_sha256'], ROOT_HASH)
        self.assertEqual(state['hard_gate_authority'], 'none')

    def test_unknown_mission_without_explicit_role_is_historical(self):
        path, data = self.fixture()
        del data['registry_role']
        path.write_text(json.dumps(data))
        state = self.discover()
        self.assertEqual(state['pending_notification_count'], 0)
        self.assertEqual(state['deliveries'][0]['status'], 'HISTORICAL_FROZEN_DELIVERY')

    def test_publication_json_is_not_a_manifest_discovery_surface(self):
        self.fixture(filename='publication.json')
        self.assertEqual(self.discover()['delivery_count'], 0)

    def test_worker_package_schema_is_dependency_without_explicit_role(self):
        path, data = self.fixture(schema_version='quant_fabric_worker_package_manifest_v2')
        del data['registry_role']
        self.assertEqual(self.env['manifest_role'](path, data), 'PACKAGE_MANIFEST_DEPENDENCY')

    def test_latest_without_immutable_is_not_frozen_delivery(self):
        self.fixture(filename='handoff_manifest_latest.json', immutable_delivery_manifest=False)
        state = self.discover()
        self.assertEqual(state['deliveries'][0]['status'], 'MUTABLE_SNAPSHOT_NOT_A_DELIVERY')
        self.assertEqual(state['pending_notification_count'], 0)

    def test_immutable_flag_overrides_latest_heuristic_not_recommended_naming(self):
        path, data = self.fixture(filename='handoff_manifest_latest.json')
        self.assertFalse(self.env['mutable_snapshot_manifest'](path, data))

    def test_s1_to_s2_changes_identity_without_new_task_or_root(self):
        path, data = self.fixture()
        first = self.env['manifest_identity'](path)
        data['delivery_revision'] = 'S2'
        path.write_text(json.dumps(data, sort_keys=True))
        second = self.env['manifest_identity'](path)
        self.assertNotEqual(first['delivery_identity'], second['delivery_identity'])
        self.assertEqual(first['delivery_id'], second['delivery_id'])
        self.assertEqual(first['active_root_sha256'], second['active_root_sha256'])

    def test_identity_uses_actual_bytes_not_just_semantic_json(self):
        path, data = self.fixture()
        first = self.env['manifest_identity'](path)
        path.write_text(json.dumps(data, indent=2, sort_keys=True))
        self.assertNotEqual(first['delivery_identity'], self.env['manifest_identity'](path)['delivery_identity'])

    def test_identity_excludes_path_but_projection_key_includes_it(self):
        first, _ = self.fixture()
        second = self.reports / 'copy_manifest.json'
        second.write_bytes(first.read_bytes())
        a, b = [self.env['manifest_identity'](p) for p in (first, second)]
        self.assertEqual(a['delivery_identity'], b['delivery_identity'])
        self.assertNotEqual(self.env['delivery_key'](a), self.env['delivery_key'](b))

    def test_notification_ack_does_not_grant_acceptance(self):
        self.fixture()
        state = self.discover()
        row = state['deliveries'][0]
        ack = {'event_type': 'DELIVERY_NOTIFICATION_ACK', 'delivery_identity': row['delivery_identity']}
        projected = self.env['project']([row, ack], 0)
        self.assertEqual(projected['pending_notification_count'], 0)
        self.assertEqual(projected['new_unreviewed_count'], 1)
        self.assertEqual(projected['canonical_accepted_count'], 0)

    def test_exact_replay_deduplicates_in_memory(self):
        self.fixture()
        self.discover()
        rows = list(self.events)
        self.events.clear()
        self.assertEqual(self.env['discover_new'](set(), rows), 0)
        self.assertEqual(self.events, [])

    def test_mutation_is_successor_unreviewed_not_accepted(self):
        path, data = self.fixture()
        first = self.discover()['deliveries'][0]
        self.events.clear()
        data['delivery_revision'] = 'S2'
        path.write_text(json.dumps(data))
        state = self.discover([first])
        row = state['deliveries'][0]
        self.assertEqual(row['status'], 'NEW_UNREVIEWED')
        self.assertFalse(row['canonical_accepted'])
        self.assertEqual(row['supersedes_delivery_identity'], first['delivery_identity'])

    def test_scope_and_files_are_not_semantically_verified_by_registry(self):
        self.fixture(status='BUILDER_ONLY_NOT_ACCEPTANCE', files=[{'path': 'NOT_PRESENT', 'sha256': 'b' * 64}])
        state = self.discover()
        self.assertEqual(state['pending_notification_count'], 1)
        self.assertNotIn('mission_complete', state['deliveries'][0])
        self.assertNotIn('files', state['deliveries'][0])
        self.assertFalse(state['deliveries'][0]['canonical_accepted'])

    def test_declared_root_and_signer_current_root_must_be_reconciled(self):
        path, _ = self.fixture(active_root_sha256='b' * 64)
        registry_identity = self.env['manifest_identity'](path)
        signer_identity = self.env['manifest_identity'](path, root_binding=ROOT_HASH)
        self.assertNotEqual(registry_identity['delivery_identity'], signer_identity['delivery_identity'])

    def test_receipt_contract_has_no_partial_decision_variant(self):
        source = (HERE / 'source/hub_canonical_accept.py').read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(),
                         '9e1fcc218b4cb6a5d4bf3228e34ec8a0d4e6e1eb2569e4131c1e2b764e27ef5b')
        tree = ast.parse(source)
        choices = [ast.literal_eval(k.value) for n in ast.walk(tree) if isinstance(n, ast.Call)
                   for k in n.keywords if k.arg == 'choices']
        self.assertIn(('ACCEPTED', 'ACCEPTED_WITH_NOTES'), choices)
        fields = self.env['ACCEPTANCE_REQUIRED_FIELDS'] | self.env['ACCEPTANCE_OPTIONAL_FIELDS']
        self.assertNotIn('task_id', fields)
        self.assertNotIn('mission_complete', fields)
        self.assertNotIn('completion_scope', fields)
        self.assertIn('notes', fields)

    def test_receipt_replay_requires_same_evidence_hash_and_identity(self):
        synthetic = {'event_type':'CANONICAL_ACCEPTED', 'canonical_accepted':True,
                     'acceptance_evidence_sha256':'c' * 64, 'delivery_identity':'d' * 64}
        check = self.env['acceptance_already_consumed']
        self.assertTrue(check({'delivery_identity':'d' * 64}, 'c' * 64, [synthetic]))
        self.assertFalse(check({'delivery_identity':'e' * 64}, 'c' * 64, [synthetic]))
        self.assertFalse(check({'delivery_identity':'d' * 64}, 'f' * 64, [synthetic]))

    def test_live_job_is_no_agent_notification_not_automatic_reviewer(self):
        snapshot = json.loads((HERE / 'entrypoint_snapshot.json').read_text())
        job = next(j for j in snapshot['jobs_metadata'] if j['name']=='codex-window-and-delivery-observer')
        self.assertTrue(job['enabled'])
        self.assertTrue(job['no_agent'])
        self.assertFalse(job['prompt_present'])
        self.assertTrue(job['script'].endswith('canonical_delivery_notification_dispatch.py'))


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ContractTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {
        'checked_at': datetime.now(timezone.utc).isoformat(),
        'status': 'PASS' if result.wasSuccessful() else 'FAIL',
        'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'registry_source_sha256': PIN, 'hub_calls': 0, 'authority_calls': 0,
        'fixtures_removed': not any(HERE.glob('.contract-test-*')),
        'scope': 'PURE_PINNED_CONTRACT_AND_CAPTURED_RUNTIME_ASSERTIONS_NOT_ACCEPTANCE',
    }
    (HERE / 'test_results.json').write_text(json.dumps(report, indent=2) + '\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
