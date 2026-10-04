"""One-shot scoped review through the original Hermes capture and sandbox."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path('/opt/quant-fabric')
CAPTURE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/native-capture-r4/native_run.py'
CAPTURE_SHA = '7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975'

def read(path, limit=65536):
    if path.resolve() != path or not path.is_file():
        raise ValueError('physical_input')
    with path.open('rb') as stream:
        value=stream.read(limit+1)
    if len(value)>limit:
        raise ValueError('bounded_input')
    return value

def freeze(path, value):
    raw=value if isinstance(value,bytes) else (json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    descriptor=os.open(path.parent,os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--directory',type=Path,required=True)
    args=ap.parse_args()
    base=args.directory
    if ROOT/'04_reports' not in base.parents or base.resolve()!=base:
        raise ValueError('scoped_report_directory')
    if hashlib.sha256(read(CAPTURE,262144)).hexdigest()!=CAPTURE_SHA:
        raise ValueError('capture_identity')
    resource_raw=read(base/'review-resource.json')
    resource=json.loads(resource_raw)
    limits=dict(native_sessions=1,max_turns=24,run_seconds=300,capture_timeout_seconds=330,
                memory_mib=768,cpu_quota_percent=40,parallel=1,automatic_retries=0,
                economic_runs=0,Worker_runs=0,new_external_paid_services=0)
    if resource['issuer']!='BUILDER_DISPATCH_CONFIGURATION_NOT_HERMES_GOVERNANCE_GRANT' or resource['limits']!=limits:
        raise ValueError('bounded_review_resource')
    request=read(base/'review-request.txt')
    out=base/'native-review'
    out.mkdir(mode=0o700,exist_ok=True)
    unit='qf-native-scoped-'+hashlib.sha256(resource_raw+request).hexdigest()[:16]
    intent={'schema':'same-mission-native-engineering-dispatch/2','unit':unit,
            'resource_sha256':hashlib.sha256(resource_raw).hexdigest(),
            'request_sha256':hashlib.sha256(request).hexdigest(),
            'native_sessions_reserved':1,'old_spent_records_retained':True,
            'automatic_retry':False,'economic_runs':0,'research_grant':False}
    intent_path=out/'dispatch-intent.json'
    if intent_path.exists():
        if json.loads(read(intent_path))!=intent:
            raise ValueError('dispatch_identity_conflict')
        print(json.dumps({'status':'EXISTING_INTENT_NO_RELAUNCH','unit':unit,'acceptance':False}))
        return 0
    expires=datetime.fromisoformat(resource['expires_at'])
    if expires.tzinfo is None or datetime.now(timezone.utc)>=expires:
        raise ValueError('review_resource_expired')
    freeze(intent_path,intent)
    installed=(ROOT/'06_services/hermes/hermes-agent').resolve()
    argv=['systemd-run','--wait','--collect','--unit='+unit,
          '--property=CPUQuota=40%','--property=MemoryMax=768M',
          '--property=RuntimeMaxSec=390','--property=TimeoutStopSec=20',
          '--property=ProtectSystem=strict','--property=ProtectHome=yes',
          '--property=ReadWritePaths='+str(out)+' /opt/quant-fabric/09_configs/hermes',
          '--property=ReadOnlyPaths=/opt/quant-fabric/09_configs/research_settlement_receiver_state',
          '--property=RuntimeDirectory='+unit,'--property=WorkingDirectory='+str(installed),
          '--property=EnvironmentFile=/opt/quant-fabric/09_configs/hermes/.env',
          '--property=StandardOutput=append:'+str(out/'wrapper.stdout'),
          '--property=StandardError=append:'+str(out/'wrapper.stderr'),
          '/usr/bin/env','-u','HERMES_YOLO','-u','HERMES_ACCEPT_HOOKS',
          'HERMES_HOME=/opt/quant-fabric/09_configs/hermes','PYTHONDONTWRITEBYTECODE=1',
          'TMPDIR=/run/'+unit,'SQLITE_TMPDIR=/run/'+unit,
          '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python','-B',str(CAPTURE),'run',
          '--state-dir',str(out/'capture'),'--task-id','CODEX-QUANT-ROOT-ASCENT-20260909',
          '--source-id','existing-hermes-governance-acceptor','--run-id',unit,
          '--attempt-id','event-bound-first-attempt','--authorization-ref','engineering-resource-sha256:'+intent['resource_sha256'],
          '--timeout','330','--grace','2','--memory-mib','4096',
          '--max-bytes','8388608','--max-line','1048576','--max-events','10000','--',
          str(installed/'venv/bin/hermes'),'chat','-Q','--format','stream-json',
          '--provider','deepseek','--model','deepseek-flash','--reasoning','high',
          '--toolsets','file,terminal','--max-turns','24','--run-budget','300','--query',request.decode()]
    freeze(out/'invocation.json',{'args':argv,'intent':intent})
    result=subprocess.run(argv,capture_output=True,text=True,timeout=410)
    summary={'status':'DISPATCH_PROCESS_FINISHED_NOT_ACCEPTANCE','unit':unit,
             'exit_code':result.returncode,'stdout':result.stdout[-3000:],'stderr':result.stderr[-3000:]}
    freeze(out/'dispatch-result.json',summary)
    print(json.dumps(summary))
    return result.returncode

if __name__=='__main__':
    raise SystemExit(main())
