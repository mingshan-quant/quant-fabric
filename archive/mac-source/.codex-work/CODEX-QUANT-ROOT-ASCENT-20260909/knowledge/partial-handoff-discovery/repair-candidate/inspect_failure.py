#!/usr/bin/env python3
"""Read one job's sanitized errors and directly related native code metadata."""
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from capture_sources import SSH
from inspect_runtime import PROBE

REMOTE = PROBE.split("stage='registry_state'")[0] + r'''
import ast
def sanitize(s):
 s=re.sub(r'-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----','[REDACTED_PRIVATE_KEY]',s,flags=re.S)
 s=re.sub(r'(?i)(authorization|api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password)([\s\"\x27:=]+)[^\s,;]+',r'\1=[REDACTED]',s)
 s=re.sub(r'(?i)\b(?:Bearer\s+\S+|sk-[\w-]+|ya29\.[\w.-]+)','[REDACTED_CREDENTIAL]',s)
 s=re.sub(r'https?://[^\s\"\x27]+','[REDACTED_URL]',s)
 s=re.sub(r'\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b','[REDACTED_EMAIL]',s)
 s=re.sub(r'\b[A-Fa-f0-9]{24,}\b','[REDACTED_IDENTIFIER]',s)
 s=re.sub(r'\b[A-Za-z0-9+/=_-]{48,}\b','[REDACTED_OPAQUE]',s)
 return s
stage='job_error'
j=doc(ROOT/'09_configs/hermes/cron/jobs.json')
jobs=j if isinstance(j,list) else j['jobs']
job=next(j for j in jobs if j.get('id')=='d786d873fc34')
assert job.get('name')=='codex-window-and-delivery-observer'
out={k:job.get(k) for k in ('id','name','script','enabled','no_agent','last_run_at','last_status','failure_streak','next_run_at')}
for key in ('last_error','last_delivery_error'):
 value=str(job.get(key) or '');assert len(value)<4096
 out[key]={'sanitized':sanitize(value),'sha256':hashlib.sha256(value.encode()).hexdigest(),'bytes':len(value.encode())}
stage='historical_execution_errors'
import sqlite3
db_path=ROOT/'09_configs/hermes/cron/executions.db'
assert not Path(str(db_path)+'-wal').exists()
db=sqlite3.connect('file:'+str(db_path)+'?mode=ro&immutable=1',uri=True)
db.row_factory=sqlite3.Row
executions=[]
for row in db.execute('SELECT id,job_id,status,claimed_at,started_at,finished_at,error FROM executions WHERE job_id=? AND started_at>=? ORDER BY started_at DESC LIMIT 10',(job['id'],'2026-09-09T00:00:00')):
 row=dict(row);err=str(row.pop('error') or '');assert len(err)<16384
 row['error_sanitized']=sanitize(err);row['error_sha256']=hashlib.sha256(err.encode()).hexdigest();executions.append(row)
incidents=[]
for row in db.execute('SELECT id,job_id,state,failure_type,first_seen_at,last_seen_at,closed_at,error,output_file FROM cron_incidents WHERE job_id=? ORDER BY last_seen_at DESC LIMIT 4',(job['id'],)):
 row=dict(row);err=str(row.pop('error') or '');assert len(err)<16384
 row['error_sanitized']=sanitize(err);row['error_sha256']=hashlib.sha256(err.encode()).hexdigest();incidents.append(row)
db.close()
stage='bounded_output_inventory'
directory=ROOT/'09_configs/hermes/cron/output'
entries=sorted([p for p in directory.iterdir() if 'd786d873fc34' in p.name],key=lambda p:p.stat().st_mtime,reverse=True)[:4]
outputs=[{'path':str(p),'size':p.stat().st_size,'mtime_utc':datetime.datetime.fromtimestamp(p.stat().st_mtime,datetime.timezone.utc).isoformat()} for p in entries]
stage='native_scheduler_references'
install=(ROOT/'06_services/hermes/hermes-agent').resolve()
assert install.parent==ROOT/'06_services/hermes'
p=install/'cron/scheduler.py';b=raw(p,262144);s=b.decode();tree=ast.parse(s)
functions=[]
for n in tree.body:
 if isinstance(n,ast.FunctionDef) and n.name in ('_run_no_agent_job','_run_job_script_with_claim_heartbeat'):
  functions.append({'name':n.name,'line':n.lineno,'source':sanitize(ast.get_source_segment(s,n))})
imports=[{'line':n.lineno,'source':ast.get_source_segment(s,n)} for n in ast.walk(tree) if isinstance(n,ast.ImportFrom) and any('script' in x.name or 'script' in str(n.module) for x in n.names)]
script=Path(job['script']);sb=raw(script,131072)
script_meta={'path':str(script),'sha256':hashlib.sha256(sb).hexdigest(),'mode':oct(script.stat().st_mode & 0o777),'size':len(sb)}
stage='latest_notification_report'
report_path=ROOT/'04_reports/canonical_delivery_notification_latest.json'
report=doc(report_path,131072)
report_summary={k:report.get(k) for k in ('timestamp','status','notification_sent','ack_count','verification_passed')}
report_summary['path']=str(report_path)
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'host_identity_verified':True,'hub_writes':0,
                 'execution_history':executions,'incidents':incidents,
                 'latest_notification_report':report_summary,
                 'job':out,'output_inventory':outputs,'notification_source':script_meta,
                 'scheduler':{'path':str(p),'sha256':hashlib.sha256(b).hexdigest(),'functions':functions,'imports':imports}}))
'''


def main():
    compile(REMOTE, '<read-only-failure>', 'exec')
    result = subprocess.run(SSH, input=REMOTE, capture_output=True, text=True, timeout=35)
    if result.returncode or len(result.stdout) > 262144:
        if result.stdout.startswith('{') and len(result.stdout) < 2048:
            print(result.stdout)
        raise RuntimeError('READ_ONLY_FAILURE_PROBE_FAILED')
    data = json.loads(result.stdout)
    target = HERE / 'failure_snapshot.json'
    target.write_text(json.dumps(data, indent=2) + '\n')
    print(json.dumps(data, indent=2))


if __name__ == '__main__':
    main()
