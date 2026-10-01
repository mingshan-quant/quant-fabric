"""Read only the accepted parent resources/captures; never launch native/API."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

HERE = Path(__file__).resolve().parent
REMOTE = r'''
import datetime,hashlib,json,pathlib,types
root=pathlib.Path('/opt/quant-fabric')
base=root/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
def pin(p):return dict(path=str(p.relative_to(root)),sha256=hashlib.sha256(p.read_bytes()).hexdigest(),bytes=p.stat().st_size)
guard_path=base/'choices-compat-r16/operating_resource.py'
assert pin(guard_path)['sha256']=='b0d68e61cc504158039bdfa64774ffbabc026f3e86bfcb75cea0f502f07fbf50'
guard=types.ModuleType('independent_readonly_guard');guard.__file__=str(guard_path)
exec(compile(guard_path.read_bytes(),str(guard_path),'exec'),guard.__dict__)
config_path=root/'09_configs/research_settlement_receiver.json'
config=json.loads(config_path.read_bytes())
context=guard.validate(root,config['operating_resource_revision'],observe=True)
revision=context['revision']
eid=json.loads(guard.checked(root,revision['event']))['event_id']
captures={'qualification':base/'independent-intake-review-r16/capture',
 'governance':base/'typed-choices-recovery-r16'/eid/'governance/capture',
 'acceptor':base/'typed-choices-recovery-r16'/eid/'acceptor/capture'}
rows=list(revision['historical_debits'])
for name,purpose in revision['purposes'].items():
 receipts=list(captures[name].glob('*/*/receipt.json'));assert len(receipts)==1
 rows.append(dict(intent={k:v for k,v in pin(root/guard.intent_rel(purpose)).items() if k!='bytes'},
  receipt={k:v for k,v in pin(receipts[0]).items() if k!='bytes'}))
assert len(rows)==18
observed=[]
for row in rows:
 intent=json.loads(guard.checked(root,row['intent']))
 receipt_path=root/row['receipt']['path'];receipt=json.loads(guard.checked(root,row['receipt']))
 binding=receipt['binding'];execution=receipt['execution']
 assert binding['run_id']==intent['unit'].removeprefix('qf-native-')
 assert binding['authorization_ref']==intent['authorization_ref']
 assert binding['task_id']=='CODEX-QUANT-ROOT-ASCENT-20260909'
 assert binding['source_id']=='existing-hermes-governance-acceptor'
 assert receipt['authority']=='capture_only_not_acceptance'
 capture_manifest=json.loads(guard.captured(receipt_path,dict(file='manifest.json',sha256=receipt['manifest_sha256'])))
 assert capture_manifest['binding']==binding and capture_manifest['schema']=='native-run/v1'
 assert json.loads(guard.raw(receipt_path.parent/'execution.json'))==execution
 assert execution['raw_complete'] is True and execution['origin']=='observed_process'
 assert type(execution['native_exit_code']) is int
 stream_pins=[]
 for name in ('stdout','stderr'):
  guard.captured(receipt_path,receipt['raw'][name])
  stream_pins.append(pin(receipt_path.parent/receipt['raw'][name]['file']))
 if receipt.get('result_available') is True:
  guard.captured(receipt_path,receipt['result_slice'])
  stream_pins.append(pin(receipt_path.parent/receipt['result_slice']['file']))
 reason=execution['reason']
 assert (reason=='exited' and execution.get('error') is None and execution.get('wrapper_signal') is None
  or reason=='timeout' and execution['native_exit_code']==-9 and intent['unit'] in
  ('qf-native-consumer-migration-r11-qual','qf-native-consumer-choices-r16-qual'))
 observed.append(dict(references=row,binding=binding,execution=execution,
  capture_manifest=pin(receipt_path.parent/'manifest.json'),execution_file=pin(receipt_path.parent/'execution.json'),
  streams=stream_pins,result_available=receipt.get('result_available')))
guard.quiet(root,dict(run_id='expression-r17-qualification-qual',
 control='09_configs/research_settlement_receiver_state/scoped-reviews-r17/expression-r17-qualification-qual'))
runtime_files=[base/'expression-r17'/p for p in
 ('resource_runtime.py','review/manifest.json','review/resource.json','review/native-history.json')]
print(json.dumps(dict(at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
 role='INDEPENDENT_READ_ONLY_NOT_ACCEPTANCE',config=pin(config_path),
 expires_at=config['expires_at'],authorization=config['authorization'],
 parent_resource=config['operating_resource_revision'],original_guard=pin(guard_path),
 original_entry=pin(base/'choices-compat-r16/operating_entry.py'),
 immutable_runner=pin(root/'10_scripts/research_settlement_runner_r1.py'),
 native_invocation=pin(base/'choices-compat-r16/native-invocation.json'),
 native_args=json.loads((base/'choices-compat-r16/native-invocation.json').read_bytes())['args'],
 parent_actual_validate_observe=True,quiet_actual=True,inventory_count=len(context['inventory']),
 history=observed,r17_files=[dict(path=str(p.relative_to(root)),exists=p.exists(),
 identity=pin(p) if p.is_file() else None) for p in runtime_files],
 paid_or_sign_or_prod_execution=False)))
'''

def main():
    command='/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(REMOTE)
    result=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','cloud-hub-01',command],
        capture_output=True,timeout=60)
    if result.returncode:
        raise RuntimeError(result.stderr.decode()[:2000])
    value=json.loads(result.stdout)
    target=HERE/('resource-capture-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
    target.write_bytes(result.stdout)
    print(json.dumps(dict(path=str(target),sha256=hashlib.sha256(result.stdout).hexdigest(),
        at=value['at_utc'],history=len(value['history']),inventory=value['inventory_count'],
        expires_at=value['expires_at'],quiet=value['quiet_actual'],r17_files=value['r17_files'])))

if __name__=='__main__':main()
