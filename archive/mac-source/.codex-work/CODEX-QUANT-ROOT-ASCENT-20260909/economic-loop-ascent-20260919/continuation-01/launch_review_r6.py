"""One independent R7 delta review, with earlier genuine checks available."""
import datetime
import hashlib
import json
from context import B, REMOTE, PY, run, save, stage_files

identity=json.loads((B/'material-frozen/identity.json').read_bytes())
prior=json.loads((B/'independent-review-05/exit.json').read_bytes())
if prior['returncode']!=0:raise ValueError('reconcile_previous_review')
binding={**identity,'continuation_directory':REMOTE,'output_directory':REMOTE+'/independent-review-06',
         'entrypoint':REMOTE+'/independent-review-entrypoint.md'}
brief=(B/'review.instructions.r6.md').read_text()+'\n```json\n'+json.dumps(binding,indent=2)+'\n```\n'
with (B/'review.brief.r6.md').open('x') as stream:stream.write(brief)
runner=(B/'review_runner_r4.py').read_text().replace('independent-review-04','independent-review-06').replace('review.brief.r4.md','review.brief.r6.md').replace('review-request-r4.json','review-request-r6.json').replace('grammar-frozen/identity.json','material-frozen/identity.json')
with (B/'review_runner_r6.py').open('x') as stream:stream.write(runner)
request={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
 'delivery_identity':identity['delivery_identity'],'manifest_sha256':identity['manifest_sha256'],
 'brief_sha256':hashlib.sha256(brief.encode()).hexdigest(),'scope':'R7 delta independent tests plus qualified original scope decision/consumption',
 'concurrency':1,'max_turns':48,'native_seconds':1200,'automatic_retry':False,'approval_override':False,'economic_attempts':0}
save('review-request-r6.json',request)
save('review-stage-r6.json',stage_files([B/p for p in ('review.instructions.r6.md','review.brief.r6.md','review_runner_r6.py','review-request-r6.json')]))
result=run('BASE='+repr(REMOTE)+'\nPY='+repr(PY)+'\n'+r'''
import datetime,json,os,subprocess
from pathlib import Path
B=Path(BASE)
if not (B/'independent-review-05/exit.json').exists() or (B/'independent-review-06').exists():raise ValueError('review_reconcile')
log=Path('/opt/quant-fabric/05_logs/hermes/economic-loop-ascent-c01-material-review-20260920.log')
with log.open('xb') as f:
 os.chmod(log,0o600)
 p=subprocess.Popen([PY,'-B',str(B/'review_runner_r6.py')],cwd=B,stdin=subprocess.DEVNULL,
                    stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'log':str(log),
 'old_session_resumed':False,'approval_bypass':False,'direct_research_dispatch':False}))
''',45)
save('review-launch-r6.json',result)
print(json.dumps(result))
