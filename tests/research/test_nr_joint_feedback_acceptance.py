"""Isolated TEST counterexamples for prospective NR whole-round feedback; no venue IO."""
import copy
from datetime import datetime
from decimal import Decimal
import importlib.util
import json
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pandas as pd

from tests.research import test_nr_feedback_replay as nr
from tests import test_freqai_frozen_strategy as frozen
from tests import test_dynamic_position_policy as policy

F, S = nr.F, nr.S


class JointRound(unittest.TestCase):
    def setUp(self):
        self.build_scenario(register_test_arm=True)

    def build_scenario(self, *, register_test_arm, research_neighbors=None):
        self.f = nr.NRReplay()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.public_config=S.canonical(dict(engine='2026.10',dry_run=True,pairs=['ETH/USDT:USDT','SOL/USDT:USDT'],
            position_policy_sha256=S.digest(policy.P.dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1',horizon_minutes=60))))
        arm=dict(run_id='isolated-shadow-run',public_config_sha256=S.digest(self.public_config))
        if research_neighbors is not None:
            arm['research_neighbors'] = research_neighbors
        if register_test_arm:
            def ready(raw_manifest, manifest_sha256):
                self.assertNotIn('signature', json.loads(raw_manifest))
                self.assertEqual(S.digest(raw_manifest), manifest_sha256)
                self.assertFalse(any((self.f.root/'outbox').glob('*.queued')))
                return arm

            self.f.publish(shadow_provider=ready)
            self.assertEqual(self.f.rule['shadow_arm'], arm)
        else:
            self.f.publish()
        self.root, self.rule = self.f.root, self.f.rule
        self.pair, self.peer = self.rule['execution_pairs']
        self.payload, _ = self.f.event()
        self.event = self.payload['event']
        self.execution = self.payload['round_execution']
        # Inert LIVE-shaped observed round; the other arm keeps dry-run order identities.
        self.event.update(mode='LIVE', entry_order_ids=['101'], exit_order_ids=['102'],
                          entry_order_id='101', exit_order_id='102')
        self.execution.update(kind='NATIVE_LIVE_ROUND_EXECUTION_V1',
                              net_profit_basis='EXCHANGE_FILLS_MINUS_USDT_FEES_PLUS_FUNDING',
                              fee_basis='EXCHANGE_ORDER_TRADES_AND_INCOME_RECEIPTS')
        for fill, oid in zip(self.execution['fills'], ['101', '102']):
            fill['order_id'] = oid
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

    def replay_opportunity(self, *, peer_signal=True, paper=False, live_positions=(), paper_balance=None):
        bot, binding, control, _ = policy.ForecastPlanContract().fixture()
        binding['pairs'] = list(self.rule['execution_pairs'])
        control['account_gate'].update(observed_at=self.account_at, unreflected_reservations='0', open_positions=[], open_orders=[])
        wallet = control['account_gate']
        if paper:
            if paper_balance is not None:
                wallet.update(equity=paper_balance, available_balance=paper_balance)
                bot.wallets.get_available_stake_amount.return_value = float(paper_balance)
            account = dict(observed_at=self.account_at, raw_paper_wallet_free=float(wallet['available_balance']),
                           raw_paper_wallet_used=0, filled_entry_fees_not_yet_debited=0, equity=wallet['equity'],
                           available_balance=wallet['available_balance'], unreflected_reservations='0', open_order_ids=[],
                           open_trade_ids=[], source='NATIVE_DRYRUN_WALLET_AND_CONFIRMED_SQLITE_FILLS')
            pin = S.digest(account)
            self.paper_account_raw = S.canonical(dict(account, source_sha256=pin))
        else:
            venue = dict(observed_at=self.account_at, positions=list(live_positions), open_orders=[], equity=wallet['equity'],
                         available_balance=wallet['available_balance'],
                         account=dict(totalMarginBalance=wallet['equity'],availableBalance=wallet['available_balance']))
            self.live_account_raw = S.canonical(dict(venue=venue, permissions={}, permission_sources=[],
                reconciliation={'reconciled':True}, no_order_queries=[], no_order_proofs=[]))
            pin = S.digest(self.live_account_raw)
        wallet['source_sha256'] = control['live_venue']['source_sha256'] = pin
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

    def prepare_inactive_peer(self):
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
        context=json.loads(row['qf_frozen_signal_context'])
        self.assertIsNone(context['entry_side'])
        self.assertAlmostEqual(context['prediction'],prediction,places=12)
        self.assertEqual(context['commission_funding_observation'],costs)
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

    def test_peer_no_signal_has_positive_coverage_without_a_peer_order_or_allocation(self):
        self.prepare_inactive_peer()
        originals=self.shadow_originals(no_signal=True)
        out=F._perform_nr_signal_replay(self.root,self.payload,self.rule,joint_reader=lambda *_:originals)
        self.assertEqual(out['status'],'MATCH',out)
        # A legacy recorder could label an incomplete cost as a priced zero.
        old_constants = copy.deepcopy(self.constants)
        old_constants['COMMISSION_OBSERVATIONS'][self.peer]['60']['complete'] = False
        observed = json.loads(originals['observed_opportunity'])
        callback, = observed['peer_callbacks']
        context = json.loads(callback['analysis_json'])
        context['commission_funding_observation']['complete'] = False
        callback['analysis_json'] = S.canonical(context).decode()
        selected = F._perform_nr_signal_replay(self.root,self.payload,self.rule)
        with self.assertRaisesRegex(ValueError,'^NR_JOINT_PEER_NO_SIGNAL_COSTS_UNKNOWN$'):
            F._nr_two_pair_comparison(self.root,self.payload,self.rule,old_constants,selected,
                dict(originals, observed_opportunity=S.canonical(observed)))


    def shadow_originals(self, exit_quote='101', no_signal=False, *, paper_balance=None):
        # A separate call to the frozen planner and a hypothetical dry-run fill model.
        # No execution value, fee or PnL is read from the observed round to price this arm.
        order,plan,refused=self.replay_opportunity(peer_signal=not no_signal,paper=True,paper_balance=paper_balance)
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
        def coverage(payload,refusal,accepted_plan):
            row=self.frames[self.peer].iloc[-1]
            analysis=row['qf_frozen_signal_context']
            ex=payload['round_execution']
            account = dict(source_sha256=accepted_plan['source_sha256'], observed_at=accepted_plan['observed_at'],
                           reconciled=True, open_positions=[], open_orders=[], equity=accepted_plan['equity'],
                           available_balance=accepted_plan['available_before'],
                           unreflected_reservations=accepted_plan['unreflected_reservations'])
            return S.canonical(dict(feedback_sha256=S.digest(payload),account=account,
                 peer_callbacks=[dict(pair=self.peer,account_source_sha256=accepted_plan['source_sha256'],
                                      analysis_json=analysis,flags=[int(row['enter_long']),int(row['enter_short'])],
                                      refusal=refusal)], round_order_ids=[f['order_id'] for f in ex['fills']],
                 round_position_ids=[ex['trade_id']]))
        return dict(observed_opportunity=coverage(observed,None if no_signal else self.refusal,self.plan),
                    observed_account=self.live_account_raw, shadow_account=self.paper_account_raw,
                    shadow_opportunity=coverage(packet,refused,plan),shadow_round=S.canonical(packet),shadow_config=self.public_config)

    def _hub_flat_case(self):
        self.account_at = self.account_at.replace('+00:00','Z')
        self.order,self.plan,self.refusal = self.replay_opportunity()
        request = nr.original(self.payload, position_plan=self.plan, order_plan=self.order,
            signal_at=nr.stamp(14).replace('+00:00','Z'), fee_rate=self.order['fee_rate'])
        evidence = nr.attach(self.payload,[request])
        originals = self.shadow_originals()
        raw = originals.pop('observed_account')
        witness = dict(request_sha256=request['body_sha256'],source_sha256=S.digest(raw),source_bytes=len(raw),
            observed_at=self.account_at,signal_at=nr.stamp(14).replace('+00:00','Z'),
            reconciled=True,open_positions=0,open_orders=0)
        evidence['flat_entry_account_v1'] = witness
        return evidence,witness,originals

    def test_durable_hub_flat_proof_replaces_only_live_preimage_in_joint_comparison(self):
        evidence,witness,originals = self._hub_flat_case()
        # The Mini installer strips the core/ prefix. Its producer contract
        # differs from the Hub package's module of the same import name.
        spec = importlib.util.spec_from_file_location(
            'producer.contract_v1', nr.ROOT/'core/producer/contract_v1.py')
        installed_contract = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(installed_contract)
        with patch.dict(sys.modules, {'producer.contract_v1': installed_contract}):
            selected = F._entry_request_evidence(self.payload)
        self.assertEqual(selected.get('flat_entry_account_v1'),witness)
        inspect = lambda docs: F._perform_nr_signal_replay(self.root,self.payload,self.rule,joint_reader=lambda *_:docs)
        self.assertEqual(inspect(originals)['status'],'INCOMPLETE')  # no durable reception
        self.close_and_receive()
        reception, = S.load(self.consumed)['receptions'].values()
        self.assertEqual(reception['entry_input_observation']['flat_entry_account_v1'],witness)
        ordinary = F._perform_bar_replay(self.root,reception,self.rule,self.work,'unused')
        self.assertEqual((ordinary['status'],ordinary['economic_qualification']),('INCOMPLETE','NOT_GRANTED'))
        self.assertEqual(ordinary['flat_entry_account_v1'],witness)
        def replay(docs):
            return F._perform_bar_replay(self.root,reception,self.rule,self.work,'unused',nr_joint_reader=lambda *_:docs)
        for missing in originals:
            with self.subTest(missing=missing):
                self.assertEqual(replay({k:v for k,v in originals.items() if k!=missing})['status'],'INCOMPLETE')
        corrupt = dict(originals,observed_account=b'{}')
        self.assertEqual(replay(corrupt)['joint_input_gap'],'NR_JOINT_LIVE_ACCOUNT_PIN')
        self.assertEqual(F.advance_bar_replay(self.root,python='unused',clock=self.after,
                                             nr_joint_reader=lambda *_:originals),'PROGRESS')
        decision = S.load(self.work/'decision.json')
        self.assertEqual(decision['status'],'MATCH',decision)
        self.assertEqual(decision['original_sha256']['observed_account'],witness['source_sha256'])
        self.assertEqual(decision['flat_entry_account_v1'],witness)
        self.assertEqual(decision['economic_qualification'],'NOT_GRANTED')
        self.assertFalse(decision['counts_as_OOS'])
        self.assertIsNone(F.advance_bar_replay(self.root,python='unused',clock=self.after))

    def test_bad_optional_assertions_preserve_entry_and_first_reception_on_restore(self):
        evidence,witness,_ = self._hub_flat_case()
        original = copy.deepcopy(evidence)
        del original['flat_entry_account_v1']
        for change in ({'source_sha256':'0'*64},{'request_sha256':'1'*64},{'signal_at':'unknown'},
                       {'observed_at':nr.stamp(15)}, {'open_positions':False},{'open_orders':1},
                       {'reconciled':1},{'source_bytes':True},{'source_bytes':4_000_001},{'permissions':{}}):
            with self.subTest(change=change):
                evidence['flat_entry_account_v1'] = dict(witness,**change)
                self.assertEqual(F._entry_request_evidence(self.payload),original)
        oversized = copy.deepcopy(witness)
        oversized['private']='x'*12000
        evidence['flat_entry_account_v1']=oversized
        self.assertEqual(F._entry_request_evidence(self.payload),original)
        evidence['flat_entry_account_v1'] = witness
        for key,new in [('owner_producer_id','local-01-qfthin'),('source','native_round_details_v1')]:
            self.assertEqual(F._entry_request_evidence(dict(self.payload,**{key:new})),original)
        evidence['reason']='REFUSED'
        self.assertNotIn('flat_entry_account_v1',F._entry_request_evidence(self.payload))
        evidence['reason']='COMPLETE'
        extended = copy.deepcopy(self.payload)
        evidence.pop('flat_entry_account_v1')
        self.close_and_receive()
        saved = S.load(self.consumed)
        self.hub.events = [dict(sequence=1,payload=extended)]
        self.hub.ack = 0
        self.hub.cache.clear()
        report = nr.cycle(self.root,self.f.key,self.hub)
        self.assertEqual(self.hub.ack,1,report)
        state = S.load(self.consumed)
        self.assertEqual(state['receptions'],saved['receptions'])
        self.assertEqual(state['successor_followups'],saved['successor_followups'])
        self.assertTrue(F._same_transport_payload(extended,self.payload))
        changed = copy.deepcopy(extended)
        changed['round_execution']['entry_request_evidence']['flat_entry_account_v1']['open_orders']=False
        self.assertFalse(F._same_transport_payload(extended,changed))
        changed['round_execution']['entry_request_evidence']['nr_peer_inputs']=[]
        self.assertFalse(F._same_transport_payload(extended,changed))
        changed['round_execution']['entry_request_evidence']['flat_entry_account_v1']=witness
        self.assertTrue(F._same_transport_payload(extended,changed))
        changed['round_execution']['fees']['open']['amount']='100'
        self.assertFalse(F._same_transport_payload(extended,changed))

    def test_native_default_reader_runs_only_after_signed_flat_reception(self):
        _, witness, originals = self._hub_flat_case()
        with patch.object(F, '_nr_read_paper_originals', side_effect=(F.WAIT_NR_JOINT, originals)) as read:
            result = F._perform_nr_signal_replay(self.root, self.payload, self.rule)
            self.assertEqual(result['status'], 'INCOMPLETE')
            read.assert_not_called()
            self.close_and_receive()
            parent = self.hub.ack
            self.assertIsNone(F.advance_bar_replay(self.root, python='unused', clock=self.after))
            self.assertFalse((self.work/'decision.json').exists())
            self.assertEqual(self.hub.ack, parent)
            self.assertEqual(F.advance_bar_replay(self.root, python='unused', clock=self.after), 'PROGRESS')
            self.assertEqual(read.call_args.args[-1], witness)
            self.assertEqual(S.load(self.work/'decision.json')['status'], 'MATCH')
            self.assertEqual(F.advance_bar_replay(self.root, python='unused', clock=self.after), None)
            self.assertEqual(read.call_count, 2)
            self.assertEqual(self.hub.ack, parent)

    def test_default_reader_persists_absent_or_inaccessible_closed_original(self):
        from producer import paper_forward_comparison as paper
        _, witness, _ = self._hub_flat_case()
        self.close_and_receive()
        reception, = S.load(self.consumed)['receptions'].values()

        class InaccessiblePath(type(self.root)):
            def stat(self, *args, **kwargs):
                raise PermissionError('isolated denied read')

        absent = self.root/'unused_paper_mount'
        denied = InaccessiblePath(absent)
        peer = dict(pair=self.peer,flags=[0,0],analysis_sha256='4'*64)
        with patch.object(F, '_nr_request_peer', return_value=peer):
            for root, reason in (
                (absent, 'NR_PAPER_SLOT_CLOSED_ORIGINAL_MISSING'),
                (denied, 'NR_PAPER_SLOT_CLOSED_ORIGINAL_ACCESS_DENIED'),
            ):
                with self.subTest(reason=reason), patch.object(paper, 'PAPER_SHARED_STATE', root):
                    result = F._perform_bar_replay(self.root,reception,self.rule,self.work,'unused')
                    self.assertEqual(result['flat_entry_account_v1'],witness)
                    self.assertEqual(result['joint_input_gap'],reason)
                    self.assertEqual(result['status'],'INCOMPLETE')
            with patch.object(paper, 'PAPER_SHARED_STATE', denied):
                ack = self.hub.ack
                self.assertEqual(F.advance_bar_replay(self.root,python='unused',clock=self.after),'PROGRESS')
                decision = S.load(self.work/'decision.json')
                self.assertEqual(decision['joint_input_gap'],'NR_PAPER_SLOT_CLOSED_ORIGINAL_ACCESS_DENIED')
                self.assertEqual(decision['economic_qualification'],'NOT_GRANTED')
                self.assertEqual(self.hub.ack,ack)

    def test_frozen_engine_must_match_manifest_pinned_evidence(self):
        F._nr_replay_source(self.root, self.rule)
        invalid = dict(self.rule, engine='2026.11')
        with self.assertRaisesRegex(ValueError, 'feedback_nr_engine_evidence_changed'):
            F._nr_replay_source(self.root, invalid)

    def test_bound_engine_reads_its_own_readonly_paper_volume(self):
        import os
        from producer import paper_forward_comparison as paper
        shared, trial = self.root/'old', self.root/'new'
        shared.mkdir()
        trial.mkdir()
        peer = dict(pair=self.peer, flags=[0,0], analysis_sha256='4'*64)
        request = F._entry_request_evidence(self.payload)['requests'][0]
        body = json.loads(request['body'])
        package = self.payload['event']['package_sha256']
        with patch.object(F, '_nr_request_peer', return_value=peer), \
                patch.object(paper, 'PAPER_SHARED_STATE', shared), \
                patch.object(paper, 'PAPER_EXPERIMENT_STATE', trial), \
                patch.object(os, 'statvfs', return_value=SimpleNamespace(f_flag=os.ST_RDONLY)), \
                patch.object(paper, 'read_retained_paper_slot', side_effect=RuntimeError('archive_read_boundary')) as read:
            for engine, volume in (('2026.10', shared), ('2026.11', trial)):
                with self.subTest(engine=engine), self.assertRaisesRegex(RuntimeError, 'archive_read_boundary'):
                    F._nr_read_paper_originals(self.payload, dict(self.rule, engine=engine), None, None)
                read.assert_called_once_with(volume/package, run_id=self.rule['shadow_arm']['run_id'],
                    public_config_sha256=self.rule['shadow_arm']['public_config_sha256'], package_sha256=package,
                    pair=body['pair'], signal_at=body['signal_at'], owner=0, engine_version=engine)
                read.reset_mock()

    def test_default_reader_distinguishes_active_live_peer_from_absent_peer(self):
        self._hub_flat_case()
        self.close_and_receive()
        reception, = S.load(self.consumed)['receptions'].values()
        active = dict(pair=self.peer, flags=[0, 1], analysis_sha256='4'*64)
        for peer, gap in ((None, 'NR_LIVE_PEER_NO_SIGNAL_ORIGINAL_MISSING'),
                          (active, 'NR_LIVE_ACTIVE_PEER_REQUIRES_BOUND_OUTCOME')):
            with self.subTest(gap=gap), patch.object(F, '_nr_request_peer', return_value=peer):
                result = F._perform_bar_replay(self.root, reception, self.rule, self.work, 'unused')
                self.assertEqual(result['joint_input_gap'], gap, result)
                self.assertEqual((result['status'], result['joint_state']), ('INCOMPLETE', 'UNKNOWN'))
                self.assertEqual(result['economic_qualification'], 'NOT_GRANTED')
                self.assertFalse(result['counts_as_OOS'])
        self.assertEqual(self.hub.ack, 1)

    def test_empty_projection_cannot_replace_bound_position_or_order_originals(self):
        originals = self.shadow_originals()
        for name, field in [('observed_account','positions'), ('observed_account','open_orders'),
                            ('shadow_account','open_trade_ids'), ('shadow_account','open_order_ids')]:
            with self.subTest(name=name, field=field):
                fact = json.loads(originals[name])
                (fact['venue'] if name == 'observed_account' else fact)[field] = [1]
                changed = dict(originals, **{name:S.canonical(fact)})
                out = F._perform_nr_signal_replay(self.root,self.payload,self.rule,joint_reader=lambda *_:changed)
                self.assertEqual(out['status'],'INCOMPLETE',out)
                self.assertIn('ACCOUNT_PIN',out['joint_input_gap'])
        # Even a valid pin proves the opposite when the account original actually contains a position.
        self.order,self.plan,self.refusal = self.replay_opportunity(live_positions=[{'symbol':'SOLUSDT','positionAmt':'1'}])
        self.attach_accepted(self.plan)
        nonflat = self.shadow_originals()
        self.assertEqual(S.digest(nonflat['observed_account']), self.plan['source_sha256'])
        self.assertEqual(json.loads(nonflat['observed_opportunity'])['account']['open_positions'], [])
        out = F._perform_nr_signal_replay(self.root,self.payload,self.rule,joint_reader=lambda *_:nonflat)
        self.assertEqual((out['status'],out['joint_input_gap']), ('INCOMPLETE','NR_JOINT_LIVE_ACCOUNT_ORIGINAL'))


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

    def test_wallet_difference_retains_same_quantity_cost_without_counting_a_joint_sample(self):
        self.prepare_inactive_peer()
        self.close_and_receive()
        originals = self.shadow_originals(exit_quote='101.1', no_signal=True, paper_balance='100.00000001')
        self.assertEqual(F.advance_bar_replay(self.root, python='unused', clock=self.after,
                                              nr_joint_reader=lambda *_: originals), 'PROGRESS')
        outcome = S.load(self.work / 'decision.json')
        self.assertEqual(outcome['status'], 'INCOMPLETE')
        self.assertEqual(outcome['joint_state'], 'UNKNOWN')
        self.assertEqual(outcome['joint_input_gap'], 'NR_JOINT_INCOMPARABLE_STARTING_CONDITIONS')
        self.assertEqual(outcome['joint_contract_differences'], ['equity', 'available_balance'])
        self.assertEqual(F.replay_sample_counts(self.root, self.f.package),
                         dict(completed=0, matched=0, paused=False))
        self.assertFalse(outcome['counts_as_OOS'])
        self.assertFalse(outcome['G2_improvement'])
        self.assertNotIn('observed_net_stake', outcome)
        self.assertEqual(self.frozen_bytes, (self.rule_path.read_bytes(), self.consumed.read_bytes()))
        costs = outcome['paired_execution_cost']
        self.assertEqual(costs['scope'], 'SAME_SIGNAL_SAME_QUANTITY_EXECUTION_ONLY')
        self.assertEqual(Decimal(costs['quantity']), Decimal(self.order['amount']))
        self.assertEqual(Decimal(costs['live_usdt']['net_profit']), Decimal(self.execution['net_profit']))
        self.assertEqual(Decimal(costs['live_minus_paper_usdt']['net_profit']),
                         Decimal(costs['live_usdt']['net_profit']) - Decimal(costs['paper_usdt']['net_profit']))
        self.assertEqual(costs['original_sha256']['shadow_account'], S.digest(originals['shadow_account']))
        self.assertNotIn('equity', costs)

        unequal = self.shadow_originals(no_signal=True, paper_balance='200')
        unequal_result = F._perform_nr_signal_replay(self.root, self.payload, self.rule,
                                                    joint_reader=lambda *_: unequal)
        self.assertEqual(unequal_result['joint_contract_differences'], ['equity', 'available_balance'])
        self.assertNotIn('paired_execution_cost', unequal_result)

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
        for account_minute, fill_minute in ((4, 14.05), (14.06, 14.05), (15, 15)):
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

    def test_malformed_optional_shadow_timestamp_does_not_starve_the_next_round(self):
        self.close_and_receive()
        originals = self.shadow_originals()
        shadow = json.loads(originals['shadow_round'])
        shadow['round_execution']['opened_at'] = None
        originals['shadow_round'] = S.canonical(shadow)
        F.advance_bar_replay(self.root, python='unused', clock=self.after,
                             nr_joint_reader=lambda *_: originals)
        first = S.load(self.work / 'decision.json')
        self.assertEqual(first['status'], 'INCOMPLETE')
        self.assertIn('joint_input_gap', first)

        second = copy.deepcopy(self.payload)
        event = second['event']
        event['sequence'] = event['trade_id'] = 2
        event['event_id'] = 'round-' + S.digest(dict(run_id=event['run_id'], event_type='ROUND_CLOSED', sequence=2))
        second['round_execution'].update(trade_id=2, event_id=event['event_id'])
        for leg, fill in zip(('entry','exit'), second['round_execution']['fills']):
            oid = str(int(fill['order_id']) + 100)
            event[leg+'_order_ids'] = [oid]
            event[leg+'_order_id'] = fill['order_id'] = oid
        nr.attach(second, [nr.original(second, position_plan=self.plan, order_plan=self.order,
                                       signal_at=nr.stamp(14), fee_rate=self.order['fee_rate'])])
        self.hub.events.append(dict(sequence=2, payload=second))
        nr.cycle(self.root, self.f.key, self.hub)
        self.assertEqual(F.transport_cursor(self.root)['remote_ack_cursor'], 2)
        self.assertEqual(F.advance_bar_replay(self.root, python='unused', clock=self.after + 120), 'PROGRESS')
        path = self.root / 'state/feedback_replays' / F._replay_key(second) / 'decision.json'
        self.assertEqual(S.load(path)['transport_sequence'], 2)
        self.assertEqual(S.load(self.work / 'decision.json'), first)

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
