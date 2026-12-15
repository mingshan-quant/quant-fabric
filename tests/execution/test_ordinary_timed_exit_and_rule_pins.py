"""account_native_ordinary: timed-exit geometry, unavailable history, market pin, prior decision receipt."""
import json
import unittest
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import executor.account_native_ordinary as O

UTC = timezone.utc
NOW = datetime(2026, 12, 15, 2, 0, tzinfo=UTC)
PAIR = 'BTC/USDT:USDT'
BOUNDARY = '2026-12-15T00:00:00+00:00'


def authority(**over):
    doc = {'pair': PAIR, 'trade_id': 7, 'holding': '3', 'target_quantity': '1',
           'boundary': BOUNDARY, 'due_at': '2026-12-15T01:00:00+00:00', 'quantity': '2'}
    doc.update(over)
    return doc


def matches(doc, *, pin=None, pair=PAIR, trade_id=7, position='3', target='1',
            boundary=BOUNDARY, now=NOW):
    return O._timed_exit_matches(doc, O.h(doc) if pin is None else pin, pair, trade_id,
                                 position, target, boundary, now)


class TimedExitMatches(unittest.TestCase):
    def test_exact_reduction_matches(self):
        self.assertIs(matches(authority()), True)

    def test_authority_must_be_a_plain_dict(self):
        doc = authority()
        self.assertIs(matches(OrderedDict(doc), pin=O.h(doc)), False)
        self.assertIs(O._timed_exit_matches(None, O.h(None), PAIR, 7, '3', '1', BOUNDARY, NOW), False)
        self.assertIs(O._timed_exit_matches([doc], O.h([doc]), PAIR, 7, '3', '1', BOUNDARY, NOW), False)

    def test_pin_must_match_the_protected_observation(self):
        doc = authority()
        self.assertIs(matches(doc, pin=O.h(authority(quantity='2.0'))), False)
        self.assertIs(matches(doc, pin=O.h(doc).upper()), False)

    def test_pair_must_match(self):
        self.assertIs(matches(authority(), pair='ETH/USDT:USDT'), False)

    def test_trade_id_must_be_the_same_plain_int(self):
        self.assertIs(matches(authority(), trade_id=8), False)
        self.assertIs(matches(authority(), trade_id='7'), False)
        self.assertIs(matches(authority(trade_id=1), trade_id=True), False)
        self.assertIs(matches(authority(trade_id=1), trade_id=1), True)

    def test_holding_compares_as_decimal(self):
        self.assertIs(matches(authority(), position='3.000'), True)
        self.assertIs(matches(authority(), position='3.1'), False)
        self.assertIs(matches(authority(holding='3.1'), position='3'), False)

    def test_target_compares_as_decimal(self):
        self.assertIs(matches(authority(), target='1.0'), True)
        self.assertIs(matches(authority(), target='0.5'), False)
        self.assertIs(matches(authority(target_quantity='0.5', quantity='2.5'), target='1'), False)
        self.assertIs(matches(authority(target_quantity='0.5', quantity='2'), target='1'), False)

    def test_boundary_must_match(self):
        self.assertIs(matches(authority(), boundary='2026-12-15T01:00:00+00:00'), False)

    def test_due_time_is_inclusive_and_timezone_aware(self):
        self.assertIs(matches(authority(due_at=NOW.isoformat())), True)
        self.assertIs(matches(authority(due_at='2026-12-15T11:00:00+09:00')), True)
        later = (NOW + timedelta(microseconds=1)).isoformat()
        self.assertIs(matches(authority(due_at=later)), False)
        self.assertIs(matches(authority(due_at='2026-12-15T11:00:01+09:00')), False)

    def test_target_may_be_zero_but_not_negative_or_the_whole_holding(self):
        self.assertIs(matches(authority(target_quantity='0', quantity='3'), target='0'), True)
        self.assertIs(matches(authority(target_quantity='3', quantity='0'), target='3'), False)
        self.assertIs(matches(authority(target_quantity='4', quantity='-1'), target='4'), False)
        self.assertIs(matches(authority(target_quantity='-1', quantity='4'), target='-1'), False)

    def test_quantity_must_equal_the_reduction(self):
        self.assertIs(matches(authority(quantity='2.0')), True)
        self.assertIs(matches(authority(quantity='1.9')), False)
        self.assertIs(matches(authority(quantity='3')), False)


def source(package='a' * 64, pairs=('BTC/USDT:USDT', 'ETH/USDT:USDT')):
    return {'package_sha256': package, 'strategy_sha256': 'b' * 64, 'params_sha256': 'c' * 64,
            'config_fragment_sha256': 'd' * 64, 'pairs': list(pairs)}


class HistoryUnavailable(unittest.TestCase):
    def test_result_names_the_source_and_holds_every_pair_still(self):
        error = SimpleNamespace(evidence={'rows': 3, 'startup_candle_count': 10, 'market_sha256': 'e' * 64})
        got = O.LiveRuleEvaluator._history_unavailable(source(), error, set())
        # Fixed independently of the error object, so a change to the evidence in place cannot pass.
        self.assertEqual(error.evidence, {'rows': 3, 'startup_candle_count': 10, 'market_sha256': 'e' * 64})
        self.assertEqual(got, {
            'package_sha256': 'a' * 64, 'source_sha256': 'b' * 64, 'params_sha256': 'c' * 64,
            'config_sha256': 'd' * 64, 'closed_flow_sha256': None,
            'data_unavailable': 'CANDLE_HISTORY_UNAVAILABLE',
            'unavailable_evidence': {'rows': 3, 'startup_candle_count': 10, 'market_sha256': 'e' * 64},
            'signals': {'BTC/USDT:USDT': {'entry': None, 'exit_long': False, 'exit_short': False},
                        'ETH/USDT:USDT': {'entry': None, 'exit_long': False, 'exit_short': False}}})
        self.assertNotIn('exit_only', got)
        self.assertIs(got['unavailable_evidence'], error.evidence)

    def test_exit_only_is_marked_only_for_its_own_package(self):
        error = SimpleNamespace(evidence={})
        got = O.LiveRuleEvaluator._history_unavailable(source(), error, {'a' * 64})
        self.assertIs(got['exit_only'], True)
        other = O.LiveRuleEvaluator._history_unavailable(source(), error, {'f' * 64})
        self.assertNotIn('exit_only', other)

    def test_each_pair_gets_its_own_signal_and_empty_scope_has_none(self):
        got = O.LiveRuleEvaluator._history_unavailable(source(), SimpleNamespace(evidence={}), ())
        got['signals']['BTC/USDT:USDT']['entry'] = 'long'
        self.assertIsNone(got['signals']['ETH/USDT:USDT']['entry'])
        empty = O.LiveRuleEvaluator._history_unavailable(source(pairs=()), SimpleNamespace(evidence={}), ())
        self.assertEqual(empty['signals'], {})


def market(sha):
    return SimpleNamespace(sha256=sha)


class MarketPin(unittest.TestCase):
    pin = staticmethod(O.LiveRuleEvaluator._market_pin)

    def test_no_market_gives_no_pin(self):
        self.assertIsNone(self.pin(None, {'a': market('1')}, [source('a')], {'a'}, True))

    def test_only_a_missing_market_gives_no_pin(self):
        class Falsy(SimpleNamespace):
            def __bool__(self):
                return False
        m = Falsy(sha256='1' * 64)
        self.assertEqual(self.pin(m, {'a': m}, [source('a')], set(), False), '1' * 64)

    def test_one_shared_market_pins_its_own_digest(self):
        m = market('1' * 64)
        self.assertEqual(self.pin(m, {'a': m, 'b': m}, [source('a'), source('b')], set(), False), '1' * 64)
        self.assertEqual(self.pin(m, {}, [], set(), False), '1' * 64)

    def test_an_equal_but_separate_rule_market_is_pinned_per_rule(self):
        m, twin = market('1' * 64), market('1' * 64)
        got = self.pin(m, {'a': m, 'b': twin}, [source('a'), source('b', pairs=())], set(), False)
        self.assertEqual(got, O.h({'schema_version': 2, 'common': '1' * 64,
                                   'rules': {'a': '1' * 64, 'b': '1' * 64}}))

    def test_separate_rule_markets_pin_their_own_digests_beside_the_common_one(self):
        m = market('1' * 64)
        got = self.pin(m, {'a': m, 'b': market('2' * 64)}, [source('a'), source('b')], set(), False)
        self.assertEqual(got, O.h({'schema_version': 2, 'common': '1' * 64,
                                   'rules': {'a': '1' * 64, 'b': '2' * 64}}))
        self.assertNotEqual(got, O.h({'schema_version': 2, 'common': '1' * 64,
                                      'rules': {'a': '1' * 64, 'b': '1' * 64}}))

    def test_unavailable_history_scopes_the_pin(self):
        m, other = market('1' * 64), market('2' * 64)
        got = self.pin(m, {'b': other, 'c': m}, [source('a'), source('b', pairs=()), source('c')], {'a'}, False)
        self.assertEqual(got, O.h({'schema_version': 2, 'common': None, 'rules': {
            'a': 'CANDLE_HISTORY_UNAVAILABLE', 'b': 'EMPTY_SCOPE', 'c': '1' * 64}}))

    def test_extended_scope_alone_also_scopes_the_pin(self):
        m = market('1' * 64)
        got = self.pin(m, {'a': m, 'b': m}, [source('a'), source('b', pairs=())], set(), True)
        self.assertEqual(got, O.h({'schema_version': 2, 'common': None,
                                   'rules': {'a': '1' * 64, 'b': 'EMPTY_SCOPE'}}))

    def test_unavailable_wins_over_empty_scope(self):
        m = market('1' * 64)
        got = self.pin(m, {}, [source('a', pairs=())], {'a'}, False)
        self.assertEqual(got, O.h({'schema_version': 2, 'common': None,
                                   'rules': {'a': 'CANDLE_HISTORY_UNAVAILABLE'}}))


def receipt(**fields):
    body = dict(fields)
    body['decision_sha256'] = O.h({k: v for k, v in body.items() if k != 'decision_sha256'})
    return body


class PriorDecision(unittest.TestCase):
    def run_with(self, result):
        calls = []

        def read(path, owner, limit):
            calls.append((path, owner, limit))
            if isinstance(result, BaseException):
                raise result
            return result
        evaluator = SimpleNamespace(receipt_limit=12345)
        with patch.object(O, 'read_fixed_bytes', read), \
                patch('executor.account_native_ordinary.os.geteuid', return_value=4242):
            try:
                return O.LiveRuleEvaluator._prior_decision(evaluator, '/x/decision.json'), calls
            finally:
                self.calls = calls

    def blocked(self, raw):
        with self.assertRaises(O.Blocked) as raised:
            self.run_with(raw)
        self.assertEqual(str(raised.exception), 'live_rule_decision_receipt_changed')
        return raised.exception

    def test_missing_receipt_is_none(self):
        got, calls = self.run_with(FileNotFoundError())
        self.assertIsNone(got)
        self.assertEqual(calls, [('/x/decision.json', 4242, 12345)])

    def test_exact_receipt_is_returned(self):
        saved = receipt(run_id='r1', boundary=BOUNDARY, signals={'a': 1})
        got, calls = self.run_with(O.encoded(saved).encode())
        self.assertEqual(got, saved)
        self.assertEqual(calls, [('/x/decision.json', 4242, 12345)])

    def test_noncanonical_bytes_are_refused(self):
        saved = receipt(run_id='r1')
        self.blocked(json.dumps(saved).encode())
        self.blocked((O.encoded(saved) + '\n').encode())

    def test_wrong_digest_is_refused(self):
        saved = receipt(run_id='r1')
        saved['run_id'] = 'r2'
        self.blocked(O.encoded(saved).encode())

    def test_malformed_receipts_are_refused_with_cause(self):
        self.assertIsInstance(self.blocked(b'{').__cause__, ValueError)
        self.assertIsInstance(self.blocked(b'{"run_id":"r1"}').__cause__, KeyError)
        self.assertIsInstance(self.blocked(b'[1]').__cause__, AttributeError)
        self.assertIsInstance(self.blocked(b'"x"').__cause__, AttributeError)
        self.assertIsInstance(self.blocked(b'NaN').__cause__, ValueError)

    def test_only_decoding_and_shape_errors_become_a_changed_receipt(self):
        deep = b'[' * 200000 + b']' * 200000
        with self.assertRaises(RecursionError):
            self.run_with(deep)

    def test_other_read_failures_pass_through(self):
        with self.assertRaises(O.Blocked) as raised:
            self.run_with(O.Blocked('account_protected_file'))
        self.assertEqual(str(raised.exception), 'account_protected_file')
        with self.assertRaises(PermissionError):
            self.run_with(PermissionError())


if __name__ == '__main__':
    unittest.main()
