"""Preserve exact166 native evidence without modifying prior frozen deliveries."""
import hashlib
import json
from pathlib import Path

B = Path(__file__).resolve().parent
R = B.parents[1] / 'r72-research-continuation-20261002/main-docs'
O = R / 'evidence/worker166-diagnostic-native-20261010'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
rows = []

def put(name, source):
    assert source.is_file() and not source.is_symlink()
    raw = source.read_bytes()
    assert len(raw) < 200000
    path = O / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        assert path.read_bytes() == raw
    else:
        with path.open('xb') as stream:
            stream.write(raw)
    rows.append({'path': name, 'bytes': len(raw), 'sha256': sha(raw)})

C = B / 'worker166-d-once-bound'
assert sha((C / 'MANIFEST.json').read_bytes()) == '1dcbbd14837eeb50a875095bc7d75bf1e8c448546285562311e8787c34f223af'
assert sha((C / 'REVIEW.json').read_bytes()) == 'f8767fa0619b6c945afbaff84a0e5f61fdc53c26f6c4df42a1314550f847fee8'
for name in ('MANIFEST.json', 'REVIEW.json', 'BINDING.json', 'ACTIVATION_ORIGINAL.json',
             'GENERATION_BINDING.patch', 'DEPENDENCIES.json', 'd_once.py', 'collect.py',
             'INPUT.json', 'DIAGNOSTIC_TASK.NOT_ISSUED.json', 'original_profile_once.py',
             'HUB_STAGING.json'):
    put('bound-caller/' + name, C / name)
for name in ('REVIEW.json', 'RESULT.json', 'TEST_RESULTS.json', 'TEST_OUTPUT.txt',
             'test_binding_delta.py'):
    put('bound-review/' + name, B / 'worker166-d-once-bound-independent-review' / name)
for path in sorted((B / 'worker166-D-actual').iterdir()):
    put('native/' + path.name, path)
for name in ('D166_PRE_INTENT_BUSY.json', 'worker166-publication-staging.json',
             'stage_D166.py', 'read_D166_attempt.py', 'fetch_D166_native.py',
             'stage_worker166.py', 'collect_worker166.py', 'preserve_D166_actual.py'):
    put('integration/' + name, B / name)
raw = (B / 'worker166-D-actual/COLLECT_e47f2f192243be73afab828f1a6906ca190d0a3416a592fc3f6d237e1b44ae56.json').read_bytes()
assert sha(raw) == 'e47f2f192243be73afab828f1a6906ca190d0a3416a592fc3f6d237e1b44ae56'
value = json.loads(raw)
results = [r for r in value['rows'] if r['ledger_path'].endswith('/results.jsonl')]
assert len(results) == 1
result = results[0]['payload']
assert result['details']['failure_stage'] == 'D_TEMP'
assert result['details']['failure_reason'] == 'actual_D_temp_absent_no_C_fallback'
index = {'schema': 'worker166_native_result_index_v1', 'files': rows,
         'task_id': value['task_id'], 'status': result['status'],
         'result_id': result['result_id'], 'ingest_commit': 6875,
         'claim_commit': 6877, 'terminal_commit': 6878,
         'failure_stage': result['details']['failure_stage'],
         'failure_reason': result['details']['failure_reason'],
         'native_sample_attempted': False, 'old165_failure_preserved': True,
         'new_Provider_calls': 0, 'new_economic_results': 0,
         'D_business_day_growth': 'UNKNOWN', 'maintenance_directory_write_performed': False,
         'formal_FT_switch': False, 'automatic_research_successor': 'NOT_ESTABLISHED'}
encoded = (json.dumps(index, ensure_ascii=False, indent=2) + '\n').encode()
target = O / 'NATIVE_MANIFEST.json'
if target.exists():
    assert target.read_bytes() == encoded
else:
    with target.open('xb') as stream:
        stream.write(encoded)
print(json.dumps({'files': len(rows), 'bytes': sum(row['bytes'] for row in rows),
                  'native_manifest_sha256': sha(encoded)}))
