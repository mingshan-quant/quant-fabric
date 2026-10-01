"""Registrar lifecycle tests, not Worker or independent acceptance evidence."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import program_activation as a


class Controller:
    TERMINAL = {'completed', 'failed'}

    def __init__(self):
        self.rows = []
        self.old_state = 'BUDGET_COMPLETE'
        self.reject = False

    def validate_program(self, program, now):
        return program

    def program_runtime(self, program, root):
        status = self.old_state if program['program_id'] == 'old' else (
            'WAIT_IN_FLIGHT' if self.rows else 'READY')
        return {'status': status}, {}

    def build_task(self, program, selection, root):
        return {'task_id': 'new-first', 'target_node': 'local-01',
                'params': {'research_only': True}}

    def validate_registered_task(self, task, root):
        if self.reject:
            raise ValueError('fixture_post_install_reject')
        refs = json.loads((root / a.REGISTRY).read_bytes())['programs']
        assert len([r for r in refs if r['enabled']]) == 1
        assert [r for r in refs if r['enabled']][0]['path'] == '11_packages/new/program.json'

    def canonical_program_rows(self, program, root):
        return self.rows, []


class ActivationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.directory = self.root / 'receipt'
        self.c = Controller()
        source = Path(__file__).parent
        self.mission = self.put('input/MISSION.md', (source / 'MISSION.received.md').read_bytes())
        self.approval = self.put('input/OWNER.md', (source / 'OWNER_APPROVAL.received.md').read_bytes())
        self.sop = self.put('input/SOP.md', (source / 'SOP.received.md').read_bytes())
        self.allocation_body = {
            'batch': a.BATCH, 'mission_sha256': a.MISSION_SHA,
            'no_real_funds': True, 'new_model_calls': 0,
            'max_concurrent_executions': 1, 'revoked': False,
            'expires_at': '2026-09-26T16:00:00Z',
            'budget': {'max_executions': 3, 'max_task_seconds': 1800},
        }
        allocation = self.put('11_packages/new/allocation.json', a.encoded(self.allocation_body))
        self.program = {'program_id': 'new', 'owner_contract': a.MISSION,
                        'owner_allocation': allocation, 'budget': self.allocation_body['budget'],
                        'expires_at': self.allocation_body['expires_at']}
        old = dict(self.put('11_packages/old/program.json', a.encoded({'program_id': 'old'})), enabled=True)
        new = self.put('11_packages/new/program.json', a.encoded(self.program))
        self.before = a.encoded({'schema_version': 'governed_research_program_registry_v1',
                                 'programs': [old]})
        self.put(str(a.REGISTRY), self.before)
        self.plan = {'mission': a.MISSION, 'batch': a.BATCH,
                     'mission_source': self.mission, 'owner_approval_source': self.approval,
                     'sop_source': self.sop, 'frozen_inputs': [allocation, new],
                     'program': new, 'previous_program': old, 'allocation': allocation,
                     'registry_preimage_sha256': a.sha(self.before)}

    def put(self, relative, raw):
        p = self.root / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
        return {'path': relative, 'sha256': a.sha(raw)}

    def run_activation(self, apply=True):
        return a.activate(self.root, self.directory, self.plan, self.c, apply=apply)

    def test_preview_preserves_runtime(self):
        self.assertEqual(self.run_activation(False)['status'], 'PREVIEW_READY')
        self.assertEqual((self.root / a.REGISTRY).read_bytes(), self.before)

    def test_activation_one_owner_preserves_old(self):
        self.assertEqual(self.run_activation()['status'], 'REGISTERED_EXISTING_OBSERVER')
        d = json.loads((self.root / a.REGISTRY).read_bytes())
        self.assertEqual(sum(bool(r['enabled']) for r in d['programs']), 1)
        self.assertTrue(d['programs'][0]['historical_economic_result_preserved'])
        self.assertEqual(self.c.rows, [])

    def test_duplicate_activation_has_no_second_effect(self):
        self.run_activation()
        before = (self.root / a.REGISTRY).read_bytes()
        self.assertTrue(self.run_activation()['replay'])
        self.assertEqual((self.root / a.REGISTRY).read_bytes(), before)

    def test_post_install_failure_restores_preimage(self):
        self.c.reject = True
        with self.assertRaisesRegex(ValueError, 'post_install_reject'):
            self.run_activation()
        self.assertEqual((self.root / a.REGISTRY).read_bytes(), self.before)
        self.assertFalse((self.directory / 'commit.json').exists())

    def test_crash_after_registry_publication_recovers_without_reenqueue(self):
        self.run_activation(False)
        after = a.candidate(self.before, self.plan)
        a.replace_checked(self.root / a.REGISTRY, self.before, after)
        self.c.rows = [{'task_id': 'new-first', 'status': 'running',
                        'params': {'research_program_id': 'new'}}]
        preview = self.run_activation(False)
        self.assertEqual(preview['status'], 'RECOVERY_READY_NO_REGISTRY_WRITE')
        self.assertFalse((self.directory / 'commit.json').exists())
        got = self.run_activation()
        self.assertEqual(got['recovered_program_state'], 'WAIT_IN_FLIGHT')
        self.assertEqual(len(self.c.rows), 1)

    def test_active_previous_program_not_retired(self):
        self.c.old_state = 'WAIT_IN_FLIGHT'
        with self.assertRaisesRegex(ValueError, 'not_quiescent'):
            self.run_activation()
        self.assertEqual((self.root / a.REGISTRY).read_bytes(), self.before)

    def test_hash_mutation_rejects_before_registry_write(self):
        (self.root / self.plan['program']['path']).write_text('{}')
        with self.assertRaisesRegex(ValueError, 'frozen_reference_mismatch'):
            self.run_activation()
        self.assertEqual((self.root / a.REGISTRY).read_bytes(), self.before)

    def test_wrong_mission_rejected(self):
        self.plan['mission_source']['sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'owner_mission_identity'):
            self.run_activation()

    def test_foreign_registry_update_preserved(self):
        self.run_activation(False)
        foreign = a.encoded({'foreign': True})
        (self.root / a.REGISTRY).write_bytes(foreign)
        with self.assertRaisesRegex(ValueError, 'foreign_registry_change'):
            self.run_activation()
        self.assertEqual((self.root / a.REGISTRY).read_bytes(), foreign)

    def test_out_of_scope_reference_rejected(self):
        self.plan['frozen_inputs'].append({'path': '../outside', 'sha256': '0' * 64})
        with self.assertRaises((ValueError, FileNotFoundError)):
            self.run_activation()

    def test_allocation_model_calls_rejected(self):
        body = dict(self.allocation_body, new_model_calls=1)
        ref = self.put('11_packages/new/allocation.json', a.encoded(body))
        self.program['owner_allocation'] = ref
        self.plan['program'] = self.put('11_packages/new/program.json', a.encoded(self.program))
        self.plan['allocation'] = ref
        self.plan['frozen_inputs'] = [ref, self.plan['program']]
        with self.assertRaisesRegex(ValueError, 'bounded_development_allocation'):
            self.run_activation()

    def test_rollback_restores_functional_old_selection(self):
        self.run_activation()
        self.c.rows = [{'task_id': 'new-first', 'status': 'completed',
                        'params': {'research_program_id': 'new'}}]
        got = a.rollback(self.root, self.directory, self.plan, self.c, apply=True)
        self.assertEqual(got['restored_program_status'], 'BUDGET_COMPLETE')
        self.assertEqual((self.root / a.REGISTRY).read_bytes(), self.before)
        self.assertEqual(got['tasks_preserved'], ['new-first'])

    def test_rollback_does_not_cancel_claimed_task(self):
        self.run_activation()
        self.c.rows = [{'task_id': 'new-first', 'status': 'running',
                        'params': {'research_program_id': 'new'}}]
        with self.assertRaisesRegex(ValueError, 'wait_for_existing_inflight'):
            a.rollback(self.root, self.directory, self.plan, self.c, apply=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
