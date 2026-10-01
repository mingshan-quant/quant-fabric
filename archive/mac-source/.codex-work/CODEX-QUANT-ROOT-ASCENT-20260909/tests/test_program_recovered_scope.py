"""Scope gate tests; custody and arithmetic are exercised by separate tests."""
import copy
import sys
import types
import unittest
from unittest.mock import patch

from test_research_program import c, fixture, task
from cashflow_fixture import cashflow_structured


class RecoveredScopeTests(unittest.TestCase):
    def run_state(self, count, match):
        program = fixture()
        previous = task(program, 'carry', 'failed')
        previous['task_id'] = 'root-ascent-20260909-carry-001-r1-compat1'
        cash = cashflow_structured(count=count)['trade_cashflow_evidence']
        reference = {'sha256': 'a' * 64,
                     'native_execution_settings': {'starting_balance_matches_requested': match},
                     'formal_acceptance': False, 'new_economic_execution': False}
        before = copy.deepcopy((cash, reference))
        recovery = types.ModuleType('original_export_consumer')
        recovery.recovered_outcome = lambda *args: (cash, reference)
        with patch.object(c, 'canonical_program_rows', return_value=([previous], [])), \
                patch.dict(sys.modules, {'original_export_consumer': recovery}):
            result = c.program_runtime(program)
        self.assertEqual((cash, reference), before)
        return result

    def test_zero_has_no_dependency_credit_even_when_settings_match(self):
        for match in (True, False, None):
            with self.subTest(match=match):
                selection, refs = self.run_state(0, match)
                self.assertEqual(selection['status'], 'WAIT_ZERO_SIGNAL_REVIEW')
                self.assertFalse(selection['preregistered_result_eligible'])
                self.assertNotIn('trial', selection)
                self.assertEqual(refs['carry']['sha256'], 'a' * 64)

    def test_nonzero_unproven_settings_cannot_unlock_baseline(self):
        for match in (False, None, 'true', 1):
            with self.subTest(match=match):
                selection, _ = self.run_state(1, match)
                self.assertEqual(selection['status'], 'WAIT_EXECUTION_SPEC_REVIEW')
                self.assertFalse(selection['preregistered_result_eligible'])

    def test_nonzero_explicit_match_preserves_existing_dependency_rules(self):
        selection, _ = self.run_state(1, True)
        self.assertEqual(selection['status'], 'READY')
        self.assertEqual(selection['trial']['trial_id'], 'baseline')

    def test_restart_replay_deterministic(self):
        self.assertEqual(self.run_state(0, False), self.run_state(0, False))


if __name__ == '__main__':
    unittest.main()
