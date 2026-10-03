#!/usr/bin/env python3
"""Verify actual pre-admission resolution; never create a marker or a request."""
import hashlib
import json
import types
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
R4 = ROOT / ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/'
             'r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4')
FACTORY_SHA = 'c367980c16a754e0eac664be6b2fe2a1cbe5a8052ebe9d7999c502c0d19c9def'
MANIFEST_SHA = '0d375862478f4dc9768245045f55fac2c0f6885cf614f3882cfbd8a26aee8a8f'


def read(path, pin=None):
    if path.resolve() != path or not path.is_file():
        raise ValueError('physical_path')
    with path.open('rb') as stream:
        raw = stream.read(2097153)
    if len(raw) > 2097152 or (pin and hashlib.sha256(raw).hexdigest() != pin):
        raise ValueError('bounded_source_identity')
    return raw


def main():
    path = R4 / 'loader-integration-r1/installed_sources34.py'
    factory = types.ModuleType('_actual_source34_probe')
    factory.__file__ = str(path)
    exec(compile(read(path, FACTORY_SHA), str(path), 'exec'), factory.__dict__)
    _, proof = factory.installed(ROOT, R4 / 'transport-initial-r12/transport-qualified-r2/review-v2/manifest.json', MANIFEST_SHA)
    pointer = json.loads(read(ROOT / '09_configs/research_programs_v1.json'))['development_supply']
    policy_path = ROOT / pointer['path']
    policy_raw = read(policy_path, pointer['sha256'])
    policy = json.loads(policy_raw)
    import research_supply_migration as migration
    scope = migration.resolve(ROOT, policy)
    if not isinstance(scope, dict) or len(scope['replacement_source_pins']) != 24:
        raise ValueError('actual_pre_admission_scope_missing')
    factory.recheck(ROOT, proof)
    priors = {}
    for name, reference in scope['prior_rejection'].items():
        raw = read(ROOT / reference['path'], reference['sha256'])
        value = json.loads(raw)
        priors[name] = dict(reference=reference, bytes=len(raw),
                            sequence=value.get('sequence'), status=value.get('status'))
    output = dict(schema='source24-pre-admission-resolution-observation/1',
                  observed_at_utc=datetime.now(timezone.utc).isoformat(),
                  status='PRE_ADMISSION_RESOLVE_VERIFIED_NOT_RUNTIME_ACCEPTANCE',
                  policy=dict(path=pointer['path'], sha256=pointer['sha256'], policy_id=policy['policy_id'],
                              enabled=policy.get('enabled'), expires_at=policy.get('expires_at')),
                  scope_sha256=hashlib.sha256(migration.encoded(scope)).hexdigest(),
                  source_manifest=proof['source_manifest'], signature=proof['signature'],
                  registry_event_id=proof['registry_event_id'], original_rejection=priors,
                  source_pins=proof['source_pins'], replacement_descriptors=scope['replacement_descriptors'],
                  real_transport_marker_created=False, transport_admission_called=False,
                  model_or_worker_called=False, new_request_created=False,
                  formal_acceptance=False, dispatch=False, paid_calls=0, Worker_runs=0,
                  runtime_qualified=False, request002_release=False,
                  remaining_scope='No full 48+48 renderer or runtime-v4 acceptance is claimed by this resolution check.')
    print(json.dumps(output, sort_keys=True))


if __name__ == '__main__':
    main()
