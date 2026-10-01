"""Current bounded R2 readback, retaining the scoped SSH-free-window history."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import signal
import socket
import sqlite3
import subprocess
import time

ROOT=Path('/opt/quant-fabric')
HOME=ROOT/'09_configs/hermes'
signal.alarm(35)
assert socket.gethostname()=='cloud-hub-01'


def read(path):
    assert not path.is_symlink() and path.stat().st_size<=4*1024*1024
    return json.loads(path.read_bytes())


def command(args):
    p=subprocess.run(args,capture_output=True,text=True,timeout=10)
    assert p.returncode==0, 'native_read_failed'
    return p.stdout


def props(args):
    return dict(x.split('=',1) for x in command(args).splitlines() if '=' in x)


out={'observed_at':datetime.now(timezone.utc).isoformat(),'hub_writes':0,'tasks':{},'job_id':'d786d873fc34'}
out['user']=props(['loginctl','show-user','root','-p','Linger','-p','State','-p','RuntimePath'])
out['user_manager']=props(['systemctl','show','user@0.service','-p','MainPID','-p','ActiveState','-p','ActiveEnterTimestamp'])
out['gateway']=props(['systemctl','show','hermes-gateway-cloud-hub.service','-p','MainPID','-p','ActiveState','-p','ActiveEnterTimestamp'])
out['lifecycle']=[]
for unit,pattern in [('user@0.service','User Manager|D-Bus User Message Bus Socket'),('systemd-logind.service','New session|Removed session|logged out')]:
    text=command(['journalctl','-u',unit,'--since','2026-09-09 17:07:00 UTC','--until','2026-09-09 17:24:44 UTC',
                  '--reverse','-n','100','--no-pager','-o','json','--grep',pattern])
    rows=[]
    for line in text.splitlines():
        r=json.loads(line)
        rows.append({'time':datetime.fromtimestamp(int(r['__REALTIME_TIMESTAMP'])/1e6,timezone.utc).isoformat(),
                     'message':str(r.get('MESSAGE',''))[:300]})
    out['lifecycle'].append({'unit':unit,'bounded_rows':100,'rows':rows})
db=sqlite3.connect((HOME/'cron/executions.db').as_uri()+'?mode=ro',uri=True,timeout=2)
db.execute('PRAGMA query_only=ON');db.row_factory=sqlite3.Row
out['cron_executions']=[dict(r) for r in db.execute('SELECT id,job_id,pid,process_started_at,status,claimed_at,started_at,finished_at,error FROM executions WHERE job_id=? ORDER BY claimed_at DESC LIMIT 4',(out['job_id'],))]
db.close()
jobs=read(HOME/'cron/jobs.json');jobs=jobs if isinstance(jobs,list) else jobs['jobs']
job=next(j for j in jobs if j['id']==out['job_id'])
out['job']={k:job.get(k) for k in ('id','name','last_run_at','last_status','failure_streak','next_run_at')}
notif=read(ROOT/'04_reports/canonical_delivery_notification_latest.json')
out['notification']={k:notif.get(k) for k in ('schema_version','timestamp','status','notification_sent','pending_count_before','ack_count','notification_ack_grants_acceptance')}
c=sqlite3.connect((ROOT/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=2)
c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
end=time.monotonic()+10;c.set_progress_handler(lambda:int(time.monotonic()>end),10000)
out['canonical_max_commit']=c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0]
for tid in ('root-ascent-20260909-v7-baseline-001','root-ascent-20260909-v8-direction-control-001',
            'root-ascent-20260909-v8-direction-control-001-io-repair1',
            'worker-self-update-local-01-001-088','worker-self-update-local-01-001-089'):
    result={}
    for ledger,fields in [('tasks.jsonl',('task_id','status','created_at','claimed_at','completed_at','producer_attestation_status','result_fence_status')),
            ('results.jsonl',('task_id','status','timestamp','evidence_id','details.status_ok','producer_attestation_status','result_fence_status')),
            ('evidence_index.jsonl',('task_id','evidence_type','file_id','stored_as','content_sha256','timestamp','producer_attestation_status'))]:
        cols=','.join("json_extract(payload_json,'$."+f+"')" for f in fields)
        rows=c.execute('SELECT commit_seq,ordinal,payload_sha256,'+cols+' FROM outbox WHERE ledger_path=? AND json_extract(payload_json,\'$.task_id\')=? ORDER BY commit_seq DESC,ordinal DESC LIMIT 12',(str(ROOT/'14_ledgers'/ledger),tid)).fetchall()
        result[ledger]=[dict(commit_seq=r[0],ordinal=r[1],payload_sha256=r[2],**dict(zip(fields,r[3:]))) for r in rows]
    out['tasks'][tid]=result
c.close()
node=read(ROOT/'14_ledgers/latest_node_state.json').get('workers',{}).get('local-01',{})
out['worker']={k:node.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','current_claim_id','worker_generation','runtime_instance_id')}
out['worker']['compact_capability']=('research_artifact_compact_workspace_v1' in node.get('capabilities',[]))
state=read(ROOT/'14_ledgers/research_program_state.json')
out['program_state']={'generated_at':state.get('generated_at'),'programs':[
    {'program_id':p.get('program_id'),'status':p.get('status'),'evidence_trials':list((p.get('evidence') or {}).keys()),
     'next_consumer':p.get('next_consumer')} for p in state.get('programs',[])]}
for name in ('closure_S1_manifest.json','knowledge/publication.json'):
    p=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'/name
    out[name]={'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}
out['root_pointer_sha256']=hashlib.sha256((ROOT/'00_root_seed/current_root_package.json').read_bytes()).hexdigest()
print(json.dumps(out,indent=2))
