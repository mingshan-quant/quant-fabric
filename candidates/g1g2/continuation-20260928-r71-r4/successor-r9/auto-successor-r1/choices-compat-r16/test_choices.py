"""Isolated choices compatibility specification and exported-F21 regressions.

The actual hash-checked R16 choices_contract22.py is executed below. Copied
original choices9c/policy09 fixtures are pinned beside this test for portability.
This is NOT a genuine identity/HMAC check. Retained bounds and the new explicit
predecessor/current-window restrictions are tested against actual F21 bodies.
Actual accepted-source supply validate_policy, finite read_decision/directory
and intake fill/skeletons bodies run against data-only fixture references.
Counterexample assertions expose output-contract gaps, not safety clearance.
No file writes, network, native calls, signing, registration or DB access.
"""
import ast
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
CONSUMERS = (Path('/opt/quant-fabric/10_scripts') if Path('/opt/quant-fabric/10_scripts').is_dir()
             else BASE / 'finite-migration-r13/10_scripts')
NOW = datetime(2026, 9, 30, 5, 10, 13, tzinfo=timezone.utc)


def pinned(path, pin):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != pin:
        raise AssertionError('reviewed input changed: ' + str(path))
    return data


RELEASE = json.loads(pinned(BASE / 'finite-migration-r13/receiver-compat/intake-release21.json',
                           '5b4ac5351ebe862daf06d312aa386c865d4d1d476e3a3bed1a6460201ad02770'))
ORIGINAL_BYTES = pinned(HERE / 'original_choices9c.py',
                        '9c7f6494c526366837524c1916638fca2711bf4563a925cb84e083e46d3d8412')
ORIGINAL = ModuleType('original_choices_readonly')
exec(compile(ORIGINAL_BYTES, '<original9c7-choices>', 'exec'), ORIGINAL.__dict__)

ACTUAL_BYTES = pinned(HERE / 'choices_contract22.py',
                       '9dd7ed48148d1e96ac87475e114249f8d33b6b7630939618e4be0b6a4637d379')
C21_SPEC = ModuleType('actual_checked_choices22_not_acceptance')
exec(compile(ACTUAL_BYTES, str(HERE / 'choices_contract22.py'), 'exec'), C21_SPEC.__dict__)
SPEC_TREE = ast.parse(ACTUAL_BYTES)

SUPPLY_BYTES = pinned(CONSUMERS / 'research_development_supply_contract.py',
                       RELEASE['source_pins']['research_development_supply_contract.py'])
SUPPLY = ModuleType('actual_supply_contract_data_only')
exec(compile(SUPPLY_BYTES, '<actual-supply-contract>', 'exec'), SUPPLY.__dict__)
FINITE_BYTES = pinned(CONSUMERS / 'research_development_finite_allocation.py',
                       RELEASE['source_pins']['research_development_finite_allocation.py'])
FINITE_TREE = ast.parse(FINITE_BYTES)
HELPER_BYTES = pinned(BASE / 'intake-identity-r15/prepare_native_intake22.py',
                       '3562bab82685d8389af94d10f6cf11a0d0ca70e61331a0f4077aa942c400aac9')
OLD_POLICY_BYTES = pinned(HERE / 'original_policy09.json',
                          '28fee3b13f25dffd039c37ae17c88254c133ca2ea0f4c4b472b6d1a1cda38103')
OLD_POLICY = json.loads(OLD_POLICY_BYTES)


def selected(tree, functions, constants):
    return [node for node in tree.body if
            (isinstance(node, ast.FunctionDef) and node.name in functions) or
            (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in constants for t in node.targets))]


class ChoicesCompatibilityTests(unittest.TestCase):
    def setUp(self):
        class FixtureDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return NOW.astimezone(tz) if tz is not None else NOW.replace(tzinfo=None)
        clock = patch.object(C21_SPEC, 'datetime', FixtureDateTime)
        clock.start()
        self.addCleanup(clock.stop)
        self.objects = {}
        namespace = dict(re=re, Path=Path, timestamp=SUPPLY.timestamp,
                         validate_policy=SUPPLY.validate_policy,
                         object_ref=lambda root, ref: self.objects[ref['path']],
                         versions=SimpleNamespace(POLICY_PATH='fixture-old07-policy', POLICY_SHA='0' * 64))
        body = selected(FINITE_TREE, {'require', 'directory', 'read_decision'},
                        {'SCHEMA', 'DECISION_SCHEMA', 'RESOURCE_SCHEMA', 'PREFIX', 'MISSION', 'BATCH', 'ROLE'})
        exec(compile(ast.Module(body=body, type_ignores=[]), '<actual-F21-selected>', 'exec'), namespace)
        self.F = SimpleNamespace(**namespace)
        helper = dict(copy=copy, datetime=SimpleNamespace(now=lambda tz: NOW), timezone=timezone)
        body = selected(ast.parse(HELPER_BYTES), {'require', 'skeletons', 'fill'},
                        {'SAFE_FIELDS', 'BUDGET', 'CAPS', 'CHOICES'})
        exec(compile(ast.Module(body=body, type_ignores=[]), '<actual-intake22-selected>', 'exec'), helper)
        self.H = SimpleNamespace(**helper)
        self.predecessor = dict(path='11_packages/research_supply/' + OLD_POLICY['policy_id'] + '/policy.json',
                                sha256=hashlib.sha256(OLD_POLICY_BYTES).hexdigest())
        self.objects[self.predecessor['path']] = copy.deepcopy(OLD_POLICY)
        profile = OLD_POLICY['research_profile']['policy']
        self.intake = dict(source_pins=copy.deepcopy(RELEASE['source_pins']), predecessor_policy=self.predecessor,
            evidence=[dict(role='governance_candidates', id='fixture-authority-not-acceptance',
                           reference=dict(path='fixture/authority.json', sha256='a' * 64))])
        self.intake['skeletons'] = self.H.skeletons(self.F, OLD_POLICY, {'fixture': 'material'},
            'b' * 64, 123, {k: dict(path='fixture/' + k + '.json', sha256='c' * 64)
                            for k in ('proposal_interface', 'material_contract', 'consumer_version')}, self.predecessor)
        self.choices = dict(allocate=True, exclusive_new_reservation=True,
            policy_id='economic-loop-c01-finite-fixture16', decision_id='fixture16-decision', resource_id='fixture16-resource',
            at_utc=(NOW - timedelta(minutes=2)).isoformat(), not_before=(NOW - timedelta(minutes=1)).isoformat(),
            expires_at=(NOW + timedelta(days=1)).isoformat(), resource_source_ids=['fixture-authority-not-acceptance'],
            caps=dict(max_proposals=1, max_economic_executions=0, max_model_seconds=profile['timeout_seconds'],
                      max_task_seconds=60, max_concurrent_executions=1, max_output_tokens_per_call=profile['max_tokens']))

    def fill(self, choices):
        return self.H.fill(self.F, self.intake, choices)

    def read_decision(self, values):
        bindings = dict(decision=dict(path='fixture/decision.json', sha256='d' * 64),
                        receiving=dict(path='fixture/receiving.json', sha256='e' * 64), qualification=None)
        self.objects[bindings['decision']['path']] = values['decision']
        self.objects[bindings['receiving']['path']] = dict(schema_version='hermes_versioned_finite_receiving_v1',
            mission=self.F.MISSION, batch=self.F.BATCH, decision=bindings['decision'], status='RECEIVED_NOT_ACCEPTANCE')
        return self.F.read_decision(Path('/fixture-root-not-live'), bindings)

    def test_new_identity_window_rules_retain_original_bounds_and_correction(self):
        old = {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(ORIGINAL_BYTES).body
               if isinstance(n, ast.FunctionDef)}
        new = {n.name: ast.dump(n, include_attributes=False) for n in SPEC_TREE.body if isinstance(n, ast.FunctionDef)}
        self.assertEqual(len(old), 5)
        self.assertEqual(set(old), set(new))
        for name in ('require', 'correction'):
            self.assertEqual(old[name], new[name])
        for name in ('ID', 'POLICY_ID', 'FIELDS', 'CAPS'):
            self.assertEqual(getattr(ORIGINAL, name), getattr(C21_SPEC, name))
        self.assertEqual(ORIGINAL.FINITE_SHA, RELEASE['original_source_pins']['research_development_finite_allocation.py'])
        self.assertEqual(C21_SPEC.FINITE_SHA, RELEASE['source_pins']['research_development_finite_allocation.py'])
        schema = C21_SPEC.contract(self.intake)
        self.assertEqual(schema['properties']['policy_id']['not'], {'const': OLD_POLICY['policy_id']})
        self.assertIn('not_before <= now < expires_at', C21_SPEC.prompt(self.intake))

    def test_unchanged9c7_rejects_actual21_pin_before_native(self):
        with self.assertRaisesRegex(ValueError, 'original_F_pin'):
            ORIGINAL.prompt(self.intake)

    def test_spec_prompt_validate_fill_and_actual_f21_read_decision_pass(self):
        self.assertIn('Accepted source21 choices contract', C21_SPEC.prompt(self.intake))
        self.assertEqual(C21_SPEC.validate(self.intake, self.choices), self.choices)
        values = self.fill(self.choices)
        self.assertEqual(self.F.validate_policy(values['policy'], NOW), values['policy'])
        self.assertEqual(self.read_decision(values), values['decision'])

    def test_f21_export_is_actual_supply_validate_policy(self):
        exports = [n for n in FINITE_TREE.body if isinstance(n, ast.ImportFrom)
                   and n.module == 'research_development_supply_contract']
        self.assertEqual(len(exports), 1)
        self.assertIn('validate_policy', {a.name for a in exports[0].names})
        self.assertIs(self.F.validate_policy, SUPPLY.validate_policy)

    def test_wrong_pin_prompt_and_validation_reject(self):
        self.intake['source_pins']['research_development_finite_allocation.py'] = '0' * 64
        for fn, args in ((C21_SPEC.prompt, (self.intake,)), (C21_SPEC.validate, (self.intake, self.choices))):
            with self.assertRaisesRegex(ValueError, 'accepted_source21_F_pin'):
                fn(*args)

    def test_caps_bounds_match_exported_f21_supply_validator(self):
        for key, lower, upper in [('max_proposals', 1, 12), ('max_economic_executions', 0, 8),
                                  ('max_model_seconds', 240, 300), ('max_task_seconds', 60, 1800),
                                  ('max_concurrent_executions', 1, 1)]:
            for number in (lower, upper):
                with self.subTest(key=key, number=number):
                    value = copy.deepcopy(self.choices)
                    value['caps'][key] = number
                    C21_SPEC.validate(self.intake, value)
                    self.fill(value)

    def test_boolean_caps_rejected_by_choices_and_f21(self):
        for key in self.choices['caps']:
            with self.subTest(key=key):
                value = copy.deepcopy(self.choices)
                value['caps'][key] = True
                with self.assertRaisesRegex(ValueError, 'cap:' + key):
                    C21_SPEC.validate(self.intake, value)
                with self.assertRaisesRegex(ValueError, 'caps'):
                    self.fill(value)

    def test_missing_extra_or_unknown_choice_fields_reject(self):
        for mutate in (lambda v: v.pop('resource_id'), lambda v: v.update(extra='not-admitted')):
            value = copy.deepcopy(self.choices)
            mutate(value)
            with self.assertRaisesRegex(ValueError, 'fields'):
                C21_SPEC.validate(self.intake, value)

    def test_missing_extra_cap_fields_reject(self):
        for mutate in (lambda v: v['caps'].pop('max_proposals'), lambda v: v['caps'].update(extra=1)):
            value = copy.deepcopy(self.choices)
            mutate(value)
            with self.assertRaisesRegex(ValueError, 'cap_fields'):
                C21_SPEC.validate(self.intake, value)

    def test_below_profile_timeout_or_output_budget_reject(self):
        for key in ('max_model_seconds', 'max_output_tokens_per_call'):
            value = copy.deepcopy(self.choices)
            value['caps'][key] -= 1
            with self.assertRaisesRegex(ValueError, 'cap:' + key):
                C21_SPEC.validate(self.intake, value)

    def test_wrong_or_duplicate_evidence_id_reject(self):
        for selected_ids in ([], ['unavailable'], ['fixture-authority-not-acceptance'] * 2):
            value = copy.deepcopy(self.choices)
            value['resource_source_ids'] = selected_ids
            with self.assertRaisesRegex(ValueError, 'resource_source_ids'):
                C21_SPEC.validate(self.intake, value)

    def test_reversed_or_zero_window_reject(self):
        for expires in (self.choices['not_before'], (NOW - timedelta(days=1)).isoformat()):
            value = dict(self.choices, expires_at=expires)
            with self.assertRaisesRegex(ValueError, 'absolute_window'):
                C21_SPEC.validate(self.intake, value)

    def test_non_utc_or_naive_window_reject(self):
        for at in ('2026-09-30T05:00:00', '2026-09-30T05:00:00+08:00'):
            value = dict(self.choices, at_utc=at)
            with self.assertRaisesRegex(ValueError, 'UTC:at_utc'):
                C21_SPEC.validate(self.intake, value)

    def test_id_bounds_and_full_ascii_match_reject(self):
        for key, text in [('decision_id', 'x' * 82), ('resource_id', 'has space'),
                          ('policy_id', 'economic-loop-c01-finite-' + 'x' * 42)]:
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, key):
                    C21_SPEC.validate(self.intake, dict(self.choices, **{key: text}))

    def original_validate(self, value):
        intake = copy.deepcopy(self.intake)
        intake['source_pins'] = copy.deepcopy(RELEASE['original_source_pins'])
        return ORIGINAL.validate(intake, value)

    def test_original_future_window_gap_now_rejected_by_actual_c22_and_fill(self):
        value = dict(self.choices, at_utc=NOW.isoformat(), not_before=(NOW + timedelta(hours=1)).isoformat(),
                     expires_at=(NOW + timedelta(hours=2)).isoformat())
        self.original_validate(value)
        with self.assertRaisesRegex(ValueError, 'currently_active_window'):
            C21_SPEC.validate(self.intake, value)
        with self.assertRaisesRegex(ValueError, 'supply_policy_outside_window'):
            self.fill(value)

    def test_original_expired_window_gap_now_rejected_by_actual_c22_and_fill(self):
        value = dict(self.choices, at_utc=(NOW - timedelta(hours=3)).isoformat(),
                     not_before=(NOW - timedelta(hours=2)).isoformat(), expires_at=(NOW - timedelta(hours=1)).isoformat())
        self.original_validate(value)
        with self.assertRaisesRegex(ValueError, 'currently_active_window'):
            C21_SPEC.validate(self.intake, value)
        with self.assertRaisesRegex(ValueError, 'supply_policy_outside_window'):
            self.fill(value)

    def test_original_same09_identity_gap_now_rejected_by_actual_c22_and_f21(self):
        value = dict(self.choices, policy_id=OLD_POLICY['policy_id'])
        self.original_validate(value)
        with self.assertRaisesRegex(ValueError, 'new_policy_not_predecessor'):
            C21_SPEC.validate(self.intake, value)
        values = self.fill(value)
        with self.assertRaisesRegex(ValueError, 'finite_predecessor_identity'):
            self.read_decision(values)

    def test_counterexample_old_r15_proof_import_uses_wrong_current_entry_namespace(self):
        """Reproduce only the old verifier's actual Python import/path binding."""
        entry = ModuleType('operating_entry')
        entry.ROOT = Path('/fixture-root-not-live')
        entry.BASE = entry.ROOT / '04_reports/fixture'
        entry.HERE = entry.BASE / 'choices-compat-r16'
        state = Path('09_configs/research_settlement_receiver_state')
        R = SimpleNamespace(STATE=state, checked=lambda root, ref: None)
        runner = dict(R=R, reference=lambda root, path:
                      dict(path=str(path.relative_to(root)), sha256='a' * 64))
        entry.retained = lambda: (runner, None)
        old = ModuleType('isolated_frozen_r15_recovery_binding')
        data = pinned(BASE / 'intake-identity-r15/recovery_binding.py',
                       '23ebe91502ccbec2e4fbeffa5388628f61e8fda62b31107247278bdc2f398f0a')
        with patch.dict('sys.modules', {'operating_entry': entry}):
            exec(compile(data, '<actual-frozen-r15-binding>', 'exec'), old.__dict__)
        self.assertIs(old.E, entry)
        original = entry.ROOT / state / old.EVENT
        paths = {'event': original / 'event.json', 'received': original / 'received.json',
                 'completion': original / 'completion.json', 'config': original / 'config.json',
                 'launch_intent': original / 'launch-intent.json',
                 'preflight': entry.BASE / 'intake-identity-r15/live-preflight-r2.json'}
        for name in ('proposal_interface', 'material_contract', 'consumer_version'):
            paths[name] = entry.BASE / 'events' / old.EVENT / 'intake' / (name + '.json')
        proof = dict(schema_version='pre_native_same_event_recovery_v1', event_id=old.EVENT,
                     paid_retry=False, economic_allocation=False, old_records_preserved=True,
                     bindings={key: runner['reference'](entry.ROOT, path) for key, path in paths.items()})
        with self.assertRaisesRegex(ValueError, 'changed_original:preflight'):
            old.verify(proof)


if __name__ == '__main__':
    unittest.main()
