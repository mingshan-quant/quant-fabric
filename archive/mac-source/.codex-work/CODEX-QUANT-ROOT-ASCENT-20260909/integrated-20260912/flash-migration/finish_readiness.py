"""Read exact existing receipts; freeze successor evidence without changing code."""
import datetime
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest


BASE = Path(__file__).resolve().parent
EXPECTED = {
    'flash_canary.py': '3bdca047db3480824c391e739e6bec1bdeb9235002b2b17af2d46be0a7e2bba2',
    'flash_migration.py': '8eb2df3619b649b8a6ec177bf7188ae9bb29a9ddd2653943c27bea111d461933',
    'dsh_model_candidate.py': '7b1784083692159eb9d5148aad87935829bf7f84fef6754c7a85ec697055e62c',
    'manifest.json': 'f19118ef2d0fb76ccd477ff3b9378f13b9f69ad0e43ef64924a5a3ba7b2a4ca8',
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def write_once(name, data):
    with (BASE / name).open('x') as stream:
        json.dump(data, stream, indent=2)
        stream.write('\n')


for name, expected in EXPECTED.items():
    assert sha((BASE / name).read_bytes()) == expected, name + ': frozen identity changed'

SSH = ['ssh', '-F', '/dev/null', '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'),
       '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10', '-o', 'LogLevel=ERROR',
       'root@47.239.19.85']
REMOTE = r'''
import datetime,hashlib,json,pathlib,sqlite3,time
R=pathlib.Path('/opt/quant-fabric')
p=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/integrated-20260912/flash-migration/authorized-compatibility-once/receipt.json'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'canary_receipt':{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()},'tasks':[],'results':[],'evidence':[]}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=3)
c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
deadline=time.monotonic()+15;c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
tid='root-ascent-20260909-dsh-runtime-attestation-20260912'
allowed_params=('research_only','trading_forbidden','live_forbidden','deploy_forbidden',
 'dry_run_forbidden','side_effects_forbidden','automatic_retry','max_attempts','expected_release_tag',
 'dedup_key','parent_mission','task_family','task_source','value_gate','activation_scope','authorization_scope')
for ledger,bucket in [('tasks.jsonl','tasks'),('results.jsonl','results'),('evidence_index.jsonl','evidence')]:
 rows=c.execute("SELECT commit_seq,ordinal,payload_sha256,payload_json FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq DESC,ordinal DESC LIMIT 4",(str(R/'14_ledgers'/ledger),tid)).fetchall()
 for seq,ordinal,digest,raw in rows:
  d=json.loads(raw)
  fields=('task_id','task_type','target_node','node_id','status','result_status','created_at','updated_at',
   'started_at','finished_at','completed_at','require_worker_version','required_capabilities',
   'attempt','attempt_id','generation','worker_generation','claim_id','evidence_id','result_id',
   'evidence_path','path','file_sha256','sha256','priority')
  item={k:d[k] for k in fields if k in d}
  item.update({'commit_seq':seq,'ordinal':ordinal,'payload_sha256':digest})
  if bucket=='tasks':
   item['params']={k:d.get('params',{})[k] for k in allowed_params if k in d.get('params',{})}
  else:item['record_field_names']=sorted(d)
  out[bucket].append(item)
c.close();print(json.dumps(out))
'''
p = subprocess.run(SSH + ['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -I -B -'],
                   input=REMOTE, text=True, capture_output=True, timeout=30)
if p.returncode:
    raise SystemExit('read-only receipt query failed: exit=' + str(p.returncode))
remote = json.loads(p.stdout)
raw = (BASE.parent / 'flash-canary-result.json').read_bytes()
receipt = json.loads(raw)
assert sha(raw) == remote['canary_receipt']['sha256']
assert receipt['status'] == 'PASS_COMPATIBILITY'
assert receipt['model_requests_attempted'] == 2 and receipt['automatic_retry'] == 0
assert receipt['economic_evidence'] is False
assert all(x['returned_model'] == 'deepseek-flash' for x in receipt['responses'])

stream = io.StringIO()
suite = unittest.defaultTestLoader.loadTestsFromNames(
    ['test_flash', 'test_dsh_candidate', 'test_worker_attestation', 'test_dsh_routing_attestation'])
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
with (BASE / 'tests-final.log').open('x') as target:
    target.write(stream.getvalue())
assert result.wasSuccessful(), stream.getvalue()
write_once('tests-final.json', {'tests_run': result.testsRun, 'failures': len(result.failures),
    'errors': len(result.errors), 'passed': True, 'python': sys.version.split()[0],
    'sidecar_model_calls': 0, 'hub_writes': 0, 'windows_direct_operations': 0,
    'scope': 'offline mocks and isolated local roundtrip; not independent or live recovery acceptance'})
admission = json.loads((BASE.parent / 'worker-attestation-admission.json').read_text())
write_once('readiness-final.json', {
    'same_mission': 'CODEX-QUANT-ROOT-ASCENT-20260909', 'observed_at': remote['at'],
    'status': 'SIDECAR_READY_FOR_INTEGRATION_NOT_ACCEPTANCE',
    'frozen_code_and_prior_manifest': EXPECTED,
    'canary': {'receipt': remote['canary_receipt'], 'local_readback_sha256': sha(raw),
        'producer': 'authorized main integrator', 'status': receipt['status'],
        'requests': 2, 'elapsed_ms': receipt['elapsed_ms'],
        'total_tokens': sum(x['usage']['total_tokens'] for x in receipt['responses']),
        'requested_and_returned_model': 'deepseek-flash', 'automatic_retry': 0,
        'economic_evidence': False, 'additional_model_calls_authorized_by_this_receipt': False},
    'worker': {'reuse_task_id': admission['task_id'], 'new_dispatch_by_sidecar': False,
        'admission_commit': admission['admission']['manifest']['canonical_transaction'],
        'tasks': remote['tasks'], 'results': remote['results'], 'evidence': remote['evidence'],
        'effective_windows_model': 'UNKNOWN_NOT_PROVED_BY_EXISTING_ATTESTATION',
        'plan': 'worker-attestation-plan.md',
        'candidate_extension': 'worker-extension-integration.md',
        'extension_deployed': False},
    'qq_review_producer': 'NOT_PROVEN_BOUNDED_READ_CLOSED_NO_LAUNCH',
    'secret_environment_names_only': ['DEEPSEEK_API_KEY','OPENAI_API_KEY','QQ_CLIENT_SECRET'],
    'integration': 'Main holds existing maintenance lock, quiesces all config writers, replans then model-only commit with Hermes upgrade; preserve frozen scripts.',
    'acceptance': 'NOT_PERFORMED_BY_BUILDER', 'no_new_economic_attempt': True,
})
manifest = {'task_id': 'CODEX-QUANT-ROOT-ASCENT-20260909',
            'scope': 'SIDECAR_FINAL_CANDIDATE_NOT_ACTIVE_OR_ACCEPTED',
            'parent_manifest_sha256': EXPECTED['manifest.json'],
            'generated_at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'files': []}
for path in sorted([*BASE.iterdir(), *(BASE / 'worker-candidate').iterdir()]):
    if path.is_file() and path.name != 'manifest-final.json':
        data = path.read_bytes()
        manifest['files'].append({'path': str(path.relative_to(BASE)), 'bytes': len(data), 'sha256': sha(data)})
write_once('manifest-final.json', manifest)
print(json.dumps({'tests': result.testsRun, 'manifest_final_sha256': sha((BASE/'manifest-final.json').read_bytes()),
                  'canary_receipt_sha256': sha(raw), 'worker_latest': remote['tasks'][:1],
                  'worker_result_references': remote['results'], 'worker_evidence_references': remote['evidence']}, indent=2))
