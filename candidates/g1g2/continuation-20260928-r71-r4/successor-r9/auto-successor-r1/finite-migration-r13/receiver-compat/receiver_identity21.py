"""Fixed 21-source receiver identity. Never signs, registers or selects versions."""
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys
import types

HERE_REL = Path("04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r13/receiver-compat")
RELEASE = HERE_REL / 'intake-release21.json'
RELEASE_SHA = '5b4ac5351ebe862daf06d312aa386c865d4d1d476e3a3bed1a6460201ad02770'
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
                    config_semantics={'schema_version': 'receiver_same_policy_resume_v1', 'reason': 'REGISTERED_SAME_POLICY_RESUME_NOT_NEW_AUTHORITY', 'policy': {'path': '11_packages/research_supply/economic-loop-c01-finite-governed-successor-09/policy.json', 'sha256': '28fee3b13f25dffd039c37ae17c88254c133ca2ea0f4c4b472b6d1a1cda38103'}, 'eligible_predecessors_before': [{'path': '11_packages/research_supply/economic-loop-c01-finite-governed-successor-08/policy.json', 'sha256': '54946bf5cee42543d93c1f71ae20a359c6e8c0ef4d7d9608a876e5ed2a7b3809'}], 'eligible_predecessors_after': [{'path': '11_packages/research_supply/economic-loop-c01-finite-governed-successor-08/policy.json', 'sha256': '54946bf5cee42543d93c1f71ae20a359c6e8c0ef4d7d9608a876e5ed2a7b3809'}, {'path': '11_packages/research_supply/economic-loop-c01-finite-governed-successor-09/policy.json', 'sha256': '28fee3b13f25dffd039c37ae17c88254c133ca2ea0f4c4b472b6d1a1cda38103'}], 'config_before_sha256': 'ac41a2b743b23b5d1936ea9411754da7789ef7380517a613278ef7511e4ebd6f', 'preserved_config_sha256': '6b07e0cae4d250b184a1c4253f9ec8c4e23131d4989652fdb848d5380b479fc1', 'pinned_inputs_before': [{'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/RESEARCH_FEEDBACK.md', 'sha256': '45e05631e60c81aa485cdb445af25aac420288c6ca8c622d573fe6e825c43e0d'}, {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/evidence-index.json', 'sha256': 'c6f9a9a6962ebf2a7ca9372d517ea4cb38a5845fb8edbfbc67307d92546a57a7'}, {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/allocation-integration-r1/prepare_native_intake.py', 'sha256': 'c4bce2b00bb51e1b237882a42987a77b4b08bad4554b55e93081bcba3803d01a'}, {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/allocation-integration-r1/intake-release.json', 'sha256': 'f0fbe70567c8aa2806a577a6d6c0a4cd3e09cd47f9a3a558bbeebd46f8f70dfa'}, {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/installed-finite-intake-r1/invocation.json', 'sha256': 'f812cc18b7e5ef658825e3aa2c684f05629217f48379286b8baaa16f520f785f'}, {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/deploy-versioned-r1/qualification-integration-r1/r6-invocation.json', 'sha256': '449099b03d2efd49958b1b2fb2a0229e06b898da7b17dc58afca76cb0bf82abf'}, {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/deploy-versioned-r1/qualification-integration-r1/runs/main-r9-accept-20260929-01/manifest.json', 'sha256': 'a8b68443c117d7156176ab04125b38e4475b767b62a637bc0777e9f6c73c85b2'}, {'path': '10_scripts/research_settlement_qualification.py', 'sha256': 'b6056a78d4fa1e6cae636c2c822988c844e657fd4302ac3947c39192caa16c3b'}, {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/settlement_relay.py', 'sha256': '2012c7b0eacfd8aae34e2c3f07d35f1ec22708ed049afdacac52eb4965e5c52b'}, {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/settlement_runner.py', 'sha256': '8f9a714aec271df1d85066bd0e34fb2a70e3b2b017014c25248eb201db459192'}, {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/qualification_adapter.py', 'sha256': 'b6056a78d4fa1e6cae636c2c822988c844e657fd4302ac3947c39192caa16c3b'}, {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/RECEIVED.md', 'sha256': 'ad833bc90c05879a5a3b1c53ed99d0e48d5560533f041cea1db7060f5c7671a9'}, {'path': '10_scripts/research_settlement_runner_r1.py', 'sha256': '6265922e0a330e04c1641d9a47dd61368a531436a41c45dfbcbea68286e34d6f'}, {'path': '10_scripts/research_settlement_choices_contract.py', 'sha256': '9c7f6494c526366837524c1916638fca2711bf4563a925cb84e083e46d3d8412'}, {'path': '10_scripts/research_settlement_relay.py', 'sha256': '47005ecde50b2eea10798ad09f6595f6b63c90967a33649dfd2ce724d26e74d5'}], 'engineering_reuse': {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/deploy-versioned-r1/qualification-integration-r1/runs/main-r9-accept-20260929-01/manifest.json', 'sha256': 'a8b68443c117d7156176ab04125b38e4475b767b62a637bc0777e9f6c73c85b2'}, 'prerequisite': 'MAIN_ORIGINAL_F_VALIDATE_PLAN_AND_CURRENT09_AUTHENTICATION', 'allocation_authority_changed': False, 'event_history_changed': False, 'consumed_claims_changed': False},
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
