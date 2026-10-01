"""Fixed 21-source receiver identity. Never signs, registers or selects versions."""
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys
import types

HERE_REL = Path("04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r5/receiver-compat")
RELEASE = HERE_REL / 'intake-release21.json'
RELEASE_SHA = 'c3f3ef21aedaa0fedbb8ba7c796647bbabb6cb8cd1408c84c7055cf4ab9013b3'
ORIGINAL_ADAPTER = Path('10_scripts/research_settlement_qualification.py')
ORIGINAL_ADAPTER_SHA = 'b6056a78d4fa1e6cae636c2c822988c844e657fd4302ac3947c39192caa16c3b'
ORIGINAL_HANDOFF = Path("04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/deploy-versioned-r1/qualification-integration-r1/handoff.py")
ORIGINAL_HANDOFF_SHA = 'e91d33b159c813524a82df299ad5e989d3030d41438c0fc911f1a3e748a246b9'
ADDED = {'research_consumer_bootstrap.py', 'research_supply_migration.py',
         'research_proposal_abstention.py', 'research_proposal_rejection.py'}
TRUSTED_UNCHANGED = {'active_root_contract.py', 'canonical_delivery_registry.py'}
AUTHORITY_PINS = dict(active_root_contract_py='d6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68',
                      canonical_delivery_registry_py='e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff')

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
                          'migration_manifest_path', 'migration_scope', 'engineering_qualification'}
            and value['schema_version'] == 'finite_receiver_intake_release21_v1'
            and value['version'] == 'finite-receiver-compat-r1-21-only'
            and value['authority'] is False, 'release_shape')
    pins, before = value['source_pins'], value['original_source_pins']
    require(len(pins) == 21 and len(before) == 17 and set(pins) - set(before) == ADDED
            and set(before) <= set(pins), 'fixed_21_closure')
    require(all(pins[n] == before[n] for n in TRUSTED_UNCHANGED), 'original_authority_sources')
    require(all(before[n] == AUTHORITY_PINS[n.replace('.','_')] for n in TRUSTED_UNCHANGED),
            'original_authority_pin_changed')
    require(value['engineering_qualification']['path'] == str(HERE_REL / 'receiver-engineering21.json'),
            'fixed_engineering_qualification')
    return value

def engineering(value):
    return dict(schema_version='receiver_engineering_compatibility_v1', status='QUALIFIED',
                economic_execution=False, source_pins=value['source_pins'],
                qualification_basis='EXISTING_SIGNED_CONSUMER_MIGRATION_ONLY_NOT_NEW_AUTHORITY',
                migration_manifest_path=value['migration_manifest_path'], migration_scope=value['migration_scope'],
                independent_acceptance=False, new_allocation=False, refund=False, refill=False)

def acceptance(root, value, registry):
    """Original authority verifier, with no dependency on the fixed-17 installed()."""
    h, adapter = original(root)
    path = Path(value['migration_manifest_path'])
    require(not path.is_absolute() and '..' not in path.parts and path.parts[0] == '04_reports'
            and path.name == 'manifest.json', 'fixed_manifest_path')
    accepted = adapter._accepted(h, registry, root, root / path)
    manifest_raw = h.read(root / path)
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
    names = ('receiver_identity21.py', 'prepare_native_intake21.py', 'handoff21.py',
             'qualification_adapter21.py', 'receiver_runner21.py', 'intake-release21.json',
             'receiver-engineering21.json', 'receiver-config21.template.json')
    refs = {}
    entries = manifest.get('files', [])
    for name in names:
        rel = str(HERE_REL / name)
        rows = [row for row in entries if row.get('path') == rel]
        require(len(rows) == 1, 'signed_receiver_artifact:' + name)
        row = rows[0]
        source = raw(root / rel, row['sha256'])
        require(len(source) == row['bytes'], 'signed_receiver_bytes:' + name)
        refs[name] = dict(path=rel, sha256=row['sha256'])
    expected = dict(schema_version='finite_receiver_compatibility_binding_v1',
                    namespace=str(HERE_REL), migration_manifest_path=str(path),
                    migration_scope=value['migration_scope'], artifacts=refs,
                    config_resolution='EXACT_SIGNED_MANIFEST_SHA256_ONLY_NO_OTHER_FIELD_CHANGE',
                    authority=False, refund=False, refill=False, new_allocation=False)
    require(manifest.get('receiver_compatibility') == expected, 'signed_receiver_semantic_binding')
    require(adapter._accepted(h, registry, root, root / path) == accepted, 'acceptance_changed')
    return accepted

def authority_registry(root, value):
    """Load only original unchanged authority bytes, not the 21-source consumers."""
    import builtins
    pins = value['original_source_pins']
    active = module(root / '10_scripts/active_root_contract.py',
                    pins['active_root_contract.py'], 'original_active_root_reader')
    path = root / '10_scripts/canonical_delivery_registry.py'
    source = raw(path, pins['canonical_delivery_registry.py'])
    registry = types.ModuleType('original_registry_authentication_only')
    registry.__file__ = str(path)
    def original_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == 'active_root_contract' and level == 0:
            return active
        return builtins.__import__(name, globals, locals, fromlist, level)
    registry.__dict__['__builtins__'] = dict(vars(builtins), __import__=original_import)
    exec(compile(source, str(path), 'exec', dont_inherit=True), registry.__dict__)
    require(Path(registry.ROOT) == root, 'original_signature_root')
    return registry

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
    registry = authority_registry(root, value)
    accepted = acceptance(root, value, registry)
    install_loader(root, pins)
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
    registry = authority_registry(root, value)
    h, adapter = original(root)
    return adapter._accepted(h, registry, root, Path(manifest_path), Path(signature_path), event_id)
