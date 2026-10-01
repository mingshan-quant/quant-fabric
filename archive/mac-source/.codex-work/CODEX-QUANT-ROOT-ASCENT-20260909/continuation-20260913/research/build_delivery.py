"""Build the single preregistration and scoped, explicitly ungranted allocation."""
import ast
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path

B=Path(__file__).resolve().parent
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def file_sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(name,x):
    p=B/name
    with p.open('x') as f:json.dump(x,f,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)
    return {'path':name,'sha256':file_sha(p)}

public=json.loads((B/'public-data-authority.json').read_bytes())
initial=json.loads((B/'readback-initial.json').read_bytes())
grammar=json.loads((B/'grammar-readback.json').read_bytes())
sign=json.loads((B/'behavior-operator-sign/RESULTS.json').read_bytes())
response=json.loads((B/'behavior-local-candidate-r2/RESULTS.json').read_bytes())
behavior=json.loads((B/'behavior-current/RESULTS.json').read_bytes())
state=initial['public_precommit']['projection']
op='cross_asset_basis_crowding'
rows=[r for r in public['feature_rows'] if op in r['operator_candidates'] and r['timestamp_ms']+3*3600000<=public['last_panel_ms']]
assert len(rows)==73
events={'kind':'PUBLIC_FEATURE_ONLY_CALIBRATION_PRECOMMIT_NOT_ADMITTED',
        'source_dataset_sha256':public['diagnostics']['source_sha256'],
        'source_readback_sha256':file_sha(B/'public-data-authority.json'),
        'selection':'basis members of captured newest 96 feature events, retaining only t+3h <= closed public panel end',
        'rows':rows,'selected_count':len(rows),'outcomes_included':False}
event_ref=write('events-precommit.json',events)
definition=next(o for o in state['pending_candidate']['task_params']['input_artifact'].get('operators',[]) if o.get('operator_id')==op) if state['pending_candidate']['task_params']['input_artifact'].get('operators') else {
    'operator_id':op,'economic_axis':'relative_perpetual_basis_crowding',
    'trigger':'abs(bnb_basis_z_minus_btc_eth_mean)>=1.25','event_sign':'sign(bnb_basis_z_minus_btc_eth_mean)'}
identity={'mechanism':definition,'information_source':'existing_public_usdm_microstructure_1h',
          'intervention':'replace shared precedence sign with declared per-operator sign; event set unchanged',
          'window':{'event_sha256':event_ref['sha256'],'first_ms':rows[0]['timestamp_ms'],'last_ms':rows[-1]['timestamp_ms']},
          'payoff':'BNB minus equal-weight BTC/ETH one-hour holding, full three-leg cashflows',
          'sample_class':'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS'}
semantic=digest(identity)
spec={
 'schema_version':'qf_research_readiness_spec_v1','same_mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
 'continuation':'QF-20260913-INTEGRATED-R1-VERIFICATION-CAPACITY-CONTINUATION',
 'spec_id':'QF-R1-BASIS-SIGN-CALIBRATION-'+semantic[:16],
 'status':'SPEC_PREPARED_NOT_ADMISSION_READY','creates_task':False,'dispatch_allowed':False,
 'question':'On the fixed 73 public basis-crowding events, does replacing legacy co-occurrence precedence sign with the advertised basis sign change aggregate full-cost one-hour BNB-relative cashflow by at least 1 USDT under both base and stress costs?',
 'why_this_one':'Four observed basis sign conflicts in the current 96-row public packet, with unchanged aggregate positive-count, expose a measurement ambiguity. This is one evaluator correction, not an enumerated parameter search or a fresh alpha claim.',
 'kind':'EVALUATOR_CALIBRATION','independent_mechanism_increment':False,
 'semantic_identity':identity,'semantic_sha256':semantic,'mechanism_definition_sha256':digest(definition),
 'parent':{'family_id':state['family_id'],'operator_id':op,'state_source_sha256':initial['public_precommit']['source_file_sha256'],
           'source_dataset_sha256':state['metadata']['dataset_sha256'],'old_precommit_sha256':state['pending_candidate_sha256'],
           'preserve_all_prior_trial_charges_and_outcomes':True},
 'dedup':{'key':'evaluator-calibration:'+semantic,'renaming_or_code_hash_change_is_not_new_mechanism':True,
          'required_check':'Existing compiler research_identity_projection/logical_research_lineage_key and governed program semantic identity; keep original family/operator and attach signed lawful REOPEN/replication provenance, never fake a new family.',
          'existing_new_opportunity_status':grammar['research_opportunity_compiler_state.json']['public_projection']['status'],
          'existing_new_opportunity_reason':grammar['research_opportunity_compiler_state.json']['public_projection']['reason'],
          'governance_reopen_receipt':None,'owner_allocation_receipt':None},
 'data':{'events':event_ref,'dataset_path':'/opt/quant-fabric/14_ledgers/usdm_microstructure_1h.jsonl',
         'dataset_sha256':public['diagnostics']['source_sha256'],'raw_records_read':public['diagnostics']['records_read'],
         'duplicate_rows_removed':public['diagnostics']['duplicate_rows_removed'],'aligned_rows':public['panel_count'],
         'public_feature_events':public['feature_event_count'],'public_panel_end_ms':public['last_panel_ms'],
         'read_path':'v81_information_gain_controller.load_panel -> lagged/current zscore only -> compact_visible_summary; no protected escrow or Forward/OOS outcomes',
         'minimum_matched_events':60,'precommitted_events':len(rows),'counts_are_not_independent_observation_proof':True,
         'supply_gap_policy':'No fill, no partial basket, no asset substitution. Missing required exact-window component blocks the entire paired comparison before a charged start.',
         'full_cost_input_manifest':None,'full_cost_input_manifest_sha256':None},
 'arms':[
   {'arm':'legacy_sign_control','sign':'captured event_sign, matching existing deleveraging > flow > basis precedence',
    'response':'continuation','producer_sha256':sign['preimage_sha256']},
   {'arm':'operator_sign_correction','sign':'sign(relative_basis_z)','response':'continuation',
    'producer_candidate_sha256':sign['candidate_sha256']}],
 'execution_protocol':{'one_paired_job_not_two_trials':True,'holding_hours':1,
    'why_one_hour':'Smallest existing precommitted horizon and public data cadence; chosen to isolate sign binding, not selected on a measured outcome.',
    'feature_available_at':'t+1h after closed hourly bucket','entry':'t+2h next hourly open after one full bucket of publication lag',
    'exit':'t+3h hourly open','basket_signed_notional_USDT':{'BNB':'100 * arm_sign','BTC':'-50 * arm_sign','ETH':'-50 * arm_sign'},
    'gross_notional_USDT':'200','leverage':'1','one_basket_at_a_time':True,'parameter_search':False,
    'baseline_reuse':'Reuse the exact legacy sign algorithm, event IDs, cost schedule and reporting contract. Do not re-label historic 14 trades or consume their outcomes as this comparison.',
    'authorized_worker_native_implementation_identity':None},
 'costs':{'accounting':'gross cashflow - actual-notional entry/exit fees - adverse slippage + signed actual funding settlements; report every leg and basket total',
    'quantity':'abs(initial_notional)/entry_reference_price, fixed until exit',
    'fee_amount':'abs(quantity*entry_fill_price)*entry_fee_rate + abs(quantity*exit_fill_price)*exit_fee_rate',
    'fee_per_side_assumption':'0.0005','base_slippage_per_side_assumption':'0.0005','stress_slippage_per_side_assumption':'0.001',
    'assumption_source':'existing frozen v10 cost_model; not a verified historical account commission or realized slippage',
    'slippage_application':'adverse buy/sell fills OR explicit adjustment, never both; fees use actual filled notionals',
    'funding':'-signed_quantity * settlement_mark * actual_settled_rate for each held leg and payment timestamp; no 8h proxy',
    'funding_boundary':'Freeze and verify native engine settlement inclusion semantics before admission; no guessed boundary',
    'actual_account_fee_schedule':None,'actual_historical_slippage':None,'actual_funding_and_mark_inputs':None,
    'full_actual_costs_verified':False,'nontrading_costs':'Worker wall/CPU seconds, output bytes, model requests/tokens and added account spend separately metered; no new paid service.',
    'no_profit_claim_from_default_backtest':'Freqtrade defaults do not establish actual slippage; an explicit cost overlay is required.'},
 'decision':{'primary':'sum(corrected_net_cashflow - legacy_net_cashflow) over matched events',
    'materiality_USDT':'1.00','reconciliation_tolerance_USDT':'0.00000010',
    'material':'absolute delta >=1 USDT in both base and stress with agreeing delta signs: mark legacy sign measurement nonportable; retain negative-history lineage and stop.',
    'small':'absolute delta <1 USDT in both schedules: deprioritize sign mismatch as a material economic explanation in this window; still keep engineering fix; stop.',
    'mixed':'Otherwise mixed/sensitivity result; stop without more variants.',
    'thin':'Fewer than 60 complete matched events is insufficient validation, never strategy failure or a request to tune thresholds.',
    'engineering':'No consumable experiment is supply/grammar/authority/engineering failure, not economic rejection.',
    'economic_negative':'Valid full-cost negative values apply only to this exposed calibration, not all research opportunities.',
    'promotion':'No independent OOS, Forward, live, or profit promotion; no automatic next trial.'},
 'metering_preregistration':{'expected_model_requests':0,'automatic_retries':0,'execution_fence':'one immutable allocation + semantic ID; claim consumes one start even if no result, reconcile before any retry; no refund',
    'required_pre_start':['Owner allocation reference and exact cap','lawful same-lineage calibration/REOPEN provenance','native handler/package/source hashes','complete data/price/funding/mark/fee contract hashes','paired-arm executable identity','task/claim/generation/lease identity'],
    'required_result':['start/end UTC','monotonic wall seconds','process CPU seconds','peak working set','data/code/spec hashes','all leg fills/notionals/fees/slippage/funding','per-event paired cashflows','base and stress arithmetic','model-call count zero','output bytes','actual incremental spend and receipt source','classification and next receiver']},
 'blockers':[
    'AUTHORITY: attachment candidate NOT_GRANTED; scoped registered v6-v10 expire 2026-09-12T05:50Z; v10 allocation settled at commit2865; no new grant found through current registered-program and canonical command readpaths, not a global no-budget claim.',
    'LINEAGE: all three v81 operators already observed; unchanged real phase terminal, ordinary producer emits no candidate. REOPEN label alone is not authority; preserve blacklist and original family.',
    'INPUT: current publication bindings are BNB-only, latest declared window ends 2026-08-29. No verified three-asset OHLCV/mark/actual-funding bundle for the frozen September event window in this readpath.',
    'COST: historical per-account fee/fill/slippage truth not supplied; existing 5bp rates are assumptions. Full actual-cost claim blocked, even though accounting is specified.',
    'GRAMMAR/WORKER: generic compiler only emits unobserved typed opportunities; v81 emits one operator/response/horizon, not a paired three-leg full-cost calibration. Existing governed program supports EVALUATOR_CALIBRATION, but this exact registered paired job and native cashflow conformance are not materialized or accepted.',
    'CODE: two local candidates are Builder tests only and not shared-production deployments or Hermes independent Acceptance. New sign schema requires scoped integration/independent review; old escrow computations stay unchanged.'
 ],
 'receiver':'Main integrates; existing Hermes research governance admits only after every prerequisite; Owner retains budget decision. No Owner request issued by this branch.'}
spec_ref=write('research-spec.json',spec)
original_budget=B.parent.parent/'integrated-20260912/frozen/budget-candidate.json'
assert file_sha(original_budget)=='304586744a00a273d83c5bfa8bbff08d610d6c5838240fe7456a9c79994738d9'
allocation={'kind':'CANDIDATE_ONLY_NOT_GRANTED_NOT_REQUESTED','spec':spec_ref,'semantic_sha256':semantic,
 'necessary_upper_bound':{'logical_calibration_questions':1,'paired_worker_jobs':1,'seconds_total':1800,
 'concurrency':1,'automatic_retries':0,'proposal_model_calls':0,'other_model_calls':0,'max_input_tokens':0,
 'max_output_tokens':0,'maximum_additional_account_spend_CNY':0,'maximum_result_bytes':67108864,'third_trial':False},
 'candidate_parent_sha256':file_sha(original_budget),'original_2x1800_1proposal_CNY1_candidate_granted':False,
 'does_not_allocate_or_refund_prior_v10':True,'no_second_job_preallocated':True,
 'conditions':spec['blockers'],'actual_owner_receipt':None,'request_owner_now':False}
allocation_ref=write('necessary-allocation.json',allocation)
authority=write('budget-readiness.json',{'kind':'SCOPED_LIVE_AUTHORITY_AUDIT_NOT_GLOBAL_BUDGET_CLAIM',
 'at':grammar['at'],'canonical_head_commit':grammar['head_commit'],
 'readpaths':['09_configs/research_programs_v1.json','each registered v6-v10 program.json and declared OWNER_GRANT.txt','canonical commands+commits read-only snapshot','canonical tasks for registered program identities'],
 'registered_programs_total':5,'unexpired_registered_programs':0,'new_authority_commands_found':0,
 'all_authority_command_types':grammar['recent_authority_command_counts'],'new_attachment_grant':False,
 'historical_v10_remaining':0,'settlement_commit':2865,'other_authority_outside_these_readpaths':'NOT_ASSERTED',
 'observations':['research_program_state is stale 2026-09-12T05:45 and still WAIT_RESULT_CUSTODY_OR_REPAIR; current canonical settlement is decisive for that one allocation'],
 'evidence_refs':[{'path':'public-data-authority.json','sha256':file_sha(B/'public-data-authority.json')},{'path':'grammar-readback.json','sha256':file_sha(B/'grammar-readback.json')}]} )
summary={'kind':'BUILDER_CHALLENGER_RESEARCH_READINESS_NOT_ACCEPTANCE','spec':spec_ref,'allocation':allocation_ref,'authority':authority,
 'raw_behavior':{'path':'behavior-current/RESULTS.json','sha256':file_sha(B/'behavior-current/RESULTS.json'),'passed':behavior['passed'],'total':behavior['total']},
 'local_candidate_tests':[{'path':'behavior-local-candidate-r2/RESULTS.json','sha256':file_sha(B/'behavior-local-candidate-r2/RESULTS.json'),'passed':12,'total':12},
 {'path':'behavior-operator-sign/RESULTS.json','sha256':file_sha(B/'behavior-operator-sign/RESULTS.json'),'passed':8,'total':8}],
 'local_only_candidates':[{'name':'response-schema','preimage_sha256':response['preimage_sha256'],'candidate_sha256':response['candidate_sha256'],'diff_sha256':response['diff_sha256'],'diff':'candidate/response-schema.patch'},
 {'name':'operator-sign','preimage_sha256':sign['preimage_sha256'],'candidate_sha256':sign['candidate_sha256'],'diff_sha256':sign['diff_sha256'],'diff':'candidate/operator-sign.patch'}],
 'remaining_condition':'Owner finite allocation + lawful same-lineage calibration decision + exact-window full costs/input/native executor identity + scoped independent integration review. Budget alone does not close the input/grammar gaps.',
 'actual_model_calls':0,'economic_dispatches':0,'economic_results':0,'shared_production_writes':0,'formal_acceptance':False,
 'historical_003_reexecuted':False,'third_trial':False,'owner_request_issued':False,
 'harness_development_note':'First Mac-only candidate harness run stopped before a stub call with NameError(copy); import corrected in r2, previous empty directory retained. Not a production defect or economic attempt.'}
summary_ref=write('research-reference.json',summary)
print(json.dumps({'spec':spec_ref,'allocation':allocation_ref,'reference':summary_ref,'semantic_sha256':semantic,'selected_events':len(rows)},indent=2))

if __name__=='__main__':pass
