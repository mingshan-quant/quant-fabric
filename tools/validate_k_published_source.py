"""Closed k Source lineage and finite contracts; no production import or action."""
import ast
import hashlib
import json
from pathlib import Path, PurePosixPath

FORWARD = 'evidence/k-published-recovery-source-forward.json'
FORWARD_SHA = 'a4ba8051ce98f98e27f33d677ece674b7aa9471416e8a63db2478b881e613bbf'
RUNTIME_NAMES = {'research_deterministic_grant.py', 'qf_current_eligible_issuer_r8.py',
                 'qf_typed_migration_r2/loaded.py'}


def need(ok, reason):
    if not ok:
        raise ValueError('k_Source:' + reason)


def pin(raw):
    return dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())


def checked(root, name, expected=None):
    rel = PurePosixPath(name)
    need(type(name) is str and not rel.is_absolute() and '\\' not in name and
         all(p not in ('', '.', '..') for p in name.split('/')), 'RELATIVE_MEMBER')
    path = root/name
    need(path.is_file() and path.resolve() == path and path.stat().st_size <= 524288,
         'PHYSICAL_BOUNDED_SOURCE')
    before = path.stat()
    raw = path.read_bytes()
    need((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
         (path.stat().st_dev, path.stat().st_ino, path.stat().st_size, path.stat().st_mtime_ns, path.stat().st_ctime_ns),
         'SOURCE_CHANGED_DURING_READ')
    need(expected is None or pin(raw) == expected, 'WHOLE_MEMBER:' + name)
    return raw


def validate(root):
    root = Path(root).resolve(strict=True)
    raw = checked(root, FORWARD)
    need(hashlib.sha256(raw).hexdigest() == FORWARD_SHA, 'FROZEN_FORWARD')
    value = json.loads(raw)
    need(value['schema'] == 'R19_k_published_recovery_RUN517_Nativea9_Source_forward_v1' and
         value['Source_only'] is True and value['runtime_GO'] is False and
         value['old_history_modified'] is False and value['Root_Windows_Drive_mutations'] is False,
         'SOURCE_NOT_RUNTIME')
    refs = value['refs']
    bodies = {label: checked(root, r['path'], {k:r[k] for k in ('bytes','sha256')})
              for label,r in refs.items()}
    run = json.loads(bodies['RUN-build'])
    native = json.loads(bodies['Native-build'])
    prior = json.loads(checked(root, 'evidence/owned-v2-combined341/RUN-build.original.json'))
    prior_native = json.loads(checked(root, 'evidence/owned-v2-combined341/Native-build.original.json'))
    need(set(run['files']) == set(prior['files']) and len(run['files']) == 101 and
         run['roles'] == prior['roles'] == dict(control=35, material=32, result=34) and
         run['service_API_separate'] == prior['service_API_separate'] and
         list(run['immutable_data_artifacts'].values()) == list(prior['immutable_data_artifacts'].values()) and
         run['runtime_GO'] is False and run['new_grant'] is False and
         run['Worker213_rebuild'] is False and run['Root_or_Windows_actions'] is False,
         'SAME101_SOURCE_API_DATA_ROLES')
    changed = {n for n in run['files'] if run['files'][n] != prior['files'][n]}
    need(changed == RUNTIME_NAMES and run['unchanged_sources'] == 98, 'EXACT3_REUSED98')
    programs = value['programs']
    need({p['target'] for p in programs} == {'runtime/hub/' + n for n in RUNTIME_NAMES},
         'CLOSED_THREE_RUNTIME_TARGETS')
    overrides = {}
    for row in programs:
        name = row['target'].removeprefix('runtime/hub/')
        need(row['parent'] == prior['files'][name] and row['current'] == run['files'][name],
             'PARENT_NEW_RUNTIME_WHOLE')
        checked(root, row['target'], row['current'])
        history = 'tools/source_build/owned_v2/historical/combined341/' + name
        checked(root, history, row['parent'])
        overrides[row['target']] = dict(target=row['target'], **row['current'])
    need(native['source_files'] == 10 and native['unchanged_sources'] == 9 and
         set(native['source_file_records']) == set(prior_native['source_file_records']) and
         {n for n in native['source_file_records'] if native['source_file_records'][n] !=
          prior_native['source_file_records'][n]} == {'research_deterministic_grant.py'} and
         native['runtime_GO'] is False, 'NATIVE9_SAME_1_CHANGED')
    for name, record in native['source_file_records'].items():
        need(record == run['files'][name] and record['sha256'] == native['source_pins'][name],
             'NATIVE_SAME_DEDUPLICATED_SOURCE')
    for label,field in [('RUN-profile','profile'),('RUN-index','index')]:
        need(pin(bodies[label]) == run[field], 'RUN_PROFILE_INDEX_JOIN')
    for label,field in [('Native-publication','publication'),('Native-owners','owners')]:
        need(pin(bodies[label]) == native[field], 'NATIVE_PUBLICATION_OWNER_JOIN')
    g_raw = checked(root,'runtime/hub/research_deterministic_grant.py')
    need(len(g_raw) == 129524 and len(g_raw) <= 131072 and pin(g_raw)['sha256'] ==
         'cde44f264dedf57605fb36b083b98636e4ee3feed09b9677ec585653b53cff2f', 'ORIGINAL_SOURCE_CAP')
    old_raw = checked(root,'tools/root_ops/k_published_recovery/historical/g-r2-unadopted.Source.py')
    need(len(old_raw) == 145248 and ast.dump(ast.parse(old_raw),include_attributes=False) ==
         ast.dump(ast.parse(g_raw),include_attributes=False), 'R2_R3_ENTIRE_AST_IDENTICAL')
    review = json.loads(bodies['Source-P1'])
    need(review['decision'] == 'SOURCE_SEMANTICS_AND_ORIGINAL_SOURCE_CAP_PASS_COMBINED_RUN_QUALIFICATION_SEPARATE'
         and review['actual_source_bytes'] == 129524 and review['original_source_cap'] == 131072,
         'SOURCE_P1_SCOPE')
    ledger = value['finite_accounting']
    need(ledger == dict(old_reserved_executions=3, old_reserved_worker_seconds=900,
         old_actual_worker_seconds=None, new_executions=3, new_cpu_seconds=540,
         new_wall_seconds=900, new_persistent_bytes=805306368, new_output_bytes=402653184,
         cumulative_reserved_executions=6, actual_new_execution_ceiling=3,
         paid_API_calls=0, parallel=1, no_refund=True), 'NO_RESERVATION_RESET')
    adapter = json.loads(bodies['CI-adapter'])
    text = checked(root,adapter['original_path'],adapter['original']).decode()
    for change in adapter['replacements']:
        need(text.count(change['before']) == change['count'], 'EXACT_CI_TRANSFORM')
        text = text.replace(change['before'],change['after'])
    need(text.encode() == checked(root,adapter['adapter_path'],adapter['adapter']) and
         adapter['method_count'] == 29 and adapter['fixtures_are_synthetic_not_actual_Root_authority'] is True,
         'NO_UNDECLARED_CI_TRANSFORM')
    final = json.loads(bodies['final-P1'])
    need(final['decision'] == 'SOURCE_CLOSURE_AND_THIN_R3_MECHANICAL_BINDING_PASS_NOT_RUNTIME_OR_SCOPE_AUTHORITY'
         and final['RUN101_unchanged'] == 98 and final['Native10_unchanged'] == 9,
         'FINAL_SOURCE_CLOSURE_NOT_RUNTIME')
    independent = json.loads(bodies['RUN-Native-P1'])
    need(independent['decision'] == 'LOCAL_ACTUAL_ORIGINAL_RUN101_AND_NATIVE10_SOURCE_QUALIFICATION_PASS_NO_NATIVE_AUTHORITY',
         'INDEPENDENT_LOADER_QUALIFICATION_NOT_AUTHORITY')
    thin = json.loads(bodies['thin-CI-adapters'])
    need(thin['Root_private_config_or_journal_copied'] is False and
         thin['Source_profile_fixture_not_runtime_authority'] is True and len(thin['adapters']) == 4,
         'THIN_SYNTHETIC_CI_BOUNDARY')
    for row in thin['adapters']:
        text = checked(root,row['original_path'],row['original']).decode()
        for change in row['replacements']:
            need(text.count(change['before']) == change['count'], 'EXACT_THIN_CI_TRANSFORM')
            text = text.replace(change['before'],change['after'])
        need(text.encode() == checked(root,row['adapter_path'],row['adapter']), 'NO_HIDDEN_THIN_CI_EDIT')
    binding = json.loads(bodies['bridge-binding-proof'])
    need(binding['live_Scope_or_budget_or_Runtime_GO'] is False and
         binding['Root_network_service_business_actions'] is False and
         set(binding['literal_changes_only']) == {'ENTRY_REL','PROFILE_REL','PROFILE_SHA'} and
         binding['profile'] == pin(bodies['RUN-profile']), 'THIN_EXACT_SOURCE_PROFILE_BINDING')
    base = 'tools/root_ops/owned_governed_thin_bridge/'
    old_entry = checked(root,base+'r2/generated/observer_owned_governed_entry.Source.py',binding['old_entry'])
    new_entry = checked(root,base+'r3/generated/observer_owned_governed_entry.Source.py',binding['new_entry'])
    def definitions(raw):
        return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(raw).body
                if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))}
    need(definitions(old_entry) == definitions(new_entry), 'THIN_ALL_DEFINITIONS_IDENTICAL')
    old_literals = {n.targets[0].id:n.value for n in ast.parse(old_entry).body
                    if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)}
    new_literals = {n.targets[0].id:n.value for n in ast.parse(new_entry).body
                    if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)}
    need(set(old_literals) == set(new_literals) and
         {n for n in old_literals if ast.dump(old_literals[n]) != ast.dump(new_literals[n])} ==
         {'ENTRY_REL','PROFILE_REL','PROFILE_SHA'}, 'ONLY_THREE_DECLARATIONS_CHANGED')
    extra = []
    for row in value['additional_source']:
        checked(root,row['target'],row['current'])
        extra.append(dict(target=row['target'],**row['current']))
    for name,body in bodies.items():
        if refs[name]['path'].endswith('.py'):
            compile(body,'<k frozen Source only>', 'exec',dont_inherit=True)
    return dict(Source_only=True,runtime_GO=False,overrides=overrides,extra=extra,
                run=run,native=native,refs=refs,bodies=bodies,value=value)


if __name__ == '__main__':
    result = validate(Path(__file__).resolve().parents[1])
    print(json.dumps(dict(Source_only=True,RUN_sources=101,changed=3,reused=98,
                         Native_sources=10,runtime_GO=False),sort_keys=True))
