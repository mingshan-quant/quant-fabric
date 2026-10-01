"""Freeze this successor without editing any prior delivery or acceptance."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
ROOT = Path('/opt/quant-fabric')
TASK = 'CODEX_FABRIC_EVIDENCE_ASCENT_20260909'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def emit(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')


previous = BASE.parent / 'revision-2'
parent = json.loads((previous / 'frozen_delivery_manifest.json').read_text())
receipt = json.loads((previous / 'hermes_acceptance_consumer_receipt.json').read_text())
assert receipt['manifest_sha256'] == sha(previous / 'frozen_delivery_manifest.json')
assert receipt['registry_consumption']['canonical_accepted'] is True
plan = json.loads((BASE / 'deployment_plan.json').read_text())
for item in plan['entries']:
    assert sha(Path(item['path'])) == item['after_sha256']
report = {
    'task_id': TASK, 'revision': 3, 'generated_at': datetime.now(timezone.utc).isoformat(),
    'status': 'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',
    'scope': 'extend accepted R2 with one existing data-producer cursor and coverage repair',
    'root_cause': 'readiness-gated cursor reloaded 29 days of history on staleness; the unchanged local basis quota allowed only three of five old pages, repeatedly starving latest data',
    'secondary_root': 'all-history numerator divided by recent-window denominator hid current gaps',
    'source_policy': 'acquisition watermark independent of research readiness; recent closed-slot coverage remains explicit; no fill, no new source or proxy',
    'same_root_limits': 'tail recovery is not arbitrary historical gap repair; existing archive repair retained; true gaps stay visible to existing capability/governance consumers',
    'changes': plan['entries'],
    'expected_page_intent': 'actual fresh basis case: five pages per pair before, one per pair after; verify raw preflight',
    'guard_unchanged_sha256': '003647623763590c3728090e905bd51f1b54a2463923e47bdab19d8d5a0ad497',
    'quota': 'existing local provisional4/5min with safety headroom, NOT an official numerical Binance quota',
    'official_reference': 'https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data',
    'official_scope': 'Basis IP weight0, maxlimit500, latest30days; numerical endpoint request quota not supplied here',
    'r2_accepted_dependency': {'path': str(previous / 'hermes_acceptance_consumer_receipt.json'),
                               'sha256': sha(previous / 'hermes_acceptance_consumer_receipt.json'),
                               'identity': receipt['delivery_identity']},
    'builder_tests': {'tests': 26, 'scope': 'offline AST-extracted real producer flow with synthetic guard and memory ledgers; NOT production or independent acceptance',
                      'log': str(BASE / 'builder_tests.log')},
    'runtime_proof': 'PENDING_NATURAL_EXISTING_OBSERVER_REFRESH; no manual force-fetch',
    'economic_boundary': 'no hypothesis, operator, costs,60threshold,gate or historical outcome changed; prior new trial research-only negative, economic positive delta0',
    'rollback': {'command': str(BASE / 'deploy_revision.py') + ' rollback',
                 'scope': 'code-only CAS; isolated functional preimage verification, not OS reboot; old known defects are preserved on rollback',
                 'no_task_result_evidence_state_rollback': True},
    'cleanup': {'bytes_reclaimed': 0, 'new_daemons': 0, 'new_databases': 0, 'new_schedulers': 0},
    'next_consumer': 'existing observer and cloud-hub-01/Hermes independent acceptance plus scoped governance continuation',
    'broad_mission_complete': False,
}
emit(BASE / 'builder_delivery.json', report)
artifact_paths = [Path(x['path']) for x in parent['artifacts']]
artifact_paths += [previous / 'frozen_delivery_manifest.json', previous / 'hermes_independent_acceptance.json',
                   previous / 'hermes_acceptance_consumer_receipt.json']
artifact_paths += [p for p in BASE.rglob('*') if p.is_file() and '__pycache__' not in str(p)
                   and p.suffix != '.pyc' and p.name != 'frozen_delivery_manifest.json']
artifacts = [{'path': str(p), 'sha256': sha(p), 'bytes': p.stat().st_size}
             for p in sorted(set(artifact_paths))]
manifest = {'schema_version': 'codex_frozen_delivery_manifest_v1',
            'task_id': TASK, 'delivery_id': TASK, 'manifest_id': TASK + '-R3', 'revision': 3,
            'generated_at': datetime.now(timezone.utc).isoformat(),
            'registry_role': 'CURRENT_FROZEN_DELIVERY',
            'supersedes_delivery_identity': receipt['delivery_identity'],
            'active_root_sha256': plan['root_sha256'],
            'builder_status': 'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',
            'independent_acceptance_status': 'PENDING',
            'artifact_count': len(artifacts), 'artifacts': artifacts}
emit(BASE / 'frozen_delivery_manifest.json', manifest)
print(json.dumps({'manifest': str(BASE / 'frozen_delivery_manifest.json'),
                  'sha256': sha(BASE / 'frozen_delivery_manifest.json'), 'artifacts': len(artifacts)}))
