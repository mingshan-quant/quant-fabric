"""Bind actual continuation receipts to the existing single knowledge consumer."""
import datetime
import hashlib
import json
from context import B, REMOTE, run, save, stage_files


def main():
    closeout = json.loads((B/'operational-closeout.json').read_bytes())
    frozen = closeout['frozen_target']
    assert frozen in {'successor-frozen', 'grammar-frozen', 'material-frozen', 'feasibility-frozen'}
    identity = json.loads((B/frozen/'identity.json').read_bytes())
    assert closeout['mission'] == 'CODEX-QUANT-ROOT-ASCENT-20260909'
    assert closeout['delivery_identity'] == identity['delivery_identity']
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()

    def reference(name):
        raw = (B/name).read_bytes()
        return {'path':REMOTE+'/'+name, 'sha256':hashlib.sha256(raw).hexdigest(), 'bytes':len(raw)}

    source = {'at':now, 'mission':closeout['mission'],
              'authority':reference('MISSION.received.md'),
              'delivery':reference(frozen+'/delivery-manifest.json'),
              'closeout':reference('operational-closeout.json'), 'old_history_preserved':True}
    coordination = {'schema':'qf_coordination_v1', 'mission':closeout['mission'], 'at':now,
                    'state':closeout['state'],
                    'corrected_reconciliation':closeout['actual_changes'],
                    'preferred_successor':closeout['next_receiver_and_action'],
                    'economic_result':closeout['economic_result'],
                    'acceptance_reference':closeout['acceptance_reference'],
                    'necessary_owner_decision':closeout['necessary_owner_decision'],
                    'whole_mission_complete':False,
                    'knowledge_proof':'This source receipt is not a claim of this revision cloud or Mac readback. Destination receipts are recorded separately.'}
    save('knowledge-closeout/source-reference.json', source)
    save('knowledge-closeout/coordination.json', coordination)
    save('knowledge-closeout-stage.json', stage_files([
        B/'knowledge-closeout/source-reference.json', B/'knowledge-closeout/coordination.json',
        B/'operational-closeout.json']))
    receipt = run('BASE='+repr(REMOTE)+'\nNOW='+repr(now)+r'''
import datetime,importlib.util,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
sys.path.insert(0,str(R/'10_scripts'));import mission_live_facts as facts
s=importlib.util.spec_from_file_location('io_helpers',B.parent/'program_activation.py');io=importlib.util.module_from_spec(s);s.loader.exec_module(io)
index=D/'knowledge/delivery-checkpoint.json';dest=D/'knowledge-closure-20260919-continuation01'
mapping={'source_record':'source-reference.json','coordination':'coordination.json'}
with io.lock(D/'knowledge/runtime/delivery-checkpoint.lock'):
 before=index.read_bytes();old=json.loads(before)
 assert old['mission']=='CODEX-QUANT-ROOT-ASCENT-20260909'
 assert not dest.exists(),'already received: reconcile rather than overwrite'
 dest.mkdir();io.frozen(dest/'delivery-checkpoint.preimage.json',before)
 entries=[e for e in old['entries'] if e['role'] not in mapping]
 for role,name in mapping.items():
  raw=(B/'knowledge-closeout'/name).read_bytes();p=dest/name;io.frozen(p,raw)
  entries.append({'role':role,'path':str(p.relative_to(D)),'sha256':io.sha(raw),'recorded_at':NOW})
 candidate=io.encoded({'schema':'mission-knowledge-index/v1','mission':old['mission'],'entries':entries})
 def reader(p,limit):
  raw=candidate if p==index else p.read_bytes();assert len(raw)<=limit;return raw
 coord={};checked=facts.knowledge_records(R,reader,{},coord,datetime.datetime.now(datetime.timezone.utc))
 assert checked['status']=='EXPLICIT_REFERENCES' and all(e['status']=='HASH_BOUND_RECORD_NOT_LIVE_PROBE' for e in checked['records'])
 assert coord['status']=='HASH_BOUND_ATTRIBUTED_CLAIMS'
 io.replace_checked(index,before,candidate)
 receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'EXISTING_KNOWLEDGE_INDEX_UPDATED',
 'index':str(index),'before_sha256':io.sha(before),'after_sha256':io.sha(candidate),'records':entries,
 'old_records_preserved':True,'new_publisher':False,'new_scheduler':False,
 'current_cloud_and_mac_readback':'PENDING_CURRENT_REVISION_NATURAL_CONSUMPTION'}
 io.frozen(dest/'receipt.json',io.encoded(receipt))
print(json.dumps(receipt))
''',60)
    save('knowledge-closeout-index-receipt.json',receipt)
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
