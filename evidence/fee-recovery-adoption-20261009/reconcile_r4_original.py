"""Receive the reviewed R4 recovery and append once to the original budget journal."""
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

B=Path(__file__).resolve().parent
proof=(B/'fee-review/R3/postrun-diagnostic/INDEPENDENT_CONCLUSION.json').read_bytes()
PROOF='ab4738d4820c7f18938b538b0b4cb9aa0691883c93fb3a2668d9df3ea49c9643'
if hashlib.sha256(proof).hexdigest()!=PROOF:raise ValueError('review_pin')
code=r'''import base64,hashlib,json,os,pathlib,sys
from datetime import datetime,timezone
os.umask(0o077)
S=pathlib.Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009')
C=S/'fee-r4-installed/closure';R=C/'runtime'
M=(C/'manifest.json').read_bytes()
if hashlib.sha256(M).hexdigest()!='c84d3a6d29968c70f0690a2111ba6fe76cfe2293fa645090dc386c5402718599':raise ValueError('manifest')
m=json.loads(M)
for row in m['files']:
 p=C/pathlib.Path(row['path']).relative_to(m['namespace']);raw=p.read_bytes()
 if p.is_symlink() or len(raw)!=row['size_bytes'] or hashlib.sha256(raw).hexdigest()!=row['sha256']:raise ValueError('closure')
test=json.loads((S/'fee-r4-installed/RESULT.json').read_bytes())
if test['exit_code']!=0 or test['manifest_sha256']!=hashlib.sha256(M).hexdigest():raise ValueError('installed_result')
for key,name in [('stdout_sha256','stdout.txt'),('stderr_sha256','stderr.txt')]:
 if hashlib.sha256((S/'fee-r4-installed'/name).read_bytes()).hexdigest()!=test[key]:raise ValueError('test_output')
raw=base64.b64decode(sys.stdin.read(),validate=True)
if hashlib.sha256(raw).hexdigest()!='ab4738d4820c7f18938b538b0b4cb9aa0691883c93fb3a2668d9df3ea49c9643':raise ValueError('proof')
p=S/'repair02-independent-protocol-review.json'
if p.exists():
 if p.is_symlink() or p.read_bytes()!=raw:raise ValueError('proof_conflict')
else:
 with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
sys.path.insert(0,str(R))
import task_authority as a
from task_ledger import Ledger
ledger=Ledger(S,a.registration(S,require_fresh=False))
prior=ledger.rows();prior_status=ledger.status()
old_files={name:hashlib.sha256((S/'governance-repair-02'/name).read_bytes()).hexdigest() for name in ('provider-response.private','provider-observation.json','execution-terminal-cap100.json','physical-send-reservation.json','execution-native-result.private.json')}
def audit(event,args):
 if event in ('socket.connect','socket.connect_ex','subprocess.Popen','os.system'):raise PermissionError('offline_recovery_only')
sys.addaudithook(audit)
ref={'file':p.name,'sha256':hashlib.sha256(raw).hexdigest()}
first=ledger.reconcile_provider('governance-repair-02',legacy_review=ref)
middle=ledger.rows();second=ledger.reconcile_provider('governance-repair-02',legacy_review=ref)
after=ledger.rows();status=ledger.status()
if prior_status['reserved_or_committed_risk_micro_cny']!=4390912 or status['reserved_or_committed_risk_micro_cny']!=4390912:raise ValueError('risk_changed')
if len(after)!=len(middle) or first['sha256']!=second['sha256'] or second['replayed'] is not True:raise ValueError('replay')
if status['unknown_provider_stages']!=['governance'] or status['busy_stages']:raise ValueError('remote_inventory')
if any(hashlib.sha256((S/'governance-repair-02'/name).read_bytes()).hexdigest()!=h for name,h in old_files.items()):raise ValueError('old_file_changed')
result={'schema':'qf_r4_original_journal_recovery_adoption_v1','observed_utc':datetime.now(timezone.utc).isoformat(),'manifest_sha256':hashlib.sha256(M).hexdigest(),'review_sha256':ref['sha256'],'original_row_count':len(prior),'final_row_count':len(after),'first_replayed':first['replayed'],'replay_replayed':second['replayed'],'recovery_row_sha256':first['sha256'],'journal_head_sha256':after[-1]['sha256'],'old_response_files_unchanged':old_files,'before':prior_status,'after':status,'Provider_calls':0,'new_resource_grant':False,'formal_research_acceptance':False}
output=S/'repair02-r4-journal-recovery-adoption.json'
with os.fdopen(os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'w') as f:json.dump(result,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
print(json.dumps(result))
'''
command='/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -I -B -c '+shlex.quote(code)
p=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','cloud-hub-01',command],input=base64.b64encode(proof),capture_output=True,timeout=40)
result={'transport_exit_code':p.returncode,'stdout':p.stdout.decode(),'stderr':p.stderr.decode(),'observed_utc':datetime.now(timezone.utc).isoformat()}
with (B/'repair02-r4-journal-recovery-adoption.transport.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n')
if p.returncode: print(json.dumps(result));raise SystemExit(p.returncode)
value=json.loads(p.stdout)
with (B/'repair02-r4-journal-recovery-adoption.json').open('x') as f:json.dump(value,f,sort_keys=True,indent=2);f.write('\n')
print(json.dumps(value))
