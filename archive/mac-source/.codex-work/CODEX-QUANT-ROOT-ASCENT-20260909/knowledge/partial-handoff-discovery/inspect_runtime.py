#!/usr/bin/env python3
"""Read-only, mission-filtered runtime metadata; never invokes project consumers."""
import hashlib
import json
from pathlib import Path
import subprocess

from capture_sources import HERE, REMOTE, SSH

PROBE = REMOTE.split('files=[]')[0] + r'''
ROOT=Path('/opt/quant-fabric')
MISSION='CODEX-QUANT-ROOT-ASCENT-20260909'
def raw(path,limit=1048576):
 fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 with os.fdopen(fd,'rb') as f:
  s=os.fstat(f.fileno());assert stat.S_ISREG(s.st_mode) and s.st_size<=limit
  data=f.read(limit+1);assert len(data)<=limit
 return data
def doc(path,limit=1048576):return json.loads(raw(path,limit))
allowed=('delivery_id','delivery_identity','manifest_path','manifest_sha256',
         'active_root_sha256','registry_role','status','event_type','canonical_accepted',
         'canonical_revalidation_required','suppress_duplicate','supersedes_delivery_identity',
         'acceptance_evidence_path','acceptance_evidence_sha256','source','timestamp')
def own(row):
 return isinstance(row,dict) and any(MISSION in str(row.get(k,'')) for k in ('delivery_id','manifest_path','task_id'))
def select(row):return {k:row[k] for k in allowed if k in row}
stage='registry_state'
state=doc(ROOT/'14_ledgers/canonical_delivery_registry_state.json')
state_out={k:state.get(k) for k in ('schema_version','generated_at','initialized','active_root_sha256','state_fingerprint','hard_gate_authority')}
for key in ('deliveries','new_unreviewed','pending_notifications','acceptance_contract_violations'):
 state_out[key]=[select(r) for r in state.get(key,[]) if own(r)]
stage='jobs'
jobs_path=ROOT/'09_configs/hermes/cron/jobs.json'
jobs_raw=raw(jobs_path);jobs_doc=json.loads(jobs_raw)
jobs=jobs_doc if isinstance(jobs_doc,list) else jobs_doc.get('jobs',[])
assert isinstance(jobs,list) and len(jobs)<256
terms=('canonical_delivery','hub_canonical_accept','canonical_review.py','do_acceptance.py',MISSION)
job_out=[]
for job in jobs:
 blob=json.dumps(job,sort_keys=True)
 if job.get('name')=='codex-window-and-delivery-observer' or any(x in blob for x in terms):
  row={k:job[k] for k in ('id','name','enabled','paused','state','schedule','schedule_display','script','no_agent','deliver','workdir','next_run_at','last_run_at','last_status','repeat','created_at') if k in job}
  prompt=str(job.get('prompt') or '')
  row.update(prompt_bytes=len(prompt.encode()),prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
             references=[x for x in terms if x in blob],all_job_keys=sorted(job))
  job_out.append(row)
stage='source_reference_inventory'
reference_out=[];scanned=0;total=0;skipped=[]
for directory in (ROOT/'10_scripts',ROOT/'09_configs/hermes/scripts'):
 entries=sorted(directory.iterdir());assert len(entries)<4096
 for p in entries:
  if p.suffix not in ('.py','.sh') or p.is_symlink() or not p.is_file():continue
  if p.stat().st_size>131072:skipped.append(str(p));continue
  b=raw(p,131072);total+=len(b);scanned+=1;assert total<16777216
  hits=[x for x in terms[:4] if x.encode() in b]
  if hits:reference_out.append({'path':str(p),'size':len(b),'sha256':hashlib.sha256(b).hexdigest(),'references':hits})
stage='mission_manifest_inventory'
manifest_out=[];seen=0;truncated=False
mission_dir=ROOT/'04_reports'/MISSION
for directory,dirs,names in os.walk(mission_dir,followlinks=False):
 depth=len(Path(directory).relative_to(mission_dir).parts)
 dirs[:]=[d for d in dirs if not d.startswith('.') and not (Path(directory)/d).is_symlink()] if depth<1 else []
 for name in names:
  seen+=1
  if seen>2048:truncated=True;break
  if not (name.endswith('.json') and ('manifest' in name or 'MANIFEST' in name)):continue
  p=Path(directory)/name
  if p.is_symlink():continue
  b=raw(p);d=json.loads(b)
  if not isinstance(d,dict):continue
  fields=('schema_version','manifest_id','delivery_id','task_id','registry_role','immutable_delivery_manifest',
          'active_root_sha256','revision','delivery_revision','engineering_value_gate_required',
          'frozen_review_criteria_required','construction_started_at','supersedes_delivery_identity','status')
  manifest_out.append({'path':str(p),'sha256':hashlib.sha256(b).hexdigest(),
                       'fields':{k:d[k] for k in fields if k in d}})
 if truncated:break
stage='supplementary_sources'
pattern=re.compile(r"(?i)(?:api_key|access_token|refresh_token|client_secret|password|authorization)\s*['\"]?\s*[:=]\s*['\"][^'\"]+['\"]|-----BEGIN .*PRIVATE KEY-----|\bsk-[A-Za-z0-9_-]{20,}|\bya29\.[A-Za-z0-9_-]+")
sources=[]
for name in ('10_scripts/active_root_contract.py','09_configs/hermes/scripts/canonical_review.py','09_configs/hermes/scripts/do_acceptance.py'):
 p=ROOT/name;b=raw(p,131072);lines=b.decode().splitlines(True);redacted=[]
 for i,line in enumerate(lines):
  if pattern.search(line):lines[i]='# REDACTED_SECRET_LIKE_LITERAL\n';redacted.append(i+1)
 sources.append({'path':str(p),'source_sha256':hashlib.sha256(b).hexdigest(),'size':len(b),'redacted_lines':redacted,'content':''.join(lines)})
stage='service_metadata'
import subprocess
r=subprocess.run(['/usr/bin/systemctl','show','hermes-gateway-cloud-hub.service',
                  '-p','ActiveState','-p','SubState','-p','MainPID','-p','FragmentPath'],
                 capture_output=True,text=True,timeout=3)
service=dict(line.split('=',1) for line in r.stdout.splitlines() if '=' in line)
assert set(service)<= {'ActiveState','SubState','MainPID','FragmentPath'}
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'host_identity_verified':True,'hub_writes':0,'registry':state_out,
 'jobs':{'path':str(jobs_path),'sha256':hashlib.sha256(jobs_raw).hexdigest(),'total_jobs':len(jobs),'matching_jobs':job_out},
 'reference_scan':{'direct_code_files':scanned,'total_bytes':total,'skipped_oversize':skipped,'matches':reference_out},
 'mission_manifests':{'root':str(mission_dir),'max_depth':1,'entries_seen':seen,'truncated':truncated,'matches':manifest_out},
 'service':service,'sources':sources}))
'''


def main():
    compile(PROBE, '<read-only-runtime>', 'exec')
    run = subprocess.run(SSH, input=PROBE, capture_output=True, text=True, timeout=35)
    if run.returncode or len(run.stdout) > 1048576:
        if run.stdout.startswith('{') and len(run.stdout) < 2048:
            print(run.stdout)
        raise RuntimeError('READ_ONLY_RUNTIME_FAILED')
    result = json.loads(run.stdout)
    for row in result.pop('sources'):
        content = row.pop('content')
        target = HERE / 'source' / Path(row['path']).name
        target.write_text(content)
        row['captured_sha256'] = hashlib.sha256(target.read_bytes()).hexdigest()
        row['local_path'] = str(target)
        result.setdefault('supplementary_source_pins', []).append(row)
    target = HERE / 'runtime_snapshot.json'
    target.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
