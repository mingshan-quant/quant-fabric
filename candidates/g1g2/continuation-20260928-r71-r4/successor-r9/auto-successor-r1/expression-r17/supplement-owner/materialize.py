"""Create deployable files ONLY inside supplement-owner from one explicit capture."""
import json
from pathlib import Path
from owner_launcher_plan import build,encoded,load_capture,sha

HERE=Path(__file__).resolve().parent

def save(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as stream:stream.write(raw)

def main():
    capture=load_capture(HERE/'evidence/hub-20260930T103641Z.json')
    plan,artifacts,owners,files=build(capture)
    save(HERE/'consumer_owner_scope.json',owners)
    for row in plan['launchers']:
        source=files[row['target']]
        save(HERE/row['preimage_file'],source['text'].encode())
    for relative,data in artifacts.items():save(HERE/relative,data)
    helper=str(plan['original_helpers']['module']['path'])
    root='/opt/quant-fabric/'
    save(HERE/'retained/deploy_accepted.py',files[root+helper]['text'].encode())
    guard=root+helper.rsplit('/',1)[0]+'/legacy_terminal_guard.py'
    save(HERE/'retained/legacy_terminal_guard.py',files[guard]['text'].encode())
    save(HERE/'launcher-plan.json',encoded(plan))
    custody=dict(schema_version='owner_supplement_staged_custody_v1',independent_acceptance=False,
        artifacts=[dict(path=str(p.relative_to(HERE)),sha256=sha(p.read_bytes()),bytes=p.stat().st_size)
            for p in sorted(HERE.rglob('*')) if p.is_file() and
            ('launchers' in p.parts or 'preimage' in p.parts or 'retained' in p.parts or
             p.name in ('launcher-plan.json','consumer_owner_scope.json'))])
    save(HERE/'staged-custody.json',encoded(custody))
    print(json.dumps(dict(plan=str(HERE/'launcher-plan.json'),sha256=sha((HERE/'launcher-plan.json').read_bytes()),
        owner_scope_sha256=sha(owners),launchers=len(artifacts),changed_sources=sum(a!=plan['current_CAS']['source21_after'][n]
        for n,a in plan['current_CAS']['source21_before'].items()),Root_writes=False)))

if __name__=='__main__':main()
