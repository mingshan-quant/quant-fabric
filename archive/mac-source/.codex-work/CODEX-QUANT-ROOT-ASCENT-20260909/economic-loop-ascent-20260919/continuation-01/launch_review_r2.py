"""One fresh native correction review, no resume/approval override/retry."""
import datetime
import hashlib
import json
from context import B, REMOTE, PY, run, save, stage_files

identity=json.loads((B/'successor-frozen/identity.json').read_bytes())
binding={**identity,'review_output_directory':REMOTE+'/independent-review-02',
    'builder_delivery':REMOTE+'/DELIVERY.r2.md',
    'prior_valid_acceptance':REMOTE+'/independent-review-01/acceptance-consumption-receipt.json',
    'prior_governance_receipt':REMOTE+'/independent-review-01/governance-receipt.json',
    'prior_reviewer_session_id':'20260920_082033_997b19',
    'receiver_behavior_test_entrypoint':REMOTE+'/receiver-r5/qualify.py',
    'repair_transaction_test_entrypoint':REMOTE+'/repair3-preparation/qualify.py',
    'unchanged_helper_handoff':REMOTE.rsplit('/',1)[0]+'/acceptance-preparation/MAIN-HANDOFF.md',
    'current_source':'/opt/quant-fabric/10_scripts',
    'governance_receiver':'existing sole observer and Hermes governance; no new scheduler'}
brief=(B/'review.instructions.r2.md').read_text()+'\n## Exact Target\n\n```json\n'+json.dumps(binding,indent=2)+'\n```\n'
with (B/'review.brief.r2.md').open('x') as stream:
    stream.write(brief)
request={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','continuation':'CONTINUATION-01-COMPLETION-CORRECTION',
    'delivery_identity':identity['delivery_identity'],'manifest_sha256':identity['manifest_sha256'],
    'brief_sha256':hashlib.sha256(brief.encode()).hexdigest(),'concurrency':1,'max_turns':32,
    'native_seconds':1200,'outer_seconds':1260,'automatic_retry':False,'approval_override':False,
    'economic_attempts':0,'reviewer_decision':'NOT_PRESCRIBED'}
save('review-request-r2.json',request)
save('review-stage-r2.json',stage_files([B/p for p in ('review.brief.r2.md','review.instructions.r2.md','review-request-r2.json','review_runner_r2.py')]))
result=run('BASE='+repr(REMOTE)+'\nPY='+repr(PY)+r'''
import datetime,json,os,subprocess
from pathlib import Path
B=Path(BASE);assert not (B/'independent-review-02').exists()
log=Path('/opt/quant-fabric/05_logs/hermes/economic-loop-ascent-c01-correction-review-20260920.log')
with log.open('xb') as stream:
 os.chmod(log,0o600)
 process=subprocess.Popen([PY,'-B',str(B/'review_runner_r2.py')],cwd=B,stdin=subprocess.DEVNULL,
  stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'supervisor_pid':process.pid,'log':str(log),'new_native_review':True,
 'old_sessions_resumed':False,'approval_bypass':False}))
''',45)
save('review-launch-r2.json',result)
print(json.dumps(result))
