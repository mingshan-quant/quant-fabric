"""Freeze reviewer request and start a single same-Mission correction review."""
import datetime
import hashlib
import json
from context import B, REMOTE, PY, run, save, stage_files

identity = json.loads((B / 'successor-frozen/identity.json').read_bytes())
binding = {**identity, 'batch_directory': REMOTE,
    'review_output_directory': REMOTE + '/independent-review-03',
    'prior_partial_review': REMOTE + '/independent-review-02/decision.json',
    'natural_projection_proof': REMOTE + '/knowledge-natural-after-correction.json',
    'cold_retirement': REMOTE + '/cold-retirement-execution.json',
    'unchanged_helper_handoff': REMOTE + '/acceptance-preparation/MAIN-HANDOFF.md',
    'serialization_correction_handoff': REMOTE + '/acceptance-preparation/serialization/HANDOFF.md',
    'serialization_deployment': REMOTE + '/acceptance-serialization-deployment.json',
    'latest_natural_dedup': REMOTE + '/knowledge-post-retirement-natural.json',
    'retirement_original_receipt': REMOTE + '/cold-retirement/old-hermes-retirement-r1/COMPLETE.json',
    'next_receiver': 'Existing canonical delivery registry refresh and current Mission governance; Codex coordinates correction only'}
brief = (B / 'successor-review.instructions.md').read_text() + '\n\n## Exact Intake\n\n```json\n' + json.dumps(binding, indent=2) + '\n```\n'
path = B / 'successor-review.brief.md'
path.open('x').write(brief)
request = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909', 'delivery_identity': identity['delivery_identity'],
    'manifest_sha256': identity['manifest_sha256'], 'brief_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
    'scope': 'corrected same-batch target; valid prior independent checks reused',
    'max_turns': 24, 'native_seconds': 900, 'outer_seconds': 960, 'concurrency': 1,
    'automatic_retry': False, 'research_attempts': 0, 'approval_override': False,
    'reviewer_decision': 'NOT_PRESCRIBED'}
save('successor-review-request.json', request)
save('successor-review-stage.json', stage_files([path, B / 'successor-review.instructions.md',
    B / 'successor-review-request.json', B / 'review_successor_runner.py']))
result = run('BASE=' + repr(REMOTE) + '\nPY=' + repr(PY) + r'''
import datetime,json,subprocess,os
from pathlib import Path
B=Path(BASE);assert not (B/'independent-review-03').exists()
log=Path('/opt/quant-fabric/05_logs/hermes/economic-loop-ascent-independent-review-correction-20260919.log')
with log.open('xb') as stream:
 os.chmod(log,0o600)
 p=subprocess.Popen([PY,'-B',str(B/'review_successor_runner.py')],cwd=B,
  stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'supervisor_pid':p.pid,
 'log':str(log),'new_review':True,'old_sessions_resumed':False,'approval_bypass':False}))
''')
save('successor-review-launch.json', result)
print(json.dumps(result, indent=2))
