"""Bind a single native independent intake to an already frozen target."""
import datetime
import hashlib
import json
from context import B, REMOTE, PY, run, save, stage_files

identity = json.loads((B / 'frozen/identity.json').read_bytes())
instructions = (B / 'independent-review.instructions.md').read_text()
binding = {
    **identity,
    'batch_directory': REMOTE,
    'review_output_directory': REMOTE + '/independent-review-01',
    'builder_scope_map': REMOTE + '/DELIVERY-SCOPE.md',
    'actual_recovery_proof': REMOTE + '/hermes-upgrade/real-restore-drill/result.json',
    'source_contract_adapter_handoff': REMOTE + '/acceptance-preparation/serialization/HANDOFF.md',
    'source_contract_adapter_deployment': REMOTE + '/acceptance-serialization-deployment/receipt.json',
    'next_receiver': 'Original Mission Codex integrator; actual canonical receipt consumed by existing canonical_delivery_registry refresh',
}
brief = instructions + '\n\n## Exact Intake Binding\n\n```json\n' + json.dumps(binding,indent=2) + '\n```\n'
path = B / 'frozen/independent-review.brief.md'
with path.open('x') as stream:
    stream.write(brief)
request = {
    'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'task_id': 'CODEX-QUANT-ROOT-ASCENT-20260909',
    'batch_id': 'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1',
    'delivery_identity': identity['delivery_identity'],
    'manifest_sha256': identity['manifest_sha256'],
    'brief_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
    'authority_reference': REMOTE + '/MISSION.received.md',
    'scope': 'one independent mature-scope review and genuine governance intake',
    'max_turns': 16, 'native_seconds': 720, 'outer_seconds': 780,
    'concurrency': 1, 'automatic_retry': False, 'research_attempts': 0,
    'new_paid_service': False, 'approval_override': False,
    'reviewer_decision': 'NOT_PRESCRIBED', 'independent_acceptance': False,
}
save('frozen/review-request.json',request)
save('review-intake-stage.json',stage_files([path,B/'frozen/review-request.json',B/'review_runner.py']))
launch = run('BASE='+repr(REMOTE)+'\nPY='+repr(PY)+r'''
import datetime,json,subprocess,os
from pathlib import Path
B=Path(BASE)
assert not (B/'independent-review-01').exists(),'existing_review_do_not_duplicate'
log=Path('/opt/quant-fabric/05_logs/hermes/economic-loop-ascent-independent-review-20260919.log')
with log.open('xb') as stream:
 os.chmod(log,0o600)
 p=subprocess.Popen([PY,'-B',str(B/'review_runner.py')],stdin=subprocess.DEVNULL,
  stdout=stream,stderr=subprocess.STDOUT,start_new_session=True,cwd=B)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'supervisor_pid':p.pid,'log':str(log),'new_review':True,'old_sessions_resumed':False,'approval_bypass':False}))
''')
save('review-intake-launch.json',launch)
print(json.dumps(launch,indent=2))
