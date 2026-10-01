"""Read root identity and known prior-proof filenames, never keys or sessions."""
import json
from inspect_contract import context, save

result = context.run(r'''
import datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');p=R/'00_root_seed/current_root_package.json'
raw=p.read_bytes();v=json.loads(raw);target=Path(v['path']).resolve()
assert target.parent==(R/'00_root_seed').resolve()
target_sha=hashlib.sha256(target.read_bytes()).hexdigest()
assert target_sha==v['sha256']
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'root':{'package_path':str(target),'package_sha256':target_sha,
         'pointer_path':str(p),'pointer_sha256':hashlib.sha256(raw).hexdigest()},'proof_files':[]}
for p in (R/'04_reports').iterdir():
 if p.is_file() and any(t in p.name for t in ('R45','R16','R13')):
  out['proof_files'].append({'path':str(p),'bytes':p.stat().st_size})
jobs=json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes()).get('jobs',[])
out['existing_consumers']=[{k:j.get(k) for k in ('id','name','enabled','script','schedule','no_agent','last_run_at','last_status')}
 for j in jobs if any(s in str(j.get('script','')) for s in ('canonical_delivery','delegation_continuity'))]
print(json.dumps(out))
''', 90)
save('root-and-prior-proof-metadata.json', result)
print(json.dumps(result, indent=2))
