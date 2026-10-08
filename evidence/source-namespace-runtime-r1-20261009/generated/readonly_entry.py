"""Fixed read-only cost history entry. Render BINDING_SHA before custody.

No project import before closure preparation and real acceptance verification.
No dispatch, installation, signature, queue or economic permission interface.
Run in a fresh, externally protected process; Python checks are not an OS sandbox.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import time

ROOT = Path('/opt/quant-fabric')
DEST = ROOT / '04_reports/freqtrade-upgrade-capacity-20261007/cost-source-namespace-r3'
BINDING_SHA = '799910101bb14b7db251e0fabb2bbb44ec607a83c9cd2316adf4b73e8f786d46'
MIGRATION_SHA = '92e730c5e987ed7067de3154c818f4ba92419ce7738b5c90e34dd1083965fa00'
READ_SNAPSHOTS = None


def require(ok, message):
    if not ok:
        raise ValueError('readonly_cost_entry:' + message)


def decode(raw):
    def pairs(items):
        out = {}
        for key, val in items:
            require(key not in out, 'duplicate_json_key')
            out[key] = val
        return out
    def nonfinite(_):
        raise ValueError('readonly_cost_entry:nonfinite_json')
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=nonfinite)


def state(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_mode)


def read(path, limit=524288, expected=None):
    path = Path(path)
    require(path.is_absolute() and path.resolve(strict=True) == path, 'physical_path')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= limit, 'plain_file_bound')
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            raw = stream.read(limit + 1)
        require(len(raw) <= limit and state(before) == state(os.fstat(fd)) == state(path.stat()), 'file_changed')
        require(expected is None or hashlib.sha256(raw).hexdigest() == expected, 'file_pin')
        if READ_SNAPSHOTS is not None:
            observed = (state(before), hashlib.sha256(raw).hexdigest(), limit)
            require(path not in READ_SNAPSHOTS or READ_SNAPSHOTS[path] == observed, 'earlier_read_changed')
            READ_SNAPSHOTS[path] = observed
        return raw
    finally:
        os.close(fd)


def close_reads():
    for path, (before, digest, limit) in tuple(READ_SNAPSHOTS.items()):
        read(path, limit=limit, expected=digest)
        require(state(path.stat()) == before, 'earlier_read_changed')


def ref(value):
    require(type(value) is dict and set(value) <= {'path', 'sha256', 'bytes'}
            and {'path', 'sha256'} <= set(value), 'reference_shape')
    p = PurePosixPath(value['path'])
    require(not p.is_absolute() and str(p) == value['path'] and p.parts
            and all(x not in {'.', '..'} for x in p.parts) and '\\' not in value['path'], 'reference_path')
    require(type(value['sha256']) is str and re.fullmatch('[0-9a-f]{64}', value['sha256']), 'reference_pin')
    raw = read(ROOT / p, expected=value['sha256'])
    require('bytes' not in value or type(value['bytes']) is int and len(raw) == value['bytes'], 'reference_bytes')
    return decode(raw)


def run(task_id):
    global READ_SNAPSHOTS
    require(READ_SNAPSHOTS is None, 'fresh_process_one_call_only')
    READ_SNAPSHOTS = {}
    require(type(task_id) is str and re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', task_id), 'task_id')
    require(ROOT.resolve(strict=True) == ROOT and Path(__file__) == DEST / 'readonly_entry.py', 'actual_entry_path')
    binding = decode(read(DEST / 'readonly_binding.json', expected=BINDING_SHA))
    require(set(binding) == {'schema', 'root', 'source_root', 'scope', 'base_migration', 'policy', 'active_root'}
            and binding['schema'] == 'qf_readonly_cost_binding_v1'
            and binding['root'] == str(ROOT) and binding['source_root'] == str(DEST / 'source'), 'binding_shape')
    # This release is qualified against these actual Root bytes, not a new Root.
    for item in binding['active_root']:
        raw = read(ROOT / item['path'], expected=item['sha256'])
        require(len(raw) == item['bytes'], 'active_root_bytes')
    base = ref(binding['base_migration'])
    policy = ref(binding['policy'])
    scope = binding['scope']
    require(scope['source_root'] == str(DEST / 'source') and scope['base_migration'] == binding['base_migration']
            and scope['loader'] == {'path': str((DEST / 'source/research_supply_migration.py').relative_to(ROOT)),
                                    'sha256': MIGRATION_SHA}, 'scope_binding')
    pointer_raw = read(ROOT / '09_configs/research_programs_v1.json')
    pointer = decode(pointer_raw).get('development_supply')
    require(type(pointer) is dict and pointer.get('enabled') is True
            and pointer.get('consumer_migration') == binding['base_migration']
            and 'consumer_source_namespace' in pointer, 'namespace_not_activated')
    wrapper = ref(pointer['consumer_source_namespace'])
    require(wrapper.get('scope') == scope, 'activated_scope_mismatch')
    source = ROOT / scope['loader']['path']
    raw = read(source, expected=MIGRATION_SHA)
    spec = importlib.util.spec_from_file_location('fixed_readonly_constructor', source)
    constructor = importlib.util.module_from_spec(spec)
    # Execute the exact observed bytes, not a second loader read.
    exec(compile(raw, str(source), 'exec', dont_inherit=True), constructor.__dict__)
    original_modules = set(sys.modules)
    finder = constructor.prepare_namespace_loader(ROOT, policy, base['scope'], binding['base_migration'], scope)
    try:
        # Reconsume genuine old and new signatures before any actor imports.
        actual_scope = constructor.source_namespace(ROOT, policy, base['scope'], recheck_base=True)
        require(actual_scope == scope, 'signed_scope_binding')
        acceptance = ref(wrapper['acceptance'])
        signature = ref(acceptance['signature'])
        manifest = ref({'path': str(Path(signature['manifest_path']).relative_to(ROOT)),
                        'sha256': signature['manifest_sha256']})
        entry_raw = read(DEST / 'readonly_entry.py')
        entry_ref = {'path': str((DEST / 'readonly_entry.py').relative_to(ROOT)),
                     'sha256': hashlib.sha256(entry_raw).hexdigest()}
        owner_raw = read(DEST / 'source-control/owner_scope.json')
        owner = decode(owner_raw)
        require(owner == {'schema_version': 'research_consumer_owner_scope_v1',
                          'entrypoints': {str(DEST / 'readonly_entry.py'): entry_ref['sha256']},
                          'import_modules': {}}, 'owner_scope')
        contract = {'schema': 'qf_readonly_cost_entry_contract_v1', 'entry': entry_ref,
                    'binding': {'path': str((DEST / 'readonly_binding.json').relative_to(ROOT)), 'sha256': BINDING_SHA},
                    'owner_scope': {'path': str((DEST / 'source-control/owner_scope.json').relative_to(ROOT)),
                                    'sha256': hashlib.sha256(owner_raw).hexdigest()},
                    'operation': 'native_cost_result_custody.history', 'effects': 'READONLY_NO_DISPATCH'}
        require(manifest.get('readonly_entry_contract') == contract, 'entry_not_signed')
        require(read(ROOT / '09_configs/research_programs_v1.json') == pointer_raw, 'pointer_changed')
        close_reads()
        import research_supply_migration as mapped
        require(mapped.resolve(ROOT, policy) == base['scope'], 'migration_resolution')
        mapped.namespace_loaded(ROOT, scope)
        close_reads()
        import native_cost_result_custody as cost
        rows = cost.history(ROOT, task_id, deadline_monotonic=time.monotonic() + 5)
        mapped.namespace_loaded(ROOT, scope)
        require(read(ROOT / '09_configs/research_programs_v1.json') == pointer_raw, 'pointer_changed')
        close_reads()
        result = {'schema': 'qf_readonly_cost_history_v1', 'task_id': task_id, 'rows': rows,
                  'economic_acceptance': False, 'dispatch': False}
        encoded = json.dumps(result, sort_keys=True, allow_nan=False)
        require(len(encoded.encode('utf-8')) <= 16 * 1024**2, 'output_bound')
        return encoded
    finally:
        if finder in sys.meta_path:
            sys.meta_path.remove(finder)
        # CLI exits after one call; it never leaves an authorized module cache.
        for name in list(sys.modules):
            if name not in original_modules and name + '.py' in finder.pins:
                del sys.modules[name]


def main():
    require(len(sys.argv) == 3 and sys.argv[1] == '--history', 'fixed_cli')
    print(run(sys.argv[2]))


if __name__ == '__main__':
    main()
