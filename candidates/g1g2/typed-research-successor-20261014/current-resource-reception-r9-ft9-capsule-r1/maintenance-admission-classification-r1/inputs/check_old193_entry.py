"""Exact original193/e9 routing counterexample; pure local source fixture only."""
import ast
from copy import deepcopy
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import zipfile

HERE=Path(__file__).absolute().parent
spec=importlib.util.spec_from_file_location('prepare_adapter',HERE/'prepare_adapter.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a);b=a.b
CLI_SHA='da3a3e243ea74582085cdfa0052455d6a268715cb8f902d348cc0f514a60bb65'


def fixture_case(root):
    cli=b.read(a.RUN/'resource-native-first-init-plan-r1/forward-r6-caller/inputs/safe_task_ingestion.e9.py',CLI_SHA)
    identity=b.parsed(b.read(HERE/'stage195/RELEASE_IDENTITY.json'))
    old=identity['actual193_preimage']
    blob=b.read(HERE/'stage195/original193'/old['package_name'],old['package_sha256'])
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        worker=archive.read('local_worker_client.py');recovery=archive.read('Recover-QuantFabricWorker.ps1')
        handoff=archive.read('qf_host_handoff.py');host=archive.read('WorkerHost.ps1')
    b.need(b.sha(worker)==old['source_hash'],'EXACT_193_WORKER')
    meta=b.read(HERE/'stage195'/identity['manifest_name'],identity['manifest_sha256'])
    a.write_fixed({'manifest.json':meta},True,root)
    env={'json':json,'hashlib':b.hashlib,'WORKER_MANIFEST':root/'manifest.json','ACTIVE_WORKER_DEFAULT':'local-01'}
    b.select_functions(cli,{'_task_type_slug','validate_worker_release_pointer_task'},env,'exact_e9_source_functions_only')
    rec={'task_id':'fixture-not-issued-update','task_type':'worker_self_update','target_node':'local-01',
        'params':{'bootstrap_self_update_staging':True,'target_worker_version':'1.1.23.195',
            'package_hash':identity['package_sha256'],'source_hash':identity['source_hash'],
            'manifest_identity_hash':identity['manifest_identity_hash'],'research_only':False}}
    env['validate_worker_release_pointer_task'](rec)
    b.need(rec['params']['research_only'] is True,'ACTUAL_E9_CANONICAL_RESEARCH_ONLY')
    tree=ast.parse(worker)
    execute=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='execute_task')
    guard=next(n for n in ast.walk(execute) if isinstance(n,ast.If) and any(isinstance(c,ast.Constant)
        and c.value=='research_D_writer_branch_not_covered' for c in ast.walk(n)))
    method=ast.parse("def gate(self,params,normalized_type):\n    return {'route':'handler_not_intercepted_by_selected_guard'}").body[0]
    method.body.insert(0,deepcopy(guard));module=ast.fix_missing_locations(ast.Module(body=[method],type_ignores=[]))
    gate={};exec(compile(module,'original193_guard_only','exec'),gate)
    required=types.SimpleNamespace(config={'research_d_io_required':True})
    before=types.SimpleNamespace(config={'research_d_io_required':False})
    refused=gate['gate'](required,rec['params'],'worker_self_update')
    b.need(refused['summary']=='research_D_writer_branch_not_covered','REAL_CANONICAL_193_UPDATE_REFUSED')
    b.need(gate['gate'](before,rec['params'],'worker_self_update')['route']=='handler_not_intercepted_by_selected_guard','GUARD_CONFIG_PREDICATE_ONLY')
    branch=next(n for n in ast.walk(execute) if isinstance(n,ast.If) and any(isinstance(c,ast.Name)
        and c.id=='normalized_type' for c in ast.walk(n.test)) and any(isinstance(c,ast.Attribute)
        and c.attr=='_execute_worker_self_update' for statement in n.body for c in ast.walk(statement)) and n.lineno>guard.lineno)
    cli_fn=next(n for n in ast.parse(cli).body if isinstance(n,ast.FunctionDef) and n.name=='validate_worker_release_pointer_task')
    b.need(recovery.count(b'foreach ($Source in Get-ChildItem -Path $ExtractDir -File)')==1,'EXACT_TOP_LEVEL_RECOVERY_LOOP')
    manifest=b.parsed(meta);nested=[r['path'] for r in manifest['files'] if '/' in r['path']]
    b.need('resource191/TYPED_IMPLEMENTATION_PINS.json' in nested,'REAL_REQUIRED_PRIVATE_INDEX_OMITTED_BY_TOPLEVEL_COPY')
    changes=b.parsed(b.read(a.OWN/'COMPOSITION_RECEIPT.json'))['changed_members']
    nested_delta=[r['path'] for r in changes if '/' in r['path']]
    b.need(nested_delta,'ACTUAL_NESTED_FUTURE_SOURCE_DELTA')
    claim=next(n for n in ast.parse(handoff).body if isinstance(n,ast.FunctionDef) and n.name=='claim_allowed')
    proof={'schema':'actual193_update_entry_source_counterexample_r1','fixture_not_issued':True,
        'actual193_Worker_sha256':b.sha(worker),'original_e9_sha256':CLI_SHA,
        'canonicalizer':{'function':cli_fn.name,'first_line':cli_fn.lineno,'last_line':cli_fn.end_lineno,
            'forces_research_only_true_for_bootstrap_staging':True},
        'old193_guard':{'first_line':guard.lineno,'last_line':guard.end_lineno,'handler_branch_line':branch.lineno,
            'canonical_params_result':refused,'before_D_required_false_only_this_guard_passes':True,
            'requires_target195_control_to_bootstrap_itself':False,
            'conclusion':'SELF_UPDATE_EXISTS_BUT_CANONICAL_BOOTSTRAP_REJECTED_WHEN_EXISTING_D_REQUIRED_TRUE'},
        'claim_entry':{'source':'qf_host_handoff.py','sha256':b.sha(handoff),'first_line':claim.lineno,'last_line':claim.end_lineno,
            'original_claim_allowed_current_task_and_current_generation_guards_preserved':True,
            'actual_claim_or_current_config_observed':False},
        'original_admin_entry':{'source':'Recover-QuantFabricWorker.ps1','sha256':b.sha(recovery),
            'existing_not_qualified_for_this305_candidate':True,'top_level_copy_only':True,
            'nested305_members_not_copied_by_that_loop':len(nested),'affected_nested_members_not_copied':nested_delta,
            'example_required_member':'resource191/TYPED_IMPLEMENTATION_PINS.json',
            'additional_limits':['no task-pinned full semantic tuple parameter','direct source/pointer copy and installer StartNow are native maintenance effects'],
            'command_provided_or_executed':False},
        'WorkerHost':{'sha256':b.sha(host),'existing_release_pointer_mechanism_not_new_control_plane':True},
        'next_boundary':'Owner normal unlock; Main original QQ qualifyR3 first; then qualified existing Windows maintenance/WorkerHost full-namespace source adoption if needed, never edit193 or bypass D guard; serialize against Harness',
        'live_API':{'Main_source_sha256':'9861abdc43e0042c0dcbfa2a2923dbef095164f05647ca7153e1dd534cc3beba',
            'helper_sha256':a.API_HELPER_SHA,'package_download_slice_present':False,
            'legacy_fixture3d7b_used_as_live':False,'current_API_or_ledger_state_read':False},
        'UNKNOWN_queue_budget_slot_or_data_modified':False,'native_or_publication_qualification':False}
    outputs={'OLD193_UPDATE_ROUTE_COUNTEREXAMPLE.json':b.encoded(proof),'inputs/safe_task_ingestion.e9.py':cli,
        'inputs/Recover-QuantFabricWorker.original193.ps1':recovery,
        'inputs/WorkerHost.original193.ps1':host,
        'inputs/OLD193_D_GUARD_AST.py':(ast.unparse(guard)+'\n').encode(),
        'inputs/OLD193_CLAIM_ALLOWED_AST.py':(ast.unparse(claim)+'\n').encode()}
    return proof,outputs


def main():
    sys.dont_write_bytecode=True;sys.addaudithook(a.audit)
    (HERE/'fixtures').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=HERE/'fixtures') as temporary:
        proof,out=fixture_case(Path(temporary));a.write_fixed(out,True)
    print(json.dumps({'status':'EXACT_SOURCE_COUNTEREXAMPLE_REPRODUCED_NOT_NATIVE',
        'old193_bootstrap_with_D_required':proof['old193_guard']['canonical_params_result']['summary'],
        'original_admin_entry_qualified':False}))


if __name__=='__main__':main()
