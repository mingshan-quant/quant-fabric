"""CAS the optional-field adapter; never invoke a production positive signer."""
import json
from context import B, REMOTE, run, save, stage_files

scope = B / 'acceptance-preparation/serialization'
files = [p for p in scope.rglob('*') if p.is_file()
         and not any(x in p.parts for x in ('.tmp', '__pycache__', 'portability-results'))]
save('acceptance-serialization-stage-r2.json', stage_files(files))
value = run('BASE=' + repr(REMOTE) + r'''
import datetime,importlib.util,json,subprocess,sys,tempfile,shutil
from pathlib import Path
B=Path(BASE);R=Path('/opt/quant-fabric');S=B/'acceptance-preparation/serialization'
D=B/'acceptance-serialization-deployment'
spec=importlib.util.spec_from_file_location('activation_io',B/'program_activation.py')
io=importlib.util.module_from_spec(spec);spec.loader.exec_module(io)
checks={
 'hub_canonical_accept.py':'b1198c421048ec3613cfa42ff326c67c46b90f1158a22fd051d884a8434e11b5',
 'canonical_delivery_registry.py':'e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff',
 'active_root_contract.py':'d6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68'}
new='b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d'
raw=(S/'candidate/hub_canonical_accept.py').read_bytes();assert io.sha(raw)==new
compile(raw,str(R/'10_scripts/hub_canonical_accept.py'),'exec')
with tempfile.TemporaryDirectory(prefix='qf-ascent-serialization-') as td:
 T=Path(td)/'fixture'
 shutil.copytree(S,T,ignore=shutil.ignore_patterns('.tmp','__pycache__'))
 p=subprocess.run([sys.executable,'-B',str(T/'run_offline_linux.py')],cwd=T,capture_output=True,text=True,timeout=90)
 receipts=list((T/'portability-results').glob('*/receipt.json'))
 fixture_receipt=json.loads(receipts[0].read_bytes()) if len(receipts)==1 else None
assert p.returncode==0,p.stderr[-2000:]
assert fixture_receipt and fixture_receipt['status']=='OFFLINE_TESTS_PASSED'
with io.lock(Path('/run/lock/quant-fabric-research-observer.lock')):
 assert all(io.sha((R/'10_scripts'/n).read_bytes())==v for n,v in checks.items()),'concurrent_source_change'
 assert not D.exists(),'existing_deployment_requires_reconciliation'
 D.mkdir()
 io.frozen(D/'builder-tests.json',io.encoded({'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'isolated_fixture_receipt':fixture_receipt}))
 target=R/'10_scripts/hub_canonical_accept.py';before=target.read_bytes()
 io.frozen(D/'hub_canonical_accept.preimage.py',before)
 io.replace_checked(target,before,raw)
 assert io.sha(target.read_bytes())==new
 assert all(io.sha((R/'10_scripts'/n).read_bytes())==v for n,v in checks.items() if n!='hub_canonical_accept.py')
 out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'DEPLOYED_OPTIONAL_FIELD_SERIALIZATION_ONLY',
      'path':str(target),'before_sha256':checks['hub_canonical_accept.py'],'after_sha256':new,
      'preimage':str(D/'hub_canonical_accept.preimage.py'),'unchanged_verifier_sha256':checks['canonical_delivery_registry.py'],
      'builder_tests':35,'real_key_read':False,'positive_signer_invoked':False,'criteria_changed':False,
      'service_restart':False,'independent_acceptance':'PENDING',
      'rollback':'CAS exact candidate to exact preimage; retain every receipt and ledger event; original rejection reproduced in isolated tests'}
 io.frozen(D/'receipt.json',io.encoded(out))
print(json.dumps(out))
''', 150)
save('acceptance-serialization-deployment.json', value)
print(json.dumps(value, indent=2))
