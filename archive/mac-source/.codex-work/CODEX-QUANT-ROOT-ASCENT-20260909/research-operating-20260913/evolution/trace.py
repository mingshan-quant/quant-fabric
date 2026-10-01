from evolution_probe import B, collect
import json

code = r'''
import datetime,hashlib,json,os,stat,subprocess,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric'); H=R/'09_configs/hermes'
names=['daily_five_dimension_delta.jsonl','daily_five_dimension_snapshot.jsonl','profit_evolution_trace.jsonl','self_growth_decision.jsonl','worker_value_trace.jsonl']
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'references':[],'ledger_tails':{}}
for n in ['daily_evolution_organ.py','daily_evolution_organ.sh','daily_report.sh','daily_report_v5_drilldown.sh','owner_attention_gate.py','operating_daily.py']:
 p=R/'10_scripts'/n
 if p.is_file():
  raw=p.read_bytes();s=p.stat();out['files'][str(p)]={'text':raw.decode(),'sha256':hashlib.sha256(raw).hexdigest(),'size':s.st_size,'mode':oct(stat.S_IMODE(s.st_mode)),'uid':s.st_uid,'gid':s.st_gid,'mtime_ns':s.st_mtime_ns,'realpath':str(p.resolve())}
for n in names:
 p=R/'14_ledgers'/n
 if p.is_file():
  raw=p.read_bytes();s=p.stat();lines=raw.decode().splitlines();out['ledger_tails'][n]={'sha256':hashlib.sha256(raw).hexdigest(),'size':s.st_size,'rows':len(lines),'tail':lines[-4:],'mode':oct(stat.S_IMODE(s.st_mode)),'uid':s.st_uid,'gid':s.st_gid,'mtime_ns':s.st_mtime_ns}
 else:out['ledger_tails'][n]={'exists':False}
for base in [R/'10_scripts',H/'scripts',Path('/etc/systemd/system'),Path('/etc/cron.d')]:
 for p in base.rglob('*'):
  if p.is_file() and not p.is_symlink() and p.stat().st_size<1500000 and p.suffix in ('.py','.sh','.service','.timer',''):
   try:lines=p.read_text().splitlines()
   except (OSError,UnicodeError):continue
   hits=[{'line':n,'text':s[:500]} for n,s in enumerate(lines,1) if any(x in s for x in names+['daily_report_v5_drilldown','daily_evolution_organ','operating_daily'])]
   if hits:out['references'].append({'path':str(p),'hits':hits})
for p in [R/'05_logs/cron/daily_evolution_organ.err',R/'05_logs/cron/daily_report.log']:
 if p.is_file():
  s=p.stat()
  with p.open('rb') as f:f.seek(max(0,s.st_size-20000));raw=f.read()
  out['files'][str(p)]={'tail':raw.decode(errors='replace'),'size':s.st_size,'mtime_ns':s.st_mtime_ns}
out['script_resolution']={}
for n in ['python3','bash']:
 out['script_resolution'][n]=subprocess.run(['bash','-c','command -v '+n],capture_output=True,text=True).stdout.strip()
out['locks']=subprocess.run(['lslocks','-n','-o','COMMAND,PID,PATH'],capture_output=True,text=True).stdout
for n in ['executions.db','deliveries.db']:
 p=H/'cron'/n;c=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row;c.execute('pragma query_only=on')
 out[n]={'schemas':[dict(r) for r in c.execute("select name,sql from sqlite_master where type='table'")]}
 if n=='executions.db':out[n]['recent']=[dict(r) for r in c.execute("select * from executions where job_id='a0d694f41de7' order by started_at desc limit 6")]
 c.close()
for p in sorted((H/'cron/output/a0d694f41de7').glob('*.md'))[-4:]:
 raw=p.read_bytes();out['files'][str(p)]={'text':raw.decode(),'sha256':hashlib.sha256(raw).hexdigest(),'size':len(raw)}
print(json.dumps(out,ensure_ascii=False))
'''
if __name__ == '__main__':
    data=collect('producer-trace.json',code)
    for k,v in data['files'].items():
        if 'text' in v:
            p=B/'preimage'/k.removeprefix('/opt/quant-fabric/');p.parent.mkdir(parents=True,exist_ok=True)
            if not p.exists():p.write_text(v['text'])
    print(json.dumps({k:v for k,v in data.items() if k not in ('files','ledger_tails')},ensure_ascii=False))
