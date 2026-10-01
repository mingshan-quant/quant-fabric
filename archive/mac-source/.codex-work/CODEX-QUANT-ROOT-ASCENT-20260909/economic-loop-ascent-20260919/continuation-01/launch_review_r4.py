"""Launch exactly one independent review of new frozen bytes, not old retries."""
import datetime
import hashlib
import json
from context import B, REMOTE, PY, run, save, stage_files

identity=json.loads((B/'grammar-frozen/identity.json').read_bytes())
assert json.loads((B/'independent-review-03/exit.json').read_bytes())['returncode']==0
binding={**identity,'continuation_directory':REMOTE,'output_directory':REMOTE+'/independent-review-04',
         'entrypoint':REMOTE+'/independent-review-entrypoint.md'}
brief=(B/'review.instructions.r4.md').read_text()+'\n```json\n'+json.dumps(binding,indent=2)+'\n```\n'
with (B/'review.brief.r4.md').open('x') as f:f.write(brief)
runner=(B/'review_runner_r3.py').read_text().replace('independent-review-03','independent-review-04').replace('successor-frozen','grammar-frozen').replace('review.brief.r3.md','review.brief.r4.md').replace('review-request-r3.json','review-request-r4.json').replace('terminal,file,code_execution','terminal,file')
with (B/'review_runner_r4.py').open('x') as f:f.write(runner)
request={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','delivery_identity':identity['delivery_identity'],
 'manifest_sha256':identity['manifest_sha256'],'brief_sha256':hashlib.sha256(brief.encode()).hexdigest(),
 'new_delta':'R6 revision01 / repair4; reuse prior independent tests','concurrency':1,'max_turns':48,
 'native_seconds':1200,'automatic_retry':False,'approval_override':False,'economic_attempts':0}
save('review-request-r4.json',request)
save('review-stage-r4.json',stage_files([B/p for p in ('review.brief.r4.md','review.instructions.r4.md','review-request-r4.json','review_runner_r4.py')]))
out=run('BASE='+repr(REMOTE)+'\nPY='+repr(PY)+r'''
import datetime,json,os,subprocess
from pathlib import Path
B=Path(BASE)
assert json.loads((B/'independent-review-03/exit.json').read_bytes())['returncode']==0
assert not (B/'independent-review-04').exists()
log=Path('/opt/quant-fabric/05_logs/hermes/economic-loop-ascent-c01-grammar-review-20260920.log')
with log.open('xb') as f:
 os.chmod(log,0o600)
 p=subprocess.Popen([PY,'-B',str(B/'review_runner_r4.py')],cwd=B,stdin=subprocess.DEVNULL,
  stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'log':str(log),
 'old_session_resumed':False,'approval_bypass':False,'new_frozen_delta':True}))
''',45)
save('review-launch-r4.json',out)
print(json.dumps(out))
