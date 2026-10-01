"""Follow the discovered alternate five-dimension writer, not a full-system scan."""
import json
from run_remote import HERE, remote
code=(HERE/'remote_capacity.py').read_text().split("if __name__ == '__main__':")[0]
code+=r'''
identity()
R=Path('/opt/quant-fabric')
rows=[]
for name in ('daily_five_dimension_canonical.jsonl','five_dimension_metrics_v2.jsonl'):
    p=R/'14_ledgers'/name
    with p.open('rb') as f:
        f.seek(max(0,p.stat().st_size-65536)); raw=f.read().splitlines()[-1]
    row=json.loads(raw)
    rows.append({'path':str(p),'last_line_sha256':hashlib.sha256(raw).hexdigest(),
                 **{k:row.get(k) for k in ('event','date','timestamp','generated_at','observed_at','source','source_file','stage')}})
jobs=json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())
jobs=jobs['jobs'] if isinstance(jobs,dict) else jobs
consumers=[]
for j in jobs:
    if 'daily_control_plane' in str(j.get('script')) or 'control-plane' in j.get('name',''):
        consumers.append({k:j.get(k) for k in ('id','name','enabled','schedule','script','no_agent','last_run_at','last_status','next_run_at')})
refs=[]
for root in (R/'10_scripts',R/'09_configs/hermes/scripts'):
    for p in root.glob('*'):
        if p.is_file() and not p.is_symlink() and p.suffix in ('.sh','.py') and p.stat().st_size<300000:
            lines=p.read_text(errors='replace').splitlines()
            matches=[{'line':i+1,'text':l[:300]} for i,l in enumerate(lines) if 'daily_control_plane' in l]
            if matches:refs.append({'path':str(p),'sha256':digest(p),'lines':matches[:10]})
result={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'extends':'morning-watchdog-audit.json','mode':'READ_ONLY_NO_RUN_NO_BACKFILL',
        'alternate_writer':'/opt/quant-fabric/10_scripts/daily_control_plane.py',
        'alternate_output':'/opt/quant-fabric/14_ledgers/daily_five_dimension_canonical.jsonl',
        'ledger_source_identities':rows,'configured_consumers':consumers,'caller_references':refs,
        'finding':'An alternate canonical snapshot writer exists and has newer dated output. Its declared metrics-v2 source last observed line remains older. Fresh output date alone does not prove source refresh or an authorized replacement of the sentinel five-ledger contract.',
        'migration_status':'NOT_PROVEN_IN_BOUNDED_CURRENT_CALLER_AND_SCHEDULE_SURFACE',
        'required_integration':'Main owner must reconcile sentinel expectations with intended current producer/source semantics; do not blindly restore old generator, retire sentinel, or synthesize daily rows.',
        'economic_or_canonical_write':False}
save('watchdog-lineage-check.json',result)
print(json.dumps(result))
'''
r=remote(code,'watchdog-lineage-readback.json',show=False)
assert r.returncode==0
data=json.loads(r.stdout)
print(json.dumps(data,ensure_ascii=False))
