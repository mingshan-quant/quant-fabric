#!/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11
"""Candidate generation-aware QQ guard; no repair or external send."""
import json,subprocess,sys,re,os,tempfile,datetime
from pathlib import Path
from hermes_generation_dispatch import select
REPORT=Path('/opt/quant-fabric/04_reports/hermes_qq_patch_guard_latest.json')
def publish(path,value):
    fd,tmp=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f:json.dump(value,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        fd=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def evaluate(version,version_rc,version_output,service,gateway):
    qq=(gateway.get('platforms') or {}).get('qqbot') or {}
    return {'pinned_distribution_launcher_adapter':True,
            'official_version':version_rc==0 and re.search(r'^Hermes Agent v'+re.escape(version)+r'(?:\s|$)',version_output,re.M) is not None,
            'gateway_service_active':service=='active',
            'gateway_state_running':str(gateway.get('gateway_state','')).lower()=='running',
            'qqbot_connected':qq.get('state')=='connected'}
def main():
    version,row=select()
    if sys.argv[1:]==['--identity-only']:
        print(json.dumps({'scope':'IDENTITY_ONLY_NOT_QQ_HEALTH','version':version,'identity':row['identity']}));return
    if sys.argv[1:]:raise SystemExit('UNSUPPORTED_GUARD_ARGUMENTS')
    p=subprocess.run([row['launcher'],'--version'],capture_output=True,text=True,timeout=20)
    service=subprocess.run(['systemctl','is-active','hermes-gateway-cloud-hub.service'],capture_output=True,text=True,timeout=10)
    gateway=json.loads(Path('/opt/quant-fabric/09_configs/hermes/gateway_state.json').read_text())
    checks=evaluate(version,p.returncode,p.stdout,service.stdout.strip(),gateway)
    report={'event':'hermes_qq_patch_guard','timestamp':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'PASS' if all(checks.values()) else 'FAIL','baseline':{'version':version,'source':row['source'],'official_commit':row['identity']['commit'],'official_adapter_sha256':row['qq_adapter_sha256'],'identity_kind':row['identity']['kind']},'checks':checks,'secrets_redacted':True}
    publish(REPORT,report);print(json.dumps(report))
    raise SystemExit(0 if all(checks.values()) else 2)
if __name__=='__main__':
    try:main()
    except Exception as exc:
        if sys.argv[1:]!=['--identity-only']:
            publish(REPORT,{'event':'hermes_qq_patch_guard','status':'FAIL','error_type':type(exc).__name__,'secrets_redacted':True})
        print(type(exc).__name__,file=sys.stderr);raise SystemExit(2)
