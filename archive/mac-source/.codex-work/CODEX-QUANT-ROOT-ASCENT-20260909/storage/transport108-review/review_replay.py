"""Independent bounded replay: all remote writes redirected to memory."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
D = HERE.parents[1]
OWNER = D / 'research/transport108-investigation'
BASE = D / 'worker-v106/runtime-investigation/route/base/hub_main.py'

REMOTE = r'''
import ast, copy, hashlib, json, os, sqlite3, stat, time, uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
ROOT = Path('/opt/quant-fabric')
INBOX = ROOT/'03_evidence/inbox'
base_raw = (ROOT/'06_services/cloud-hub-api/main.py').read_bytes()
assert hashlib.sha256(base_raw).hexdigest() == EXPECTED_BASE
ids = ['worker-self-update-local-01-001-'+suffix for suffix in ('077','078','079','080')]
c = sqlite3.connect((ROOT/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro', uri=True, timeout=3)
deadline = time.monotonic()+8
c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
q = "SELECT ledger_path,payload_json FROM outbox WHERE ledger_path IN (?,?) AND json_extract(payload_json,'$.task_id') IN (?,?,?,?) ORDER BY commit_seq,ordinal LIMIT 257"
rows = c.execute(q, (str(ROOT/'14_ledgers/tasks.jsonl'), str(ROOT/'14_ledgers/evidence_index.jsonl'), *ids)).fetchall()
assert len(rows) < 257
c.close()
tasks, generic, indexes = {}, {}, []
for path, raw in rows:
    row = json.loads(raw)
    if Path(path).name == 'tasks.jsonl': tasks[row['task_id']] = row
    else: generic[row['task_id']] = row; indexes.append(row)
assert set(tasks) == set(ids)
manifest = json.loads((ROOT/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes())
target = (manifest['worker_version'].lstrip('Vv'), manifest['package_hash'], manifest['source_hash'],
          hashlib.sha256(json.dumps(manifest,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest())
results = {'observed_at':datetime.now(timezone.utc).isoformat(), 'read_only':True, 'cases':[], 'metadata':[]}
for tid in ids:
    task = tasks[tid]
    results['metadata'].append({'task_id':tid,'task_seq':task.get('_v8_commit_seq'),'task_event':task.get('event'),
      'status':task.get('status'),'result_fence_status':task.get('result_fence_status'),
      'completed_at':task.get('completed_at'),'latest_index_type':generic[tid].get('evidence_type'),
      'latest_index_seq':generic[tid].get('_v8_commit_seq')})

for label, source in SOURCES.items():
    for tid in ids:
        task = tasks[tid]
        # Post-release observation, not merely failure+1s with an earlier projection.
        stamps = [task['completed_at'], task.get('timestamp') or task['completed_at'], generic[tid]['timestamp']]
        post_release = max(datetime.fromisoformat(v.replace('Z','+00:00')) for v in stamps)+timedelta(seconds=1)
        expiry = datetime.fromisoformat(task['completed_at'].replace('Z','+00:00'))+timedelta(seconds=600)
        for scenario in ('post_release','deadline','active_claim','missing_index','malformed_index','db_error','unrelated_bad_params'):
            events, created, superseded = [], [], []
            state = copy.deepcopy({tid:task})
            if scenario == 'active_claim':
                active = copy.deepcopy(task)
                active.update(task_id=tid+'-active',status='claimed')
                state[active['task_id']] = active
            if scenario == 'unrelated_bad_params':
                state['unrelated-maintenance'] = {'task_type':'probe','target_node':'other','status':'completed','params':['bad']}
            as_of = expiry if scenario == 'deadline' else post_release
            def tail(path, **kwargs):
                if path == 'memory-generation': return events
                if scenario == 'missing_index': return []
                if scenario == 'malformed_index':
                    bad=copy.deepcopy(next(r for r in reversed(indexes) if r['task_id']==tid and r.get('evidence_type')=='worker_self_update'))
                    bad['producer_attestation']='malformed'
                    return [bad]
                return indexes
            def latest_index():
                if scenario == 'missing_index': return {}
                if scenario == 'malformed_index': return {tid:tail('memory-index')[-1]}
                return generic
            ns = {'datetime':datetime,'timedelta':timedelta,'timezone':timezone,'hashlib':hashlib,'json':json,
              'Path':Path,'sqlite3':sqlite3,'stat':stat,'os':os,'uuid':uuid,
              'ensure_failure_pattern_worker_self_update_cascade':lambda:None,
              'current_worker_manifest':lambda:manifest,'current_worker_manifest_identity_hash':lambda:target[3],
              'worker_at_target_package':lambda *a:(False,'read-only-preactivation'),
              'persisted_worker_upgrade_intervention':lambda *a:{},'latest_task_states':lambda:state,
              'self_update_admin_intervention':lambda *a:{},'append_task_generation':events.append,
              'TASK_GENERATION_LEDGER':'memory-generation','EVIDENCE_INDEX':'memory-index',
              'read_jsonl_tail':tail,'latest_evidence_by_task':latest_index,'EVIDENCE_INBOX':INBOX,
              'worker_supports_self_update':lambda *a:True,'TASKS_LEDGER':'memory-tasks',
              'WORKER_PUBLIC_BASE_URL':'https://47.239.19.85:18080','now_iso':lambda:as_of.isoformat(),
              'append_jsonl':lambda *a:created.append(a),'supersede_self_update_task':lambda *a:superseded.append(a)}
            exec(compile(source,'actual_composed_API_body_'+label,'exec'),ns)
            real=ns['self_update_transport_backoff']
            ns['self_update_transport_backoff']=lambda *a:real(*a,now=as_of)
            if scenario == 'db_error':
                class BrokenSQLite:
                    Error=sqlite3.Error
                    @staticmethod
                    def connect(*a,**kw): raise sqlite3.OperationalError('independent_fixture_unavailable')
                ns['sqlite3']=BrokenSQLite
            error=None; returned=None
            try:
                returned=ns['ensure_worker_upgrade_task']('local-01','readonly-independent-replay')
                if scenario == 'post_release':
                    ns['ensure_worker_upgrade_task']('local-01','readonly-repeat')
            except Exception as exc: error=type(exc).__name__+':'+str(exc)[:160]
            results['cases'].append({'source':label,'task_id':tid,'scenario':scenario,'as_of':as_of.isoformat(),
              'returned':returned,'error':error,'task_writes':len(created),'supersedes':len(superseded),
              'generation_events':len(events),'event_types':[e.get('event') for e in events],
              'skip_reasons':[e.get('skip_reason') for e in events],
              'cooldown_sources':[{k:e.get(k) for k in ('source_task_id','source_task_commit_seq','evidence_id','evidence_commit_seq','evidence_content_sha256','retry_not_before')}
                                  for e in events if e.get('skip_reason')=='update_read_timeout'],
              'evidence_writes':sum(a[0] != 'memory-tasks' for a in created)})
print(json.dumps(results))
'''


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def selected(source):
    names = {'ensure_worker_upgrade_task','self_update_task_target','normalize_worker_version','next_task_id',
             'self_update_transport_backoff'}
    nodes = [n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)
             and (n.name in names or n.name.startswith('_transport_'))]
    assert names <= {n.name for n in nodes}
    return '\n\n'.join(ast.get_source_segment(source,n) for n in nodes)


def main():
    names = ('backoff_candidate.py','candidate_main.py','build_backoff.py','replay_actual.py','BACKOFF_BUILD.json','ACTUAL_REPLAY.json')
    raw = {name:(OWNER/name).read_bytes() for name in names}
    pins = {name:digest(data) for name,data in raw.items()}
    base = BASE.read_bytes()
    build = ast.parse(raw['build_backoff.py'])
    constants = {n.targets[0].id:ast.literal_eval(n.value) for n in build.body
                 if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)
                 and n.targets[0].id in {'BASE_SHA','HOOK'}}
    assert digest(base) == constants['BASE_SHA']
    helper = raw['backoff_candidate.py'].decode()
    defs = [ast.get_source_segment(helper,n) for n in ast.parse(helper).body if isinstance(n,ast.FunctionDef)]
    assembled = base.decode().replace('import os\n','import os\nimport stat\nimport sqlite3\n',1)
    marker='def ensure_worker_upgrade_task(node_id: str, reason: str):'
    insert='    task_id = next_task_id(f"worker-self-update-{node_id}-001", states)'
    assert assembled.count(marker) == assembled.count(insert) == 1
    assembled = assembled.replace(marker,'\n\n'.join(defs)+'\n\n\n'+marker,1).replace(insert,constants['HOOK']+insert,1)
    sources={'composed_file':selected(raw['candidate_main.py'].decode()),'owner_source_assembled_in_memory':selected(assembled)}
    script='EXPECTED_BASE='+repr(digest(base))+'\nSOURCES='+repr(sources)+'\n'+REMOTE
    command=['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=15',
             '-o','StrictHostKeyChecking=yes','-o','UpdateHostKeys=no','root@47.239.19.85',
             '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -']
    result=subprocess.run(command,input=script,text=True,capture_output=True,timeout=60)
    if result.returncode: raise RuntimeError(result.stderr[-1800:])
    report=json.loads(result.stdout)
    report.update(pins=pins,assembled_candidate_sha256=digest(assembled.encode()),
                  composed_matches_owner_sources=assembled.encode()==raw['candidate_main.py'],
                  files_still_same={name:digest((OWNER/name).read_bytes())==expected for name,expected in pins.items()},
                  api_scope='Actual extracted ensure_worker_upgrade_task and transport functions; native evidence reads, state/admin/auth dependencies stubbed, all writes memory-only; not ASGI HTTP acceptance')
    (HERE/'REPLAY.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in {'cases'}}))
    for scenario in sorted({r['scenario'] for r in report['cases']}):
        cases=[r for r in report['cases'] if r['source']=='composed_file' and r['scenario']==scenario]
        print(json.dumps({'scenario':scenario,'cases':len(cases),'task_writes':[r['task_writes'] for r in cases],
                          'errors':[r['error'] for r in cases]}))


if __name__=='__main__': main()
