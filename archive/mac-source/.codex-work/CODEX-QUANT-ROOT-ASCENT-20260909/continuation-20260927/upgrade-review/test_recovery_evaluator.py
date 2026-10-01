"""Synthetic gate tests only, not host evidence or authorization."""
import datetime as dt
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('recovery', Path(__file__).with_name('recovery_evaluator.py'))
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)
NOW = dt.datetime(2026, 9, 26, 21, 0, tzinfo=dt.timezone.utc)


class Gates(unittest.TestCase):
    def fixture(self):
        proof = {'status': 'PASS', 'evidence_sha256': 'a' * 64}
        return {'schema': 'upgrade_review_evidence_v1', 'observed_at': NOW.isoformat(),
            'host': R.HOST.copy(), 'active_commit': R.OLD, 'target_commit': R.TARGET,
            'controller': {'gateway_cgroup': '/system.slice/hermes.service',
                'controller_cgroup': '/user.slice/workbench', 'gateway_pid': 101,
                'ancestor_pids': [302, 1], 'out_of_band_recovery_access': proof.copy()},
            'gates': {name: proof.copy() for name in R.GATES},
            'recovery': {'all_writers_quiesced': True, 'old_runtime_available': True,
                'old_runtime_recovery_smoke': proof.copy(), 'target_opened_shared_state': False,
                'shared_state_unchanged_proven': True}}

    def test_missing_evidence_never_arms(self):
        self.assertEqual(R.evaluate({}, NOW)['preconditions'], 'HOLD')

    def test_separate_controller_and_code_only_candidate(self):
        result = R.evaluate(self.fixture(), NOW)
        self.assertEqual(result['recovery'], 'CODE_RESTORE_ONLY_CANDIDATE_NO_DB_REWIND')
        self.assertFalse(result['automatic_action_authorized'])

    def test_hermes_descendant_or_same_cgroup_blocks(self):
        for cgroup, ancestors in (('/system.slice/hermes.service', [302, 1]),
                                   ('/system.slice/hermes.service/child', [302, 1]),
                                   ('/user.slice/workbench', [302, 101, 1])):
            value = self.fixture()
            value['controller'].update(controller_cgroup=cgroup, ancestor_pids=ancestors)
            self.assertEqual(R.evaluate(value, NOW)['preconditions'], 'HOLD')

    def test_unknown_or_later_writes_prohibit_rewind(self):
        for later in (None, True):
            value = self.fixture()
            value['recovery'].update(target_opened_shared_state=True, later_writes=later)
            self.assertEqual(R.evaluate(value, NOW)['recovery'], 'HOLD_NO_AUTOMATIC_STATE_REWIND')

    def test_exact_quiesced_preimage_candidate_only(self):
        value = self.fixture()
        value['recovery'].update(target_opened_shared_state=True, transaction_writes_only_proven=True,
            later_writes=False, preimage_covers_all_mutated_shared_state=True,
            current_generation_preimage={'status': 'PASS', 'evidence_sha256': 'b' * 64},
            preimage_generation='synthetic-1', migration_input_generation='synthetic-1',
            preimage_schema=30, preimage_fts=2)
        self.assertEqual(R.evaluate(value, NOW)['recovery'], 'MATCHING_GENERATION_RESTORE_REQUIRES_MAIN_CONTROL')
        value['recovery']['migration_input_generation'] = 'different'
        self.assertEqual(R.evaluate(value, NOW)['recovery'], 'HOLD_NO_AUTOMATIC_STATE_REWIND')

    def test_schema_number_alone_is_not_recovery(self):
        value = self.fixture()
        value['recovery'].update(target_opened_shared_state=True, preimage_schema=30)
        self.assertEqual(R.evaluate(value, NOW)['recovery'], 'HOLD_NO_AUTOMATIC_STATE_REWIND')

    def test_stale_wrong_host_and_missing_qq_block(self):
        for change in ('stale', 'host', 'qq'):
            value = self.fixture()
            if change == 'stale':
                value['observed_at'] = (NOW - dt.timedelta(hours=1)).isoformat()
            elif change == 'host':
                value['host']['public_ip'] = '127.0.0.1'
            else:
                value['gates'].pop('qq_custom_guard_and_hook_compatibility')
            self.assertEqual(R.evaluate(value, NOW)['preconditions'], 'HOLD')


if __name__ == '__main__':
    unittest.main(verbosity=2)
