"""Offline source35 choice compatibility; no grant, model, signer or dispatch."""
import ast
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


C = load(HERE / 'choices_contract34.py')
OLD = HERE.parent.parent / 'choices-compat-r16/choices_contract22.py'


class Choices35Tests(unittest.TestCase):
    def setUp(self):
        now = datetime.now(timezone.utc)
        self.intake = dict(source_pins={'research_development_finite_allocation.py': C.FINITE_SHA},
            predecessor_policy={'path': '11_packages/research_supply/economic-loop-c01-finite-old/policy.json'},
            skeletons={'policy': {'research_profile': {'policy': {'timeout_seconds': 240, 'max_tokens': 8192}}}},
            evidence=[{'role': 'governance_candidates', 'id': 'synthetic-no-grant'}])
        self.value = dict(allocate=True, exclusive_new_reservation=True,
            policy_id='economic-loop-c01-finite-new', decision_id='decision-new', resource_id='resource-new',
            at_utc=(now - timedelta(minutes=2)).isoformat(),
            not_before=(now - timedelta(minutes=1)).isoformat(),
            expires_at=(now + timedelta(hours=1)).isoformat(), resource_source_ids=['synthetic-no-grant'],
            caps=dict(max_proposals=1, max_economic_executions=1, max_model_seconds=240,
                      max_task_seconds=1800, max_concurrent_executions=1, max_output_tokens_per_call=8192))

    def test_only_source_identity_and_human_label_changed(self):
        old = OLD.read_text()
        expected = old.replace('accepted source21 F', 'accepted source35 F').replace(
            '45a32f83b75a0c3ab49d5ab0a5c53184a58fba652f1b2fde88600e5867c873dc', C.FINITE_SHA).replace(
            'accepted_source21_F_pin', 'accepted_source35_F_pin').replace(
            'Accepted source21 choices contract', 'Accepted source35 choices contract')
        self.assertEqual(expected, (HERE / 'choices_contract34.py').read_text())
        old_functions = {n.name: n for n in ast.parse(old).body if isinstance(n, ast.FunctionDef)}
        new_functions = {n.name: n for n in ast.parse(expected).body if isinstance(n, ast.FunctionDef)}
        for name in ('require', 'validate', 'correction'):
            self.assertEqual(ast.dump(old_functions[name]), ast.dump(new_functions[name]))

    def test_source35_prompt_and_valid_choice(self):
        self.assertIn('Accepted source35 choices contract', C.prompt(self.intake))
        self.assertEqual(C.validate(self.intake, self.value), self.value)

    def test_old_unknown_source_rejected(self):
        for pin in ('45a32f83b75a0c3ab49d5ab0a5c53184a58fba652f1b2fde88600e5867c873dc', '0' * 64):
            self.intake['source_pins']['research_development_finite_allocation.py'] = pin
            with self.assertRaisesRegex(ValueError, 'accepted_source35_F_pin'):
                C.prompt(self.intake)

    def test_cap_identity_authority_and_time_negatives(self):
        mutants = []
        for key in self.value['caps']:
            v = copy.deepcopy(self.value)
            v['caps'][key] = True
            mutants.append(v)
        for key, value in (('policy_id', 'economic-loop-c01-finite-old'),
                           ('decision_id', 'bad id'), ('resource_id', 'x' * 82),
                           ('resource_source_ids', ['unavailable']), ('resource_source_ids', ['synthetic-no-grant'] * 2),
                           ('expires_at', self.value['not_before']), ('at_utc', '2026-10-01T00:00:00+08:00')):
            v = copy.deepcopy(self.value)
            v[key] = value
            mutants.append(v)
        for value in mutants:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    C.validate(self.intake, value)

    def test_correction_only_preserves_real_choices(self):
        original = dict(self.value, decision_id='x' * 82)
        self.assertEqual(C.correction(self.intake, original, self.value), self.value)
        changed = copy.deepcopy(self.value)
        changed['caps']['max_economic_executions'] = 2
        with self.assertRaisesRegex(ValueError, 'only_decision_id_may_change'):
            C.correction(self.intake, original, changed)


if __name__ == '__main__':
    unittest.main()
