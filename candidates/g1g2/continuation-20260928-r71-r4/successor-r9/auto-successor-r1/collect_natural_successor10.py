"""Bounded observational receipt; never enqueue, sign or modify research state."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
POLICY = ROOT / '11_packages/research_supply/economic-loop-c01-finite-governed-successor-10'
TASK = 'economic-loop-c01-finite-governed-successor-10-idea-01'


def raw(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError('bounded_physical_source:' + str(path))
    return path.read_bytes()


def reference(path):
    data = raw(path)
    return {'path': str(path.relative_to(ROOT)), 'bytes': len(data),
            'sha256': hashlib.sha256(data).hexdigest()}


def optional(path):
    return {'reference': reference(path), 'value': json.loads(raw(path))} if path.exists() else None


def exact_task_tail(name):
    path = ROOT / '14_ledgers' / (name + '.jsonl')
    # A missing match is a coverage gap, never proof of absent historical work.
    with path.open('rb') as stream:
        stream.seek(0, 2)
        end = stream.tell()
        start = max(0, end - 2097152)
        stream.seek(start)
        if start:
            stream.readline()
        data = stream.read(2097152)
    matches = []
    for line in data.splitlines():
        if TASK.encode() not in line:
            continue
        value = json.loads(line)
        if value.get('task_id') == TASK:
            matches.append(value)
    return matches, {'path': str(path.relative_to(ROOT)), 'tail_start': start,
                     'tail_end': end, 'tail_sha256': hashlib.sha256(data).hexdigest(),
                     'full_ledger_coverage': False, 'matched_exact_task_rows': len(matches)}


def main():
    now = datetime.now(timezone.utc)
    request = json.loads(raw(POLICY / 'requests/001/request.json'))
    decision = optional(POLICY / 'requests/001/decision.json')
    histories, coverage = {}, {}
    for name in ('tasks', 'results', 'evidence_index'):
        rows, coverage[name] = exact_task_tail(name)
        histories[name] = [{k: row.get(k) for k in
            ('task_id', 'event', 'status', 'timestamp', 'created_at', 'claimed_at',
             'running_at', 'claim_id', 'claimed_by', 'claimed_worker_generation',
             'result_id', 'evidence_id', 'content_sha256', 'producer_attestation_status',
             'stored_as', '_v8_commit_seq', '_v8_commit_sha256') if k in row}
            for row in rows]
    claims = [r for r in histories['tasks'] if r.get('claim_id')]
    results = histories['results']
    evidence = histories['evidence_index']
    if not claims or not results or not evidence:
        raise ValueError('observational_tail_coverage_gap')
    source = (decision or {}).get('value', {}).get('source_reference')
    verified_evidence = None
    if source:
        path = Path(source['path'])
        if path.resolve().parent != ROOT / '03_evidence/inbox':
            raise ValueError('evidence_source_scope')
        verified_evidence = reference(path)
        if verified_evidence['sha256'] != source['sha256']:
            raise ValueError('consumed_evidence_hash_mismatch')
        if not any(row.get('content_sha256') == source['sha256'] and
                   row.get('producer_attestation_status') == 'VERIFIED' for row in evidence):
            raise ValueError('consumed_evidence_attestation_missing')
    receiver = optional(ROOT / '09_configs/research_settlement_receiver.json')
    registry = json.loads(raw(ROOT / '14_ledgers/canonical_delivery_registry_state.json'))
    manifests = {str(BASE / n / ('review-' + r) / 'manifest.json') for n, r in
        (('finite-migration-r13', 'r13'), ('receiver-operation-r14', 'r14'),
         ('intake-identity-r15', 'r15'), ('choices-compat-r16', 'r16'))}
    out = {
        'schema_version': 'natural_successor10_observational_receipt_v1',
        'at_utc': now.isoformat(), 'at_beijing': now.astimezone(timezone(timedelta(hours=8))).isoformat(),
        'task_id': TASK, 'observer_trigger_basis': 'original_cron_and_task_ingestion_source_not_main_dispatch',
        'request_reference': reference(POLICY / 'requests/001/request.json'),
        'request_identity': {k: request.get(k) for k in ('created_at', 'sequence', 'policy_sha256', 'context_sha256')},
        'source_custody': verified_evidence, 'decision': decision,
        'active_policy': optional(POLICY / 'policy.json'), 'registration': optional(POLICY / 'publication.json'),
        'supply': optional(ROOT / '14_ledgers/research_development_supply_state.json'),
        'task_histories': histories, 'history_coverage': coverage,
        'registry': [row for row in registry['deliveries'] if row.get('manifest_path') in manifests],
        'active_receiver': receiver,
        'filesystem': subprocess.run(['df', '-B1', '--output=source,size,used,avail,pcent,target', str(ROOT)],
            capture_output=True, text=True, check=True, timeout=5).stdout,
        'collector_dispatches': 0, 'collector_paid_calls': 0, 'collector_is_not_acceptor': True,
        'economic_evidence': False, 'scope': 'proposal_transport_and_consumption_not_economic_validation',
        'not_full_mission_completion': True,
    }
    directory = BASE / 'natural-successor10-receipts'
    directory.mkdir(exist_ok=True)
    path = directory / ('receipt-' + now.strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    with path.open('xb') as stream:
        stream.write((json.dumps(out, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode())
    print(json.dumps({'receipt': reference(path), 'decision_status': (decision or {}).get('value', {}).get('status'),
        'supply': out['supply'], 'task_histories': histories, 'filesystem': out['filesystem']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
