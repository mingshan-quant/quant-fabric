"""Main-reviewed same-allocation grammar transition; no direct task dispatch."""
import argparse
import datetime
import hashlib
import json
from context import B, REMOTE, run, save, stage_files

parser=argparse.ArgumentParser()
parser.add_argument('--action',choices=('preview','apply'),required=True)
args=parser.parse_args()
pin_name='main-grammar-r6-pins.json'
if not (B/pin_name).exists():
    observed=run('BASE='+repr(REMOTE)+'\n'+r'''
import hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
q=B/'grammar-r6-revision-01-native-tests.json';raw=q.read_bytes();v=json.loads(raw)
assert v['status']=='NATIVE_PASS' and v['candidate_sha256']=='11130514fca4971fb3c7371354320557279f9786ff7aade657e3e5f1c8d48a1f'
receipt=json.loads((B/'grammar-r6-revision-01-install.json').read_bytes())
assert receipt['status']=='R6_OPTIONAL_GRAMMAR_INSTALLED'
files={p:hashlib.sha256((R/p).read_bytes()).hexdigest() for p in ('10_scripts/research_development_supply.py','10_scripts/research_development_supply_contract.py')}
assert files['10_scripts/research_development_supply.py']=='b9bed58bd9f0e81a0ac0d2def1ec7aa5958e0841b5a87b49745370aac78d04bb'
assert files['10_scripts/research_development_supply_contract.py']==v['candidate_sha256']
print(json.dumps({'schema_version':'repair4_main_runtime_pins_v1','issuer':'MAIN_REVIEWED_R6_DEPLOYMENT',
 'prompt_contract':'typed_dsl_guidance_v2','qualification_scope':'legacy_and_typed_dsl_guidance_v2',
 'files':files,'qualification_receipt':{'path':str(q.relative_to(R)),'sha256':hashlib.sha256(raw).hexdigest()}}))
''',45)
    save(pin_name,observed)
    save('main-grammar-r6-pins-stage.json',stage_files([B/pin_name]))
pins_sha=hashlib.sha256((B/pin_name).read_bytes()).hexdigest()
if args.action=='apply':
    preview=json.loads((B/'grammar-r6-transition-preview.json').read_bytes())
    assert preview['exit_code']==0 and preview['runtime_pin_sha256']==pins_sha
    assert preview['prospective_request']['combined_characters']<=6200
out=run('BASE='+repr(REMOTE)+'\nACTION='+repr(args.action)+'\nPIN_SHA='+repr(pins_sha)+'\n'+r'''
import datetime,hashlib,json,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);P=B/'grammar-r6-transition'
assert hashlib.sha256((P/'MANIFEST.json').read_bytes()).hexdigest()=='7ed9c90dd75ed7176351b09330f50ed964eec7457f7ad240a0f69f14504e4536'
m=json.loads((P/'MANIFEST.json').read_bytes())
for row in m['files']+m['dependencies']:
 assert hashlib.sha256((P/row['path']).read_bytes()).hexdigest()==row['sha256']
hold=B/'supply-grammar-hold/receipt.json';hold_sha=hashlib.sha256(hold.read_bytes()).hexdigest()
assert hold_sha=='0c64a69f30c954034327554d480367d3b624863c0cf979742271a441a3803950'
args=[sys.executable,'-B',str(P/'main_adapter.py'),'--action',ACTION,
 '--runtime-pins',str(B/'main-grammar-r6-pins.json'),'--expected-runtime-pins-sha256',PIN_SHA,
 '--hold-receipt',str(hold),'--expected-hold-sha256',hold_sha]
if ACTION=='apply':args.append('--execute')
p=subprocess.run(args,cwd=P,capture_output=True,text=True,timeout=100)
value=json.loads(p.stdout) if p.returncode==0 else {'stderr':p.stderr[-5000:],'stdout':p.stdout[-1000:]}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'exit_code':p.returncode,
 'runtime_pin_sha256':PIN_SHA,'result':value,'model_calls':0,'direct_dispatch':False}
if p.returncode==0 and ACTION=='preview':
 sys.path.insert(0,str(R/'10_scripts'))
 import research_development_supply as supply
 import research_program_controller as controller
 policy=value['prepared']['policy'];registry=supply.load(R/supply.REGISTRY)
 active=[x for x in registry['programs'] if x.get('enabled')];assert len(active)==1
 program=supply.load(supply.checked(R,active[0]));choice,evidence=controller.program_runtime(program,R)
 context=supply.compact_context(program,choice,evidence,[],R)
 template=supply.load(supply.checked(R,policy['template']))
 task=supply.model_request(policy,1,context,template['model_observations'])
 combined=len(task['params']['research_request'])+len(json.dumps(task['params']['input_artifact'],separators=(',',':')))
 assert combined<=6200
 out['prospective_request']={'task_id':task['task_id'],'context_sha256':supply.digest(context),
  'task_sha256':supply.digest(task),'combined_characters':combined,'not_enqueued':True}
print(json.dumps(out))
''',150)
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
save('grammar-r6-transition-observations/'+args.action+'-'+stamp+'.json',out)
if args.action=='preview' and out['exit_code']==0:save('grammar-r6-transition-preview.json',out)
if args.action=='apply' and out['exit_code']==0 and not (B/'grammar-r6-transition-activation.json').exists():
    save('grammar-r6-transition-activation.json',out)
result=out['result'];receipt=result.get('receipt',result.get('planned_receipt',{}))
print(json.dumps({'at':out['at'],'exit_code':out['exit_code'],'status':result.get('status'),
 'receipt_status':receipt.get('status'),'remaining_budget':receipt.get('remaining_budget'),
 'new_policy':receipt.get('new_policy'),'transaction':result.get('transaction'),
 'prospective_request':out.get('prospective_request'),'error':result if out['exit_code'] else None},ensure_ascii=False,indent=2))
if out['exit_code']:raise SystemExit(1)
