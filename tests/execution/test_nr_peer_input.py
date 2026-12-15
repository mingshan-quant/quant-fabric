"""position_policy._nr_peer_input: reuse of a frozen same-candle analysis, one field at a time.

The only other tests reaching this function need the fixed Mini engine and are
skipped elsewhere. Pure values here; the commission-quote check is replaced by a
recorder. No engine, exchange, account or order.
"""
import hashlib, json, sys, unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
from executor import position_policy as P, current_commission as CC

PAIR = 'ETH/USDT:USDT'
OPENED = datetime(2026, 12, 15, 3, 59, tzinfo=timezone.utc)
CLOSED = OPENED + timedelta(minutes=1)
DECIDED = CLOSED + timedelta(seconds=2)
FEATURES = ['f_a', 'f_b']


def dumps(v):
    return json.dumps(v, sort_keys=True, separators=(',', ':'), allow_nan=False)


class PeerInput(unittest.TestCase):
    def setUp(self):
        self.costs = {'complete': True, 'long': {'spread': 0.1}, 'short': {'spread': 0.2}, 'horizon_minutes': 60}
        self.strategy = SimpleNamespace(
            model_exports={PAIR: {'features': FEATURES, 'model_version': 'm1'}},
            commission_observations={PAIR: {'60': deepcopy(self.costs)}},
            model_valid_until={PAIR: '2026-12-16T00:00:00Z'})
        self.quote = {'observed_at': '2026-12-15T04:00:01Z', 'valid_until': '2026-12-15T04:05:00Z',
                      'source_sha256': 'q' * 64, 'fee_rate': '0.0004'}
        self.funding = DECIDED + timedelta(hours=2)
        self.row = {'qf_frozen_model_version': 'm1', 'enter_long': 1, 'enter_short': 0, 'do_predict': 1,
                    'f_a': 1.5, 'f_b': -2, '&-return_60m': 0.003}
        self.binding = {'binding': 1}

    def context(self, **change):
        costs = deepcopy(self.costs)
        costs.update(observed_at=self.quote['observed_at'], valid_until=self.quote['valid_until'],
                     source_ref='CURRENT_ACCOUNT_COMMISSION#' + self.quote['source_sha256'],
                     funding_observed_at=DECIDED.isoformat(),
                     funding_timestamp=self.funding.isoformat(),
                     funding_source_ref='Freqtrade.DataProvider.funding_rate:%s:fundingTimestamp' % PAIR)
        for side in ('long', 'short'):
            costs[side].update(entry_fee_rate=0.0004, exit_fee_rate=0.0004, funding_cost_rate=0.0)
        side = {(0, 0): None, (1, 0): 'long', (0, 1): 'short'}[(int(self.row['enter_long']), int(self.row['enter_short']))]
        value = dict(schema_version=1, pair=PAIR, model_version='m1', feature_columns=FEATURES,
                     feature_values=[float(self.row[f]) for f in FEATURES], prediction_column='&-return_60m',
                     prediction=float(self.row['&-return_60m']), do_predict=1, candle_open_at=OPENED.isoformat(),
                     candle_closed_at=CLOSED.isoformat(), decision_observed_at=DECIDED.isoformat(),
                     entry_side=side, commission_funding_observation=costs,
                     model_valid_until=self.strategy.model_valid_until[PAIR])
        value.update(change)
        return value

    def call(self, raw=None, quote_raw=None, **row):
        r = dict(self.row, **row)
        if raw is None:
            ctx = self.context()
            ctx['decision_observed_at'] = DECIDED.isoformat()
            raw = dumps(ctx)
        r['qf_frozen_signal_context'] = raw
        r['qf_commission_quote_json'] = dumps(self.quote) if quote_raw is None else quote_raw
        self.checks = []
        def check(binding, quote, pair, slot, *, now):
            self.checks.append((binding, quote, pair, slot, now))
        with patch.object(CC, 'check_quote', side_effect=check):
            return P._nr_peer_input(r, self.strategy, self.binding, PAIR, OPENED)

    def raw_for(self, **row):
        saved = dict(self.row); self.row.update(row)
        ctx = self.context(); raw = dumps(ctx); self.row = saved
        return raw

    def test_exact_frozen_analysis_is_reused(self):
        raw = self.raw_for()
        out = self.call(raw)
        self.assertEqual(out, {'pair': PAIR, 'flags': [1, 0], 'analysis_json': raw,
                               'analysis_sha256': hashlib.sha256(raw.encode()).hexdigest(),
                               'quote_body': {'commission_quote': self.quote, 'fee_rate': '0.0004',
                                              'signal_at': '2026-12-15T04:00:00Z'}})
        self.assertEqual(self.checks, [(self.binding, self.quote, PAIR, '2026-12-15T04:00:00Z', DECIDED)])
        self.assertEqual(self.strategy.commission_observations[PAIR]['60'], self.costs)

    def test_each_allowed_flag_pair_and_side(self):
        for long_, short in ((0, 0), (1, 0), (0, 1), (1.0, 0.0)):
            with self.subTest(flags=(long_, short)):
                raw = self.raw_for(enter_long=long_, enter_short=short)
                out = self.call(raw, enter_long=long_, enter_short=short)
                self.assertEqual(out['flags'], [int(long_), int(short)])
                self.assertIs(type(out['flags'][0]), int)
        for long_, short in ((1, 1), (2, 0), (0, -1)):
            with self.subTest(flags=(long_, short)):
                self.assertIsNone(self.call(self.raw_for(), enter_long=long_, enter_short=short))

    def test_prediction_must_be_usable(self):
        self.assertIsNone(self.call(self.raw_for(), do_predict=0))

    def test_model_version_must_match_planner_export(self):
        self.assertIsNone(self.call(self.raw_for(), qf_frozen_model_version='m0'))

    def test_context_and_quote_sizes(self):
        for raw in (None, 7, ''):
            with self.subTest(raw=raw):
                r = dict(self.row, qf_frozen_signal_context=raw, qf_commission_quote_json=dumps(self.quote))
                self.assertIsNone(P._nr_peer_input(r, self.strategy, self.binding, PAIR, OPENED))
        for quote_raw in (7, ''):
            with self.subTest(quote_raw=quote_raw):
                self.assertIsNone(self.call(self.raw_for(), quote_raw=quote_raw))
        base = self.raw_for()
        pad = 4096 - len(base.encode())
        self.strategy.model_valid_until[PAIR] += 'x' * pad
        raw = self.raw_for(); self.assertEqual(len(raw.encode()), 4096)
        self.assertIsNotNone(self.call(raw))
        self.strategy.model_valid_until[PAIR] += 'x'
        self.assertIsNone(self.call(self.raw_for()))
        q = dumps(self.quote)
        self.assertIsNotNone(self.call(raw=self.raw_for_short(), quote_raw=q + ' ' * (1024 - len(q))))
        self.assertIsNone(self.call(raw=self.raw_for_short(), quote_raw=q + ' ' * (1025 - len(q))))

    def raw_for_short(self):
        self.strategy.model_valid_until[PAIR] = '2026-12-16T00:00:00Z'
        return self.raw_for()

    def test_funding_must_be_more_than_an_hour_after_decision(self):
        self.funding = DECIDED + timedelta(minutes=60)
        self.assertIsNone(self.call(self.raw_for()))
        self.funding = DECIDED + timedelta(minutes=60, seconds=1)
        self.assertIsNotNone(self.call(self.raw_for()))

    def test_cost_observation_must_be_complete(self):
        self.costs['complete'] = False
        self.strategy.commission_observations[PAIR]['60']['complete'] = False
        self.assertIsNone(self.call(self.raw_for()))

    def test_any_difference_from_the_rebuilt_analysis_refused(self):
        good = json.loads(self.raw_for())
        changes = [{'prediction': 0.004}, {'feature_values': [1.5, -2.5]}, {'entry_side': 'short'},
                   {'candle_open_at': CLOSED.isoformat()}, {'model_valid_until': 'other'}, {'schema_version': 2}]
        for change in changes:
            with self.subTest(change=change):
                self.assertIsNone(self.call(dumps(dict(good, **change))))
        costs = deepcopy(good['commission_funding_observation']); costs['long']['entry_fee_rate'] = 0.0005
        self.assertIsNone(self.call(dumps(dict(good, commission_funding_observation=costs))))
        self.assertIsNone(self.call(json.dumps(good, sort_keys=True)))


if __name__ == '__main__':
    unittest.main()
