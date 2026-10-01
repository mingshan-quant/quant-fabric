"""Offline preparation entry. Never admits, registers, dispatches or runs a strategy."""
import argparse
import hashlib
import json
from pathlib import Path

B = Path(__file__).resolve().parent
HOUR = 3600000
PAIRS = ['BNB/USDT:USDT', 'BTC/USDT:USDT', 'ETH/USDT:USDT']
PINNED = {
    'research-spec.json': '014480a0d986a4d211b39cfb8bec1b2ed73340c3a3d2ba07cf6b317a8e67644e',
    'events-precommit.json': 'e8fd2acc657dfdce7b17abbae2282248c5161cc40a72247848dfa1556d9da1a6',
    'necessary-allocation.json': '1b8ccfb3d1bb9489f70ab19980d06c8fc4c3ce784ea094f7c1078d6a51447577',
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(relative, value):
    p = B / relative
    p.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2, allow_nan=False) + '\n').encode()
    if p.exists():
        assert p.read_bytes() == data, 'immutable_preparation_output_changed:' + relative
    else:
        with p.open('xb') as f:
            f.write(data)
    return {'path': relative, 'sha256': sha(p)}


def prepare():
    frozen = B / 'frozen'
    frozen.mkdir(exist_ok=True)
    for name, expected in PINNED.items():
        source = B.parent / name
        assert sha(source) == expected, 'predecessor_preimage_changed:' + name
        target = frozen / name
        if not target.exists():
            with target.open('xb') as f:
                f.write(source.read_bytes())
        assert sha(target) == expected
    spec = json.loads((frozen / 'research-spec.json').read_bytes())
    events = json.loads((frozen / 'events-precommit.json').read_bytes())['rows']
    assert len(events) == 73
    schedule = []
    for e in events:
        t = e['timestamp_ms']
        corrected = 1 if e['relative_basis_z'] > 0 else -1
        schedule.append({'event_timestamp_ms': t, 'feature_available_ms': t+HOUR,
                         'entry_ms': t+2*HOUR, 'exit_ms': t+3*HOUR,
                         'legacy_sign': e['event_sign'], 'corrected_sign': corrected,
                         'signed_notionals_usdt': {
                             'legacy': dict(zip(PAIRS, [100*e['event_sign'], -50*e['event_sign'], -50*e['event_sign']])),
                             'corrected': dict(zip(PAIRS, [100*corrected, -50*corrected, -50*corrected]))}})
    schedule_ref = write('frozen/schedule.json', {'scope':'feature_only_no_returns', 'events':schedule})
    start, end = events[0]['timestamp_ms'], events[-1]['timestamp_ms']+4*HOUR
    timestamps = {e['event_timestamp_ms']: e for e in schedule}
    adjacent = [(e, timestamps[e['event_timestamp_ms']+HOUR]) for e in schedule if e['event_timestamp_ms']+HOUR in timestamps]
    supply = json.loads((B / 'supply-readback.json').read_bytes())
    source = json.loads((B / 'data-source-readback-r2.json').read_bytes())
    required = []
    for pair in PAIRS:
        for component in ('ohlcv','mark','funding'):
            suffix = {'ohlcv':'futures','mark':'mark','funding':'funding_rate'}[component]
            retained = next((s for s in source['sources'] if pair.startswith('BNB/') and s['path'].endswith('-'+suffix+'.feather')), None)
            proof_key = pair.split('/')[0].lower()+'_'+component+'_1h'
            proof = supply['research_input_state'].get(proof_key, {})
            required.append({'pair':pair,'component':component,'timeframe':'1h',
                             'artifact_path':'data/futures/'+pair.replace('/','_').replace(':','_')+'-1h-'+suffix+'.json',
                             'start_inclusive_ms':start,'end_exclusive_ms':end,
                             'existing_exact_bound_source':retained,
                             'latest_public_input_proof':proof,
                             'ready_for_fixed_window':False,
                             'materialization_source':None,
                             'required_proof':'complete ordered actual OHLCV/mark bars; funding settlement history plus completeness receipt, no fixed-8h or zero-fill assumption'})
    data_ref = write('required-inputs.json', {'schema':'research_preparation_input_requirements_v1',
        'spec_semantic_sha256':spec['semantic_sha256'], 'feature_event_reference':schedule_ref,
        'public_feature_checks':supply['public_features'],'required_components':required,
        'data_policy':'No fill, no partial basket, no substitution, no stale-window reuse',
        'ready':False,'claim_scope':'existing Hub binding sources and public input proofs only; not an exhaustive claim that data exist nowhere'})
    old_task_path = B / 'source/11_packages/research_programs/carry-cashflow-development-20260909-v10/calendar_control.task.json'
    cash = json.loads(old_task_path.read_bytes())['params']['cashflow_evidence_contract']
    cash['max_trades'] = 219
    cash['preregistered_stress']['registration_id'] = spec['spec_id']
    cost_ref = write('cashflow-contract.json', {'native_cashflow_evidence_contract':cash,
        'model':'native actual exported entry/exit notionals and signed funding; explicit slippage overlay only',
        'fee_and_slippage_truth':'pre_registered_assumption_not_account_realized_history',
        'assumption_provenance':{'v10_task_sha256':sha(old_task_path)},
        'no_account_credentials_required_for_assumption_based_calibration':True,
        'funding_boundary':'installed 2026.8 calculate_funding_fees uses [open,close] inclusive',
        'adjacent_boundary_warning':'Separate trades sharing a settlement can both include it. Do not claim physical basket settlement conservation without an explicitly reviewed boundary policy and pairing executor.',
        'fee_formula':'abs(amount*open_rate)*0.0005 + abs(amount*close_rate)*0.0005',
        'base_overlay_formula':'native_profit_abs - abs(amount*open_rate)*0.0005 - abs(amount*close_rate)*0.0005',
        'stress_overlay_formula':'native_profit_abs - abs(amount*open_rate)*0.001 - abs(amount*close_rate)*0.001',
        'funding_formula':'-signed_amount * actual_settlement_mark * actual_settled_rate; sum only verified included settlements',
        'native_arithmetic_unit_evidence':'funding-boundary-results.json',
        'not_economic_evidence':True})
    params = {'research_only':True,'require_trade_cashflows':True,'require_native_execution_contract_v1':True,
              'candidate_stage':'discovery','live_forbidden':True,'dry_run_forbidden':True,'deploy_forbidden':True,
              'external_fetch_forbidden':True,'auto_download_missing_data':False,
              'artifact_deploy_scope':'ephemeral_research_only','generated_by':'governed_research_program_v1',
              'experiment_kind':'EVALUATOR_CALIBRATION','experiment_type':'PARAMETER',
              'independent_mechanism_increment':False,'evidence_authority_class':'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
              'market_type':'futures','trading_mode':'futures','margin_mode':'isolated','exchange':'binanceusdm',
              'pair':PAIRS[0],'pairs':PAIRS,'data_pairs':PAIRS,'timeframe':'1h',
              'timerange':str(start//1000)+'-'+str(end//1000),'initial_balance':1000,
              'stake_amount':100,'max_open_trades':3,'leverage':1,'stake_currency':'USDT',
              'fee':0.0005,'slippage_assumption':0.0005,'stress_slippage_assumption':0.001,
              'timeout_seconds':1800,'backtest_cache_policy':'none',
              'cashflow_evidence_contract':cash,'research_input_artifact':None,
              'deterministic_validator_metadata':None,'require_cashflow_worker_identity':None,
              'strategy_file_content':None,'strategy_artifact_sha256':None,'strategy_contract_sha256':None}
    templates = []
    for arm, classname in [('legacy','QFBasisLegacyCalibration'),('corrected','QFBasisCorrectedCalibration')]:
        p=dict(params, strategy=classname,strategy_class=classname,
               parameter_set={'schedule_reference':schedule_ref,'arm':arm,'holding_hours':1})
        templates.append(write('native-fields/'+arm+'.task-template.json',{
            'task_id':'PREPARATION-ONLY-'+spec['spec_id']+'-'+arm,
            'task_type':'freqtrade_min_backtest','target_node':'local-01',
            'required_capabilities':['freqtrade_structured_backtest','freqtrade_trade_cashflow_evidence_v1','freqtrade_native_execution_conformance_v1123_108'],
            'require_worker_version':None,'params':p}))
    entry = {
        'schema':'research_preparation_entry_v1','status':'TECHNICAL_INPUTS_FROZEN_NATIVE_EXACT_EXECUTION_BLOCKED',
        'dispatch_allowed':False,'live_task_writes':False,'formal_acceptance':False,
        'role':'Builder-side challenger','spec_id':spec['spec_id'],'spec_semantic_sha256':spec['semantic_sha256'],
        'preserved_predecessor_sha256':PINNED,'schedule':schedule_ref,'data_requirements':data_ref,'cost_contract':cost_ref,
        'native_field_templates':templates,'templates_are_not_registered_tasks':True,
        'reuse':{'program_builder':'research_program_controller.build_task',
                'program_kind':'EVALUATOR_CALIBRATION','worker_handler':'WorkerClient._execute_freqtrade_min_backtest -> _run_structured_backtest',
                'cashflow':'qf_research_cashflow._trade/build_cashflow_evidence',
                'native_verifier':'qf_native_execution_contract.check_execution',
                'sizing':'static pairs supported; custom_stake_amount can return 100/50/50, but exact amounts require native precision/minimum-order checks'},
        'completed_engineering':['73 exact event/sign/timing/notional schedules frozen without returns',
            'native fields and preflight barrier exercised with deterministic stubs',
            'cashflow assumptions and actual-notional formulas mapped to existing implementation',
            'installed funding boundary tested on synthetic values',
            'existing bound source timestamps and public input proofs checked for exact window'],
        'remaining_engineering':[
            {'id':'EXACT_PAIRED_EXECUTION','blocking':True,'scope':'beyond_current_branch',
             'detail':'Registered producer only accepts freqtrade_min_backtest; one strategy per task/export. No existing one-job paired comparator is exposed. Two standalone runs would also violate current one-job protocol; not authorized or proposed as an automatic fallback.'},
            {'id':'SAME_BAR_REENTRY','blocking':True,'scope':'beyond_current_branch',
             'detail':'Engine handles entries before exits and repeats only for opposite-direction reversal. Unchanged 73-event calendar cannot be represented exactly by one ordinary per-arm native strategy.',
             'adjacent_event_pairs':len(adjacent),'same_direction_legacy':sum(a['legacy_sign']==b['legacy_sign'] for a,b in adjacent),
             'same_direction_corrected':sum(a['corrected_sign']==b['corrected_sign'] for a,b in adjacent)},
            {'id':'NINE_COMPONENT_WINDOW_SUPPLY','blocking':True,'scope':'existing_artifact_supply_can_complete_when_authorized',
             'detail':'BNB-only exact Hub bindings end in August; September mark/funding and three-asset raw artifact bundle unproven. BTC/ETH public OHLCV proofs end before last fixed event; ready flag is not exact-window proof.'},
            {'id':'RECEIVER_IDENTITY_AND_METADATA','blocking':True,'scope':'after_main_freeze_and_exact_executor_choice',
             'detail':'Pin final Worker bytes (do not borrow live v111/v112 hashes as proof), three-symbol metadata bundle, strategy and execution contract, nine-component input manifest. Unresolved fields remain null, never fabricated.'},
            {'id':'METERING','blocking':True,'scope':'exact_executor_contract',
             'detail':'Existing Worker has process started_at/finished_at and timeout; per-job CPU seconds and paired-job execution-start fence must be provided by chosen existing accounting path or small scoped integration. No current execution occurred; no CPU billing claim.'}],
        'remaining_governance':[
            {'id':'LEGAL_REOPEN','detail':'Existing basis family/operator negative history retained; scoped authorized REOPEN/provenance, not renaming or code hash change.'},
            {'id':'OWNER_ALLOCATION','detail':'Original 2x1800s/1proposal/CNY1 remains NOT_GRANTED. Prior smaller 1 paired job <=1800s candidate also NOT_GRANTED/NOT_REQUESTED. No request or global no-budget claim.'},
            {'id':'EXECUTION_SEMANTICS_APPROVAL','detail':'Review exact executor and settlement boundary before admission; do not silently drop adjacent events, change to 5m, extend holding, allow overlap, or split into two charged runs.'}],
        'allocation_unchanged':{'jobs':1,'total_wall_seconds_cap':1800,'concurrency':1,'automatic_retries':0,'model_calls':0,'added_spend_cny':0,'status':'CANDIDATE_NOT_GRANTED_NOT_REQUESTED'},
        'next_consumable_action':'Use required-inputs.json as exact artifact-supply contract; use native-fields only as type-checked interface prototypes. Main must decide separate narrowly scoped exact paired executor integration; this branch does not build it.',
        'dry_run_command':'python3 -B entrypoint.py check; python3 -B test_preparation.py',
    }
    return write('ENTRY.json',entry)


def check():
    path=B/'PREPARED-INPUT.json'
    entry=json.loads((path if path.exists() else B/'ENTRY.json').read_bytes())
    for name, expected in entry['preserved_predecessor_sha256'].items():
        assert sha(B/'frozen'/name)==expected
    refs=[entry['schedule'],entry['cost_contract'],*entry['native_field_templates']]
    if 'components' in entry:
        refs.extend(entry['components'])
        refs.extend([entry['guard_receipt'],entry['pre_fetch_history'],*entry['tests'].values()])
        refs=[r for r in refs if isinstance(r,dict) and 'path' in r]
    else:
        refs.append(entry['data_requirements'])
    for ref in refs:
        assert sha(B/ref['path'])==ref['sha256']
    assert entry['dispatch_allowed'] is False
    print(json.dumps({'status':entry['status'],'integrity':'PASS','dispatch_allowed':False,
                      'data_ready':entry.get('data_ready',False),'exact_executor_ready':entry.get('exact_executor_ready',False),
                      'engineering_blockers':[x['id'] for x in entry['remaining_engineering']],
                      'governance_blockers':[x['id'] for x in entry['remaining_governance']]},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['prepare','check'])
    args=parser.parse_args()
    if args.mode=='prepare':print(json.dumps(prepare()))
    else:check()
