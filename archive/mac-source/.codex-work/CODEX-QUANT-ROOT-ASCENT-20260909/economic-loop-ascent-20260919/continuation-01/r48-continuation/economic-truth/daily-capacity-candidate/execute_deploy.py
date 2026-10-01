"""Identity-gated deployment and read-only original-caller smoke. No delivery calls."""
import base64
import gzip
import json
from pathlib import Path
import sys

Q=Path(__file__).resolve().parent;C=Q.parents[2]
sys.path.insert(0,str(C));import context
context.SSH.insert(1,'-C')
REMOTE_Q=context.REMOTE+'/r48-continuation/economic-truth/daily-capacity-candidate'


def main():
    names=['deploy_capacity.py','source-cas-plan.json','candidate-manifest.json',
        'candidate/reporting_dimensions.py','candidate/source-reference.json','candidate/delivery-checkpoint.json',
        'preimage/reporting_dimensions.py','preimage/source-reference.json','preimage/delivery-checkpoint.json',
        'preimage/reporting_snapshot.py','deployment-fresh.json','test_deploy_capacity.py','test_frozen_capacity.py',
        'prepare_capacity_reference.py','test-results.txt']
    payload=base64.b64encode(gzip.compress(json.dumps({n:base64.b64encode((Q/n).read_bytes()).decode() for n in names}).encode())).decode()
    code='BASE='+repr(REMOTE_Q)+'\nPACKED='+repr(payload)+'\n'+r'''
import base64,gzip,hashlib,importlib.util,json,socket,sys
from pathlib import Path
from datetime import datetime,timezone
R=Path('/opt/quant-fabric');B=Path(BASE);C=B.parents[2]
def module(path,name):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
io=module(C.parent/'program_activation.py','capacity_io')
for name,data in json.loads(gzip.decompress(base64.b64decode(PACKED))).items():
 assert not Path(name).is_absolute() and '..' not in Path(name).parts
 io.frozen(B/name,base64.b64decode(data))
fresh=json.loads((B/'deployment-fresh.json').read_bytes())
natural={r['path']:r['sha256'] for r in fresh['natural']}
assert all(io.sha(Path(p).read_bytes())==sha for p,sha in natural.items()),'natural_report_changed'
for rel in ['10_scripts/reporting_dimensions.py','10_scripts/reporting_snapshot.py','10_scripts/operating_report.py']:
 assert io.sha((R/rel).read_bytes())==fresh['files'][str(R/rel)]['sha256'],'runtime_CAS_changed:'+rel
deploy=module(B/'deploy_capacity.py','capacity_deploy')
receipt=deploy.apply(R,B,io)
sys.path.insert(0,str(R/'10_scripts'))
import reporting_snapshot as snap
import reporting_dimensions as dims
import operating_report as caller
now=datetime.now(timezone.utc).isoformat()
snapshot=snap.collect_snapshot(R,window_end='2026-09-20T22:00:00Z',observed_at=now)
report=caller.project_report(snapshot,as_of=now,generated_at=now,revision=1)
full=dims.render_dimensions(report)
compact=caller.render_markdown(report)
batch=report['seven_dimensions']['batch_capacity']
assert batch['shortfall_bytes']==2158604288 and batch['target_status']=='NOT_MET'
assert batch['formal_acceptance']=='UNKNOWN'
assert '2158604288' in full
unchanged=all(io.sha(Path(p).read_bytes())==sha for p,sha in natural.items())
assert unchanged,'frozen_report_changed'
io.frozen(B/'runtime-proof/snapshot.json',io.encoded(snapshot))
io.frozen(B/'runtime-proof/report.json',io.encoded(report))
io.frozen(B/'runtime-proof/full-render.md',full.encode())
io.frozen(B/'runtime-proof/original-caller-render.md',compact.encode())
proof={'at':datetime.now(timezone.utc).isoformat(),'host':socket.gethostname(),
 'identity_gate':'INSTANCE_REGION_PUBLIC_IP_MATCHED','deployment':receipt,
 'snapshot':{'sha256':io.sha(io.encoded(snapshot)),'path':str(B/'runtime-proof/snapshot.json')},
 'original_caller':'reporting_snapshot.collect_snapshot -> operating_report.project_report -> operating_report.render_markdown',
 'batch':batch,'source':snapshot['source_watermarks']['frozen_capacity'],
 'full_render_has_batch':True,'compact_render_has_batch':('2158604288' in compact),
 'compact_gap':'Existing compact renderer ignores optional batch field; separate caller integration requires Main scope approval',
 'natural_report_unchanged':unchanged,'no_report_generation_or_delivery_called':True,
 'registry_or_research_mutation':False,'independent_acceptance':'PENDING_COMBINED_FREEZE'}
io.frozen(B/'runtime-proof/receipt.json',io.encoded(proof))
print(json.dumps(proof))
'''
    result=context.run(code,150)
    context.save('r48-continuation/economic-truth/daily-capacity-candidate/DEPLOYMENT_RETURN.json',result)
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
