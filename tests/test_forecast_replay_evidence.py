"""Synthetic replay-input provenance; no venue, signing, publication or S32 MATCH."""
from copy import deepcopy
from datetime import timedelta
import hashlib
import importlib.util
import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
from producer import freqai_frozen_strategy as G, freqai_research as F
from executor import freqtrade_supervisor as S
from executor.feedback_v1 import retain_entry_request_originals
from tests import test_freqai_frozen_strategy as frozen
from tests import test_r40_ordinary_account_bridge as ordinary


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def rendered():
    fixture = frozen.FrozenStrategy(); fixture.setUp()
    end = (frozen.NOW + timedelta(hours=1)).isoformat()
    validity = {p: end for p in frozen.FROZEN_EXPORTS}
    commission = frozen.commission()
    for value in commission.values(): value['60']['source_ref'] += '-测试'
    scope = frozen.load_logic(G.render(frozen.FROZEN_EXPORTS, commission, valid_until=validity))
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
                self.assertEqual(raw, json.dumps(context, separators=(',', ':'), sort_keys=True, ensure_ascii=True, allow_nan=False))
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
                self.assertIn('\\u6d4b', raw)
                self.assertEqual(context['decision_observed_at'], costs['funding_observed_at'])
                self.assertEqual(context['entry_side'], 'long' if row.enter_long else 'short')
                self.assertEqual(context['model_valid_until'], validity[pair])
                self.assertTrue(out['qf_frozen_signal_context'].iloc[:-1].eq('').all())

    def test_evaluated_zero_preserves_evidence_without_emitting_a_signal(self):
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
                evidence = out['qf_frozen_signal_context']
                if case == 'zero_prediction':
                    context = json.loads(evidence.iloc[-1])
                    self.assertEqual((context['pair'], context['prediction'], context['do_predict'], context['entry_side']),
                                     (pair, 0., 1, None))
                    closed = out.iloc[-1]['date'] + pd.Timedelta(minutes=1)
                    self.assertEqual(context['commission_funding_observation'], strategy._signal_costs(pair, closed))
                    self.assertTrue(evidence.iloc[:-1].eq('').all())
                else:
                    self.assertTrue(evidence.eq('').all())

    def test_optional_serialization_exception_preserves_entry_and_exit(self):
        fixture, strategy, _ = rendered(); pair = fixture.pair
        frame = strategy.populate_indicators(fixture.bars.copy(), {'pair': pair})
        before = strategy.populate_entry_trend(frame.copy(), {'pair': pair})
        with patch.object(json, 'dumps', side_effect=RuntimeError('optional serializer')):
            after = strategy.populate_entry_trend(frame.copy(), {'pair': pair})
        pd.testing.assert_frame_equal(before[['enter_long','enter_short','enter_tag']], after[['enter_long','enter_short','enter_tag']])
        trade = SimpleNamespace(open_date_utc=frozen.NOW-timedelta(minutes=61), enter_tag='freqai_frozen_60m')
        self.assertEqual(strategy.custom_exit(pair, trade, frozen.NOW, 100, 0), 'freqai_horizon_due')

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
        for count in (7, 12):
            binding['pairs'] = [pair] + [f'COIN{i}/USDT:USDT' for i in range(count-1)]
            bot.exchange.markets.update({p: deepcopy(bot.exchange.markets[pair]) for p in binding['pairs']})
            _, joint = allocation.P.native_plan(bot, binding, control, pair, '100', 'long', 'market')
            self.assertEqual(len(joint['signal_inputs']), count)
            for name, item in joint['signal_inputs'].items():
                self.assertEqual(item['signal_context_sha256'], sha(raw))
                self.assertEqual('signal_context_json' in item, name == pair)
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
        return retain_entry_request_originals(self.fixture.state,self.fixture.record,
                                              S.collect_native(self.fixture.state,self.fixture.record))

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
        for field, value in (('run_id', 'dry-'+'b'*32), ('pair', 'SOL/USDT:USDT'), ('package_sha256', 'c'*64), ('signal_at', (self.fixture.now+timedelta(seconds=1)).isoformat()), ('duplicate', None)):
            with self.subTest(wrong_binding=field):
                other = dict(body); other[field] = value
                bad = json.dumps(other) if field != 'duplicate' else '{"run_id":'+json.dumps(body['run_id'])+','+json.dumps(dict(body, run_id='dry-'+'b'*32))[1:]
                with sqlite3.connect(self.fixture.guard.db) as c:
                    c.execute('UPDATE account_native_requests SET body=? WHERE client_id=?', (bad, client))
                mismatched = self.snapshot()
                self.assertEqual(mismatched['entry_request_originals'], [])
                self.assertEqual(mismatched['entry_request_evidence_status'], 'UNKNOWN')
                for key in ('trades','orders','snapshot_sha256'): self.assertEqual(mismatched[key], old[key])
        with sqlite3.connect(self.fixture.guard.db) as c:
            c.execute('UPDATE account_native_requests SET body=? WHERE client_id=?', (raw, client))

    def test_same_class_successor_cannot_claim_old_writer_or_unknown_request(self):
        record=self.fixture.record
        old=self.snapshot()
        self.assertEqual(old['entry_request_evidence_status'],'AVAILABLE')
        other=dict(record,package_sha256='f'*64,run_id='dry-'+'f'*32)
        with self.assertRaisesRegex(ValueError,'native_state_writer_binding'):
            S.collect_native(self.fixture.state,other)
        with sqlite3.connect(self.fixture.guard.db) as c:
            client,body=c.execute('SELECT client_id,body FROM account_native_requests').fetchone()
            c.execute("UPDATE account_native_requests SET phase='UNKNOWN' WHERE client_id=?",(client,))
        pending=self.snapshot()
        self.assertEqual(pending['entry_request_evidence_reason'],'entry_request_return_unconfirmed')
        self.assertEqual(pending['entry_request_originals'],[])
        self.assertEqual(pending['snapshot_sha256'],old['snapshot_sha256'])
        with sqlite3.connect(self.fixture.guard.db) as c:
            request=json.loads(body)
            request['execution_version']='c'*40
            c.execute("UPDATE account_native_requests SET phase='ORDER_RETURNED',body=? WHERE client_id=?",
                      (json.dumps(request),client))
        inconsistent=self.snapshot()
        self.assertEqual(inconsistent['entry_request_evidence_reason'],'entry_request_original_binding')
        self.assertEqual(inconsistent['entry_request_evidence_status'],'UNKNOWN')
        self.assertEqual(inconsistent['events'],old['events'])

    def test_old_request_table_absence_is_unknown_without_blocking_original_reconciliation(self):
        with sqlite3.connect(self.fixture.db) as c:
            c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?)', ('dry_run_missing',1,ordinary.PAIR,'buy','0','.01','canceled',0,self.fixture.now.isoformat()))
        with sqlite3.connect(self.fixture.guard.db) as c:
            c.execute('INSERT INTO order_bindings VALUES(?,?,?,?,?)', (ordinary.PAIR,'dry_run_missing',self.fixture.now.isoformat(),'ENTRY',self.fixture.now.isoformat()))
        self.assertEqual(self.snapshot()['entry_request_evidence_status'], 'PARTIAL')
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

    def test_optional_busy_leaves_base_and_risk_unchanged(self):
        old = self.snapshot(); connect = sqlite3.connect
        class Busy(sqlite3.Connection):
            def execute(self, sql, *args, **kw):
                if 'account_native_requests' in sql: raise sqlite3.OperationalError('synthetic busy')
                return super().execute(sql, *args, **kw)
        with patch.object(S.sqlite3, 'connect', side_effect=lambda *a, **kw: connect(*a, **dict(kw, factory=Busy))):
            actual = self.snapshot()
        self.assertEqual(actual['entry_request_evidence_status'], 'UNKNOWN')
        self.assertEqual(actual['entry_request_originals'], [])
        for key in ('trades','orders','events','snapshot_sha256','filled_positions'): self.assertEqual(actual[key], old[key])
        view = lambda s: S.risk_control(s, self.fixture.quotes([ordinary.PAIR]), self.fixture.record, self.fixture.last, now=self.fixture.now)
        self.assertEqual(view(actual), view(old))

    def test_generated_collector_retains_originals_and_real_source_budget(self):
        from pathlib import Path
        import tempfile
        from tools.build_input_support import build
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp).resolve()/'support'
            build(Path(__file__).resolve().parents[1], out, live=True, dynamic=True)
            spec = importlib.util.spec_from_file_location('actual_generated_collector', out/'qf_daily_readonly_support.py')
            helper = importlib.util.module_from_spec(spec); spec.loader.exec_module(helper)
            before = self.snapshot()
            self.assertEqual(before['entry_request_evidence_status'], 'AVAILABLE')
            generated=helper.collect_native(self.fixture.state, self.fixture.record)
            self.assertEqual(generated,S.collect_native(self.fixture.state,self.fixture.record))
            self.assertEqual(retain_entry_request_originals(self.fixture.state,self.fixture.record,generated),before)
            # Exercise the unchanged 2MB production limit, not a module-global hook
            # that disappears when the original function is extracted.
            with sqlite3.connect(self.fixture.guard.db) as c:
                client, raw = c.execute('SELECT client_id,body FROM account_native_requests').fetchone()
                body = json.loads(raw); body['unused'] = 'x'*2_000_001
                c.execute('UPDATE account_native_requests SET body=? WHERE client_id=?', (json.dumps(body), client))
            original_dbs = {p:p.read_bytes() for p in (self.fixture.db, self.fixture.guard.db)}
            for collect in (S.collect_native, helper.collect_native):
                actual = retain_entry_request_originals(self.fixture.state,self.fixture.record,
                                                        collect(self.fixture.state,self.fixture.record))
                self.assertEqual(actual['entry_request_evidence_status'], 'UNKNOWN')
                self.assertEqual(actual['entry_request_originals'], [])
                for key in ('trades','orders','events','snapshot_sha256','filled_positions'):
                    self.assertEqual(actual[key], before[key])
            self.assertTrue(all(p.read_bytes()==raw for p,raw in original_dbs.items()))

    def test_later_binding_cannot_rewrite_original_observer_events(self):
        original=S.collect_native(self.fixture.state,self.fixture.record)
        unchanged=deepcopy(original)
        with sqlite3.connect(self.fixture.guard.db) as c:
            c.execute("UPDATE order_bindings SET signal_at='2026-11-02T00:00:00Z' WHERE kind='ENTRY'")
        actual=retain_entry_request_originals(self.fixture.state,self.fixture.record,original)
        self.assertEqual(actual['entry_request_evidence_status'],'UNKNOWN')
        self.assertEqual(actual['entry_request_originals'],[]);self.assertEqual(original,unchanged)
        for key in original:self.assertEqual(actual[key],original[key])

    def test_actual_post_gate_delivery_retains_original_request_and_page(self):
        from executor.read_delivery_v1 import persist_feedback_snapshot
        from tests.test_feedback_entry_input_projection import EntryInputProjection, NEW
        delivery=EntryInputProjection();delivery.setUp();self.addCleanup(delivery.doCleanups)
        # Only this fixture's synthetic Exchange is called; no venue exists.
        self.fixture.bot.execute_trade_exit(self.fixture.trades()[0],2400,None)
        self.fixture.now+=timedelta(seconds=1)
        record=dict(self.fixture.record,producer_id=NEW,freqtrade_version_required='2026.10')
        snapshot=S.collect_native(self.fixture.state,record);original=deepcopy(snapshot)
        self.assertNotIn('entry_request_originals',snapshot)
        control=dict(run_id=record['run_id'],package_sha256=record['package_sha256'],
                     reconciliation='PASS',snapshot_sha256=snapshot['snapshot_sha256'],
                     observed_at=self.fixture.now.isoformat().replace('+00:00','Z'))
        consumer=self.fixture.consumer;consumer.intake=delivery.store
        dbs={p:p.read_bytes() for p in (self.fixture.db,self.fixture.guard.db)}
        with patch.dict('os.environ',QF_RESEARCH_FEEDBACK_V1='1'),patch('executor.read_delivery_v1.open_delivery',return_value=delivery.service):
            self.assertEqual(persist_feedback_snapshot(consumer,record,snapshot,control)['state'],'PERSISTED')
        self.assertEqual(snapshot,original);self.assertTrue(all(p.read_bytes()==raw for p,raw in dbs.items()))
        event=delivery.service.page(NEW,0,64)['events'][0]['payload']
        self.assertEqual(event['event']['run_id'],record['run_id'])
        evidence=event['round_execution']['entry_request_evidence']
        self.assertEqual(evidence['status'],'AVAILABLE');self.assertEqual(len(evidence['requests']),1)
        with sqlite3.connect(self.fixture.guard.db) as c:
            raw=c.execute('SELECT body FROM account_native_requests').fetchone()[0]
        self.assertEqual(evidence['requests'][0]['body'],raw)

class RequestAndDocumentEvidence(unittest.TestCase):
    def test_original_16kb_handoff_budget(self):
        from executor import account_native_client as A
        from tests import test_dynamic_requested_recovery as requested
        f = requested.Requested(); f.setUp(); self.addCleanup(f.doCleanups)
        limit = getattr(A, 'MAX_MESSAGE_BYTES', 16384); self.assertEqual(limit, 16384)
        for count in (7, 12):
            client = 'qf-budget'+str(count); plan = deepcopy(f.position)
            plan['signal_inputs'] = {str(i): dict(prediction='0.003', signal_context_sha256='a'*64) for i in range(count)}
            plan['signal_inputs']['0']['signal_context_json'] = 'x'*15000
            original = deepcopy(plan)
            body = f.account.expected(client, requested.stamp(requested.NOW), requested.PAIR, position_plan=plan)
            with sqlite3.connect(f.db) as c: self.assertFalse(f.account.predispatch(c, client_id=client, slot=requested.stamp(requested.NOW), pair=requested.PAIR, position_plan=plan))
            self.assertLessEqual(len(requested.encoded({'schema_version':1,'intent':body}).encode()), limit)
            self.assertLessEqual(f.account.request.stat().st_size, limit); self.assertEqual(plan, original)
            self.assertEqual({k:v for k,v in body['position_plan'].items() if k!='signal_inputs'}, f.position)
            with sqlite3.connect(f.db) as c: c.execute('DELETE FROM account_native_requests')

    def test_metadata_only_retry_preserves_body_permit_and_financial_changes_refuse(self):
        from executor import account_native_client as A
        from tests import test_dynamic_requested_recovery as requested
        f = requested.Requested(); f.setUp(); self.addCleanup(f.doCleanups); limit = 16384
        f.position['signal_inputs'] = {'current': dict(prediction='0.003', signal_context_json='ctx', signal_context_sha256=sha('ctx'))}
        client = 'qf-retry'; raw = f.seed(client); first = f.account.request.read_bytes(); f.grant(client); permit = f.account.permit.read_bytes()
        changed = deepcopy(f.position); changed['signal_inputs']['current']['signal_context_json'] = 'y'*15000
        with patch.object(A, 'MAX_MESSAGE_BYTES', 900, create=True), sqlite3.connect(f.db) as c:
            self.assertTrue(f.account.predispatch(c, client_id=client, slot=requested.stamp(requested.NOW), pair=requested.PAIR, notional=f.plan['notional'], fee_rate=f.plan['fee_rate'], order_plan=f.plan, position_plan=changed))
        self.assertEqual(f.row(client), (raw,'ARMED',None)); self.assertEqual(f.account.request.read_bytes(), first)
        self.assertEqual(f.account.permit.read_bytes(), permit)
        with sqlite3.connect(f.db) as c: c.execute("UPDATE account_native_requests SET phase='REQUESTED'")
        changed['margin'] = '215'
        with sqlite3.connect(f.db) as c, self.assertRaisesRegex(requested.Blocked, 'account_frozen_intent_changed'):
            f.account.predispatch(c, client_id=client, slot=requested.stamp(requested.NOW), pair=requested.PAIR, position_plan=changed)
        # A base request at the original byte boundary must shed all three optional keys.
        base = deepcopy(f.position); base['signal_inputs'] = {'current': dict(prediction='0.003')}; base['padding'] = ''
        size = lambda p: len(requested.encoded({'schema_version':1,'intent':f.account.expected('qf-edge',requested.stamp(requested.NOW),requested.PAIR,position_plan=p)}).encode())
        base['padding'] = 'z'*(limit-size(base)); self.assertEqual(size(base), limit)
        extra = deepcopy(base); extra['signal_inputs']['current'].update(signal_context_json='ctx',signal_context_sha256='a'*64,signal_context_status='AVAILABLE')
        self.assertEqual(size(extra), limit); self.assertEqual(extra['padding'], base['padding'])
        A.atomic(f.account.request, dict(schema_version=1,intent=f.account.expected('qf-edge',requested.stamp(requested.NOW),requested.PAIR,position_plan=extra)))
        self.assertEqual(f.account.request.stat().st_size, limit)
        self.assertEqual(f.account.expected('qf-edge',requested.stamp(requested.NOW),requested.PAIR,position_plan=extra)['position_plan'], base)

    def test_feedback_optional_document_sheds_only_new_fields_and_base_still_refuses(self):
        from executor import feedback_v1 as B
        from tests import test_r55_feedback_delivery as delivery
        f = delivery.Delivery(); f.setUp(); self.addCleanup(f.doCleanups)
        record, snapshot, control = delivery.native(); base = deepcopy(snapshot)
        doc = dict(snapshot=base, control=control, record=record); size = len(B.native_bytes(doc))
        snapshot.update(entry_request_originals=[dict(body='x'*500)],entry_request_evidence_status='AVAILABLE',entry_request_evidence_reason=None,entry_request_missing=[])
        original = deepcopy(snapshot)
        self.assertEqual(getattr(B,'MAX_SOURCE_DOCUMENT',4100000),4100000)
        with patch.object(B, 'MAX_SOURCE_DOCUMENT', size, create=True): self.assertEqual(f.service.publish(record,snapshot,control)['persisted'], 1)
        with f.store.connect() as c: actual = json.loads(c.execute('SELECT body FROM research_feedback_sources_v1').fetchone()[0])
        self.assertEqual(actual, doc); self.assertEqual(snapshot, original)
        with patch.object(B, 'MAX_SOURCE_DOCUMENT', size-1, create=True), self.assertRaisesRegex(delivery.ContractError,'feedback_source_document_bound'):
            f.service.publish(record,snapshot,control)

if __name__ == '__main__': unittest.main()
