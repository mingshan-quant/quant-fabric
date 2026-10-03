"""Owner-only Main deployment predicates; no signing or model authority."""
import hashlib
import json
import os
from pathlib import Path
import sys
import types
from datetime import datetime, timezone

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
R4 = BASE / 'successor-intake-r34/grammar-propagation-r4'
HERE = Path(__file__).resolve().parent
EXPECTED = R4 / 'pending-consumer-r8/deployment'
PRIOR = R4 / 'deployment/runtime-review/manifest.json'
PRIOR_PIN = '62b92e9e0ec56404b1e99e8e24bc158d2ea84eec76bb30d061351c08221df644'
ACTOR58 = R4 / 'deployment/runtime-accepted/actor-receipt.json'
ACTOR58_PIN = '3bef433e874e8a413d8aa0d31f786463de14e91162752bcbef6ca9a84bd8985f'
FACTORY = BASE / 'successor-intake-r34/installed_sources34.py'
FACTORY_PIN = 'a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211'
R18 = BASE / 'rollout-r18/deploy_accepted.py'
R18_PIN = '259ee3bc6f15e1c0fb99c84ea851cf31fff6375c799e3b534541ff6fc27bac73'
OWN = R4 / 'independent-review/pending-reconcile-r1/owner'
BRIDGE_PIN = 'c6e06a5da0b6383f21b677155541bf512074018da103914e3c1cb4be9afe5a77'
BRIDGE_OLD = 'be57248c06387ceb727fe3e0a4a71a9b6fdacd20271469310940c6aae19bfc00'
ADAPTER_PIN = '84a4b57ad3605d980d2cfd0b4eda6a6602373337826ea0004e31adf58a79db10'
FLOOR = 4294967296
RESOURCE = ROOT / '09_configs/research_settlement_receiver_state/scoped-reviews-pending-consumer-r8/resource-v1.json'
RESOURCE_PIN = '5ec2b1162979e6f78c154b9769ecbacabdbe529d23a17a23798578131f32470b'
GUARD = BASE/'successor-intake-r34/bounded_receiver_resource34_r2.py'
GUARD_PIN = '84b8c7b3a53a5431744ce7e730cd4dc02f11b153f02ad310a6c0eb8399ee6fee'
QUAL = HERE.parent / 'qualification'
EIGHT = ('consumer_migration_scope','consumer_owner_scope','original_source_pins',
         'candidate_sources','launcher_plan','scoped_review_resource',
         'scoped_review_resource_reference','history_unchanged')
REQUEST2_PIN = 'd06569251e19a073f36018b4c66c65ea7bd2bba5a6894b4227e47417504097b1'
MODEL_PIN = '89ce7696d0439580ebfc297303b2ad2751c231aadfa2a46648260ee73c696f91'
EXPECTED_ERROR = 'feature_basis.transform_0.feature_not_prior:m'
_PROOF = None
_FACTORY = None


def require(ok, why):
    if not ok:
        raise ValueError('pending_owner_r8:' + why)


def sha(body):
    return hashlib.sha256(body).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False)+'\n').encode()


def fresh_manifest(prior):
    # Historical runtime facts remain behind prior_manifest, never current fields.
    return {key: prior[key] for key in ('schema_version', 'task_id', 'builder')}


def raw(path, limit=2097152):
    path = Path(path)
    require(path.is_absolute() and path.resolve() == path and path.is_file(), 'physical_file')
    with path.open('rb') as stream:
        body = stream.read(limit+1)
    require(len(body) <= limit, 'read_bound')
    return body


def ref(path):
    return {'path': str(path.relative_to(ROOT)), 'sha256': sha(raw(path))}


def checked(value):
    require(type(value) is dict and set(value) == {'path','sha256'}, 'reference_fields')
    p = Path(value['path'])
    require(not p.is_absolute() and '..' not in p.parts, 'reference_path')
    body = raw(ROOT/p)
    require(sha(body) == value['sha256'], 'reference_pin')
    return body


def module(path, pin):
    body = raw(path)
    require(sha(body) == pin, 'module_pin')
    m = types.ModuleType('_pending_owner_r8_' + path.stem)
    m.__file__ = str(path)
    exec(compile(body, str(path), 'exec', dont_inherit=True), m.__dict__)
    return m


def actual_only():
    require(sys.platform == 'linux' and HERE == EXPECTED and HERE.resolve() == HERE, 'Main_actual_Hub_only')


def exclusive(path, value):
    require(path.is_relative_to(HERE) and path.resolve() == path, 'own_custody')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(value if isinstance(value, bytes) else encoded(value))
        stream.flush(); os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def source58():
    global _PROOF, _FACTORY
    require(sha(raw(PRIOR)) == PRIOR_PIN, 'actual58_manifest')
    if _FACTORY is None:
        _FACTORY = module(FACTORY, FACTORY_PIN)
    if _PROOF is None:
        _, _PROOF = _FACTORY.installed(ROOT, PRIOR, PRIOR_PIN)
    else:
        _FACTORY.recheck(ROOT, _PROOF)
    acceptance(_FACTORY, ref(ACTOR58), PRIOR, ACTOR58_PIN)
    return _FACTORY, json.loads(raw(PRIOR)), _PROOF


def acceptance(factory, actor_ref, manifest, expected_pin=None):
    if expected_pin is not None:
        require(actor_ref['sha256'] == expected_pin, 'actor_selected_pin')
    actor = json.loads(checked(actor_ref))
    require(set(actor) == {'schema_version','signature','registry_readback'}
            and actor['schema_version'] == 'research_supply_migration_acceptance_v1', 'actor_shape')
    identity = module(ROOT/factory.ORIGINAL_IDENTITY, factory.ORIGINAL_IDENTITY_SHA)
    h, reader = identity.original(ROOT)
    registry = identity.authority_registry(ROOT, {'original_source_pins': factory.ORIGINAL_AUTHORITY})
    sig, event_raw = reader._accepted(h, registry, ROOT, manifest)
    require(sig == actor['signature'] and h.decode(event_raw) == json.loads(checked(actor['registry_readback'])),
            'genuine_latest_signature_registry')
    signature = h.decode(h.checked_ref(ROOT, sig))
    require(signature['active_root_sha256'] == registry.root_sha256()
            and signature['manifest_path'] == str(manifest)
            and signature['manifest_sha256'] == sha(raw(manifest))
            and signature['reviewed_by'] == 'cloud-hub-01 / Hermes'
            and signature['decision'] in ('ACCEPTED','ACCEPTED_WITH_NOTES'), 'exact_actor_target')
    return actor


def files(rows):
    require(type(rows) is list and 0 < len(rows) <= 128
            and len({r['path'] for r in rows}) == len(rows), 'manifest_files')
    for row in rows:
        data = checked({k:row[k] for k in ('path','sha256')})
        require(type(row['bytes']) is int and row['bytes'] == len(data), 'file_bytes')


def unique(paths):
    values = {}
    for path in paths:
        row = dict(**ref(path), bytes=len(raw(path)))
        require(row['path'] not in values or values[row['path']] == row, 'reference_conflict')
        values[row['path']] = row
    require(0 < len(values) <= 128, 'reference_bound')
    return list(values.values())


def owner_delta(prior, bridge, adapter, probe):
    require(bridge == BRIDGE_PIN and adapter == ADAPTER_PIN, 'frozen_chosen_owner')
    result = json.loads(json.dumps(prior))
    target = str(ROOT/'10_scripts/observer_candidate_bridge.py')
    require(result['entrypoints'][target] == BRIDGE_OLD, 'original_bridge_owner')
    result['entrypoints'][target] = bridge
    result['entrypoints'][str(OWN/'pending_decision_adapter.py')] = adapter
    result['entrypoints'][str(HERE/'runtime_probe.py')] = probe
    require(set(result['import_modules']) == {'main','uvicorn'}, 'unchanged_owner_imports')
    return result


def prefix_only(body, before_pin, old_prefix, new_prefix):
    require(sha(body) == before_pin and body.count(old_prefix.encode()) == 1, 'launcher_CAS')
    return body.replace(old_prefix.encode(), new_prefix.encode(), 1)


def lock_paths():
    return (Path('/run/lock/quant-fabric-research-observer.lock'),
        ROOT/'14_ledgers/.research_development_supply.lock',
        ROOT/'14_ledgers/.research_program_admission.lock',
        ROOT/'09_configs/research_settlement_receiver_state/.lock')


def gate(manifest, now):
    resource = manifest['scoped_review_resource']
    require(datetime.fromisoformat(resource['created_at']) <= now <
            datetime.fromisoformat(resource['expires_at']), 'resource_window')
    policy = json.loads(checked(manifest['consumer_migration_scope']['policy']))
    require(datetime.fromisoformat(policy['not_before'].replace('Z','+00:00')) <= now <
            datetime.fromisoformat(policy['expires_at'].replace('Z','+00:00')), 'policy_window')
    require(policy['policy_id'] == 'economic-loop-c01-finite-governed-successor-11'
            and policy['budget']['max_proposals'] == 2 and policy['budget']['max_economic_executions'] == 1,
            'no_resource_or_policy_expansion')


def authenticated002(manifest):
    import research_development_supply as supply
    pin = manifest['original_source_pins']['research_development_supply.py']
    require(Path(supply.__file__) == ROOT/'10_scripts/research_development_supply.py'
        and getattr(supply, '_QF_VERIFIED_SOURCE_SHA', None) == pin
        and sha(raw(Path(supply.__file__))) == pin, 'verified_original_supply')
    policy = json.loads(checked(manifest['consumer_migration_scope']['policy']))
    request = json.loads(checked(manifest['pending_request']))
    require(manifest['pending_request']['sha256'] == REQUEST2_PIN
        and request['sequence'] == 2
        and request['budget_reservation'] == 'counts_even_if_never_executed', 'original002_reservation')
    history = supply.canonical_request(ROOT, request['task']['task_id'], policy['canonical_floor'])
    supply.authenticate_archival_request(policy, request, history)
    received = supply.received_proposal(ROOT, request, history)
    require(received['status'] == 'RECEIVED', 'terminal_authenticated002_before_owner_stop')
    evidence = json.loads(checked(manifest['proposal002_evidence']))
    evidence = evidence.get('evidence', evidence)
    require(manifest['proposal002_evidence']['sha256'] == MODEL_PIN
        and evidence['model_response'] == received['model'], 'actual002_model_not_fixture')
    return policy, request, received
