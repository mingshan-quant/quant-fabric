"""Append actual batch receipts and CAS the existing knowledge index only."""
import datetime
import hashlib
import json
from pathlib import Path
from context import B, REMOTE, run, save, stage_files


def main():
    summary_path = B / 'operational-closeout.json'
    summary = json.loads(summary_path.read_bytes())
    assert summary['mission'] == 'CODEX-QUANT-ROOT-ASCENT-20260909'
    assert summary['acceptance_status'] not in ('UNKNOWN','PENDING_COLLECTION')
    cloud = json.loads((B / 'google-pre-closeout-proof.json').read_bytes())
    observation = Path(json.loads((B / 'knowledge-post-retirement-natural.json').read_bytes())['observation'])
    assert observation.is_relative_to(B / 'knowledge-dedup/observations')
    macs = sorted(observation.glob('mac-proof-*.json'))
    assert macs
    mac = json.loads(macs[-1].read_bytes())
    assert mac['exact_hub_payload_embedded_once'] and mac['mirror_matches_managed_state_hash']
    assert mac['revision'] == cloud['revision'] and mac['hub_payload_sha256'] == cloud['sha256']
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    def source(path, role):
        raw = path.read_bytes()
        return {'path':REMOTE + '/' + str(path.relative_to(B)),
                'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'role':role}
    records = {
        'source-reference.json': {'at':now,'mission':summary['mission'],
            'authority':source(B/'MISSION.received.md','approved_batch_mission'),
            'delivery':source(B/'successor-frozen/delivery-manifest.json','frozen_same_batch_correction'),
            'closeout':source(summary_path,'actual_scope_status'),
            'prior_records_preserved':True},
        'cloud-reference.json': {'at':now,'mission':summary['mission'],
            'exact_connector_readback':cloud,
            'subsequent_natural_projection_recovery':source(B/'knowledge-natural-after-correction.json','actual_natural_dedup_and_update'),
            'receiver':'existing Hub qf_knowledge_publication consumer',
            'long_term_perpetual_authorization_proven':False,
            'scope':'actual natural revision570 publication and subsequent connector readback, not proof of this later closeout publication or a promise of every future delivery'},
        'mac-reference.json': {'at':now,'mission':summary['mission'],
            'observation':source(macs[-1],'actual_mac_mirror_readback'),
            'revision':mac['revision'],'hub_payload_sha256':mac['hub_payload_sha256'],
            'mirror_sha256':mac['mirror_sha256'],'actual_readback':True,
            'mac_online_required_for_mirror_only':True},
        'coordination.json': {
            'schema':'qf_coordination_v1','mission':summary['mission'],'at':now,
            'state':summary['acceptance_status'] + '; economic outcomes remain development-negative; independent positive and real-money increment zero.',
            'corrected_reconciliation':'Two real local-01 executions: 242 trades, -55.38112419 USDT full-cost; result-selected hold6: 241 trades, -50.98814109. Improvement 4.39298310 with 4.351564x notional-hours is not a positive edge. Existing observer admitted the successor after 541.470003s; no manual enqueue.',
            'existing_candidate_pool':'This bounded trajectory is PROGRAM_COMPLETE, not proof that all mechanisms or markets are exhausted. Old spent tickets and original exposed results remain unchanged.',
            'preferred_successor':summary['next_receiver_and_action'],
            'unselected_route':'Do not run the unselected trend24 branch or refill this completed allocation. No protected OOS, real funds, lowered costs or silent economic promotion.',
            'withdrawn_inferences':[
                'The historical September14 no-new-grant coordination is the current batch authority',
                'Google has no actual unattended publication because an old summary did not observe it',
                'A result-driven less-negative successor proves a profitable strategy'],
            'version':summary['hermes_runtime'],
            'knowledge_proof':'Exact revision570 Hub/Google/Mac content matched; this closeout and later revisions require their own readback.',
            'acceptance_reference':summary['acceptance_reference'],
            'whole_mission_complete':False,
        },
    }
    sub = B / 'knowledge-closeout'
    sub.mkdir(exist_ok=True)
    for name,obj in records.items():
        save('knowledge-closeout/'+name,obj)
    save('knowledge-closeout-stage.json',stage_files(list(sub.glob('*.json'))+[summary_path,macs[-1],B/'knowledge-natural-after-correction.json']))
    receipt=run('BASE='+repr(REMOTE)+'\nNOW='+repr(now)+r'''
import datetime,hashlib,importlib.util,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
sys.path.insert(0,str(R/'10_scripts'))
import mission_live_facts as facts
spec=importlib.util.spec_from_file_location('activation_io',B/'program_activation.py');io=importlib.util.module_from_spec(spec);spec.loader.exec_module(io)
dest=D/'knowledge-closure-20260919-economic-loop';index=D/'knowledge/delivery-checkpoint.json'
mapping={'source_record':'source-reference.json','coordination':'coordination.json','google_upload':'cloud-reference.json','mac_mirror':'mac-reference.json'}
with io.lock(D/'knowledge/runtime/delivery-checkpoint.lock'):
 before=index.read_bytes();old=json.loads(before)
 assert io.sha(before)=='6d3dfbace8683a9f7cbde69088405c534dd3fb8f6433cf36ca4e62d9caed88c8','concurrent_index_change'
 assert not dest.exists(),'existing_closeout_reconcile_instead'
 dest.mkdir()
 io.frozen(dest/'delivery-checkpoint.preimage.json',before)
 entries=[e for e in old['entries'] if e['role'] not in mapping]
 for role,name in mapping.items():
  raw=(B/'knowledge-closeout'/name).read_bytes();p=dest/name
  io.frozen(p,raw)
  entries.append({'role':role,'path':str(p.relative_to(D)),'sha256':io.sha(raw),'recorded_at':NOW})
 value={'schema':'mission-knowledge-index/v1','mission':old['mission'],'entries':entries}
 candidate=io.encoded(value)
 def reader(path,limit):
  raw=candidate if path==index else path.read_bytes()
  assert len(raw)<=limit
  return raw
 coordination={};checked=facts.knowledge_records(R,reader,{},coordination,datetime.datetime.now(datetime.timezone.utc))
 assert checked['status']=='EXPLICIT_REFERENCES' and all(e['status']=='HASH_BOUND_RECORD_NOT_LIVE_PROBE' for e in checked['records'])
 assert coordination['status']=='HASH_BOUND_ATTRIBUTED_CLAIMS'
 io.replace_checked(index,before,candidate)
 out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'EXISTING_KNOWLEDGE_INDEX_UPDATED',
  'index':str(index),'before_sha256':io.sha(before),'after_sha256':io.sha(candidate),
  'preimage':str(dest/'delivery-checkpoint.preimage.json'),'records':entries,
  'old_artifacts_modified':False,'native_approval_history_preserved':True,
  'new_publisher':False,'new_scheduler':False,'current_cloud_revision_readback':'PENDING_NATURAL_PUBLICATION'}
 io.frozen(dest/'receipt.json',io.encoded(out))
print(json.dumps(out))
''')
    save('knowledge-closeout-index-receipt.json',receipt)
    print(json.dumps(receipt,indent=2))


if __name__ == '__main__':
    main()
