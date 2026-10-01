"""Freeze the prepared-input entry after canonical guarded collection; no execution."""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path

from entrypoint import B, PINNED, sha, write

old=B/'ENTRY.json'
assert sha(old)=='1ca1ade71a4b8c4b6765bfc552aa8d7e90a7f603eaf38cf14ac60c7bdd7d08cc'
prior=json.loads(old.read_bytes())
receipt=json.loads((B/'guarded-public-fetch-receipt.json').read_bytes())
assert receipt['all_nine_complete'] and len(receipt['guard_events'])==9
assert all(e['category']=='HTTP_OK' and e['status']==200 for e in receipt['guard_events'])
components=[]
checks=[]
for item in receipt['requests']:
    p=B/item['path']
    assert sha(p)==item['sha256']
    rows=json.loads(p.read_bytes())
    if item['component']=='funding':
        for r in rows:
            assert r['symbol']==item['symbol'] and type(r['fundingTime']) is int
            assert Decimal(r['fundingRate']).is_finite()
            assert Decimal(r['markPrice']).is_finite() and Decimal(r['markPrice'])>0
        shape='native official funding objects; fundingTime milliseconds, signed fundingRate, actual settlement markPrice; unchanged strings'
        offsets=sorted({r['fundingTime']%3600000 for r in rows})
        extra={'settlement_hour_offsets_ms':offsets,
               'native_join_note':'Existing engine combines funding and mark on exact timestamp. Preserve actual settlement timestamp and returned settlement mark; do not directly inner-join millisecond-offset events to hourly mark bars or silently snap them.'}
    else:
        for r in rows:
            assert type(r[0]) is int and r[6]==r[0]+3599999
            o,h,l,c,v=[Decimal(r[n]) for n in range(1,6)]
            assert all(x.is_finite() for x in (o,h,l,c,v))
            assert min(o,h,l,c)>0 and v>=0 and l<=min(o,c)<=max(o,c)<=h
        shape='native official kline arrays; [0] open milliseconds [1:5] OHLC strings [5] volume string [6] close milliseconds; unchanged'
        extra={}
    checks.append({'id':item['symbol']+'_'+item['component'],'rows':len(rows),'pass':True})
    components.append({k:item[k] for k in ('symbol','component','path','sha256','rows','first_ms','last_ms','window_complete')}|{'format':shape,**extra})
for name,h in PINNED.items():assert sha(B/'frozen'/name)==h
schedule=json.loads((B/'frozen/schedule.json').read_bytes())['events']
for event in schedule:
    assert event['entry_ms']==event['feature_available_ms']+3600000
    assert event['exit_ms']==event['entry_ms']+3600000
    for arm in ('legacy','corrected'):
        assert sum(abs(x) for x in event['signed_notionals_usdt'][arm].values())==200
checks.append({'id':'frozen_73_event_sign_time_and_notional_identity','rows':len(schedule),'pass':len(schedule)==73})
quality=write('prepared-input-quality-results.json',{'checks':checks,'passed':len(checks),
    'no_return_or_pnl_computation':True,'economic_tasks':0,'model_calls':0,
    'funding_completeness':'Complete as returned by one bounded official history request below limit for each asset; not an independently audited account ledger.',
    'mark_semantics':'actual settlement mark is preserved from funding response; hourly mark candles separately retained'})
start,end=receipt['start_inclusive_ms'],receipt['end_exclusive_ms']
utc=lambda x:datetime.fromtimestamp(x/1000,tz=timezone.utc).isoformat()
result={
    'schema':'prepared_research_input_v1',
    'status':'PREPARED_INPUT_COMPLETE_NOT_EXECUTABLE_NOT_ADMITTED',
    'spec_id':prior['spec_id'],'spec_semantic_sha256':prior['spec_semantic_sha256'],
    'data_ready':True,'types_and_cost_boundaries_tested':True,'exact_executor_ready':False,
    'dispatch_allowed':False,'task_created':False,'formal_acceptance':False,'role':'Builder-side challenger',
    'pre_fetch_history':{'path':'ENTRY.json','sha256':sha(old),'superseded_fields':['September raw-source absence; now guarded inputs acquired','generic full-cost missing description; now explicit cost and adapter boundaries']},
    'preserved_predecessor_sha256':PINNED,'schedule':prior['schedule'],
    'fixed_event_count':73,'window':{'start_inclusive_ms':start,'end_exclusive_ms':end,'start_utc':utc(start),'end_utc':utc(end),'hourly_rows_per_asset_component':218},
    'components':components,'guard_receipt':{'path':'guarded-public-fetch-receipt.json','sha256':sha(B/'guarded-public-fetch-receipt.json')},
    'source_custody':{'unguarded_diagnostic_requests':9,'canonical_guarded_requests':9,'total_public_gets':18,
        'direct_fetch_limitation':'Initial 9 GETs did not use guard, disclosed immediately once identified; their receipt is diagnostic only. Canonical guarded pass subsequently succeeded with identical bytes, no bypass/reset/ban override.',
        'shared_effects':'canonical guard reservation/response accounting only; no shared task/budget/index/config/package edits'},
    'native_field_templates':prior['native_field_templates'],'templates_are_not_executable':True,
    'existing_entry':{'program':'research_program_controller.build_task; kind EVALUATOR_CALIBRATION',
        'task_type':'freqtrade_min_backtest','target_node':'local-01',
        'worker':'_execute_freqtrade_min_backtest -> _run_structured_backtest',
        'reusable_fields':['static pairs: BNB/BTC/ETH','initial_balance','fee','stake_amount','max_open_trades','leverage','cashflow_evidence_contract','research_input_artifact','deterministic_validator_metadata'],
        'unsupported_exact_protocol':['no single-job two-arm comparator/paired result contract','one strategy per native export validation','same-bar same-direction close/reopen not represented by ordinary handler','no atomic three-leg basket completeness/paired-event aggregation guarantee']},
    'cost_contract':prior['cost_contract'],
    'cost_boundary':{'ready':'Actual-notional fee and slippage formulas reused; funding source values and actual settlement marks frozen. Account-realized fees/slippage are not required to prepare an assumption-based test.',
        'assumptions':'fee 0.0005/side, base slip 0.0005/side, stress slip 0.001/side; not verified historical account truth',
        'remaining':'Existing funding arithmetic includes both open and close timestamps; raw settlement timestamps have millisecond offsets. Exact comparator must explicitly preserve timing and settlement-mark semantics and prevent accidental double inclusion or lossy hourly join. No economic result computed.'},
    'tests':{'input_quality':quality,
        'existing_interface':{'path':'preparation-test-results-v112.json','sha256':sha(B/'preparation-test-results-v112.json'),'passed':12},
        'funding_boundary':{'path':'funding-boundary-results.json','sha256':sha(B/'funding-boundary-results.json'),'passed':3},
        'worker_readback':{'path':'current-worker-readback.json','sha256':sha(B/'current-worker-readback.json')},
        'positive_boundary_limit':'Deterministic input/config/metadata stubs stop at process boundary; no engine run or Hermes acceptance claim.'},
    'remaining_engineering':[
        {'id':'EXACT_ONE_JOB_COMPARATOR','detail':'A small bounded research-only adapter is still required; none is exposed by the checked existing registered Worker contract. Do not change the 73 events, use parameter_matrix, or split silently into separate economic tasks.'},
        {'id':'REGISTERED_ARTIFACT_AND_EXECUTION_BINDING','detail':'These are prepared raw public inputs, not a native research-input publication. Chosen adapter must pin its schema, three-symbol exchange metadata/quantity precision, strategy/code identity, bundle and receiver hashes; do not fill null native-template fields with placeholders.'},
        {'id':'METERED_START_AND_RESULT_CONTRACT','detail':'Adapter must bind one existing allocation/start fence, total deadline <=1800s, all subwork counted, no retries; export CPU/wall time and bytes with missing measurements UNKNOWN. Paired cashflows must not masquerade as verified native exports.'}],
    'future_adapter_interface':{
        'input':'spec semantic hash + schedule hash + nine exact source hashes + explicit fee/slippage/funding-boundary contract + receiver identity + allocation ID',
        'work':'exactly legacy and corrected arms, same 73 events, three legs/event, fixed t+2h entry and t+3h exit; preserve every event including 25 adjacent-hour pairs; no search, variants, or new hypothesis',
        'reuse':'existing governed program identity/admission, artifact custody and cashflow arithmetic; no new general executor or scheduler requested',
        'output':'paired event_id/arm/pair/amount/entry/exit/actual notionals/fees/slippage/signed settlement rows + matched counts + prescribed delta summary + actual resources; reject incomplete baskets or identity conflicts before decision',
        'checks':'219 leg records per arm, exact paired identity, no missing/duplicate event, no zero-filled funding, native export claims only if truly produced and checked by native path',
        'scope':'future separate small integration, not implemented or dispatched by this branch'},
    'remaining_governance':[
        {'id':'LEGAL_REOPEN','detail':'Keep original observed basis operator/family and negative history; attach scoped authorized REOPEN/provenance before registration. Calibration is not an independent mechanism.'},
        {'id':'OWNER_BUDGET','detail':'No new approval/request. Original 2x1800s/1proposal/CNY1 remains NOT_GRANTED; no global budget absence claim. Data fetch authorization is separate from model/economic budget.'}],
    'allocation_candidate_only':{'jobs':1,'total_seconds_cap':1800,'concurrency':1,'automatic_retries':0,'model_calls':0,'added_spend_cny':0,
        'status':'NOT_GRANTED_NOT_REQUESTED_NOT_SUBMISSION_READY','condition':'Only finalize a metered allocation after exact adapter contract is implementable; not a budget request now.'},
    'stop_condition':'Current authorized data/type/cost preparation complete. No economic execution until exact adapter and binding/metering tests plus legal REOPEN and Owner allocation are satisfied.',
    'entry_command':'python3 -B entrypoint.py check',
}
ref=write('PREPARED-INPUT.json',result)
print(json.dumps(ref))
