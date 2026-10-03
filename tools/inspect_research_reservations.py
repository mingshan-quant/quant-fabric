"""Bounded reservation custody inspection; never grant admission authority."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
POLICY = Path('11_packages/research_supply/economic-loop-c01-finite-governed-successor-12/policy.json')


def raw(path):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError('physical_bounded_input')
    with path.open('rb') as stream:
        body = stream.read(1048577)
    if len(body) > 1048576:
        raise ValueError('input_limit')
    return body


def sha(body):
    return hashlib.sha256(body).hexdigest()


def main():
    policy_raw = raw(ROOT / POLICY)
    policy = json.loads(policy_raw)
    semantic = sha(json.dumps(policy, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False).encode())
    registry = json.loads(raw(ROOT / '09_configs/research_programs_v1.json'))
    current = registry['development_supply']
    if {k: current[k] for k in ('path', 'sha256')} != dict(path=str(POLICY), sha256=sha(policy_raw)):
        raise ValueError('not_current_registered_policy')
    proof = []
    for name in ('registration-intent.json', 'publication.json'):
        path = ROOT / POLICY.parent / name
        body = raw(path)
        proof.append(dict(path=str(path.relative_to(ROOT)), sha256=sha(body), bytes=len(body)))
    requests = ROOT / POLICY.parent / 'requests'
    entries = list(requests.iterdir())
    if len(entries) > 16:
        raise ValueError('request_bound')
    rows = []
    for folder in sorted(entries):
        if not folder.is_dir() or not folder.name.isdigit():
            raise ValueError('request_identity')
        request_raw = raw(folder / 'request.json')
        request = json.loads(request_raw)
        if request['policy_sha256'] != semantic:
            raise ValueError('request_semantic_policy_identity')
        row = dict(sequence=request['sequence'], task_id=request['task']['task_id'],
            request_sha256=sha(request_raw), reservation=request['budget_reservation'],
            visible_publication=(folder / 'publication.json').exists(),
            publication_intent=(folder / 'publication-intent.json').exists(),
            economic_allocation=(folder / 'allocation.json').exists())
        if (folder / 'decision.json').exists():
            decision_raw = raw(folder / 'decision.json')
            decision = json.loads(decision_raw)
            source = decision.get('source_reference') or {}
            verified = source.get('completion_verification') or {}
            row.update(decision_sha256=sha(decision_raw), decision_status=decision['status'], reason=decision.get('reason'),
                source_task_id=source.get('task_id'), source_commit_seq=source.get('commit_seq'),
                observed_model_requests=verified.get('model_requests'), observed_wire_requests=verified.get('wire_requests'),
                usage=verified.get('usage'), economic_evidence=source.get('economic_evidence'))
        rows.append(row)
    print(json.dumps(dict(schema='research-reservation-custody/1', observed_utc=datetime.now(timezone.utc).isoformat(),
        current_policy=current, semantic_policy_sha256=semantic, policy_file_sha256=sha(policy_raw),
        file_and_semantic_hash_distinction='DIFFERENT_ENCODINGS_NOT_IDENTITY_DRIFT',
        expires_at=policy['expires_at'], caps=policy['budget'], registration_proofs=proof, requests=rows,
        reservation_rows=len(rows), new_grant=False, admission_authority=False,
        remaining_admission_requires_original_runtime_verifiers=True, protected_outcome_read=False,
        automatic_refill=False, task_dispatch=False), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
