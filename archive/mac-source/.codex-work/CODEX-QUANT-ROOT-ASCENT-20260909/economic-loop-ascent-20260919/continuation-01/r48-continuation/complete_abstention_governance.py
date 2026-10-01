"""Finish only the missing operational artifact in a fresh bounded session."""
import json
import sys
from pathlib import Path

W=Path(__file__).resolve().parent
sys.path.insert(0,str(W.parent))
from context import run,save,REMOTE
value=run('BASE='+repr(REMOTE+'/r48-continuation')+'\n'+r'''
import datetime,hashlib,json,sqlite3,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'abstention-governance-completion';OLD=B/'abstention-governance-review'
sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen,encoded
assert json.loads((OLD/'exit.json').read_bytes())['returncode']==124
assert not (OLD/'decision.json').exists() and not D.exists()
sha=lambda b:hashlib.sha256(b).hexdigest()
def ref(p):return {'path':str(p),'sha256':sha(p.read_bytes())}
Q=R/'11_packages/research_supply/economic-loop-c01-governed-r10-child-05/requests/001'
req=json.loads((Q/'request.json').read_bytes());ctx=req['context']
projection=ctx['material_projection']
rawpath=R/'03_evidence/inbox/2026-09-20T23-36-31_local-01_491cff65e568_deepseek_harness_real_research_local-01_20260920T233628Z.json'
raw=json.loads(rawpath.read_bytes())
packet={'generated_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'role':'BUILDER_EXTRACT_ONLY_NOT_GOVERNANCE_DECISION','sources':{
 'request':ref(Q/'request.json'),'raw':ref(rawpath),'decision':ref(Q/'decision.json'),
 'parent':ref(B/'parent-allocation/envelope.json'),'current_state':ref(R/'14_ledgers/research_development_supply_state.json')},
 'model_visible_material':projection,'current_context_flags':{k:ctx.get(k) for k in ('sample_class','no_protected_outcomes','independent_positive_claim','governed_material')},
 'actual_abstention':raw['model_response'],
 'reserved_child_indices':[json.loads(p.read_bytes())['delegated_allocation']['child_index'] for p in sorted((R/'11_packages/research_supply').glob('economic-loop-c01-governed-r10-child-*/policy.json'))],
 'actual_issued_requests':[str(p) for p in sorted((R/'11_packages/research_supply').glob('economic-loop-c01-governed-r10-child-*/requests/*/request.json'))],
 'prior_session':'20260921_082246_ecbdd7','prior_exit':json.loads((OLD/'exit.json').read_bytes()),
 'prior_session_summary':'34 real tools, 12 API calls; no final decision before outer timeout. Not a permission denial or a governance verdict.'}
frozen(D/'evidence-extract.json',encoded(packet))
prompt="""Hermes operational governance, same C01/R48 Mission, not Builder or engineering Acceptor.
Complete ONLY the missing decision artifact. The stopped previous session stays stopped; its broad inspection is not to be repeated. This fresh completion has six turns/180 seconds. No search_files/globs, no broad source exploration. Use at most a small source-hash verification and then write the decision.
Read evidence-extract.json in this directory and the referenced finite parent envelope. The extract is source-bound but Builder-produced: verify the actual request material_projection and raw model_response match it. Earlier session really inspected sources but ran out of wall time before writing; do not invent its verdict.
Decide accurately whether current model reasons demonstrate actual source absence, missing model-visible context/transform display, or merely unproven claims. A model need not receive precomputed features if the declared existing OHLCV/DSL can represent a hypothesis; however do not infer missing observations or reversion edge. Preserve limitations such as fixed 96-bar visibility, exposed development, availability/revision uncertainty and no new independent positive evidence.
Write decision.json here NOW, with real OS UTC, role OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR, source hashes, scoped findings/unknowns, existing finite parent caps versus actual usage/reservations, next useful action, actual receiver versus proposed consumer, and concrete reopening/stop conditions. Negative results do not disprove the entire family; lack of a new justified candidate is not global exhaustion. If no result can be supported in this budget, write that precise limitation rather than continuing discovery.
Do not enqueue, alter registry, create/extend allocations, refund, implement, run economic/model experiments, sign engineering acceptance, or change gates. No approval override or retry. This is completion of one missing operational artifact, not a new research task.
"""
frozen(D/'request.md',prompt.encode())
H=(R/'06_services/hermes/hermes-agent').resolve()
runner=(OLD/'runner.py').read_text().replace("'270s'","'210s'").replace("'16'","'6'").replace("'240'","'180'")
frozen(D/'runner.py',runner.encode())
with (D/'launcher.log').open('xb') as f:
 p=subprocess.Popen([str(H/'venv/bin/python'),'-B',str(D/'runner.py')],cwd=D,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'directory':str(D),'packet':ref(D/'evidence-extract.json'),'old_session_resumed':False,'new_economic_task':False}))
''',60)
save('r48-continuation/abstention-governance-completion-launch.json',value)
print(json.dumps(value))
