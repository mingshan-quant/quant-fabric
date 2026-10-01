"""Deploy the reviewed notification-only diff with locked CAS and raw preimage."""
import hashlib,json
from context import B,REMOTE,run,save,stage_files

scope=B/'delivery-reliability'
files=[B/'program_activation.py',scope/'test_delivery_reliability.py',
       scope/'candidate/10_scripts/canonical_delivery_registry.py',
       scope/'evidence/initial/10_scripts/canonical_delivery_registry.py',
       scope/'evidence/initial/10_scripts/canonical_delivery_notification_dispatch.py',
       scope/'evidence/candidate-tests-final.json',scope/'evidence/preimage-tests-final.json',
       scope/'evidence/scope-checks.json',scope/'delivery-reliability.patch',scope/'HANDOFF.md']
save('notification-stage-receipt.json',stage_files(files))
code='BASE='+repr(REMOTE)+r'''
import datetime,fcntl,hashlib,importlib.util,json,os,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');BASE=Path(BASE);D=BASE/'notification-deployment'
spec=importlib.util.spec_from_file_location('activation_io',BASE/'program_activation.py')
io=importlib.util.module_from_spec(spec);spec.loader.exec_module(io)
tests=subprocess.run([sys.executable,'-B',str(BASE/'delivery-reliability/test_delivery_reliability.py')],
 capture_output=True,text=True,timeout=180,cwd=BASE)
assert tests.returncode==0,tests.stderr[-3000:]
test_proof={'returncode':tests.returncode,'stdout':tests.stdout,'stderr':tests.stderr}
target=R/'10_scripts/canonical_delivery_registry.py'
dispatch=R/'10_scripts/canonical_delivery_notification_dispatch.py'
expected='0461dbc3cb243adf37a12d738d05dd34ffb0f9d26621f648f4d8bf88c1d63510'
wanted='e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff'
candidate=(BASE/'delivery-reliability/candidate/10_scripts/canonical_delivery_registry.py').read_bytes()
assert io.sha(candidate)==wanted
assert io.sha(dispatch.read_bytes())=='f99a846828ff4c82516ba7b2a67c3ceb3a86637d1ba7a14564d7aabcef3fb061'
compile(candidate,str(target),'exec')
with io.lock(R/'14_ledgers/.canonical_delivery_notification_dispatch.lock'),io.lock(R/'14_ledgers/.canonical_delivery_registry.lock'):
 before=target.read_bytes()
 assert io.sha(before) in (expected,wanted),'concurrent_registry_code_change'
 receipt=D/'receipt.json'
 if io.sha(before)==wanted:
  assert receipt.is_file(),'unreceipted_existing_candidate'
  out=json.loads(receipt.read_bytes());out['replay']=True
 else:
  D.mkdir(parents=True,exist_ok=True)
  io.frozen(D/'canonical_delivery_registry.preimage.py',before)
  io.frozen(D/'tests-before-deployment.json',io.encoded(test_proof))
  ledger=R/'14_ledgers/canonical_delivery_registry.jsonl'
  state=R/'14_ledgers/canonical_delivery_registry_state.json'
  ledger_before={'sha256':io.sha(ledger.read_bytes()),'bytes':ledger.stat().st_size}
  state_before=json.loads(state.read_bytes())
  io.replace_checked(target,before,candidate)
  try:
   assert io.sha(target.read_bytes())==wanted
   assert io.sha(ledger.read_bytes())==ledger_before['sha256']
   out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'status':'DEPLOYED_NOTIFICATION_ACK_ONLY','path':str(target),
        'before_sha256':expected,'after_sha256':wanted,
        'preimage':str(D/'canonical_delivery_registry.preimage.py'),
        'registry_ledger_unchanged':True,'ledger_before':ledger_before,
        'pending_notifications_before':state_before.get('pending_notification_count'),
        'canonical_accepted_before':state_before.get('canonical_accepted_count'),
        'independent_acceptance':'PENDING','natural_ack_proof':'PENDING_NEXT_REAL_DELIVERY',
        'service_restart':False,'changed_functions':['acknowledge_notification'],
        'acceptance_criteria_changed':False,'tests':test_proof}
   io.frozen(receipt,io.encoded(out))
  except BaseException:
   if not receipt.exists():io.replace_checked(target,candidate,before)
   raise
print(json.dumps(out))
'''
v=run(code,240);save('notification-deploy-receipt.json',v)
print(json.dumps({k:v[k] for k in v if k!='tests'},ensure_ascii=False))
