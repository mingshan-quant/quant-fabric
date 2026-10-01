"""Same-request correction: JSON-native custody keys, no retry or ticket refund."""
import base64
import hashlib
import json
import sys
from pathlib import Path
B=Path(__file__).resolve().parent;C=B.parent;sys.path.insert(0,str(C))
from context import run,save,REMOTE,SSH
SSH.insert(1,'-C')
raw=(B/'candidate/research_development_feedback.py').read_bytes()
out=run('BASE='+repr(REMOTE+'/r48-continuation')+'\nDATA='+repr(base64.b64encode(raw).decode())+'\n'+r'''
import base64,datetime,fcntl,hashlib,json,sys
from contextlib import ExitStack
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);sys.path.insert(0,str(R/'10_scripts'))
import research_development_supply as s
sha=lambda raw:hashlib.sha256(raw).hexdigest()
with ExitStack() as stack:
 for p in (Path('/run/lock/quant-fabric-research-observer.lock'),R/'14_ledgers/.research_program_admission.lock',R/'14_ledgers/.research_development_supply.lock'):
  f=stack.enter_context(p.open('r+'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 p=R/'10_scripts/research_development_feedback.py';old=p.read_bytes();new=base64.b64decode(DATA)
 if sha(old)!='01bf6bd5984d97fc588c24ff23a0d2c483637c030f70bac0b1169b041f751430':raise ValueError('reconcile_source')
 q=R/'11_packages/research_supply/economic-loop-c01-governed-r10-child-01/requests/001/request.json';before=q.read_bytes()
 if sha(before)!='417be6a83d4fd68a0e30a475a5ceaf81958efbd7469717730b5b02872487b4a5':raise ValueError('request_changed')
 D=B/'json-roundtrip-correction';D.mkdir()
 s.frozen(D/'preimage.py',old);s.frozen(D/'corrected.py',new)
 compile(new,str(p),'exec');s.replace_checked(p,old,new)
 try:
  s.validate_request(json.loads(before)['task'],R)
  if q.read_bytes()!=before:raise ValueError('frozen_request_changed')
 except BaseException:
  s.replace_checked(p,new,old);raise
 receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'SAME_FROZEN_REQUEST_VALIDATES_AFTER_JSON_NATIVE_KEY_FIX',
   'source_before':sha(old),'source_after':sha(new),'request_sha256':sha(before),'request_unchanged':True,
   'source_cause':'tuple_result_identity_became_list_on_JSON_roundtrip','economic_retry':False,'new_request':False,
   'post_write_real_validate_request':'PASS','rollback_preimage':str(D/'preimage.py')}
 s.frozen(D/'receipt.json',s.encoded(receipt))
 print(json.dumps(receipt))
''',90)
save('r48-continuation/json-roundtrip-correction.json',out)
deploy=json.loads((B/'deploy-receipt.json').read_bytes())
deploy['receipt']['files']['research_development_feedback.py']=out['source_after']
deploy['receipt']['correction']=out
deploy['receipt']['revision']='r48-json-native-custody-r2'
save('r48-continuation/deploy-final-receipt.json',deploy)
print(json.dumps(out))
