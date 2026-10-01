"""Bounded source-only snapshot. No protected outcomes or remote writes."""
import base64
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
MISSION = HERE.parents[2]
FILES = ('original_export_consumer.py', 'research_program_controller.py',
         'development_economic_interpretation.py', 'research_runtime_compatibility.py',
         'qf_research_cashflow.py', 'original_export_custody.py')
REMOTE = r'''
import base64, hashlib, json, socket, urllib.request
from pathlib import Path
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
identity = {'host': socket.gethostname()}
for key in ('region-id','instance-id','eipv4'):
    with opener.open('http://100.100.100.200/latest/meta-data/'+key,timeout=5) as r:
        identity[key] = r.read(256).decode().strip()
assert identity == {'host':'cloud-hub-01','region-id':'cn-hongkong',
                    'instance-id':'i-j6c5p1lit9c8w4oq4wlr','eipv4':'47.239.19.85'}
root = Path('/opt/quant-fabric')
files = {}
for name in ('original_export_consumer.py','research_program_controller.py',
             'development_economic_interpretation.py','research_runtime_compatibility.py'):
    p = root/'10_scripts'/name
    if not p.exists():
        files[name] = {'path':str(p),'status':'NOT_PRESENT_AT_THIS_PATH'}
        continue
    assert not p.is_symlink() and p.stat().st_size < 262144
    raw = p.read_bytes()
    files[name] = {'sha256':hashlib.sha256(raw).hexdigest(),
                   'source_base64':base64.b64encode(raw).decode()}
p = root/'11_packages/research_programs/carry-cashflow-development-20260909-v6/program.json'
assert p.stat().st_size < 131072
raw = p.read_bytes()
assert hashlib.sha256(raw).hexdigest() == '7ce5a3b8c291b14696b212ecf414f86f56c6e9cc8bff020c685a14f775708a79'
program = json.loads(raw)
print(json.dumps({'identity':identity,'files':files,'program':program,
                  'program_sha256':hashlib.sha256(raw).hexdigest()}))
'''


def main():
    records = {'observed_at': datetime.now(timezone.utc).isoformat(), 'local': {}, 'hub': {}}
    for name in FILES:
        path = MISSION / 'candidate' / name
        raw = path.read_bytes()
        target = HERE / 'snapshot/local' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        records['local'][name] = {'path': str(path), 'sha256': hashlib.sha256(raw).hexdigest()}
    command = ['ssh', '-i', str(Path.home()/'.ssh/aliyun_cloud_hub_01'),
               '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15', 'root@47.239.19.85', 'python3 -B -']
    result = subprocess.run(command, input=REMOTE, text=True, capture_output=True, timeout=60)
    if result.returncode:
        raise RuntimeError(result.stderr[-2000:])
    body = json.loads(result.stdout)
    records['hub_identity'] = body['identity']
    for name, row in body['files'].items():
        if 'source_base64' not in row:
            records['hub'][name] = row
            continue
        raw = base64.b64decode(row['source_base64'])
        assert hashlib.sha256(raw).hexdigest() == row['sha256']
        target = HERE / 'snapshot/hub' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        records['hub'][name] = {'path': '/opt/quant-fabric/10_scripts/'+name,
                               'sha256': row['sha256'],
                               'equals_local': row['sha256'] == records['local'][name]['sha256']}
    program = body['program']
    (HERE/'frozen_program_input.json').write_text(json.dumps(program, indent=2)+'\n')
    records['program_sha256'] = body['program_sha256']
    records['program_trials'] = [{key: trial.get(key) for key in ('trial_id','depends_on','when')}
                                for trial in program['trials']]
    records['historical_balance_fact'] = {'source': 'User report of 106 inventory; original evidence not opened',
                                          'actual': 10000, 'requested': 1000}
    records['remote_command'] = command
    (HERE/'source_inventory.json').write_text(json.dumps(records, indent=2)+'\n')
    print(json.dumps(records, indent=2))


if __name__ == '__main__':
    main()
