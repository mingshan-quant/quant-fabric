"""Exact-byte local fixture and plan preparation; no network or Hub writes."""
import hashlib,json
from pathlib import Path
D=Path(__file__).resolve().parent;C=D.parent
def sha(raw):return hashlib.sha256(raw).hexdigest()
def put(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():assert path.read_bytes()==raw,path
    else:
        with path.open('xb') as f:f.write(raw)
def main():
    nativepath=C/'terminal-release-integrity/report-migration-diagnosis/native-readonly.json'
    p0=json.loads(nativepath.read_bytes())
    assert sha((D/'preimage/operating_report.py').read_bytes())==p0['runtime']['operating_report.py']
    previous=C/'terminal-release-integrity/report-migration/fixture'
    history=[];folder='04_reports/operating_daily/qf-daily-20260920-bj0600/'
    for name,row in p0['files'].items():
        if row['exists']:
            raw=row['text'].encode();assert sha(raw)==row['sha256'];put(D/'fixture'/folder/name,raw)
            if name!='current.json':history.append({'path':folder+name,'sha256':row['sha256']})
    assert not p0['files']['delivery.json']['exists'] and not p0['files']['delivery_message.md']['exists']
    sources=[]
    for name in ('operating_report.py','reporting_snapshot.py','reporting_dimensions.py'):
        src=D/'candidate'/name if name=='operating_report.py' else previous/'10_scripts'/name
        raw=src.read_bytes()
        if name!='operating_report.py':assert sha(raw)==p0['runtime'][name]
        put(D/'fixture/10_scripts'/name,raw);sources.append({'path':'10_scripts/'+name,'sha256':sha(raw)})
    root=previous/'00_root_seed/current_root_package.json';put(D/'fixture/00_root_seed/current_root_package.json',root.read_bytes())
    plan={'schema':'exact_0002_to_0003_renderer_migration_v1','report_id':'qf-daily-20260920-bj0600',
        'window_end':'2026-09-19T22:00:00+00:00','source_capture_sha256':sha(nativepath.read_bytes()),
        'runtime_sources':sources,'immutable_history':history,
        'root_pointer':{'path':'00_root_seed/current_root_package.json','sha256':sha(root.read_bytes())},
        'old_pointer':{'path':folder+'current.json','sha256':p0['files']['current.json']['sha256']},
        'historical_renderer':{'path':'preimage/operating_report.py','sha256':sha((D/'preimage/operating_report.py').read_bytes())},
        'scope':'MIGRATION_ONLY_NO_SEND_NO_PERSISTENT_READER_CHANGE'}
    put(D/'plan.json',(json.dumps(plan,indent=2,sort_keys=True)+'\n').encode())
    put(D/'source-native-readonly.json',nativepath.read_bytes())
    put(D/'test_support/legacy_report.py',(C/'terminal-release-integrity/report-migration/package/frozen-old-operating-report.py').read_bytes())
    put(D/'test_support/test_compact.py',(C/'report-boundary/test_compact.py').read_bytes())
    print(json.dumps({'candidate':sources[0]['sha256'],'plan':sha((D/'plan.json').read_bytes())}))
if __name__=='__main__':main()
