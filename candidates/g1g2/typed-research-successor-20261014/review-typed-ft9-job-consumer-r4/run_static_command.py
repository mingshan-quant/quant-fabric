"""Fixed-source bytes/AST and command data only. Never run bootstrap or Job."""
import ast,copy,hashlib,importlib.util,json,sys
from pathlib import Path
sys.dont_write_bytecode=True
B=Path('/workspace/typed-research-successor-20261014');C=B/'typed-ft9-job-consumer-r4';OUT=Path(__file__).parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(n,v):(OUT/n).write_text(json.dumps(v,indent=2,sort_keys=True)+'\n')
rows=json.loads((C/'SOURCE_DEPENDENCIES.json').read_bytes())['members']
for path,r in rows.items():assert (B/path).stat().st_size==r['bytes'] and sha(B/path)==r['sha256']
for p in (C/'runtime/ft9_parent_r3/ft9_verifier_r2').glob('*.py'):
 assert p.read_bytes()==(B/'typed-ft9-capsule-forward-r2/runtime'/p.name).read_bytes()
for name in ('FT9_PURE_BOOTSTRAP.source.txt','qf_ft9_parent_verifier_r3.py'):
 assert (C/'runtime/ft9_parent_r3'/name).read_bytes()==(B/'typed-ft9-parent-entry-r3/runtime'/name).read_bytes()
path=C/'runtime/ft9_parent_r3/qf_ft9_parent_verifier_r3.py'
spec=importlib.util.spec_from_file_location('pure_fixed_command_review_r4',path);p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
candidate='D:/quant-fabric/freqtrade-candidates/synthetic'
e=dict(executable=candidate+'/.venv/Scripts/python.exe',prefix=candidate+'/.venv',base_prefix='C:/Python311',module_path=candidate+'/repo/freqtrade/__init__.py',client_path=candidate+'/repo/ft_client/freqtrade_client/__init__.py',python=[3,11,15],version='2026.9',module_version='2026.9',client_version='2026.9')
binding=dict(runtime_profile=p.PROFILE,version='2026.9',source_commit='1f394eaebc2f46a83d26971388628707802f8602',freqtradebot_sha256='74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294',source_readonly_required=True,candidate_path=candidate,layout={'python_exe':e['executable']},cwd='D:/quant-fabric/freqtrade-runtime/synthetic',expected_loaded=e,launch_checks={n:'a'*64 for n in (e['executable'],candidate+'/.venv/pyvenv.cfg',candidate+'/state.json')})
manifest={'files':[dict(path=p.RELATIVE+'/'+n,sha256=h) for n,h in p.PINS.items()]+[dict(path='FT9_PURE_BOOTSTRAP.source.txt',sha256=p.BOOTSTRAP_SHA)]}
cases=[]
def reject(name,v,m,code):
 try:p.command(v,m)
 except ValueError as exc:assert str(exc)=='ft9_parent_verifier:'+code;cases.append(dict(case=name,status='REFUSED',predicate=code))
 else:raise AssertionError(name)
command=p.command(binding,manifest);payload=json.loads(command['argv'][-2])
assert command['argv'][:5]==[e['executable'],'-I','-B','-S','-c'] and command['argv'][-1]==p.MODE
assert payload['verifier_entry']==str(C/'runtime/ft9_parent_r3/ft9_verifier_r2/qf_ft9_verifier_entry_r2.py') and command['execution_eligible'] is False
assert len(payload['checks'])==10 and set(payload)=={'checks','loaded','cwd','verifier_entry'}
cases.append(dict(case='fixed_READY_command_and_seven_asset_paths',status='PASS'))
for name,key,value,code in [('wrong_executable','layout',{'python_exe':'C:/outside/python.exe'},'original_ready_executable'),('wrong_source_commit','source_commit','0'*40,'original_read_binding_profile'),('C_workspace','cwd','C:/temp','original_D_workspace'),('empty_launch_checks','launch_checks',{},'original_read_binding_required'),('path_traversal_candidate','candidate_path','D:/quant-fabric/../outside','D_candidate')]:
 v=copy.deepcopy(binding);v[key]=value;reject(name,v,manifest,code)
v=copy.deepcopy(binding);v['expected_loaded']['prefix']=v['expected_loaded']['base_prefix'];reject('wrong_prefix',v,manifest,'original_ready_layout')
v=copy.deepcopy(binding);v['expected_loaded']['python']=[True,11,15];reject('bool_Python_version',v,manifest,'original_ready_python')
v=copy.deepcopy(binding);v['launch_checks'].pop(e['executable']);reject('missing_executable_pin',v,manifest,'missing_original_launch_object')
bad=copy.deepcopy(manifest);bad['files'][0]['sha256']='0'*64;reject('wrong_private_asset_hash',binding,bad,'manifest_private_verifier_pin')
bad=copy.deepcopy(manifest);bad['files'].append(bad['files'][0]);reject('duplicate_private_asset',binding,bad,'manifest_private_verifier_pin')
old=ast.parse((B/'typed-ft9-parent-entry-r3/upstream/runtime_binding.py').read_bytes())
oldtext=next(ast.literal_eval(n.value) for n in old.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='_BOOTSTRAP' for t in n.targets))
oldtree=ast.parse(oldtext);newtree=ast.parse(command['argv'][5])
for name in ('need','plain'):
 def node(tree):return next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name==name)
 assert ast.dump(node(oldtree),include_attributes=False)==ast.dump(node(newtree),include_attributes=False)
cases.append(dict(case='original_bootstrap_need_plain_AST_exact',status='PASS'))
body=command['argv'][5];assert 'runpy.run_path' in body and 'freqtrade_client' not in body and 'import freqtrade' not in body
assert 'sys.flags.no_site == 1' in body and 'pure_nosite_prefix_mismatch' in body and 'base_prefix_mismatch' in body and 'executable_mismatch' in body and 'python_mismatch' in body
cases.append(dict(case='static_bootstrap_fixed_mode_original_identity_no_vendor',status='PASS'))
job=ast.parse((C/'runtime/qf_ft9_verifier_job_r4.py').read_bytes());text=(C/'runtime/qf_ft9_verifier_job_r4.py').read_text()
methods={n.name:n for n in job.body if isinstance(n,ast.FunctionDef)}
assert [x.arg for x in methods['run'].args.args]==['prepared','request_bytes','execution_window']
assert text.index('prepared.used=True')<text.index('intent_sha=commit_marker')<text.index('scope=jobs.ProcessScope')<text.index('proc=scope.launch')
assert 'fresh=prepare(prepared.worker,prepared.task)' in text and "scope.launch(fresh.command['argv']" in text
assert text.index('scope.finish(')<text.index('outcome=model.output')<text.index('commit_marker(prepared,identity,intent_sha,marker_outcome)')
assert "result['tree_exit_confirmed'] and result['job_close_confirmed']" in text and "vars(cp).get('commit') is window.writer_hooks.get('commit')" in text
assert 'thread.join(max(0,cleanup_deadline-time.monotonic()))' in text and 'thread.start()' in text
cases.append(dict(case='static_Job_cleanup_counterparts_and_CP_order',status='PASS'))
scope=ast.parse((B/'typed-current-eligible-p-r8-r3/runtime/qf_typed_engine_r1/process_scope.py').read_bytes());cl=next(n for n in scope.body if isinstance(n,ast.ClassDef) and n.name=='ProcessScope')
finish=next(n for n in cl.body if isinstance(n,ast.FunctionDef) and n.name=='finish')
assert [a.arg for a in finish.args.args]==['self','timeout']
finishtext=ast.unparse(finish);assert 'tree_exit_confirmed=True' in finishtext.replace(' ', '') and 'close_succeeded' in finishtext and 'self.containment_established' in finishtext
cases.append(dict(case='original_finish_timeout_receipt_ABI_static',status='PASS'))
dump('STATIC_COMMAND_RESULTS.json',dict(status='PASS',tests=len(cases),cases=cases,dependency_files=len(rows),dependency_hashes_match=True,r2_runtime_exact_reuse=7,r3_command_bootstrap_exact_reuse=2,actual_READY=False,actual_manifest_authenticated=False,bootstrap_executed=False,Job_parent_imported=False,child_spawned=False,namespace_replaced=False,source_only=True))
print(json.dumps({'status':'PASS','tests':len(cases),'dependencies':len(rows)}))
