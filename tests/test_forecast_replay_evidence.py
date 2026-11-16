"""Synthetic replay-input provenance; no venue, signing, publication or S32 MATCH."""
from copy import deepcopy
from datetime import timedelta
import hashlib
import importlib.util
import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pandas as pd
from producer import freqai_frozen_strategy as G, freqai_research as F
from executor import freqtrade_supervisor as S
from tests import test_freqai_frozen_strategy as frozen
from tests import test_r40_ordinary_account_bridge as ordinary


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def rendered():
    fixture = frozen.FrozenStrategy(); fixture.setUp()
    end = (frozen.NOW + timedelta(hours=1)).isoformat()
    validity = {p: end for p in frozen.FROZEN_EXPORTS}
    scope = frozen.load_logic(G.render(frozen.FROZEN_EXPORTS, frozen.commission(), valid_until=validity))
    strategy = scope['QFThinNRFrozenRidge'].__new__(scope['QFThinNRFrozenRidge'])
    strategy.dp = SimpleNamespace(funding_rate=Mock(return_value={
        'fundingTimestamp': int((frozen.NOW + timedelta(hours=2)).timestamp() * 1000)}))
    return fixture, strategy, validity


def signal_frame(strategy, bars, pair):
    return strategy.populate_entry_trend(strategy.populate_indicators(bars.copy(), {'pair': pair}), {'pair': pair})


class RenderedEvidence(unittest.TestCase):
    def test_actual_callback_retains_seven_features_model_pair_and_point_in_time_cost(self):
        fixture, strategy, validity = rendered()
        for pair, model in frozen.FROZEN_EXPORTS.items():
            with self.subTest(pair=pair):
                out = signal_frame(strategy, fixture.bars, pair); row = out.iloc[-1]
                self.assertEqual(int(out.enter_long.sum() + out.enter_short.sum()), 1)
                raw = row['qf_frozen_signal_context']; context = json.loads(raw)
                self.assertEqual(raw, json.dumps(context, separators=(',', ':'), ensure_ascii=False, allow_nan=False))
                self.assertEqual(context.get('schema_version', context.get('schema')), 1)
                self.assertEqual((context['pair'], context['model_version']), (pair, model['model_version']))
                self.assertEqual(context['feature_columns'], list(F.AFFINE_FEATURES))
                np.testing.assert_array_equal(context['feature_values'], row[list(F.AFFINE_FEATURES)].to_numpy(dtype=float))
                self.assertEqual(context['prediction_column'], '&-return_60m')
                self.assertEqual(float(context['prediction']), float(row['&-return_60m']))
                self.assertEqual(context['do_predict'], 1)
                self.assertEqual(pd.Timestamp(context['candle_open_at']), row['date'])
                closed = row['date'] + pd.Timedelta(minutes=1)
                self.assertEqual(pd.Timestamp(context['candle_closed_at']), closed)
                costs = strategy._signal_costs(pair, closed)
                self.assertEqual(context['commission_funding_observation'], costs)
                self.assertEqual(context['decision_observed_at'], costs['funding_observed_at'])
                self.assertEqual(context['entry_side'], 'long' if row.enter_long else 'short')
                self.assertEqual(context['model_valid_until'], validity[pair])
                self.assertTrue(out['qf_frozen_signal_context'].iloc[:-1].eq('').all())

    def test_no_signal_warmup_and_unsupported_pair_keep_empty_evidence(self):
        for case in ('warmup', 'zero_prediction', 'no_funding', 'unsupported'):
            with self.subTest(case=case):
                fixture, strategy, _ = rendered(); pair = fixture.pair
                if case == 'unsupported': pair = 'UNSUPPORTED/USDT:USDT'
                bars = fixture.bars.head(10) if case == 'warmup' else fixture.bars
                frame = strategy.populate_indicators(bars.copy(), {'pair': pair})
                if case == 'zero_prediction': frame.loc[frame.index[-1], '&-return_60m'] = 0.
                if case == 'no_funding': strategy.dp.funding_rate.return_value = None
                out = strategy.populate_entry_trend(frame, {'pair': pair})
                self.assertEqual(int(out.enter_long.sum() + out.enter_short.sum()), 0)
                self.assertTrue(out['qf_frozen_signal_context'].eq('').all())


class PlannerEvidence(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec('freqtrade') and importlib.util.find_spec('ccxt'), 'official SDK fixture required')
    def test_rendered_context_is_recorded_without_resizing_forecast_or_legacy_allocation(self):
        from tests import test_dynamic_position_policy as allocation
        fixture, strategy, _ = rendered(); pair = fixture.pair
        frame = signal_frame(strategy, fixture.bars, pair)
        bot, binding, control, _ = allocation.ForecastPlanContract().fixture()
        bot.exchange.markets[pair] = bot.exchange.markets.pop(allocation.PAIR)
        binding['pairs'] = [pair]; bot.strategy = strategy
        bot.dataprovider.get_analyzed_dataframe = Mock(return_value=(frame.drop(columns=['qf_frozen_signal_context']), None))
        before_order, before = allocation.P.native_plan(bot, binding, control, pair, '100', 'long', 'market')
        self.assertEqual(before['signal_inputs'][pair]['signal_context_status'], 'UNKNOWN')
        bot.dataprovider.get_analyzed_dataframe.return_value = (frame, None)
        after_order, after = allocation.P.native_plan(bot, binding, control, pair, '100', 'long', 'market')
        evidence = after['signal_inputs'][pair]; raw = frame.iloc[-1]['qf_frozen_signal_context']
        self.assertEqual((evidence['signal_context_json'], evidence['signal_context_sha256']), (raw, sha(raw)))
        self.assertEqual(before_order, after_order)
        for plan in (before, after):
            for entry in plan['signal_inputs'].values():
                for key in ('signal_context_json', 'signal_context_sha256', 'signal_context_status'): entry.pop(key, None)
        self.assertEqual(before, after); bot.exchange.create_order.assert_not_called()
        bot, binding, control = allocation.native_fixture()
        original = allocation.plan(bot, binding, control)
        bot.dataprovider.get_analyzed_dataframe.return_value[0]['qf_frozen_signal_context'] = raw
        self.assertEqual(allocation.plan(bot, binding, control), original)
        bot.exchange.create_order.assert_not_called()


class SnapshotEvidence(unittest.TestCase):
    def setUp(self):
        generated, strategy, _ = rendered()
        self.generated_pair = generated.pair
        self.generated_frame = signal_frame(strategy, generated.bars, generated.pair)
        self.fixture = ordinary.OrdinaryBridge(); self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown); self.fixture.filled()

    def snapshot(self):
        return S.collect_native(self.fixture.state, self.fixture.record)

    def test_exact_run_pair_order_retains_original_body_and_generated_context(self):
        pair = self.generated_pair; old = self.snapshot()
        self.assertIn('entry_request_originals', old)
        raw_context = self.generated_frame.iloc[-1]['qf_frozen_signal_context']
        with sqlite3.connect(self.fixture.guard.db) as c:
            client, original, phase, oid = c.execute('SELECT client_id,body,phase,order_id FROM account_native_requests').fetchone()
            body = json.loads(original)
            body['position_plan'] = {'signal_inputs': {pair: {'signal_context_json': raw_context, 'signal_context_sha256': sha(raw_context)}}}
            raw = json.dumps(body, indent=1)  # Preserve original TEXT, not a reserialized projection.
            c.execute('UPDATE account_native_requests SET body=? WHERE client_id=?', (raw, client))
        before = self.fixture.guard.db.read_bytes(); actual = self.snapshot()
        self.assertEqual(actual['entry_request_evidence_status'], 'AVAILABLE')
        originals = actual['entry_request_originals']; self.assertEqual(len(originals), 1)
        self.assertEqual({k: originals[0][k] for k in ('pair','order_id','client_id','body','body_sha256')},
                         dict(pair=pair, order_id=oid, client_id=client, body=raw, body_sha256=sha(raw)))
        recovered = json.loads(originals[0]['body'])['position_plan']['signal_inputs'][pair]['signal_context_json']
        self.assertEqual(json.loads(recovered)['pair'], pair); self.assertEqual(recovered, raw_context)
        self.assertEqual(self.fixture.guard.db.read_bytes(), before)
        for key in ('trades','orders','snapshot_sha256'): self.assertEqual(actual[key], old[key])
        for field, value in (('run_id', 'dry-'+'b'*32), ('pair', 'SOL/USDT:USDT'), ('package_sha256', 'c'*64)):
            with self.subTest(wrong_binding=field):
                other = dict(body); other[field] = value
                with sqlite3.connect(self.fixture.guard.db) as c:
                    c.execute('UPDATE account_native_requests SET body=? WHERE client_id=?', (json.dumps(other), client))
                mismatched = self.snapshot()
                self.assertEqual(mismatched['entry_request_originals'], [])
                self.assertEqual(mismatched['entry_request_evidence_status'], 'AVAILABLE')
                for key in ('trades','orders','snapshot_sha256'): self.assertEqual(mismatched[key], old[key])
        with sqlite3.connect(self.fixture.guard.db) as c:
            c.execute('UPDATE account_native_requests SET body=? WHERE client_id=?', (raw, client))

    def test_old_request_table_absence_is_unknown_without_blocking_original_reconciliation(self):
        old = self.snapshot()
        with sqlite3.connect(self.fixture.guard.db) as c: c.execute('DROP TABLE account_native_requests')
        actual = self.snapshot()
        self.assertEqual(actual['entry_request_evidence_status'], 'UNKNOWN')
        self.assertTrue(actual['entry_request_evidence_reason'])
        self.assertEqual(actual['entry_request_originals'], [])
        for key in ('trades','orders','events','snapshot_sha256','filled_positions'): self.assertEqual(actual[key], old[key])
        view = lambda snapshot: S.risk_control(snapshot, self.fixture.quotes([ordinary.PAIR]), self.fixture.record,
                                               self.fixture.last, now=self.fixture.now)
        self.assertEqual(view(actual), view(old))


if __name__ == '__main__': unittest.main()
