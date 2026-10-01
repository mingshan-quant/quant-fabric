"""Freeze one source-only publication intent from already captured evidence."""
import copy
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import commit_knowledge as h

HERE=Path(__file__).resolve().parent;C=HERE.parents[2];W=HERE.parents[1]
R=Path('/opt/quant-fabric');D=R/'04_reports'/h.MISSION
REMOTE_C=D/'economic-loop-ascent-20260919/continuation-01'
REMOTE_W=REMOTE_C/'r48-continuation';REMOTE_H=REMOTE_W/'economic-truth'
K=R/'04_reports/knowledge_publication_20260916'
io=h.module(C.parent/'program_activation.py','publication_io')

def main():
    fresh=json.loads((HERE/'fresh-read.json').read_bytes());runtime=json.loads((HERE/'runtime-read.json').read_bytes())
    files={**fresh['files'],**runtime['files']};stamp=datetime.now(timezone.utc).isoformat()
    raw=lambda p:files[str(p)]['text'].encode()
    ref=lambda p:{'path':str(p.relative_to(R)),'sha256':files[str(p)]['sha256']}
    references={
        'frozen_delivery':ref(REMOTE_W/'frozen/delivery-manifest.json'),
        'parent':ref(REMOTE_W/'parent-allocation/envelope.json'),
        'review_verdict':ref(REMOTE_W/'independent-review/verdict.json'),
        'acceptance_consumption':ref(REMOTE_W/'independent-review/registry-consumption-readback.json'),
        'capacity':ref(REMOTE_W/'capacity/delivery.json'),
        'json_boundary_fix':ref(REMOTE_W/'json-roundtrip-correction.json')}
    for name in ['append-only-correction.json','independent-arithmetic.json']:
        references[name]={'path':str((REMOTE_H/name).relative_to(R)),'sha256':io.sha((HERE.parent/name).read_bytes())}
    coord={'schema':'qf_coordination_v1','mission':h.MISSION,'at':stamp,
      'state':'R48 frozen scope ACCEPTED_WITH_NOTES and registry-consumed; capacity13.59%, not20%. R10 one actual execution is POTENTIAL REPLICATION of R9child01, NOT new independent evidence; Main investigating semantic dedup.',
      'corrected_reconciliation':'Same USDT bases: c1 native/baseline/stress -14.48573394/-26.31287784/-38.14002174; c2 -36.72575292/-48.70811252/-60.69047212; c3 -22.17684168/-35.07279803/-47.96875438. c2 stress exists in original Worker JSON. All DEVELOPMENT_EXPOSED. Old9 actual proposals/3 economic/9000 reserved retained. New finite parent6children/12proposals/6runs/14400sec; expiry2026-09-26T20:41:29Z, concurrency1, no refund. Same request417be6a8 admitted4494/claimed4496/Harness4499; economic4502/4504/4506/4507 success, but 130trades and all cost results match R9c1; identity comparison pending, not independent economic increment.',
      'withdrawn_inferences':['Do not compare c1 slippage net with c2 native net. c2 stress was not historically missing.','Three negatives do not prove family impossible; valid negative is not fabricated evidence.','Acceptance scope of manifest7c4607cc does not cover future dedup edits or whole Mission.','20percent capacity target NOT met; frozen net4577873920 bytes, shortfall2158604288.'],
      'preferred_successor':'Existing Hermes governance/observer consume bounded parent and original task/result records. Main owns semantic identity/replication repair and scoped re-review; this knowledge sidecar creates no tasks. Original reviewer corrects c2 stress provenance and frozen capacity sample by append-only successor. Next natural daily remains06:00/06:05BJT; no claim yet for that cycle.',
      'whole_mission_complete':False,'economic_authority':'DEVELOPMENT_EXPOSED_NOT_PROMOTION',
      'acceptance_reference':references['acceptance_consumption'],'references':references,
      'readbacks':{'source':'PREPARED','google':'PENDING_CURRENT_REVISION','mac':'PENDING_CURRENT_REVISION'}}
    source={'schema':'qf_source_reference_v1','mission':h.MISSION,'at':stamp,'references':references,
      'original_history_preserved':True,'correction':references['append-only-correction.json'],
      'current_decision':references['parent'],'verified_experience':references['json_boundary_fix'],
      'economic_result_delta':'one new execution, potential replication; independent increment not claimed',
      'publication_authority':'Main explicit exclusive source/checkpoint delegation; not canonical acceptance'}
    index=raw(D/'knowledge/delivery-checkpoint.json');old=json.loads(index)
    after=copy.deepcopy(old);after['entries']=[e for e in old['entries'] if e['role'] not in h.MAPPING]
    inputs={h.DOC:(HERE/'current-source.md').read_bytes(),'source.preimage.md':raw(K/h.DOC),
      'manifest.preimage.json':raw(K/h.MANIFEST),'checkpoint.preimage.json':index,
      'coordination.json':io.encoded(coord),'source-reference.json':io.encoded(source)}
    for role,name in h.MAPPING.items():after['entries'].append({'role':role,'path':str(Path(h.DEST)/name),'sha256':io.sha(inputs[name]),'recorded_at':stamp})
    inputs['checkpoint.json']=io.encoded(after)
    manifest=json.loads(inputs['manifest.preimage.json']);manifest['revision']=26;manifest['documents'][0]['sha256']=io.sha(inputs[h.DOC])
    inputs[h.MANIFEST]=io.encoded(manifest)
    plan={'at':stamp,'schema':'delegated_source_checkpoint_cas_v1','references':references,'files':{name:io.sha(raw) for name,raw in inputs.items()},'no_research_runtime_writes':True}
    for name,body in inputs.items():io.frozen(HERE/'prepared'/name,body)
    io.frozen(HERE/'prepared/plan.json',io.encoded(plan))
    print(json.dumps({'source_sha256':io.sha(inputs[h.DOC]),'source_bytes':len(inputs[h.DOC]),'plan_sha256':io.sha(io.encoded(plan)),'files':list(inputs)},indent=2))

if __name__=='__main__':main()
