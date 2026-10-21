"""Local deterministic Source construction; never load project/business code.

All three inputs are fixed whole-pinned historical Source. The only executable
output is the finite R1 adapter with its eight original helpers extracted here.
Runtime imports/authority/ingestion gates remain the existing adapter's gates.
"""
import argparse
import ast
import builtins
import difflib
import hashlib
import json
import symtable
from pathlib import Path

R1 = (14667, '6ea9870e06e1b5ac1114a318f6a942f131752ab999d4686353dc355d73fdb26b')
ORIGINAL = (260981, 'c6e06a5da0b6383f21b677155541bf512074018da103914e3c1cb4be9afe5a77')
OLD_CRON = (261294, 'f6576697b47c1ad76480c9e6875c63e1836b3748d0db91180c8e7dd79788ddd8')
HELPERS = ('parse_ts', 'worker_version_tuple', 'active_hot_lane', 'read_json_file',
           'worker_resource_gate', 'validate_regime_adx_task',
           'validate_data_backfill_task', 'trusted_program_capacity_budget')
ENTRY_REL = '04_reports/r19-owned-governed-thin-bridge-source-r2/observer_owned_governed_entry.py'
NAMESPACE_KEYS = {'__name__', '__file__', 'datetime', 'timezone', 'json', 'os', 're',
                  'LEDGER', 'HOT_LANE_STATE', 'WORKER_MANIFEST', 'DEFAULT_HOT_ASSET',
                  'ACTIVE_WORKER_DEFAULT', 'evaluate_worker_dispatch'}

RUNTIME_HELPERS = '''def original_helpers(g, gate, topology):
    """Load a build-verified fixed helper cut after fresh original whole check."""
    path = g.physical(ROOT, ORIGINAL_REL)
    raw = g.raw_file(path, 524288)
    need(len(raw) == ORIGINAL_BYTES and hashlib.sha256(raw).hexdigest() == ORIGINAL_SHA,
         'ORIGINAL_SOURCE_WHOLE')
    namespace = {'__name__': 'owned_governed_original_helper_cut', '__file__': str(path),
        'datetime': datetime, 'timezone': timezone, 'json': json, 'os': os, 're': re,
        'LEDGER': str(ROOT/'14_ledgers'), 'HOT_LANE_STATE': str(ROOT/'14_ledgers/asset_hot_lane_state.json'),
        'WORKER_MANIFEST': str(ROOT/'11_packages/local-worker-client_windows_v1_manifest.json'),
        'DEFAULT_HOT_ASSET': 'BNB/USDT:USDT',
        'ACTIVE_WORKER_DEFAULT': (topology.active_worker_nodes() or ('local-01',))[0],
        'evaluate_worker_dispatch': gate.evaluate_worker_dispatch}
    # AST extraction, exact-source comparisons and global-closure proof run
    # only in the whole-pinned local builder. This literal is in this Source.
    exec(compile(ORIGINAL_HELPERS_SOURCE, str(path), 'exec', dont_inherit=True), namespace)
    return namespace
'''


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(ok, code):
    if not ok:
        raise ValueError('owned_governed_bridge_build:' + code)


def pinned(path, expected):
    raw = Path(path).read_bytes()
    require((len(raw), sha(raw)) == expected, 'INPUT_WHOLE')
    return raw


def dump(value):
    return ast.dump(value, annotate_fields=True, include_attributes=False)


def function_map(raw):
    return {n.name: n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef)}


def globals_used(source):
    table = symtable.symtable(source, '<build-verified-helper-cut>', 'exec')
    refs = set()
    def visit(item):
        refs.update(s.get_name() for s in item.get_symbols()
                    if s.is_global() and s.is_referenced())
        for child in item.get_children():
            visit(child)
    visit(table)
    return refs


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True) + '\n').encode()


def create(path, raw):
    with path.open('xb') as stream:
        stream.write(raw)


def build(r1_entry: Path, original_source: Path, old_cron_source: Path, output: Path):
    """Validate all fixed inputs first, then create a fresh output directory."""
    r1 = pinned(r1_entry, R1)
    original = pinned(original_source, ORIGINAL)
    old = pinned(old_cron_source, OLD_CRON)
    original_text = original.decode('utf-8')
    original_functions = function_map(original)
    old_functions = function_map(old)
    r1_tree = ast.parse(r1)
    r1_functions = function_map(r1)
    require(set(HELPERS) <= original_functions.keys() and
            set(HELPERS) <= old_functions.keys(), 'HELPER_SET')
    segments = [ast.get_source_segment(original_text, original_functions[name])
                for name in HELPERS]
    require(all(type(s) is str and s for s in segments), 'EXACT_SEGMENTS')
    helper_source = '\n\n\n'.join(segments) + '\n'
    helper_functions = function_map(helper_source)
    helper_rows = []
    for name, segment in zip(HELPERS, segments):
        source_fn = original_functions[name]
        require(dump(source_fn) == dump(old_functions[name]) == dump(helper_functions[name]),
                'HELPER_AST_IDENTITY')
        helper_rows.append({'name': name, 'original_first_line': source_fn.lineno,
            'original_last_line': source_fn.end_lineno,
            'old_cron_first_line': old_functions[name].lineno,
            'source_fragment_bytes': len(segment.encode()),
            'source_fragment_sha256': sha(segment.encode()),
            'ast_without_locations_sha256': sha(dump(source_fn).encode()),
            'referenced_globals': sorted(globals_used(segment))})
    refs = globals_used(helper_source)
    missing = refs - NAMESPACE_KEYS - set(HELPERS) - set(dir(builtins))
    require(not missing, 'HELPER_GLOBAL_CLOSURE')
    runtime_tree = ast.parse(RUNTIME_HELPERS)
    old_ns = next(n.value for n in ast.walk(r1_functions['original_helpers'])
                  if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and
                     t.id == 'namespace' for t in n.targets))
    new_ns = next(n.value for n in ast.walk(runtime_tree)
                  if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and
                     t.id == 'namespace' for t in n.targets))
    require(dump(old_ns) == dump(new_ns) and
            set(ast.literal_eval(key) for key in new_ns.keys) == NAMESPACE_KEYS,
            'EXACT_RUNTIME_NAMESPACE')
    lines = r1.decode().splitlines(keepends=True)
    fn = r1_functions['original_helpers']
    lines[fn.lineno-1:fn.end_lineno] = [RUNTIME_HELPERS]
    entry = ''.join(lines)
    for name in ('ast', 'builtins', 'symtable'):
        require(entry.count('import ' + name + '\n') == 1, 'OLD_IMPORT')
        entry = entry.replace('import ' + name + '\n', '', 1)
    old_rel = '04_reports/r19-owned-governed-thin-bridge-source-r1/observer_owned_governed_entry.py'
    require(entry.count(repr(old_rel)) == 1, 'OLD_ENTRY_REL')
    entry = entry.replace(repr(old_rel), repr(ENTRY_REL), 1)
    marker = '\n\nclass ScopeWait'
    require(entry.count(marker) == 1, 'LITERAL_INSERTION_POINT')
    entry = entry.replace(marker,
        '\n\n# Build-extracted exact original helper Source; covered by this entry whole pin.\n'
        + 'ORIGINAL_HELPERS_SOURCE = ' + repr(helper_source) + '\n' + marker, 1)
    new_functions = function_map(entry)
    require(set(new_functions) == set(r1_functions), 'FUNCTION_SET_UNCHANGED')
    unchanged = sorted(set(r1_functions) - {'original_helpers'})
    require(all(dump(new_functions[name]) == dump(r1_functions[name]) for name in unchanged),
            'ALL_OTHER_FUNCTION_AST_UNCHANGED')
    entry_tree = ast.parse(entry)
    require(not any(isinstance(n, (ast.Import, ast.ImportFrom)) and
            ((isinstance(n, ast.Import) and any(a.name in ('ast','symtable','builtins') for a in n.names))
             or (isinstance(n, ast.ImportFrom) and n.module in ('ast','symtable','builtins')))
            for n in ast.walk(entry_tree)), 'NO_RUNTIME_AST_OR_SYMTABLE_IMPORT')
    require(not any(isinstance(n, ast.Name) and n.id in ('ast','symtable')
                    for n in ast.walk(entry_tree)), 'NO_RUNTIME_AST_OR_SYMTABLE_REFERENCE')
    compile(entry, ENTRY_REL, 'exec', dont_inherit=True)
    compile(helper_source, '<exact-eight-original-helpers>', 'exec', dont_inherit=True)
    entry_bytes = entry.encode()
    require(len(entry_bytes) < 65536, 'ENTRY_READ_BOUND')
    entry_sha = sha(entry_bytes)
    owner = {'schema_version': 'research_consumer_owner_scope_v1',
        'entrypoints': {'/opt/quant-fabric/' + ENTRY_REL: entry_sha},
        'import_modules': {'main': {'path': '/opt/quant-fabric/06_services/cloud-hub-api/main.py',
        'sha256': 'f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'}}}
    proof = {'schema': 'build_time_exact_original_helper_cut_v1',
        'inputs': {'R1_entry': {'bytes': R1[0], 'sha256': R1[1]},
                   'original_c6e': {'bytes': ORIGINAL[0], 'sha256': ORIGINAL[1]},
                   'actual_old_cron_f657': {'bytes': OLD_CRON[0], 'sha256': OLD_CRON[1]}},
        'helpers': helper_rows, 'helper_count': len(HELPERS),
        'helper_source': {'bytes': len(helper_source.encode()), 'sha256': sha(helper_source.encode())},
        'namespace_keys': sorted(NAMESPACE_KEYS), 'referenced_globals': sorted(refs),
        'unbound_globals': sorted(missing), 'unchanged_function_ASTs': unchanged,
        'only_changed_function': 'original_helpers',
        'runtime_full_original_AST_parse': False, 'runtime_symtable': False,
        'runtime_original_whole_hash': True, 'runtime_compile_fixed_small_literal': True,
        'profile_binding': 'HISTORICAL_RUN341_PENDING_ACTUAL_NEW_PROFILE_MECHANICAL_BINDING',
        'runtime_or_authority_proven': False}
    output = Path(output)
    output.mkdir(parents=False, exist_ok=False)
    create(output/'observer_owned_governed_entry.Source.py', entry_bytes)
    create(output/'RUN-owner-scope.json', json_bytes(owner))
    create(output/'BUILD_HELPER_AST_GLOBALS_PROOF.json', json_bytes(proof))
    create(output/'R1_TO_R2_ENTRY.diff', ''.join(difflib.unified_diff(
        r1.decode().splitlines(True), entry.splitlines(True),
        fromfile='frozen-R1-6ea.Source.py', tofile='R2.Source.py')).encode())
    return {'entry_bytes': len(entry_bytes), 'entry_sha256': entry_sha,
            'entry_relative_path': ENTRY_REL, 'helper_source_sha256': sha(helper_source.encode()),
            'profile_binding': proof['profile_binding']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--r1-entry', type=Path, required=True)
    parser.add_argument('--original-source', type=Path, required=True)
    parser.add_argument('--old-cron-source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.r1_entry, args.original_source, args.old_cron_source,
                           args.output), sort_keys=True))


if __name__ == '__main__':
    main()
