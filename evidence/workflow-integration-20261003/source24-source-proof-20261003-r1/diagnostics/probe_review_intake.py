#!/usr/bin/env python3
"""Bounded read-only intake facts; no imports from project consumers."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
R4 = ROOT / ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/'
             'r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4')
WORK = ROOT / ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/'
               'r72-research-continuation-20261002/workflow-integration-20261003-r1')


def read(path, limit=524288):
    if path.resolve() != path or not path.is_file():
        raise ValueError('physical_path:' + str(path))
    with path.open('rb') as stream:
        value = stream.read(limit+1)
    if len(value) > limit:
        raise ValueError('bounded_read:' + str(path))
    return value


def main():
    bridge = read(ROOT / '10_scripts/observer_candidate_bridge.py')
    supply = read(ROOT / '10_scripts/research_development_supply.py')
    adapter = read(R4 / 'independent-review/pending-reconcile-r1/owner/pending_decision_adapter.py')
    replacement = read(R4 / 'transport-initial-r12/transport-qualified-r1/candidate/pending_decision_adapter.py')
    config = json.loads(read(ROOT / '09_configs/github-delivery/receiver.json'))
    receiver = json.loads(read(ROOT / '09_configs/research_settlement_receiver.json'))
    jobs = json.loads(read(ROOT / '09_configs/hermes/cron/jobs.json'))['jobs']
    matches = [j for j in jobs if j.get('name') == 'codex-window-and-delivery-observer']
    if len(matches) != 1:
        raise ValueError('single_original_observer')
    job = matches[0]
    resource = json.loads(read(WORK / 'transport-r2-review-resource.json'))
    def sha(raw):
        return hashlib.sha256(raw).hexdigest()
    output = {
        'schema': 'source24-live-engineering-intake-preflight/1',
        'observed_at_utc': datetime.now(timezone.utc).isoformat(),
        'bridge_sha256': sha(bridge), 'installed_supply_sha256': sha(supply),
        'current_adapter_sha256': sha(adapter), 'replacement_adapter_sha256': sha(replacement),
        'bridge_still_names_old_adapter': b'independent-review/pending-reconcile-r1/owner/pending_decision_adapter.py' in bridge,
        'current_adapter_contains_installed_supply_pin': sha(supply).encode() in adapter,
        'replacement_adapter_contains_installed_supply_pin': sha(supply).encode() in replacement,
        'github_receiver_enabled': config.get('enabled'),
        'github_production_execution': config.get('production_execution'),
        'research_settlement_receiver_enabled': receiver.get('enabled'),
        'hermes_original_delivery_job': {k: job.get(k) for k in
            ('id', 'name', 'enabled', 'no_agent', 'script', 'schedule', 'last_run_at', 'next_run_at')},
        'historical_review_resource': {
            'scope': resource.get('scope'), 'issuer': resource.get('issuer'),
            'resource_sha256': sha(read(WORK / 'transport-r2-review-resource.json')),
            'dispatch_intent_exists': (WORK / 'transport-r2-native-review/dispatch-intent.json').is_file(),
        },
        'runtime_review_manifest_exists': (R4 / 'transport-initial-r12/transport-qualified-r1/runtime-review/manifest.json').is_file(),
        'new_hermes_claim_by_this_probe': False, 'formal_acceptance': False,
        'paid_calls': 0, 'Worker_runs': 0, 'request002_release': False,
    }
    print(json.dumps(output, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
