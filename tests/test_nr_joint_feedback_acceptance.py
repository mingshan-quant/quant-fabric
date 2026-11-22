"""Isolated TEST counterexamples for prospective NR whole-round feedback; no venue IO."""
import copy
from datetime import datetime
from decimal import Decimal
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pandas as pd

from tests import test_nr_feedback_replay as nr
from tests import test_freqai_frozen_strategy as frozen
from tests import test_dynamic_position_policy as policy

F, S = nr.F, nr.S


class JointRound(unittest.TestCase):
    def setUp(self):
        self.build_scenario(register_test_arm=True)

    def build_scenario(self, *, register_test_arm):
        self.f = nr.NRReplay()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.public_config=S.canonical(dict(engine='2026.10',dry_run=True,pairs=['ETH/USDT:USDT','SOL/USDT:USDT'],
            position_policy_sha256=S.digest(policy.P.dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1',horizon_minutes=60))))
        arm=dict(run_id='isolated-shadow-run',public_config_sha256=S.digest(self.public_config))
        register=F.freeze_forward_package_replay
        # Only supply the predeclared arm at the real before-outbox registration seam.
        if register_test_arm:
            with patch.object(F,'freeze_forward_package_replay',lambda *args:register(*args,shadow_arm=arm)):
                self.f.publish()
        else:
            self.f.publish()
        self.root, self.rule = self.f.root, self.f.rule
        self.pair, self.peer = self.rule['execution_pairs']
        self.payload, _ = self.f.event()
        self.event = self.payload['event']
        self.execution = self.payload['round_execution']
        self.after = self.f.after_close_clock()
        self.observed = datetime.fromisoformat(nr.stamp(14.01))
        # The live account is sampled while the closed candle is being acted on.
        self.account_at = nr.stamp(14.005)
        self.price = {self.pair: '100', self.peer: '70'}
        data = frozen.FrozenStrategy()
        data.setUp()
        _, constants = F._nr_replay_source(self.root, self.rule)
        source = (self.root / self.rule['package_directory'] / 'strategy.py').read_text()
        scope = frozen.load_logic(source)
        observed = self.observed

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return observed.astimezone(tz) if tz else observed.replace(tzinfo=None)

        scope['datetime'] = Clock
        self.strategy = scope[self.rule['strategy_class']].__new__(scope[self.rule['strategy_class']])
        self.strategy.dp = SimpleNamespace(funding_rate=lambda pair: {
            'fundingTimestamp': int(pd.Timestamp(nr.stamp(200)).timestamp()*1000)})
        self.frames, self.contexts, self.bars = {}, {}, {}
        self.constants = constants
        for index, pair in enumerate(self.rule['execution_pairs']):
            bars = data.bars.copy()
            bars['date'] = pd.date_range(end=nr.stamp(13), periods=len(bars), freq='min')
            bars[['open', 'high', 'low', 'close']] *= 1 + index / 10
            frame = self.strategy.populate_entry_trend(
                self.strategy.populate_indicators(bars, {'pair': pair}), {'pair': pair})
            context = json.loads(frame.iloc[-1]['qf_frozen_signal_context'])
            self.assertEqual(context['model_version'], constants['FROZEN_EXPORTS'][pair]['model_version'])
            self.assertEqual(pd.Timestamp(context['candle_closed_at']), pd.Timestamp(nr.stamp(14)))
            self.frames[pair], self.contexts[pair], self.bars[pair] = frame, context, bars
        self.order, self.plan, self.refusal = self.replay_opportunity()
        self.attach_accepted(self.plan)
        quantity = Decimal(self.order['amount'])
        self.net = self.after_costs(quantity)
        self.execution.update(direction=self.contexts[self.pair]['entry_side'].upper(),
            stake_amount=self.plan['margin'], funding_fees='0', net_profit=str(self.net),
            fees={leg: dict(amount=str(quantity*price*Decimal('.0005')), currency='USDT')
                  for leg, price in [('open',100), ('close',101)]})
        for fill in self.execution['fills']:
            fill.update(price='100' if fill['leg']=='ENTRY' else '101', quantity=str(quantity))
        self.exit_rule()

    def replay_opportunity(self, *, peer_signal=True):
        bot, binding, control, _ = policy.ForecastPlanContract().fixture()
        binding['pairs'] = list(self.rule['execution_pairs'])
        control['account_gate'].update(observed_at=self.account_at, unreflected_reservations='0', open_positions=[], open_orders=[])
        venue_fact = {k:v for k,v in control['account_gate'].items() if k != 'source_sha256'}
        control['account_gate']['source_sha256'] = control['live_venue']['source_sha256'] = S.digest(venue_fact)
        self.account_original = dict(venue_fact,source_sha256=S.digest(venue_fact),reconciled=True)
        prototype = next(iter(bot.exchange.markets.values()))
        bot.exchange.markets = {p: copy.deepcopy(prototype) for p in binding['pairs']}
        bot.dataprovider.get_analyzed_dataframe.side_effect = lambda p,t: (self.frames[p], None)
        bot.exchange.get_fee.side_effect = None
        bot.exchange.get_fee.return_value = .0005
        bot.exchange.get_max_leverage.return_value = 1
        def liquidation(**request):
            if request['pair'] == self.peer:
                return request['open_rate']  # Fails even at 1x on either side.
            return request['open_rate'] * 4 if request['is_short'] else 0.0
        bot.exchange.dry_run_liquidation_price.side_effect = liquidation
        # Refusal before any accepted order, hence no intervening balance/reservation change.
        def execute(pair):
            return policy.P.native_plan(bot, binding, control, pair, self.price[pair],
                                        self.contexts[pair]['entry_side'], 'market')
        refusal = None
        if peer_signal:
            with self.assertRaises(policy.P.LiquidationStopRefusal) as rejected:
                execute(self.peer)
            refusal = rejected.exception.observation
        order, plan = execute(self.pair)
        self.assertEqual(set(plan['weights']), set(binding['pairs']) if peer_signal else {self.pair})
        if peer_signal:
            self.assertEqual(plan['signal_inputs'][self.peer]['signal_context_status'], 'HASH_ONLY')
            self.assertEqual(plan['source_sha256'], refusal['account_source_sha256'])
        bot.exchange.create_order.assert_not_called()
        return order, plan, refusal

    def after_costs(self, quantity):
        side = Decimal(1 if self.contexts[self.pair]['entry_side']=='long' else -1)
        return quantity * ((Decimal(101)-100)*side - (100+101)*Decimal('.0005'))

    def exit_rule(self):
        trade = SimpleNamespace(enter_tag='freqai_frozen_60m', open_date_utc=datetime.fromisoformat(nr.stamp(14.05)))
        for minute, expected in [(74.049,None), (74.05,'freqai_horizon_due')]:
            self.assertEqual(self.strategy.custom_exit(self.pair,trade,datetime.fromisoformat(nr.stamp(minute)),101,0), expected)

    def attach_accepted(self, plan):
        request = nr.original(self.payload, position_plan=plan, order_plan=self.order,
                              signal_at=nr.stamp(14), fee_rate=self.order['fee_rate'])
        nr.attach(self.payload,[request])

    def close_and_receive(self):
        self.hub = nr.Hub(self.f.key,[dict(sequence=1,payload=self.payload)])
        nr.cycle(self.root, self.f.key, self.hub)
        self.assertEqual(F.transport_cursor(self.root)['remote_ack_cursor'],1)
        self.work = self.root/'state/feedback_replays'/F._replay_key(self.payload)
        self.rule_path = F._bar_rule_path(self.root,self.f.package)
        self.consumed = self.root/'state/feedback_consumed.json'
        self.frozen_bytes = self.rule_path.read_bytes(), self.consumed.read_bytes()

    def test_peer_no_signal_has_positive_coverage_without_a_peer_order_or_allocation(self):
        from producer.freqai_research import affine_predict, signal_direction
        import numpy as np
        bars=self.bars[self.peer].copy()
        # For the preselected synthetic Ridge, a -15% 15m return gives ~0 gross 60m return.
        close=float(bars['close'].iloc[-16])*.85
        bars.loc[bars.index[-1],['open','high','low','close']]=[close,close+.1,close-.1,close]
        frame=self.strategy.populate_entry_trend(self.strategy.populate_indicators(bars,{'pair':self.peer}),{'pair':self.peer})
        self.frames[self.peer]=frame
        row=frame.iloc[-1];model=self.constants['FROZEN_EXPORTS'][self.peer]
        prediction=float(affine_predict(model,np.array([[row[x] for x in model['features']]],dtype='float64'))[0,2])
        self.assertAlmostEqual(prediction,float(row['&-return_60m']),places=12)
        costs=self.strategy._signal_costs(self.peer,row['date']+pd.Timedelta(minutes=1))
        self.assertEqual(signal_direction(prediction,int(row['do_predict']),costs,self.observed),0)
        self.assertEqual((row['do_predict'],row['enter_long'],row['enter_short']),(1,0,0))
        order,plan,refusal=self.replay_opportunity(peer_signal=False)
        self.assertIsNone(refusal)
        self.assertEqual(set(plan['signal_inputs']),{self.pair})
        self.assertEqual(order['price'],self.price[self.pair])
        self.order,self.plan,self.refusal=order,plan,refusal
        self.attach_accepted(plan)
        self.execution['stake_amount']=plan['margin']
        q=Decimal(order['amount'])
        for fill in self.execution['fills']:
            fill['quantity']=str(q)
        self.execution['fees']={leg:dict(amount=str(q*px*Decimal(order['fee_rate'])),currency='USDT')
                                for leg,px in [('open',100),('close',101)]}
        self.execution['net_profit']=str(self.after_costs(q))
        originals=self.shadow_originals(no_signal=True)
        out=F._perform_nr_signal_replay(self.root,self.payload,self.rule,joint_reader=lambda *_:originals)
        self.assertEqual(out['status'],'MATCH',out)


    def shadow_originals(self, exit_quote='101', no_signal=False):
        # A separate call to the frozen planner and a hypothetical dry-run fill model.
        # No execution value, fee or PnL is read from the observed round to price this arm.
        order,plan,refused=self.replay_opportunity(peer_signal=not no_signal)
        packet,_=self.f.event()
        observed=self.payload
        event=packet['event']
        event['run_id']='isolated-shadow-run'
        event['event_id']='round-'+S.digest(dict(run_id=event['run_id'],event_type='ROUND_CLOSED',sequence=event['trade_id']))
        event.update(entry_order_ids=['dry_run_shadow_in'],exit_order_ids=['dry_run_shadow_out'],
                     entry_order_id='dry_run_shadow_in',exit_order_id='dry_run_shadow_out')
        ex=packet['round_execution']
        ex.update(run_id=event['run_id'],event_id=event['event_id'],stake_amount=plan['margin'],
                  funding_fees='0',direction=plan['side'].upper())
        q,op,cl,fee=map(Decimal,(order['amount'],order['price'],exit_quote,order['fee_rate']))
        ex['fills']=[dict(leg=leg,order_id=oid,price=str(price),quantity=str(q)) for leg,oid,price in
                     [('ENTRY',event['entry_order_id'],op),('EXIT',event['exit_order_id'],cl)]]
        ex['fees']={leg:dict(amount=str(q*price*fee),currency='USDT') for leg,price in [('open',op),('close',cl)]}
        ex['net_profit']=str(q*((cl-op)*(1 if plan['side']=='long' else -1)-(op+cl)*fee))
        packet['source_ref']['sha256']=ex['source_sha256']=S.digest([event['run_id'],ex['fills'],ex['fees']])
        nr.attach(packet,[nr.original(packet, position_plan=plan, order_plan=order,
                  signal_at=nr.stamp(14),fee_rate=order['fee_rate'])])
        self.exit_rule()
        def coverage(payload,refusal):
            row=self.frames[self.peer].iloc[-1]
            analysis=row['qf_frozen_signal_context']
            if no_signal:
                model=self.constants['FROZEN_EXPORTS'][self.peer]
                time=row['date']+pd.Timedelta(minutes=1)
                costs=self.strategy._signal_costs(self.peer,time)
                ctx=dict(schema_version=1,pair=self.peer,feature_columns=model['features'],
                    feature_values=[float(row[col]) for col in model['features']],
                    model_version=row['qf_frozen_model_version'],model_valid_until=self.constants['MODEL_VALID_UNTIL'][self.peer],
                    prediction_column='&-return_60m',prediction=float(row['&-return_60m']),do_predict=int(row['do_predict']),
                    candle_open_at=row['date'].isoformat(),candle_closed_at=time.isoformat(),entry_side=None,
                    decision_observed_at=costs['funding_observed_at'],commission_funding_observation=costs)
                analysis=json.dumps(ctx)
            ex=payload['round_execution']
            return S.canonical(dict(feedback_sha256=S.digest(payload),account=self.account_original,
                 peer_callbacks=[dict(pair=self.peer,account_source_sha256=self.account_original['source_sha256'],
                                      analysis_json=analysis,flags=[int(row['enter_long']),int(row['enter_short'])],
                                      refusal=refusal)], round_order_ids=[f['order_id'] for f in ex['fills']],
                 round_position_ids=[ex['trade_id']]))
        return dict(observed_opportunity=coverage(observed,None if no_signal else self.refusal),
                    shadow_opportunity=coverage(packet,refused),shadow_round=S.canonical(packet),shadow_config=self.public_config)

    def test_complete_refusal_and_independent_shadow_fills(self):
        self.assertEqual(self.rule['comparison_scope'],F.NR_TWO_PAIR)
        originals=self.shadow_originals()
        with_fee_difference=self.shadow_originals(exit_quote='101.1')
        wrong=self.shadow_originals(exit_quote='99')
        def check(inputs):
            return F._perform_nr_signal_replay(self.root,self.payload,self.rule,joint_reader=lambda *_:inputs)
        near=check(with_fee_difference)
        self.assertEqual(near['status'],'MATCH',near)
        self.assertGreater(Decimal(near['net_stake_difference']),0)
        far=check(wrong)
        self.assertEqual(far['status'],'MISMATCH',far)
        self.assertGreater(Decimal(far['net_stake_difference']),Decimal('.005'))
        self.close_and_receive()
        self.assertEqual(F.advance_bar_replay(self.root,python='unused',clock=self.after,
                              nr_joint_reader=lambda *_:originals),'PROGRESS')
        outcome=S.load(self.work/'decision.json')
        self.assertEqual(outcome['status'],'MATCH',outcome)
        self.assertEqual(Decimal(outcome['net_stake_difference']),0)
        self.assertEqual(F.replay_sample_counts(self.root,self.f.package),dict(completed=1,matched=1,paused=False))
        self.assertEqual(self.frozen_bytes,(self.rule_path.read_bytes(),self.consumed.read_bytes()))
        self.assertIsNone(F.advance_bar_replay(self.root,python='unused',clock=self.after,nr_joint_reader=lambda *_:wrong))
        errors=[]
        self.assertEqual(F.native_followup_requests(self.root,errors=errors),[])
        self.assertEqual(errors[0]['reason'],'nr_match_requires_frozen_research_baseline')

    def test_independent_shadow_loss_is_a_completed_mismatch(self):
        originals=self.shadow_originals(exit_quote='99')
        self.close_and_receive()
        self.assertEqual(F.advance_bar_replay(self.root,python='unused',clock=self.after,
            nr_joint_reader=lambda *_:originals),'PROGRESS')
        result=S.load(self.work/'decision.json')
        self.assertEqual(result['status'],'MISMATCH')
        self.assertLess(Decimal(result['replay_net_stake']),0)
        self.assertGreater(Decimal(result['observed_net_stake']),0)
        self.assertEqual(F.replay_sample_counts(self.root,self.f.package),dict(completed=1,matched=0,paused=False))
        self.assertEqual(self.frozen_bytes,(self.rule_path.read_bytes(),self.consumed.read_bytes()))

    def test_account_snapshot_after_fill_or_at_signal_expiry_cannot_describe_entry(self):
        for account_minute, fill_minute in ((14.06, 14.05), (15, 15)):
            with self.subTest(account_minute=account_minute, fill_minute=fill_minute):
                self.account_at = nr.stamp(account_minute)
                self.execution['opened_at'] = nr.stamp(fill_minute)
                duration = datetime.fromisoformat(self.execution['closed_at']) - datetime.fromisoformat(self.execution['opened_at'])
                self.execution['holding_seconds'] = str(duration.total_seconds())
                self.order, self.plan, self.refusal = self.replay_opportunity()
                self.attach_accepted(self.plan)
                originals = self.shadow_originals()
                result = F._perform_nr_signal_replay(self.root, self.payload, self.rule,
                                                     joint_reader=lambda *_: originals)
                self.assertEqual(result['status'], 'INCOMPLETE')
                self.assertEqual(result['joint_input_gap'], 'NR_JOINT_FLAT_ACCOUNT_ORIGINAL')

    def native_tick(self):
        import loop
        with patch.object(S,'control',return_value=dict(pause_new=False)), patch.object(loop,'guardrails',return_value=dict(ok=True)):
            return loop._native_registered_evaluation(self.root)

    def test_complete_mismatch_runs_one_diagnostic_and_recovers_without_replaying(self):
        from producer import freqai_research as research
        self.close_and_receive()
        originals=self.shadow_originals(exit_quote='99')
        self.assertEqual(F.advance_bar_replay(self.root,python='unused',clock=self.after,
            nr_joint_reader=lambda *_:originals),'PROGRESS')
        expected={'completed':1,'matched':0,'paused':False}
        self.assertEqual(F.replay_sample_counts(self.root,self.f.package),expected)
        path=self.work/'decision.json'
        decision=S.load(path)
        self.assertEqual(decision['status'],'MISMATCH')
        self.assertEqual(F.native_followup_requests(self.root),[])
        parents=F._replay_followup_requests(self.root,nr_diagnostic=True)
        self.assertEqual(len(parents),1,'completed joint MISMATCH requires one native diagnostic parent')
        parent=parents[0]
        self.assertEqual(decision['comparison_differences'],['NET_STAKE'])
        self.assertEqual((parent['kind'],parent['event_id']),(F.NR_JOINT_DIAGNOSTIC,self.event['event_id']))
        ack=lambda:{k:F._transport_read(self.root,r) for k,r in parent['acknowledgement'].items()}
        before=(path.read_bytes(),self.rule_path.read_bytes(),ack(),F.FeedbackStore(self.root).record(parent['feedback_key']))
        append=research.append_trial
        def stop_at_decision(root,name,value,**kw):
            if value['state']=='DECIDED':raise OSError('synthetic crash after durable diagnostic RESULT')
            return append(root,name,value,**kw)
        with patch.object(research,'append_trial',side_effect=stop_at_decision):self.native_tick()
        journal=self.root/'records/qfthin_research.jsonl'
        entries=lambda:list(S.journal_rows(journal))
        self.assertEqual([r['result']['state'] for r in entries()],['READY','RUNNING','RESULT'])
        self.assertEqual(len({r['experiment_id'] for r in entries()}),1)
        self.assertTrue(entries()[0]['experiment_id'].startswith('nr_feedback_'))
        output=entries()[-1]['result']['output']
        comparison=output['joint_comparison']
        self.assertEqual((comparison['differences'],comparison['originals']),(['NET_STAKE'],decision['original_sha256']))
        self.assertLess(Decimal(comparison['shadow_net_stake']),0)
        self.assertGreater(Decimal(comparison['observed_net_stake']),0)
        self.assertEqual(Decimal(output['derived_net']),Decimal(self.execution['net_profit']))
        with patch.object(research,'_nr_round_diagnostic',side_effect=AssertionError('reexecuted durable diagnostic')):
            self.assertEqual(self.native_tick(),'PROGRESS')
            self.hub.ack=0;self.hub.cache.clear()
            nr.cycle(self.root,self.f.key,self.hub)
            stable=journal.read_bytes()
            self.native_tick()
            self.assertEqual(journal.read_bytes(),stable)
        final=entries()[-1]['result']
        self.assertEqual([r['result']['state'] for r in entries()],['READY','RUNNING','RESULT','DECIDED'])
        self.assertEqual((final['decision']['action'],final['decision']['economic_qualification'],
                          final['decision']['new_alpha']),('NO_CHANGE','NOT_GRANTED',0))
        self.assertEqual(F.replay_sample_counts(self.root,self.f.package),expected)
        self.assertEqual(before,(path.read_bytes(),self.rule_path.read_bytes(),ack(),
                                 F.FeedbackStore(self.root).record(parent['feedback_key'])))

    def test_incomplete_joint_sources_use_old_conditional_parent_and_stay_out_of_denominator(self):
        from producer import freqai_research as research
        self.close_and_receive()
        originals=self.shadow_originals(exit_quote='99')
        del originals['shadow_round']
        self.assertEqual(F.advance_bar_replay(self.root,python='unused',clock=self.after,
            nr_joint_reader=lambda *_:originals),'PROGRESS')
        self.assertEqual(S.load(self.work/'decision.json')['status'],'INCOMPLETE')
        self.assertEqual(F.replay_sample_counts(self.root,self.f.package),dict(completed=0,matched=0,paused=False))
        parent,=F._replay_followup_requests(self.root,nr_diagnostic=True)
        self.assertEqual(parent['kind'],'NR_CONDITIONAL_DIAGNOSTIC_V1')
        self.assertEqual(self.native_tick(),'PROGRESS')
        rows=list(S.journal_rows(self.root/'records/qfthin_research.jsonl'))
        self.assertEqual(rows[-2]['result']['output']['joint_state'],'UNKNOWN')
        self.assertNotIn('joint_comparison',rows[-2]['result']['output'])
        self.assertIsNone(research.register_nr_feedback_diagnostic(self.root))

    def test_partial_or_unbound_sources_stay_incomplete(self):
        originals=self.shadow_originals()
        observed=json.loads(originals['observed_opportunity'])
        shadow=json.loads(originals['shadow_round'])
        for description,updates in (
                ('same arm',dict(shadow_round=S.canonical(self.payload))),
                ('different frozen shadow config',dict(shadow_config=b'{}')),
                ('shadow picked after close',dict(shadow_round=S.canonical(dict(shadow,event=dict(shadow['event'],run_id='post-hoc-choice'))))),
                ('duplicate same minute',dict(observed_opportunity=S.canonical(dict(observed,
                    peer_callbacks=observed['peer_callbacks']*2)))),
                ('no peer coverage',dict(observed_opportunity=S.canonical(dict(observed,peer_callbacks=[])))),
                ('hash only',dict(observed_opportunity=S.canonical(dict(observed,peer_callbacks=[dict(
                    observed['peer_callbacks'][0],analysis_json='{}')])))),
                ('foreign cash source',dict(observed_opportunity=S.canonical(dict(observed,account=dict(observed['account'],equity='101'))))),
                ('unreconciled PnL',dict(shadow_round=S.canonical(dict(shadow,round_execution=dict(shadow['round_execution'],net_profit='99')))))):
            with self.subTest(case=description):
                out=F._perform_nr_signal_replay(self.root,self.payload,self.rule,joint_reader=lambda *_:dict(originals,**updates))
                self.assertEqual(out['status'],'INCOMPLETE',out)
                self.assertIn('joint_input_gap',out)
        old=dict(self.rule,comparison_scope=F.NR_CONDITIONAL)
        out=F._perform_nr_signal_replay(self.root,self.payload,old,joint_reader=lambda *_:self.fail('historical comparison changed'))
        self.assertEqual(out['status'],'INCOMPLETE')
