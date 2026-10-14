"""Only private pure model transitions/frames and AST; no original app/Job runs."""
import ast,base64,hashlib,importlib,json,sys
from pathlib import Path
sys.dont_write_bytecode=True
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R/'runtime'))
from qf_ft9_kernel_parent_r7 import model
cases=[]
task=dict(task_id='synthetic-task',claim_id='synthetic-claim',worker_generation='synthetic-gen',params={'fee':.001})
boundary=dict(task_id=task['task_id'],claim_id=task['claim_id'],generation=task['worker_generation'])
state={'reservations':{task['task_id']:{'status':'STARTED','claim_id':task['claim_id'],'generation':task['worker_generation'],'old_charge':123}}}
ctx=dict(schema='typed_FT9_original_parent_context_v1',task_id=task['task_id'],claim_id=task['claim_id'],worker_generation=task['worker_generation'],params_sha256=model.digest(task['params']),grant_sha256='a'*64,runtime_ready_sha256='b'*64,parent_window_sha256='c'*64)
identity=dict(request_sha256='d'*64,request_bytes=12,context=ctx)
first,ref=model.intent(state,boundary,task,identity,preparation=True)
assert state['reservations'][task['task_id']].keys()=={'status','claim_id','generation','old_charge'}
try:model.intent(first,boundary,task,identity,preparation=True)
except ValueError:pass
else:raise AssertionError('prep replay')
first=model.terminal(first,boundary,task,ref,{'state':'UNKNOWN'},preparation=True)
second,ref2=model.intent(first,boundary,task,identity)
assert second['reservations'][task['task_id']]['old_charge']==123 and second['reservations'][task['task_id']]['status']=='STARTED'
assert second['reservations'][task['task_id']]['ft9_memory_preparation_r7']['state']=='UNKNOWN'
cases.append('prep_and_kernel_distinct_markers_replay_refused_old_charge_and_STARTED_retained')
for bad in [b'{"a":1,"a":2}',b'{"a":1e309}',b'{"a":NaN}',b'[]']:
 try:model.decode(bad,100)
 except ValueError:pass
 else:raise AssertionError(bad)
cases.append('duplicate_infinite_nonfinite_and_nonobject_frames_refused')
for value in ({'x':'z'*1048576},{'x':float('inf')},{'x':1<<5000}):
 try:model.input_bound(value)
 except ValueError:pass
 else:raise AssertionError('unbounded input')
cases.append('input_bounded_before_copy_and_serialization')
capsule=b'SYNTHETIC_NOT_ACTUAL_CAPTURE';frame=dict(schema='FT9_actual_memory_capture_r5',context=ctx,capsule_b64=base64.b64encode(capsule).decode(),capsule_sha256=model.sha(capsule),candidate={},execution_window_seconds=[100,101],runtime_identity={},stats_sha256='e'*64,metadata_sha256='f'*64,source_subset={},input_cut={},kernel_effect_mode='FINITE_SOURCE_LIMITED_WITH_ORIGINAL_PARENT_ACCOUNTING',**{k:False for k in model.FALSE_KEYS})
v=model.output(model.encoded(frame)+b'\n',0,identity,[100,101]);assert v['capsule']==capsule and v['state']=='CAPTURE_RETURNED'
cases.append('frame_association_only_is_not_arithmetic_authentication_verifier_still_required')
for label,change in [('wrong_context',{'context':dict(ctx,claim_id='synthetic-other')}),('future_clock',{'execution_window_seconds':[100,999]}),('capsule_drift',{'capsule_sha256':'0'*64}),('child_self_admission',{'resource_or_grant_qualified':True})]:
 try:model.output(model.encoded(dict(frame,**change))+b'\n',0,identity,[100,101])
 except ValueError:pass
 else:raise AssertionError(label)
 cases.append(label)
failure=dict(schema='FT9_finite_kernel_first_failure_r6',stage='INPUT_INVENTORY',predicate='CANDLE_SCALAR_NONFINITE_OR_TYPE',exception_class='Refusal',first_failure_preserved=True,raw_error_exported=False,effect_attempted=False,input_context={'file_ordinal':0,'row_ordinal':1,'column_ordinal':2},execution_eligible=False,automatic_retry=False)
assert model.output(model.encoded(failure)+b'\n',2,identity,[100,101])['state']=='REFUSED'
try:model.output(model.encoded(dict(failure,input_context={'path':'SYNTHETIC_PRIVATE'}))+b'\n',2,identity,[100,101])
except ValueError:pass
else:raise AssertionError('private context')
cases.append('bounded_child_first_failure_no_raw_path_context')
for code in ('FT9_capture_r5:nonfinite_result','FT9_finite_plan_r5:finite_two_day_range'):
 f=dict(failure,predicate=code)
 outcome=model.output(model.encoded(f)+b'\n',2,identity,[100,101])
 projection=model.parent_failure(ValueError('ft9_kernel_parent_r7:CHILD_REFUSED'),{'tree_exit_confirmed':True},outcome)
 assert projection['child_failure']==f and projection['first_failure_preserved'] is True and projection['predicate']=='CHILD_REFUSED'
cases.append('fixed_prefixed_child_first_failure_retained_without_raw_text')
for code in ('SYNTHETIC_ARBITRARY:private-path','FT9_capture_r5:unlisted'):
 try:model.output(model.encoded(dict(failure,predicate=code))+b'\n',2,identity,[100,101])
 except ValueError:pass
 else:raise AssertionError('unlisted child failure')
cases.append('unlisted_child_predicates_refused')
assert model.parent_failure(ValueError('SYNTHETIC_PRIVATE'),{},None)['first_failure_preserved'] is False
cases.append('unmapped_parent_does_not_claim_first_failure_preserved')
large_failure=dict(failure,input_context=dict(file_ordinal=255,row_ordinal=300000,column_ordinal=11))
assert model.output(model.encoded(large_failure)+b'\n',2,identity,[100,101])['child_failure']==large_failure
for key,bound in (('file_ordinal',256),('row_ordinal',2*1024*1024),('column_ordinal',12)):
 try:model.output(model.encoded(dict(failure,input_context=dict(failure['input_context'],**{key:bound})))+b'\n',2,identity,[100,101])
 except ValueError:pass
 else:raise AssertionError('ordinal source bound')
cases.append('child_failure_ordinals_bound_by_encoded_file_not_execution_row_budget')
for f in (R/'runtime').rglob('*.py'):compile(f.read_bytes(),str(f),'exec',dont_inherit=True)
parent=(R/'runtime/qf_ft9_kernel_parent_r7/parent.py').read_text();entry=(R/'runtime/qf_ft9_kernel_parent_r7/entry.py').read_text();prep=(R/'runtime/qf_ft9_kernel_parent_r7/preparation.py').read_text()
assert parent.index('prep_intent=commit_marker')<parent.index('preparation.prepare_inputs')<parent.index('scope.launch')
assert 'MAX_SECONDS=120' in parent and 'CLEANUP_SECONDS=2.0' in parent and 'model.MAX_OUTPUT+1' in parent and '256*1024' in parent and 'shell=False' in parent
assert 'verifier.run(verifier.prepare' in parent and 'preparation.persist_capture' in parent
assert 'len(model.encoded(response))<=256*1024' in entry
cases.append('actual_fixed_Job_parent_prep_intent_before_effect_two_owned_jobs_and_compact_ACK_source_order')
for name in ('_run_structured_backtest','_execute_freqtrade_min_backtest'):
 old=(R/f'integration/{name}.original.txt').read_text();new=(R/f'integration/{name}.forward.txt').read_text()
 lines=new.splitlines(keepends=True);remove=[]
 for i,line in enumerate(lines):
  if line.strip().startswith('if params.get("freqtrade_version") == "2026.9"'):remove.extend(range(i,i+(3 if name=='_run_structured_backtest' else 2)))
 assert ''.join(line for i,line in enumerate(lines) if i not in remove)==old
cases.append('two_actual190_callsite_inverses_keep_original_other_bytes')
verifier=(R/'runtime/qf_ft9_kernel_parent_r7/verifier_r4/qf_ft9_verifier_job_r4.py').read_text()
assert "for own in (sys.modules[__name__],model,parent):loaded.module(own)" in verifier and '__slots__=' not in verifier
assert parent.index('verifier.modules()')<parent.index('verifier.run(verifier.prepare')
assert "marker_outcome['child_failure']=outcome['child_failure']" in parent
cases.append('qualified_verifier_dispatch_and_child_failure_in_terminal_marker')
# Whole closure uses existing cache semantics and explicit known limit, never
# labels that source limitation a real deployment success.
assert 'cache.existing_artifact' in prep and 'no_new_data_materialization=True' in prep and 'WriteFile' in prep and 'CloseHandle' in prep
import re
prep_ast=ast.parse(prep)
patterns=[n.value for n in ast.walk(prep_ast) if isinstance(n,ast.Constant) and isinstance(n.value,str) and n.value.startswith('[A-Za-z0-9][A-Za-z0-9_.-]')]
assert len(patterns)==1 and re.fullmatch(patterns[0],'fixed-bundle.json') and not re.fullmatch(patterns[0],'../fixed-bundle.json') and not re.fullmatch(patterns[0],'fixed-bundle\\.json')
cases.append('original_metadata_literal_basename_accepts_json_and_refuses_path_or_backslash')
kernel=(R/'runtime/qf_ft9_kernel_parent_r7/kernel_r6/qf_ft9_kernel_entry_r5.py').read_text()
command=(R/'runtime/qf_ft9_kernel_parent_r7/kernel_r6/qf_ft9_kernel_command_r5.py').read_text()
assert 'stable(source.lstat())==stable(before)' in kernel and 'source.lstat()==before' not in kernel
assert "ENTRY_SHA='"+hashlib.sha256(kernel.encode()).hexdigest()+"'" in command
assert "COMMAND_SHA='"+hashlib.sha256(command.encode()).hexdigest()+"'" in parent
cases.append('kernel_initial_fixed_source_read_stable_physical_shape_and_exact_forward_pins')
bootstrap=(R/'runtime/qf_ft9_kernel_parent_r7/kernel_r6/FT9_KERNEL_BOOTSTRAP.source.txt').read_text()
compile(bootstrap,'fixed_bootstrap','exec',dont_inherit=True)
assert 'shape(os.fstat(handle.fileno()))==shape(before)' in bootstrap and 'path.stat()==before' not in bootstrap
assert "BOOTSTRAP_SHA='"+hashlib.sha256(bootstrap.encode()).hexdigest()+"'" in command
cases.append('bootstrap_bounded_hash_open_read_final_handle_and_path_stability_without_atime')
for text in (parent,verifier):
 assert 'if thread.ident is None:continue' in text
 assert 'try:thread.join(max(0,cleanup_deadline-time.monotonic()))' in text
 assert 'except BaseException as exc:\n    if failure is None:failure=exc' in text
 assert text.index('scope.finish(timeout=')<text.index('if thread.ident is None:continue')
cases.append('both_jobs_cleanup_skip_unstarted_threads_and_preserve_original_failure')
result=dict(schema='FT9_kernel_parent_r7_plain_source_author',tests=len(cases),cases=cases,original_Worker=False,Job=False,Thread=False,API=False,producer=False,vendor=False,RuleR2_replayed=False,source_only=True)
(R/'AUTHOR_RESULTS.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
