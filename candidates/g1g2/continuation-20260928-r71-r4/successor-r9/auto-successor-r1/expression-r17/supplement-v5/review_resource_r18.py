"""Read-only exact R18 resource delta snapshot; no prepare/run/native calls."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
REMOTE=r'''
import datetime,hashlib,json,pathlib,types
root=pathlib.Path('/opt/quant-fabric')
old=root/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
here=old/'rollout-r18'
def pin(p):
 assert p.resolve()==p and p.is_file() and p.stat().st_size<=2097152
 data=p.read_bytes()
 return dict(path=str(p.relative_to(root)),sha256=hashlib.sha256(data).hexdigest(),bytes=len(data))
paths=[here/'resource_runtime.py',old/'resource_runtime.py',root/'09_configs/research_settlement_receiver.json',
 here/'review/manifest.json',here/'review/resource.json',here/'review/native-history.json']
out=dict(at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
 role='BOUNDED_READ_ONLY_RESOURCE_R18_DELTA_NOT_ACCEPTANCE',
 files=[dict(path=str(p.relative_to(root)),exists=p.exists(),identity=pin(p) if p.is_file() else None) for p in paths],
 prepare_run_native_called=False,paid_calls=0,signatures=0,production_writes=0)
config=json.loads((root/'09_configs/research_settlement_receiver.json').read_bytes())
out['receiver_expires_at']=config['expires_at']
out['receiver_authorization']=config['authorization']
source=here/'resource_runtime.py'
manifest=here/'review/manifest.json'
if (here/'review/resource.json').exists():
 assert pin(source)['sha256']==EXPECTED_PIN
 R=types.ModuleType('independent_r18_readonly_custody');R.__file__=str(source)
 exec(compile(source.read_bytes(),str(source),'exec',dont_inherit=True),R.__dict__)
 _,guard=R.retained()
 resource=json.loads(R.raw(here/'review/resource.json'))
 history=json.loads(R.checked(resource['historical_debits']))
 original_manifest=json.loads(R.raw(old/'review/manifest.json'))
 original_resource=original_manifest['scoped_review_resource']
 original_history=json.loads(R.checked(original_resource['historical_debits']))
 assert history[:18]==original_history and len(history)==19
 assert resource['limits']==dict(historical_debits=19,additional_calls=2,global_total=21,
  parallel=1,paid_retries=0,max_turns=48,per_native_seconds=450)
 assert resource['purposes']==['expression-r18-qualification-qual','expression-r18-runtime-qual']
 assert resource['superseded_unreserved_purpose']=='expression-r17-runtime-qual'
 assert all(resource[k] is False for k in ('economic_allocation','refund','refill'))
 assert R.checked(resource['original_config'])==(root/'09_configs/research_settlement_receiver.json').read_bytes()
 start=datetime.datetime.fromisoformat(resource['at'])
 end=datetime.datetime.fromisoformat(resource['expires_at'])
 assert start<end<=min(start+datetime.timedelta(hours=4),datetime.datetime.fromisoformat(config['expires_at']))
 custody=[]
 for row in history:
  intent=json.loads(R.checked(row['intent']));receipt_path=root/row['receipt']['path']
  receipt=json.loads(R.checked(row['receipt']));binding=receipt['binding'];execution=receipt['execution']
  assert binding['run_id']==intent['unit'].removeprefix('qf-native-')
  assert binding['authorization_ref']==intent['authorization_ref']
  assert binding['task_id']=='CODEX-QUANT-ROOT-ASCENT-20260909'
  assert binding['source_id']=='existing-hermes-governance-acceptor'
  assert receipt['authority']=='capture_only_not_acceptance'
  cm=json.loads(guard.captured(receipt_path,dict(file='manifest.json',sha256=receipt['manifest_sha256'])))
  assert cm['binding']==binding and cm['schema']=='native-run/v1'
  assert json.loads(R.raw(receipt_path.parent/'execution.json'))==execution
  assert execution['raw_complete'] is True and execution['origin']=='observed_process'
  for stream in ('stdout','stderr'):guard.captured(receipt_path,receipt['raw'][stream])
  if receipt.get('result_available') is True:guard.captured(receipt_path,receipt['result_slice'])
  assert (execution['reason']=='exited' and execution.get('error') is None and execution.get('wrapper_signal') is None
   or execution['reason']=='timeout' and execution['native_exit_code']==-9 and intent['unit'] in
   ('qf-native-consumer-migration-r11-qual','qf-native-consumer-choices-r16-qual'))
  custody.append(dict(intent=row['intent'],receipt=row['receipt'],unit=intent['unit'],
   exit_code=execution['native_exit_code'],reason=execution['reason'],capture_hashes_verified=True))
 inv=guard.inventory(root)
 old_runtime='09_configs/research_settlement_receiver_state/scoped-reviews-r17/expression-r17-runtime-qual/native-attempts/acceptor/launch-intent.json'
 assert old_runtime not in inv
 out.update(resource=resource,actual_history=custody,original_18_prefix_exact=True,
  old_runtime_unreserved=True,inventory_count=len(inv),actual_resource_custody_checked=True)
if manifest.exists() and (here/'review/resource.json').exists():
 # Call ONLY the reviewed read-only guard; no launcher/prepare entry.
 assert pin(source)['sha256']==EXPECTED_PIN
 R=types.ModuleType('independent_r18_readonly_validation');R.__file__=str(source)
 exec(compile(source.read_bytes(),str(source),'exec',dont_inherit=True),R.__dict__)
 try:
  _,_,resource,inventory=R.validate({k:v for k,v in pin(manifest).items() if k!='bytes'},observe=True)
  out['actual_validate_observe']=True
  out['resource']=resource
  out['inventory_count']=len(inventory)
  out['manifest_files_count']=len(json.loads(manifest.read_bytes())['files'])
 except Exception as exc:
  out['actual_validate_error']=type(exc).__name__+':'+str(exc)
else:
 out['actual_validate_observe']=False
 out['limitation']='R18 manifest not yet available; no actual full R18 validate/acceptance claim'
print(json.dumps(out))
'''

def main():
    source=ROOT/'resource_runtime_r18.py'
    source_sha=hashlib.sha256(source.read_bytes()).hexdigest()
    remote='EXPECTED_PIN='+repr(source_sha)+'\n'+REMOTE
    command='/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(remote)
    proc=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','cloud-hub-01',command],
        capture_output=True,timeout=30)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    (HERE/('resource-r18-'+stamp+'.stdout.txt')).write_bytes(proc.stdout)
    (HERE/('resource-r18-'+stamp+'.stderr.txt')).write_bytes(proc.stderr)
    if proc.returncode:raise RuntimeError(proc.stderr.decode()[:2000])
    value=json.loads(proc.stdout)
    value['local_source_sha256']=source_sha
    assert source_sha==hashlib.sha256(source.read_bytes()).hexdigest()
    path=HERE/('resource-r18-'+stamp+'.json')
    path.write_text(json.dumps(value,indent=2)+'\n')
    print(json.dumps({'evidence':str(path),'observed':value},ensure_ascii=False))

if __name__=='__main__':main()
