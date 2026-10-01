"""Bounded current-turn observation, not a daemon or scheduler."""
import datetime
import json
import time
from context import B, run, save, stage_files

CODE = r'''
from pathlib import Path
import datetime,json,sqlite3,sys
R=Path('/opt/quant-fabric');sys.path.insert(0,str(R/'10_scripts'))
from worker_dispatch_gate import evaluate_worker_dispatch
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
gate=evaluate_worker_dispatch('local-01',root=R,require_idle=True,required_version='V1.1.23.116',
 required_capabilities=['worker_paired_readiness_v1'],task_risk_class='PACKAGE_ATTESTATION',task_type='worker_paired_readiness')
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
rows=[]
for seq,raw in c.execute('SELECT commit_seq,payload_json FROM outbox WHERE ledger_path=? AND commit_seq>3274 ORDER BY commit_seq,ordinal',(str(R/'14_ledgers/tasks.jsonl'),)):
 t=json.loads(raw)
 if t.get('task_type') in ('worker_self_update','worker_startup_governance_check','worker_paired_readiness'):
  rows.append({'commit':seq,**{k:t.get(k) for k in ('task_id','task_type','timestamp','status','target_node','claimed_by','worker_generation','claim_id','result_id','lease_expires_at')}})
c.close()
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'worker':{k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','startup_owner','worker_generation')},'gate':gate,'events':rows}))
'''


if __name__ == '__main__':
    start, samples, previous = time.monotonic(), [], None
    while True:
        observation = run(CODE, 45)
        samples.append(observation)
        signature = json.dumps({'worker': observation['worker'], 'blockers': observation['gate']['blockers'],
                                'events': observation['events']}, sort_keys=True)
        if signature != previous:
            print(json.dumps({'at': observation['at'], 'version': observation['worker']['worker_version'],
                'heartbeat': observation['worker']['timestamp'], 'current_task': observation['worker']['current_task'],
                'blockers': observation['gate']['blockers'], 'recent': observation['events'][-3:]}), flush=True)
            previous = signature
        if observation['gate']['dispatch_eligible'] or time.monotonic() - start >= 600:
            break
        time.sleep(30)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    path = save('runtime-proof/worker-observation-' + stamp + '.json', {'samples': samples,
        'ready': observation['gate']['dispatch_eligible'], 'bounded_seconds': time.monotonic() - start,
        'no_task_created': True, 'no_native_approval': True})
    stage_files([path])
    print(json.dumps({'ready': observation['gate']['dispatch_eligible'], 'receipt': str(path)}), flush=True)
