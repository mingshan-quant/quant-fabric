"""Only uncompleted independent obligations; no old-session revival."""
import datetime
import hashlib
import json
from context import B,REMOTE,PY,run,save,stage_files

identity=json.loads((B/'feasibility-frozen/identity.json').read_bytes())
if json.loads((B/'independent-review-07/exit.json').read_bytes())['returncode']!=0:raise ValueError('reconcile_prior_exit')
binding={**identity,'continuation_directory':REMOTE,'output_directory':REMOTE+'/independent-review-08'}
brief=(B/'review08.remaining.md').read_text()+'\n```json\n'+json.dumps(binding,indent=2)+'\n```\n'
with (B/'review.brief.r9.md').open('x') as f:f.write(brief)
runner=(B/'review_runner_r8.py').read_text().replace('independent-review-07','independent-review-08').replace('review.brief.r8.md','review.brief.r9.md').replace('review-request-r8.json','review-request-r9.json').replace("'36'","'48'")
with (B/'review_runner_r9.py').open('x') as f:f.write(runner)
request={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
 'delivery_identity':identity['delivery_identity'],'manifest_sha256':identity['manifest_sha256'],
 'brief_sha256':hashlib.sha256(brief.encode()).hexdigest(),'scope':'Only review07 remaining positive recovery, fresh natural readback, decision/signing/consumption',
 'max_turns':48,'native_seconds':900,'automatic_retry':False,'approval_override':False,'economic_attempts':0}
save('review-request-r9.json',request)
save('review-stage-r9.json',stage_files([B/p for p in ('review08.remaining.md','review.brief.r9.md','review_runner_r9.py','review-request-r9.json')]))
out=run('BASE='+repr(REMOTE)+'\nPY='+repr(PY)+'\n'+r'''
import datetime,json,os,subprocess
from pathlib import Path
B=Path(BASE)
if not (B/'independent-review-07/exit.json').exists() or (B/'independent-review-08').exists():raise ValueError('reconcile_review')
log=Path('/opt/quant-fabric/05_logs/hermes/economic-loop-ascent-c01-remaining-review-20260920.log')
with log.open('xb') as f:
 os.chmod(log,0o600)
 p=subprocess.Popen([PY,'-B',str(B/'review_runner_r9.py')],cwd=B,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'log':str(log),'old_session_resumed':False,'approval_bypass':False}))
''',45)
save('review-launch-r9.json',out)
print(json.dumps(out))
