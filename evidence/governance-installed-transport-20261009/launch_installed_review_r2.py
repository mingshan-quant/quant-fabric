"""Bounded installed transport qualification, private mounts, never business state."""
import ast,hashlib,json,os,resource,subprocess,sys,time
from pathlib import Path
from datetime import datetime,timezone
B=Path(__file__).resolve().parent
assert B.name=='governance-installed-transport-review' and '/04_reports/' in str(B)
os.umask(0o077)
assert not (B/'launcher-result.json').exists(),'do_not_repeat_completed_run'
intent=B/'LAUNCH_INTENT_R2.json'
with intent.open('x') as f:json.dump({'started_utc':datetime.now(timezone.utc).isoformat(),'pid':os.getpid()},f)
install=Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
venv=install/'venv';python=venv/'bin/python';basepython=python.resolve().parent.parent
site=venv/'lib/python3.11/site-packages'
assert python.exists() and site.is_dir()
manifest=(B/'closure/manifest.json').read_bytes()
assert hashlib.sha256(manifest).hexdigest()=='766b2d1fbcdb31adcb6b6c1bcf603085c25c407dde440260ef69f83b92a056ad'
m=json.loads(manifest);namespace=m['namespace']+'/'
for item in m['files']:
    raw=(B/'closure'/item['path'].removeprefix(namespace)).read_bytes()
    assert len(raw)==item['size_bytes'] and hashlib.sha256(raw).hexdigest()==item['sha256']
policy=ast.parse((B/'closure/runtime/sdk_once_policy.py').read_bytes())
pins=next(ast.literal_eval(n.value) for n in policy.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='PINS' for t in n.targets))
identity=[]
for relative,digest in pins.items():
    path=install/relative
    raw=path.read_bytes()
    identity.append({'relative':relative,'sha256':hashlib.sha256(raw).hexdigest(),'expected_sha256':digest,'matches':hashlib.sha256(raw).hexdigest()==digest})
assert all(row['matches'] for row in identity),'installed_hermes_policy_source_drift'
mounts=['/usr','/bin','/lib','/lib64',str(basepython),str(venv)]
sources={'installation':str(install),'venv':str(venv),'python':str(python),'base_python':str(basepython),
         'site_packages':str(site),'hermes_policy_source_pins':identity,
         'manifest_sha256':hashlib.sha256(manifest).hexdigest(),'parent_net_ns':os.readlink('/proc/self/ns/net')}
(B/'installed-source-identity.json').write_text(json.dumps(sources,indent=2)+'\n')
modes=['current-held','success','connect-error','http500','length','truncated-sse','httpx-retry-rejected','sdk-retry-rejected','final-hook-mutation']
results=[]
def limits():
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_CPU,(25,25))
    resource.setrlimit(resource.RLIMIT_AS,(1024*1024*1024,1024*1024*1024))
for mode in modes:
    run=B/'runs'/mode;run.mkdir(parents=True,mode=0o700)
    for name in ('home','state','tmp'): (run/name).mkdir(mode=0o700)
    args=['bwrap','--die-with-parent','--unshare-net','--unshare-pid','--unshare-ipc','--cap-drop','ALL']
    for path in mounts:args+=['--ro-bind',path,path]
    args+=['--ro-bind',str(B/'closure'),str(B/'closure'),'--ro-bind',str(B/'installed_transport_case.py'),str(B/'installed_transport_case.py'),
           '--bind',str(run),str(run),'--proc','/proc','--dev','/dev','--tmpfs','/tmp','--chdir',str(run),
           str(python),'-I','-S','-B',str(B/'installed_transport_case.py'),str(B),mode]
    env={'PATH':'/usr/bin:/bin','HOME':str(run/'home'),'HERMES_HOME':str(run/'home'),'TMPDIR':str(run/'tmp'),
         'PYTHONDONTWRITEBYTECODE':'1','HERMES_DISABLE_LAZY_INSTALLS':'1','INSTALLED_SITE':str(site),
         'PARENT_NET_NS':sources['parent_net_ns']}
    start=time.monotonic()
    with (run/'stdout.txt').open('xb') as out,(run/'stderr.txt').open('xb') as err:
        try:
            proc=subprocess.run(args,env=env,stdout=out,stderr=err,timeout=40,preexec_fn=limits)
            rc=proc.returncode
        except subprocess.TimeoutExpired:rc=124
    row={'mode':mode,'exit_code':rc,'seconds':time.monotonic()-start,'args':args,
         'stdout_sha256':hashlib.sha256((run/'stdout.txt').read_bytes()).hexdigest(),
         'stderr_sha256':hashlib.sha256((run/'stderr.txt').read_bytes()).hexdigest()}
    if (run/'result.json').exists():row['result']=json.loads((run/'result.json').read_bytes())
    results.append(row)
    (B/'progress.json').write_text(json.dumps(results,indent=2)+'\n')
    if rc!=0:break
result={'scope':'INSTALLED_OPENAI_HTTPX_FAKE_PROVIDER_ONLY','passed':len(results)==len(modes) and all(r['exit_code']==0 for r in results),
        'cases':results,'source_identity':sources,'real_business_state_used':False,'model_calls':0,
        'AMENDED_OWNER_SHA256':None,'REVIEWED_SEND_QUALIFICATION_SHA256':None,
        'financial_status':'CURRENT_1_60_HELD_2_17_NOT_APPROVED',
        'finished_utc':datetime.now(timezone.utc).isoformat()}
(B/'launcher-result.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({'passed':result['passed'],'cases':len(results),'exit_codes':[r['exit_code'] for r in results]}))
raise SystemExit(not result['passed'])
