"""Local-only exact-byte migration package and fixture preparation."""
import hashlib,json
from pathlib import Path

D=Path(__file__).resolve().parent

def write(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():assert path.read_bytes()==raw,path
    else:
        with path.open('xb') as stream:stream.write(raw)

def main():
    p0=json.loads((D/'p0.json').read_bytes())
    prior=json.loads((D.parent/'deployment/preflight-p0.json').read_bytes())
    old=prior['files']['10_scripts/operating_report.py']
    raw=old['text'].encode();assert hashlib.sha256(raw).hexdigest()==old['sha256']
    write(D/'package/frozen-old-operating-report.py',raw)
    refs=[]
    for rel,value in p0['files'].items():
        raw=value['text'].encode();assert hashlib.sha256(raw).hexdigest()==value['sha256']
        write(D/'fixture'/rel,raw)
        refs.append({'path':rel,'sha256':value['sha256']})
    plan={'schema':'report_single_pair_renderer_migration_v1',
          'report_id':'qf-daily-20260920-bj0600','window_end':'2026-09-19T22:00:00+00:00',
          'root_pointer':next(r for r in refs if r['path'].startswith('00_root_seed/')),
          'runtime_sources':[r for r in refs if r['path'].startswith('10_scripts/')],
          'immutable_history':[r for r in refs if r['path'].endswith(('seal.json','0001.json','0001.md'))],
          'old_pointer':next(r for r in refs if r['path'].endswith('/current.json')),
          'old_renderer':{'path':'frozen-old-operating-report.py','sha256':old['sha256']},
          'permission':'MIGRATION_ONLY_NO_SEND_NO_PERMANENT_VALIDATION_CHANGE'}
    write(D/'package/plan.json',(json.dumps(plan,indent=2,sort_keys=True)+'\n').encode())
    write(D/'package/migrate_report.py',(D/'migrate_report.py').read_bytes())
    print(json.dumps({'plan_sha256':hashlib.sha256((D/'package/plan.json').read_bytes()).hexdigest(),
                      'old_renderer_sha256':old['sha256']}))

if __name__=='__main__':main()
