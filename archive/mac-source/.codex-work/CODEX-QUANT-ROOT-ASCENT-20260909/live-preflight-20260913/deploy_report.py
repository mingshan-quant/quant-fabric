"""Three-file report CAS in the existing quiescent scheduled-consumer window."""
import hashlib,json
from pathlib import Path
from context import B,REMOTE,run,save,stage_files

inverse=json.loads((B/'report/deployment/inverse-plan.json').read_bytes())
S=B/'report/deployment/forward-stage';S.mkdir(exist_ok=True,parents=True)
rows=[]
for item in inverse['files']:
    p=B/'report/candidate'/item['target'];relative='sources/'+item['target']
    dest=S/relative;dest.parent.mkdir(exist_ok=True,parents=True)
    if dest.exists():assert dest.read_bytes()==p.read_bytes()
    else:dest.write_bytes(p.read_bytes())
    rows.append({'target':item['target'],'source':relative,'before_sha256':item['after_sha256'],'after_sha256':item['before_sha256']})
plan={'batch':'paired-live-report-source-closure','root_pointer_sha256':inverse['root_pointer_sha256'],
      'existing_locks':inverse['existing_locks'],'files':rows}
p=save('report/deployment/forward-stage/plan.json',plan)
paths=[p for p in (B/'report/deployment').rglob('*') if p.is_file()]+[B/'report/live_smoke.py',B/'report/DELIVERY.md',B/'report/integration-manifest.json',B/'deploy_report.py']
stage_files(paths)
CODE='BASE='+repr(REMOTE)+r'''
import sys;sys.dont_write_bytecode=True
from pathlib import Path
import datetime,hashlib,json,os
from zoneinfo import ZoneInfo
B=Path(BASE);R=Path('/opt/quant-fabric');S=B/'report/deployment/forward-stage'
sys.path.insert(0,str(B.parent/'research-operating-20260913/deployment-recovery'))
from deploy_hub_delta import apply
now=datetime.datetime.now(ZoneInfo('Asia/Shanghai'))
assert now.date().isoformat()=='2026-09-13' and now.hour==22,'requalify scheduled-consumer window'
names={'daily_report.sh','daily_report_v6.py','daily_report_deliver_existing.sh','operating_report.py',
 'evolution_sentinel.sh','evolution_sentinel.py','hub_cognitive_observer.py','third_eye_breathing_cycle.py'}
busy=[]
for p in Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:
  with (p/'cmdline').open('rb') as f:raw=f.read(8193)
 except FileNotFoundError:continue
 assert len(raw)<=8192,'unbounded process argv'
 matches=names&{Path(a.decode(errors='replace')).name for a in raw.split(b'\0') if a}
 if matches:busy.append({'pid':int(p.name),'entrypoint':sorted(matches)})
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'busy_consumers':busy,
 'schedules_changed':False,'report_resealed':False,'notification_sent':False,'independent_acceptance':False,
 'atomicity':'existing cooperative locks plus observed between-invocation window; three file replacement is not a filesystem-atomic directory swap'}
assert not busy,'existing report consumer active'
plan=json.loads((S/'plan.json').read_bytes())
out['dry_run']=apply(R,S,plan,'dry-run');out['apply']=apply(R,S,plan,'apply')
out['status']='DEPLOYED_PENDING_SCOPED_AND_NATURAL_SMOKE'
print(json.dumps(out))
'''
out=run(CODE,90);p=save('report/deployment/live-transition.json',out);stage_files([p]);print(json.dumps(out))
