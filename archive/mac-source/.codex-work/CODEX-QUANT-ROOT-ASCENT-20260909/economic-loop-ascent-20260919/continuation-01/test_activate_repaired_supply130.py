"""Offline adapter regression. No SSH, staging, model call or activation."""
import ast
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import activate_repaired_supply130 as adapter

P = Path(__file__).resolve().parent / 'repair3-preparation'
sys.path.insert(0, str(P))
import repair3 as r
from test_repair3 import fixture, NOW


class ProjectionIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Execute the actual remote helper definitions, never its top-level actions.
        tree = ast.parse(adapter.REMOTE_CODE)
        names = {'require', 'sha', 'read', 'settlement_and_projection'}
        functions = ast.Module(body=[n for n in tree.body
                                    if isinstance(n, ast.FunctionDef) and n.name in names],
                               type_ignores=[])
        import hashlib
        cls.ns = {'r': r, 'P': P, 'hashlib': hashlib}
        exec(compile(functions, '<actual-adapter-functions>', 'exec'), cls.ns)
        adapter.prep_files()
        cls.manifest = json.loads(adapter.plain(P/'MANIFEST.json', adapter.PREP_SHA))

    def state(self, status='WAIT_SAME_CONTRACT_REPAIR', **changes):
        current = {'status': status, 'policy_id': r.OLD_ID, 'policy_sha256': r.OLD_IDENTITY}
        if status == 'EXECUTION_FAILURE':
            current['task_id'] = r.FAILED_TASK
        current.update(changes)
        return current

    def split(self, current, manifest=None):
        return self.ns['settlement_and_projection'](
            self.manifest if manifest is None else manifest, r.json_bytes(current))

    def test_wait_without_task_uses_actual_historical_settlement_and_prepares(self):
        historical, projection = self.split(self.state())
        self.assertEqual(historical, (P/'fixtures/settlement.json').read_bytes())
        self.assertEqual(r.load(historical)['state']['status'], 'EXECUTION_FAILURE')
        self.assertEqual(projection['status'], 'WAIT_SAME_CONTRACT_REPAIR')
        self.assertIsNone(projection['task_id'])
        facts, trusted = fixture()  # Future proof is explicitly synthetic, not target evidence.
        facts['settlement_raw'] = historical
        facts['fresh_state']['current_projection'] = projection
        raw = r.json_bytes(trusted)
        prepared = r.prepare(facts, raw, r.sha(raw), NOW)
        self.assertEqual(prepared['budget_remaining'],
                         {'proposals': 3, 'economic': 4, 'worker_seconds': 8100})

    def test_execution_failure_and_wait_with_matching_task(self):
        for current in (self.state('EXECUTION_FAILURE'), self.state(task_id=r.FAILED_TASK)):
            historical, projection = self.split(current)
            self.assertEqual(projection['sha256'], r.sha(r.json_bytes(current)))
            self.assertEqual(projection['task_id'], r.FAILED_TASK)
            self.assertEqual(r.load(historical)['state']['status'], 'EXECUTION_FAILURE')

    def test_foreign_policy_identity_fails(self):
        for change in ({'policy_id': r.NEW_ID}, {'policy_sha256': '0'*64}):
            with self.assertRaisesRegex(ValueError, 'CURRENT_PROJECTION_POLICY_IDENTITY'):
                self.split(self.state(**change))

    def test_non_repair_current_status_fails(self):
        for status in ('COMPLETED', 'ACTIVE', 'WAIT', None):
            with self.assertRaisesRegex(ValueError, 'CURRENT_PROJECTION_STATE'):
                self.split(self.state(status))

    def test_wrong_task_or_failure_missing_task_fails(self):
        for status, task in (('EXECUTION_FAILURE', None), ('EXECUTION_FAILURE', 'foreign'),
                             ('WAIT_SAME_CONTRACT_REPAIR', 'foreign')):
            with self.assertRaisesRegex(ValueError, 'CURRENT_PROJECTION_TASK_IDENTITY'):
                self.split(self.state(status, task_id=task))

    def test_manifest_entry_must_be_unique(self):
        m = copy.deepcopy(self.manifest)
        row = next(x for x in m['files'] if x['path'] == 'fixtures/settlement.json')
        for rows in ([x for x in m['files'] if x != row], m['files']+[row]):
            with self.assertRaisesRegex(ValueError, 'HISTORICAL_SETTLEMENT_MANIFEST_ENTRY'):
                self.split(self.state(), {'files': rows})

    def test_historical_mutation_rejected_before_prepare(self):
        original = Path.read_bytes
        target = P/'fixtures/settlement.json'
        def mutated(path):
            raw = original(path)
            return raw+b' ' if path == target else raw
        with patch.object(Path, 'read_bytes', mutated):
            with self.assertRaisesRegex(ValueError, 'FILE_HASH_settlement.json'):
                self.split(self.state())

    def test_current_projection_still_byte_cas_guarded_before_transaction(self):
        tree = ast.parse(adapter.REMOTE_CODE)
        call = next(n for n in ast.walk(tree) if isinstance(n, ast.Call)
                    and any(isinstance(x, ast.Constant)
                            and x.value == 'CURRENT_PROJECTION_CHANGED_BEFORE_CAS' for x in n.args))
        expression = compile(ast.Expression(call), '<actual-cas-check>', 'eval')
        original = r.json_bytes(self.state())
        namespace = {'require': adapter.require, 'R': Path('/not-a-real-root'),
                     'state_raw': original, 'read': lambda _: original}
        eval(expression, namespace)
        namespace['read'] = lambda _: original+b' '
        with self.assertRaisesRegex(ValueError, 'CURRENT_PROJECTION_CHANGED_BEFORE_CAS'):
            eval(expression, namespace)
        self.assertLess(adapter.REMOTE_CODE.index('CURRENT_PROJECTION_CHANGED_BEFORE_CAS'),
                        adapter.REMOTE_CODE.index('transaction=tx.apply_or_recover'))

    def test_actual_main_trusted130_and_publisher_pins(self):
        target = adapter.HERE/'main-trusted130.json'
        self.assertEqual(adapter.trusted_inputs(target,
            '2561024f971fc56102b0ab4caa1b475aa62cf0d6fe82f11be40ac8ab34c459f3',
            'e8bc8ab5f42b4c9718a673dd9a1fcf258ea049681242913acd1db05fcf4b3308'), target)

    def test_remote_compiles_and_recovery_precedes_fresh_state_checks(self):
        compile(adapter.REMOTE_CODE, '<adapter-remote>', 'exec')
        self.assertLess(adapter.REMOTE_CODE.index('recovered=tx.apply_or_recover'),
                        adapter.REMOTE_CODE.index('settlement,projection='))
        self.assertNotIn("settlement=r.json_bytes({'state':r.load(state_raw)", adapter.REMOTE_CODE)


if __name__ == '__main__':
    unittest.main()
