"""Synthetic canonical/resource boundary; actual capsule parser/FD reads and full Controller body.

No Worker/native/Root result is claimed. FT9 arithmetic return, signed resource join,
canonical rows, final acceptance and economic interpretation are explicit fixtures.
The original functions supplying those proofs remain unmodified in the candidate.
"""
from pathlib import Path
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile, ZipInfo, ZIP_STORED
from types import ModuleType, SimpleNamespace
from unittest.mock import patch
from contextlib import ExitStack
import ast
import hashlib
import importlib
import importlib.util
import json
import sys
import tempfile

D = Path(__file__).resolve().parent
O = D.parent
BASE = O / 'factory-controller-pin-forward-Source-preparation-r1/prepared-RUN101'
build = json.loads((BASE / 'SOURCE_BUILD_MANIFEST.json').read_bytes())
RUN = BASE / build['source_directory']
spec = importlib.util.spec_from_file_location('_owned_test_original_profile', RUN / 'research_run_profile.py')
profile = importlib.util.module_from_spec(spec)
spec.loader.exec_module(profile)
p = json.loads((BASE / 'profile.json').read_bytes())
finder = profile.install(BASE, p, p['profiles']['control'])
received = importlib.import_module('qf_ft9_received_cost_r1')
capsule, _ = received.cost()
candidate = ModuleType('_candidate_owned_Controller')
candidate.__file__ = str(D / 'research_program_controller.Source.WORKING.py')
exec(compile(Path(candidate.__file__).read_bytes(), candidate.__file__, 'exec', dont_inherit=True), vars(candidate))
sha = lambda raw: hashlib.sha256(raw).hexdigest()
encoded = lambda value: json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
checks = []

def check(ok, label):
    assert ok, label
    checks.append(label)

def refuse(fn, label, code=None):
    try:
        fn()
    except (ValueError, TypeError, KeyError, AssertionError) as error:
        if code:
            assert code in str(error), (label, str(error))
        checks.append(label)
        return
    raise AssertionError('EXPECTED_REFUSAL:' + label)

program = {'program_id': 'synthetic-source-only', 'trials': [{'trial_id': 'one'}]}
artifact = dict(research_identity={'fixture': 'identity'}, artifact_id='fixture-input',
                artifact_version='1', bundle_sha256='a'*64, manifest_sha256='b'*64)
params = dict(freqtrade_version='2026.9', strategy_class='FixtureStrategy',
    source_revision={'schema': 'r19_owned_worker_leaf_execution_contract_v2'},
    research_program_id=program['program_id'], research_program_sha256=candidate.digest(program),
    research_program_trial_id='one', research_input_artifact=artifact,
    execution_contract_sha256='c'*64, timerange='20250601-20260712', timeout_seconds=300,
    typed_R4_execution={},
    deterministic_validator_metadata=dict(bundle_sha256='d'*64,
        execution_contract_sha256='c'*64, freqtrade_version_expected='2026.9'))
claim = dict(task_id='fixture-task', claim_id='fixture-claim', worker_generation='fixture-GEN',
    _v8_commit_seq=10, params=params, target_node='local-01', status='completed')
context = {k: 'e'*64 for k in capsule.CONTEXT_KEYS}
context.update(schema=capsule.CONTEXT_SCHEMA, task_id=claim['task_id'],
    claim_id=claim['claim_id'], worker_generation=claim['worker_generation'],
    params_sha256=received.digest(params))
window = [1792623600, 1792623660]
audit = dict(schema_version='freqtrade_offline_metadata_runtime_audit_v1',
    status='installed', freqtrade_version='2026.9', historical_truth=False,
    network_mode='offline_replay_fail_closed', network_block='ccxt_sync_and_async_fetch_for_binanceusdm',
    bundle_sha256='d'*64, contract_sha256='c'*64, installed_at='2026-10-21T23:00:30+00:00')
# Match the declared execution window exactly with a timezone-aware real timestamp.
from datetime import datetime
middle = int(datetime.fromisoformat(audit['installed_at']).timestamp())
window = [middle-30, middle+30]
runtime = {k: v for k, v in capsule.PROFILE_CONTRACT.items() if k not in ('schema', 'cashflow_schema')}

def make_capsule(audit_value):
    parts = {'stats.json': b'{}', 'export_metadata.json': b'{}', 'strategy.py': b'# synthetic fixture only\n',
             'runtime_audit.json': encoded(audit_value)}
    source = dict(schema=capsule.SCHEMA, context=context, execution_window_seconds=window,
        runtime_identity=runtime, qualification='ASSOCIATION_AND_ARITHMETIC_ONLY',
        files={k: {'bytes': len(v), 'sha256': sha(v)} for k, v in parts.items()})
    parts['source.json'] = encoded(source)
    stream = BytesIO()
    with ZipFile(stream, 'w', compression=ZIP_STORED) as archive:
        for name, raw in sorted(parts.items()):
            info = ZipInfo(name, date_time=(2026,9,9,0,0,0))
            info.external_attr = 0o644 << 16
            archive.writestr(info, raw, compress_type=ZIP_STORED)
    return stream.getvalue()

raw = make_capsule(audit)
receipt = dict(schema='owned_leaf_job_process_v2', task_id=claim['task_id'],
    claim_id=claim['claim_id'], worker_generation=claim['worker_generation'],
    params_sha256=received.digest(params), input_custody={
        'status': 'HELD_NOT_RUNTIME_ACCEPTED',
        'input_manifest_ref': {'path': 'fixture-input-manifest.json', 'sha256': 'f'*64},
        'records': [{'fixture': role} for role in ('ohlcv', 'mark', 'funding')]},
    range_qualification={'schema': 'owned_leaf_held_input_range_qualification_v2',
        'records': [{'fixture': role} for role in ('ohlcv', 'mark', 'funding')]})
parent = dict(parent_execution_contract='owned-worker-job-fixed-leaf-v2',
    source_context=context, received_capsule={'bytes': len(raw), 'sha256': sha(raw)},
    capture_identity={'execution_window_seconds': window}, owned_leaf_process=receipt)
ev = dict(schema='typed_FT9_received_result_v1', task_id=claim['task_id'], node_id='local-01',
    status_ok=True, result_status='success', engine_started=True, timerange=params['timerange'],
    external_fetch_allowed=False, structured_backtest_result={'fixture': 'producer'},
    D_FT9_kernel=parent)
committed = dict(result_id='result:fixture', details_hash='1'*64, kernel_commit_seq=40,
    producer_attestation={'lineage': {'claim_id': claim['claim_id']}})
row = dict(task_id=claim['task_id'], node_id='local-01', evidence_type='freqtrade_min_backtest',
    evidence_id='evidence:doc', stored_as='fixture-document.json',
    content_sha256=sha(encoded(ev)), size_bytes=len(encoded(ev)), kernel_commit_seq=30,
    producer_attestation=dict(attestation_status='VERIFIED', runtime_identity_match=True,
        authenticated_scope='node_bound', conflicts=[], lineage={
            'task_id':claim['task_id'], 'claim_id':claim['claim_id']}),
    _owned_final_result_context={'schema':'original_canonical_owned_final_result_snapshot_v2',
        'results':[committed], 'latest_task':dict(task_id=claim['task_id'], status='completed', _v8_commit_seq=40),
        'accepted_task_projections':[]})
resource = dict(schema='owned_leaf_received_resource_join_v2', task_id=claim['task_id'],
    claim_id=claim['claim_id'], worker_generation=claim['worker_generation'],
    process_ref_sha256=received.digest(receipt))
reference = dict(hub_recomputed=True, claim_id=claim['claim_id'], worker_generation=claim['worker_generation'],
    structured={'fixture':'Hub-recomputed'}, owned_leaf_resource_join=resource,
    owned_leaf_final_result_join=dict(result_id=committed['result_id'],
        details_hash=committed['details_hash'], kernel_commit_seq=40,
        final_owned_manifest_sha256='2'*64, generic_result_accepted=True, semantic_cost_consumed=False),
    sources=[dict(evidence_id='evidence:capsule', kernel_commit_seq=20, stored_as='fixture-capsule.zip',
        content_sha256=sha(raw), size_bytes=len(raw))])

with tempfile.TemporaryDirectory(prefix='owned-identity-test-') as tmp:
    root = Path(tmp).resolve()
    inbox = root/'03_evidence/inbox'
    inbox.mkdir(parents=True)
    capsule_path = inbox/'fixture-capsule.zip'
    capsule_path.write_bytes(raw)
    (inbox/row['stored_as']).write_bytes(encoded(ev))
    original = deepcopy((ev, row, params, claim, reference))
    def view(e=None, r=None, p=None, c=None, n=None):
        return candidate.owned_received_identity_view(e or ev, r or row, p or params, c or claim, n or reference, root)
    result = view()
    check(result['runtime_audit_sha256']==sha(encoded(audit)) and
          result['legacy_input_bundle_materialized'] is False and
          result['input_scope']=='ORIGINAL_OWNED_HELD_FILES_AND_ACTUAL_RANGE',
          'actual_original_capsule_parser_and_physical_FD_read_produce_typed_Hub_view')
    check('research_input_artifact' not in ev and 'deterministic_validator_metadata' not in ev and
          (ev,row,params,claim,reference)==original, 'no_raw_ev_index_params_or_reference_mutation')
    for label, target, key, value, code in [
        ('wrong_version', 'params', 'freqtrade_version', '2026.8', 'EXPLICIT_OWNED_RESULT'),
        ('wrong_claim', 'claim', 'claim_id', 'other-claim', 'SAME_RECOMPUTED_CLAIM'),
        ('wrong_generation', 'claim', 'worker_generation', 'other-GEN', 'SAME_RECOMPUTED_CLAIM'),
        ('not_recomputed', 'reference', 'hub_recomputed', False, 'SAME_RECOMPUTED_CLAIM')]:
        changed=deepcopy({'params':params,'claim':claim,'reference':reference}[target]);changed[key]=value
        kwargs={'params':'p','claim':'c','reference':'n'}
        refuse(lambda changed=changed,target=target:view(**{kwargs[target]:changed}), label, code)
    changed=deepcopy(reference);changed['owned_leaf_resource_join']['process_ref_sha256']='0'*64
    refuse(lambda:view(n=changed),'wrong_process_hash','ORIGINAL_RESOURCE_AND_FINAL_RESULT_JOIN')
    changed=deepcopy(ev);changed['D_FT9_kernel']['owned_leaf_process']['input_custody']['records'][0]['fixture']='changed'
    refuse(lambda:view(e=changed),'receipt_changed_after_recompute','ORIGINAL_RESOURCE_AND_FINAL_RESULT_JOIN')
    changed=deepcopy(reference);changed['owned_leaf_final_result_join']['generic_result_accepted']=False
    refuse(lambda:view(n=changed),'final_not_accepted','ORIGINAL_RESOURCE_AND_FINAL_RESULT_JOIN')
    changed=deepcopy(reference);changed['owned_leaf_final_result_join']['kernel_commit_seq']=30
    refuse(lambda:view(n=changed),'final_commit_not_after_doc','SAME_CANONICAL_FINAL_COMMIT')
    changed=deepcopy(row);changed['_owned_final_result_context']['results']=[]
    refuse(lambda:view(r=changed),'canonical_final_missing','SAME_CANONICAL_FINAL_COMMIT')
    changed=deepcopy(reference);changed['sources'][0]['kernel_commit_seq']=31
    refuse(lambda:view(n=changed),'capsule_after_document','SAME_AUTHENTICATED_CAPSULE_RECEIPT')
    capsule_path.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
    refuse(view,'capsule_one_bit_mutation','RECEIVED_BYTES')
    capsule_path.write_bytes(raw)
    for label,key,value,code in (
        ('wrong_audit_bundle','bundle_sha256','0'*64,'ACTUAL_AUDIT_CONTRACT'),
        ('wrong_audit_contract','contract_sha256','0'*64,'ACTUAL_AUDIT_CONTRACT'),
        ('audit_outside_execution_window','installed_at','2026-10-20T00:00:00+00:00','ACTUAL_AUDIT_EXECUTION_WINDOW')):
        changed_audit=deepcopy(audit);changed_audit[key]=value;changed_raw=make_capsule(changed_audit)
        capsule_path.write_bytes(changed_raw)
        changed_ev=deepcopy(ev);changed_ev['D_FT9_kernel']['received_capsule']={'bytes':len(changed_raw),'sha256':sha(changed_raw)}
        changed_ref=deepcopy(reference);changed_ref['sources'][0].update(size_bytes=len(changed_raw),content_sha256=sha(changed_raw))
        refuse(lambda:view(e=changed_ev,n=changed_ref),label,code)
    capsule_path.write_bytes(raw)
    cash={'strategy':params['strategy_class'],'contract_sha256':candidate.digest({'fixture':True})}
    def execute_runtime(*, legacy=False, metadata=True, artifact_present=True, failed_recompute=False):
        doc=deepcopy(ev);n=deepcopy(reference);r=deepcopy(row);pr=deepcopy(params);cl=deepcopy(claim)
        if legacy:
            pr['source_revision']={}
            doc['research_input_artifact']=dict(artifact,ok=True) if artifact_present else {}
            if metadata:doc['deterministic_validator_metadata']={'runtime_audit_valid':True,'execution_contract_sha256':'c'*64}
        cl['params']=pr
        r['size_bytes']=len(encoded(doc));r['content_sha256']=sha(encoded(doc))
        (inbox/r['stored_as']).write_bytes(encoded(doc))
        def recompute(*a):
            if failed_recompute:raise ValueError('SYNTHETIC_ORIGINAL_RECOMPUTE_REFUSED')
            return deepcopy(n)
        with ExitStack() as stack:
            for name,replacement in {
                'canonical_program_rows':lambda *a,**k:([cl],[r]),
                'compatibility_parent':lambda *a:None,'development_scope':lambda *a:True,
                'pre_execution_transport_failure':lambda *a:False,
                'pre_execution_local_materialization_failure':lambda *a:False,
                'source_candidate_evidence_outcome':lambda *a:cash,
                'exact_R4_cost_interpretation_view':lambda *a:{'cashflow_evidence_contract':{'fixture':True}},
                'branch_class':lambda *a:None,'interpretation':lambda *a,**k:{'source':'synthetic-economic-boundary'}
            }.items():stack.enter_context(patch.object(candidate,name,replacement))
            stack.enter_context(patch.object(received,'authenticate',lambda *a:None))
            stack.enter_context(patch.object(received,'recompute_received',recompute))
            return candidate._program_runtime(program,root,evidence_only=True),doc,r
    (selection,refs),before_doc,before_index=execute_runtime()
    check(selection is None and refs['one']['native_execution_conformance']['owned_input_metadata_conformance']['schema']=='hub_verified_owned_input_metadata_join_v1',
          'full_actual_Controller_program_runtime_owned_branch_reaches_outcome_and_conformance')
    check('research_input_artifact'not in before_doc and 'deterministic_validator_metadata'not in before_doc and
          (inbox/row['stored_as']).read_bytes()==encoded(before_doc), 'whole_Controller_keeps_original_document_bytes')
    check(candidate.state_evidence_projection(refs)['one']['native_execution_conformance']['owned_input_metadata_conformance']==refs['one']['native_execution_conformance']['owned_input_metadata_conformance'],
          'existing_STATE_projection_preserves_typed_reference')
    refuse(lambda:execute_runtime(failed_recompute=True),'original_recompute_failure_never_bypassed','SYNTHETIC_ORIGINAL_RECOMPUTE_REFUSED')
    check(execute_runtime(legacy=True)[0][1]['one']['native_execution_conformance'].get('owned_input_metadata_conformance')is None,
          'legacy_valid_identity_path_still_passes_without_owned_view')
    refuse(lambda:execute_runtime(legacy=True,artifact_present=False),'legacy_missing_artifact_still_refuses','result_research_input_identity')
    refuse(lambda:execute_runtime(legacy=True,metadata=False),'legacy_missing_validator_still_refuses','result_validator_identity')

raw_candidate=Path(candidate.__file__).read_bytes()
tree=ast.parse(raw_candidate)
helper=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='owned_received_identity_view')
check(helper.args.defaults==[]and helper.args.kw_defaults==[], 'new_helper_adds_no_Path_or_other_defaults')
before_tree=ast.parse((RUN/'research_program_controller.py').read_bytes())
old={n.name:ast.dump(n,include_attributes=False)for n in before_tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
new={n.name:ast.dump(n,include_attributes=False)for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
check([n for n in old if old[n]!=new[n]]==['_program_runtime']and set(new)-set(old)=={'owned_received_identity_view'},
      'all_original_functions_except_program_runtime_exact_AST')
print(json.dumps({'schema':'author_owned_identity_Controller_actual_functions_synthetic_boundaries_v1',
    'checks':checks,'passed':len(checks),'actual_capsule_source_graph_FD_and_full_Controller_body':True,
    'FT9_recompute_signed_resources_canonical_and_economic_success_are_explicit_fixtures':True,
    'Root_business_Windows_or_real_result_calls':False,'Source_sha256':sha(raw_candidate)},sort_keys=True))

