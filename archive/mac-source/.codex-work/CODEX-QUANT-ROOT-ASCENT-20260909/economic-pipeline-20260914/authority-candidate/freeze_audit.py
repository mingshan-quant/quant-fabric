"""Freeze local audit/test custody only; never imports or executes Hub governance."""
import hashlib
import json
from pathlib import Path
import re

B = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(name):
    return json.loads((B / name).read_bytes())


def put(name, obj):
    raw = (json.dumps(obj, ensure_ascii=False, indent=2) + '\n').encode()
    p = B / name
    if p.exists():
        assert p.read_bytes() == raw
    else:
        with p.open('xb') as f:
            f.write(raw)


def main():
    p0 = load('fresh-authority.raw.json')
    deps = load('dependencies.raw.json')
    edges = load('budget-edges.raw.json')
    current = load('current-slot.raw.json')
    tests = sorted(B.glob('tests-*.json'))
    assert len(tests) == 1
    test = json.loads(tests[0].read_bytes())
    assert test['exit_code'] == 0 and '\nOK\n' in test['stderr']
    count = int(re.search(r'Ran (\d+) tests', test['stderr'])[1])
    for receipt in [p0, deps]:
        for row in receipt['files']:
            if 'text' not in row:
                continue
            raw = row['text'].encode()
            assert hashlib.sha256(raw).hexdigest() == row['sha256'] and len(raw) == row['bytes']
            if row['path'].endswith('.py'):
                assert sha(B/'source'/Path(row['path']).name) == row['sha256']
    for row in current['current_identities']:
        assert any(f['path'] == row['path'] and f['sha256'] == row['sha256'] for f in p0['files'])
    assert current['task_history'][-1]['status'] == 'completed'
    active = [x for x in deps['programs'] if x['enabled']]
    assert len(active) == 1 and 'w118' in active[0]['program']['program_id']
    scope = {'new_research_quota': False, 'allocations_created': 0, 'dispatches': 0,
             'economic_experiments': 0, 'authority_secret_reads': 0, 'signer_calls': 0,
             'hub_writes': 0, 'runtime_changes': 0, 'new_models_invoked': 0,
             'live_activated': False, 'formal_acceptance_claimed': False}
    report = {
        'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
        'continuation': 'QF-20260914-ECONOMIC-PIPELINE-CLOSURE-R1',
        'status': 'EXISTING_PRIMITIVES_VERIFIED_NO_NEW_AUTHORITY_OR_ACTIVATION',
        'fact_cutoff': current['ended_at'],
        'decision': 'KEEP existing fixed-plan primitives; do not implement a parallel parent allowance without proved lawful activation integration.',
        'generic_plan': {'max_executions': [1, 8], 'max_trials': 12, 'max_task_seconds': [60, 3600],
                         'reservation': 'existing canonical pending task under shared admission lock',
                         'historical_v6_budget': deps['programs'][0]['program']['budget'],
                         'historical_v6_is_disabled_not_current_quota': not deps['programs'][0]['enabled'],
                         'shared_parent_pool_proven': False},
        'paired_current': {'program': active[0], 'public_grant_refs': [{k:r[k] for k in ['path','sha256','bytes']} for r in deps['governance_sources']],
                           'canonical_task_metadata': current['task_history'],
                           'slot_spent': True, 'new_quota_from_sop': False,
                           'authority_basis': 'existing_controlled_program_registration_not_cryptographic_attestation'},
        'apis': ['research_program_controller.validate_program', 'research_program_controller.select_trial',
                 'research_program_controller.observer_candidate', 'research_program_controller.build_task',
                 'research_program_controller.validate_registered_task', 'research_program_controller.admission_guard',
                 'safe_task_ingestion.ingest_tasks', 'v8_canonical_kernel.submit_command'],
        'parent_budget_signer_or_reserve_api': 'NOT_PROVEN_IN_BOUNDED_CURRENT_CONSUMER_PATH',
        'activation': 'Actual finite Owner approval and qualified existing controlled registration required. No self-declared allowance JSON or assumed signer.',
        'candidate_implementation': 'NONE; unchanged source snapshots plus isolated tests and exact integration decision only.',
        'test_receipt': tests[0].name, 'tests': count, 'test_result': 'PASS',
        'test_scope': 'Synthetic behavior and explicit source/limitation characterizations; no live admission, economic result or independent Acceptance.',
        'gaps': ['No shared cross-program parent-budget reservation/settlement API proved.',
                 'No generic delegated signer/activation consumer proved; current trust is controlled program registration.',
                 'Generic queued claim revoke/expiry and inflight force-stop not established; paired final-claim revalidation is present.',
                 'No aggregate CPU/model/token/money pool metering proved by current program count.',
                 'Economics proposal resource quantities belong to Einstein/Main, not synthetic fixture limits.',
                 'Direct Einstein send/ack unavailable; shared coordination file is not a receive receipt.'],
        'scope': scope, 'rollback': 'No deployed delta; temporary local test fixtures removed. Captured exact current sources preserved.',
        'next_receiver': 'Main Builder; economics resource proposal by Einstein; any new authority remains Owner-reserved.',
        'decision_document': 'DECISION.md', 'coordination_document': 'TO_EINSTEIN.md',
        'ownership_metadata': edges['ownership'],
    }
    put('REPORT.json', report)
    rows = []
    for p in sorted(B.rglob('*')):
        if not p.is_file() or p.name == 'DELIVERY.json':
            continue
        assert '__pycache__' not in p.parts and not any(x.startswith('isolated-authority-') for x in p.parts)
        rows.append({'path': str(p.relative_to(B)), 'sha256': sha(p), 'bytes': p.stat().st_size})
    put('DELIVERY.json', {'mission': report['mission'], 'continuation': report['continuation'],
                          'status': report['status'], 'cutoff': report['fact_cutoff'],
                          'role': 'UNACTIVATED_BUILDER_AUTHORITY_AUDIT_ATTACHMENT',
                          'registry_role': 'HISTORICAL_ATTACHMENT',
                          'independent_acceptance': False, 'files': rows, 'scope': scope})
    print(json.dumps({'entry': str(B/'DELIVERY.json'), 'sha256': sha(B/'DELIVERY.json'),
                      'report_sha256': sha(B/'REPORT.json'), 'tests': count, 'live_activated': False}))


if __name__ == '__main__':
    main()
