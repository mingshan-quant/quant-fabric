"""Inert signed HTTP/journal/queue integration. No live trade or FT claim."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tests'),str(ROOT),str(ROOT/'core/producer'),str(ROOT/'producer')]
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import consume_feedback as F
import refresh_hub_status as IO
import supply_core as S
import result_delivery as D
import loop as L
from producer import runtime_context_v1 as R
from test_r55_feedback_native_mini import Hub,entry,CAP
from test_r55_feedback_delivery import native_execution
from executor.feedback_v1 import round_execution,native_bytes,rounds
import test_r55_node_research_config as configured_fixture


def comparison(root,*,eligible=True,family='trend',pair='BTC/USDT:USDT'):
    value={'schema_version':1,'rule':F.COMPARISON_RULE,'package_sha256':'a'*64,
      'producer_id':'research-01','family':family,'pair':pair,'strategy_class':'QFFrozenTest',
      'engine':'2026.10','timeframe_minutes':60,'direction':'LONG','minimum_comparable_rounds':30,
      'reference_result_sha256':'f'*64,'item':'1','baseline_economic_sufficient':eligible,
      'expected_net_direction':'POSITIVE','qualification':'NOT_GRANTED','family_elimination':False,
      'declared_at':'2026-10-30T00:00:00Z','after_cursor':0}
    value['funding_provenance']={'raw_funding_sha256':{'inert-funding_rate.json':'c'*64},'native_export_reports':[{'tag':tag,'report_sha256':'d'*64,'native_funding_total':'0'}for tag in('main','cost2x','wf1','wf2','wf3','wf4','wf5')]}if eligible else None
    S.atomic(F._comparison_path(root,'a'*64),value);return value


def events(n,*,net='0.23',pair='BTC/USDT:USDT'):
    record,snapshot,control=native_execution(owner='research-01')
    _,rows=rounds(record,snapshot,control);raw=native_bytes({'record':record,'snapshot':snapshot,'control':control})
    p={'owner_producer_id':'research-01','source':'native_round_v1','event':rows[0],
       'source_ref':{'kind':'research_feedback_sources_v1','sha256':S.digest(raw),'bytes':len(raw)},
       'original_record_sha256':S.digest(record),'control_sha256':S.digest(native_bytes(control))}
    original=round_execution(p,raw);out=[]
    for i in range(1,n+1):
        v=entry(i);e=v['payload']['event'];e['pair']=pair
        x=copy.deepcopy(original);x.update({k:e[k]for k in('run_id','trade_id','event_id','package_sha256','closed_at')})
        x.update(source_sha256=v['payload']['source_ref']['sha256'],opened_at='2026-10-31T00:00:00Z',
                 holding_seconds='3600',net_profit=net,engine='2026.10',timeframe_minutes=60)
        for fill,(leg,oid)in zip(x['fills'],[(leg.upper(),oid)for leg in('entry','exit')for oid in e[leg+'_order_ids']]):
            fill.update(leg=leg,order_id=oid)
        v['payload']['round_execution']=x;out.append(v)
    return out


def cycle(root,key,hub):
    with patch.object(D,'_capacity',return_value=CAP):
        return IO.native_cycle(root,signer=key,opener_factory=lambda:hub)


def details(original, sequence):
    p=copy.deepcopy(original['payload']);base={k:v for k,v in p.items()if k!='round_execution'}
    p.update(source='native_round_details_v1',execution_details_of={
        'sequence':original['sequence'],'payload_sha256':S.digest(base)})
    return {'sequence':sequence,'payload':p}


class Decisions(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.key=Ed25519PrivateKey.generate()

    def test_first30_positive_request_once_and_old_ACK_decisions_immutable(self):
        comparison(self.root);hub=Hub(self.key,events(29));cycle(self.root,self.key,hub)
        before=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json')['successor_followups'])
        self.assertFalse(F.native_followup_requests(self.root))
        hub.events=events(30);cycle(self.root,self.key,hub)
        requests=F.native_followup_requests(self.root);self.assertEqual(len(requests),1)
        self.assertEqual(requests[0]['family'],'trend')
        state=S.load(self.root/'state/feedback_consumed.json')
        for key,value in before.items():self.assertEqual(state['successor_followups'][key],value)
        frozen=copy.deepcopy(state['successor_followups']);hub.events=events(31);cycle(self.root,self.key,hub)
        self.assertEqual(F.native_followup_requests(self.root),requests)
        state=S.load(self.root/'state/feedback_consumed.json')
        for key,value in frozen.items():self.assertEqual(state['successor_followups'][key],value)
        self.assertTrue(all(v['G2_improvement']is False for v in state['successor_followups'].values()))

    def test_new_engine_round_ack_does_not_count_in_a_frozen_old_engine_sample(self):
        comparison(self.root)
        rows = events(31)
        newer = rows[29]
        newer['payload']['round_execution']['engine'] = '2026.11'
        hub = Hub(self.key, rows[:30])

        cycle(self.root, self.key, hub)

        self.assertEqual(hub.ack, newer['sequence'])
        before = copy.deepcopy(S.load(self.root/'state/feedback_consumed.json')['successor_followups'])
        self.assertEqual(len(before), 30)
        self.assertEqual(max(row['comparable_rounds'] for row in before.values()), 29)
        self.assertFalse(F.native_followup_requests(self.root))
        self.assertTrue(any(row['reason'] == 'COMPARABLE_NATIVE_FIELDS_INSUFFICIENT'
                            and row['native_net_profit'] == '0.23' for row in before.values()))

        hub.events.append(rows[30])
        cycle(self.root, self.key, hub)
        self.assertEqual(hub.ack, rows[30]['sequence'])
        matches = F.native_followup_requests(self.root)
        self.assertEqual(len(matches), 1)
        after = S.load(self.root/'state/feedback_consumed.json')['successor_followups']
        request = next(row for row in after.values() if row['status'] == 'FOLLOWUP_REQUESTED')
        self.assertNotIn(newer['sequence'], [event['sequence'] for event in request['sample_events']])
        self.assertEqual({key: after[key] for key in before}, before)
        self.assertTrue(all(row['G2_improvement'] is False for row in after.values()))

        unsupported = copy.deepcopy(newer['payload'])
        unsupported['round_execution']['engine'] = '2026.12'
        with self.assertRaisesRegex(ValueError, 'feedback_round_execution_binding'):
            F._round_execution(unsupported)

    def test_details_after_old_ACK_preserve_old_decision_and_do_not_claim_successor(self):
        original=events(1)[0];old=copy.deepcopy(original);old['payload'].pop('round_execution')
        hub=Hub(self.key,[old]);cycle(self.root,self.key,hub)
        before=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json')['successor_followups'])
        hub.events.append(details(original,4));cycle(self.root,self.key,hub)
        state=S.load(self.root/'state/feedback_consumed.json')
        for key,value in before.items():self.assertEqual(state['successor_followups'][key],value)
        added=[v for k,v in state['successor_followups'].items()if k not in before]
        self.assertEqual(len(added),1);self.assertEqual(added[0]['status'],'NO_CHANGE')
        self.assertEqual(added[0]['comparable_rounds'],1);self.assertFalse(added[0]['G2_improvement'])
        self.assertFalse(F.native_followup_requests(self.root))

    def test_details_cannot_forge_original_or_supply_a_thirtieth_copy_of_trade(self):
        comparison(self.root);rows=events(29);hub=Hub(self.key,rows);cycle(self.root,self.key,hub)
        supplement=details(rows[-1],60);hub.events.append(supplement);cycle(self.root,self.key,hub)
        self.assertFalse(F.native_followup_requests(self.root))
        state=S.load(self.root/'state/feedback_consumed.json')
        self.assertEqual(max(d.get('comparable_rounds',0)for d in state['successor_followups'].values()),29)
        bad=details(rows[-1],61);bad['payload']['execution_details_of']['payload_sha256']='0'*64
        hub.events.append(bad)
        with self.assertRaisesRegex(ValueError,'original_missing_or_changed'):cycle(self.root,self.key,hub)
        self.assertEqual(F.transport_cursor(self.root)['handled_cursor'],60)

    def test_reverse_downgrades_only_candidate_not_family(self):
        comparison(self.root);hub=Hub(self.key,events(30,net='-0.23'));cycle(self.root,self.key,hub)
        values=S.load(self.root/'state/feedback_consumed.json')['successor_followups'].values()
        down=[d for d in values if d['status']=='DOWNGRADE_CANDIDATE'];self.assertEqual(len(down),1)
        self.assertFalse(down[0]['family_elimination']);self.assertFalse(F.native_followup_requests(self.root))
        self.assertTrue(F.candidate_downgraded(self.root,'1','f'*64))
        self.assertFalse(F.candidate_downgraded(self.root,'2','f'*64))

    def test_thirty_is_not_automatic_sufficiency_or_retroactive_declaration(self):
        comparison(self.root,eligible=False);hub=Hub(self.key,events(30));cycle(self.root,self.key,hub)
        self.assertFalse(F.native_followup_requests(self.root))
        self.assertTrue(all(d['status']=='NO_CHANGE'for d in S.load(self.root/'state/feedback_consumed.json')['successor_followups'].values()))
        p=F._comparison_path(self.root,'a'*64);value=S.load(p);value['baseline_economic_sufficient']=True;value['funding_provenance']=comparison(Path(self.tmp.name)/'inert-rule-template')['funding_provenance']
        value['declared_at']='2026-11-01T00:00:00Z';S.atomic(p,value)
        # Use a separate inert journal: never modify an existing ACK-bound rule.
        with tempfile.TemporaryDirectory()as other:
            root=Path(other);S.atomic(F._comparison_path(root,'a'*64),value)
            late=Hub(self.key,events(30));cycle(root,self.key,late)
            self.assertFalse(F.native_followup_requests(root))

    def test_mixed_assets_unknown_fees_and_duplicate_native_trade_do_not_fill_sample(self):
        comparison(self.root);data=events(30)
        data[-1]['payload']['event']['pair']='ETH/USDT:USDT'
        hub=Hub(self.key,data);cycle(self.root,self.key,hub);self.assertFalse(F.native_followup_requests(self.root))
        with tempfile.TemporaryDirectory()as other:
            root=Path(other);comparison(root);data=events(30)
            data[-1]['payload']['round_execution']['fees']['open']={'amount':'UNKNOWN','currency':'UNKNOWN'}
            hub=Hub(self.key,data);cycle(root,self.key,hub);self.assertFalse(F.native_followup_requests(root))

    def funding_originals(self):
        datadir=self.root/'data';source=datadir/'futures/ETH_USDT_USDT-1h-funding_rate.json'
        S.exclusive(source,b'[[1,0.0001]]\n')
        trade={'pair':'ETH/USDT:USDT','funding_fees':0.,'fee_open':.0005,'fee_close':.0005,'profit_abs':1.,'stake_amount':10.}
        raw=S.canonical({'strategy':{'QFFrozenTest':{'trades':[trade]*30}}})
        runs=[]
        for tag in('main','cost2x','wf1','wf2','wf3','wf4','wf5'):
            p=self.root/'items/1/stages'/tag/'export.zip';p.parent.mkdir(parents=True)
            with zipfile.ZipFile(p,'w')as z:z.writestr('report.json',raw)
            runs.append({'tag':tag,'metrics':{'trades':30},'metrics_evidence':{
                'artifact':{'path':str(p),'bytes':p.stat().st_size,'sha256':S.file_hash(p)},
                'report_member':'report.json','report_sha256':S.digest(raw)}})
        context={'data_sha256':{source.name:S.file_hash(source)},'config':{'datadir':str(datadir),
                   'exchange':{'pair_whitelist':['ETH/USDT:USDT']}}}
        return {'item':'1','strategy_class':'QFFrozenTest','runs':runs,'funding_evidence':'UNKNOWN'},context

    def test_reference_funding_uses_actual_raw_and_native_export_without_rewriting_UNKNOWN(self):
        result,context=self.funding_originals();before=copy.deepcopy(result)
        proof=F._comparison_funding(self.root,result,context)
        self.assertEqual(len(proof['native_export_reports']),7);self.assertEqual(result,before)
        source=Path(context['config']['datadir'])/'futures'/next(iter(context['data_sha256']))
        source.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'funding_source_changed'):F._comparison_funding(self.root,result,context)

    def test_changed_original_export_is_rejected(self):
        result,context=self.funding_originals();p=Path(result['runs'][0]['metrics_evidence']['artifact']['path'])
        p.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'original_ZIP_changed'):F._comparison_funding(self.root,result,context)

    def test_lost_ACK_reply_keeps_one_committed_decision_and_same_signed_retry(self):
        comparison(self.root);hub=Hub(self.key,events(30));hub.fail_ack_after_commit=True
        with self.assertRaises(Exception):cycle(self.root,self.key,hub)
        value=S.load(self.root/'state/native_transport_io.json');value['next_attempt_epoch']=0
        S.atomic(self.root/'state/native_transport_io.json',value);cycle(self.root,self.key,hub)
        self.assertEqual(hub.ack_raw[0],hub.ack_raw[1]);self.assertEqual(len(F.native_followup_requests(self.root)),1)


class LegacyParentCompatibility(unittest.TestCase):
    def test_null_opaque_legacy_and_native_parents_keep_distinct_scopes(self):
        key='signed-cursor-'+'a'*64
        jobs=[{}, {'parent_feedback':None}, {'parent_feedback':{'run_id':'old'}},
              {'parent_feedback':'old-opaque-status-key'}, {'parent_feedback':{'feedback_key':key}}]
        self.assertEqual(R._native_parent_keys(jobs,{'parent_feedback':None}),{key})
        self.assertEqual(R._native_parent_keys(jobs[:-1]),set())

    def test_malformed_new_namespace_is_not_silently_reclassified_as_legacy(self):
        with self.assertRaisesRegex(ValueError,'signed_parent_identity'):
            R._native_parent_keys([{'parent_feedback':{'feedback_key':None}}])


class NativeLineage(unittest.TestCase):
    setUp=configured_fixture.ConfiguredQueue.setUp

    def test_corrupt_replay_preserves_real_native_parent_through_queue_reservation(self):
        comparison(self.root,pair='ETH/USDT:USDT')
        key=Ed25519PrivateKey.generate();hub=Hub(key,events(30,pair='ETH/USDT:USDT'))
        cycle(self.root,key,hub)
        before=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json'))
        parent=F.native_followup_requests(self.root)[0]
        damaged=self.root/'state/feedback_replays'/('f'*64)
        S.atomic(damaged/'intent.json',{'package_sha256':'b'*64,'feedback_key':'original'})
        S.atomic(damaged/'decision.json',{'package_sha256':'b'*64,'feedback_key':'changed','status':'MATCH'})
        original=(damaged/'decision.json').read_bytes()
        R.preregister_fresh(self.root,self.version)
        job=L._local_reserve(self.root,R)
        self.assertEqual(job['parent_feedback'],parent)
        self.assertEqual(R.local_plan(self.root,S.state_locked(self.root))['parent_feedback'],parent)
        wait=S.state_locked(self.root)['native_test']['feedback_followup_wait']
        self.assertEqual(wait['records'][0]['path'],str(damaged.relative_to(self.root)))
        self.assertIn('replay_decision_parent_changed',wait['records'][0]['reason'])
        self.assertEqual((damaged/'decision.json').read_bytes(),original)
        self.assertEqual(S.load(self.root/'state/feedback_consumed.json'),before)
        self.original.preserved()

    def test_real_queue_request_plan_reservation_recovery_and_terminal_replay(self):
        comparison(self.root,pair='ETH/USDT:USDT')
        key=Ed25519PrivateKey.generate();hub=Hub(key,events(30,pair='ETH/USDT:USDT'));cycle(self.root,key,hub)
        parent=F.native_followup_requests(self.root)[0]
        reg=R.preregister_fresh(self.root,self.version);job=L._local_reserve(self.root,R)
        self.assertEqual(job['parent_feedback'],parent);self.assertEqual(job['research_pair'],'ETH/USDT:USDT')
        plan=R.local_plan(self.root,S.state_locked(self.root))
        self.assertFalse(plan['independent_supply_not_feedback_application']);self.assertEqual(plan['parent_feedback'],parent)
        self.assertEqual(R.preregister_fresh(self.root,self.version)['plan_id'],reg['plan_id'])
        self.assertEqual(L._local_reserve(self.root,R),job)
        S.update_job(self.root,job['candidate_hash'],status='LOCAL_RESULT_READY')
        R.preregister_fresh(self.root,self.version);next_job=L._local_reserve(self.root,R)
        self.assertNotIn('parent_feedback',next_job)
        self.assertEqual(sum(j.get('parent_feedback',{}).get('feedback_key')==parent['feedback_key']for j in S.jobs(self.root)),1)
        self.original.preserved()

    def test_unresolved_feedback_branch_does_not_block_independent_research(self):
        with patch.object(F,'native_followup_requests',side_effect=ValueError('inert_missing_parent')):
            R.preregister_fresh(self.root,self.version)
        job=L._local_reserve(self.root,R);self.assertNotIn('parent_feedback',job)
        self.assertTrue(S.state_locked(self.root)['native_test']['feedback_followup_wait']['independent_supply_continues'])

    def test_parent_tamper_is_rejected(self):
        comparison(self.root,pair='ETH/USDT:USDT');key=Ed25519PrivateKey.generate()
        cycle(self.root,key,Hub(key,events(30,pair='ETH/USDT:USDT')))
        R.preregister_fresh(self.root,self.version);state=S.state_locked(self.root);pointer=state['native_test']['active_plan']
        p=self.root/pointer['manifest'];plan=S.load(p);plan['parent_feedback']['decision_sha256']='0'*64
        S.atomic(p,plan);state['native_test']['active_plan']['manifest_sha256']=S.file_hash(p);S.save_state(self.root,state)
        with self.assertRaisesRegex(ValueError,'parent_binding'):R.local_plan(self.root,S.state_locked(self.root))

if __name__=='__main__':unittest.main()
