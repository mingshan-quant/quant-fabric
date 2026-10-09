"""R5 bounded installed compatibility launcher; private fixture only."""
import ast,hashlib,json,os,resource,subprocess,time
from pathlib import Path
from datetime import datetime,timezone
B=Path(__file__).resolve().parent
assert B.name=='R5' and B.parent.name=='governance-installed-transport-review' and '/04_reports/' in str(B)
os.umask(0o077)
with (B/'REMAINING_INTENT.json').open('x') as f:json.dump({'utc':datetime.now(timezone.utc).isoformat(),'provider_calls_allowed':0,'production_write':False},f)
C=B/'closure';manifest=(C/'manifest.json').read_bytes()
assert hashlib.sha256(manifest).hexdigest()=='42118813c10952c99c445bdefa453317091514577b3b2ef072ebf2c740110ab7'
m=json.loads(manifest)
for row in m['files']:
    p=C/str(Path(row['path']).relative_to(m['namespace']))
    raw=p.read_bytes();assert len(raw)==row['size_bytes'] and hashlib.sha256(raw).hexdigest()==row['sha256']
I=Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
V=I/'venv';P=V/'bin/python';base=P.resolve().parent.parent;site=V/'lib/python3.11/site-packages'
tree=ast.parse((C/'runtime/sdk_once_policy.py').read_text())
pins=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='PINS' for t in n.targets))
actual=[]
for rel,pin in pins.items():
    raw=(I/rel).read_bytes();h=hashlib.sha256(raw).hexdigest();assert h==pin,rel
    actual.append({'relative':rel,'sha256':h})
assert hashlib.sha256((I/'agent/process_bootstrap.py').read_bytes()).hexdigest()=='32c754f552ad6e043267c6284e91677e2fa69d71e404e9c620c09ca51bb2da40'
identity={'installation':str(I),'python':str(P),'source_pins':actual,'UTC':datetime.now(timezone.utc).isoformat()}
(B/'REMAINING_INSTALLED_IDENTITY.json').write_text(json.dumps(identity,indent=2)+'\n')
source=[]
for root,dirs,files in os.walk(I,followlinks=False):
    dirs[:]=[d for d in dirs if not d.startswith('.') and d not in ('venv','__pycache__','tests','node_modules') and not (Path(root)/d).is_symlink()]
    for f in files:
        p=Path(root)/f
        if f.endswith('.py') and not f.startswith('.') and not p.is_symlink():source.append(p)
assert len(source)<5000
(B/'REMAINING_SOURCE_MOUNTS.json').write_text(json.dumps([{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(source)],indent=2))
def limits():
    resource.setrlimit(resource.RLIMIT_CORE,(0,0));resource.setrlimit(resource.RLIMIT_CPU,(35,35))
    resource.setrlimit(resource.RLIMIT_AS,(1280*1024*1024,1280*1024*1024))
    resource.setrlimit(resource.RLIMIT_FSIZE,(4*1024*1024,4*1024*1024))
results=[]
modes=['model-small','conflict','env-drift','config-drift','client-drift','rebuild','nonstream']
for mode in modes:
    R=B/'runs'/mode;R.mkdir(parents=True,mode=0o700)
    for n in ('home','state','tmp'):(R/n).mkdir(mode=0o700)
    config={'model':{'default':'deepseek-flash','provider':'deepseek','base_url':'https://api.deepseek.com','context_length':131072},
            'compression':{'enabled':False},'memory':{'memory_enabled':False,'user_profile_enabled':False}}
    if mode=='provider-small':config['providers']={'deepseek':{'request_timeout_seconds':120}}
    if mode=='model-small':config['providers']={'deepseek':{'request_timeout_seconds':240,'models':{'deepseek-flash':{'timeout_seconds':90}}}}
    if mode=='conflict':config['providers']={'deepseek':{'request_timeout_seconds':600,'models':{'deepseek-flash':{'timeout_seconds':90}}}}
    (R/'home/config.yaml').write_text(json.dumps(config))
    (R/'home/SOUL.md').write_text('Isolated fixture; no business governance decision.\n')
    args=['--die-with-parent','--unshare-net','--unshare-pid','--unshare-ipc','--cap-drop','ALL']
    for p in ['/usr','/bin','/lib','/lib64',str(base),str(V)]:args+=['--ro-bind',p,p]
    for p in source:args+=['--ro-bind',str(p),str(p)]
    args+=['--ro-bind',str(C),str(C),'--ro-bind',str(B/'aiagent_r5_remaining.py'),str(B/'aiagent_r5_remaining.py'),
           '--bind',str(R),str(R),'--proc','/proc','--dev','/dev','--tmpfs','/tmp','--chdir',str(R)]
    (R/'bwrap-args.private').write_bytes(b'\0'.join(x.encode() for x in args)+b'\0')
    env={'PATH':'/usr/bin:/bin','HOME':str(R/'home'),'HERMES_HOME':str(R/'home'),'HERMES_SESSION_SOURCE':'tool',
         'TMPDIR':str(R/'tmp'),'PYTHONDONTWRITEBYTECODE':'1','HERMES_DISABLE_LAZY_INSTALLS':'1',
         'INSTALLED_SITE':str(site),'INSTALLED_HERMES':str(I),'PARENT_NET_NS':os.readlink('/proc/self/ns/net')}
    start=time.monotonic()
    with (R/'bwrap-args.private').open('rb') as af,(R/'stdout.private').open('xb') as out,(R/'stderr.private').open('xb') as err:
        try:
            proc=subprocess.run(['bwrap','--args',str(af.fileno()),str(P),'-I','-S','-B',str(B/'aiagent_r5_remaining.py'),str(B),mode],
                pass_fds=(af.fileno(),),env=env,stdout=out,stderr=err,timeout=55,preexec_fn=limits);rc=proc.returncode
        except subprocess.TimeoutExpired:rc=124
    row={'mode':mode,'exit_code':rc,'seconds':time.monotonic()-start}
    if (R/'result.json').exists():
        d=json.loads((R/'result.json').read_text())
        row['result']={k:v for k,v in d.items() if k!='loaded_source'}
        row['full_result_sha256']=hashlib.sha256((R/'result.json').read_bytes()).hexdigest()
    results.append(row)
    (B/'REMAINING_PROGRESS.json').write_text(json.dumps(results,indent=2)+'\n')
    print(json.dumps({'mode':mode,'exit_code':rc,'pass':row.get('result',{}).get('pass')}),flush=True)
    # Finish only this bounded remaining list; preserve each failure without retry.
summary={'passed':len(results)==len(modes) and all(x['exit_code']==0 for x in results),'cases':results,
         'source_identity':identity,'provider_calls':0,'production_modified':False,'real_business_session':False,
         'financial_status':'1.60_HELD_2.17_NOT_APPROVED','utc':datetime.now(timezone.utc).isoformat()}
(B/'REMAINING_RESULT.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps({'passed':summary['passed'],'completed':len(results)}))
raise SystemExit(not summary['passed'])

