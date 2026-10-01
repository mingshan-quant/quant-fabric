"""Read ONLY the affected Hub launchers/owners, accepted scopes and source pins."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

REMOTE = r'''
import datetime,hashlib,json,pathlib,subprocess,types
r=pathlib.Path('/opt/quant-fabric')
b=r/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
old=b/'finite-migration-r13/review-r13'
new=b/'expression-r17/review'
p=b/'finite-migration-r13/receiver-compat/receiver_identity21.py'
raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()=='f6f23b0c188b51298848a94823890efd3d7ffc90cae4047e7bbc4723b9fb3d70'
i=types.ModuleType('readonly_identity');i.__file__=str(p);exec(compile(raw,str(p),'exec'),i.__dict__)
release=i.release(r,r/i.RELEASE,i.RELEASE_SHA);reg=i.authority_registry(r,release);h,a=i.original(r)
source_pins={n:hashlib.sha256(i.raw(r/'10_scripts'/n,pin,524288)).hexdigest() for n,pin in release['source_pins'].items()}
files=[];total=0
def take(path):
 global total
 assert path.resolve()==path and path.is_file() and path.stat().st_size<=1048576
 raw=path.read_bytes();total+=len(raw);assert total<=4194304
 files.append(dict(path=str(path),sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),mode=path.stat().st_mode&0o777,text=raw.decode()))
 return json.loads(raw) if path.suffix=='.json' else raw
owners=take(old/'consumer_owner_scope.json');oldscope=take(old/'consumer_migration_scope.json')
oldmanifest=take(old/'manifest.json');newmanifest=take(new/'manifest.json');newscope=take(new/'consumer_migration_scope.json')
verified={}
for name,path in [('r13',old/'manifest.json'),('r17',new/'manifest.json')]:
 sig,event=a._accepted(h,reg,r,path);take(r/sig['path'])
 verified[name]=dict(signature=sig,event=json.loads(event),event_sha256=hashlib.sha256(event).hexdigest())
take(b/'finite-migration-r13/deploy_accepted.py')
take(b/'finite-migration-r13/legacy_terminal_guard.py')
launchers=[r/'06_services/cloud-hub-api/run.sh',r/'06_services/cloud-hub-api/run-tls.sh',pathlib.Path('/etc/cron.d/quant-fabric-research-observer'),pathlib.Path('/etc/systemd/system/quant-fabric-self-operating-daemon.service.d/consumer-migration.conf')]
for path in launchers:take(path)
owner_pins={}
for path,pin in owners['entrypoints'].items():
 owner_pins[path]=hashlib.sha256(i.raw(path,pin,1048576)).hexdigest()
for ref in owners['import_modules'].values():
 owner_pins[ref['path']]=hashlib.sha256(i.raw(ref['path'],ref['sha256'],1048576)).hexdigest()
for path in [r/'09_configs/research_programs_v1.json',r/'09_configs/research_settlement_receiver.json',new/'resource.json']:
 take(path)
services={}
for name in ['quant-fabric-self-operating-daemon.service','cloud-hub-api.service','cloud-hub-api-tls.service']:
 out=subprocess.run(['systemctl','show',name,'-p','ActiveState','-p','SubState','-p','MainPID','-p','ExecStart','-p','FragmentPath','-p','DropInPaths','-p','TimeoutStopUSec','-p','TimeoutStartUSec'],check=True,capture_output=True,text=True,timeout=8).stdout
 services[name]=out
queued=subprocess.run(['systemctl','list-jobs','--no-legend','--plain','--no-pager'],check=True,capture_output=True,text=True,timeout=8).stdout
print(json.dumps(dict(schema_version='r17_owner_launcher_readonly_capture_v1',at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),root=str(r),files=files,root_source21_pins=source_pins,owner_pins=owner_pins,acceptance_verified=verified,services=services,queued_jobs=queued,Root_writes=False,service_stops=False,native_calls=0)))
'''

def main():
    result = subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','cloud-hub-01',
        '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(REMOTE)],
        capture_output=True,timeout=45)
    if result.returncode:
        raise RuntimeError(result.stderr.decode()[:3000])
    value=json.loads(result.stdout)
    target=Path(__file__).resolve().parent/'evidence'
    target.mkdir(exist_ok=True)
    path=target/('hub-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
    with path.open('xb') as stream:stream.write(result.stdout)
    print(json.dumps(dict(path=str(path),sha256=hashlib.sha256(result.stdout).hexdigest(),
        files=len(value['files']),at_utc=value['at_utc'],Root_writes=False,native_calls=0)))

if __name__=='__main__':main()
