"""Append scoped references and CAS only two roles in the existing Mission index."""
import json
from context import B, REMOTE, run, save, stage_files


def main():
    stage = stage_files([B/'GOOGLE_SCOPED_SUMMARY.md', B/'runtime/google-summary-connector.json',
                         B/'runtime/google-summary-readback.json', B/'runtime/freeze-invocation.json'])
    save('runtime/publication-material-stage.json', stage)
    result = run('BASE=' + repr(REMOTE) + r'''
from pathlib import Path
import datetime,fcntl,hashlib,importlib.util,json,os
B=Path(BASE);D=B.parent;S=D/'knowledge-closure-20260914-economic-pipeline'
sp=importlib.util.spec_from_file_location('existing_index',D/'offline-collaboration-20260911/existing_index_writer.py')
w=importlib.util.module_from_spec(sp);sp.loader.exec_module(w)
assert hashlib.sha256(Path(sp.origin).read_bytes()).hexdigest()=='0e149fb9038ed4e0bf7f73e109e3d55cc5003ab40cb83f3e455aadc27c277ed3'
def put(p,raw):
 if p.exists():assert p.read_bytes()==raw,str(p)
 else:
  with p.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
def encoded(v):return (json.dumps(v,sort_keys=True,indent=2)+'\n').encode('ascii')
def ref(p):
 raw=p.read_bytes();return {'path':str(p.relative_to(Path('/opt/quant-fabric'))),'sha256':hashlib.sha256(raw).hexdigest()}
now=datetime.datetime.now(datetime.timezone.utc).isoformat()
S.mkdir(exist_ok=True)
with w.LOCK.open('a+') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX)
 before=w.INDEX.read_bytes();assert hashlib.sha256(before).hexdigest()=='9ebfa565ea99a2cb1227393ea4693f2d6d3192a210c54abaae3ad4ac8551aec7','INDEX_CHANGED'
 current=json.loads(before);assert current['schema']=='mission-knowledge-index/v1'
 put(S/'delivery-checkpoint.preimage.json',before)
 freeze=json.loads((B/'frozen-receipt.json').read_bytes())
 assert freeze['manifest']['sha256']=='24d3de54fdbc7f539b179babfcbcaa7e87ec3c988d84d6f14db99ce2ceb029fd'
 cloud=json.loads((B/'runtime/google-summary-readback.json').read_bytes())
 source={'schema':'qf_source_reference_v1','at':now,'mission':D.name,
 'role':'RAW_ORIGINALS_AND_BUILDER_FINDINGS_NOT_CANONICAL_ACCEPTANCE',
 'scope':'economic supply/authority audit, report correction, exact R2 preparation',
 'originals':[ref(B/p) for p in ['intake-exact-receipt.json','frozen/delivery-manifest.json','frozen/REVIEW_AND_CORRECTION.md','input-custody-map.json','audit-economics/SUCCESSOR-PROPOSAL-R2/MANIFEST.json','runtime/google-summary-readback.json']],
 'previous_reference_preserved':'knowledge-closure-20260914-knowledge-publication/source-reference.json'}
 coordination={'schema':'qf_coordination_v1','at':now,'mission':D.name,
 'state':'ECONOMIC_PIPELINE_BUILDER_FROZEN_PENDING_QUALIFIED_REVIEW_NO_NEW_RESEARCH_GRANT',
 'corrected_reconciliation':'86 orchestration rows / 36 candidate IDs are not 86 economic falsifications. Filled gross was already negative; no demonstrated duplicate fee debit. QQ rev2 exact payload acknowledged; human read unknown.',
 'withdrawn_inferences':['Local compat equality proves full report arrival','Current three reviewed operators exhausted proves no market opportunity','Old unexpired but consumed W118 grant can fund a new experiment'],
 'preferred_successor':'R2 fourteen nonoverlapping exposed events: 4h then conditional12h; prepared and quality-checked, not executed. Owner finite approval needed: <=2 executions,120s each,240s total,24h,concurrency1,no retries/models/paid/real funds. Exact manifest 6ec2e6afefca02eb32d63d66c072437fc452eb27f82e279daa0e321e6dbed80e.',
 'unselected_route':'Old placebo proposal is not mandatory; 69-event overlap-invalid input remains audit-only. No new source pipeline, old grant revival or protected-outcome reuse.',
 'existing_candidate_pool':'Current three reviewed definitions have all been attempted. Existing observer now publishes scoped frontier identities naturally; no new independent admission or economic result in this round.',
 'frozen_delivery':freeze['manifest'],'registry_discovery':freeze['registry_discovery'],
 'next_receiver':'cloud-hub-01 / Hermes via existing qualified review; discovery/notice is not receipt or acceptance',
 'review_claim_proved':False,'native_approval_sessions_restarted':False,
 'research_allocation':False,'economic_increment':0,
 'permitted_current_session_google_summary':cloud,
 'offline_google_publication':'WAIT_GOOGLE_OFFLINE_GRANT; machine411 not refreshed by session upload',
 'previous_knowledge_acceptance_preserved':{'manifest_sha256':'3c764a9fa8ba66978a099833832a355c83a51f8505b8594dfa40ae3129538d4a','event':'1e9aead9110f5299d483ad44e0d4062e0fe65736cfaec7fe473274e9dccaa9fe'},
 'safety':'No retry of refused navigation or held16; support diagnosis unknown; no new native session'}
 put(S/'source-reference.json',encoded(source));put(S/'coordination.json',encoded(coordination))
 entries={e['role']:e for e in current['entries']}
 for role,name in [('source_record','source-reference.json'),('coordination','coordination.json')]:
  p=S/name;entries[role]={'role':role,'path':str(p.relative_to(D)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'recorded_at':now}
 after={'schema':current['schema'],'mission':current['mission'],'entries':[entries[e['role']] for e in current['entries']]}
 for e in after['entries']:w.validate_entry(e)
 w.atomic_json(w.INDEX,after)
 assert w.INDEX.read_bytes()==encoded(after)
 receipt={'at':now,'before_sha256':hashlib.sha256(before).hexdigest(),'after_sha256':w.digest(w.INDEX),
 'changed_roles':['source_record','coordination'],'preserved_roles':['native_approval','mac_mirror','google_upload'],
 'supersede':'historical references remain intact; current coordination changes, not canonical acceptance',
 'new_references':[{**e,'raw':(D/e['path']).read_text()} for e in after['entries'] if e['role'] in ('source_record','coordination')],
 'producer':'existing_index_writer validation/atomic writer under existing lock',
 'consumer':'existing observer_knowledge_projection natural epilogue and Mac knowledge-pull',
 'manual_projection_run':False,'google_machine_rewritten':False}
 put(S/'knowledge-index-update-receipt.json',encoded(receipt))
print(json.dumps(receipt))
''')
    save('runtime/knowledge-index-update.json', result)
    print(json.dumps({k:v for k,v in result.items() if k!='new_references'}))


if __name__ == '__main__':
    main()
