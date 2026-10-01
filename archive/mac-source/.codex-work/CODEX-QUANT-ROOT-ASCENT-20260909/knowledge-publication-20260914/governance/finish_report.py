"""Local-only deterministic checks and scoped audit delivery; never imports Hub APIs."""
import hashlib
import json
from pathlib import Path

B = Path(__file__).resolve().parent
M = B.parents[1]
R = '/opt/quant-fabric'
D = R + '/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def put(name, obj):
    raw = (json.dumps(obj, ensure_ascii=False, indent=2) + '\n').encode()
    p = B / name
    if p.exists():
        assert p.read_bytes() == raw, 'immutable local artifact changed'
    else:
        with p.open('xb') as f:
            f.write(raw)


def main():
    exact = load(B / 'exact-summaries.raw.json')
    discovery = load(B / 'discovery.raw.json')
    pending = load(B / 'pending-and-receiver.raw.json')
    old = load(M / 'private-download-20260914/governance-sidecar/registry-consumer-followup.raw.json')
    files = {r['path']: r for r in exact['files']}
    for row in files.values():
        raw = row['text'].encode()
        assert sha(raw) == row['sha256'] and len(raw) == row['bytes']
    source = old['registry_source']
    fresh = next(x for x in pending['source_interfaces'] if x['path'] == R + '/10_scripts/canonical_delivery_registry.py')
    assert sha(source['text'].encode()) == source['sha256'] == fresh['sha256']
    assert 'next_receiver' not in source['text']
    assert 'def discover_new(' in source['text']
    assert 'changed += consume_acceptances(known_ids)' in source['text']
    c1 = files[R + '/04_reports/correction_negative_result_reconciliation_20260914_C1.json']
    defect = files[R + '/04_reports/defect_package_knowledge_projection_state_bound_20260914_R1.json']
    index = files[D + '/knowledge/delivery-checkpoint.json']
    index_value = json.loads(index['text'])
    role_rows = []
    for role in ['source_record', 'coordination', 'google_upload']:
        row = next(x for x in index_value['entries'] if x['role'] == role)
        file_row = files[D + '/' + row['path']]
        assert row['sha256'] == file_row['sha256']
        role_rows.append(row)
    src = files[D + '/' + next(x['path'] for x in role_rows if x['role'] == 'source_record')]
    c1_ref = next(x for x in json.loads(src['text'])['originals'] if 'correction_negative_' in x['path'])
    assert c1_ref['sha256'] == c1['sha256']
    accepted = exact['accepted_registry_record']
    assert accepted['canonical_accepted'] is True
    assert accepted['canonical_decision'] == 'ACCEPTED_WITH_NOTES'
    assert files[accepted['manifest_path']]['sha256'] == accepted['manifest_sha256']
    assert files[accepted['acceptance_evidence_path']]['sha256'] == accepted['acceptance_evidence_sha256']
    task = 'root-ascent-paired-basis-sign-calibration-620b42b9e73a15f4-118-001'
    chain = [x for x in discovery['paired_metadata'] if x['task_id'] == task]
    assert any(x['status'] == 'claimed' for x in chain)
    assert any(x['status'] == 'success' and x['result_id'] for x in chain)
    assert any(x['evidence_id'] for x in chain)
    assert any(x['status'] == 'completed' for x in chain)
    scope = {'hub_writes': 0, 'registrations': 0, 'model_calls': 0,
             'economic_attempts': 0, 'approval_sessions': 0, 'secret_contents_read': False,
             'private_trade_or_full_result_bodies_read': False,
             'google_calls': 0, 'mac_mirror_writes': 0, 'acceptance_signed': False}
    registration = {
        'answer': 'Existing registration only is possible; named receiver is handoff metadata, not executable admission.',
        'source': fresh,
        'prior_freeze_path': str(M / 'private-download-20260914/freeze_delivery.py'),
        'prior_freeze_sha256': sha((M / 'private-download-20260914/freeze_delivery.py').read_bytes()),
        'calls_under_existing_LOCK': ['read_jsonl(LEDGER)', 'discover_new(known_ids, rows)',
                                     'project(read_jsonl(LEDGER), changed)', 'atomic_json(STATE, state)', 'atomic_json(REPORT, state)'],
        'cli_registration_only': None,
        'refresh_also_consumes_existing_acceptances': True,
        'register_new_model_call_required': False,
        'receiver': 'cloud-hub-01 / Hermes',
        'receiver_field_consumed_by_registry': False,
        'receiver_representation': 'existing coordination/handoff JSON bound by frozen manifest',
        'automatic_qualified_review_admission_proven': False,
        'existing_notice_consumer': exact['registry_observer_job'],
        'native_ingress_evidence': {'attachment': pending['w118_inbound_attachment'], 'messages': exact['native_flow']},
        'main_instructions': 'HANDOFF.md',
        'not_invoked': True,
    }
    def ref(row):
        return {k: row[k] for k in ['path', 'sha256', 'bytes']}
    report = {
        'status': 'READ_ONLY_BOUNDED_AUDIT_COMPLETE',
        'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
        'owner_record': 'QF-20260914-KNOWLEDGE-PUBLICATION-CLOSURE-R1',
        'cutoff_utc': pending['ended_at'],
        'cutoff_note': 'Component observations are separately timestamped in the three raw receipts; not a transactional snapshot.',
        'scope': scope,
        'registration': registration,
        'worker118_engineering_acceptance_and_consumption': accepted,
        'c1': {'original': ref(c1), 'knowledge_index': ref(index), 'verified_roles': role_rows,
               'formula': 'net = gross_filled - fees + funding',
               'scope': 'Hermes presentation/inference correction; not an engine or NET change, no rerun.',
               'private_trade_recomputation_by_sidecar': False,
               'separate_formal_C1_acceptance_event_proven': False},
        'defect': {'original': ref(defect), 'source_metadata': exact['oversize_source_metadata'],
                   'observer_source': next(x for x in exact['source_refs'] if x['path'].endswith('observer_knowledge_projection.py')),
                   'evidence_level': 'Hermes recorded reproduction plus fresh source/stat corroboration; no sidecar execution.'},
        'economic_status': {'task_id': task, 'canonical_metadata_chain': chain,
                            'public_result_summary': ref(files[R + '/04_reports/paired_w118_real_economic_result_20260914_R1.json']),
                            'public_continuity': ref(files[D + '/knowledge-continuity-20260914-negative-to-successor/continuity.json']),
                            'event_count': 73, 'classification': 'DEVELOPMENT_EXPOSED_NEGATIVE_NOT_INDEPENDENT_OOS',
                            'public_summary_allocation': 'one charged attempt; remaining zero',
                            'new_attempt_or_result_this_sidecar': 0, 'positive_or_OOS_evidence_delta': 0,
                            'private_consumption_body': 'Not read or independently hashed; declared reference remains in source-reference.json.',
                            'future_placebo': 'New unallocated candidate; no dispatch authorized by this sidecar.'},
        'knowledge': {'hub_handoff': ref(files[D + '/knowledge/latest_handoff.md']),
                      'current_hub_handoff_revision': 412, 'current_hub_handoff_predates_C1': True,
                      'google411': 'Owner prior report only, not this sidecar readback',
                      'pending_transfer': json.loads(files[D + '/' + next(x['path'] for x in role_rows if x['role'] == 'google_upload')]['text']),
                      'default_auth_paths_exists_only': exact['google_auth_presence_only'],
                      'google_current_readback': 'NOT_PERFORMED', 'mac_current_readback': 'NOT_PERFORMED',
                      'queue_limit': 'Existing durable source/coordination/cloud references do not prove an automatic uploader or review runner.'},
        'gaps': ['No proved unattended registry-to-qualified-Hermes review admission in bounded current sources.',
                 'No separate formal C1 acceptance event established; index inclusion is distinct.',
                 'No current Google/Mac readback by this sidecar; pending transfer persists.',
                 'No private result recalculation or independent signature validation by this sidecar.'],
        'next_receiver': 'Main Builder for scoped repair freeze and ordinary registry discovery; Hermes remains named independent reviewer.',
    }
    put('REPORT.json', report)
    put('checks.json', {'status': 'PASS', 'scope': 'local deterministic evidence linkage only; not behavioral or independent acceptance',
                        'captured_file_identity_checks': len(files),
                        'checks': ['registry fresh/source identity', 'native registration and receiver-field source inspection',
                                   'C1 index role hashes and original reference', '118 manifest/acceptance/registry identity',
                                   '118 canonical task claim/result/evidence metadata chain'],
                        'remote_actions_added': 0})
    names = ['discover.py', 'read_exact.py', 'pending_and_receiver.py', 'owner-task-intake.json',
             'discovery.raw.json', 'exact-summaries.raw.json', 'pending-and-receiver.raw.json',
             'finish_report.py', 'HANDOFF.md', 'REPORT.json', 'checks.json']
    inventory = [{'path': name, 'sha256': sha((B / name).read_bytes()), 'bytes': (B / name).stat().st_size} for name in names]
    put('DELIVERY.json', {'mission': report['mission'], 'status': report['status'], 'cutoff_utc': report['cutoff_utc'],
                          'registry_role': 'HISTORICAL_ATTACHMENT', 'role': 'READ_ONLY_BUILDER_SIDECAR_NOT_A_SEPARATE_ACCEPTANCE_REQUEST',
                          'files': inventory, 'scope': scope, 'independent_acceptance': False,
                          'prior_registry_source_reference': {'path': str(M / 'private-download-20260914/governance-sidecar/registry-consumer-followup.raw.json'),
                                                              'source_sha256': source['sha256']}})
    print(json.dumps({'entry': str(B / 'DELIVERY.json'), 'sha256': sha((B / 'DELIVERY.json').read_bytes()),
                      'report_sha256': sha((B / 'REPORT.json').read_bytes()), 'checks': load(B / 'checks.json')}))


if __name__ == '__main__':
    main()
