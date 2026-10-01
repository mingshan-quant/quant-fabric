"""One real existing-native review intake after target freeze."""
import datetime
import hashlib
import json
from context import B,REMOTE,PY,run,save,stage_files

identity=json.loads((B/'frozen/identity.json').read_bytes())
binding={**identity,'review_output_directory':REMOTE+'/independent-review-01',
 'builder_delivery':REMOTE+'/DELIVERY.md','current_runtime_collector':REMOTE+'/collect_chain.py',
 'prior_acceptance':REMOTE.rsplit('/',1)[0]+'/canonical-consumption-proof.json',
 'unchanged_helper_handoff':REMOTE.rsplit('/',1)[0]+'/acceptance-preparation/MAIN-HANDOFF.md',
 'current_source':'/opt/quant-fabric/10_scripts',
 'governance_receiver':'existing Hermes governance and canonical delivery registry; not a new scheduler'}
brief=(B/'review.instructions.md').read_text()+'\n## Exact Frozen Target\n\n```json\n'+json.dumps(binding,indent=2)+'\n```\n'
(B/'review.brief.md').open('x').write(brief)
request={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','continuation':'CONTINUATION-01',
 'delivery_identity':identity['delivery_identity'],'manifest_sha256':identity['manifest_sha256'],
 'brief_sha256':hashlib.sha256(brief.encode()).hexdigest(),'concurrency':1,'max_turns':32,
 'native_seconds':1200,'outer_seconds':1260,'automatic_retry':False,'approval_override':False,
 'economic_attempts':0,'reviewer_decision':'NOT_PRESCRIBED'}
save('review-request.json',request)
save('review-stage.json',stage_files([B/p for p in ('review.brief.md','review.instructions.md','review-request.json','review_runner.py')]))
result=run('BASE='+repr(REMOTE)+'\nPY='+repr(PY)+r'''
import datetime,json,os,subprocess
from pathlib import Path
B=Path(BASE);assert not (B/'independent-review-01').exists()
log=Path('/opt/quant-fabric/05_logs/hermes/economic-loop-ascent-c01-review-20260919.log')
with log.open('xb') as f:
 os.chmod(log,0o600)
 p=subprocess.Popen([PY,'-B',str(B/'review_runner.py')],cwd=B,stdin=subprocess.DEVNULL,
   stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'supervisor_pid':p.pid,
 'log':str(log),'new_native_review':True,'old_sessions_resumed':False,'approval_bypass':False}))
''',45)
save('review-launch.json',result);print(json.dumps(result))
