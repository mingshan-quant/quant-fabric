"""Create independent exact-input receipt after completed residual checks."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import types
from unittest import mock

HERE=Path(__file__).resolve().parent
WORK=next(p for p in HERE.parents if p.name=='r10-r2-business-continuation-20261010')
TRANS=WORK/'windows-adoption/host177-handoff/release181-preflight-preparation-r3/main-transport/caller-final-r1/collector-v4-candidate-r1/transport182-r1'
ACTUAL=TRANS/'caller-template-r1/actual-bound-r1'
BASE=ACTUAL/'bundle'
PRIOR=HERE.parent/'caller-collector-template-review-r1/REVIEW.json'
sha=lambda b:hashlib.sha256(b).hexdigest()
enc=lambda x:(json.dumps(x,ensure_ascii=True,sort_keys=True,indent=2)+'\n').encode()
def ref(p):
    b=p.read_bytes();return {'path':str(p),'bytes':len(b),'sha256':sha(b)}
def save(name,x):
    with (HERE/name).open('xb') as f:f.write(enc(x))
    return ref(HERE/name)
def load(path):
    m=types.ModuleType('receipt_check_'+path.stem);m.__file__=str(path)
    exec(compile(path.read_bytes(),str(path),'exec'),m.__dict__);return m

results=json.loads((HERE/'RESULTS.json').read_bytes())
assert results['passed']==5 and results['failed']==0
for path,identity in results['read_identities'].items():
    assert {k:ref(Path(path))[k] for k in ('bytes','sha256')}==identity
assert ref(PRIOR)['sha256']=='d50dfa6e482befbccf0d7efdf0ff7a450cdb90465df75446915423ff0d033d98'
contract=json.loads((BASE/'preflight/REVIEW_CONTRACT.json').read_bytes())
review=dict(contract['required_fields'])
review.update({
    'schema':'independent182_actual_caller_v4_once_review_v1',
    'reviewer_thread_id':'01a12469-ab95-7950-b017-861ed7189976',
    'recorded_utc':datetime.now(timezone.utc).isoformat(),
    'must_fix':[],
    'qualification_scope':'One exact new182 system_observability fixed claimed diagnostic_v4 readonly task; engineering qualification only.',
    'actual_caller_candidate_manifest':ref(ACTUAL/'MANIFEST.json'),
    'input_sha256':results['actual_input_sha256'],
    'generation':results['actual_generation'],
    'activation':ref(BASE/'preflight/ACTIVATION.json'),
    'publication_receipt':ref(BASE/'publication.json'),
    'publication_review':ref(BASE/'review/results.json'),
    'inherits_static_review':ref(PRIOR),
    'residual_checks':ref(HERE/'RESULTS.json'),
    'residual_check_summary':{'groups':5,'passed':5,'failed':0,'author24_rerun':False,'static9_reused':True},
    'assessment':[
        'Frozen actual41 files/2555120B verified by size/SHA256/Gitblob; static29 unchanged. Existing15 publication and source/package tests were not repeated.',
        'All18 exact caller files independently mapped to actual bytes and contract. INPUT equals full pinned v4 config including exact182 package/source/semantic/version. No added claim, nonce, lease, grant or model option.',
        'Activation equals complete Main0017 raw body d26cfe07, observed2026-10-11T16:17:06.822954Z. Worker and durable agree on4de80c3fb0264eaf8ce6652b947ffca9 and original host owner; both idle at that sample, canonical authoritative, no conflict, durable blockers empty.',
        'Embedded Main0017 publication and comprehensive review decoded to exact original bytes fdf57c11 and7a516283. All9 observed entry/runtime pins match accepted API28 fixtures and182 pair. These are consumed local Main readbacks, not an independent live connection.',
        'Same original bootstrap/maintenance CLI/API28 owner/scope mapping retained; source paths and identity guards not widened. All three actual caller/runner/collector gates consumed the exact18 binding in isolated checks with no invocation or DB access.',
        'This new task differs from old181 failed7427 task and autonomy tasks. No prior dryrun/ingest intent or author-produced caller review exists in the frozen local bundle. Production absence must still be checked by original dedup; local absence is not a live claim.',
        '17 existing stage members require exact equality without replacement;14 new members are create-only or identical. Runtime fresh worker/durable, stable snapshot, original risk gate, dedup, same-review dryrun, single intent and UNKNOWN no retry remain.',
        'Previously qualified v4 collector retains parent-only failure, typed unknown/null/presence distinctions and fixed privacy envelopes. It archives exact private result bytes and exposes bounded allowlisted projection; no failure defaults or automatic fullD/native inference.',
        'Busy0015 and stale sample were independently rejected. Historical0017 idle is evidence for binding, not a reservation and not a reason to skip fresh checks.'
    ],
    'Main_execution_conditions':[
        'Stage only exact STAGE_PLAN31 into the original fixed Hub base, preserving existing identical files. Unexpected content/alias/occupation is a refusal, not permission to overwrite.',
        'Stage these exact new reviewer bytes as preflight/REVIEW.json and use their SHA with MAIN_CALLER_COMMANDS. The publication review/results.json remains7a516283 unchanged.',
        'Main sole operator: original run_bounded182 dryrun --attempt1, then only same-review RETURNED_CONFIRMED permits ingest --attempt1. Do not delete/reset any intent/log/result or retry an UNKNOWN.',
        'Fresh current182 generation4de80c3fb0264eaf8ce6652b947ffca9, idle worker and durable, original source pins, dispatch gate and dedup must pass at actual invocation. Wait naturally if busy; no task interruption is authorized.',
        'Maintain supervisor cleanup room: caller drain180s plus2s wait and5s owned reap; outer supervision must not truncate that path (minimum190s, recommended210s inherited). Capture uses30s drain and original20s collector alarm.',
        'After actual ingest, use its persisted intent SHA and pre-call floor, exact task, bounded original collector. On unknown use reconcile-unknown, never re-ingest. Registration/claim is not a result; missing evidence is not failure or zero usage.',
        'Preserve old181 failed7427 and all earlier errors. This ticket permits neither replay of those tasks nor D first-adopt/engine/model/FT switch/research grant/native success assertions.'
    ],
    'exact_stage_plan':ref(ACTUAL/'STAGE_PLAN.json'),
    'exact_Main_commands':ref(ACTUAL/'MAIN_CALLER_COMMANDS.json'),
    'actual_execution_by_reviewer':False,
    'actual_native_result_reviewed':False,
    'fullD_qualified':False,
    'new_economic_results_qualified':False,
    'effects':results['effects'],
    'cost_semantics':'Program Provider0 is not zero-cost attribution for subscriptions or this review.'
})
ticket=save('REVIEW.json',review)

# Consume the real frozen receipt through the original pure review gates.
caller=load(BASE/'preflight182_once.py');pub=caller.pub
collector=load(BASE/'collect_preflight182.py');runner=load(BASE/'run_bounded182.py')
original_pin=pub.pinned;stable=runner.stable
def pinned(path,digest,*args,**kwargs):
    if Path(path)==BASE/'preflight/REVIEW.json':
        assert digest==ticket['sha256'];return (HERE/'REVIEW.json').read_bytes()
    return original_pin(path,digest,*args,**kwargs)
with mock.patch.object(pub,'pinned',pinned),mock.patch.object(runner,'stable',side_effect=lambda p,n:(HERE/'REVIEW.json').read_bytes() if Path(p)==BASE/'preflight/REVIEW.json' else stable(p,n)):
    reader,cfg=collector.load_reader(BASE,caller,ticket['sha256'])
    runner.reviewed_launch(ticket['sha256'],BASE)
    assert reader.TASK==review['task_id'] and reader.GENERATION==review['generation']
    assert cfg['input_sha256']==review['input_sha256']
gate=save('FROZEN_TICKET_CONSUMPTION.json',{'status':'PASS','review':ticket,
    'collector_and_runner_actual_ticket_accepted':True,'original_publication_binding_accepted':True,
    'candidate_bundle_unchanged':True,'Hub':0,'Windows':0,'Provider':0,'DB':0,'dispatch':0})
files=[]
for name in ('check_actual.py','isolation.sb','RESULTS.json','freeze_ticket.py','REVIEW.json','FROZEN_TICKET_CONSUMPTION.json'):
    row=ref(HERE/name);row['path']=name;files.append(row)
manifest=save('MANIFEST.json',{'schema':'independent182_exact_input_review_manifest_v1','files':files,
    'file_count':len(files),'total_bytes':sum(r['bytes'] for r in files),'candidate_sources_modified':False})
print(json.dumps({'review':ticket,'manifest':manifest,'frozen_ticket_consumption':gate}))
