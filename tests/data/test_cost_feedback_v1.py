"""Pure proposals only; synthetic native observations, no actual adoption."""
from copy import deepcopy
from decimal import Inexact, ROUND_UP, localcontext
import importlib.util
import os
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
REF=Path(os.environ.get('QF_COST_REFERENCE_REPO',ROOT))
sys.path[:0]=[str(ROOT),str((ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer')]
from executor import cost_feedback_projection_v1 as P
import cost_feedback_v1 as F
from producer.contract_v1 import ContractError,canonical,sha256

spec=importlib.util.spec_from_file_location('readonly_native_cost_observer',REF/'executor/cost_observation_v1.py')
native=importlib.util.module_from_spec(spec);spec.loader.exec_module(native)


class CostFeedback(unittest.TestCase):
    def setUp(self):
        self.round={'event_id':'','event_type':'ROUND_CLOSED','result_type':'ROUND_CLOSED','mode':'DRYRUN',
            'reconcile':'PASS','trade_id':7,'sequence':7,'run_id':'synthetic-run','package_sha256':'a'*64,
            'strategy_class':'QFThinP1','pair':'ETH/USDT:USDT','entry_order_ids':['dry_run_entry'],
            'exit_order_ids':['dry_run_exit'],'observed_at':'2026-10-25T08:00:00Z','snapshot_sha256':'b'*64}
        self.round['event_id']='round-'+sha256(canonical({'run_id':self.round['run_id'],'event_type':'ROUND_CLOSED','sequence':7}))
        self.trade={'id':7,'pair':self.round['pair'],'is_short':0,'fee_open':'0.0006','fee_close':'0.0007','funding_fees':'-0.03'}
        self.orders=[self.order('entry','buy','100'),self.order('exit','sell','110')]
        self.units={'amount_unit':'BASE','price_unit':'QUOTE_PER_BASE','quote_currency':'USDT','funding_currency':'USDT'}
        self.policy={'schema_version':1,'policy_id':'fixed-before-observation','frozen_at':'2026-10-25T07:00:00Z',
            'fee_floor_per_leg':'0.0005','max_fee_per_leg':'0.01','stress_multiplier':2,
            'assumed_slippage_bps':{'open':'5','close':'5'},'funding_basis':'PRESERVE_FROZEN_NATIVE_DATA'}
        self.source_scope={'schema_version':1,'exchange':'binance','market':'futures','engine':'2026.9',
            'order_types':['limit'],'fee_source':'NATIVE_TRADE_CONFIG_RATE','evidence_sha256':'d'*64,
            'verification':'CALLER_VERIFIED_SOURCE_CONFIGURATION'}
        self.policy['applicability_scope']={k:deepcopy(v) for k,v in self.source_scope.items() if k not in ('verification','evidence_sha256')}
        self.policy['applicability_scope']['source_scope_evidence_sha256']=self.source_scope['evidence_sha256']
        self.baseline={'candidate_hash':'1'*64,'package_sha256':'a'*64,'strategy_sha256':'2'*64,
            'strategy_semantic_sha256':'3'*64,'parameters_sha256':'4'*64,'input_sha256':'5'*64,
            'evaluation_rules_sha256':'6'*64,'original_result_sha256':'7'*64,'pair':self.round['pair'],
            'timeframe':'1h','timerange':'20260601-20260901','stage':'IS','engine':'2026.9','evaluated_cost_profiles':[],
            'baseline_costs':{'fee_rate_per_leg':'0.0005','slippage_assumption_bps':{'open':'0','close':'0'},
                              'funding_basis':'PRESERVE_FROZEN_NATIVE_DATA'}}
        self.baseline['target_scope']={**self.source_scope,'evidence_sha256':'e'*64,'verification':'CALLER_VERIFIED_TARGET_CONFIGURATION'}
        self.ref={'path':'state/feedback_sources/'+'c'*64+'.json','bytes':2500,'sha256':'c'*64,
            'representation':'STATUS_COST_EVENT_CANONICAL_V1'}

    def order(self,name,side,average):
        return {'order_id':'dry_run_'+name,'ft_trade_id':7,'ft_pair':self.round['pair'],'ft_order_side':side,
            'order_type':'limit','filled':'1','average':average,'price':'999','cost':'777','order_filled_date':'2026-10-25 07:59:00'}

    def observation(self,r=None,*,collected='2026-10-25T08:01:00Z',units=True):
        r=r or self.round
        return native.build_cost_observation_v1(round_event_id=r['event_id'],native_snapshot_sha256=r['snapshot_sha256'],
            trade=self.trade,orders=self.orders,source_at=r['observed_at'],collected_at=collected,
            units=self.units if units else None)

    def event(self):return P.project_cost_observation(self.round,self.observation(),self.source_scope)

    def test_whole_snapshot_source_and_collection_refresh_do_not_create_cost_event(self):
        a=self.event();r={**self.round,'snapshot_sha256':'d'*64,'observed_at':'2026-10-25T08:10:00Z'}
        obs=self.observation(r,collected='2026-10-25T08:11:00Z');b=P.project_cost_observation(r,obs,self.source_scope)
        self.assertNotEqual(a['evidence'],b['evidence']);self.assertEqual(a['event_id'],b['event_id'])
        self.assertEqual(a['semantic_sha256'],b['semantic_sha256']);self.assertNotEqual(a['evidence']['observer_body_sha256'],b['evidence']['observer_body_sha256'])
        self.assertEqual(F.validate_event(a),P.validate_event(a))

    def test_actual_cost_value_change_is_separate_revision_not_another_round(self):
        a=self.event();self.trade['fee_close']='0.0008';b=self.event()
        self.assertNotEqual(a['event_id'],b['event_id']);self.assertEqual(a['round_event_id'],b['round_event_id'])
        before=F.reception_proposal(a,self.ref)
        with self.assertRaisesRegex(ValueError,'separate_record'):F.reception_proposal(b,self.ref,before)

    def test_latest_witness_preserves_first_event_and_ref_and_does_not_touch_NO_ACTION(self):
        a=self.event();record=F.reception_proposal(a,self.ref);old=deepcopy(record)
        r={**self.round,'snapshot_sha256':'d'*64,'observed_at':'2026-10-25T08:10:00Z'}
        b=P.project_cost_observation(r,self.observation(r,collected='2026-10-25T08:11:00Z'),self.source_scope)
        another={**self.ref,'sha256':'e'*64,'path':'state/feedback_sources/'+'e'*64+'.json'}
        updated=F.reception_proposal(b,another,record)
        self.assertEqual(updated['first_event'],a);self.assertEqual(updated['first_source_ref'],self.ref)
        self.assertEqual(updated['latest_witness']['source_ref'],another);self.assertEqual(record,old)
        self.assertIn('NOT_DURABLY_ACKED',updated['status'])
        self.assertNotIn('NO_ACTION',updated);self.assertNotIn('successor_followups',updated)
        coalesced=F.reception_proposal(b,previous=record)
        self.assertEqual(coalesced['first_source_ref'],self.ref)
        self.assertIsNone(coalesced['latest_witness']['source_ref'])
        self.assertEqual(coalesced['latest_witness']['retained_form'],'LATEST_METADATA_ONLY_NOT_RAW_GET')

    def test_missing_quotes_and_units_stay_unknown_not_price_difference_or_zero(self):
        event=P.project_cost_observation(self.round,self.observation(units=False),self.source_scope)
        self.assertEqual(event['costs']['market_reference']['state'],'UNKNOWN')
        self.assertEqual(event['costs']['entry']['adverse_deviation_quote'],'UNKNOWN')
        self.assertEqual(event['costs']['entry']['price_notional_quote'],'UNKNOWN')
        self.assertEqual(event['costs']['funding']['amount'],'-0.03')
        self.assertNotIn('slippage',event['costs']['entry'])
        self.assertEqual(event['costs']['fill_time_range']['first_filled_at'],'2026-10-25T07:59:00Z')
        self.assertNotEqual(event['costs']['fill_time_range']['last_filled_at'],event['evidence']['source_at'])

    def test_cost_policy_monotone_floor_fixed_stress_no_profit_or_ranking_inputs(self):
        models=F.model_versions(self.event(),self.policy)
        main=models['profiles']['conservative']['profile'];stress=models['profiles']['stress']['profile']
        self.assertEqual(main['fee_rate_per_leg'],'0.0007');self.assertEqual(stress['fee_rate_per_leg'],'0.0014')
        self.assertEqual(main['slippage_assumption_bps'],{'open':'5','close':'5'})
        self.assertEqual(stress['slippage_assumption_bps'],{'open':'10','close':'10'})
        self.assertFalse(main['live_cost_estimate']);self.assertEqual(main['funding_basis'],'PRESERVE_FROZEN_NATIVE_DATA')
        for extra in ('target_rank','target_profit','winning_parameters'):
            with self.assertRaisesRegex(ValueError,'policy'):F.model_versions(self.event(),{**self.policy,extra:'must win'})

    def test_fill_time_range_uses_chronology_not_mixed_fractional_string_sorting(self):
        self.orders[0]['order_filled_date']='2026-10-25 07:59:00.100000'
        self.orders[1]['order_filled_date']='2026-10-25 07:59:00'
        times=self.event()['costs']['fill_time_range']
        self.assertEqual(times['first_filled_at'],'2026-10-25T07:59:00Z')
        self.assertEqual(times['last_filled_at'],'2026-10-25T07:59:00.100000Z')

    def test_no_known_fee_uses_declared_floor_and_not_a_claimed_zero_cost(self):
        self.trade['fee_open']=None;self.trade['fee_close']=None
        models=F.model_versions(self.event(),self.policy)
        self.assertEqual(models['observed_fee_state'],'UNKNOWN_USING_FROZEN_FLOOR')
        self.assertEqual(models['profiles']['conservative']['profile']['fee_rate_per_leg'],'0.0005')

    def test_late_policy_is_honest_not_blind_and_precision_guards_refuse(self):
        later=F.model_versions(self.event(),{**self.policy,'frozen_at':'2026-10-25T08:00:01Z'})
        self.assertEqual(later['declaration_timing'],'AFTER_SOURCE_NOT_BLIND_PREREGISTRATION')
        self.assertIn('UNKNOWN',later['durable_freeze_evidence'])
        self.trade['fee_open']='0.0010001'
        with self.assertRaisesRegex(ValueError,'precision'):F.model_versions(self.event(),self.policy)
        self.trade['fee_open']='0.02'
        with self.assertRaisesRegex(ValueError,'fee_guard'):F.model_versions(self.event(),self.policy)

    def test_same_candidate_input_params_thresholds_engine_locked_and_new_cost_identity(self):
        event=self.event();policy={**self.policy,'assumed_slippage_bps':{'open':'0','close':'0'}}
        models=F.model_versions(event,policy)
        plan=F.reevaluation_proposal(event,models,self.baseline,scenario='conservative')
        stress=F.reevaluation_proposal(event,models,self.baseline,scenario='stress')
        self.assertNotEqual(plan['reevaluation_id'],stress['reevaluation_id'])
        self.assertEqual(plan['same_candidate_identity_sha256'],stress['same_candidate_identity_sha256'])
        for key in ('strategy_sha256','parameters_sha256','input_sha256','evaluation_rules_sha256','engine','timerange'):
            self.assertEqual(plan['locked'][key],self.baseline[key])
        self.assertEqual(plan['original_candidate_hash'],self.baseline['candidate_hash'])
        self.assertEqual(plan['status'],'PROPOSED_NOT_RESERVED');self.assertTrue(plan['old_round_and_NO_ACTION_unchanged'])
        self.assertIn('ORIGINAL_HUB_RESULT_UNIQUE_VERIFIED_RECEIPT',plan['completion_requires'])
        self.assertIn('MATERIAL_BASELINE_VS_SUCCESSOR_DELTA',plan['completion_requires'])

    def test_nonzero_slippage_scenario_waits_for_real_fixed_executor_support(self):
        event=self.event();models=F.model_versions(event,self.policy)
        plan=F.reevaluation_proposal(event,models,self.baseline,scenario='stress')
        self.assertEqual(plan['status'],'WAITING_FIXED_SLIPPAGE_EXECUTOR')
        self.assertIn('UNKNOWN_UNTIL',plan['actual_new_rules_sha256'])

    def test_identical_cost_scenario_seen_before_does_not_requeue(self):
        event=self.event();models=F.model_versions(event,self.policy);profile=models['profiles']['stress']['profile_sha256']
        baseline={**self.baseline,'evaluated_cost_profiles':[profile]}
        plan=F.reevaluation_proposal(event,models,baseline,scenario='stress')
        self.assertEqual(plan['status'],'ALREADY_EVALUATED_NO_NEW_JOB')
        refreshed={**event,'evidence':{**event['evidence'],'collected_at':'2026-10-25T09:00:00Z'}}
        new=F.reevaluation_proposal(refreshed,F.model_versions(refreshed,self.policy),baseline,scenario='stress')
        self.assertEqual(new['reevaluation_id'],plan['reevaluation_id'])

    def test_same_numeric_cost_with_new_hash_is_not_material_and_unknown_basis_waits(self):
        event=self.event();models=F.model_versions(event,self.policy)
        original=deepcopy(self.baseline)
        original['baseline_costs']={'fee_rate_per_leg':'0.0007000','slippage_assumption_bps':{'open':'5.0','close':'5'},
            'funding_basis':'PRESERVE_FROZEN_NATIVE_DATA'}
        plan=F.reevaluation_proposal(event,models,original,scenario='conservative')
        self.assertEqual(plan['status'],'ALREADY_EVALUATED_NO_NEW_JOB')
        self.assertFalse(plan['material_cost_parameter_difference'])
        original['baseline_costs']['fee_rate_per_leg']='UNKNOWN'
        plan=F.reevaluation_proposal(event,models,original,scenario='conservative')
        self.assertEqual(plan['status'],'WAITING_BASELINE_COST_EVIDENCE')

    def test_adjusted_profile_after_freeze_rejected_even_if_its_hash_recomputed(self):
        event=self.event();models=F.model_versions(event,self.policy)
        changed=deepcopy(models);profile=changed['profiles']['conservative']
        profile['profile']['fee_rate_per_leg']='0';profile['profile_sha256']=F.digest(profile['profile'])
        with self.assertRaisesRegex(ValueError,'changed_after_freeze'):
            F.reevaluation_proposal(event,changed,self.baseline,scenario='conservative')

    def test_foreign_round_snapshot_package_order_source_ref_rejected(self):
        obs=self.observation()
        for key,value in (('snapshot_sha256','c'*64),('trade_id',True),('package_sha256','WRONG')):
            with self.subTest(key=key),self.assertRaises((ValueError,ContractError)):
                P.project_cost_observation({**self.round,key:value},obs)
        event=self.event();models=F.model_versions(event,self.policy)
        no_scope={k:v for k,v in self.baseline.items() if k!='target_scope'}
        waiting=F.reevaluation_proposal(event,models,{**no_scope,'package_sha256':'f'*64},scenario='stress')
        self.assertEqual(waiting['status'],'WAITING_VERIFIED_COST_APPLICABILITY_SCOPE')
        self.assertEqual(waiting['source_package_sha256'],'a'*64)
        self.assertEqual(waiting['target_package_sha256'],'f'*64)
        with self.assertRaisesRegex(ValueError,'source_ref'):
            F.reception_proposal(event,{**self.ref,'path':'state/feedback_sources/../secret'})

    def test_event_tampering_bool_trade_live_and_unknown_shape_reject(self):
        event=self.event()
        for change in ({'trade_id':True},{'mode':'LIVE'},{'extra':'field'}):
            with self.subTest(change=change):
                with self.assertRaises(ValueError):F.validate_event({**event,**change})
                with self.assertRaises(ValueError):P.validate_event({**event,**change})
        changed=deepcopy(event);changed['costs']['fee_configuration']['open_rate']='0'
        with self.assertRaisesRegex(ValueError,'identity'):F.validate_event(changed)

    def test_project_batch_same_event_retains_first_evidence_and_bound(self):
        a=self.observation();r={**self.round,'snapshot_sha256':'d'*64,'observed_at':'2026-10-25T08:10:00Z'}
        b=self.observation(r,collected='2026-10-25T08:11:00Z')
        projected=P.project_batch([(self.round,a),(r,b)])
        rows=projected['events'];self.assertEqual(projected['errors'],[])
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['evidence']['native_snapshot_sha256'],'b'*64)
        self.assertLess(len(canonical(rows[0])),4096)
        with self.assertRaisesRegex(ValueError,'projection_bound'):P.project_batch([(self.round,a)]*33)

    def test_one_bad_optional_cost_source_does_not_starve_other_costs_or_mutate_round(self):
        before=deepcopy(self.round)
        result=P.project_batch([(self.round,{'BAD':True}),(self.round,self.observation())])
        self.assertEqual(len(result['events']),1);self.assertEqual(len(result['errors']),1)
        self.assertEqual(result['state'],'PARTIAL');self.assertEqual(self.round,before)

    def test_decimal_context_cannot_change_model_ids_or_inputs(self):
        event=self.event();before=deepcopy((event,self.policy,self.baseline))
        first=F.model_versions(event,self.policy)
        with localcontext() as context:
            context.prec=4;context.rounding=ROUND_UP;context.traps[Inexact]=True
            second=F.model_versions(event,self.policy)
        self.assertEqual(first,second);self.assertEqual((event,self.policy,self.baseline),before)

    def test_compact_leg_keeps_order_types_unknown_nominal_method_and_sample_counts(self):
        event=P.project_cost_observation(self.round,self.observation(units=False),self.source_scope)
        for leg in ('entry','exit'):
            row=event['costs'][leg]
            self.assertEqual(row['order_types'],['limit'])
            self.assertEqual(row['notional_state'],'UNKNOWN')
            self.assertEqual(row['price_notional_quote'],'UNKNOWN')
            self.assertEqual(row['reference_state'],'UNKNOWN')
            self.assertEqual(row['reference_price'],'UNKNOWN')
            self.assertEqual(row['samples'],{'orders':1,'known_order_types':1,'known_fill_average':1,'bound_fill_quotes':0})
            self.assertIn('EXPLICIT_BASE_QUOTE_UNITS',row['estimation']['notional'])
            self.assertIn('NOT_LIVE_SLIPPAGE',row['estimation']['deviation'])
        self.assertLessEqual(len(canonical(event)),4096)

    def test_cross_package_applies_only_explicit_matching_frozen_scope(self):
        event=self.event();policy={**self.policy,'assumed_slippage_bps':{'open':'0','close':'0'}}
        target={**self.baseline,'package_sha256':'f'*64}
        plan=F.reevaluation_proposal(event,F.model_versions(event,policy),target,scenario='conservative')
        self.assertEqual(plan['status'],'PROPOSED_NOT_RESERVED')
        self.assertEqual(plan['source_package_sha256'],self.round['package_sha256'])
        self.assertEqual(plan['target_package_sha256'],'f'*64)
        self.assertEqual(plan['source_run_id'],self.round['run_id'])
        self.assertIn('SOURCE_AND_TARGET_SCOPE_PROOFS_VERIFIED',plan['completion_requires'])
        self.assertIn('NOT_DURABLE',plan['cost_applicability']['state'])

    def test_scope_missing_unverified_mismatched_pair_engine_types_and_source_hash_only_wait(self):
        event=self.event();policy={**self.policy,'assumed_slippage_bps':{'open':'0','close':'0'}}
        baseline=deepcopy(self.baseline);baseline['package_sha256']='f'*64
        for key,value in [('exchange','other'),('market','spot'),('engine','2026.10'),('order_types',['market']),
                          ('verification','UNKNOWN'),('evidence_sha256','UNKNOWN'),('order_types',[{}])]:
            target=deepcopy(baseline);target['target_scope'][key]=value
            plan=F.reevaluation_proposal(event,F.model_versions(event,policy),target,scenario='conservative')
            self.assertEqual(plan['status'],'WAITING_VERIFIED_COST_APPLICABILITY_SCOPE')
        target={**baseline,'pair':'BNB/USDT:USDT'}
        self.assertEqual(F.reevaluation_proposal(event,F.model_versions(event,policy),target,scenario='conservative')['status'],
                         'WAITING_VERIFIED_COST_APPLICABILITY_SCOPE')
        for change in ({'source_scope_evidence_sha256':'f'*64},{'order_types':['market']},{'engine':'2026.10'}):
            p={**policy,'applicability_scope':{**policy['applicability_scope'],**change}}
            self.assertEqual(F.reevaluation_proposal(event,F.model_versions(event,p),baseline,scenario='conservative')['status'],
                             'WAITING_VERIFIED_COST_APPLICABILITY_SCOPE')
        p={k:v for k,v in policy.items() if k!='applicability_scope'}
        self.assertEqual(F.reevaluation_proposal(event,F.model_versions(event,p),self.baseline,scenario='conservative')['status'],
                         'WAITING_VERIFIED_COST_APPLICABILITY_SCOPE')

    def test_legacy_event_policy_and_baseline_remain_readable_but_no_scope_cannot_apply(self):
        event=P.project_cost_observation(self.round,self.observation())
        # Original compact legs did not have the new optional observation keys.
        for leg in ('entry','exit'):
            event['costs'][leg]={k:event['costs'][leg][k] for k in P._LEG}
        core={k:event[k] for k in P.CORE_KEYS};event['semantic_sha256']=sha256(canonical(core));event['event_id']='cost-'+event['semantic_sha256']
        self.assertEqual(P.validate_event(event),F.validate_event(event))
        p={k:v for k,v in self.policy.items() if k!='applicability_scope'}
        b={k:v for k,v in self.baseline.items() if k!='target_scope'}
        plan=F.reevaluation_proposal(event,F.model_versions(event,p),b,scenario='conservative')
        self.assertEqual(plan['status'],'WAITING_VERIFIED_COST_APPLICABILITY_SCOPE')

    def test_source_scope_wrong_types_unverified_or_changed_semantic_hash_reject(self):
        for change in ({'order_types':[{}]},{'order_types':['limit','limit']},{'schema_version':True},
                       {'verification':'UNKNOWN'},{'evidence_sha256':'UNKNOWN'}):
            with self.assertRaises(ValueError):
                P.project_cost_observation(self.round,self.observation(),{**self.source_scope,**change})
        event=self.event();bad=deepcopy(event);bad['source_scope']['engine']='2026.10'
        with self.assertRaises(ValueError):F.validate_event(bad)
        with self.assertRaises(ValueError):P.validate_event(bad)

    def test_broad_declared_scope_cannot_generalize_limit_observation_to_unseen_market_orders(self):
        scope={**self.source_scope,'order_types':['limit','market']}
        event=P.project_cost_observation(self.round,self.observation(),scope)
        policy={**self.policy,'applicability_scope':{**self.policy['applicability_scope'],'order_types':['limit','market']}}
        target=deepcopy(self.baseline);target['target_scope']['order_types']=['market']
        plan=F.reevaluation_proposal(event,F.model_versions(event,policy),target,scenario='stress')
        self.assertEqual(plan['status'],'WAITING_VERIFIED_COST_APPLICABILITY_SCOPE')

    def test_unknown_order_type_never_infers_from_fill_or_allows_scope(self):
        self.orders[0]['order_type']=None
        event=self.event()
        self.assertEqual(event['costs']['entry']['order_types'],['UNKNOWN'])
        self.assertEqual(event['costs']['entry']['samples']['known_order_types'],0)
        plan=F.reevaluation_proposal(event,F.model_versions(event,self.policy),self.baseline,scenario='stress')
        self.assertEqual(plan['status'],'WAITING_VERIFIED_COST_APPLICABILITY_SCOPE')

    def bridge_inputs(self):
        tables={'trades':[{**self.trade,'strategy':self.round['strategy_class']}],'orders':deepcopy(self.orders)}
        snapshot=sha256(json.dumps(tables,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode())
        event={**self.round,'snapshot_sha256':snapshot}
        run={k:event[k] for k in ('run_id','package_sha256','strategy_class','mode')}
        obs={'reconciliation':'PASS','source_at':event['observed_at'],'collected_at':'2026-10-25T08:01:00Z','snapshot_sha256':snapshot}
        base={'run_id':event['run_id'],'state':'OBSERVED','source_at':event['observed_at'],'events':[event]}
        return run,obs,tables,base

    def bridge(self,*args):
        import executor
        with patch.dict(sys.modules,{'executor.cost_observation_v1':native}),patch.object(executor,'cost_observation_v1',native,create=True):
            return P.native_cost_projection(*args,source_scope=self.source_scope)

    def test_native_optional_bridge_binds_tables_and_never_changes_original_rounds(self):
        args=self.bridge_inputs();before=deepcopy(args)
        result=self.bridge(*args)
        self.assertEqual(result['state'],'VISIBLE_COSTS_PROJECTED')
        self.assertEqual(len(result['events']),1);self.assertEqual(result['errors'],[])
        self.assertEqual(args,before)
        event=result['events'][0]
        self.assertEqual(event['costs']['entry']['notional_state'],'UNKNOWN')
        self.assertEqual(event['costs']['entry']['reference_state'],'UNKNOWN')
        self.assertEqual(self.bridge(*args)['events'][0]['event_id'],event['event_id'])
        self.assertIn('NOT_COMPLETE_STREAM',result['coverage'])

    def test_optional_bridge_bad_cost_does_not_erase_old_round_or_starve_next(self):
        run,obs,tables,base=self.bridge_inputs()
        base['events'].insert(0,{**base['events'][0],'trade_id':True})
        before=deepcopy(base)
        result=self.bridge(run,obs,tables,base)
        self.assertEqual(result['state'],'PARTIAL');self.assertEqual(len(result['events']),1)
        self.assertEqual(len(result['errors']),1);self.assertEqual(base,before)
        bad=deepcopy(tables);bad['orders'][0]['average']='unexpected'
        result=self.bridge(run,obs,bad,base)
        self.assertEqual(result['state'],'UNKNOWN');self.assertEqual(result['events'],[])
        self.assertEqual(base,before)

    def test_optional_bridge_missing_actual_collection_time_and_bound_wait_without_mutation(self):
        run,obs,tables,base=self.bridge_inputs();before=deepcopy(base)
        del obs['collected_at']
        result=self.bridge(run,obs,tables,base)
        self.assertEqual(result['state'],'UNKNOWN');self.assertEqual(base,before)
        run,obs,tables,base=self.bridge_inputs();base['events']*=33;before=deepcopy(base)
        result=self.bridge(run,obs,tables,base)
        self.assertEqual(result['state'],'UNKNOWN');self.assertEqual(base,before)


if __name__=='__main__':unittest.main(verbosity=2)
