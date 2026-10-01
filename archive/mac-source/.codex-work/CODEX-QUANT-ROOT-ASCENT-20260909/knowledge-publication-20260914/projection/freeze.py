"""Local-only evidence/package freeze; no transport or deployment commands."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(name,value):
    with (HERE/name).open('x') as f:json.dump(value,f,indent=2,ensure_ascii=True)

if sys.argv[1:] == ['prepare-tests']:
    source=HERE.parents[1]/'r3/knowledge/test_live_facts.py'
    target=HERE/'test_dependencies/test_live_facts.py';target.parent.mkdir(exist_ok=True)
    with target.open('xb') as f:f.write(source.read_bytes())
    write('retained-tests-custody.json',{'origin':str(source),'local':'test_dependencies/test_live_facts.py',
                                       'origin_sha256':sha(source),'copy_sha256':sha(target),'unchanged':source.read_bytes()==target.read_bytes()})
    raise SystemExit(0)

receipt=HERE/sys.argv[1]
result=json.loads(receipt.read_text());assert result['success'] and result['tests_run']==38
artifacts=[]
for path in sorted(HERE.rglob('*')):
    if not path.is_file() or '__pycache__' in path.parts or 'test-runtime' in path.parts:continue
    if path.name in ('DELIVERY.json','deployment-plan.json'):continue
    artifacts.append({'path':str(path.relative_to(HERE)),'sha256':sha(path),'bytes':path.stat().st_size})
files=[]
for name in ('observer_knowledge_projection.py','mission_live_facts.py'):
    files.append({'target':'10_scripts/'+name,'source':'candidate/'+name,
                  'source_sha256':sha(HERE/'candidate'/name),'preimage':'preimage/'+name,
                  'expected_preimage_sha256':sha(HERE/'preimage'/name)})
write('deployment-plan.json',{'schema':'builder-two-file-cas-plan/v1','apply_authority':'MAIN_ONLY',
    'files':files,'preserve_mode_owner':True,'root_changes':False,
    'locks':['/run/lock/quant-fabric-research-observer.lock',
             '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge/runtime/observer-publication.lock'],
    'requirements':['Fresh verify both preimage hashes; mismatch stops integration.',
                    'Use existing Main CAS/rollback helper under existing observer and publication locks.',
                    'Both files must switch as one integration batch; restore any applied file on partial failure.',
                    'Preserve existing publication pair and journal as recovery preimage; do not rewrite source state.',
                    'No service restart, scheduler changes, canonical edits, Google writes, or economic attempts.'],
    'rollback':['Under the candidate, reconcile any pending publication transaction before reverting code.',
                'Restore exact two preimage source bytes via CAS while preserving concurrent owners.',
                'The old 64KiB/4MiB source failure returns for current large state; this is rollback to known baseline, not a claim of healthy old publication.',
                'Keep already consistent handoff/manifest; never pair an old source hash with a new timestamp.'],
    'natural_proof':'Existing /etc/cron.d/quant-fabric-research-observer :04/:14/:24/:34/:44/:54 UTC minutes -> observer_candidate_bridge -> observer_knowledge_projection --apply; capture actual helper result, resulting pair identity and readback separately.'})
artifacts.append({'path':'deployment-plan.json','sha256':sha(HERE/'deployment-plan.json'),'bytes':(HERE/'deployment-plan.json').stat().st_size})
write('DELIVERY.json',{'schema':'scoped-builder-delivery/v1','mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
    'record':'QF-20260914-KNOWLEDGE-PUBLICATION-CLOSURE-R1','defect':'QF-DEFECT-KNOWLEDGE-PROJECTION-STATE-BOUND-20260914',
    'at':datetime.now(timezone.utc).isoformat(),'status':'LOCAL_CANDIDATE_READY_FOR_MAIN_INTEGRATION',
    'formal_acceptance':False,'Hub_writes':0,'test_receipt':receipt.name,'test_receipt_sha256':sha(receipt),
    'tests':38,'files':files,'artifacts':artifacts,
    'scope_gaps':['No deployed candidate or natural observer proof yet; Main owns CAS and natural readback.',
                  'C1 coordination is attributed, not recomputed result/budget authority. Current unlisted result metrics and successor acceptance need exact typed references; original R2 remains separate.',
                  'Resource measurements are local Builder fixtures; Main must measure isolated Hub execution and natural 5s/8s deadline behavior.',
                  'Google publication/auth/support remains a separate Main-owned obligation.'],
    'next_consumer':'Main deployment integrator, then existing observer and qualified independent Acceptor'})
print(json.dumps({'delivery':str(HERE/'DELIVERY.json'),'sha256':sha(HERE/'DELIVERY.json'),'files':files},indent=2))
