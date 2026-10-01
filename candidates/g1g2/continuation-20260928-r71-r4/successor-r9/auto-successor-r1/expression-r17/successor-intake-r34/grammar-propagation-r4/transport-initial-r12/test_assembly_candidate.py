"""Offline assembly invariants; no Hub authority is simulated."""
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import assemble_transport_candidate as A
from test_transport_initial import actual, candidate as material, grammar_prefix, marked, migration


class Assembly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.built = A.build()

    def test_exact_source24_three_changed(self):
        before = self.built['source']['consumer_migration_scope']['replacement_source_pins']
        after = self.built['replacement']
        self.assertEqual(len(before), len(after), 24)
        self.assertEqual({name for name in before if before[name] != after[name]}, set(A.CHANGED))
        self.assertEqual(self.built['scope']['source_authority'], A.SOURCE_AUTHORITY)
        self.assertEqual(self.built['scope']['policy_id'], self.built['policy']['policy_id'])
        self.assertNotEqual(self.built['source']['consumer_migration_scope']['policy_id'],
                            self.built['policy']['policy_id'])
        self.assertTrue(migration.transport_source_binding(
            self.built['policy'], self.built['scope'], before))

    def test_descriptors_only_repin_sources(self):
        for key, body in self.built['descriptors'].items():
            old = A.existing(self.built['policy'][key])
            new = json.loads(body)
            old_sources, new_sources = old.pop('sources'), new.pop('sources')
            self.assertEqual(old, new)
            self.assertEqual([row['path'] for row in old_sources],
                             [row['path'] for row in new_sources])
            self.assertEqual({row['path']: row['sha256'] for row in new_sources},
                {'10_scripts/' + name: self.built['replacement'][name]
                 for name in (Path(row['path']).name for row in old_sources)})

    def test_owner_only_supply_pin_and_four_cas_launchers(self):
        old = self.built['source']['consumer_owner_scope']
        new = self.built['owner']
        self.assertEqual(new['import_modules'], old['import_modules'])
        self.assertEqual(len(new['entrypoints']), len(old['entrypoints']))
        self.assertEqual(self.built['adapter'].count(
            self.built['replacement'][A.CHANGED[0]].encode()), 1)
        original_adapter = (A.R4 / 'independent-review/pending-reconcile-r1/owner/'
                            'pending_decision_adapter.py').read_bytes()
        self.assertEqual(self.built['adapter'], original_adapter.replace(
            A.OLD[A.CHANGED[0]].encode(), self.built['replacement'][A.CHANGED[0]].encode(), 1))
        self.assertEqual(len(self.built['launchers']), 4)
        for row in self.built['launchers']:
            self.assertEqual(A.sha(row['before']), row['before_sha256'])
            self.assertEqual(A.sha(row['after']), row['after_sha256'])
            self.assertEqual(row['before'].count(self.built['old_prefix'].encode()), 1)
            self.assertEqual(row['after'].count(self.built['new_prefix'].encode()), 1)
            self.assertEqual(row['after'], row['before'].replace(
                self.built['old_prefix'].encode(), self.built['new_prefix'].encode(), 1))

    def test_old001_snapshot_and_prior_rejection_unchanged(self):
        scope = self.built['scope']
        request = scope['prior_rejection']['request']
        decision = scope['prior_rejection']['decision']
        self.assertEqual(A.sha((A.PREIMAGE / request['path']).read_bytes()), request['sha256'])
        self.assertEqual(A.sha((A.PREIMAGE / decision['path']).read_bytes()), decision['sha256'])
        self.assertEqual(json.loads((A.PREIMAGE / request['path']).read_bytes())['sequence'], 1)
        self.assertEqual(json.loads((A.PREIMAGE / decision['path']).read_bytes())['status'],
                         'PROPOSAL_REJECTED')

    def test_assembled_scope_hash_in_marked002_material_replay(self):
        data = actual()
        context = marked(data)
        context['initial_transport']['migration_scope_sha256'] = A.sha(A.encoded(self.built['scope']))
        task = material.compose_material_request(data['policy'], data['sequence'], context,
            data['observations'], grammar_prefix(data), context['material_projection'],
            context['material_initial']['projection_reference'], 'material_initial')
        view = task['params']['input_artifact']['observations'][-1]['projection']
        self.assertEqual(material.encoded(material.reconstruct_initial_grid(
            view, context['material_projection'])), material.encoded(context['material_projection']))
        proof = material.request_transport_proof(task)
        self.assertLessEqual(proof['prompt_utf8_bytes'], material.MAX_PROMPT_UTF8)
        self.assertLess(proof['conservative_argv_utf16_units'], material.MAX_ARGV_UTF16)

    def test_stale_source_or_snapshot_fails_closed(self):
        with patch.object(A, 'OLD', dict(A.OLD, **{A.CHANGED[0]: '0' * 64})):
            with self.assertRaisesRegex(ValueError, 'current24_source60'):
                A.build()
        with patch.object(A, 'SOURCE60_SHA', '0' * 64):
            with self.assertRaisesRegex(ValueError, 'pin:'):
                A.build()

    def test_frozen_output_is_idempotent(self):
        plan = A.assemble()
        self.assertEqual(A.assemble(), plan)
        self.assertEqual(A.sha((A.HERE / A.REVIEW / 'consumer_migration_scope.json').read_bytes()),
                         plan['source_scope_reference']['sha256'])
        self.assertEqual(A.sha((A.HERE / 'candidate/pending_decision_adapter.py').read_bytes()),
                         plan['adapter']['sha256'])


if __name__ == '__main__':
    unittest.main()
