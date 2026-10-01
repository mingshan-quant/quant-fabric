"""Invoke only the existing reserved delivery wrapper, after cold-read qualification."""
import json
from context import B, REMOTE, run, save

if (B/'report-late-initial-delivery.json').exists():
    raise SystemExit('receipt_exists_no_repeat')
value = run('BASE='+repr(REMOTE)+'\n'+r'''
import datetime,hashlib,json,os,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
sys.path.insert(0,str(R/'10_scripts'));import operating_report as report
folder=R/'04_reports/operating_daily/qf-daily-20260920-bj0600'
def ref(p):
 raw=p.read_bytes();return {'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
wrapper=R/'09_configs/hermes/scripts/daily_report_deliver_existing.sh'
assert ref(wrapper)['sha256']=='8188c2728b24f90a5b8af1e3bb5ddca9b6a08e2a62a27902b8ca9fba429eeb9e'
assert ref(R/'10_scripts/operating_report.py')['sha256']=='51fc2291b0c75417113c12905b15487542f5aa255a6f27676e86a34ececaec75'
ready=report.read_ready(folder,report.stamp('2026-09-19T22:00:00+00:00'))
assert ready and ready[0]['revision']==3
assert not (folder/'delivery.json').exists(),'existing_intent_no_automatic_retry'
assert not (folder/'delivery_message.md').exists(),'existing_message_requires_reconciliation'
guard=report.native_sender(R).preflight(ready[1])
before={str(p):ref(p)['sha256'] for p in [folder/'seal.json',*sorted((folder/'revisions').glob('*'))] if p.is_file()}
started=datetime.datetime.now(datetime.timezone.utc).isoformat()
env=dict(os.environ,HERMES_HOME=str(R/'09_configs/hermes'))
try:
 proc=subprocess.run(['bash',str(wrapper)],capture_output=True,text=True,timeout=80,env=env)
 execution={'exit_code':proc.returncode,'stdout':proc.stdout[-2000:],'stderr_present':bool(proc.stderr),'stderr_sha256':hashlib.sha256(proc.stderr.encode()).hexdigest()}
except subprocess.TimeoutExpired:
 execution={'exit_code':None,'status':'OUTER_TIMEOUT_RECONCILE_NO_RETRY'}
receipt=json.loads((folder/'delivery.json').read_bytes()) if (folder/'delivery.json').is_file() else None
out={'started_at':started,'finished_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'scope':'late initial delivery through existing reserved wrapper; no schedule change',
 'wrapper':ref(wrapper),'preflight':guard,'execution':execution,'receipt':receipt,
 'receipt_ref':ref(folder/'delivery.json') if receipt else None,
 'message_ref':ref(folder/'delivery_message.md') if (folder/'delivery_message.md').is_file() else None,
 'history_unchanged':all(ref(Path(p))['sha256']==h for p,h in before.items()),
 'recipient_read':'UNKNOWN','independent_acceptance':False}
print(json.dumps(out))
''',100)
save('report-late-initial-delivery.json',value)
print(json.dumps(value,ensure_ascii=False,indent=2))
