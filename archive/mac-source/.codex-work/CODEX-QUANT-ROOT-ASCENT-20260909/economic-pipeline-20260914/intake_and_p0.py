"""Read-only facts and append-only same-Mission intake, not acceptance."""
import datetime
import hashlib
import json
import shutil
from pathlib import Path
from context import B, run, save, stage_files

source = Path('/Users/dengmingshan/Downloads/20260914__给原Mac_Codex__经济闭环与真实交付接续.txt')
target = B / 'intake/OWNER_TASK.txt'
if target.exists():
    assert target.read_bytes() == source.read_bytes()
else:
    shutil.copyfile(source, target)
receipt = stage_files(sorted((B / 'intake').glob('*')))
receipt.update(mission='CODEX-QUANT-ROOT-ASCENT-20260909', obligation='QF-20260914-ECONOMIC-PIPELINE-CLOSURE-R1', new_research_quota=False, navigation_write_hold=True, stopped_approval_sessions_held=True)
save('intake-receipt.json', receipt)
stage_files([B / 'intake-receipt.json'])
p0 = run(r'''
from pathlib import Path
import datetime,hashlib,json,os,subprocess,sqlite3
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for p in [D/'MISSION.md',R/'00_root_seed/current_root_package.json',R/'04_reports/daily_report_readability_fix_20260914_R1.json',R/'04_reports/economic_bottleneck_and_ticket_mechanism_20260914_R1.json',R/'04_reports/operating_daily/qf-daily-20260914-bj0600/current.json',D/'knowledge/native-publication/consumer-state.json',D/'knowledge/publication.json']:
 if p.is_file():
  raw=p.read_bytes();out['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'content':raw.decode()}
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
out['worker']={k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','startup_owner','worker_generation','runtime_instance_id')}
state=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_bytes())
out['deliveries']=[x for x in state.get('deliveries',[]) if any(s in str(x.get('delivery_id','')) for s in ('20260914','20260913'))]
out['services']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','-p','Id','-p','MainPID','-p','ActiveState','-p','NRestarts'],text=True)
out['schedules']=[]
for p in (R/'10_scripts').iterdir():
 if any(s in p.name for s in ('daily','reporting','budget','program','allocation')):out['schedules'].append(str(p))
out['memory']={l.split(':')[0]:l.split(':')[1].strip() for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith(('MemAvailable:','MemTotal:','SwapFree:'))}
fs=os.statvfs(R);out['disk']={'total':fs.f_blocks*fs.f_frsize,'available':fs.f_bavail*fs.f_frsize,'inodes_free':fs.f_favail};out['load']=Path('/proc/loadavg').read_text()
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('PRAGMA query_only=ON')
out['canonical_head']=c.execute('select max(commit_seq) from outbox').fetchone()[0]
out['recent_task_events']=[{'commit':s,'record':json.loads(raw)} for s,raw in c.execute('select commit_seq,payload_json from outbox where commit_seq>3434 and ledger_path=? order by commit_seq,ordinal',(str(R/'14_ledgers/tasks.jsonl'),))]
c.close();print(json.dumps(out,ensure_ascii=False))
''')
save('initial-p0.json',p0)
stage_files([B/'initial-p0.json'])
print(json.dumps(p0,ensure_ascii=False))
