"""Read exact non-economic canonical receipts and recompute only the fixed fixture."""
import json
from context import B, run, save, stage_files

CODE = r'''
from pathlib import Path
import datetime,hashlib,json,sqlite3,sys,time
R=Path('/opt/quant-fabric');P=R/'11_packages/local-worker-client_windows_v1'
sys.path.insert(0,str(P))
import qf_paired_calibration as core
import qf_paired_readiness as proof
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
c.execute('PRAGMA query_only=ON')
tid='root-ascent-20260909-paired-readiness-116-001';rows=[]
for seq,ledger,raw in c.execute('SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq>=3291 ORDER BY commit_seq,ordinal'):
 r=json.loads(raw)
 if r.get('task_id')==tid:rows.append({'commit':seq,'ledger':ledger,'source_sha256':hashlib.sha256(raw.encode()).hexdigest(),'record':r})
c.close()
results=[r for r in rows if r['ledger'].endswith('/results.jsonl')]
assert results and results[-1]['record']['status']=='success'
indexed=[r for r in rows if r['ledger'].endswith('/evidence_index.jsonl') and r['record'].get('event')=='evidence_upload']
assert len(indexed)==1
i=indexed[0]['record'];path=R/'03_evidence/inbox'/i['stored_as']
assert path.is_relative_to(R/'03_evidence/inbox') and not path.is_symlink()
raw=path.read_bytes();assert hashlib.sha256(raw).hexdigest()==i['content_sha256'] and len(raw)==i['size_bytes']
e=json.loads(raw);assert e['authority_class']=='NON_ECONOMIC_ENGINEERING'
assert e['real_input_cashflow_calculated'] is False and e['economic_trial_increment']==0 and e['model_calls']==0
assert e['private_quality']['execution_platform']=='win32' and e['private_quality']['quality']['events']==73
assert e['private_quality']['quality']['no_economic_results_computed'] is True
assert e['private_transport']['receipt']['sha256']==e['execution_binding']['params']['private_input']['sha256']
assert e['private_quality']['loaded_module_sha256']==e['execution_binding']['params']['module_sha256']
fixture=(P/proof.FIXTURE).read_bytes()
assert hashlib.sha256(fixture).hexdigest()==e['execution_binding']['params']['synthetic_fixture_sha256']
pins=proof.synthetic_pins(fixture)
report=e['synthetic_original']
assert set(report)=={'result','result_sha256','result_bytes','execution_binding_sha256','metering'}
assert hashlib.sha256(proof.canonical_bytes(report)).hexdigest()==e['synthetic_output_sha256']
sb={'schema':'qf_readiness_synthetic_binding_v1','parent_binding_sha256':e['original_binding_sha256'],
    'authority_class':'NON_ECONOMIC_ENGINEERING','input':{'sha256':hashlib.sha256(fixture).hexdigest(),'pins':pins},
    'contract':{'max_seconds':60}}
assert report['execution_binding_sha256']==hashlib.sha256(proof.canonical_bytes(sb)).hexdigest()
assert report['metering']['model_calls']==0 and report['metering']['market_source_requests']==0
assert report['metering']['input_bytes']==len(fixture)
recomputed=core.verify_report(fixture,pins,{k:report[k] for k in ('result','result_sha256','result_bytes')},
    deadline_monotonic=time.monotonic()+15)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'records':rows,
 'evidence_path':str(path),'evidence_sha256':i['content_sha256'],'evidence_raw':raw.decode(),
 'fixed_synthetic_recompute':recomputed,'real_input_calculation_called':False,
 'independent_acceptance':False}))
'''

if __name__ == '__main__':
    result = run(CODE, 90)
    raw = result.pop('evidence_raw').encode()
    p = B / 'runtime-proof/worker-original-evidence.json'
    if p.exists():
        assert p.read_bytes() == raw
    else:
        p.write_bytes(raw)
    receipt = save('runtime-proof/worker-proof-verified.json', result)
    stage_files([p, receipt])
    print(json.dumps({'path':str(receipt),'evidence_sha256':result['evidence_sha256'],
                      'synthetic_recompute':result['fixed_synthetic_recompute']}))
