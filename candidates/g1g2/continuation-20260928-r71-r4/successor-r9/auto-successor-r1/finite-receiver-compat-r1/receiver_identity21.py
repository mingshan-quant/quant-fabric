"""Fixed 21-source receiver identity. Never signs, registers or selects versions."""
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys
import types

HERE_REL = Path("04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-receiver-compat-r1")
RELEASE = HERE_REL / 'intake-release21.json'
RELEASE_SHA = 'd2b5f95d241d5475df419d01ab2eef7282cf0d4e6a319b1da0747f29ff9ecdf0'
ORIGINAL_ADAPTER = Path('10_scripts/research_settlement_qualification.py')
ORIGINAL_ADAPTER_SHA = 'b6056a78d4fa1e6cae636c2c822988c844e657fd4302ac3947c39192caa16c3b'
ORIGINAL_HANDOFF = Path("04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/deploy-versioned-r1/qualification-integration-r1/handoff.py")
ORIGINAL_HANDOFF_SHA = 'e91d33b159c813524a82df299ad5e989d3030d41438c0fc911f1a3e748a246b9'
ADDED = {'research_consumer_bootstrap.py', 'research_supply_migration.py',
         'research_proposal_abstention.py', 'research_proposal_rejection.py'}
TRUSTED_UNCHANGED = {'active_root_contract.py', 'canonical_delivery_registry.py'}

def require(ok, reason):
    if not ok:
        raise ValueError('receiver21:' + reason)

def raw(path, pin, limit=8388608):
    path = Path(path)
    require(path.is_absolute() and path.resolve() == path and path.is_file()
            and path.stat().st_size <= limit, 'physical_bounded_source')
    value = path.read_bytes()
    require(len(value) <= limit and hashlib.sha256(value).hexdigest() == pin, 'source_hash:' + str(path))
    return value

def module(path, pin, name):
    value = types.ModuleType(name)
    value.__file__ = str(path)
    exec(compile(raw(path, pin), str(path), 'exec', dont_inherit=True), value.__dict__)
    return value

def original(root):
    return (module(root / ORIGINAL_HANDOFF, ORIGINAL_HANDOFF_SHA, 'original_readonly_handoff'),
            module(root / ORIGINAL_ADAPTER, ORIGINAL_ADAPTER_SHA, 'original_readonly_acceptance'))

def release(root, path, pin):
    require(root.is_absolute() and root.resolve() == root and root.is_dir(), 'physical_root')
    require(Path(path) == root / RELEASE and pin == RELEASE_SHA, 'fixed_release_only')
    h, _ = original(root)
    value = h.decode(raw(path, pin))
    require(set(value) == {'schema_version', 'authority', 'version', 'source_pins', 'original_source_pins',
                          'migration_manifest', 'migration_scope', 'engineering_qualification'}
            and value['schema_version'] == 'finite_receiver_intake_release21_v1'
            and value['version'] == 'finite-receiver-compat-r1-21-only'
            and value['authority'] is False, 'release_shape')
    pins, before = value['source_pins'], value['original_source_pins']
    require(len(pins) == 21 and len(before) == 17 and set(pins) - set(before) == ADDED
            and set(before) <= set(pins), 'fixed_21_closure')
    require(all(pins[n] == before[n] for n in TRUSTED_UNCHANGED), 'original_authority_sources')
    require(value['engineering_qualification']['path'] == str(HERE_REL / 'receiver-engineering21.json'),
            'fixed_engineering_qualification')
    return value

def engineering(value):
    return dict(schema_version='receiver_engineering_compatibility_v1', status='QUALIFIED',
                economic_execution=False, source_pins=value['source_pins'],
                qualification_basis='EXISTING_SIGNED_CONSUMER_MIGRATION_ONLY_NOT_NEW_AUTHORITY',
                migration_manifest=value['migration_manifest'], migration_scope=value['migration_scope'],
                independent_acceptance=False, new_allocation=False, refund=False, refill=False)

def acceptance(root, value, registry):
    """Original authority verifier, with no dependency on the fixed-17 installed()."""
    h, adapter = original(root)
    manifest_raw = h.checked_ref(root, value['migration_manifest'])
    scope = h.decode(h.checked_ref(root, value['migration_scope']))
    manifest = h.decode(manifest_raw)
    require(manifest.get('consumer_migration_scope') == scope
            and scope['replacement_source_pins'] == value['source_pins']
            and scope['original_source_pins'] == value['original_source_pins'], 'signed_migration_closure')
    effects = scope['effects']
    require(effects == dict(automatic_economic_retry=False, economic_promotion=False,
        historical_negative_interpretation='verified_null_execution_abstention_v1',
        new_allocation=False, original_policy_unchanged=True,
        original_requests_and_decisions_unchanged=True, refill=False, refund=False), 'migration_effects')
    proof = h.decode(h.checked_ref(root, value['engineering_qualification']))
    require(proof == engineering(value), 'engineering_projection')
    require(Path(registry.ROOT) == root, 'original_signature_root')
    return adapter._accepted(h, registry, root, root / value['migration_manifest']['path'])

def install_loader(root, pins):
    # The loader is pinned inside the exact closure. Check every file before exec.
    for name, pin in pins.items():
        require(Path(name).name == name and name.endswith('.py') and name[:-3].isidentifier(), 'source_name')
        raw(root / '10_scripts' / name, pin, 524288)
    loaded = {n for n in pins if n[:-3] in sys.modules}
    for name in loaded:
        value = sys.modules[name[:-3]]
        require(Path(getattr(value, '__file__', '')) == root / '10_scripts' / name
                and getattr(value, '_QF_VERIFIED_SOURCE_SHA', None) == pins[name], 'loaded_source:' + name)
        loader = getattr(value, '__loader__', None)
        require(getattr(loader, 'path', None) == root / '10_scripts' / name
                and getattr(loader, 'pin', None) == pins[name]
                and getattr(getattr(loader, 'exec_module', None), '__code__', None) is not None
                and loader.exec_module.__code__.co_filename == str(root / '10_scripts/research_consumer_bootstrap.py'),
                'checked_loader_missing:' + name)
    if loaded:
        # Partial closures are valid only with the SAME checked finder already active.
        require(any(getattr(f, 'root', None) == root and getattr(f, 'pins', None) == pins
                    and f.__class__.__name__ == 'VerifiedFinder'
                    and getattr(getattr(f, 'find_spec', None), '__code__', None) is not None
                    and f.find_spec.__code__.co_filename == str(root / '10_scripts/research_consumer_bootstrap.py')
                    for f in sys.meta_path),
                'checked_finder_missing')
        return
    bootstrap = module(root / '10_scripts/research_consumer_bootstrap.py',
                       pins['research_consumer_bootstrap.py'], 'fixed_receiver_bootstrap21')
    bootstrap.install(root, pins)

def checked_loaded(root, pins):
    for name, pin in pins.items():
        value = importlib.import_module(name[:-3])
        require(Path(value.__file__) == root / '10_scripts' / name
                and getattr(value, '_QF_VERIFIED_SOURCE_SHA', None) == pin, 'loaded_source:' + name)
        raw(root / '10_scripts' / name, pin, 524288)

def installed(root, release_path, release_sha):
    root = Path(root)
    value = release(root, release_path, release_sha)
    pins = value['source_pins']
    os.environ['QF_ROOT'] = str(root)
    install_loader(root, pins)
    # Only unchanged, hash-checked authority code executes before acceptance.
    registry = importlib.import_module('canonical_delivery_registry')
    accepted = acceptance(root, value, registry)
    F = importlib.import_module('research_development_finite_allocation')
    require(set(pins) == F.REQUIRED_SOURCES, 'consumer_source_set')
    checked_loaded(root, pins)
    require(F._LOADED_SOURCE_SHA == pins, 'finite_loaded_source_identity')
    require(acceptance(root, value, registry) == accepted, 'migration_acceptance_changed')
    return F, pins

def historical_acceptance(root, manifest_path, signature_path, event_id):
    """Read-only original signed-manifest/event authentication, never registration."""
    root = Path(root)
    value = release(root, root / RELEASE, RELEASE_SHA)
    os.environ['QF_ROOT'] = str(root)
    install_loader(root, value['source_pins'])
    registry = importlib.import_module('canonical_delivery_registry')
    h, adapter = original(root)
    return adapter._accepted(h, registry, root, Path(manifest_path), Path(signature_path), event_id)
