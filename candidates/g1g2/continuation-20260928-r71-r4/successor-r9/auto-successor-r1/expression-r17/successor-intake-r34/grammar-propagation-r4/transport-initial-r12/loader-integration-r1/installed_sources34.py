"""Candidate: authenticate an explicit accepted installed source closure only.

Source acceptance is not acceptance of this candidate or of a new policy.
The old policy migration resolver remains responsible for that old policy.
"""
import hashlib
import importlib
from pathlib import Path
import sys
import types

ROOT = Path('/opt/quant-fabric')
BASE = ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/'
        'r71-integration/auto-successor-r1/')
ORIGINAL_IDENTITY = BASE + 'finite-migration-r13/receiver-compat/receiver_identity21.py'
ORIGINAL_IDENTITY_SHA = 'f6f23b0c188b51298848a94823890efd3d7ffc90cae4047e7bbc4723b9fb3d70'
BOOTSTRAP_SHA = '38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b'
ORIGINAL_AUTHORITY = {
    'active_root_contract.py': 'd6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68',
    'canonical_delivery_registry.py': 'e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff',
}


def require(ok, reason):
    if not ok:
        raise ValueError('installed_sources34:' + reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def bounded(root, relative, pin=None, limit=2097152):
    relative = Path(relative)
    require(not relative.is_absolute() and '..' not in relative.parts,
            'reference_scope')
    path = root / relative
    require(path.resolve() == path and path.is_file() and path.stat().st_size <= limit,
            'physical_source:' + str(relative))
    with path.open('rb') as stream:
        raw = stream.read(limit + 1)
    require(len(raw) <= limit and (pin is None or digest(raw) == pin),
            'source_hash:' + str(relative))
    return raw


def checked_module(root, relative, pin, name):
    path = root / relative
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(bounded(root, relative, pin), str(path), 'exec', dont_inherit=True),
         module.__dict__)
    return module


def source_scope(manifest, manifest_bytes, expected_sha):
    require(isinstance(expected_sha, str) and len(expected_sha) == 64
            and all(c in '0123456789abcdef' for c in expected_sha)
            and digest(manifest_bytes) == expected_sha, 'exact_source_manifest')
    require(manifest.get('registry_role') == 'CURRENT_FROZEN_DELIVERY', 'source_role')
    scope = manifest['consumer_migration_scope']
    pins = scope['replacement_source_pins']
    previous = scope['original_source_pins']
    require(type(pins) is dict and len(pins) == 24, 'exact_source24_closure')
    require(type(previous) is dict and set(previous) <= set(pins), 'signed_previous_source_scope')
    require(all(Path(name).name == name and name.endswith('.py')
                and name[:-3].isidentifier() and type(pin) is str and len(pin) == 64
                and all(c in '0123456789abcdef' for c in pin)
                for name, pin in pins.items()), 'source_names_and_pins')
    require(all(pins.get(name) == pin for name, pin in ORIGINAL_AUTHORITY.items()),
            'original_authority_unchanged')
    require(pins.get('research_consumer_bootstrap.py') == BOOTSTRAP_SHA,
            'original_verified_loader')
    entries = manifest['files']
    require(type(entries) is list and len(entries) <= 128, 'manifest_file_bound')
    for name, pin in pins.items():
        matches = [row for row in entries if row.get('path') == '10_scripts/' + name]
        # This repair reuses earlier signed changes. The signature authenticates
        # the complete replacement closure, not only this repair's file list.
        # Every live source is separately hash-checked by installed() below.
        if matches:
            require(len(matches) == 1 and matches[0].get('sha256') == pin,
                    'signed_source_entry:' + name)
    owners = manifest['consumer_owner_scope']
    require(owners.get('schema_version') == 'research_consumer_owner_scope_v1'
            and type(owners.get('import_modules')) is dict,
            'signed_owner_scope')
    return pins, owners


def install_source_loader(identity, bootstrap, root, pins, owners):
    """Reuse only this already checked closure; never evict or reload modules."""
    protected = {name[:-3] for name in pins} | set(owners)
    for finder in sys.meta_path:
        if finder.__class__.__name__ != 'VerifiedFinder':
            continue
        offered = {name[:-3] for name in getattr(finder, 'pins', {})}
        offered.update(getattr(finder, 'owners', {}))
        if protected & offered:
            require(getattr(finder, 'root', None) == root
                    and getattr(finder, 'pins', None) == pins
                    and getattr(finder, 'owners', None) == owners
                    and getattr(getattr(finder, 'find_spec', None), '__code__', None) is not None
                    and finder.find_spec.__code__.co_filename
                        == str(root / '10_scripts/research_consumer_bootstrap.py'),
                    'conflicting_source_finder')
    if not any(name[:-3] in sys.modules for name in pins):
        return bootstrap.install(root, pins, owners)
    # The unchanged original gate rechecks all bytes, each loaded module's
    # loader and marker, and the active exact-root/exact-pin VerifiedFinder.
    identity.install_loader(root, pins)
    finders = [finder for finder in sys.meta_path
               if getattr(finder, 'root', None) == root
               and getattr(finder, 'pins', None) == pins
               and getattr(finder, 'owners', None) == owners
               and finder.__class__.__name__ == 'VerifiedFinder'
               and getattr(getattr(finder, 'find_spec', None), '__code__', None) is not None
               and finder.find_spec.__code__.co_filename
                   == str(root / '10_scripts/research_consumer_bootstrap.py')]
    require(len(finders) == 1, 'exact_owner_finder')
    for name, ref in owners.items():
        require(name in {'main', 'uvicorn'}, 'owner_module')
        path = Path(ref['path'])
        require(root in path.parents, 'owner_path')
        bootstrap.checked(path, ref['sha256'], 1048576)
        if name in sys.modules:
            value = sys.modules[name]
            loader = getattr(value, '__loader__', None)
            require(Path(getattr(value, '__file__', '')) == path
                    and getattr(value, '_QF_VERIFIED_SOURCE_SHA', None) == ref['sha256']
                    and getattr(loader, 'path', None) == path
                    and getattr(loader, 'pin', None) == ref['sha256']
                    and getattr(getattr(loader, 'exec_module', None), '__code__', None) is not None
                    and loader.exec_module.__code__.co_filename
                        == str(root / '10_scripts/research_consumer_bootstrap.py'),
                    'checked_owner_loader:' + name)
    return finders[0]


def installed(root, manifest_path, manifest_sha):
    """Return the real F module and SOURCE-only provenance, not a policy grant.

    The original unchanged signature/Root verifier reads the existing accepted
    source manifest. No installed()/release() call through the legacy21 gate,
    no M.resolve(old_policy), and no fabricated VerifiedFinder tags are used.
    """
    root = Path(root)
    require(root == ROOT and root.resolve() == root, 'actual_root_only')
    manifest_path = Path(manifest_path)
    require(manifest_path.is_relative_to(root / '04_reports')
            and manifest_path.resolve() == manifest_path, 'accepted_report_manifest_scope')
    source_manifest = str(manifest_path.relative_to(root))
    identity = checked_module(root, ORIGINAL_IDENTITY, ORIGINAL_IDENTITY_SHA,
                              '_source24_original_authority_reader')
    h, accepted_reader = identity.original(root)
    source_bytes = bounded(root, source_manifest, manifest_sha)
    manifest = h.decode(source_bytes)
    # This original function loads only the two unchanged authority modules.
    registry = identity.authority_registry(root, {'original_source_pins': ORIGINAL_AUTHORITY})
    ledger = root / '14_ledgers/canonical_delivery_registry.jsonl'
    require(ledger.resolve() == ledger and ledger.is_file()
            and ledger.stat().st_size <= 16777216, 'signature_ledger_bound')
    signature, event_raw = accepted_reader._accepted(h, registry, root, manifest_path)
    signed = h.decode(h.checked_ref(root, signature))
    require(signed['active_root_sha256'] == registry.root_sha256(), 'active_root_binding')
    pins, owners = source_scope(manifest, source_bytes, manifest_sha)
    for name, pin in pins.items():
        bounded(root, '10_scripts/' + name, pin, 524288)
    bootstrap = checked_module(root, '10_scripts/research_consumer_bootstrap.py',
                               BOOTSTRAP_SHA, '_source24_original_bootstrap')
    sys.path.insert(0, str(root / '10_scripts'))
    sys.path.insert(0, str(root / '06_services/cloud-hub-api'))
    install_source_loader(identity, bootstrap, root, pins, owners['import_modules'])
    F = importlib.import_module('research_development_finite_allocation')
    require(set(pins) == F.REQUIRED_SOURCES and F._LOADED_SOURCE_SHA == pins,
            'finite_exact_loaded_source_identity')
    identity.checked_loaded(root, pins)
    require(accepted_reader._accepted(h, registry, root, manifest_path)
            == (signature, event_raw)
            and bounded(root, source_manifest, manifest_sha) == source_bytes,
            'source_acceptance_changed')
    return F, provenance(source_manifest, manifest_sha, signature, event_raw, registry, h, pins)


def provenance(source_manifest, manifest_sha, signature, event_raw, registry, h, pins):
    return {
        'schema_version': 'installed_source_closure34_readback_v1',
        'source_manifest': {'path': source_manifest, 'sha256': manifest_sha},
        'signature': signature,
        'registry_event_id': h.decode(event_raw)['event_id'],
        'registry_event_sha256': digest(event_raw),
        'active_root_sha256': registry.root_sha256(),
        'source_pins': pins,
        'policy_epoch_used_for_source_identity': False,
        'candidate_independently_accepted': False,
        'new_allocation': False,
        'resource_reset': False,
        'registered': False,
        'remaining_gate': 'Candidate receiver/qualifier qualification and original F policy qualification remain mandatory.',
    }


def recheck(root, proof):
    """Revalidate the already checked closure without reinstalling its finder."""
    root = Path(root)
    require(root == ROOT and root.resolve() == root, 'actual_root_only')
    source = proof['source_manifest']
    require(set(source) == {'path', 'sha256'}
            and Path(source['path']).parts[0] == '04_reports', 'source_manifest_reference')
    identity = checked_module(root, ORIGINAL_IDENTITY, ORIGINAL_IDENTITY_SHA,
                              '_source34_original_authority_recheck')
    h, accepted_reader = identity.original(root)
    manifest_bytes = bounded(root, source['path'], source['sha256'])
    pins, _ = source_scope(h.decode(manifest_bytes), manifest_bytes, source['sha256'])
    registry = identity.authority_registry(root, {'original_source_pins': ORIGINAL_AUTHORITY})
    ledger = root / '14_ledgers/canonical_delivery_registry.jsonl'
    require(ledger.resolve() == ledger and ledger.is_file()
            and ledger.stat().st_size <= 16777216, 'signature_ledger_bound')
    signature, event_raw = accepted_reader._accepted(h, registry, root, root / source['path'])
    require(h.decode(h.checked_ref(root, signature))['active_root_sha256'] == registry.root_sha256(),
            'active_root_binding')
    require('research_development_finite_allocation' in sys.modules,
            'recheck_requires_previously_installed_closure')
    # The original method verifies existing finder/loader identity and returns
    # without reinstalling when the checked closure is already present.
    identity.install_loader(root, pins)
    identity.checked_loaded(root, pins)
    F = sys.modules['research_development_finite_allocation']
    require(set(pins) == F.REQUIRED_SOURCES and F._LOADED_SOURCE_SHA == pins,
            'finite_exact_loaded_source_identity')
    current = provenance(source['path'], source['sha256'], signature, event_raw, registry, h, pins)
    require(proof == current and bounded(root, source['path'], source['sha256']) == manifest_bytes
            and accepted_reader._accepted(h, registry, root, root / source['path'])
            == (signature, event_raw), 'source_acceptance_changed')
    return current


if __name__ == '__main__':
    import argparse
    import json
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--manifest-sha256', required=True)
    args = parser.parse_args()
    _, value = installed(args.root, args.manifest, args.manifest_sha256)
    print(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False))
