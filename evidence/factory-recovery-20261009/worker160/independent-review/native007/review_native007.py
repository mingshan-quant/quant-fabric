"""Verify immutable007 terminal evidence; no network, collector, worker or source edits."""
import ast
from datetime import datetime
import hashlib
import json
from pathlib import Path

H = Path(__file__).resolve().parent
REVIEW = H.parent
RUN = REVIEW.parent
CANDIDATE = RUN / 'worker160-candidate'
SHA = lambda b: hashlib.sha256(b).hexdigest()
CAPTURE_SHA = '16e8b78ef5c9fe326718202525e81cfacb2045a9f46ae6bdeeb7ab66544315c0'
TASK = 'qf-ft-upgrade-capacity-20261007-windows-private-preflight-007'
CLAIM = '014e1353a8f542a5927fe197d11fda13'
GEN = 'b18e66113bb14a09adcadf66b4b993f8'


def save(name, raw):
    p = H / name
    if p.exists():
        assert p.read_bytes() == raw, name
    else:
        with p.open('xb') as stream: stream.write(raw)
    return {'path': name, 'bytes': len(raw), 'sha256': SHA(raw)}


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()


raw = (CANDIDATE / 'NATIVE007-6644-6656.json').read_bytes()
assert SHA(raw) == CAPTURE_SHA and len(raw) == 88998
d = json.loads(raw)
assert d['task_id'] == TASK and d['contract'] == 'qf-windows-private-preflight-20261009-v7'
assert d['requested_read_floor'] == d['actual_ingest_commit']['commit_seq'] == 6644
assert d['maximum_commit'] == 6656 and len(d['rows']) == 8 and len(d['small_evidence_reports']) == 2
assert d['actual_ingest_commit']['commit_sha256'] == '584294f8a9cb10c9bc7a1794ffc4cb8b6e6814e79299ba4d5f558b0f62f21b44'
assert d['intent_sha256'] == '2ca22671caa2cda5cc7ca6a025b83723cfc9dcd40a3c07f80ac6fe5b7e92a1a1'
package_review_raw = (REVIEW / 'results.json').read_bytes()
intake_review_raw = (REVIEW / 'maintenance-ingestion-160.json').read_bytes()
assert SHA(package_review_raw) == d['bindings']['package_review_sha256']
assert SHA(intake_review_raw) == d['bindings']['review_sha256']
qualified = json.loads(package_review_raw)
for key, rk in [('package_sha256', 'package_sha256'), ('manifest_sha256', 'manifest_sha256'), ('source_sha256', 'source_hash')]:
    assert d['bindings'][key] == qualified[rk]
assert d['bindings']['pins'] == json.loads(intake_review_raw)['pins']
for name, key in [('run_maintenance007.py', 'runner_sha256'), ('maintenance007_common.py', 'common_sha256')]:
    assert SHA((CANDIDATE / name).read_bytes()) == d['bindings'][key]
assert d['bindings']['input_sha256'] == SHA((CANDIDATE / (TASK+'.json')).read_bytes())

seen = set()
for row in d['rows']:
    assert json.loads(row['payload_json']) == row['payload']
    assert SHA(row['payload_json'].encode()) == row['projection_sha256']
    assert row['payload']['task_id'] == TASK
    assert row['payload']['_v8_commit_seq'] == row['commit_seq']
    assert row['payload']['_v8_projection_ordinal'] == row['ordinal']
    assert row['declared_payload_sha256'] == row['payload_sha256'] == row['payload']['_v8_payload_sha256']
    assert (row['commit_seq'], row['ordinal']) not in seen
    seen.add((row['commit_seq'], row['ordinal']))
tasks = [r for r in d['rows'] if r['ledger_path'].endswith('/tasks.jsonl')]
assert [(r['commit_seq'], r['payload']['status']) for r in tasks] == [(6644, 'pending'), (6652, 'claimed'), (6652, 'running'), (6654, 'failed'), (6656, 'failed')]
assert {r['payload']['claim_id'] for r in tasks if r['payload'].get('claim_id')} == {CLAIM}
assert {r['payload']['worker_generation'] for r in tasks if r['payload'].get('worker_generation')} == {GEN}
assert all(r['payload']['lease_fencing_required'] is True for r in tasks[1:])
assert len({r['payload']['lease_token_sha256'] for r in tasks[1:]}) == 1
results = [r for r in d['rows'] if r['ledger_path'].endswith('/results.jsonl')]
assert len(results) == 1 and results[0]['commit_seq'] == 6654
result = results[0]['payload']
assert result['status'] == 'failed'
failed, released = tasks[-2]['payload'], tasks[-1]['payload']
assert failed['result_id'] == released['result_id'] == result['result_id']
assert failed['result_details_hash'] == released['result_details_hash'] == result['details_hash']
assert failed['result_fence_status'] == released['result_fence_status'] == 'lease_fence_match'
assert failed['producer_attestation_hash'] == released['producer_attestation_hash'] == result['producer_attestation']['attestation_hash']

entries = [r for r in d['rows'] if r['ledger_path'].endswith('/evidence_index.jsonl')]
reports = {}
assets = [save('NATIVE007-6644-6656.json', raw)]
for item in d['small_evidence_reports']:
    content = item['raw_utf8'].encode()
    assert item['readback'] == 'MATCHED' and SHA(content) == item['declared_sha256'] and len(content) == item['bytes']
    assert json.loads(content) == item['payload'] and item['payload']['task_id'] == TASK
    matches = [r for r in entries if r['payload']['stored_as'] == item['stored_as']]
    assert len(matches) == 1
    entry = matches[0]
    assert entry['commit_seq'] == item['index_commit']
    assert entry['payload']['content_sha256'] == SHA(content) and entry['payload']['size_bytes'] == len(content)
    reports[item['index_commit']] = item
    assets.append(save('native-report.raw.json' if item['index_commit'] == 6653 else 'terminal-release.raw.json', content))
native = reports[6653]['payload']
release = reports[6655]['payload']
assert reports[6653]['declared_sha256'] == '6a83d9de04f69e4dceab03b2332642b0e698a35a5ab64b477c0af31444ba0fb7'
assert reports[6655]['declared_sha256'] == '96cd23f5f7fe36076c86689d952cf3b82a50d0faf7ad5f265e2f3e9729f08447'
assert result['details']['evidence_upload']['content_sha256'] == reports[6653]['declared_sha256']
for k, value in native.items(): assert result['details'][k] == value, k
manifest_raw = (CANDIDATE / 'local-worker-client_windows_v1.1.23.160_manifest.json').read_bytes()
assert SHA(manifest_raw) == d['bindings']['manifest_sha256']
manifest_identity = SHA(json.dumps(json.loads(manifest_raw), ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())
for envelope in (result, entries[0]['payload']):
    att = envelope['producer_attestation']
    assert att['attestation_status'] == 'VERIFIED' and att['runtime_identity_match'] is True
    assert att['lineage']['claim_id'] == CLAIM and att['lineage']['task_id'] == TASK
    runtime = att['runtime_identity']
    assert runtime['worker_version'] == '1.1.23.160'
    assert runtime['runtime_instance_id'] == runtime['worker_generation'] == GEN
    assert runtime['package_hash'] == d['bindings']['package_sha256']
    assert runtime['runtime_source_hash'] == d['bindings']['source_sha256']
    assert runtime['manifest_identity_hash'] == manifest_identity == native['package_manifest_identity']
assert native['claim_id_sha256'] == SHA(CLAIM.encode())
assert native['generation_sha256'] == SHA(GEN.encode())
assert native['runtime_instance_id'] == GEN and native['worker_token_sid'] == 'S-1-5-18'

assert release['current_task_terminal_released'] is True and release['stale_current_task_recovered'] is False
assert release['completion_truth']['truth_source'] == 'result'
assert release['completion_truth']['release_status'] == release['completion_truth']['result_status'] == 'failed'
assert release['completion_truth']['has_result'] and release['completion_truth']['has_evidence']
assert released['current_task_release_id'] == release['release_id'] == '4eb9e3b2fa31'
assert released['recovery_evidence'] == reports[6655]['stored_as']
assert released['previous_status'] == released['status'] == released['result_status'] == 'failed'
assert released['current_task_cleanup_owner'] == 'results_first_recovery_guard'
assert released['current_task_release_status'] == 'current_task_released_result_evidence_truth'
assert release['age_seconds'] < release['threshold_seconds'] and 'skip worker_state_reset' in release['reason']
assert d['worker_observation']['current_task'] == TASK and d['worker_observation']['current_claim_id'] == CLAIM

assert native['status_ok'] is False and native['phase'] == 'PREFLIGHT_HELD'
assert native['first_cause'] == native['query_run']['first_cause'] == 'system_executable_untrusted_write_acl'
assert native['failure_stage'] == 'FIXED_EXECUTABLE_NATIVE_CUSTODY'
assert native['query_run']['pid'] is None and native['query_run']['validation']['query_process_started'] is False
assert native['engine_started'] is False and native['no_model_call'] is True and native['install_invoked'] is False
custody = native['system_executable_custody']
sig = custody['signature_diagnostic']; cat = sig['catalog']; ob = cat['catalog_path_observation']
assert sig['verify']['hex_u32'] == '0x800B0100' and sig['close']['hex_u32'] == '0x00000000'
assert sig['catalog_evaluated'] is True and sig['validation_basis'] is None
assert all(r['nonzero'] for r in cat['api_calls']) and cat['api_exception'] is None
assert ob['schema'] == 'qf_catalog_info_path_observation_v2'
assert all(ob['predicates'].values()) and ob['first_failed_predicate'] is None and ob['raw_path_truncated'] is False
assert cat['catalog_path'] == ob['raw_path'] and len(ob['raw_path']) == 152
assert SHA(ob['raw_path'].encode('utf-16le')) == ob['representation_sha256_utf16le']
for key in ('catalog_identity', 'catalog_acl_sha256', 'catalog_raw_sha256', 'catalog_raw_size_bytes', 'catalog_file_trust', 'catalog_member_trust', 'member_hash_after'):
    assert cat[key] is None, key
assert cat['native_checks_returned_zero'] is False
assert custody['handles_closed'] and cat['admin_released'] and cat['catalog_context_released']
assert not custody['cleanup_errors'] and not cat['cleanup_errors']
old_raw = (RUN / 'worker159-independent-review/NATIVE006/NATIVE006-6622-6626.json').read_bytes()
assert SHA(old_raw) == '8b59222f558b0ece08e8e15bd6613d7eba040ae062e2cd4e2698ead3de4f472f'
old_native = json.loads(json.loads(old_raw)['small_evidence_reports'][0]['raw_utf8'])
old_cat = old_native['system_executable_custody']['signature_diagnostic']['catalog']
assert old_cat['catalog_path_observation']['raw_path'] == ob['raw_path']
assert old_cat['member_hash'] == cat['member_hash']
assert old_cat['catalog_path_observation']['first_failed_predicate'] == 'filename_matches_original_cat_rule'
source = (CANDIDATE / 'runtime/worker/qf_system_executable_custody.py').read_bytes()
assert SHA(source) == 'fe403e147143970af2abc9423f880278361ad445606f155937f0a9e1032d11dd'
tree = ast.parse(source)
source_map = {n.name: {'start_line': n.lineno, 'end_line': n.end_lineno} for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in {'validate_acl', 'acl', '_hold_catalog', '_check_held', '_catalog_signature'}}
elapsed = (datetime.fromisoformat(result['timestamp'])-datetime.fromisoformat(tasks[1]['payload']['claimed_at'])).total_seconds()
out = {
    'verdict': 'ACTUAL007_TILDE_FIX_EFFECTIVE_ACL_HELD_NO_NATIVE_QUALIFICATION',
    'capture_sha256': CAPTURE_SHA, 'capture_bytes': len(raw),
    'window': [6644, 6656], 'claim_count_in_window': 1, 'claim_id': CLAIM, 'generation': GEN,
    'ingest_commit': 6644, 'claim_commit': 6652, 'native_evidence_commit': 6653,
    'result_commit': 6654, 'release_evidence_commit': 6655, 'release_task_commit': 6656,
    'task_statuses': [r['payload']['status'] for r in tasks],
    'result_count': 1, 'outer_terminal': 'failed', 'lease_fence': 'lease_fence_match',
    'claim_to_result_seconds': elapsed, 'inner_phase': native['phase'],
    'first_cause': native['first_cause'], 'failure_stage': native['failure_stage'],
    'tilde_name_acceptance_native_observed': True, 'same_path_and_member_hash_as006': True,
    'bound_call_site_inference': '_catalog_signature -> _hold_catalog did not return; validate_acl rejected an interpreted allow/write ACE for a nontrusted SID',
    'exact_failing_object_sid_mask_ace_index': 'UNKNOWN_NOT_CAPTURED',
    'possible_call_sites': ['new catalog ancestor/file Native.acl', '_hold_catalog final _check_held revalidation including prior executable ancestors/file'],
    'catalog_file_and_member_trust': 'NOT_REACHED', 'query_process_started': False,
    'cleanup_reported': {'handles_closed': True, 'catalog_context_released': True, 'admin_released': True, 'cleanup_errors': []},
    'terminal_release': {'canonical_record_verified': True, 'id': release['release_id'], 'reason_basis': 'existing failed result and evidence, not timeout', 'task_still_failed': True, 'worker_reset_not_requested_by_record': True, 'latest_sample_still_contains007': True, 'windows_local_task_clear_or_process_exit': 'NOT_PROVEN_BY_THIS_CAPTURE'},
    'source_sha256': SHA(source), 'source_map': source_map,
    'collector_called_by_reviewer': False, 'redispatches': 0, 'provider_calls': 0,
    'production_writes': 0, 'trust_gate_changes': 0, 'financial_or_Hermes_signature': False,
    'original006_unchanged': True, 'claims_scope_limit': 'Only captured6644-6656; not an all-history uniqueness claim',
    'declared_payload_digest_reconstruction': 'NOT_ATTEMPTED; projection bytes independently hash-verified',
    'next_cloud': 'Bounded pre-refusal ACL object/phase/owner/ACE diagnostic without changing acceptance; exact runtime/fixture parity, then independent review. No guessed SID allowlist or007 replay.',
    'original_assets': assets,
}
save('RESULTS.json', encoded(out))
save('SOURCE_MAP.json', encoded({'source_path': str(CANDIDATE/'runtime/worker/qf_system_executable_custody.py'), 'sha256': SHA(source), 'functions': source_map}))
assert SHA((CANDIDATE/'NATIVE007-6644-6656.json').read_bytes()) == CAPTURE_SHA
print(json.dumps({'verdict': out['verdict'], 'claims': 1, 'result': 6654, 'release': 6656, 'first_cause': out['first_cause'], 'exact_acl_object': 'UNKNOWN', 'results_sha256': SHA((H/'RESULTS.json').read_bytes()), 'raw_assets': assets}))
