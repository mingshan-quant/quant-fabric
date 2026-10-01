"""Bounded independent completion of specifically unexecuted identity checks."""
import datetime
import hashlib
import json
from context import B, REMOTE, PY, run, save, stage_files

identity=json.loads((B/'grammar-frozen/identity.json').read_bytes())
prior=json.loads((B/'independent-review-04/exit.json').read_bytes())
assert prior['returncode']==0 and prior['output_sha256']=='8f93f1403bcf64f03f002fb03013eda414e96f6a9804d4c7ccba9be880f5cda6'
binding={**identity,'continuation_directory':REMOTE,'output_directory':REMOTE+'/independent-review-05',
         'entrypoint':REMOTE+'/independent-review-entrypoint.md'}
brief=(B/'review.instructions.r5.md').read_text()+'\n```json\n'+json.dumps(binding,indent=2)+'\n```\n'
with (B/'review.brief.r5.md').open('x') as f:f.write(brief)
runner=(B/'review_runner_r4.py').read_text().replace('independent-review-04','independent-review-05').replace('review.brief.r4.md','review.brief.r5.md').replace('review-request-r4.json','review-request-r5.json').replace("'--max-turns','48'","'--max-turns','24'").replace("'1260s'","'660s'").replace("'--run-budget','1200'","'--run-budget','600'")
with (B/'review_runner_r5.py').open('x') as f:f.write(runner)
request={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','delivery_identity':identity['delivery_identity'],
 'manifest_sha256':identity['manifest_sha256'],'brief_sha256':hashlib.sha256(brief.encode()).hexdigest(),
 'remaining_scope':'17 package / 86 selected-file identity and actual decision consumption; reuse completed04 tests',
 'concurrency':1,'max_turns':24,'native_seconds':600,'automatic_retry':False,'approval_override':False,'economic_attempts':0}
save('review-request-r5.json',request)
save('review-stage-r5.json',stage_files([B/p for p in ('review.brief.r5.md','review.instructions.r5.md','review-request-r5.json','review_runner_r5.py')]))
out=run('BASE='+repr(REMOTE)+'\nPY='+repr(PY)+r'''
import datetime,json,os,subprocess
from pathlib import Path
B=Path(BASE)
assert json.loads((B/'independent-review-04/exit.json').read_bytes())['returncode']==0
assert not (B/'independent-review-05').exists()
log=Path('/opt/quant-fabric/05_logs/hermes/economic-loop-ascent-c01-pin-scope-review-20260920.log')
with log.open('xb') as f:
 os.chmod(log,0o600)
 p=subprocess.Popen([PY,'-B',str(B/'review_runner_r5.py')],cwd=B,stdin=subprocess.DEVNULL,
  stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'log':str(log),
 'old_session_resumed':False,'approval_bypass':False,'unexecuted_independent_scope_only':True}))
''',45)
save('review-launch-r5.json',out)
print(json.dumps(out))
