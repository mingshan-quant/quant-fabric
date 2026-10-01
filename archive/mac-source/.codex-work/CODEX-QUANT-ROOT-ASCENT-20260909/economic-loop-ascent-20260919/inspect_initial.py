"""Identity-gated read-only current scope inventory before any deployment."""
import json
from context import B,run,save
code=r'''
import datetime,hashlib,json,os,sqlite3,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for p in [R/'00_root_seed/current_root_package.json',D/'MISSION.md',D/'knowledge/publication.json',R/'09_configs/research_programs_v1.json']:
 if p.is_file():
  b=p.read_bytes();out['files'][str(p)]={'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b),'text':b.decode()}
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
out['worker']={k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','startup_owner','worker_generation','runtime_instance_id','current_task','capabilities','disk_policy')}
out['services']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','-p','Id','-p','ActiveState','-p','MainPID','-p','ExecStart','-p','WorkingDirectory','-p','NRestarts'],text=True)
out['hermes_path']=str((R/'06_services/hermes/hermes-agent').resolve())
out['root_entries']=sorted(p.name for p in D.iterdir())
out['recent_reports']=[{'path':str(p),'mtime':p.lstat().st_mtime,'bytes':p.lstat().st_size} for p in sorted((R/'04_reports').iterdir(),key=lambda p:p.lstat().st_mtime,reverse=True)[:75] if p.is_file()]
out['dangling_report_links']=[{'path':str(p),'target':os.readlink(p)} for p in (R/'04_reports').iterdir() if p.is_symlink() and not p.exists()]
out['ledger_candidates']=[p.name for p in (R/'14_ledgers').iterdir() if any(t in p.name.lower() for t in ('codex','defect','research','budget','acceptance','program','obligation','handoff'))]
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
out['canonical_head']=c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0]
out['recent_task_events']=[{'seq':seq,'row':json.loads(raw)} for seq,raw in c.execute('SELECT commit_seq,payload_json FROM outbox WHERE ledger_path=? ORDER BY commit_seq DESC,ordinal DESC LIMIT 35',(str(R/'14_ledgers/tasks.jsonl'),))]
c.close()
reg=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_bytes())
out['recent_deliveries']=sorted(reg['deliveries'],key=lambda x:x.get('recorded_at',''),reverse=True)[:12]
out['cron_files']={p.name:p.read_text() for p in Path('/etc/cron.d').glob('*quant*')}
out['load']=Path('/proc/loadavg').read_text();out['memory']={l.split(':')[0]:l.split(':')[1].strip() for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith(('MemTotal:','MemAvailable:','SwapTotal:','SwapFree:'))}
f=os.statvfs(R);out['disk']={'total':f.f_blocks*f.f_frsize,'available':f.f_bavail*f.f_frsize,'free_inodes':f.f_favail}
print(json.dumps(out))
'''
v=run(code,120);save('initial-p0.json',v)
print(json.dumps({k:v[k] for k in ('at','worker','services','hermes_path','canonical_head','memory','disk','recent_reports','ledger_candidates')},ensure_ascii=False))
