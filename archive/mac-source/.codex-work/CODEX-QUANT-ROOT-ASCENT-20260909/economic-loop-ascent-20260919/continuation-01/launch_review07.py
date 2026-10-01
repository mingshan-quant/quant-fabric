"""One bounded native delta review; no retry, approval override or old revival."""
import datetime
import hashlib
import json
from context import B, REMOTE, PY, run, save, stage_files

identity=json.loads((B/'feasibility-frozen/identity.json').read_bytes())
prior=json.loads((B/'independent-review-06/exit.json').read_bytes())
if prior['returncode']!=0:raise ValueError('reconcile_prior_review')
binding={**identity,'continuation_directory':REMOTE,'output_directory':REMOTE+'/independent-review-07',
         'entrypoint':REMOTE+'/independent-review-entrypoint.md'}
brief=(B/'review.instructions.r8.md').read_text()+'\n```json\n'+json.dumps(binding,indent=2)+'\n```\n'
with (B/'review.brief.r8.md').open('x') as f:f.write(brief)
runner=(B/'review_runner_r6.py').read_text().replace('independent-review-06','independent-review-07').replace('material-frozen/identity.json','feasibility-frozen/identity.json').replace('review.brief.r6.md','review.brief.r8.md').replace('review-request-r6.json','review-request-r8.json').replace("'1260s'","'960s'").replace("'1200'","'900'").replace("'48'","'36'")
with (B/'review_runner_r8.py').open('x') as f:f.write(runner)
request={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
 'delivery_identity':identity['delivery_identity'],'manifest_sha256':identity['manifest_sha256'],
 'brief_sha256':hashlib.sha256(brief.encode()).hexdigest(),'scope':'R8 scoped semantic guard/recovery/real result consumption and operational handoff',
 'concurrency':1,'max_turns':36,'native_seconds':900,'automatic_retry':False,'approval_override':False,'economic_attempts':0}
save('review-request-r8.json',request)
save('review-stage-r8.json',stage_files([B/p for p in ('review.instructions.r8.md','review.brief.r8.md','review_runner_r8.py','review-request-r8.json')]))
value=run('BASE='+repr(REMOTE)+'\nPY='+repr(PY)+'\n'+r'''
import datetime,json,os,subprocess
from pathlib import Path
B=Path(BASE)
if not (B/'independent-review-06/exit.json').exists() or (B/'independent-review-07').exists():raise ValueError('reconcile_review')
log=Path('/opt/quant-fabric/05_logs/hermes/economic-loop-ascent-c01-feasibility-review-20260920.log')
with log.open('xb') as f:
 os.chmod(log,0o600)
 p=subprocess.Popen([PY,'-B',str(B/'review_runner_r8.py')],cwd=B,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'log':str(log),'old_session_resumed':False,'approval_bypass':False,'direct_research_dispatch':False}))
''',45)
save('review-launch-r8.json',value)
print(json.dumps(value))
