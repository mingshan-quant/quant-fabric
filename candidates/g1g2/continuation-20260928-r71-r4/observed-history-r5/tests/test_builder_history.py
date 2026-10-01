import ast
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parents[1]


def selected_module(name, functions):
    source = (HERE / 'candidate' / (name + '.py')).read_text()
    tree = ast.parse(source)
    body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in functions]
    module = types.ModuleType(name)
    module.__dict__.update(ROOT=Path('/nonexistent-fixture-root'), datetime=datetime,
        timezone=timezone, Path=Path, json=json, hashlib=hashlib,
        SCHEMA='governed_research_program_v1', SAMPLE='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
        KINDS={'MECHANISM', 'BASELINE', 'EVALUATOR_CALIBRATION', 'REPLICATION', 'MECHANISM_IMPROVEMENT'})
    exec(compile(ast.Module(body=body, type_ignores=[]), str(HERE / name), 'exec'), module.__dict__)
    return module


def fixture():
    return {'schema_version': 'governed_research_program_v1', 'program_id': 'old-001',
        'owner_contract': 'frozen-authority', 'expires_at': '2020-01-01T00:00:00Z',
        'research_only': True, 'no_real_funds': True, 'no_automatic_promotion': True,
        'sample_class': 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
        'budget': {'max_executions': 1, 'max_task_seconds': 60},
        'trials': [{'trial_id': 'trial-001', 'experiment_kind': 'MECHANISM',
            'research_identity': dict.fromkeys(['mechanism', 'information_source', 'intervention', 'window', 'cost_model'], 'fixed'),
            'independent_mechanism_increment': False}]}


class HistoryBoundary(unittest.TestCase):
    def setUp(self):
        self.module = selected_module('research_program_controller', {
            'timestamp', 'digest', 'validate_program_contract', 'validate_program',
            'program_runtime', 'observed_program_evidence', '_program_runtime'})
        self.program = fixture()
        self.module.canonical_program_rows = Mock(return_value=([], []))
        self.module.compatibility_parent = Mock(return_value=None)
        self.module.select_trial = Mock(side_effect=ValueError('program_expired'))
        review = types.ModuleType('research_program_review')
        review.reviewed_termination = Mock(return_value=None)
        self.patch = patch.dict(sys.modules, research_program_review=review)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_expired_observation_has_no_execution_selection(self):
        before = copy.deepcopy(self.program)
        self.assertEqual(self.module.observed_program_evidence(self.program), {})
        self.module.select_trial.assert_not_called()
        self.assertEqual(self.program, before)

    def test_live_validation_still_rejects_expired(self):
        with self.assertRaisesRegex(ValueError, 'program_expired'):
            self.module.validate_program(self.program, datetime.now(timezone.utc))

    def test_default_runtime_still_selects_and_rejects(self):
        with self.assertRaisesRegex(ValueError, 'program_expired'):
            self.module.program_runtime(self.program)
        self.module.select_trial.assert_called_once()

    def test_valid_current_authority_unchanged(self):
        self.program['expires_at'] = '2099-01-01T00:00:00Z'
        self.assertIs(self.module.validate_program(self.program, datetime.now(timezone.utc)), self.program)

    def test_historical_structural_checks_are_not_skipped(self):
        for key, bad in [('schema_version', 'bad'), ('owner_contract', ''),
                         ('no_real_funds', False), ('sample_class', 'PROTECTED_OOS'),
                         ('expires_at', '2020-01-01')]:
            with self.subTest(key=key):
                program = copy.deepcopy(self.program)
                program[key] = bad
                with self.assertRaises(ValueError):
                    self.module.observed_program_evidence(program)

    def test_historical_mutated_program_is_rejected(self):
        task = {'task_id': 'old-execution', 'params': {'research_program_id': 'old-001',
                'research_program_sha256': '0' * 64, 'research_program_trial_id': 'trial-001'}}
        self.module.canonical_program_rows.return_value = ([task], [])
        with self.assertRaisesRegex(ValueError, 'program_mutation_after_execution'):
            self.module.observed_program_evidence(self.program)

    def test_historical_unregistered_trial_is_rejected(self):
        task = {'task_id': 'old-execution', 'params': {'research_program_id': 'old-001',
                'research_program_sha256': self.module.digest(self.program),
                'research_program_trial_id': 'unknown'}}
        self.module.canonical_program_rows.return_value = ([task], [])
        with self.assertRaisesRegex(ValueError, 'unregistered_program_trial'):
            self.module.observed_program_evidence(self.program)

    def test_repeat_observation_does_not_select_or_mutate(self):
        self.assertEqual(self.module.observed_program_evidence(self.program),
                         self.module.observed_program_evidence(self.program))
        self.module.select_trial.assert_not_called()

    def test_paired_dsl_observation_is_explicitly_unsupported(self):
        self.program['execution_task_type'] = 'research_paired_calibration'
        self.program['cost_model'] = {'fee_per_side': .0005, 'slippage_per_side': .0005}
        with self.assertRaisesRegex(ValueError, 'observed_dsl_evidence_requires_non_paired_program'):
            self.module.observed_program_evidence(self.program)


if __name__ == '__main__':
    unittest.main()
