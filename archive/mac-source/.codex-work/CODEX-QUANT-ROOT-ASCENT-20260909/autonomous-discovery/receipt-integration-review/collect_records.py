#!/usr/bin/env python3
"""Readonly structural records only; no data rows, results, model, or auth files."""
import base64
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
from datetime import datetime, timezone

BASE = Path(__file__).resolve().parent
PROGRAM = '11_packages/research_programs/carry-cashflow-development-20260909-v6/program.json'
EXPECTED = '7ce5a3b8c291b14696b212ecf414f86f56c6e9cc8bff020c685a14f775708a79'


def main():
    remote = '''import pathlib,json,hashlib,base64
r=pathlib.Path('/opt/quant-fabric')
out={}
def get(name, expected):
 p=r/name
 if p.is_symlink() or p.stat().st_size>1048576: raise ValueError('bounded_regular_record')
 raw=p.read_bytes()
 if hashlib.sha256(raw).hexdigest()!=expected: raise ValueError('frozen_hash_changed')
 out[name]={'sha256':expected,'base64':base64.b64encode(raw).decode()}
 return json.loads(raw)
p=get(PROGRAM,EXPECTED)
assert p['sample_class']=='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS'
parent=p['supersedes_engineering_program']
assert parent['path']=='11_packages/research_programs/carry-cashflow-development-20260909-v5/program.json'
assert parent['sha256']=='02fa22e6a18040be6f441c7d5b48cad9ab8ac11279e980caf54dd81937e2a1d2'
programs=[p,get(parent['path'],parent['sha256'])]
for program in programs:
 assert program['sample_class']=='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS' and len(program['trials'])==4
 for t in program['trials']:
  prefixes=tuple('11_packages/research_programs/carry-cashflow-development-20260909-v'+v+'/' for v in ('4','5','6'))
  for field in ('task_payload','strategy_contract'):
   name=t[field+'_path']
   assert name.startswith(prefixes) and '..' not in pathlib.Path(name).parts
   get(name,t[field+'_sha256'])
for t in p['trials']:
 name=t['task_payload_path']
 assert name.startswith('11_packages/research_programs/carry-cashflow-development-20260909-v6/') and '..' not in pathlib.Path(name).parts
 task=get(name,t['task_payload_sha256'])
 assert task['task_type']=='freqtrade_min_backtest' and task['params']['candidate_stage']=='discovery'
 assert not task['params'].get('oos_timerange')
 if t['trial_id']=='baseline':
  spec=task['params']['research_input_artifact']
  filename=spec['manifest_filename']
  assert pathlib.Path(filename).name==filename and filename.startswith('qf_research_artifact_carry-cashflow-development-20260909-v6-baseline_')
  get('11_packages/research_artifacts/'+filename,spec['manifest_sha256'])
print(json.dumps(out))
'''
    remote = 'PROGRAM=' + repr(PROGRAM) + '\nEXPECTED=' + repr(EXPECTED) + '\n' + remote
    result = subprocess.run(['ssh', '-i', str(Path.home()/'.ssh/aliyun_cloud_hub_01'),
        '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', 'root@47.239.19.85',
        'python3 -c '+shlex.quote(remote)], capture_output=True, text=True, timeout=45, check=True)
    packet = json.loads(result.stdout)
    records = {}
    for name, value in packet.items():
        raw = base64.b64decode(value['base64'], validate=True)
        assert hashlib.sha256(raw).hexdigest() == value['sha256']
        path = BASE/'records'/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        records[name] = {'sha256': value['sha256'], 'bytes': len(raw)}
    source = BASE.parents[1]/'MISSION.md'
    # This is a Builder-maintained scope record, explicitly not an Owner signature.
    raw = source.read_bytes()
    (BASE/'records/MISSION.builder-scope-snapshot.md').write_bytes(raw)
    receipt = {'status': 'READONLY_FROZEN_STRUCTURAL_RECORDS_COLLECTED_NOT_DATA_REVIEW',
        'at': datetime.now(timezone.utc).isoformat(), 'records': records,
        'builder_scope_record': {'source': str(source), 'sha256': hashlib.sha256(raw).hexdigest(),
                                'owner_signature': False},
        'data_rows_opened': 0, 'outcome_bodies_opened': 0, 'secret_files_opened': 0,
        'live_writes': 0, 'model_calls': 0}
    (BASE/'RECORDS.json').write_text(json.dumps(receipt, indent=2, sort_keys=True)+'\n')
    print(json.dumps({'status': receipt['status'], 'frozen_records': len(records), 'live_writes': 0}))


if __name__ == '__main__':
    main()
