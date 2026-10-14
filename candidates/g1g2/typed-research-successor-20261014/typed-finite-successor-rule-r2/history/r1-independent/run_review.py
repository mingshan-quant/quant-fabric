import ast,builtins,copy,hashlib,json,pathlib,sys,types
from datetime import datetime,timezone
sys.dont_write_bytecode=True
O=pathlib.Path(__file__).resolve().parent;C=O.parent/'typed-finite-successor-rule-r1'
M='6bd6e9829a2b8e429be61c68876a30a35303e3ca41a8836a6d2589624df7cb54'
def verify():
 raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()==M
 m=json.loads(raw);rows=m['members'] if isinstance(m.get('members'),list) else m['files']
 for r in rows:
  b=(C/r['path']).read_bytes();assert len(b)==r['bytes'] and hashlib.sha256(b).hexdigest()==r['sha256'] and hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==r['git_blob_sha1']
 assert len(rows)==89 and sum(r['bytes'] for r in rows)==1418465
 return dict(manifest_sha256=M,files=89,bytes=1418465,all_size_sha_gitblob_match=True)
before=verify();ce={}
def independent(e):
 rule=e['rule'];original=e['original'];root=e['root'];save=e['save']
 scope_ref={'path':'inputs/new-scope.json','sha256':'e'*64}
 r=copy.deepcopy(e['r']);r['max_new_epochs']=1
 ref=save('inputs/independent-one-epoch-rule.json',r)
 scope=dict(e['scope_live'],successor_rule=ref,catalog_sha256=rule.digest(r))
 original.delegation=lambda *a,**kw:(scope_ref,scope)
 prior=dict(copy.deepcopy(e['policy']),schema_version=original.SCHEMA,delegation=scope_ref,epoch=1,limits=r['per_instance_limits'],revocation_generation=scope['revocation_generation'])
 prior['predecessor']=e['prior_ref']
 prior_ref=save('inputs/independent-one-consumed-policy.json',prior)
 save(str(original.REGISTRY),{'development_supply':dict(prior_ref,enabled=True,grant={'path':'inputs/inert-grant.json','sha256':'f'*64})})
 publication=original.physical(root,original.policy_dir(prior)/'publication.json');publication.parent.mkdir(parents=True,exist_ok=True);publication.write_bytes(b'{}')
 original.verify_policy=lambda *a,**kw:{'total_reserved_executions':1}
 events=[]
 def resources(*a,**kw):events.append('RESOURCE_AFTER_ROLE_CAP');raise ValueError('INDEPENDENT_STOP_NO_RESOURCE_QUALIFICATION')
 original.runtime_resources=resources
 exact=rule.advance
 clean=exact(root,original,lambda *a:None)
 assert clean['status']=='FINITE_RULE_CAPACITY_EXHAUSTED' and events==[]
 old_namespace=rule.__builtins__;fake=dict(vars(builtins),sum=lambda values:0)
 rule.__builtins__=fake
 forged=types.FunctionType(exact.__code__,vars(rule),exact.__name__,exact.__defaults__,exact.__closure__)
 rule.__builtins__=old_namespace;rule.advance=forged
 try:
  assert forged.__builtins__ is fake and forged.__globals__ is vars(rule) and forged.__code__==exact.__code__
  rule.qualify_self((C/'runtime/qf_finite_successor_rule_r1.py').read_bytes(),C/'runtime/qf_finite_successor_rule_r1.py')
  qualified=True
  try:forged(root,original,lambda *a:None)
  except ValueError as error:assert str(error)=='INDEPENDENT_STOP_NO_RESOURCE_QUALIFICATION'
  else:raise AssertionError('forged path did not stop at resource seam')
  assert events==['RESOURCE_AFTER_ROLE_CAP']
 finally:rule.advance=exact
 rule.qualify_self((C/'runtime/qf_finite_successor_rule_r1.py').read_bytes(),C/'runtime/qf_finite_successor_rule_r1.py')
 ce.update(schema='independent_relative_rule_captured_builtins_counterexample_v1',actual_utc=datetime.now(timezone.utc).isoformat(),status='COUNTEREXAMPLE_REPRODUCED',source_qualification_passed=qualified,original_cap_result=clean['status'],forged_call_passed_exhausted_role_cap=True,foreign_sum_callback_effect='reports0 instead of actual current same-scope count1',resources_after_exhausted_cap=events,fixture='original rule complete advance CodeType, actual original pure constraints/frozen/lock scratch; reference/authority/predecessor/verify_policy/resource are declared non-native seams',issue_called=False,register_called=False,signature=False,actual_native_authority=False,production=False,Provider=False)
script=C/'verification/run.py';tree=ast.parse(script.read_bytes())
withs=[n for n in tree.body if isinstance(n,ast.With)];assert len(withs)==1
withs[0].body.append(ast.Expr(value=ast.Call(func=ast.Name(id='review_independent',ctx=ast.Load()),args=[ast.Call(func=ast.Name(id='globals',ctx=ast.Load()),args=[],keywords=[])],keywords=[])))
writes=[n for n in tree.body if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute) and n.value.func.attr=='write_text'];assert len(writes)==1 and 'AUTHOR_RESULTS.json' in ast.unparse(writes[0]);tree.body.remove(writes[0]);ast.fix_missing_locations(tree)
env={'__file__':str(script),'__name__':'__main__','review_independent':independent};exec(compile(tree,str(script),'exec',dont_inherit=True),env)
assert env['value']['tests']==33
(O/'AUTHOR_REPLAY.json').write_text(json.dumps(env['value'],indent=2)+'\n')
(O/'CAPTURED_BUILTINS_COUNTEREXAMPLE.json').write_text(json.dumps(ce,indent=2)+'\n')
after=verify();assert before==after
(O/'SOURCE_READBACK.json').write_text(json.dumps(dict(before=before,after=after),indent=2)+'\n')
print(json.dumps(dict(independent=ce['status'],author_tests=33)))
