"""First-entry holdout checks on synthetic bytes: the frozen cost model, the retained registration read-back, the
historical first-exposure proof, the recursive-analysis output and the pinned pool JSON readers.  The registration
builder is replaced by a recording stand-in; nothing here reads a file, an account, a venue or a credential."""
from datetime import datetime, timezone
from decimal import Decimal
from unittest import mock
import hashlib
import json
import math
import unittest

from executor import live_first_entry_v1 as L
from producer.contract_v1 import ContractError

COST = {'commission': 'QUOTE_COMMISSION_PER_FILL', 'funding': 'SIGNED_SETTLEMENT',
        'slippage': 'DEBIT_OUTSIDE_REFERENCE_GROSS', 'unfilled': 'COST_ON_ALL_ELIGIBLE_UNFILLED'}
DEV_COST = dict(COST, slippage='TO_MEASURE_LIVE', unfilled='TO_MEASURE_LIVE')
DEV_FREEZE = 'qf.live.development-freeze.v1'


def raw_of(value):
    return json.dumps(value, sort_keys=True).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def at(text):
    return datetime.fromisoformat(text.replace('Z', '+00:00'))


class HoldoutModel(unittest.TestCase):
    def model(self, development=False, **changes):
        value = {'schema': 'qf.live.development-cost-model.v1' if development else 'qf.live.holdout-cost-model.v1',
                 'evaluator_sha256': 'e' * 64, 'commission_multiplier': 2,
                 'coverage': dict(DEV_COST if development else COST)}
        value.update(changes)
        return {k: v for k, v in value.items() if v is not None}

    def check(self, model, development=False, raw=None, pin=None):
        raw = raw_of(model) if raw is None else raw
        freeze = {'schema': DEV_FREEZE if development else 'qf.live.holdout-freeze.v1',
                  'cost_model_sha256': digest(raw) if pin is None else pin}
        return L._holdout_model(freeze, raw)

    def refused(self, *args, **kwargs):
        with self.assertRaisesRegex(ContractError, '^live_holdout_cost_model_binding$'):
            self.check(*args, **kwargs)

    def test_holdout_and_development_models_are_returned(self):
        self.assertEqual(self.check(self.model()), self.model())
        self.assertEqual(self.check(self.model(True), development=True), self.model(True))

    def test_schema_and_coverage_follow_the_freeze_kind(self):
        self.refused(self.model(True), development=False)
        self.refused(self.model(False), development=True)
        self.refused(self.model(coverage=DEV_COST))
        self.refused(self.model(True, coverage=COST), development=True)
        self.refused(self.model(schema='qf.live.development-cost-model.v1'))

    def test_only_the_exact_development_freeze_schema_selects_the_development_model(self):
        model = self.model()
        raw = raw_of(model)
        for schema in ('qf.live.development-freeze.v2', 'qf.live.development-freeze.v1 '):
            with self.subTest(schema=schema):
                self.assertEqual(L._holdout_model({'schema': schema, 'cost_model_sha256': digest(raw)}, raw), model)
                dev = raw_of(self.model(True))
                with self.assertRaisesRegex(ContractError, '^live_holdout_cost_model_binding$'):
                    L._holdout_model({'schema': schema, 'cost_model_sha256': digest(dev)}, dev)

    def test_bytes_must_match_the_frozen_pin(self):
        model = self.model()
        self.refused(model, pin=digest(raw_of(model) + b' '))
        self.refused(model, pin=digest(raw_of(model)).upper())

    def test_model_must_be_an_object_with_exact_fields(self):
        self.refused(None, raw=b'[]')
        self.refused(self.model(extra=1))
        for key in ('schema', 'evaluator_sha256', 'commission_multiplier', 'coverage'):
            with self.subTest(key=key):
                value = self.model()
                del value[key]
                self.refused(value)

    def test_evaluator_must_be_a_digest(self):
        for value in ('E' * 64, 'e' * 63, 'e' * 65, 1):
            with self.subTest(value=value):
                self.refused(self.model(evaluator_sha256=value))

    def test_commission_multiplier_is_the_integer_two(self):
        for value in (1, 3, '2', True):
            with self.subTest(value=value):
                self.refused(self.model(commission_multiplier=value))

    def test_coverage_is_exact(self):
        for coverage in ({k: v for k, v in COST.items() if k != 'funding'}, dict(COST, extra='x'),
                         dict(COST, commission='OTHER')):
            with self.subTest(coverage=coverage):
                self.refused(self.model(coverage=coverage))


REGISTRATION = {'schema': 'qf.live.holdout-registration.v1', 'freeze_sha256': 'f' * 64,
                'observed_at': '2026-12-01T10:00:00Z', 'publisher_source_commit': 'c' * 40}


class Builder:
    def __init__(self, result):
        self.result, self.calls = result, []

    def __call__(self, freeze_raw, source, now, *, model_raw, kind):
        self.calls.append((freeze_raw, source, now, model_raw, kind))
        return self.result


class VerifyRegistration(unittest.TestCase):
    def check(self, registration=REGISTRATION, now='2026-12-01T10:00:00Z', result=None, raw=None, **kwargs):
        raw = raw_of(registration) if raw is None else raw
        builder = Builder(raw if result is None else result)
        with mock.patch.object(L, 'holdout_registration', builder):
            got = L.verify_holdout_registration(b'FREEZE', raw, at(now), model_raw=b'MODEL', **kwargs)
        return got, builder

    def refused(self, *args, **kwargs):
        with self.assertRaisesRegex(ContractError, '^live_holdout_registration_binding$'):
            self.check(*args, **kwargs)

    def test_registration_rebuilt_at_its_own_time_is_accepted(self):
        got, builder = self.check(now='2026-12-02T00:00:00Z')
        self.assertEqual(got, at('2026-12-01T10:00:00Z'))
        self.assertEqual(got.utcoffset().total_seconds(), 0)
        self.assertEqual(builder.calls, [(b'FREEZE', 'c' * 40, at('2026-12-01T10:00:00Z'), b'MODEL', L.HOLDOUT)])

    def test_kind_is_passed_on(self):
        _, builder = self.check(kind=L.DEVELOPMENT)
        self.assertEqual(builder.calls[0][4], L.DEVELOPMENT)

    def test_registration_from_the_future_is_refused(self):
        self.refused(now='2026-12-01T09:59:59Z')
        self.refused(now='2026-12-01T09:59:59.999999Z')

    def test_rebuilt_bytes_must_be_identical(self):
        self.refused(result=raw_of(REGISTRATION) + b'\n')
        self.refused(result=json.dumps(REGISTRATION).encode())

    def test_fields_are_exact_and_checked_before_rebuilding(self):
        cases = [dict(REGISTRATION, extra=1)] + [{k: v for k, v in REGISTRATION.items() if k != key}
                                                  for key in REGISTRATION]
        for registration in cases:
            with self.subTest(keys=sorted(registration)):
                builder = Builder(b'')
                with mock.patch.object(L, 'holdout_registration', builder):
                    with self.assertRaisesRegex(ContractError, '^live_holdout_registration_binding$'):
                        L.verify_holdout_registration(b'F', raw_of(registration), at('2027-01-01T00:00:00Z'),
                                                      model_raw=b'M')
                self.assertEqual(builder.calls, [])
        self.refused(None, raw=b'[]')

    def test_observed_time_must_be_utc_z(self):
        with self.assertRaisesRegex(ContractError, '^utc_z_required$'):
            self.check(dict(REGISTRATION, observed_at='2026-12-01T10:00:00+00:00'))


class HistoricalExposure(unittest.TestCase):
    FREEZE_RAW = b'freeze'
    REG_RAW = b'registration'
    REGISTERED = at('2026-12-01T00:00:00Z')
    EVALUATED = at('2026-12-03T00:00:00Z')

    def proof(self, **changes):
        value = {'schema': 'qf.live.holdout-first-exposure.v1', 'freeze_sha256': digest(self.FREEZE_RAW),
                 'registration_sha256': digest(self.REG_RAW), 'history_sha256': 'h' * 64,
                 'first_exposure_at': '2026-12-02T00:00:00Z'}
        value.update(changes)
        return value

    def check(self, proof):
        raw = proof if proof is None or isinstance(proof, bytes) else raw_of(proof)
        return L._historical_exposure(self.FREEZE_RAW, {'history_sha256': 'h' * 64}, self.REG_RAW,
                                      self.REGISTERED, self.EVALUATED, raw)

    def refused(self, reason, proof):
        with self.assertRaisesRegex(ContractError, '^live_holdout_exposure_' + reason + '$'):
            self.check(proof)

    def test_exposure_between_registration_and_evaluation_is_accepted(self):
        self.assertIsNone(self.check(self.proof()))
        self.assertIsNone(self.check(self.proof(first_exposure_at='2026-12-03T00:00:00Z')))
        self.assertIsNone(self.check(self.proof(first_exposure_at='2026-12-01T00:00:00.000001Z')))

    def test_missing_proof_is_named(self):
        self.refused('missing', None)

    def test_proof_binds_freeze_registration_and_history(self):
        cases = [self.proof(schema='qf.live.holdout-first-exposure.v2'),
                 self.proof(freeze_sha256=digest(self.REG_RAW)),
                 self.proof(registration_sha256=digest(self.FREEZE_RAW)),
                 self.proof(history_sha256='g' * 64), self.proof(extra=1)]
        for key in self.proof():
            value = self.proof()
            del value[key]
            cases.append(value)
        for proof in cases:
            with self.subTest(proof=sorted(proof)):
                self.refused('binding', proof)
        self.refused('binding', b'[]')

    def test_exposure_must_follow_registration_and_not_follow_evaluation(self):
        for when in ('2026-12-01T00:00:00Z', '2026-11-30T23:59:59Z', '2026-12-03T00:00:00.000001Z'):
            with self.subTest(when=when):
                self.refused('order', self.proof(first_exposure_at=when))


PASS_OUT = 'No variance on indicator(s) found due to recursive formula.'
PASS_LOOK = 'No lookahead bias on indicators found.'


class RecursiveOutput(unittest.TestCase):
    def result(self, stdout=PASS_OUT + '\n' + PASS_LOOK, stderr='', **changes):
        value = {'exit_code': 0, 'stdout': stdout, 'stderr': stderr}
        value.update(changes)
        return value

    def test_passing_output_is_returned_with_both_streams(self):
        self.assertEqual(L._recursive_output(self.result(stderr='log')), PASS_OUT + '\n' + PASS_LOOK + '\nlog')
        self.assertEqual(L._recursive_output(self.result(stdout=PASS_OUT, stderr=PASS_LOOK)),
                         PASS_OUT + '\n' + PASS_LOOK)

    def test_original_shape_is_exact(self):
        cases = [None, [], self.result(extra=1), {'exit_code': 0, 'stdout': PASS_OUT + PASS_LOOK},
                 self.result(exit_code=1), self.result(exit_code=False), self.result(exit_code='0'),
                 self.result(stdout=(PASS_OUT + PASS_LOOK).encode()), self.result(stderr=None)]
        for value in cases:
            with self.subTest(value=value):
                with self.assertRaisesRegex(ContractError, '^live_holdout_recursive_original$'):
                    L._recursive_output(value)

    def test_both_passing_lines_are_required_and_no_failure_line_is_allowed(self):
        cases = [self.result(stdout=PASS_OUT), self.result(stdout=PASS_LOOK),
                 self.result(stderr='Recursive Analysis'),
                 self.result(stdout=PASS_OUT + '\n' + PASS_LOOK + '\n=> found lookahead in indicator rsi'),
                 self.result(stdout=PASS_OUT[:-1] + '\n' + PASS_LOOK)]
        for value in cases:
            with self.subTest(value=value):
                with self.assertRaisesRegex(ContractError, '^live_holdout_recursive_not_passed$'):
                    L._recursive_output(value)


class PoolJson(unittest.TestCase):
    def test_floats_and_nested_values_are_read(self):
        self.assertEqual(L._pool_original_json('{"a":1.5,"b":[{"c":2}]}'), {'a': 1.5, 'b': [{'c': 2}]})
        exact = L._pool_original_json('{"a":1.10}', parse_float=Decimal)
        self.assertEqual(exact, {'a': Decimal('1.10')})
        self.assertIs(type(exact['a']), Decimal)
        self.assertIs(type(L._pool_original_json('1.0')), float)

    def test_duplicate_keys_are_refused_at_any_depth(self):
        for text in ('{"a":1,"a":1}', '{"x":{"a":1,"a":2}}', '[{"a":1,"a":1}]'):
            with self.subTest(text=text):
                with self.assertRaisesRegex(ContractError, '^live_development_pool_duplicate_key$'):
                    L._pool_original_json(text)

    def test_non_finite_numbers_are_refused(self):
        for text in ('NaN', '{"a":Infinity}', '[-Infinity]'):
            with self.subTest(text=text):
                with self.assertRaisesRegex(ContractError, '^live_development_pool_number$'):
                    L._pool_original_json(text)
        self.assertTrue(math.isinf(L._pool_original_json('1e400')))

    def test_pinned_text_must_match_its_digest(self):
        text = '{"a":1.25}'
        pin = digest(text.encode())
        self.assertEqual(L._pool_pinned_json(text, pin), {'a': 1.25})
        exact = L._pool_pinned_json(text, pin, parse_float=Decimal)
        self.assertEqual(exact, {'a': Decimal('1.25')})
        self.assertIs(type(exact['a']), Decimal)
        for value, expected in ((text + ' ', pin), (text, pin.upper()), (text.encode(), pin), (None, pin)):
            with self.subTest(value=value, expected=expected[:4]):
                with self.assertRaisesRegex(ContractError, '^live_development_pool_original_sha256$'):
                    L._pool_pinned_json(value, expected)

    def test_unicode_text_is_hashed_as_utf8(self):
        text = '{"name":"é"}'
        self.assertEqual(L._pool_pinned_json(text, digest(text.encode('utf-8'))), {'name': 'é'})

    def test_pinned_text_is_still_checked_for_duplicates(self):
        text = '{"a":1,"a":2}'
        with self.assertRaisesRegex(ContractError, '^live_development_pool_duplicate_key$'):
            L._pool_pinned_json(text, digest(text.encode()))


if __name__ == '__main__':
    unittest.main()
