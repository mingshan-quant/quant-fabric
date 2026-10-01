"""One bounded host-guarded read; no recovery invocation, staging or dispatch."""
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("recovery_read_transport", HERE.parents[1] / "context.py")
transport = importlib.util.module_from_spec(spec)
spec.loader.exec_module(transport)

CODE = r'''
import datetime,hashlib,json
from pathlib import Path
root=Path('/opt/quant-fabric')
base=root/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/paired-readiness-20260913'
paths=[root/'00_root_seed/current_root_package.json',
       root/'10_scripts/worker_dispatch_gate.py',
       base/'publication116/publish_worker_v116.py',
       base/'publication116/transaction-115-to-116/transaction.json',
       base/'publication116/transaction-115-to-116/target116.zip',
       base/'publication116/transaction-115-to-116/target116_manifest.json',
       root/'11_packages/local-worker-client_windows_v1.zip',
       root/'11_packages/local-worker-client_windows_v1_manifest.json',
       root/'11_packages/local-worker-client_windows_v1/local_worker_client.py']
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[]}
for p in paths:
 if p.is_symlink() or not p.is_file():
  out['files'].append({'path':str(p),'status':'NOT_REGULAR_FILE'});continue
 raw=p.read_bytes()
 out['files'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)})
state=json.loads((root/'14_ledgers/latest_node_state.json').read_bytes())
worker=state.get('workers',state).get('local-01',{})
out['worker_observation']={k:worker.get(k) for k in ('canonical_authoritative','canonical_runtime_observed_at',
 'worker_version','package_hash','runtime_source_hash','manifest_identity_hash','runtime_instance_id',
 'worker_generation','current_task','current_claim_id','startup_owner')}
out.update({'production_apply':False,'production_dry_run':False,'task_created':False,
            'eligibility':'NOT_EVALUATED; historical read does not authorize future execution'})
print(json.dumps(out))
'''

if __name__ == "__main__":
    output = HERE / "source-readback.json"
    if output.exists():
        raise SystemExit("Retain original readback; no automatic repeated probes")
    result = transport.run(CODE, limit=45)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(json.dumps(result, sort_keys=True))
