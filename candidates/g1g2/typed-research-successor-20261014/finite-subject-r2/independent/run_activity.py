import ast,copy,hashlib,json,runpy,sys
from pathlib import Path
sys.dont_write_bytecode=True
B=Path(__file__).absolute().parent.parent;S=B/'finite-subject-r2';R=S/'root';O=Path(__file__).absolute().parent
g=runpy.run_path(str(S/'runtime/review_subject.py'))['g'];refs=json.loads((S/'metadata/FROZEN_SUBJECT_REFS.json').read_bytes())
source=S/'runtime/original-intake/hermes_deterministic_intake.py';raw=source.read_bytes();tree=ast.parse(raw);fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='review_activity');env={'g':g,'Path':Path,'REVIEW_STAGE':'engineering_source_review'}
exec(compile(ast.Module(body=[fn],type_ignores=[]),str(source),'exec'),env);cases=[]
results={}
for layer in ('p0','p1','p2'):
 result=json.loads((R/('04_reports/finite-research187-20261014-r2/'+layer+'.json')).read_bytes());env['review_activity'](R,result,layer,refs['manifest']['sha256']);results[layer]=result;cases.append({'name':'original_exact_activity_accept_'+layer,'status':'PASS'})
for name,mutate in [('wrong_subject',lambda r:r['engineering_activity'].update(subject_manifest_sha256='0'*64)),('missing_unknown_reason',lambda r:r['engineering_activity']['unknown_reasons'].pop('usage.model_calls')),('bool_usage',lambda r:r['engineering_activity']['usage'].update(provider_calls=False)),('wrong_raw_proof',lambda r:r['engineering_activity']['evidence_refs'][0].update(sha256='0'*64)),('old_meter_zero_vs_unknown',lambda r:r.update(provider_calls=0))]:
 r=copy.deepcopy(results['p2']);mutate(r)
 try:env['review_activity'](R,r,'p2',refs['manifest']['sha256'])
 except ValueError:cases.append({'name':name,'status':'PASS'})
 else:raise AssertionError(name)
assert results['p2']['reviewer_identity']=='/root/native_assembly_review_r2' and results['p2']['subject_manifest_sha256']==refs['manifest']['sha256']
assert all(v is None for key in ('requested_model','observed_model','usage') for v in results['p2']['engineering_activity'][key].values())
(O/'ACTIVITY_VALIDATION.json').write_text(json.dumps({'schema':'independent_original_activity_check_v1','status':'PASS','tests':len(cases),'cases':cases,'original_intake_source_sha256':hashlib.sha256(raw).hexdigest(),'actual_P2_identity':results['p2']['reviewer_identity'],'all_unmetered':True,'native_authority':False},indent=2)+'\n')
print(json.dumps({'activity_tests':len(cases),'status':'PASS'}))
