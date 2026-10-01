"""Freeze a source-verified material view; no activation or model dispatch."""
import argparse
import base64
import hashlib
import json
import sys
from pathlib import Path
from context import B, REMOTE, run, save

parser=argparse.ArgumentParser()
parser.add_argument('--revision', choices=('original','revision-01'), default='original')
args=parser.parse_args()
sys.dont_write_bytecode = True
module_path=B/'material-projection-r7'
if args.revision!='original':module_path=module_path/args.revision
sys.path.insert(0, str(module_path/'candidate'))
import research_material_projection as material
from research_development_supply_contract import encoded, digest, sha

out = B/'material-r7-main'
out.mkdir(exist_ok=True)
capture_path = out/'source-capture.json'
if args.revision!='original':out=out/args.revision;out.mkdir(exist_ok=True)
if not capture_path.exists():
    capture = run(r'''
import base64,datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');P='11_packages/research_supply/economic-loop-supply-c01-20260919-repair4'
names=['00_root_seed/current_root_package.json','09_configs/research_programs_v1.json',
 P+'/policy.json',P+'/requests/001/request.json',P+'/requests/001/decision.json',
 '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/research-input/correction-r1/package/11_packages/research_programs/economic-loop-btc-turnover-20260919/throttle12.identity-r1.task.json',
 '11_packages/research_artifacts/qf_research_artifact_economic-loop-btc-turnover-20260919-throttle12_v1.json',
 '11_packages/research_artifacts/qf_research_artifact_economic-loop-btc-turnover-20260919-throttle12_v1.zip']
files={}
for name in names:
 p=R/name
 if p.resolve()!=p or not p.is_file() or p.stat().st_size>16777216:raise ValueError('source_path:'+name)
 raw=p.read_bytes();files[name]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'base64':base64.b64encode(raw).decode()}
rounds=R/P/'requests'
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,
 'request_directories':sorted(p.name for p in rounds.iterdir() if p.is_dir()),'read_only':True}))
''', 45)
    save('material-r7-main/source-capture.json', capture)
capture = json.loads(capture_path.read_bytes())
def source(path):
    entry = capture['files'][path]
    raw = base64.b64decode(entry['base64'], validate=True)
    if sha(raw) != entry['sha256']: raise ValueError('capture_hash')
    return raw
def ref(path): return {'path':path, 'sha256':sha(source(path))}
def freeze(name, value):
    raw = encoded(value); p = out/name
    if p.exists():
        if p.read_bytes() != raw: raise ValueError('immutable_material_file:'+name)
    else:
        with p.open('xb') as f: f.write(raw)
    return {'path':str(Path(REMOTE).relative_to('/opt/quant-fabric')/out.relative_to(B)/name),'sha256':sha(raw)}

P='11_packages/research_supply/economic-loop-supply-c01-20260919-repair4'
policy=json.loads(source(P+'/policy.json'))
if sha(source(P+'/policy.json'))!='ab68a0c58a96e1dbe33e6073a7b76ab13ebd2aa3c313684093fe4e047f91127e':raise ValueError('policy_changed')
if capture['request_directories']!=['001']:raise ValueError('already_reserved_or_unknown_request')
prior=json.loads(source(P+'/requests/001/request.json'))
decision=json.loads(source(P+'/requests/001/decision.json'))
if decision['status']!='HONEST_ABSTAIN':raise ValueError('predecessor_changed')
task_path='04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/research-input/correction-r1/package/11_packages/research_programs/economic-loop-btc-turnover-20260919/throttle12.identity-r1.task.json'
task_raw=source(task_path);task=json.loads(task_raw);art=task['params']['research_input_artifact']
bundle_path='11_packages/research_artifacts/'+art['bundle_url'].rsplit('/',1)[1]
manifest_path='11_packages/research_artifacts/'+art['manifest_url'].rsplit('/',1)[1]
spec={'contract':material.CONTRACT,'authority_reference':policy['mission_source'],
 'expected_inputs':{'bundle_sha256':sha(source(bundle_path)),'manifest_sha256':sha(source(manifest_path)),'task_sha256':sha(task_raw)},
 'selector':{'mode':'fixed_end_contiguous','end_exclusive_ms':1783814400000,'bars':241},
 'parent_selectors':[{'class':'BTCBasisDislocationRelativeValueReversionV1','method':'populate_indicators',
                     'branch':{'attribute':'ALPHA_PROFILE','equals':'basis_dislocation'}}]}
projection=material.build_material_projection(source(bundle_path),source(manifest_path),task_raw,spec)
spec_ref=freeze('specification.json',spec)
projection_ref=freeze('projection.json',projection)
limitations=decision['reopen_if']
# Bind the observed information gap exactly, not an inferred excuse to retry.
selected=[x for x in limitations if 'per-bar' in x.lower() and 'ohlcv' in x.lower()]
if len(selected)!=1:raise ValueError('exact_limitation_not_unique:'+json.dumps(limitations))
previous=digest({'schema_version':'legacy_model_visible_observations_v1',
                 'observations':prior['task']['params']['input_artifact']['observations']})
descriptor={'schema_version':'research_supply_material_reopen_v1','policy_sha256':digest(policy),
 'policy_reference':ref(P+'/policy.json'),'authority_reference':policy['mission_source'],
 'expires_at':policy['expires_at'],'max_new_requests':1,'source_sequence':1,'target_sequence':2,
 'prior_request':ref(P+'/requests/001/request.json'),'prior_decision':ref(P+'/requests/001/decision.json'),
 'prior_evidence_sha256':decision['source_reference']['sha256'],
 'addressed_limitation_sha256':sha(selected[0].encode()),'relevance_basis':'NEW_MODEL_VISIBLE_PER_BAR_OHLCV',
 'request_contract':'typed_material_guidance_v3','projection_reference':projection_ref,
 'specification_reference':spec_ref,'source_inputs':{'bundle':ref(bundle_path),'manifest':ref(manifest_path),'task':ref(task_path)},
 'material_fingerprint':material.material_fingerprint(projection),'previous_material_fingerprint':previous}
descriptor_ref=freeze('reopen-descriptor.json',descriptor)
freeze('decision-basis.json',{'classification':'BUILDER_MATERIAL_REPAIR_NOT_ECONOMIC_ACCEPTANCE',
 'read_cutoff':capture['at'],'addressed_limitation':selected[0],
 'source':'Existing verified frozen input. No new acquisition, source expansion or protected sample.',
 'selector_basis':'Fixed final 241 contiguous development bars, one more than the existing maximum DSL lookback. No outcome or return ranking; not a claim of full-window representativeness.',
 'parent_basis':'Exact source-backed active parent relation; futures-versus-mark, not invented spot basis.',
 'scope':'New model-visible information, not new economic mechanism or independent source.',
 'budget':'Same repair4 policy and round sequence; one remaining proposal, no refund/refill.',
 'result_rule':'ABSTAIN remains legal. No flipping the previous response or interpreting its unused draft.',
 'activation':'Not active until Main qualification and locked registry selection.',
 'descriptor':descriptor_ref,'model_calls':0,'dispatch':False})
print(json.dumps({'descriptor':descriptor_ref,'projection':projection_ref,
 'material_fingerprint':descriptor['material_fingerprint'],'bars':len(projection['ohlcv']['rows']),
 'at':capture['at'],'active':False},ensure_ascii=False,indent=2))
