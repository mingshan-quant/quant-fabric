"""Identity-gated read-only hashes of current public Worker package and evidence."""
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
C = HERE.parents[1]
sys.path.insert(0, str(C))
from context import run

CODE = r'''
from pathlib import Path
import datetime,hashlib,io,json,zipfile
R=Path('/opt/quant-fabric')
sha=lambda b:hashlib.sha256(b).hexdigest()
mp=R/'11_packages/local-worker-client_windows_v1_manifest.json'
zp=R/'11_packages/local-worker-client_windows_v1.zip'
mb=mp.read_bytes();m=json.loads(mb);zb=zp.read_bytes()
if len(zb)>2000000:raise ValueError('bounded_worker_package')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'manifest':{'path':str(mp),'sha256':sha(mb),'value':{k:m[k] for k in ('worker_version','source_hash','package_hash','zip_sha256')}},
 'package':{'path':str(zp),'sha256':sha(zb),'bytes':len(zb)},'members':[]}
names={'local_worker_client.py','qf_native_execution_artifact.py','qf_native_execution_contract.py',
 'qf_research_cashflow.py','qf_original_export_recovery.py','qf_original_export_audit.py'}
pins={Path(x['path']).name:x['sha256'] for x in m['files'] if Path(x['path']).name in names}
with zipfile.ZipFile(io.BytesIO(zb)) as z:
 for info in z.infolist():
  if Path(info.filename).name not in names:continue
  if info.file_size>2000000:raise ValueError('source_size_bound')
  b=z.read(info);h=sha(b)
  if h!=pins[Path(info.filename).name]:raise ValueError('member_manifest_mismatch')
  out['members'].append({'name':info.filename,'sha256':h,'bytes':len(b)})
if len(out['members'])!=len(names) or sha(zb)!=m['package_hash']:raise ValueError('package_pin')
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
out['worker']={k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','worker_generation')}
ep=R/'03_evidence/inbox/2026-09-20T05-26-37_local-01_053492f58d9e_freqtrade_min_backtest_local-01_20260920T052632Z.json'
b=ep.read_bytes()
out['evidence']={'path':str(ep),'sha256':sha(b),'bytes':len(b)}
out['mutations']=False
print(json.dumps(out))
'''


def main():
    value = run(CODE, 60)
    stage = C / 'worker-publication/targets/v130/stage-v130'
    for item in value['members']:
        path = stage / Path(item['name']).name
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != item['sha256']:
            raise ValueError('retained_source_not_current:' + str(path))
        item['local_path'] = str(path)
    old = json.loads((HERE.parent / 'first-economic-raw.json').read_bytes())
    if old['sha256'] != value['evidence']['sha256']:
        raise ValueError('actual_raw_identity_mismatch')
    target = HERE / 'CURRENT_IDENTITY.json'
    if target.exists():
        raise ValueError('identity_receipt_already_exists')
    target.write_text(json.dumps(value, sort_keys=True, indent=2) + '\n')
    print(json.dumps(value, indent=2))


if __name__ == '__main__':
    main()
