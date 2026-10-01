"""Append-only correction, recomputed from retained authenticated native bytes."""
import copy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import zipfile

HERE=Path(__file__).resolve().parent
HUB=HERE/'independent-r55-review/fixtures/hub'
capture=json.loads((HUB.parent/'hub-capture.json').read_bytes())
support=json.loads((HERE/'successor-support.json').read_bytes())
initial=json.loads((HERE/'successor-initial.json').read_bytes())
sha=lambda raw:hashlib.sha256(raw).hexdigest()
digest=lambda x:sha(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode())
policy=json.loads(initial['files']['11_packages/research_supply/economic-loop-c01-governed-successor-01/policy.json']['text'])
template_ref=policy['template'];entry=support[template_ref['path']]
assert sha(entry['text'].encode())==template_ref['sha256']
template=json.loads(entry['text'])
rows=[r for r in capture['evidence_index'] if r['evidence_type']=='freqtrade_native_execution_sources']
assert len(rows)==1
row=rows[0];a=row['producer_attestation']
assert a['attestation_status']=='VERIFIED' and a['runtime_identity_match'] and not a['conflicts']
source='03_evidence/inbox/'+row['stored_as'];raw=(HUB/source).read_bytes()
assert sha(raw)==row['content_sha256']
with zipfile.ZipFile(HUB/source) as z:
    stats_raw=z.read('stats.json')
stats=json.loads(stats_raw,parse_float=Decimal)
assert len(stats['strategy'])==1
strategy=next(iter(stats['strategy'].values()));trades=strategy['trades']
zero=Decimal(0)
native=sum((t['profit_abs'] for t in trades),zero)
assert native==strategy['profit_total_abs']
funding=sum((t['funding_fees'] for t in trades),zero)
fees=sum((t['amount']*(t['open_rate']*t['fee_open']+t['close_rate']*t['fee_close']) for t in trades),zero)
notional=sum((t['amount']*(t['open_rate']+t['close_rate']) for t in trades),zero)
assert all(t['fee_open']==Decimal('.0005') and t['fee_close']==Decimal('.0005') for t in trades)
baseline=native-notional*Decimal('.0005');stress=native-notional*Decimal('.001')
price=native+fees-funding
new=copy.deepcopy(template['model_observations'])
records=next(x['records'] for x in new if x['kind']=='frozen_development_trial_outcome_records_v1')
r=next(x for x in records if x['id']=='r10-c06-run-02')
r.update(native=str(native),fees=str(fees),funding=str(funding),net=str(baseline),stress=str(stress),
         pure_price_pnl=str(price),source_sha256=row['content_sha256'],consumed=False)
findings=next(x['findings'] for x in new if x['kind']=='frozen_development_cost_and_gate_findings_v1')
findings[0]=('r10-c06-run-02 raw only: price '+str(price)+' + funding '+str(funding)+' - fees '+str(fees)+
             ' = native '+str(native)+'; subtract 5.0000bp/side slippage for '+str(baseline)+
             ', or 10.000bp/side alternative stress for '+str(stress)+'. Not evidence that all mechanisms fail.')
review_rel='14_ledgers/research_program_review_dispositions/economic-loop-c01-governed-r10-child-06-run-02.json'
correction={'schema_version':'development_feedback_correction_v1',
    'target_record_id':'r10-c06-run-02',
    'template_reference':template_ref,'original_observations_sha256':digest(template['model_observations']),
    'sample_class':'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS','independent_economic_evidence':False,
    'reason':'Correct retained native trade arithmetic and 5bp/10bp unit labels; no changed cost or evidence cap. Original template and invalid outcome remain immutable.',
    'source_references':[{'path':source,'sha256':row['content_sha256']},
                         {'path':review_rel,'sha256':sha((HUB/review_rel).read_bytes())}],
    'canonical_source':{'task_id':row['task_id'],'claim_id':a['lineage']['claim_id'],
                        'commit_seq':row['_v8_commit_seq'],'evidence_id':row['evidence_id']},
    'recomputation':{'algorithm':'decimal_native_trade_sum_v1','stats_sha256':sha(stats_raw),
        'trades':len(trades),'native_includes_fees_and_signed_funding':True,
        'totals':{k:str(v) for k,v in dict(native=native,fees=fees,funding=funding,
                   pure_price_pnl=price,leg_notional=notional,net=baseline,stress=stress).items()},
        'slippage_per_leg':'0.0005','alternative_stress_per_leg':'0.001',
        'unchanged_failure':'trade_limit_exceeded:4935>1000','formal_consumption':False},
    'corrected_observations':new}
out=HERE/'feedback-correction-r2.json';data=(json.dumps(correction,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
if out.exists():assert out.read_bytes()==data
else:out.write_bytes(data)
print(json.dumps({'path':str(out),'sha256':sha(data),'recomputation':correction['recomputation']}))
