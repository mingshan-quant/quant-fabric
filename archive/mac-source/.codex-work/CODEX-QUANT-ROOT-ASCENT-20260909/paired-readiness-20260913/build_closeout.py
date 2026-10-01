"""Post-freeze receipt index; frozen code/criteria remain unchanged."""
import hashlib
import json
from context import B, REMOTE, save, stage_files

r=json.loads((B/'final-readback.json').read_bytes())
k=json.loads((B/'knowledge-readbacks/final-publication-result.json').read_bytes())
manifest=r['frozen_manifest']
body={
    'mission':B.parent.name,'continuation':'QF-20260913-PAIRED-ENGINE-READINESS-CLOSURE-R1',
    'cutoff':r['at'],'builder_status':'READY_FOR_GOVERNANCE / DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',
    'whole_mission_complete':False,'canonical_accepted':False,
    'readable_frozen_evidence':'https://drive.google.com/file/d/1c-ChRT727SavKOMC_j7lZIUebTw07pGc/view',
    'frozen_manifest':manifest,
    'source_fact':'Original/frozen rateType claim refuted, raw81/73 input and core preserved',
    'actual_changes':['Retain verified Worker package identity flag',
       'Revalidate paired allocation/REOPEN/registry at final claim',
       'Allow only explicitly authorized nonoverlapping successor REOPEN; ordinary replay still rejected'],
    'actual_chain':'Worker116 Windows private-input quality-only -> fixed fictitious synthetic CLI -> original evidence3301/result3302 -> new-claim recover_only with same original and no recalculation',
    'worker':r['worker'],'economic_evidence_increment':0,'new_allocation':False,'reopen_granted':False,
    'independent_acceptance':{'status':'PENDING','registry':r['registry_current'],
        'qualified_hermes_claim':'NOT_ESTABLISHED','canonical_consumption':'NOT_PROVEN',
        'constraint':'Existing registry/outbound QQ observer is not review ingress; no stopped native session revived or approval impersonated'},
    'rollback':{'Hub':'Exact six-file isolated restore and legacy behavior checked',
        'Windows':'25-test postactivation recovery candidate passed in isolation; no production downgrade or SYSTEM restart claimed',
        'original_output':'Actual separate-claim recovery succeeded without recalculation'},
    'capacity':{key:value for key,value in r['capacity'].items() if key!='objects'},
    'publication':{'source_Hub':'SAVED_HASH_READBACK','Hub_index_projection':'UPDATED_REVISION391',
        'Google_session':'Frozen readable bundle and machine summary uploaded and full-byte readback matched',
        'Google_unattended':'NOT_PROVEN: existing client/token files absent',
        'Mac_Obsidian':'Existing receiver actual pull and owned-section/footer readback verified',
        'receipt':k['receipt']},
    'next_receiver':'Qualified Hermes original-standard scoped independent review; registry has recorded pending discovery, no actual reviewer claim or consumption is asserted',
    'remaining_single_economic_decision':{'granted':False,'after_qualified_review':True,
        'research_identity':'QF-R1-BASIS-SIGN-CALIBRATION-620b42b9e73a15f4',
        'request':'One explicit paired development allocation plus lawful REOPEN on unchanged73-event input',
        'max_seconds':1800,'concurrency':1,'model_calls':0,'paid_calls':0,'automatic_retries':0,'real_money':False,
        'result_consumer':'Preserve first positive/negative/zero result; Hermes determines next governance action, no automatic second experiment'},
    'post_freeze_receipt_semantics':'Custody/publication/accounting supplement only; no frozen target, criteria or economic history changed',
    'readback_reference':{'path':REMOTE+'/final-readback.json',
        'sha256':hashlib.sha256((B/'final-readback.json').read_bytes()).hexdigest()}}
p=save('closeout.json',body)
intro='''# 本轮实际收口 / Same Mission\n
工程已到 READY_FOR_GOVERNANCE；不是整项 Mission 已验收。\n
已反证 rateType 诊断，修复真实身份/准入断点，Worker116 经正式机器链完成工程执行与原结果恢复。真实经济新增仍为0，没有新 allocation 或 REOPEN。\n
Hub 容量清理按消费者和恢复依赖执行；扣除本轮恢复/冻结/知识文件并预留末尾写入后，限定范围保守净回收6,127,616字节，可用10,972,758,016字节。不是大规模瘦身或全盘精确净变化。\n
独立验收尚未认领或正式消费；已登记待审，旧审批没有重启。Google会话发布和Obsidian镜像已有实际读回；Hub长期无人Google授权仍未闭合。\n
完整原始证据、冻结manifest、恢复范围：\nhttps://drive.google.com/file/d/1c-ChRT727SavKOMC_j7lZIUebTw07pGc/view\n
以下为同一冻结目标的接收、知识读回和最终容量凭据，不替代独立裁决。\n
'''
raw=(intro+json.dumps(body,ensure_ascii=False,indent=2)+'\n').encode()
entry=B/'cloud-delivery/CLOSEOUT.txt'
with entry.open('xb') as out:out.write(raw)
stage_files([p,entry,B/'final_readback.py',B/'build_closeout.py',B/'knowledge-readbacks/final-publication-result.json'])
print(json.dumps({'path':str(entry),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'frozen_manifest':manifest}))
