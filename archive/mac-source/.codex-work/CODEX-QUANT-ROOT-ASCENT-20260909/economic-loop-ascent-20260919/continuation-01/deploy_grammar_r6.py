"""Qualify and install a versioned prompt branch, leaving frozen tasks intact."""
import argparse
import hashlib
import datetime
import json
from context import B, REMOTE, run, save, stage_files

parser=argparse.ArgumentParser()
parser.add_argument('--action',choices=('qualify','install'),required=True)
parser.add_argument('--revision',choices=('', 'revision-01'),default='')
args=parser.parse_args()
relative='grammar-r6'+('/'+args.revision if args.revision else '')
key='grammar-r6'+('-'+args.revision if args.revision else '')
P=B/relative;delivery=json.loads((P/'DELIVERY.json').read_bytes())
mraw=(P/delivery['manifest']['path']).read_bytes()
assert hashlib.sha256(mraw).hexdigest()==delivery['manifest']['sha256']
manifest=json.loads(mraw)
paths=[P/'DELIVERY.json',P/'MANIFEST.json']
for row in manifest['files']:
 p=P/row['path'];assert hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256'];paths.append(p)
if not (B/(key+'-stage.json')).exists():save(key+'-stage.json',stage_files(paths))
out=run('BASE='+repr(REMOTE)+'\nACTION='+repr(args.action)+'\nDELIVERY='+repr(delivery)+'\nRELATIVE='+repr(relative)+'\nKEY='+repr(key)+'\n'+r'''
import datetime,importlib.util,json,subprocess,sys,uuid
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);P=B/RELATIVE;BASE_GRAMMAR=B/'grammar-r6'
s=importlib.util.spec_from_file_location('io',B.parent/'program_activation.py');io=importlib.util.module_from_spec(s);s.loader.exec_module(io)
assert io.sha((P/'MANIFEST.json').read_bytes())==DELIVERY['manifest']['sha256']
m=json.loads((P/'MANIFEST.json').read_bytes())
for x in m['files']:assert io.sha((P/x['path']).read_bytes())==x['sha256'],x['path']
assert io.sha((R/'00_root_seed/current_root_package.json').read_bytes())=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
if ACTION=='qualify':
 results=[]
 for optimized in (False,True):
  test='test_future_transport.py' if P!=BASE_GRAMMAR else 'test_grammar.py'
  cmd=['/usr/bin/nice','-n','15',sys.executable,'-B']+(['-O'] if optimized else [])+[str(P/test)]
  p=subprocess.run(cmd,cwd=P,text=True,capture_output=True,timeout=180)
  results.append({'command':cmd,'exit_code':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
 out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'NATIVE_PASS' if all(x['exit_code']==0 for x in results) else 'NATIVE_FAIL',
  'manifest_sha256':DELIVERY['manifest']['sha256'],'candidate_sha256':DELIVERY['candidate']['sha256'],
  'results':results,'model_calls':0,'economic_runs':0,'production_runtime_writes':0}
 io.frozen(P/('native-qualification-'+uuid.uuid4().hex+'.json'),io.encoded(out))
 if out['status']=='NATIVE_PASS':io.frozen(B/(KEY+'-native-tests.json'),io.encoded(out))
else:
 q=json.loads((B/(KEY+'-native-tests.json')).read_bytes())
 assert q['status']=='NATIVE_PASS' and q['candidate_sha256']==DELIVERY['candidate']['sha256']
 target=R/'10_scripts/research_development_supply_contract.py'
 with io.lock(Path('/run/lock/quant-fabric-research-observer.lock')),io.lock(R/'14_ledgers/.research_program_admission.lock'),io.lock(R/'14_ledgers/.research_development_supply.lock'):
  before=target.read_bytes();after=(P/DELIVERY['candidate']['path']).read_bytes()
  expected_before=DELIVERY.get('expected_deployed_preimage_sha256',DELIVERY['preimage']['sha256'])
  assert io.sha(before)==expected_before and io.sha(after)==DELIVERY['candidate']['sha256']
  registry=R/'09_configs/research_programs_v1.json';reg=registry.read_bytes();regv=json.loads(reg)
  assert regv['development_supply']['enabled'] is False and regv['development_supply']['engineering_hold_reference']
  original=R/regv['development_supply']['path'];old=original.read_bytes()
  historical={str(p):io.sha(p.read_bytes()) for p in (original.parent/'requests').rglob('*') if p.is_file()}
  D=P/'deployment';io.frozen(D/'runtime.preimage.py',before)
  io.frozen(D/'intent.json',io.encoded({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'before_sha256':io.sha(before),'after_sha256':io.sha(after),'registry_sha256':io.sha(reg),'historical':historical}))
  compile(after,str(target),'exec');io.replace_checked(target,before,after)
  try:
   spec=importlib.util.spec_from_file_location('installed_grammar',target);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
   checked=[]
   for directory in sorted((BASE_GRAMMAR/'requests').iterdir()):
    if not directory.is_dir():continue
    policy=json.loads((directory/'policy.json').read_bytes());request=json.loads((directory/'request.json').read_bytes())
    actual=mod.model_request(policy,request['sequence'],request['context'],request['task']['params']['input_artifact']['observations'])
    assert mod.encoded(actual)==mod.encoded(request['task']),directory.name
    checked.append(directory.name)
   assert registry.read_bytes()==reg and original.read_bytes()==old
   assert all(io.sha(Path(p).read_bytes())==h for p,h in historical.items())
  except BaseException:
   io.replace_checked(target,after,before)
   io.frozen(D/'failed-restored.json',io.encoded({'restored_sha256':io.sha(target.read_bytes())}))
   raise
  out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'R6_OPTIONAL_GRAMMAR_INSTALLED',
   'target':str(target),'preimage_sha256':io.sha(before),'candidate_sha256':io.sha(after),
   'legacy_requests_exact':checked,'registry_unchanged':True,'old_policy_unchanged':True,'historical_request_files':historical,
   'hold_still_active':True,'new_request_dispatched':False,'independent_acceptance':False}
  io.frozen(D/'receipt.json',io.encoded(out));io.frozen(B/(KEY+'-install.json'),io.encoded(out))
print(json.dumps(out))
''',400 if args.action=='qualify' else 90)
save(key+'-'+args.action+'-observation-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json',out)
print(json.dumps({k:v for k,v in out.items() if k!='results'}|{'test_summaries':[
 {'exit_code':x['exit_code'],'stdout_tail':x['stdout'][-500:],'stderr_tail':x['stderr'][-1500:]}
 for x in out.get('results',[])]},ensure_ascii=False,indent=2))
if out['status']=='NATIVE_FAIL':raise SystemExit(1)
