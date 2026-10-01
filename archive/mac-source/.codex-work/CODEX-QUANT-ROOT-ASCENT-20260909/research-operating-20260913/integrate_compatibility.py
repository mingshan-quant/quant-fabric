"""One CAS batch for existing paired program and protected input consumption."""
import hashlib
import json
import sys
from context import B, REMOTE, run, save, stage_files


def main():
    mode = sys.argv[1]
    assert mode in {'dry-run', 'apply'}
    reviewed = json.loads((B / 'reviewed-compatibility-inputs.json').read_bytes())
    dest = B / 'compatibility-source-publication'
    rows, paths = [], []
    for item in reviewed['files']:
        src = B / item['source']
        raw = src.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == item['after_sha256']
        p = dest / 'source' / item['target']
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():
            assert p.read_bytes() == raw
        else:
            with p.open('xb') as f:
                f.write(raw)
        rows.append({**item, 'source': 'source/' + item['target']})
        paths.append(p)
    helper = B / reviewed['deployment_helper']['path']
    assert hashlib.sha256(helper.read_bytes()).hexdigest() == reviewed['deployment_helper']['sha256']
    p = dest / 'deploy_hub_delta.py'
    if p.exists():
        assert p.read_bytes() == helper.read_bytes()
    else:
        with p.open('xb') as f:
            f.write(helper.read_bytes())
    plan = {'batch': 'compatibility-private-source',
            'root_pointer_sha256': 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d',
            'existing_locks': ['/run/lock/quant-fabric-canonical-control-cycle.lock',
                               '/opt/quant-fabric/14_ledgers/.research_program_admission.lock'],
            'files': rows}
    plan_path = save('compatibility-source-publication/plan.json', plan)
    stage_files(paths + [p, plan_path])
    outcome = run('BASE=' + repr(REMOTE + '/compatibility-source-publication') + '\nMODE=' + repr(mode) + r'''
from pathlib import Path
import subprocess,json,sys
B=Path(BASE)
p=subprocess.run([sys.executable,'-B',str(B/'deploy_hub_delta.py'),'--stage',BASE,
 '--plan',str(B/'plan.json'),'--mode',MODE],capture_output=True,text=True,timeout=60)
print(json.dumps({'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}))
''', 80)
    save('compatibility-' + mode + '-transport.json', outcome)
    print(json.dumps(outcome))
    assert outcome['returncode'] == 0


if __name__ == '__main__':
    main()
