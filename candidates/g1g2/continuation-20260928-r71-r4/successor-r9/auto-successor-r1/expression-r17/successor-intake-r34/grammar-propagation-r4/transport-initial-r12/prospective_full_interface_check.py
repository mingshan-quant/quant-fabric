"""Hub read-only Source60 baseline check; never promote shadow sources to authority.

Run with the existing Hub Python and -B. This deliberately cannot claim a
candidate I/MC PASS before a genuine accepted v4 migration/source closure.
"""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import types

sys.dont_write_bytecode = True

ROOT = Path('/opt/quant-fabric')
REL = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/'
           'r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/'
           'grammar-propagation-r4')
HERE = ROOT / REL / 'transport-initial-r12'
SOURCE60 = ROOT / REL / 'pending-consumer-r8/deployment/runtime-review/manifest.json'
SOURCE60_SHA = 'a084a69e8c06bfe3c919e1d424c8b9b76a64e064cfc6254c1ced1665f076e5f6'
CAPTURE_SOURCE56 = {
    'path': str(REL / 'deployment/runtime-review/manifest.json'),
    'sha256': '62b92e9e0ec56404b1e99e8e24bc158d2ea84eec76bb30d061351c08221df644',
}
CAPTURE_SOURCE56_SIGNATURE = {
    'path': '15_hub_acceptance/4b69728f8677926476d506c9c95ec05ae06d53f27d92acb4e485ccc53e9f93d6.5fea46ff0ec141259aff2ffd74e04c28.json',
    'sha256': 'a091f04a935e495bdf7c7799ad35e81a2ec2d38a030b821287fc3c82f505b153',
}
CAPTURE_SOURCE56_EVENT = '9f7ab9f9d0dc2e24bc2efa811bd800125c46c1796c805f6a392d2e437d63d8e7'
FACTORY = ROOT / REL.parent / 'installed_sources34.py'
FACTORY_SHA = 'a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211'
POLICY_REL = Path('11_packages/research_supply/economic-loop-c01-finite-governed-successor-12/policy.json')
POLICY_SHA = 'cd29b64e4d4f4a1831650bc809f5407481ae3dfc70c61ef1e37a1600ee43821c'
REQUEST_REL = POLICY_REL.parent / 'requests/001/request.json'
CAPTURE = ROOT / REL / 'closure-r12/blocked-request-inputs.actual.json'
CAPTURE_SHA = 'de95ca669ff67b199e885fa296f14325f2b0bc5c342e05f8b41548cb6f678b18'
ASSEMBLY_SCOPE = HERE / 'review-v2/consumer_migration_scope.json'
ASSEMBLY_SCOPE_SHA = '9e2f6079ee8df26a919c41a9d6ef0725c64b6340112fcf9185fe891d89cd76a1'
CHANGED = ('research_development_supply.py', 'research_material_projection.py',
           'research_supply_migration.py')
EXPECTED_CANDIDATE = {
    'research_development_supply.py': '5b8129d29ffcb80406cc1397d5bb14899c4c65644728f66d3ab08184c33b473e',
    'research_material_projection.py': '32e1686f7bdc152f623ab282291b93968825d1581fb231efd79228b505f7e66d',
    'research_supply_migration.py': '42e408e662bfba8bcd8b87babaed7b1d64316abe0beb3fd02698caa9cfce55ca',
}


def require(ok, reason):
    if not ok:
        raise ValueError('prospective_full_interface:' + reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pinned(path, digest, limit=2097152):
    require(path.is_absolute() and path.resolve() == path and path.is_file(), 'physical:' + str(path))
    with path.open('rb') as stream:
        body = stream.read(limit + 1)
    require(len(body) <= limit and sha(body) == digest, 'pin:' + str(path))
    return body


def reference(root, ref):
    require(type(ref) is dict and set(ref) == {'path', 'sha256'}, 'reference_shape')
    rel = Path(ref['path'])
    require(not rel.is_absolute() and '..' not in rel.parts, 'reference_path')
    return pinned(root / rel, ref['sha256'])


def checked_factory():
    body = pinned(FACTORY, FACTORY_SHA)
    module = types.ModuleType('_prospective_real_source60_factory')
    module.__file__ = str(FACTORY)
    exec(compile(body, str(FACTORY), 'exec', dont_inherit=True), module.__dict__)
    return module


def shadow_bytes(scope, installed_pins):
    old, new = scope['original_source_pins'], scope['replacement_source_pins']
    require(scope['schema_version'] == 'research_supply_consumer_migration_v4_initial_transport'
            and scope['policy']['sha256'] == POLICY_SHA
            and old == installed_pins and len(old) == len(new) == 24
            and set(old) == set(new)
            and {name for name in new if new[name] != old[name]} == set(CHANGED),
            'shadow_exact24_three')
    for name in CHANGED:
        body = pinned(HERE / 'candidate' / name, EXPECTED_CANDIDATE[name], 524288)
        ast.parse(body, filename=str(HERE / 'candidate' / name))
        require(new[name] == sha(body), 'shadow_scope_pin:' + name)
    return {name: new[name] for name in CHANGED}


def authenticate_capture_epoch(factory, capture_proof, current_proof):
    """Read the original Source56 acceptance; do not relabel it Source60."""
    require(capture_proof['schema_version'] == 'installed_source_closure34_readback_v1'
            and capture_proof['source_manifest'] == CAPTURE_SOURCE56
            and capture_proof['signature'] == CAPTURE_SOURCE56_SIGNATURE
            and capture_proof['registry_event_id'] == CAPTURE_SOURCE56_EVENT
            and capture_proof['policy_epoch_used_for_source_identity'] is False,
            'capture_source56_identity')
    identity = factory.checked_module(ROOT, factory.ORIGINAL_IDENTITY,
        factory.ORIGINAL_IDENTITY_SHA, '_transport_historical_authority_reader')
    h, reader = identity.original(ROOT)
    registry = identity.authority_registry(ROOT,
        {'original_source_pins': factory.ORIGINAL_AUTHORITY})
    historical_body = reference(ROOT, CAPTURE_SOURCE56)
    historical = h.decode(historical_body)
    historical_pins, _ = factory.source_scope(historical, historical_body,
        CAPTURE_SOURCE56['sha256'])
    signature, event_raw = reader._accepted(h, registry, ROOT,
        ROOT / CAPTURE_SOURCE56['path'])
    signed = h.decode(h.checked_ref(ROOT, signature))
    require(signature == CAPTURE_SOURCE56_SIGNATURE
            and h.decode(event_raw)['event_id'] == CAPTURE_SOURCE56_EVENT
            and sha(event_raw) == capture_proof['registry_event_sha256']
            and signed['active_root_sha256'] == registry.root_sha256()
            and capture_proof['active_root_sha256'] == current_proof['active_root_sha256']
                == registry.root_sha256()
            and historical_pins == capture_proof['source_pins']
                == current_proof['source_pins']
            and len(historical_pins) == 24,
            'historical56_current60_same_root_sources')
    return {'historical_manifest': CAPTURE_SOURCE56,
            'historical_event_id': CAPTURE_SOURCE56_EVENT,
            'current_manifest': current_proof['source_manifest'],
            'same_root_and_24_pins': True}


def main():
    require(Path(__file__).resolve() == HERE / 'prospective_full_interface_check.py'
            and ROOT.resolve() == ROOT, 'actual_Hub_only')
    factory = checked_factory()
    _, source_proof = factory.installed(ROOT, SOURCE60, SOURCE60_SHA)
    require(source_proof['source_manifest'] == {
        'path': str(SOURCE60.relative_to(ROOT)), 'sha256': SOURCE60_SHA}
        and source_proof['policy_epoch_used_for_source_identity'] is False,
        'genuine_source60')
    policy = json.loads(pinned(ROOT / POLICY_REL, POLICY_SHA))
    registry_path = ROOT / '09_configs/research_programs_v1.json'
    registry_before = registry_path.read_bytes()
    registry = json.loads(registry_before)
    pointer = registry['development_supply']
    require(pointer.get('enabled') is True
            and {key: pointer[key] for key in ('path', 'sha256')} ==
                {'path': str(POLICY_REL), 'sha256': POLICY_SHA}
            and 'consumer_migration' not in pointer,
            'policy12_pre_migration_pointer')
    request_ref = json.loads(pinned(ASSEMBLY_SCOPE, ASSEMBLY_SCOPE_SHA))['prior_rejection']['request']
    require(request_ref['path'] == str(REQUEST_REL), 'exact_request001_path')
    request_raw = reference(ROOT, request_ref)
    request = json.loads(request_raw)
    capture = json.loads(pinned(CAPTURE, CAPTURE_SHA, 65536))
    require(capture['schema_version'] == 'exact_prepaid_builder_capture_v1'
            and capture['not_dispatch'] is True and capture['not_task_reservation'] is True
            and capture['sequence'] == 2 and capture['policy'] == policy,
            'actual_blocked_capture')
    epoch_bridge = authenticate_capture_epoch(factory, capture['source_proof'], source_proof)
    scope = json.loads(pinned(ASSEMBLY_SCOPE, ASSEMBLY_SCOPE_SHA))
    candidate_pins = shadow_bytes(scope, source_proof['source_pins'])

    import research_development_supply as supply
    import research_development_supply_contract as contract
    import research_material_contract as material_contract
    import research_proposal_interface as proposal_interface
    for name, module in (('research_development_supply.py', supply),
                         ('research_material_contract.py', material_contract),
                         ('research_proposal_interface.py', proposal_interface)):
        require(Path(module.__file__) == ROOT / '10_scripts' / name
                and getattr(module, '_QF_VERIFIED_SOURCE_SHA', None) == source_proof['source_pins'][name],
                'real_verified_module:' + name)
    template = json.loads(reference(ROOT, policy['template']))
    observations = template['model_observations']
    interface = supply._proposal_interface(policy, ROOT)
    require(interface is material_contract, 'actual_unchanged_MC_route')
    rebuilt = interface.build_request(ROOT, policy, 1, request['context'], observations)
    require(contract.encoded(rebuilt) == contract.encoded(request['task']),
            'old001_byte_exact_task')
    require(request_raw == pinned(ROOT / REQUEST_REL, request_ref['sha256']),
            'old001_double_read')
    history = supply.canonical_request(ROOT, request['task']['task_id'], policy['canonical_floor'])
    supply.authenticate_archival_request(policy, request, history)
    require(registry_path.read_bytes() == registry_before, 'registry_read_only_double_read')

    baseline_error = None
    try:
        interface.build_request(ROOT, policy, 2, capture['context'], capture['observations'])
    except (ValueError, RuntimeError) as error:
        baseline_error = type(error).__name__ + ':' + str(error)
    require(baseline_error is not None
            and 'utf8=27140/27000:argv_utf16=30381/30000' in baseline_error,
            'old002_exact_transport_block_not_observed')
    require(registry_path.read_bytes() == registry_before, 'registry_unchanged_after_builder')
    return dict(status='BASELINE_001_PASS_CANDIDATE_002_AUTHORITY_BLOCKED',
        checked_at_utc=datetime.now(timezone.utc).isoformat(),
        old001=dict(request_sha256=sha(request_raw), task_byte_exact=True,
                    archive_authentication='ORIGINAL_READ_ONLY_PASS'),
        old002_current_source_block=baseline_error,
        source_epoch_bridge=epoch_bridge, shadow_candidate_sha256=candidate_pins,
        shadow_executed=False, candidate_full_I_MC_parity='NOT_RUN_NO_ACCEPTED_V4_SCOPE',
        no_authority=True, production_writes=False, paid_calls=0,
        minimum_legal_next_step=('Independently accept v4 scope and a new Source24 closure; install exact '
            'three source bytes only through a separately qualified CAS transition, then use a fresh '
            'original VerifiedFinder process with the genuine signed migration receipt to run unchanged '
            'I/MC build_request and validate_received for marked002. No shadow tag or pointer injection.'))


if __name__ == '__main__':
    try:
        print(json.dumps(main(), sort_keys=True, ensure_ascii=False))
    except Exception as error:
        print(json.dumps({'status': 'CHECK_FAILED_NO_AUTHORITY',
            'checked_at_utc': datetime.now(timezone.utc).isoformat(),
            'error': type(error).__name__ + ':' + str(error), 'production_writes': False,
            'paid_calls': 0}, sort_keys=True, ensure_ascii=False))
        raise SystemExit(2)
