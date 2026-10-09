"""Single bounded isolated installed AIAgent fixture; never mount production home."""
import ast,hashlib,json,os,resource,subprocess,time
from pathlib import Path
from datetime import datetime,timezone
B=Path(__file__).resolve().parent;R=B/'aiagent-once'
assert '/04_reports/' in str(B) and B.name=='governance-installed-transport-review'
os.umask(0o077)
R.mkdir(mode=0o700)
for n in ('home','state','tmp'):(R/n).mkdir(mode=0o700)
(R/'intent.json').write_text(json.dumps({'utc':datetime.now(timezone.utc).isoformat(),'one_constructor_max':1,'provider_calls_allowed':0}))
I=Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
V=I/'venv';P=V/'bin/python';base=P.resolve().parent.parent
site=V/'lib/python3.11/site-packages'
pins=json.loads((B/'installed-source-identity.json').read_text())['hermes_policy_source_pins']
for p in pins:assert hashlib.sha256((I/p['relative']).read_bytes()).hexdigest()==p['sha256']
assert hashlib.sha256((I/'agent/process_bootstrap.py').read_bytes()).hexdigest()=='32c754f552ad6e043267c6284e91677e2fa69d71e404e9c620c09ca51bb2da40'
# Only individually selected Python source is visible; no .env/.git/live state or asset directories.
source=[]
for root,dirs,files in os.walk(I,followlinks=False):
    dirs[:]=[d for d in dirs if not d.startswith('.') and d not in ('venv','__pycache__','tests','node_modules')
             and not (Path(root)/d).is_symlink()]
    for f in files:
        path=Path(root)/f
        if f.endswith('.py') and not f.startswith('.') and not path.is_symlink():
            source.append(path)
assert len(source)<5000
(R/'source-mounts.json').write_text(json.dumps([{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(source)],indent=2))
(R/'home/config.yaml').write_text('model:\n  default: deepseek-flash\n  provider: deepseek\n  base_url: https://api.deepseek.com\n  context_length: 131072\ncompression:\n  enabled: false\nmemory:\n  memory_enabled: false\n  user_profile_enabled: false\n')
(R/'home/SOUL.md').write_text('Isolated compatibility fixture. Not a business governance session.\n')
args=['--die-with-parent','--unshare-net','--unshare-pid','--unshare-ipc','--cap-drop','ALL']
for p in ['/usr','/bin','/lib','/lib64',str(base),str(V)]:
    args+=['--ro-bind',p,p]
for p in source:args+=['--ro-bind',str(p),str(p)]
args+=['--ro-bind',str(B/'closure'),str(B/'closure'),
       '--ro-bind',str(B/'aiagent_case.py'),str(B/'aiagent_case.py'),
       '--bind',str(R),str(R),'--proc','/proc','--dev','/dev','--tmpfs','/tmp','--chdir',str(R)]
argsraw=b'\0'.join(s.encode() for s in args)+b'\0'
(R/'bwrap-args.private').write_bytes(argsraw)
env={'PATH':'/usr/bin:/bin','HOME':str(R/'home'),'HERMES_HOME':str(R/'home'),'HERMES_SESSION_SOURCE':'tool',
 'TMPDIR':str(R/'tmp'),'PYTHONDONTWRITEBYTECODE':'1','HERMES_DISABLE_LAZY_INSTALLS':'1',
 'INSTALLED_SITE':str(site),'INSTALLED_HERMES':str(I),'PARENT_NET_NS':os.readlink('/proc/self/ns/net')}
def limits():
    resource.setrlimit(resource.RLIMIT_CORE,(0,0));resource.setrlimit(resource.RLIMIT_CPU,(35,35))
    resource.setrlimit(resource.RLIMIT_AS,(1280*1024*1024,1280*1024*1024))
    resource.setrlimit(resource.RLIMIT_FSIZE,(4*1024*1024,4*1024*1024))
start=time.monotonic()
with (R/'bwrap-args.private').open('rb') as af,(R/'stdout.private').open('xb') as out,(R/'stderr.private').open('xb') as err:
    try:
        p=subprocess.run(['bwrap','--args',str(af.fileno()),str(P),'-I','-S','-B',str(B/'aiagent_case.py'),str(B)],
            pass_fds=(af.fileno(),),env=env,stdout=out,stderr=err,timeout=55,preexec_fn=limits)
        rc=p.returncode
    except subprocess.TimeoutExpired:rc=124
result={'exit_code':rc,'seconds':time.monotonic()-start,'source_mounts':len(source),'source_bytes':sum(p.stat().st_size for p in source),
 'python':str(P),'closure_manifest_sha256':hashlib.sha256((B/'closure/manifest.json').read_bytes()).hexdigest(),
 'utc':datetime.now(timezone.utc).isoformat()}
if (R/'result.json').exists():
    detail=json.loads((R/'result.json').read_text())
    result['summary']={k:detail.get(k) for k in ('pass','constructed','policy_applied','wire_reached','wire_profile_passed','failure')}
(R/'launcher.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result))
raise SystemExit(rc)

