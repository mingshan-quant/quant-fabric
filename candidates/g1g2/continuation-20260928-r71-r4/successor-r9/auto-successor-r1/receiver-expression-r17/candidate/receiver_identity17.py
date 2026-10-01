"""Explicit accepted-expression binding; no signing, registration or allocation."""
import copy
import hashlib
import importlib
import os
from pathlib import Path
import sys

BASE = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1')
HERE = BASE / 'receiver-expression-r17/candidate'
OLD = BASE / 'finite-migration-r13/receiver-compat'
OLD_IDENTITY_SHA = 'f6f23b0c188b51298848a94823890efd3d7ffc90cae4047e7bbc4723b9fb3d70'
HELPER_SHA = '522bd198eef9aff7d49854be2380efcd419436b7158bb633235a562a3b6d1a98'
QUALIFICATION_SHA = 'f90e5418e5dd3e1e422feb933b84d2b074802e3065a01345b5475174c7cfc0e2'
SIGNER_SHA = 'b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d'
SCHEMA = 'finite_receiver_expression_binding_v1'
EXPRESSION = 'research_supply_consumer_migration_v2_expression'
DESCRIPTORS = ('consumer_version', 'proposal_interface', 'material_contract')
ARTIFACTS = ('receiver_identity17.py', 'prepare_native_intake17.py', 'qualification_adapter17.py',
             'receiver_entry17.py')
RETAINED_SOURCE_PINS = {
    str(BASE / 'choices-compat-r16/operating_entry.py'): 'a904b5a31e71ff9894f3d0ec1082e7f35f62130e30ee47445cca41f3fa30379e',
    str(BASE / 'choices-compat-r16/choices_contract22.py'): '9dd7ed48148d1e96ac87475e114249f8d33b6b7630939618e4be0b6a4637d379',
    str(BASE / 'choices-compat-r16/operating_resource.py'): 'b0d68e61cc504158039bdfa64774ffbabc026f3e86bfcb75cea0f502f07fbf50',
    '10_scripts/research_settlement_runner_r1.py': '6265922e0a330e04c1641d9a47dd61368a531436a41c45dfbcbea68286e34d6f',
}


def require(ok, reason):
    if not ok:
        raise ValueError('receiver17:' + reason)


def retained(root):
    """The original identity owns bounded IO, HMAC/Registry and checked loader."""
    import types
    path = root / OLD / 'receiver_identity21.py'
    require(path.resolve() == path and path.is_file() and path.stat().st_size <= 1048576,
            'original_identity_path')
    source = path.read_bytes()
    require(hashlib.sha256(source).hexdigest() == OLD_IDENTITY_SHA, 'original_identity_pin')
    value = types.ModuleType('retained_identity21')
    value.__file__ = str(path)
    exec(compile(source, str(path), 'exec', dont_inherit=True), value.__dict__)
    return value


def engineering(binding, scope):
    return dict(schema_version='receiver_engineering_compatibility_v1', status='QUALIFIED',
        economic_execution=False, source_pins=scope['replacement_source_pins'],
        qualification_basis='EXISTING_SIGNED_CONSUMER_MIGRATION_ONLY_NOT_NEW_AUTHORITY',
        migration_manifest_path=binding['migration_manifest']['path'],
        migration_scope=binding['migration_scope'], independent_acceptance=False,
        new_allocation=False, refund=False, refill=False)


def validate_sources(old, base, scope):
    pins = scope['replacement_source_pins']
    require(len(pins) == 21 and set(pins) == set(base['source_pins'])
            and scope['original_source_pins'] == base['source_pins'], 'original_21_closure')
    for name in old.TRUSTED_UNCHANGED:
        require(pins[name] == base['source_pins'][name]
                == base['original_source_pins'][name]
                == old.AUTHORITY_PINS[name.replace('.', '_')], 'original_authority_changed')
    return pins


def artifact_binding(old, h, root, manifest):
    require(Path(__file__) == root / HERE / 'receiver_identity17.py', 'versioned_identity_path')
    result = {}
    for name in ARTIFACTS:
        rel = str(HERE / name)
        rows = [row for row in manifest.get('files', []) if row.get('path') == rel]
        require(len(rows) == 1, 'signed_adapter_artifact:' + name)
        row = rows[0]
        source = old.raw(root / rel, row['sha256'], 1048576)
        require(len(source) == row['bytes'], 'adapter_artifact_bytes:' + name)
        result[name] = dict(path=rel, sha256=row['sha256'])
    return result


def checked_template(h, root, policy, scope, template_ref):
    """Future policy opt-in is a new template, never a mutation of the old one."""
    require(template_ref != policy['template'], 'new_template_required')
    template = h.decode(h.checked_ref(root, template_ref))
    original = h.decode(h.checked_ref(root, policy['template']))
    expected = copy.deepcopy(original)
    expected['materializer']['dsl_source'] = scope['renderer_revision']['current_renderer']
    require(template == expected, 'template_only_renderer_change')
    h.checked_ref(root, template['materializer']['dsl_source'])
    return template


def authenticate(root, release_path, release_sha):
    """Pre-import authority checks; no unverified current/latest source execution."""
    root, release_path = Path(root), Path(release_path)
    require(root.is_absolute() and root.resolve() == root and root.is_dir(), 'physical_root')
    require(release_path == root / HERE / 'receiver-expression-binding.json', 'explicit_versioned_release')
    old = retained(root)
    base = old.release(root, root / old.RELEASE, old.RELEASE_SHA)
    h, original_adapter = old.original(root)
    binding = h.decode(old.raw(release_path, release_sha, 262144))
    require(set(binding) == {'schema_version', 'authority', 'policy', 'consumer_migration',
            'migration_manifest', 'migration_scope', 'original_publication', 'engineering',
            'successor_template'} and binding['schema_version'] == SCHEMA
            and binding['authority'] is False, 'binding_shape')
    os.environ['QF_ROOT'] = str(root)
    registry = old.authority_registry(root, base)
    original_acceptance = old.acceptance(root, base, registry)
    programs_raw = h.read(root / '09_configs/research_programs_v1.json')
    pointer = h.decode(programs_raw).get('development_supply') or {}
    require(pointer.get('enabled') is True
            and {k: pointer.get(k) for k in ('path', 'sha256')} == binding['policy']
            and pointer.get('consumer_migration') == binding['consumer_migration'], 'current_migration_pointer')
    policy = h.decode(h.checked_ref(root, binding['policy']))
    migration = h.decode(h.checked_ref(root, binding['consumer_migration']))
    require(set(migration) == {'schema_version', 'scope', 'acceptance'}
            and migration['schema_version'] == EXPRESSION, 'expression_migration_required')
    scope = h.decode(h.checked_ref(root, binding['migration_scope']))
    require(scope == migration['scope'] and scope['schema_version'] == EXPRESSION
            and scope['policy'] == binding['policy'] and scope['policy_id'] == policy['policy_id'], 'current_policy_scope')
    require(scope['effects'] == h.decode(h.checked_ref(root, base['migration_scope']))['effects'], 'no_resource_effect')
    pins = validate_sources(old, base, scope)
    accepted = h.decode(h.checked_ref(root, migration['acceptance']))
    require(set(accepted) == {'schema_version', 'signature', 'registry_readback'}
            and accepted['schema_version'] == 'research_supply_migration_acceptance_v1', 'migration_receipt_shape')
    require(Path(accepted['signature']['path']).parent == Path('15_hub_acceptance'), 'original_signature_path')
    sig = h.decode(h.checked_ref(root, accepted['signature']))
    manifest_path = root / binding['migration_manifest']['path']
    require(Path(sig['manifest_path']) == manifest_path
            and sig['manifest_sha256'] == binding['migration_manifest']['sha256'], 'explicit_signed_manifest')
    event = h.decode(h.checked_ref(root, accepted['registry_readback']))
    accepted_now = original_adapter._accepted(h, registry, root, manifest_path,
        root / accepted['signature']['path'], event['event_id'])
    require(accepted_now[0] == accepted['signature'] and h.decode(accepted_now[1]) == event,
            'exact_current_signed_receipt')
    manifest = h.decode(h.checked_ref(root, binding['migration_manifest']))
    require(manifest.get('consumer_migration_scope') == scope, 'signed_scope')
    artifacts = artifact_binding(old, h, root, manifest)
    expected = dict(schema_version='receiver_expression_compatibility_v1', namespace=str(HERE),
                    policy=binding['policy'], artifacts=artifacts, engineering=binding['engineering'],
                    successor_template=binding['successor_template'],
                    retained_source_pins=RETAINED_SOURCE_PINS, authority=False)
    require(manifest.get('receiver_expression_compatibility') == expected, 'signed_adapter_binding')
    for rel, pin in RETAINED_SOURCE_PINS.items():
        old.raw(root / rel, pin, 1048576)
    require(h.decode(h.checked_ref(root, binding['engineering'])) == engineering(binding, scope),
            'signed_engineering_projection')
    for name, pin in pins.items():
        old.raw(root / '10_scripts' / name, pin, 524288)
    publication_path = Path(binding['policy']['path']).parent / 'publication.json'
    require(binding['original_publication']['path'] == str(publication_path), 'publication_path')
    publication = h.decode(h.checked_ref(root, binding['original_publication']))
    require(publication['policy'] == binding['policy'], 'original_publication_policy')
    intent = h.decode(h.checked_ref(root, publication['intent']))
    require(intent['policy_reference'] == binding['policy'] and intent['policy'] == policy
            and publication['budget'] == policy['budget'], 'original_publication_budget')
    checked_template(h, root, policy, scope, binding['successor_template'])
    require(h.read(root / '09_configs/research_programs_v1.json') == programs_raw, 'pointer_changed')
    require(old.acceptance(root, base, registry) == original_acceptance, 'original_acceptance_changed')
    return dict(old=old, h=h, registry=registry, binding=binding, policy=policy, scope=scope,
                pins=pins, programs_raw=programs_raw, accepted=accepted_now)


def installed(root, release_path, release_sha):
    root = Path(root)
    context = authenticate(root, release_path, release_sha)
    old, h, pins = context['old'], context['h'], context['pins']
    if str(root / '10_scripts') not in sys.path:
        sys.path.insert(0, str(root / '10_scripts'))
    old.install_loader(root, pins)
    f = importlib.import_module('research_development_finite_allocation')
    require(set(pins) == f.REQUIRED_SOURCES, 'consumer_source_set')
    old.checked_loaded(root, pins)
    # Recheck loader provenance for the entire closure after import, not tags alone.
    old.install_loader(root, pins)
    require(f._LOADED_SOURCE_SHA == pins, 'finite_loaded_source_identity')
    actual_registry = importlib.import_module('canonical_delivery_registry')
    require(Path(actual_registry.ROOT) == root, 'loaded_registry_root')
    migration = importlib.import_module('research_supply_migration')
    require(migration.resolve(root, context['policy']) == context['scope'], 'native_migration_contract')
    require(migration.renderer_reference(root, context['policy'])
            == context['scope']['renderer_revision']['current_renderer'], 'accepted_renderer')
    f.verify_policy(root, context['policy'], h.decode(context['programs_raw']), for_admission=False)
    again = authenticate(root, release_path, release_sha)
    require(again['programs_raw'] == context['programs_raw'] and again['accepted'] == context['accepted'],
            'authentication_changed')
    return f, pins


def load(root, reference, name):
    old = retained(Path(root))
    h, _ = old.original(Path(root))
    h.checked_ref(Path(root), reference)
    return old.module(Path(root) / reference['path'], reference['sha256'], name)
