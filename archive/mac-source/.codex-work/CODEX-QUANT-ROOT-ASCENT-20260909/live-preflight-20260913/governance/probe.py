"""Bounded read-only authority/receipt capture; never imports production code."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from context import run, save

CODE = r'''
from pathlib import Path
import datetime,hashlib,json,sqlite3,subprocess
R=Path('/opt/quant-fabric')
D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
P=R/'11_packages/research_programs/root-ascent-paired-620b42b9e73a15f4-w116'
out={'started_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[], 'gaps':[]}
def capture(p,limit=1500000):
 p=Path(p);p.relative_to(R)
 if p.is_symlink() or not p.is_file():
  out['gaps'].append({'path':str(p),'reason':'not_regular_or_symlink'});return None
 before=p.stat();assert 0<before.st_size<=limit,(str(p),before.st_size)
 raw=p.read_bytes();after=p.stat()
 assert (before.st_ino,before.st_size,before.st_mtime_ns)==(after.st_ino,after.st_size,after.st_mtime_ns)
 row={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'mtime_ns':before.st_mtime_ns,'text':raw.decode()}
 out['files'].append(row)
 return json.loads(raw) if p.suffix=='.json' else raw.decode()
for name in ['program.json','OWNER_GRANT.txt','allocation.json','reopen.json','task-template.json']:
 capture(P/name)
reopen=json.loads(next(r['text'] for r in out['files'] if r['path']==str(P/'reopen.json')))
ref=reopen.get('source_receipt',{}).get('path')
if ref:
 ref=Path(ref);ref=ref if ref.is_absolute() else R/ref
 assert ref.is_relative_to(R/'04_reports') or ref.is_relative_to(R/'11_packages/research_programs')
 capture(ref)
for name in ['paired_economic_execution_20260913_R1.json','defect_package_paired_preflight_20260913_R1.json','funnel_economic_evidence_velocity_20260913_R1.json']:
 capture(R/'04_reports'/name)
for name in ['paired_research_contract.py','paired_program_runtime.py','research_program_controller.py','research_program_recovery.py']:
 capture(R/'10_scripts'/name)
capture(R/'09_configs/research_programs_v1.json')
capture(R/'14_ledgers/research_program_state.json')
capture(R/'00_root_seed/current_root_package.json')
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
out['canonical_head']=c.execute('select max(commit_seq) from outbox').fetchone()[0]
out['ledger_counts']=[{'ledger':l,'rows':n,'min_commit':a,'max_commit':b} for l,n,a,b in c.execute('select ledger_path,count(*),min(commit_seq),max(commit_seq) from outbox group by ledger_path')]
out['canonical_records']=[]
for seq,ordinal,ledger,raw in c.execute('select commit_seq,ordinal,ledger_path,payload_json from outbox where commit_seq>=3280 order by commit_seq,ordinal'):
 if any(s in raw for s in ['620b42b9e73a15f4','QF-20260913-PAIRED-ENGINE','PAIRED-LIVE-PREFLIGHT']):
  assert len(raw)<3000000
  obj=json.loads(raw)
  out['canonical_records'].append({'commit_seq':seq,'ordinal':ordinal,'ledger':ledger,'payload_sha256':hashlib.sha256(raw.encode()).hexdigest(),'payload_bytes':len(raw.encode()),'record':obj})
assert len(out['canonical_records'])<250
out['canonical_scope']={'min_commit_inclusive':3280,'max_commit_inclusive':out['canonical_head'],'match_terms':['620b42b9e73a15f4','QF-20260913-PAIRED-ENGINE','PAIRED-LIVE-PREFLIGHT'],'truncated':False}
c.close()
regpath=R/'14_ledgers/canonical_delivery_registry_state.json'
raw=regpath.read_bytes();reg=json.loads(raw)
out['registry']={'path':str(regpath),'sha256':hashlib.sha256(raw).hexdigest(),'rows':[r for r in reg['deliveries'] if any(x in str(r.get('delivery_id','')) for x in ['20260913-PAIRED','20260913-RESEARCH','LIVE-PREFLIGHT'])]}
jobs=json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())['jobs']
out['native_jobs']=[{k:j.get(k) for k in ('id','name','enabled','no_agent','script','schedule','last_run_at','last_status','next_run_at')} for j in jobs if any(s in str(j.get('name','')).lower() for s in ('accept','delivery')) or not j.get('no_agent',False)]
gp=R/'09_configs/hermes/gateway_state.json'
g=json.loads(gp.read_bytes())
out['gateway']={'path':str(gp),'sha256':hashlib.sha256(gp.read_bytes()).hexdigest(),'state':g}
out['services']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','-p','Id','-p','ActiveState','-p','SubState','-p','MainPID','-p','NRestarts'],text=True)
approval=[];on=False
for line in (R/'09_configs/hermes/config.yaml').read_text().splitlines():
 if line.startswith('approvals:'):on=True;approval.append(line);continue
 if on and line and not line.startswith((' ','#')):break
 if on:approval.append(line)
out['approval_stanza']={'scope':'only nonsecret approvals stanza','text':'\n'.join(approval),'sha256':hashlib.sha256('\n'.join(approval).encode()).hexdigest()}
for p in [D/'approval-interaction-20260911/launch_end.json',D/'approval-interaction-20260911/launch_review_r1.py',R/'09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py',R/'06_services/hermes/hermes-agent/gateway/run_inbound.py']:
 capture(p)
out['native_report_files']=[{'path':str(p),'bytes':p.stat().st_size} for p in (R/'04_reports').iterdir() if p.is_file() and '20260913' in p.name and any(t in p.name.lower() for t in ('accept','paired','reopen','grant'))]
out['ended_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
print(json.dumps(out))
'''

if __name__ == '__main__':
    result = run(CODE, 90)
    path = save('governance/fresh-authority-receipts.json', result)
    print(json.dumps({'path':str(path),'cutoff':result['ended_at'],'head':result['canonical_head'],
                     'files':len(result['files']),'records':len(result['canonical_records']),
                     'registry':result['registry']['rows'],'native_report_files':result['native_report_files']}))
