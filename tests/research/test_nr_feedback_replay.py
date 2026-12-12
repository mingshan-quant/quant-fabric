"""Real unsigned prepare/pack and inert signed feedback, never venue/order calls."""
import copy
from datetime import datetime
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'core/producer'),str(ROOT/'producer'),str(ROOT/'tests')]
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import consume_feedback as F
import forward_paper_prepare as P
import pack_new
import refresh_hub_status as IO
import supply_core as S
from tests import test_forward_paper_prepare as prepare_fixture
from tests.test_forward_paper_eligibility import stamp
from tests.test_feedback_entry_input_consumer import attach,original
from tests.test_r55_frozen_feedback_decision import events,cycle
from tests.test_r55_feedback_native_mini import Hub


class NRReplay(unittest.TestCase):
    def setUp(self):
        fixture=prepare_fixture.ForwardPrepare();fixture.setUp();self.addCleanup(fixture.doCleanups)
        self.addCleanup(patch.stopall);self.fixture=fixture;self.root=fixture.root
        self.key=Ed25519PrivateKey.generate()
        S.atomic(self.root/'handoff/HANDOFF.json',dict(producer_id='research-01',
            public_key=IO.C.public_key_hex(self.key.public_key())))
        inputs={k:str(v)if isinstance(v,Path)else v for k,v in fixture.f.args.items()}
        S.atomic(self.root/'config/forward_prepare.json',dict(analysis_path=str(fixture.analysis_path),
            eligibility_inputs=inputs,model_selection=fixture.selection,
            commission_observations=fixture.costs,package_version='TEST_NR_REPLAY'))
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):return P.E._time(stamp(12))
        self.addCleanup(patch.stopall)
        patch.object(pack_new,'datetime',Clock).start()

    def after_close_clock(self):
        after_close = datetime.fromisoformat(stamp(76))

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return after_close.astimezone(tz) if tz else after_close.replace(tzinfo=None)

        self.addCleanup(patch.stopall)
        patch.object(P.G.F, 'datetime', Clock).start()
        patch.object(S, 'now', return_value=after_close.isoformat()).start()
        return after_close.timestamp()

    def commission_packet(self, observed, until, rate='.0008'):
        import base64
        path,_=self.fixture.current_commission(stamp(observed),stamp(until))
        doc=json.loads(path.read_bytes())
        doc.update(schema_version=1,producer_id='research-01',account_scope=['LIVE','binance','SYNTHETIC'],
            reader_source_commit='5'*40,valid_until=stamp(until).replace('+00:00','Z'))
        for ref in doc['original_sources']:
            body=json.loads(base64.b64decode(ref['body_base64']));body['takerCommissionRate']=rate
            raw=S.canonical(body);ref.update(received_at=stamp(observed).replace('+00:00','Z'),
                bytes=len(raw),sha256=S.digest(raw),body_base64=base64.b64encode(raw).decode())
        path.write_bytes(S.canonical(doc));return path

    def publish(self, runtime=False, *, shadow_provider=None):
        if runtime:
            path=self.commission_packet(10,13)
            costs=P.execution_commission_projection(path.read_bytes(),self.fixture.costs,
                producer='research-01',account_scope=['LIVE','binance','SYNTHETIC'],
                reader_source_commit='5'*40,at=stamp(12))
            cfg=S.load(self.root/'config/forward_prepare.json')
            cfg.update(execution_commission_path=str(path),commission_observations=costs,runtime_commission=True)
            S.atomic(self.root/'config/forward_prepare.json',cfg)
        result=IO.native_prepare_forward_paper(self.root,signer=self.key,shadow_provider=shadow_provider)
        self.assertEqual(result['state'],'FORWARD_PACKAGE_QUEUED',result)
        self.row=S.load(self.root/'outbox'/(result['package_id']+'.queued'))
        self.package=self.row['manifest_sha256']
        self.rule=F._bar_replay_rule(self.root,self.package)
        return result

    def event(self):
        payload=events(1,pair=self.rule['pair'])[0]['payload'];event=payload['event']
        event.update(package_sha256=self.package,strategy_class=self.rule['strategy_class'],
            closed_at=stamp(74.05),observed_at=stamp(74.3))
        execution=payload['round_execution']
        execution.update(package_sha256=self.package,opened_at=stamp(14.05),closed_at=stamp(74.05),
            holding_seconds='3600',timeframe_minutes=1,direction='LONG')
        _,frozen=F._nr_replay_source(self.root,self.rule);pair=event['pair']
        model=frozen['FROZEN_EXPORTS'][pair];values=[0.0]*7
        import numpy as np
        prediction=float(P.G.F.affine_predict(model,np.asarray([values],dtype='float64'))[0,2])
        costs=copy.deepcopy(frozen['COMMISSION_OBSERVATIONS'][pair]['60'])
        for side in ('long','short'):costs[side]['funding_cost_rate']=0.0
        costs.update(funding_observed_at=stamp(14.01),funding_timestamp=stamp(200),
            funding_source_ref='Freqtrade.DataProvider.funding_rate:'+pair+':fundingTimestamp')
        context=dict(schema_version=1,pair=pair,model_version=model['model_version'],
            feature_columns=model['features'],feature_values=values,prediction_column='&-return_60m',
            prediction=prediction,do_predict=1,candle_open_at=stamp(13),candle_closed_at=stamp(14),
            decision_observed_at=stamp(14.01),entry_side='long',
            commission_funding_observation=costs,model_valid_until=frozen['MODEL_VALID_UNTIL'][pair])
        self.attach_context(payload,context)
        return payload,context

    def attach_context(self,payload,context,**fields):
        pair=payload['event']['pair'];raw=json.dumps(context,sort_keys=True,separators=(',',':'))
        plan=dict(side='long',signal_inputs={pair:dict(signal_context_json=raw,
            signal_context_sha256=S.digest(raw.encode()))})
        # The real bootstrap's slot is candle.date + timeframe, not wall time.
        request=original(payload,position_plan=plan,signal_at=stamp(14),**fields)
        attach(payload,[request]);return request

    def runtime_event(self, rate='.0008'):
        self.publish(runtime=True);payload,context=self.event()
        _,frozen=F._nr_replay_source(self.root,self.rule)
        # A new original provider packet, not a rewritten signed package.
        from executor import current_commission as Q
        path=self.commission_packet(13.5,20,rate)
        policy=frozen['EXECUTION_COMMISSION_READ'];pair=context['pair']
        quote=Q.quotes(path.read_bytes(),policy,at=stamp(14.01))[pair]
        quote['decided_at']=stamp(14.005).replace('+00:00','Z')
        costs=context['commission_funding_observation']
        costs.update(observed_at=quote['observed_at'],valid_until=quote['valid_until'],
            source_ref='CURRENT_ACCOUNT_COMMISSION#'+quote['source_sha256'])
        for side in('long','short'):costs[side].update(entry_fee_rate=float(quote['fee_rate']),exit_fee_rate=float(quote['fee_rate']))
        return payload,context,quote

    def test_actual_publish_registers_before_outbox_and_recovers_without_refreezing(self):
        prior=pack_new.S.atomic
        def visible(path,value):
            if Path(path).parent.name=='outbox':
                self.assertTrue(F._bar_rule_path(self.root,value['manifest_sha256']).exists())
            return prior(path,value)
        with patch.object(pack_new.S,'atomic',side_effect=visible):result=self.publish()
        self.assertEqual(result['replay_registration']['status'],'REGISTERED')
        raw=F._bar_rule_path(self.root,self.package).read_bytes()
        queued=(self.root/'outbox'/(result['package_id']+'.queued')).read_bytes()
        second=self.publish();self.assertTrue(second['replay_registration']['reused'])
        self.assertEqual(F._bar_rule_path(self.root,self.package).read_bytes(),raw)
        self.assertEqual((self.root/'outbox'/(result['package_id']+'.queued')).read_bytes(),queued)
        marker=self.root/self.rule['prepared_ref']['path']
        self.assertNotIn('before_outbox',S.load(marker)['publish_kwargs'])
        self.assertEqual(len(self.rule['execution_pairs']),2)

    def test_existing_outbox_is_not_retroactively_registered_or_blocked(self):
        self.publish();F._bar_rule_path(self.root,self.package).unlink()
        prior=(self.root/'outbox'/(self.row['package_id']+'.queued')).read_bytes()
        result=IO.native_prepare_forward_paper(self.root,signer=self.key)
        self.assertEqual(result['state'],'FORWARD_PACKAGE_QUEUED',result)
        self.assertEqual(result['replay_registration']['reason'],'EXISTING_OUTBOX_NOT_RETROACTIVE')
        self.assertFalse(F._bar_rule_path(self.root,self.package).exists())
        self.assertEqual((self.root/'outbox'/(self.row['package_id']+'.queued')).read_bytes(),prior)

    def test_invalid_prospective_arm_leaves_no_signed_package_and_can_resume(self):
        manifests = []

        def invalid(raw_manifest, manifest_sha256):
            manifests.append((raw_manifest, manifest_sha256))
            self.assertNotIn('signature', json.loads(raw_manifest))
            return dict(run_id='contains a space', public_config_sha256='a'*64)

        result = IO.native_prepare_forward_paper(self.root, signer=self.key, shadow_provider=invalid)
        self.assertEqual((result['state'], result['missing']), ('NEEDS_EVIDENCE', ['ValueError']))
        package_id = result['package_id']
        pending = self.root/'freeze'/'forward_signing'/(package_id+'.json')
        self.assertIsNone(S.load(pending)['shadow_arm'])
        self.assertFalse((self.root/'packages'/package_id).exists())
        self.assertFalse((self.root/'outbox'/(package_id+'.queued')).exists())

        arm = dict(run_id='isolated-shadow-run', public_config_sha256='a'*64)

        def ready(raw_manifest, manifest_sha256):
            self.assertEqual((raw_manifest, manifest_sha256), manifests[0])
            return arm

        self.publish(shadow_provider=ready)
        self.assertEqual(self.package, manifests[0][1])
        self.assertEqual(self.rule['comparison_scope'], F.NR_TWO_PAIR)
        self.assertEqual(self.rule['shadow_arm'], arm)

    def test_real_frozen_numerics_do_not_claim_whole_round_match_or_followup(self):
        self.publish();payload,_=self.event();before=S.canonical(payload)
        result=F._perform_nr_signal_replay(self.root,payload,self.rule)
        self.assertEqual((result['status'],result['signal_comparison']),('INCOMPLETE','CONSISTENT'),result)
        self.assertEqual(result['reason'],'NR_JOINT_EXECUTION_STATE_UNKNOWN')
        self.assertEqual(S.canonical(payload),before)
        self.assertFalse(result['counts_as_OOS'])
        self.assertEqual(F.replay_sample_counts(self.root,self.package)['completed'],0)

    def test_recorded_prediction_difference_is_conditional_not_a_whole_round_mismatch(self):
        self.publish();payload,context=self.event();context['prediction']+=.1
        self.attach_context(payload,context)
        result=F._perform_nr_signal_replay(self.root,payload,self.rule)
        self.assertEqual((result['status'],result['signal_comparison']),('INCOMPLETE','INCONSISTENT'),result)
        self.assertFalse(result['signal_checks'][0]['prediction_consistent'])
        hub = Hub(self.key, [dict(sequence=1, payload=payload)])
        cycle(self.root, self.key, hub)
        self.assertEqual(F.advance_bar_replay(self.root, python='unused', clock=self.after_close_clock()), 'PROGRESS')
        replay = self.root/'state/feedback_replays'/F._replay_key(payload)/'decision.json'
        original = replay.read_bytes()
        original_feedback = (self.root/'state/feedback_consumed.json').read_bytes()
        evaluator = P.G.F
        first = evaluator.register_nr_feedback_diagnostic(self.root)
        report = evaluator.run_registered_batch(self.root, [first['experiment_id']])
        parent_id = report['experiments'][0]['record_id']
        journal = self.root/'records/qfthin_research.jsonl'
        self.assertEqual(json.loads(journal.read_bytes().splitlines()[-1])['result']['decision']['action'],
                         evaluator.NR_RECHECK_ACTION)

        parent = first['result']['spec']['parent_feedback']
        damaged = dict(parent, round_identity='0'*64)
        name = 'nr_feedback_' + evaluator.digest([evaluator.NR_ROUND_DIAGNOSTIC, damaged['round_identity']])
        from tests.test_freqai_research import legacy_offline_ready
        legacy_offline_ready(self.root, name, {})
        original_rows = journal.read_bytes().splitlines()
        observations = []
        with patch.object(F, '_replay_followup_requests', return_value=[damaged, parent]):
            child = evaluator.register_nr_feedback_diagnostic(self.root, observations=observations)
        self.assertEqual([item['state'] for item in observations], ['INSPECT_PARENT'])
        self.assertEqual(child['result']['state'], 'READY')
        self.assertEqual(child['result']['spec']['recheck_of'], parent_id)
        selected = evaluator.next_registered_evaluation(self.root)
        self.assertEqual(selected['experiment_id'], child['experiment_id'])
        self.assertEqual(selected['parent_decision_record_id'], parent_id)
        self.assertIsNone(evaluator.register_nr_feedback_diagnostic(self.root))
        import loop as native_loop
        with patch.object(native_loop, 'guardrails', return_value={'ok': True}):
            self.assertEqual(native_loop._native_registered_evaluation(self.root), 'PROGRESS')
        rows = journal.read_bytes().splitlines()
        self.assertEqual(rows[:len(original_rows)], original_rows)
        child_rows = [json.loads(line)['result'] for line in rows[len(original_rows):]]
        self.assertEqual([v['state'] for v in child_rows], ['READY', 'RUNNING', 'RESULT', 'DECIDED'])
        self.assertEqual(child_rows[1]['parent_decision_record_id'], parent_id)
        self.assertEqual(child_rows[2]['output']['verification'], 'REPRODUCED')
        self.assertFalse(child_rows[2]['output']['counts_as_OOS'])
        self.assertEqual(child_rows[3]['decision']['action'], 'NO_CHANGE')
        self.assertEqual(child_rows[3]['decision']['signal_checks_sha256'],
                         child_rows[2]['output']['signal_checks_sha256'])
        self.assertIsNone(evaluator.register_nr_feedback_diagnostic(self.root))
        self.assertEqual((replay.read_bytes(), (self.root/'state/feedback_consumed.json').read_bytes()),
                         (original, original_feedback))
        self.assertEqual(F.transport_cursor(self.root)['remote_ack_cursor'], 1)

    def test_current_quote_replays_at_original_time_after_static_and_current_quotes_expire(self):
        payload,context,quote=self.runtime_event()
        self.attach_context(payload,context,commission_quote=quote,fee_rate=quote['fee_rate'])
        before=S.canonical(payload)
        result=F._perform_nr_signal_replay(self.root,payload,self.rule)
        self.assertEqual((result['status'],result['signal_comparison']),('INCOMPLETE','CONSISTENT'),result)
        self.assertEqual(result['reason'],'NR_JOINT_EXECUTION_STATE_UNKNOWN')
        self.assertFalse(result['counts_as_OOS']);self.assertEqual(S.canonical(payload),before)
        self.assertEqual(F.replay_sample_counts(self.root,self.package)['completed'],0)

    def test_runtime_quote_binding_time_rate_and_other_cost_changes_remain_unknown(self):
        payload,context,quote=self.runtime_event()
        cases=[dict(policy_sha256='0'*64),dict(source_sha256='f'*64),dict(pair='BTC/USDT:USDT'),
            dict(fee_rate='NaN'),dict(fee_rate='sNaN'),dict(fee_rate='Infinity'),dict(fee_rate='bad'),
            dict(fee_rate=True),dict(fee_rate='0.0009'),dict(schema_version=True),
            dict(valid_until=stamp(14.005).replace('+00:00','Z')),
            dict(decided_at=stamp(14.02).replace('+00:00','Z')),
            dict(decided_at=stamp(13.99).replace('+00:00','Z')),
            dict(observed_at=stamp(14.006).replace('+00:00','Z'))]
        for changes in cases:
            with self.subTest(changes=changes):
                q=dict(quote,**changes)
                self.attach_context(payload,context,commission_quote=q,fee_rate=quote['fee_rate'])
                result=F._perform_nr_signal_replay(self.root,payload,self.rule)
                self.assertEqual(result['signal_comparison'],'UNKNOWN',result)
        self.attach_context(payload,context,fee_rate=quote['fee_rate'])
        self.assertEqual(F._perform_nr_signal_replay(self.root,payload,self.rule)['signal_comparison'],'UNKNOWN')
        for change in [lambda c:c.update(source_ref='CURRENT_ACCOUNT_COMMISSION#'+'a'*64),
                lambda c:c.update(complete=False),lambda c:c['long'].update(funding_cost_rate=.01)]:
            changed=copy.deepcopy(context);change(changed['commission_funding_observation'])
            self.attach_context(payload,changed,commission_quote=quote,fee_rate=quote['fee_rate'])
            self.assertEqual(F._perform_nr_signal_replay(self.root,payload,self.rule)['signal_comparison'],'UNKNOWN')

    def test_current_fee_change_must_match_original_request_and_context(self):
        payload,context,quote=self.runtime_event(rate='.0006')
        self.attach_context(payload,context,commission_quote=quote,fee_rate=quote['fee_rate'])
        result=F._perform_nr_signal_replay(self.root,payload,self.rule)
        self.assertEqual(result['signal_comparison'],'CONSISTENT',result)
        self.attach_context(payload,context,commission_quote=quote,fee_rate='0.0005')
        self.assertEqual(F._perform_nr_signal_replay(self.root,payload,self.rule)['signal_comparison'],'UNKNOWN')

    def test_runtime_replay_keeps_durable_ACK_and_no_joint_followup(self):
        payload,context,quote=self.runtime_event()
        request=self.attach_context(payload,context,commission_quote=quote,fee_rate=quote['fee_rate'])
        peer,=[p for p in self.rule['execution_pairs'] if p!=context['pair']]
        from executor import current_commission as Q
        import numpy as np
        _,frozen=F._nr_replay_source(self.root,self.rule)
        peer_quote=Q.quotes(self.commission_packet(13.5,20,rate='.01').read_bytes(),
            frozen['EXECUTION_COMMISSION_READ'],at=stamp(14.01))[peer]
        peer_quote['decided_at']=quote['decided_at']
        peer_model=frozen['FROZEN_EXPORTS'][peer]
        peer_values=[0.0]*len(peer_model['features'])
        peer_values[2]=-.15  # The fixture's 60m affine output is zero here.
        prediction=float(P.G.F.affine_predict(peer_model,np.asarray([peer_values],dtype='float64'))[0,2])
        peer_context=dict(context,pair=peer,entry_side=None,model_version=peer_model['model_version'],
            feature_columns=peer_model['features'],feature_values=peer_values,prediction=prediction,
            model_valid_until=frozen['MODEL_VALID_UNTIL'][peer])
        costs=peer_context['commission_funding_observation']=copy.deepcopy(frozen['COMMISSION_OBSERVATIONS'][peer]['60'])
        costs.update(observed_at=peer_quote['observed_at'],valid_until=peer_quote['valid_until'],
            source_ref='CURRENT_ACCOUNT_COMMISSION#'+peer_quote['source_sha256'],
            funding_observed_at=context['decision_observed_at'],funding_timestamp=stamp(200),
            funding_source_ref=f'Freqtrade.DataProvider.funding_rate:{peer}:fundingTimestamp')
        for side in ('long','short'):
            costs[side].update(entry_fee_rate=.01,exit_fee_rate=.01,funding_cost_rate=0.0)
        self.assertEqual(P.G.F.signal_direction(prediction,1,costs,context['decision_observed_at']),0)
        raw=json.dumps(peer_context,sort_keys=True,separators=(',',':'))
        sidecar=dict(pair=peer,flags=[0,0],analysis_json=raw,analysis_sha256=S.digest(raw.encode()),
            quote_body=dict(commission_quote=peer_quote,fee_rate=peer_quote['fee_rate'],
                            signal_at=stamp(14).replace('+00:00','Z')))
        evidence=payload['round_execution']['entry_request_evidence']
        evidence['nr_peer_inputs']=[dict(body_sha256=request['body_sha256'],observation=S.canonical(sidecar).decode())]
        corrupted=copy.deepcopy(payload)
        corrupt=corrupted['round_execution']['entry_request_evidence']['nr_peer_inputs'][0]
        corrupt['observation']=S.canonical(dict(sidecar,analysis_sha256='1'*64)).decode()
        rejected=F._perform_nr_signal_replay(self.root,corrupted,self.rule)
        self.assertEqual(rejected['signal_checks'][0]['nr_peer_input'],{'status':'UNKNOWN_ORIGINAL_BINDING'})
        self.assertEqual(rejected['signal_comparison'],'CONSISTENT')
        for wrong in (dict(sidecar,quote_body=dict(sidecar['quote_body'],fee_rate='-1')),
                      dict(sidecar,analysis_json='x'*12000)):
            corrupt['observation']=S.canonical(wrong).decode()
            result=F._perform_nr_signal_replay(self.root,corrupted,self.rule)
            self.assertEqual(F._entry_request_evidence(corrupted)['status'],'AVAILABLE')
            self.assertEqual(result['signal_comparison'],'CONSISTENT')
            self.assertEqual(result['signal_checks'][0]['nr_peer_input'],{'status':'UNKNOWN_ORIGINAL_BINDING'})
        without_peer=copy.deepcopy(payload)
        without_peer['round_execution']['entry_request_evidence'].pop('nr_peer_inputs')
        self.assertTrue(F._same_transport_payload(payload,without_peer))
        self.assertFalse(F._same_transport_payload(payload,corrupted))
        cycle(self.root,self.key,Hub(self.key,[dict(sequence=1,payload=payload)]))
        prior=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json'))
        self.assertEqual(F.transport_cursor(self.root)['remote_ack_cursor'],1)
        self.assertEqual(F.advance_bar_replay(self.root,python='unused'),'PROGRESS')
        path=self.root/'state/feedback_replays'/F._replay_key(payload)/'decision.json'
        decision=path.read_bytes();result=S.load(path)
        self.assertEqual((result['status'],result['signal_comparison']),('INCOMPLETE','CONSISTENT'),result)
        self.assertEqual(result['signal_checks'][0]['nr_peer_input'],
                         dict(pair=peer,flags=[0,0],analysis_sha256=sidecar['analysis_sha256']))
        self.assertEqual(result['parent_feedback_id'],payload['event']['event_id'])
        self.assertFalse(F.native_followup_requests(self.root))
        self.assertIsNone(F.advance_bar_replay(self.root,python='unused'))
        self.assertEqual(path.read_bytes(),decision)
        self.assertEqual(S.load(self.root/'state/feedback_consumed.json'),prior)

    def test_real_bootstrap_closed_slot_allows_later_observation_before_fill(self):
        self.publish();payload,context=self.event()
        body=json.loads(payload['round_execution']['entry_request_evidence']['requests'][0]['body'])
        self.assertEqual(body['signal_at'],context['candle_closed_at'])
        self.assertGreater(context['decision_observed_at'],body['signal_at'])
        result=F._perform_nr_signal_replay(self.root,payload,self.rule)
        self.assertEqual(result['signal_comparison'],'CONSISTENT',result)
        context['decision_observed_at']=stamp(14.06)
        context['commission_funding_observation']['funding_observed_at']=stamp(14.06)
        self.attach_context(payload,context)
        result=F._perform_nr_signal_replay(self.root,payload,self.rule)
        self.assertEqual(result['signal_comparison'],'UNKNOWN',result)
        self.assertEqual(result['input_gap'],'NR_INPUT_AVAILABLE_TIME_UNKNOWN')

    def test_closed_slot_does_not_remove_one_bar_entry_boundary(self):
        self.publish();payload,_=self.event();execution=payload['round_execution']
        for opened,expected,gap in [(stamp(15),'CONSISTENT',None),
                                    (stamp(15.001),'UNKNOWN','NR_ENTRY_FILL_AFTER_REPLAY_WINDOW')]:
            execution['opened_at']=opened
            execution['holding_seconds']=str((datetime.fromisoformat(execution['closed_at'])-
                datetime.fromisoformat(opened)).total_seconds())
            result=F._perform_nr_signal_replay(self.root,payload,self.rule)
            self.assertEqual(result['signal_comparison'],expected,result)
            self.assertEqual(result.get('input_gap'),gap,result)
            self.assertEqual((result['status'],result['economic_qualification']),('INCOMPLETE','NOT_GRANTED'),result)

    def test_missing_hash_future_inputs_costs_and_context_remain_unknown(self):
        self.publish();payload,context=self.event()
        cases=[lambda c:c.update(feature_values=[True]*7),
               lambda c:c.update(candle_closed_at=stamp(13)),
               lambda c:c.update(decision_observed_at=stamp(15)),
               lambda c:c.update(model_version='different'),
               lambda c:c['commission_funding_observation'].update(funding_timestamp=stamp(20)),
               lambda c:c['commission_funding_observation']['long'].update(entry_fee_rate=.0)]
        for change in cases:
            with self.subTest(change=change):
                changed=copy.deepcopy(context);change(changed);self.attach_context(payload,changed)
                result=F._perform_nr_signal_replay(self.root,payload,self.rule)
                self.assertEqual((result['status'],result['signal_comparison']),('INCOMPLETE','UNKNOWN'),result)
        self.attach_context(payload,context)
        request=payload['round_execution']['entry_request_evidence']['requests'][0]
        body=json.loads(request['body']);body['position_plan']['signal_inputs'][payload['event']['pair']]['signal_context_sha256']='0'*64
        request['body']=json.dumps(body);request['body_sha256']=S.digest(request['body'].encode())
        result=F._perform_nr_signal_replay(self.root,payload,self.rule)
        self.assertEqual(result['signal_comparison'],'UNKNOWN')

    def test_existing_durable_feedback_loop_acks_before_incomplete_conditional_replay(self):
        self.publish();payload,_=self.event();hub=Hub(self.key,[dict(sequence=1,payload=payload)])
        # Original transport does no production publication/venue IO in this fixture.
        cycle(self.root,self.key,hub)
        saved=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json'))
        self.assertEqual(F.transport_cursor(self.root)['remote_ack_cursor'],1)
        self.assertEqual(next(iter(saved['successor_followups'].values()))['status'],'REPLAY_PENDING')
        self.assertEqual(F.advance_bar_replay(self.root,python='unused',clock=self.after_close_clock()),'PROGRESS')
        work=self.root/'state/feedback_replays'/F._replay_key(payload)
        result=S.load(work/'decision.json')
        self.assertEqual((result['status'],result['signal_comparison']),('INCOMPLETE','CONSISTENT'),result)
        self.assertEqual(result['parent_feedback_id'],payload['event']['event_id'])
        self.assertEqual(F.replay_sample_counts(self.root,self.package),dict(completed=0,matched=0,paused=False))
        self.assertFalse(F.native_followup_requests(self.root))
        self.assertIsNone(F.advance_bar_replay(self.root,python='unused'))
        self.assertEqual(S.load(self.root/'state/feedback_consumed.json'),saved)
        evaluator = P.G.F
        direct = evaluator.register_nr_feedback_diagnostic(self.root)
        evaluator.run_registered_batch(self.root, [direct['experiment_id']])
        self.assertIsNone(evaluator.register_nr_feedback_diagnostic(self.root))


if __name__=='__main__':unittest.main()
