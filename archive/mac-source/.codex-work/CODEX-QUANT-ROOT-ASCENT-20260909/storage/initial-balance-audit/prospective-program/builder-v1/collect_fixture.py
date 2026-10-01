"""Read exact public v6 inputs/API source for offline builder tests; no Hub writes."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
REMOTE = r'''
import base64, hashlib, json, socket, urllib.request
from pathlib import Path
from urllib.parse import urlsplit
root = Path('/opt/quant-fabric')
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
identity = {'hostname':socket.gethostname()}
for key in ('region-id','instance-id','eipv4'):
    with opener.open('http://100.100.100.200/latest/meta-data/'+key,timeout=5) as r:
        identity[key] = r.read(256).decode().strip()
assert identity == {'hostname':'cloud-hub-01','region-id':'cn-hongkong',
    'instance-id':'i-j6c5p1lit9c8w4oq4wlr','eipv4':'47.239.19.85'}
files = {}
def get(relative, expected=None, limit=262144):
    path = root/relative
    assert not path.is_symlink() and root in path.resolve().parents
    assert 0 < path.stat().st_size <= limit
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    assert expected is None or sha == expected
    files[relative] = {'sha256':sha,'bytes':len(raw),'base64':base64.b64encode(raw).decode()}
    return raw
def check_public(value):
    if isinstance(value,dict):
        for key,item in value.items():
            assert key.lower() not in {'password','api_key','apikey','api_secret','secret','access_token','authorization'}
            check_public(item)
    elif isinstance(value,list):
        for item in value: check_public(item)
    elif isinstance(value,str) and value.startswith(('http://','https://')):
        url = urlsplit(value)
        assert url.username is None and url.password is None and not url.query
base = '11_packages/research_programs/carry-cashflow-development-20260909-v6/'
program = json.loads(get(base+'program.json','7ce5a3b8c291b14696b212ecf414f86f56c6e9cc8bff020c685a14f775708a79'))
trial = next(t for t in program['trials'] if t['trial_id']=='baseline')
task = json.loads(get(trial['task_payload_path'],trial['task_payload_sha256']))
check_public(task)
contract = json.loads(get(trial['strategy_contract_path'],trial['strategy_contract_sha256']))
get(base+contract['artifact_file'],contract['artifact_sha256'])
spec = task['params']['research_input_artifact']
for kind in ('manifest','bundle'):
    filename = spec[kind+'_filename']
    assert Path(filename).name == filename
    get('11_packages/research_artifacts/'+filename,spec[kind+'_sha256'],4194304)
metadata = task['params']['deterministic_validator_metadata']
get('11_packages/'+metadata['bundle_filename'],metadata['bundle_sha256'])
get('11_packages/deterministic_validator_metadata_contract_registry_v1.json',limit=4194304)
binding = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/strategy-compat/carry-cashflow-development-20260909-v6/source_binding_additions.json'
check_public(json.loads(get(binding)))
for name in ('research_artifact_revision_producer.py','deterministic_validator_metadata_artifact_producer.py'):
    get('10_scripts/'+name)
print(json.dumps({'identity':identity,'files':files}))
'''


def main():
    command = ['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes',
               '-o','ConnectTimeout=15','root@47.239.19.85','python3 -B -']
    result = subprocess.run(command,input=REMOTE,text=True,capture_output=True,timeout=60)
    if result.returncode:
        raise RuntimeError(result.stderr[-1200:])
    body = json.loads(result.stdout)
    records = {}
    for relative,item in body['files'].items():
        raw = base64.b64decode(item.pop('base64'))
        assert hashlib.sha256(raw).hexdigest() == item['sha256']
        path = HERE/'fixture_root'/relative
        path.parent.mkdir(parents=True,exist_ok=True)
        if path.exists():
            assert path.read_bytes() == raw, 'fixture_changed:' + relative
        else:
            with path.open('xb') as stream: stream.write(raw)
        records[relative] = item
    receipt = {'identity':body['identity'],'command':command,'files':records,
               'scope':'public frozen input artifacts and API code only; no outcomes or remote writes'}
    with (HERE/'fixture_inventory.json').open('w') as stream:
        json.dump(receipt,stream,indent=2,sort_keys=True)
        stream.write('\n')
    print(json.dumps({'files':len(records),'bytes':sum(v['bytes'] for v in records.values()),
                      'api_pins':{k:v['sha256'] for k,v in records.items() if k.startswith('10_scripts/')}}))


if __name__ == '__main__':
    main()
