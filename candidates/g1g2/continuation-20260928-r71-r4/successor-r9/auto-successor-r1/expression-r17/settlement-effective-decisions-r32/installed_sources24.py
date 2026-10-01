"""Candidate: authenticate installed source bytes, never allocate or register.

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
SOURCE_MANIFEST = BASE + 'expression-r17/reviewed-terminal-r31/review/manifest.json'
SOURCE_MANIFEST_SHA = '7c6c178fd62d0c89bad3e98670bc4d3eea0f9e8c6cc80253e18afdb7ae0d415f'
BOOTSTRAP_SHA = '38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b'
ORIGINAL_AUTHORITY = {
    'active_root_contract.py': 'd6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68',
    'canonical_delivery_registry.py': 'e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff',
}


def require(ok, reason):
    if not ok:
        raise ValueError('installed_sources24:' + reason)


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


def source_scope(manifest, manifest_bytes):
    require(digest(manifest_bytes) == SOURCE_MANIFEST_SHA, 'fixed_source_manifest')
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


def installed(root=ROOT):
    """Return the real F module and SOURCE-only provenance, not a policy grant.

    The original unchanged signature/Root verifier reads the existing accepted
    source manifest. No installed()/release() call through the legacy21 gate,
    no M.resolve(old_policy), and no fabricated VerifiedFinder tags are used.
    """
    root = Path(root)
    require(root == ROOT and root.resolve() == root, 'actual_root_only')
    identity = checked_module(root, ORIGINAL_IDENTITY, ORIGINAL_IDENTITY_SHA,
                              '_source24_original_authority_reader')
    h, accepted_reader = identity.original(root)
    source_bytes = bounded(root, SOURCE_MANIFEST, SOURCE_MANIFEST_SHA)
    manifest = h.decode(source_bytes)
    # This original function loads only the two unchanged authority modules.
    registry = identity.authority_registry(root, {'original_source_pins': ORIGINAL_AUTHORITY})
    ledger = root / '14_ledgers/canonical_delivery_registry.jsonl'
    require(ledger.resolve() == ledger and ledger.is_file()
            and ledger.stat().st_size <= 16777216, 'signature_ledger_bound')
    signature, event_raw = accepted_reader._accepted(h, registry, root, root / SOURCE_MANIFEST)
    signed = h.decode(h.checked_ref(root, signature))
    require(signed['active_root_sha256'] == registry.root_sha256(), 'active_root_binding')
    pins, owners = source_scope(manifest, source_bytes)
    for name, pin in pins.items():
        bounded(root, '10_scripts/' + name, pin, 524288)
    bootstrap = checked_module(root, '10_scripts/research_consumer_bootstrap.py',
                               BOOTSTRAP_SHA, '_source24_original_bootstrap')
    sys.path.insert(0, str(root / '10_scripts'))
    sys.path.insert(0, str(root / '06_services/cloud-hub-api'))
    bootstrap.install(root, pins, owners['import_modules'])
    F = importlib.import_module('research_development_finite_allocation')
    require(set(pins) == F.REQUIRED_SOURCES and F._LOADED_SOURCE_SHA == pins,
            'finite_exact_loaded_source_identity')
    identity.checked_loaded(root, pins)
    require(accepted_reader._accepted(h, registry, root, root / SOURCE_MANIFEST)
            == (signature, event_raw), 'source_acceptance_changed')
    proof = {
        'schema_version': 'installed_source24_candidate_readback_v1',
        'source_manifest': {'path': SOURCE_MANIFEST, 'sha256': SOURCE_MANIFEST_SHA},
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
    return F, proof


if __name__ == '__main__':
    import json
    # Use an existing read-only audit fence in the parent probe for runtime proof.
    _, value = installed()
    print(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False))
