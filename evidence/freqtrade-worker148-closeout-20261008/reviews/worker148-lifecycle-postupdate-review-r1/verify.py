"""005 original-only fact review, reused unchanged lifecycle source; no task."""
from datetime import datetime
import ast
import hashlib
import json
from pathlib import Path
import zipfile

OUT = Path(__file__).resolve().parent
FT = OUT.parent
pins, checks = {}, []


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(name):
    raw = (FT / name).read_bytes()
    pins[name] = {'sha256': sha(raw), 'bytes': len(raw)}
    return json.loads(raw)


def check(name, value):
    checks.append({'name': name, 'pass': bool(value)})


dt = datetime.fromisoformat
collection_name = 'maintenance-result-qf-ft-upgrade-capacity-20261007-lifecycle-diagnostic-005-20261008T042539Z.json'
original_name = 'qf-ft-upgrade-capacity-20261007-lifecycle-diagnostic-005-53321c2fb95c2e2a74a006be01538b7d7fbe3ae721b272e33c206b9f2458b82b.json'
collection, body = read(collection_name), read(original_name)
a = read('qf-ft-upgrade-capacity-20261007-lifecycle-diagnostic-003-774da1106ced2563582915e4c5ac51dc7b8d6aa6502da8b3240e5f7fc9b97d98.json')
b = read('qf-ft-upgrade-capacity-20261007-lifecycle-compact-004-5c9fa53fbcf8645f1d8b30607c073d2b32ab207a7381a191d5f8cf6418c44758.json')
request = read('worker148-lifecycle-diagnostic-005-request.json')
check('collection_full_SHA', pins[collection_name]['sha256'] == '504d2bd4d3763d100374e0616384672ddf386b912f8773833c3577b336af57e5')
check('original_full_SHA_and2871B', pins[original_name] == {
    'sha256': '53321c2fb95c2e2a74a006be01538b7d7fbe3ae721b272e33c206b9f2458b82b', 'bytes': 2871})
check('005_original_matches_collection_member', len(collection['originals']) == 1
      and collection['originals'][0]['sha256'] == pins[original_name]['sha256']
      and collection['originals'][0]['bytes'] == pins[original_name]['bytes']
      and all(body[key] == value for key, value in collection['originals'][0]['safe_evidence'].items()))
task = 'qf-ft-upgrade-capacity-20261007-lifecycle-diagnostic-005'
check('task_node_fixed_contract_match', body['task_id'] == collection['task_id'] == task
      and body['node_id'] == 'local-01' and body['contract'] == 'freqtrade-upgrade-worker-lifecycle-20261008-v1')
check('fixed005_request_is_inspect_only', request['task_id'] == task and request['target_node'] == 'local-01'
      and request['params'] == {'worker_lifecycle_maintenance': body['contract'], 'operation': 'inspect',
                               'live_forbidden': True, 'deploy_forbidden': True})
tasks = collection['lineage']['tasks.jsonl']
pending = next(row for row in tasks if row['status'] == 'pending')
claimed = next(row for row in tasks if row['status'] == 'claimed')
running = next(row for row in tasks if row['status'] == 'running')
done = next(row for row in tasks if row['status'] == 'completed')
uploaded = collection['lineage']['evidence_index.jsonl'][0]
result = collection['lineage']['results.jsonl'][0]
check('claim_and_generation_same_005_identity', body['maintenance_claim_verified'] is True
      and body['maintenance_claim_id'] == claimed['claim_id'] == running['claim_id'] == done['claim_id']
      == 'ef60b82ebd33404fa6849b33d39d26c4'
      and body['worker_generation'] == claimed['worker_generation'] == running['worker_generation']
      == done['worker_generation'] == '12fc51d3e06b45baa014dd1cc12f82e8')
check('observed_canonical_chain6305_6307_6308_6309',
      [pending['_v8_commit_seq'], claimed['_v8_commit_seq'], uploaded['_v8_commit_seq'], done['_v8_commit_seq']] ==
      [6305, 6307, 6308, 6309] and result['_v8_commit_seq'] == done['_v8_commit_seq']
      and result['_v8_commit_sha256'] == done['_v8_commit_sha256'] and result['result_id'] == done['result_id'])
check('success_verified_fence_in_preserved_collection', done['result_status'] == result['status'] == 'success'
      and done['result_fence_status'] == 'lease_fence_match'
      and done['producer_attestation_status'] == uploaded['producer_attestation_status']
      == result['producer_attestation_status'] == 'VERIFIED')
check('real_predecessor_measurement_upload_result_time_order', dt(pending['timestamp']) < dt(claimed['timestamp'])
      <= dt(body['created_at']) < dt(uploaded['timestamp']) < dt(done['timestamp']) < dt(collection['observed_utc']))
check('005_inspect_no_pointer_write_no_research_or_old_result_acceptance', body['operation'] == 'inspect'
      and body['status_ok'] is True and body['phase'] == 'MAINTENANCE_COMPLETED_NOT_ACCEPTANCE'
      and body['pointer_modified'] is False and body['failure_stage'] is None
      and body['research_run'] is False and body['result_accepted'] is False)
check('current_pointer_readback_same_bytes_and1065_bound', body['before_sha256'] == body['after_sha256'] ==
      '16c6bc6445ddf00cfdbfea589c39184fe7845ff56238f100ddddbb63869dd6f9'
      and body['before_bytes'] == body['after_bytes'] == 1065)
check('new_history_reference_declared1065_depth0', body['historical_reference'] == {
      'sha256': 'ab5bfa1552b085eea648fcf5114ee95f35bc0d9b050afe575a84b45a2361c887',
      'size_bytes': 1065, 'legacy_depth': 0})
check('144_to148_endpoint_current_size_remains1065_depth0',
      a['before_bytes'] == a['after_bytes'] == b['before_bytes'] == b['after_bytes'] == body['before_bytes'] == 1065
      and a['historical_reference']['legacy_depth'] == b['historical_reference']['legacy_depth']
      == body['historical_reference']['legacy_depth'] == 0)
check('pointer_and_history_hashes_change_expected_across_updates_not_falsely_equal',
      body['before_sha256'] != a['before_sha256']
      and body['historical_reference']['sha256'] != a['historical_reference']['sha256'])
check('held_full_public_record_exactly_equal_144_003_004_and148_005',
      body['holds'] == a['holds'] == b['holds'] and len(body['holds']) == 1)
hold = body['holds'][0]
check('old19533B_raw_a44_markerdbf4_still_held', hold['size_bytes'] == 19533
      and hold['original_sha256'] == 'a44d0fea92090381463cfb1f6ba7ae346446224ef7fb8e30638b1cedb0a8b7fb'
      and hold['marker_sha256'] == 'dbf4c65f5a1020eda7d4bd75b4cc91fbd006b28051f3c0b7fb93aae06ea031f9'
      and hold['status'] == 'HELD_NOT_ACCEPTED' and hold['credential_status'] == 'SET'
      and hold['reason'] == 'task_not_active:stale_current_task')
source_pins = {}
with zipfile.ZipFile(FT / 'local-worker-client_windows_v1.1.23.144.zip') as old, \
     zipfile.ZipFile(FT / 'local-worker-client_windows_v1.1.23.148.zip') as new:
    for name in ('qf_worker_lifecycle.py', 'qf_worker_lifecycle_maintenance.py'):
        x, y = old.read(name), new.read(name)
        source_pins[name] = {'144': sha(x), '148': sha(y), 'same_bytes': x == y}
        check(name + '_unchanged144_to148', x == y)
    client = new.read('local_worker_client.py')
    check('005_source_matches_actual148_client_bytes', sha(client) == body['source_hash'] ==
          '254d95d0ae0e7ee9f15b488125dd59043744394b642d5b1fb9be36889774433f')
    old_tree, new_tree = ast.parse(old.read('local_worker_client.py')), ast.parse(client)
    for name in ('_activate_staged_release_and_handoff', '_queue_pending_result', '_flush_result_outbox', 'submit_result'):
        pick = lambda tree: next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == name)
        check(name + '_original_lifecycle_AST_unchanged', ast.dump(pick(old_tree)) == ast.dump(pick(new_tree)))
result_doc = {'verdict': 'QUALIFIED_LIMITED005_POSTUPDATE_FACT_READBACK' if all(row['pass'] for row in checks)
              else 'BLOCKED005_FACT_READBACK', 'checks_passed': sum(row['pass'] for row in checks),
              'checks_total': len(checks), 'checks': checks, 'artifact_pins': pins, 'reused_source_pins': source_pins,
              '005_created_at_utc': body['created_at'], '005_generation': body['worker_generation'],
              '005_source_hash': body['source_hash'], 'current_pointer_bytes': body['after_bytes'],
              'history_reference': body['historical_reference'],
              'history_raw_file_read_or_recovery_replayed': False,
              'continuous_update_endpoints_not_every_intermediate_or_future_state': True,
              'fresh_remote_canonical_requery_or_current_live_custody_read': False,
              'ignored_boilerplate_fields': ['can_continue_without_human', 'five_dimension_score', 'next_action',
                                            'self_improvement', 'lesson_learned'],
              'research_unattended_loop_or_runtime_Root_Hermes_acceptance_inferred': False,
              'tasks_code_changes_production_paid_network_messages': False}
with (OUT / 'results.json').open('x') as stream:
    stream.write(json.dumps(result_doc, indent=2) + '\n')
print(json.dumps({'verdict': result_doc['verdict'], 'checks': [result_doc['checks_passed'], result_doc['checks_total']],
                  'failed_checks': [row['name'] for row in checks if not row['pass']],
                  'results_sha256': sha((OUT / 'results.json').read_bytes())}, indent=2))
raise SystemExit(0 if all(row['pass'] for row in checks) else 1)
