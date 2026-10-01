"""Finish an exhausted review in one bounded, fresh native session."""
import datetime
import hashlib
import json
from context import B, REMOTE, PY, run, save, stage_files

identity=json.loads((B/'successor-frozen/identity.json').read_bytes())
prior=json.loads((B/'independent-review-02/exit.json').read_bytes())
assert prior['returncode']==0
assert prior['output_sha256']=='7eb736e91ad52c28999082c9194fb9f18617171c0c9378df8d0fcdc08b1f385b'
binding={**identity,'continuation_directory':REMOTE,
 'output_directory':REMOTE+'/independent-review-03',
 'criteria':REMOTE+'/review.instructions.r2.md',
 'unchanged_helper_handoff':REMOTE.rsplit('/',1)[0]+'/acceptance-preparation/MAIN-HANDOFF.md'}
brief=(B/'review.instructions.r3.md').read_text()+'\n```json\n'+json.dumps(binding,indent=2)+'\n```\n'
with (B/'review.brief.r3.md').open('x') as f:f.write(brief)
runner=(B/'review_runner_r2.py').read_text().replace('independent-review-02','independent-review-03').replace('review.brief.r2.md','review.brief.r3.md').replace('review-request-r2.json','review-request-r3.json').replace("'--max-turns','32'","'--max-turns','48'")
with (B/'review_runner_r3.py').open('x') as f:f.write(runner)
request={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','delivery_identity':identity['delivery_identity'],
 'manifest_sha256':identity['manifest_sha256'],'brief_sha256':hashlib.sha256(brief.encode()).hexdigest(),
 'prior_incomplete_session':'20260920_090526_5b0be0','concurrency':1,'max_turns':48,
 'native_seconds':1200,'automatic_retry':False,'approval_override':False,'economic_attempts':0}
save('review-request-r3.json',request)
save('review-stage-r3.json',stage_files([B/p for p in ('review.brief.r3.md','review.instructions.r3.md','review-request-r3.json','review_runner_r3.py')]))
out=run('BASE='+repr(REMOTE)+'\nPY='+repr(PY)+r'''
import datetime,json,os,subprocess
from pathlib import Path
B=Path(BASE)
assert json.loads((B/'independent-review-02/exit.json').read_bytes())['returncode']==0
assert not (B/'independent-review-03').exists()
log=Path('/opt/quant-fabric/05_logs/hermes/economic-loop-ascent-c01-correction-review-continuation-20260920.log')
with log.open('xb') as f:
 os.chmod(log,0o600)
 p=subprocess.Popen([PY,'-B',str(B/'review_runner_r3.py')],cwd=B,stdin=subprocess.DEVNULL,
  stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'log':str(log),
 'old_session_resumed':False,'approval_bypass':False,'same_frozen_target':True}))
''',45)
save('review-launch-r3.json',out)
print(json.dumps(out))
