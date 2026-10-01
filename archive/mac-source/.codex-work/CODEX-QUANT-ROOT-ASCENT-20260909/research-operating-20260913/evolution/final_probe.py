"""Only read existing Hub state; run staged evaluator ephemerally, with no writes."""
from evolution_probe import B, collect
import json
import datetime

CODE=r'''
import datetime,hashlib,json,os,stat,sqlite3,subprocess,sys,types
from pathlib import Path
R=Path('/opt/quant-fabric');H=R/'09_configs/hermes'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'identity':{},'references':[],'logs':{},'artifacts':{}}
out['identity']={'uid':os.getuid(),'euid':os.geteuid(),'cwd':os.getcwd(),'interpreter':sys.executable,'version':sys.version}
for base in [R/'10_scripts',H/'scripts',Path('/etc/systemd/system')]:
 for p in base.rglob('*'):
  if p.is_file() and not p.is_symlink() and p.suffix in ('.py','.sh','.service','.timer') and p.stat().st_size<1500000:
   try:lines=p.read_text().splitlines()
   except (OSError,UnicodeError):continue
   hits=[{'line':i,'text':t[:300]} for i,t in enumerate(lines,1) if 'third_eye_breathing_cycle' in t or 'daily_report_v5_drilldown.sh' in t]
   if hits:out['references'].append({'path':str(p),'hits':hits})
for n in ['daily_evolution_organ.err','daily_report_v5_drilldown.err','daily_report_v6.err']:
 p=R/'05_logs/cron'/n
 if p.is_file():
  st=p.stat()
  with p.open('rb') as f:f.seek(max(0,st.st_size-2000));raw=f.read()
  out['logs'][str(p)]={'size':st.st_size,'mtime_ns':st.st_mtime_ns,'tail_sha256':hashlib.sha256(raw).hexdigest(),'tail':raw.decode(errors='replace')}
for p in [R/'14_ledgers',R/'10_scripts/daily_evolution_organ.py',R/'10_scripts/daily_report.sh',H/'scripts/evolution_sentinel.sh',R/'10_scripts/owner_attention_gate.py',R/'10_scripts/evolution_sentinel.py',R/'10_scripts/third_eye_breathing_cycle.py',R/'10_scripts/hub_cognitive_observer.py']:
 if not p.exists():
  out['artifacts'][str(p)]={'exists':False};continue
 s=p.stat();out['artifacts'][str(p)]={'mode':oct(stat.S_IMODE(s.st_mode)),'uid':s.st_uid,'gid':s.st_gid,'readable_as_actual_euid':os.access(p,os.R_OK),'sha256':hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None}
native=R/'06_services/hermes/hermes-agent/cron/scheduler_script.py'
raw=native.read_bytes();lines=raw.decode().splitlines();out['native_launcher']={'path':str(native),'realpath':str(native.resolve()),'sha256':hashlib.sha256(raw).hexdigest(),
 'lines':[{'line':i,'text':t} for i,t in enumerate(lines,1) if 317<=i<=365 or 256<=i<=300]}
sys.path.insert(0,str(R/'10_scripts'))
m=types.ModuleType('evolution_probe_staged');exec(compile(SOURCE,'<read-only-staged-sentinel>','exec'),m.__dict__)
out['staged_readonly_evaluation']=m.evaluate(R,datetime.datetime.now(datetime.timezone.utc))
out['scope']={'production_files_written':False,'state_written':False,'economic_or_model_calls':0,'qq_calls':0,'active_job_invoked':False}
print(json.dumps(out,ensure_ascii=False))
'''
if __name__=='__main__':
 source=(B/'stage/10_scripts/evolution_sentinel.py').read_text()
 data=collect('final-readonly-p0-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json','SOURCE='+repr(source)+'\n'+CODE)
 print(json.dumps({'evaluation':data['staged_readonly_evaluation'],'references':data['references'],'logs':data['logs']},ensure_ascii=False))
