#!/usr/bin/env python3
"""Read-only exact-host evidence capture. Local artifacts only; no consumers run."""
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
SSH = ["/usr/bin/ssh", "-F", "/dev/null", "-i",
       str(Path.home() / ".ssh/aliyun_cloud_hub_01"),
       "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
       "-o", "IdentityAgent=none", "-o", "StrictHostKeyChecking=yes",
       "-o", "ConnectTimeout=8", "-o", "LogLevel=ERROR", "root@47.239.19.85",
       "/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -"]

REMOTE = r'''
import datetime,hashlib,json,os,re,signal,socket,sqlite3,stat,subprocess,sys,urllib.request
from pathlib import Path
signal.alarm(45)
stage='identity'
def error(kind,value,tb):print(json.dumps({'error_type':kind.__name__,'stage':stage}))
sys.excepthook=error
op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
identity={'hostname':socket.gethostname(),'uid':os.getuid()}
for key in ('instance-id','region-id','eipv4'):
 with op.open('http://100.100.100.200/latest/meta-data/'+key,timeout=2) as r:
  identity[key]=r.read(256).decode().strip()
assert identity=={'hostname':'cloud-hub-01','uid':0,'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
ROOT=Path('/opt/quant-fabric')
MISSION='CODEX-QUANT-ROOT-ASCENT-20260909'
S1='bd804a25f5906f5c72a385b5c36b8334cc5622bc907f35699a6bdafb0e17a87d'
def raw(path,limit=4194304):
 fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 with os.fdopen(fd,'rb') as f:
  s=os.fstat(f.fileno());assert stat.S_ISREG(s.st_mode) and s.st_size<=limit
  b=f.read(limit+1);assert len(b)<=limit
 return b
def doc(path,limit=4194304):return json.loads(raw(path,limit))
def sha(b):return hashlib.sha256(b).hexdigest()
def sanitize(s):
 s=re.sub(r'(?i)(authorization|api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password)([\s\"\x27:=]+)[^\s,;]+',r'\1=[REDACTED]',s)
 s=re.sub(r'(?i)\b(?:Bearer\s+\S+|sk-[\w-]+|ya29\.[\w.-]+)','[REDACTED_CREDENTIAL]',s)
 s=re.sub(r'https?://[^\s\"\x27]+','[REDACTED_URL]',s)
 s=re.sub(r'\b[A-Fa-f0-9]{24,}\b','[REDACTED_IDENTIFIER]',s)
 return re.sub(r'\b[A-Za-z0-9+/=_-]{48,}\b','[REDACTED_OPAQUE]',s)
fields=('delivery_id','delivery_identity','manifest_path','manifest_sha256','active_root_sha256',
 'registry_role','status','event_type','canonical_accepted','canonical_revalidation_required',
 'suppress_duplicate','supersedes_delivery_identity','acceptance_evidence_path','recorded_at',
 'acceptance_evidence_sha256','source','timestamp','event_id','generated_at',
 'notification_sent','ack_count','acked_delivery_identities','verification_passed','send_returncode',
 'delivery_identities','pending_count_before','pending_count_after','canonical_acceptance_changed')
def select(row):return {k:row[k] for k in fields if k in row}
def own(row):return row.get('delivery_identity')==S1 or any(MISSION in str(row.get(k,'')) for k in ('delivery_id','manifest_path','task_id'))
stage='source_capture'
install=(ROOT/'06_services/hermes/hermes-agent').resolve()
assert install.parent==ROOT/'06_services/hermes'
paths=[ROOT/'09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py',
 ROOT/'10_scripts/canonical_delivery_registry.py',install/'cron/scheduler.py',
 install/'tools/send_message_tool.py']
send_paths=sorted((install/'hermes_cli').glob('*send*.py'))
assert len(send_paths)<=5
paths.extend(send_paths)
sources=[]
for p in paths:
 assert p.resolve()==p
 b=raw(p,524288);s=b.decode()
 assert not re.search(r'-----BEGIN [^-]*PRIVATE KEY-----|\bsk-[A-Za-z0-9_-]{20,}|\bya29\.[A-Za-z0-9_-]+',s)
 redacted=[]
 lines=s.splitlines(True)
 for i,line in enumerate(lines):
  if line.startswith('DEFAULT_TARGET = '):
   lines[i]='DEFAULT_TARGET = "qqbot:REDACTED_RECIPIENT"\n';redacted.append(i+1)
 sources.append({'path':str(p),'source_sha256':sha(b),'size':len(b),
                 'redacted_recipient_lines':redacted,'content':''.join(lines)})
stage='registry_state'
p=ROOT/'14_ledgers/canonical_delivery_registry_state.json';b=raw(p);state=json.loads(b)
state_out={k:state.get(k) for k in ('schema_version','generated_at','active_root_sha256','state_fingerprint','pending_notification_count','canonical_accepted_count')}
state_out['path']=str(p);state_out['sha256']=sha(b)
for key in ('deliveries','new_unreviewed','pending_notifications','acceptance_contract_violations'):
 state_out[key]=[select(r) for r in state.get(key,[]) if own(r)]
stage='bounded_ledgers'
ledgers={}
for name in ('canonical_delivery_registry.jsonl','canonical_delivery_notification_receipts.jsonl'):
 p=ROOT/'14_ledgers'/name
 if not p.exists():ledgers[name]={'exists':False};continue
 b=raw(p,16777216);rows=[json.loads(line) for line in b.splitlines() if line.strip()]
 selected=[select(r) for r in rows if own(r) or S1 in (r.get('delivery_identities') or [])]
 ledgers[name]={'sha256':sha(b),'bytes':len(b),'total_rows':len(rows),'mission_rows':selected[-80:],
  'mission_rows_truncated':len(selected)>80,'latest_rows':[select(r) for r in rows[-8:]]}
stage='job_metadata'
jobs=doc(ROOT/'09_configs/hermes/cron/jobs.json');jobs=jobs if isinstance(jobs,list) else jobs['jobs']
job=next(j for j in jobs if j.get('id')=='d786d873fc34')
assert job.get('name')=='codex-window-and-delivery-observer'
job_out={k:job.get(k) for k in ('id','name','script','enabled','no_agent','last_run_at','last_status','failure_streak','next_run_at','schedule_display')}
for key in ('last_error','last_delivery_error'):job_out[key]=sanitize(str(job.get(key) or ''))
stage='execution_metadata'
p=ROOT/'09_configs/hermes/cron/executions.db';assert not Path(str(p)+'-wal').exists()
db=sqlite3.connect('file:'+str(p)+'?mode=ro&immutable=1',uri=True);db.row_factory=sqlite3.Row
executions=[]
for r in db.execute('SELECT id,job_id,status,claimed_at,started_at,finished_at,error FROM executions WHERE job_id=? AND started_at>=? ORDER BY started_at DESC LIMIT 12',(job['id'],'2026-09-09T00:00:00')):
 r=dict(r);r['error']=sanitize(str(r.get('error') or ''));executions.append(r)
db.close()
stage='report_metadata'
p=ROOT/'04_reports/canonical_delivery_notification_latest.json';b=raw(p,262144)
report={'path':str(p),'sha256':sha(b),**select(json.loads(b))}
stage='bounded_job_journal'
r=subprocess.run(['/usr/bin/journalctl','-u','hermes-gateway-cloud-hub.service',
 '--since','2026-09-09 09:50:00 UTC','--grep','d786d873fc34|canonical_delivery_notification_dispatch',
 '-o','json','--no-pager','-n','100'],capture_output=True,text=True,timeout=8)
assert len(r.stdout)<1048576
journal=[]
for line in r.stdout.splitlines():
 row=json.loads(line);message=str(row.get('MESSAGE',''))
 journal.append({'time_us':row.get('__REALTIME_TIMESTAMP'),'message':sanitize(message),'message_sha256':sha(message.encode())})
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'identity':identity,'hub_writes':0,'r2_drive':'UNREAD_TOOL_UNAVAILABLE_PER_OWNER',
 'sources':sources,'registry':state_out,'ledgers':ledgers,'job':job_out,
 'executions':executions,'latest_report':report,'journal':{'returncode':r.returncode,'messages':journal}}))
'''


def main():
    compile(REMOTE, '<read-only-hub-capture>', 'exec')
    run = subprocess.run(SSH, input=REMOTE, capture_output=True, text=True, timeout=55)
    if run.returncode or len(run.stdout) > 2097152:
        raise RuntimeError('READ_ONLY_CAPTURE_FAILED; raw stderr withheld')
    data = json.loads(run.stdout)
    if 'error_type' in data:
        raise RuntimeError(str(data))
    source_dir = HERE / 'source'
    source_dir.mkdir(exist_ok=True)
    for row in data['sources']:
        content = row.pop('content').encode()
        path = source_dir / Path(row['path']).name
        path.write_bytes(content)
        row['local_file'] = str(path.relative_to(HERE))
        row['captured_sha256'] = hashlib.sha256(content).hexdigest()
    stamp = data['checked_at'].split('.')[0].replace(':', '').replace('-', '')
    path = HERE / ('capture_' + stamp + '.json')
    path.write_text(json.dumps(data, indent=2) + '\n')
    print(json.dumps({'evidence':str(path),'checked_at':data['checked_at'],
                      'sources':data['sources'],'job':data['job'],
                      'pending':data['registry']['pending_notifications'],
                      'latest_report':data['latest_report']},indent=2))


if __name__ == '__main__':
    main()
