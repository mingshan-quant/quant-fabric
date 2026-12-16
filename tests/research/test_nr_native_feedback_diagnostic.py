"""Prospective signed TEST feedback through the original native journal/slot."""
import copy
from datetime import datetime
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.request import Request

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'core/producer'),str(ROOT/'producer'),str(ROOT/'tests')]
import consume_feedback as Feedback
import supply_core as S
import loop as L
from producer import freqai_research as F
from tests.research import test_nr_feedback_replay as replay
from tests import test_freqai_research as fixtures


class NativeDiagnostic(unittest.TestCase):
    def setUp(self):
        f=replay.NRReplay();f.setUp();self.addCleanup(f.doCleanups)
        self.f=f;self.root=f.root

    def receive(self,*,legacy=False,unknown_cost=False,inconsistent=False,partial_exit=False):
        self.f.publish()
        path=Feedback._bar_rule_path(self.root,self.f.package)
        if legacy:
            rule=S.load(path);rule.pop('diagnostic_followup');S.atomic(path,rule)
        self.rule_before=path.read_bytes()
        payload,context=self.f.event()
        if inconsistent:
            context['prediction']+=.1;self.f.attach_context(payload,context)
        execution=payload['round_execution']
        for fill in execution['fills']:
            fill.update(price='100'if fill['leg']=='ENTRY'else'101',quantity='1')
        execution['fees']={leg:dict(amount='.1',currency='USDT')for leg in ('open','close')}
        execution.update(funding_fees='UNKNOWN'if unknown_cost else'-.05',net_profit='UNKNOWN'if unknown_cost else'.75')
        if partial_exit:
            event=payload['event']
            first_exit,=event['exit_order_ids']
            last_exit='dry_run_partial_remainder'
            event['exit_order_ids']=[first_exit,last_exit]
            event['exit_order_id']=last_exit
            execution['fills'][1].update(quantity='.4')
            execution['fills'].append(dict(leg='EXIT',order_id=last_exit,price='101',quantity='.6'))
            execution['fees']['open']['amount']='.08'
            execution['fees']['close']['amount']='.03232'
            execution['net_profit']='.7892'
        replay.cycle(self.root,self.f.key,replay.Hub(self.f.key,[dict(sequence=1,payload=payload)]))
        # The shared prepare fixture freezes its registration clock at minute12;
        # this completed round closes at74.05, so replay occurs strictly after it.
        replay_clock=datetime.fromisoformat(replay.stamp(74.4)).timestamp()
        self.assertEqual(Feedback.advance_bar_replay(self.root,python='unused',clock=replay_clock),'PROGRESS')
        self.payload=payload;self.work=self.root/'state/feedback_replays'/Feedback._replay_key(payload)
        self.originals={p:p.read_bytes()for p in [path,self.work/'decision.json']}
        self.cursor_before=copy.deepcopy(Feedback.transport_cursor(self.root))

    def rows(self):
        path=self.root/'records/qfthin_research.jsonl'
        return list(S.journal_rows(path))if path.exists()else[]

    def native(self,pause=False):
        with patch.object(S,'control',return_value=dict(pause_new=pause)), \
                patch.object(L,'guardrails',return_value=dict(ok=True)):
            return L._native_registered_evaluation(self.root)

    def test_prospective_feedback_reaches_native_decision_without_economic_match_or_duplicates(self):
        self.receive()
        self.assertFalse(Feedback.native_followup_requests(self.root))
        self.assertEqual(self.native(),'PROGRESS')
        rows=self.rows();self.assertEqual([r['result']['state']for r in rows],['READY','RUNNING','RESULT','DECIDED'])
        parent=rows[0]['result']['spec']['parent_feedback']
        self.assertEqual(parent['event_id'],self.payload['event']['event_id'])
        self.assertEqual(parent['round_identity'],Feedback._replay_key(self.payload))
        self.assertTrue(all(r['result']['parent_feedback']==parent for r in rows[1:]))
        output=rows[2]['result']['output']
        self.assertEqual([output[k]for k in ('gross_fill_pnl','paid_fees','funding','derived_net','reported_net','net_arithmetic_residual')],
                         ['1','0.2','-0.05','0.75','0.75','0.00'])
        self.assertEqual(rows[-1]['result']['decision']['action'],'NO_CHANGE')
        self.assertEqual(rows[-1]['result']['decision']['economic_qualification'],'NOT_GRANTED')
        self.assertEqual((output['joint_state'],output['new_alpha'],output['fits']),('UNKNOWN',0,0))
        spec=copy.deepcopy(rows[0]['result']['spec']);spec['source_sha256']='0'*64
        self.assertEqual(F._offline_spec_key(spec),F._offline_spec_key(rows[0]['result']['spec']))
        before=S.canonical(rows)
        self.native();self.assertIsNone(F.register_nr_feedback_diagnostic(self.root))
        self.assertEqual(S.canonical(self.rows()),before)
        self.assertEqual(Feedback.transport_cursor(self.root),self.cursor_before)
        self.assertEqual({p:p.read_bytes()for p in self.originals},self.originals)
        self.assertEqual(Feedback.replay_sample_counts(self.root,self.f.package)['completed'],0)

    def test_partial_paper_exit_does_not_count_first_order_fee_as_the_total(self):
        self.receive(partial_exit=True)
        self.assertEqual(self.native(),'PROGRESS')
        output=self.rows()[2]['result']['output']
        self.assertEqual((output['paid_fees'],output['derived_net'],output['net_arithmetic_residual']),
                         ('UNKNOWN','UNKNOWN','UNKNOWN'))
        self.assertEqual((output['gross_fill_pnl'],output['reported_net']),('1.0','0.7892'))
        self.assertEqual(output['fee_basis'],'NATIVE_DRYRUN_RECORDED_COST_NOT_EXCHANGE_CASH_FEE')
        self.assertIn('NATIVE_MULTI_ORDER_FEE_TOTAL_UNVERIFIED',output['gaps'])
        self.assertEqual(Feedback.transport_cursor(self.root),self.cursor_before)

    def test_legacy_rule_and_already_visible_outbox_are_not_redeclared(self):
        self.receive(legacy=True)
        self.assertIsNone(F.register_nr_feedback_diagnostic(self.root))
        self.f.publish()
        self.assertEqual(Feedback._bar_rule_path(self.root,self.f.package).read_bytes(),self.rule_before)
        self.assertFalse(self.rows())

    def test_known_conditional_mismatch_is_diagnostic_and_missing_costs_stay_unknown(self):
        self.receive(inconsistent=True,unknown_cost=True)
        self.assertEqual(self.native(),'PROGRESS')
        result=self.rows()[-2]['result']['output']
        self.assertEqual(result['signal_comparison'],'INCONSISTENT')
        self.assertEqual((result['funding'],result['derived_net'],result['reported_net']),('UNKNOWN',)*3)
        self.assertEqual(result['gaps'],['FUNDING','NET_PROFIT'])
        decision = self.rows()[-1]['result']['decision']
        self.assertEqual(decision['action'], F.NR_RECHECK_ACTION)
        self.assertEqual(decision['joint_state'], 'UNKNOWN')
        self.assertEqual(decision['economic_qualification'], 'NOT_GRANTED')

    def test_pause_shared_slot_and_unknown_running_do_not_reclaim_or_duplicate(self):
        self.receive()
        self.native(pause=True);self.assertFalse(self.rows())
        with S.lock(self.root/'state/.core-research.lock',wait=False):
            self.assertIsNone(F.register_nr_feedback_diagnostic(self.root))
        self.assertFalse(self.rows())
        F.register_nr_feedback_diagnostic(self.root);real=F.append_trial
        def interrupted(root,name,value,**kw):
            if value['state']=='RESULT':raise OSError('synthetic after evaluator before durable result')
            return real(root,name,value,**kw)
        name=self.rows()[0]['experiment_id']
        with patch.object(F,'append_trial',side_effect=interrupted),self.assertRaises(OSError):
            F.run_registered_batch(self.root,[name])
        self.assertEqual(self.rows()[-1]['result']['state'],'RUNNING');before=self.rows()
        self.native();self.assertEqual(self.rows(),before)

    def test_parent_tamper_or_missing_original_isolated_and_never_changes_ack(self):
        self.receive();registration=F.register_nr_feedback_diagnostic(self.root)
        spec=registration['result']['spec'];parent=spec['parent_feedback']
        for field,value in [('event_id','other'),('payload_sha256','0'*64),('round_identity','0'*64),
                            ('decision_sha256','0'*64),('pair','OTHER/USDT:USDT')]:
            with self.subTest(field=field):
                changed=dict(parent,**{field:value})
                with self.assertRaisesRegex(ValueError,'nr_diagnostic_parent_changed'):
                    Feedback.nr_diagnostic_context(self.root,changed)
        path=self.root/parent['parent_source_ref']['path'];raw=path.read_bytes();path.unlink()
        try:
            errors=[];self.assertFalse(Feedback._replay_followup_requests(self.root,nr_diagnostic=True,errors=errors))
            self.assertTrue(errors)
            self.assertIsNone(F.next_registered_evaluation(self.root))
        finally:path.write_bytes(raw)
        self.assertEqual(Feedback.transport_cursor(self.root),self.cursor_before)

    def test_same_trade_detail_or_changed_source_never_registers_a_second_child(self):
        self.receive()
        parents=Feedback._replay_followup_requests(self.root,nr_diagnostic=True)
        self.assertEqual(len(parents),1)
        detail=dict(parents[0],event_id='detail-of-same-trade')
        with patch.object(Feedback,'_replay_followup_requests',return_value=parents+[detail]):
            first=F.register_nr_feedback_diagnostic(self.root)
            self.assertIsNone(F.register_nr_feedback_diagnostic(self.root))
        self.assertEqual(len(self.rows()),1)
        self.assertEqual(first['result']['spec']['parent_feedback'],parents[0])

    def test_bad_parent_does_not_hide_independent_ready_work(self):
        self.receive();first=F.register_nr_feedback_diagnostic(self.root)
        path=self.work/'decision.json';path.write_bytes(path.read_bytes()+b' ')
        f=fixtures.OfflineBatch();f.setUp();self.addCleanup(f.doCleanups)
        F.append_trial(self.root,'independent',dict(kind=F.OFFLINE_BATCH_KIND,state='READY',spec=f.spec()))
        self.assertEqual(self.native(),'PROGRESS')
        self.assertEqual(self.rows()[-1]['experiment_id'],'independent')
        self.assertEqual(self.rows()[-1]['result']['state'],'DECIDED')
        self.assertEqual([r['result']['state']for r in self.rows()if r['experiment_id']==first['experiment_id']],['READY'])
        self.assertEqual(Feedback.transport_cursor(self.root),self.cursor_before)

    def test_durable_result_decides_under_pause_without_reexecution_and_keeps_parent(self):
        self.receive();first=F.register_nr_feedback_diagnostic(self.root);real=F.append_trial
        def interrupted(root,name,value,**kw):
            if value['state']=='DECIDED':raise OSError('synthetic durable result before decision')
            return real(root,name,value,**kw)
        with patch.object(F,'append_trial',side_effect=interrupted),self.assertRaises(OSError):
            F.run_registered_batch(self.root,[first['experiment_id']])
        self.assertEqual(self.rows()[-1]['result']['state'],'RESULT')
        with patch.object(F,'_offline_evaluate',side_effect=AssertionError('must reuse durable result')):
            self.assertEqual(self.native(pause=True),'PROGRESS')
        self.assertEqual(self.rows()[-1]['result']['parent_feedback'],first['result']['spec']['parent_feedback'])
        self.assertEqual(self.rows()[-1]['result']['state'],'DECIDED')

    def test_local_disposition_without_confirmed_hub_ack_cannot_create_a_child(self):
        self.f.publish();payload,_=self.f.event();entry=dict(sequence=1,payload=payload)
        page=dict(schema_version=1,producer_id='research-01',after_cursor=0,next_cursor=1,
            events=[entry],has_more=False,ack_cursor=0,ack_allowed=True,deletion_enabled=False,
            unacknowledged_retention_days_at_least=7)
        Feedback.receive_transport_page(self.root,S.canonical(page),0)
        clock=datetime.fromisoformat(replay.stamp(74.4)).timestamp()
        self.assertIsNone(Feedback.advance_bar_replay(self.root,python='unused',clock=clock))
        self.assertIsNone(F.register_nr_feedback_diagnostic(self.root));self.assertFalse(self.rows())
        raw=Feedback.transport_ack_request(self.root,self.f.key)
        hub=replay.Hub(self.f.key,[entry])
        receipt=hub.open(Request(replay.IO.HUB+'/api/research/feedback/ack',data=raw,method='POST')).read(16001)
        Feedback.confirm_transport_ack(self.root,receipt)
        self.assertEqual(Feedback.advance_bar_replay(self.root,python='unused',clock=clock),'PROGRESS')
        registration=F.register_nr_feedback_diagnostic(self.root)
        parent=registration['result']['spec']['parent_feedback']
        self.assertIn('acknowledgement',parent)
        with patch.object(Feedback,'_transport_state',side_effect=AssertionError('must use pinned first ACK')):
            Feedback.nr_diagnostic_context(self.root,parent)


if __name__=='__main__':unittest.main()
