"""Offline review of fixed supplied evidence. No candidate import or execution."""
import hashlib
import json
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAND = HERE.parents[2] / 'worker163-candidate'
sha = lambda b: hashlib.sha256(b).hexdigest()
read = lambda name: (CAND / name).read_bytes()

def save(name, raw):
    path = HERE / name
    if path.exists():
        assert path.read_bytes() == raw, ('EXISTING_OUTPUT_DRIFT', name)
    else:
        with path.open('xb') as f:
            f.write(raw)

def save_json(name, value):
    save(name, (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode())

capraw = read('NATIVE010-6724-6736.json')
assert sha(capraw) == '82fc512a2ad6291bea4c9a3c3278a16cc594213519252969641eeefab12d88c3'
d = json.loads(capraw)
b = d['bindings']
task = d['task_id']
qraw = (HERE.parent / 'maintenance-ingestion-163.json').read_bytes()
q = json.loads(qraw)
assert sha(qraw) == b['review_sha256'] == '60472cd77a4b4d27c36eb905ba4a7aee19782e6d5f048dad3d091a3c361eb7d4'
assert sha((HERE.parent / 'results.json').read_bytes()) == b['package_review_sha256'] == q['package_review_sha256']
assert b['pins'] == q['pins'] and b['sole_issuer_thread_id'] == q['sole_issuer_thread_id']
for field, key in [('package_sha256', 'worker_package_sha256'), ('manifest_sha256', 'worker_manifest_sha256'), ('source_sha256', 'worker_source_sha256')]:
    assert b[field] == q[key]
for field, name in [('runner_sha256', 'run_maintenance010.py'), ('common_sha256', 'maintenance010_common.py'), ('collector_sha256', 'collect_maintenance010_r2.py'), ('pool_sha256', 'pool010.py')]:
    assert b[field] == q['caller_sha256'][name]
    location = q.get('caller_location_override', {}).get(name, name)
    assert sha(read(location)) == b[field]
assert q['approved_input_sha256'] == {task + '.json': b['input_sha256']}
assert sha(read(task + '.json')) == b['input_sha256']
provenance, phases = {}, {}
for mode in ('dryrun', 'ingest'):
    for suffix in ('intent.json', 'result.json', 'stdout', 'stderr'):
        name = f'{mode}-010.{suffix}'
        provenance[name] = sha(read(name))
    intent = json.loads(read(f'{mode}-010.intent.json'))
    result = json.loads(read(f'{mode}-010.result.json'))
    stdout, stderr = read(f'{mode}-010.stdout'), read(f'{mode}-010.stderr')
    wire = json.loads(stdout)
    assert intent['bindings'] == result['bindings'] == b
    assert intent['task_id'] == result['task_id'] == task
    assert result['intent_sha256'] == provenance[f'{mode}-010.intent.json']
    assert result['stdout_sha256'] == sha(stdout) and result['stderr_sha256'] == sha(stderr)
    assert result['manifest'] == wire['manifest'] and result['qualified'] is True
    assert result['state'] == 'RETURNED_CONFIRMED' and result['returncode'] == 0
    assert wire['manifest']['errors'] == [] and wire['manifest']['skipped'] == []
    if mode == 'dryrun':
        assert wire['manifest']['canonical_transaction'] is None
        assert wire['manifest']['post_write_confirmations'] == []
        assert wire['manifest']['dry_run'] is True and wire['evidence_path'] is None
        assert [item['task_id'] for item in wire['manifest']['ingested']] == [task]
    else:
        assert result['canonical_commit'] == wire['manifest']['canonical_transaction']['commit_seq'] == 6724
    phases[mode] = {'intent_sha256': result['intent_sha256'], 'state': result['state'], 'generation': intent['worker']['generation'], 'canonical_commit': result['canonical_commit']}
assert d['intent_sha256'] == phases['ingest']['intent_sha256']
generation = phases['ingest']['generation']
assert generation == phases['dryrun']['generation'] == 'bea6c70bf0624d63baadb3d0e799a812'
assert d['requested_read_floor'] == 6724 and d['maximum_commit'] == 6736
assert d['actual_ingest_commit']['commit_seq'] == 6724
rows = d['rows']
assert len(rows) == 9
for row in rows:
    payload = json.loads(row['payload_json'])
    assert payload == row['payload'] and payload['task_id'] == task
    assert sha(row['payload_json'].encode()) == row['projection_sha256']
    assert row['commit_seq'] == payload['_v8_commit_seq']
select = lambda status: [r for r in rows if r['payload'].get('status') == status]
pending, claimed, running, terminal = select('pending'), select('claimed'), select('running'), select('completed')
results = [r for r in rows if r['payload'].get('event') == 'task_result']
assert len(pending) == len(claimed) == len(results) == 1
assert pending[0]['commit_seq'] == 6724 and claimed[0]['commit_seq'] == 6729
assert [r['commit_seq'] for r in running] == [6729, 6733]
assert 'lease_renewed_at' in running[1]['payload']
assert [r['commit_seq'] for r in terminal] == [6734, 6736]
assert results[0]['commit_seq'] == 6734
claim = claimed[0]['payload']['claim_id']
assert claim == 'a3bbc2b961164bba84286512031084fa'
assert {r['payload']['claim_id'] for r in rows if 'claim_id' in r['payload']} == {claim}
assert all(r['payload']['worker_generation'] == generation for r in claimed + running + terminal)
rp = results[0]['payload']
assert rp['status'] == 'success'
assert all(r['payload']['result_id'] == rp['result_id'] and r['payload']['result_fence_status'] == 'lease_fence_match' for r in terminal)
att = rp['producer_attestation']
ident = att['runtime_identity']
assert att['runtime_identity_match'] and att['attestation_status'] == 'VERIFIED' and att['conflicts'] == []
assert att['lineage']['claim_id'] == claim and ident['runtime_instance_id'] == generation
assert ident['worker_version'] == '1.1.23.163'
assert ident['package_hash'] == b['package_sha256'] and ident['runtime_source_hash'] == b['source_sha256']
reports = d['small_evidence_reports']
assert len(reports) == 2
expected = [('2145e8f75722e6fdde78f9269a5c140c6798a1d7068b7a331e8a664e03bebbdb', 32429, 6730), ('7539755a2282341dc554300421e63de7241c5b28c55962a261740c310ebaa548', 1554, 6735)]
report_receipts = []
for e, (digest, size, commit) in zip(reports, expected):
    raw = e['raw_utf8'].encode()
    assert sha(raw) == e['declared_sha256'] == digest and len(raw) == e['bytes'] == size
    assert json.loads(raw) == e['payload'] and e['index_commit'] == commit and e['readback'] == 'MATCHED'
    index = next(r['payload'] for r in rows if r['commit_seq'] == commit)
    assert index['stored_as'] == e['stored_as'] and index['content_sha256'] == digest and index['size_bytes'] == size
    report_receipts.append({'stored_as': e['stored_as'], 'sha256': digest, 'bytes': size, 'index_commit': commit})
report, release = [e['payload'] for e in reports]
assert all(rp['details'][k] == v for k, v in report.items())
assert report['generation_sha256'] == sha(generation.encode()) and report['claim_id_sha256'] == sha(claim.encode())
assert report['runtime_instance_id'] == generation and report['source_sha256'] == b['source_sha256']
assert report['worker_token_sid'] == 'S-1-5-18'
manifestraw = read('local-worker-client_windows_v1.1.23.163_manifest.json')
assert sha(manifestraw) == b['manifest_sha256']
manifest = json.loads(manifestraw)
assert report['package_manifest_identity'] == ident['manifest_identity_hash'] == sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())
assert report['status_ok'] is True and report['phase'] == 'PREFLIGHT_OBSERVED_NOT_CHANNEL_OR_CHANGE_QUALIFICATION'
assert report['failure_stage'] is None and report['scope_complete'] is False
cust = report['system_executable_custody']
cat = cust['signature_diagnostic']['catalog']
acl = cust['acl_observation']
assert cust['signature'] == 'CACHED_AUTHENTICODE_VALID' and cust['validation_basis'] == 'CACHED_MICROSOFT_CATALOG_MEMBER'
assert cust['signature_diagnostic']['verify']['hex_u32'] == '0x800B0100'
assert cust['handles_closed'] is True and cust['cleanup_errors'] == [] and cust['acl_failure'] is None and cust['acl_diagnostic_errors'] == []
assert cat['member_hash'] == cat['member_hash_after'] and cat['member_tag'] == cat['member_hash'].upper()
assert cat['candidate_limit'] == 1 and cat['installed_store_enumeration_only'] is True
assert sum(call['stage'] == 'enumerate' for call in cat['api_calls']) == 1
assert all(cat['catalog_path_observation']['predicates'].values())
for key in ('catalog_file_trust', 'catalog_member_trust'):
    trust = cat[key]
    assert trust['verify']['long_signed'] == trust['close']['long_signed'] == 0
    assert trust['publisher_allowed'] is True and trust['signer_error_u32'] == 0
    assert trust['policy']['network_revocation'] is False
assert cat['admin_released'] and cat['catalog_context_released'] and cat['native_checks_returned_zero']
assert cat['cleanup_errors'] == [] and cat['api_exception'] is None
assert acl['object_path'] == cat['catalog_path'] and acl['identity'] == cat['catalog_identity']
assert acl['state'] == 'ACCEPTED' and acl['stage'] == 'HELD_RECHECK' and acl['owner_trusted']
assert acl['object_role'] == 'CATALOG_FILE' and acl['cryptsvc_writer_bound'] is False
assert cust['acl_observation_count'] == 130 and 'acl_observations' not in cust
query = report['query_run']
assert query['pid'] == 13244 and query['returncode'] == 0 and query['cleanup_errors'] == [] and query['first_cause'] is None
job = query['whole_job']
assert job['status'] == 'CONFIRMED' and job['tree_exit_confirmed'] and job['root_exit_confirmed']
assert job['containment_established'] and job['active_processes'] == 0 and job['close_succeeded']
assert job['termination_succeeded'] and not job['cleanup_timed_out'] and job['cleanup_timeout_seconds'] == 2
assert all(job[k] is None for k in ('query_error', 'termination_error', 'close_error'))
assert query['validation']['sha256'] == cust['sha256'] and query['validation']['held_file_identity'] == cust['held_file_identity']
assert query['validation']['query_process_started'] and query['validation']['content_validation_complete']
assert query['validation']['handles_closed'] is None and query['validation']['acl_observation_count'] == 82
assert release['current_task_terminal_released'] and release['completion_truth']['release_current_task']
assert release['completion_truth']['result_status'] == 'success' and release['current_task'] == task
tp = terminal[-1]['payload']
assert tp['current_task_release_id'] == release['release_id'] and tp['recovery_evidence'] == reports[1]['stored_as']
assert tp['current_task_release_status'] == 'current_task_released_result_evidence_truth'
obs = d['worker_observation']
assert obs['runtime_instance_id'] == generation and obs['package_hash'] == b['package_sha256'] and obs['runtime_source_hash'] == b['source_sha256']
assert obs['runtime_pid'] == 9972 and obs['current_task'] == task and obs['current_claim_id'] == claim
assert datetime.fromisoformat(obs['last_seen']) < datetime.fromisoformat(rp['timestamp']) < datetime.fromisoformat(tp['released_at'])
for key in ('private_key_content_read', 'tailscale_state_or_authkey_files_read', 'tailscale_login_invoked', 'windows_tailscale_login_qualified', 'private_channel_qualified', 'install_invoked', 'service_firewall_or_driver_change', 'result_accepted', 'engine_started', 'economic_rerun', 'state_mutations_requested'):
    assert report[key] is False
assert report['no_model_call'] and report['read_only']
assert report['interactive_sessions']['local_login_verified'] is True
assert report['snapshot']['listeners']['state'] == 'QUERY_UNAVAILABLE'
source = read('runtime/worker/qf_system_executable_custody.py')
assert sha(source) == '9118bdb7a24e7554455433cf16d506bd4dab4dc76fe00787bc9596c2f07f5d01'
out = {
    'schema': 'actual010_independent_receipt_v1',
    'verdict': 'LIMITED_GO_ACTUAL010_NATIVE_CUSTODY_AND_READONLY_PREFLIGHT_OBSERVED',
    'reviewer_thread_id': '01a11dce-bbc0-7511-be32-efffc4bef0aa',
    'capture': {'path': str(CAND / 'NATIVE010-6724-6736.json'), 'sha256': sha(capraw), 'bytes': len(capraw), 'observed_utc': d['observed_utc'], 'bounded_commits': [6724, 6736]},
    'bindings': b, 'phase_receipts': phases, 'receipt_source_hashes': provenance, 'reports': report_receipts,
    'single_execution': {'ingest_commit': 6724, 'claim_commit': 6729, 'claim_id': claim, 'lease_renewal_commit': 6733, 'result_commit': 6734, 'result_id': rp['result_id'], 'result_status': 'success', 'fence': 'lease_fence_match', 'release_evidence_commit': 6735, 'release_task_commit': 6736, 'scope': 'One claim and one result in fixed captured010 rows; not a global history assertion'},
    'identity': {'generation': generation, 'worker_version': '1.1.23.163', 'worker_pid_observed': 9972, 'worker_token_sid': 'S-1-5-18', 'runtime_attestation': ident},
    'native': {'custody_source_sha256': sha(source), 'fixed_executable': cust['fixed_path'], 'executable_sha256': cust['sha256'], 'held_identity': cust['held_file_identity'], 'validation_basis': cust['validation_basis'], 'embedded_signature': 'TRUST_E_NOSIGNATURE; successful catalog fallback, not embedded-signature success', 'catalog_path': cat['catalog_path'], 'catalog_identity': cat['catalog_identity'], 'catalog_raw_sha256': cat['catalog_raw_sha256'], 'member_hash': cat['member_hash'], 'member_hash_after': cat['member_hash_after'], 'file_and_member_trust_verify_close_zero': True, 'last_acl_record': acl, 'acl_observation_count': 130, 'chain_evidence_limit': 'Only last catalog-file ACL record retained. CatRoot/GUID acceptance and necessary native name binding inferred from fixed R8 control flow; not three raw observations or130 unique objects. Last file cryptsvc_writer_bound=false does not authorize CryptSvc owner.', 'recheck_scope': 'Final HELD_RECHECK native record plus fixed-source success flow enforcing held identity/ACL/content checks; not independent fresh OS inspection', 'revocation': cust['revocation_freshness'], 'handles_closed': True, 'catalog_context_and_admin_released': True, 'cleanup_errors': []},
    'owned_query': {'pid': query['pid'], 'returncode': query['returncode'], 'script_sha256': query['script_sha256'], 'started_at_utc': query['started_at_utc'], 'finished_at_utc': query['finished_at_utc'], 'whole_job': job, 'validation_snapshot_note': 'Pre-query count82/handles_closed=null; final custody count130/handles_closed=true. Different capture phases, not a final cleanup failure.'},
    'phase': report['phase'], 'status_ok': True, 'scope_complete': False,
    'windows_observations': {'snapshot': report['snapshot'], 'interactive_sessions': report['interactive_sessions'], 'profile_directory': report['profile_directory'], 'ssh_key_metadata': report['ssh_key_metadata']},
    'terminal_release': {'raw_report_sha256': reports[1]['declared_sha256'], 'release_id': release['release_id'], 'released_at': tp['released_at'], 'basis': 'Canonical result/evidence truth; not Windows process inspection', 'fresh_idle_heartbeat_proved': False, 'captured_worker_observation': obs, 'observation_limit': 'last_seen predates result/release and current task/claim remain populated; no assertion of fresh idle worker or worker PID exit. Owned query Job exit is separately evidenced.'},
    'unqualified': ['Private channel and Tailscale/SSH remote login', 'Complete listener inventory: QUERY_UNAVAILABLE is not proof port22 absent', 'Full preflight scope_complete', 'Online revocation freshness', 'New install/service/firewall/driver change authority', 'Hermes/Registry or research/trading authority', 'Financial governance, payment or economic qualification'],
    'cost': {'review_network_calls': 0, 'review_dispatches': 0, 'review_native_executions': 0, 'economic_results': 0, 'basis': 'Report no_model_call=true, engine_started=false, economic_rerun=false and original zero-fee maintenance scope; not an independent billing-ledger audit or expansion of1.60 HELD'},
    'no_redispatch_authorized': True, 'old_failures_preserved': True,
}
save('native-report.raw.json', reports[0]['raw_utf8'].encode())
save('terminal-release.raw.json', reports[1]['raw_utf8'].encode())
save_json('RESULTS.json', out)
print(json.dumps({'verdict': out['verdict'], 'results_sha256': sha((HERE / 'RESULTS.json').read_bytes()), 'reports_verified': 2, 'bounded_rows_verified': len(rows), 'network_calls': 0}))
