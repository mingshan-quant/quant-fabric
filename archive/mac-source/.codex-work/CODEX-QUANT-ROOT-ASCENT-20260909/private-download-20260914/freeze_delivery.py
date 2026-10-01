"""Scoped immutable freeze using the existing registry, never an acceptance write."""
import datetime
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

B=Path(__file__).resolve().parent
R=Path('/opt/quant-fabric');D=B.parent;F=B/'frozen'
ROOT_SHA='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
PARENT_SHA='d148d520c9c9300247abbb2898133df0332d2bff262a750bb055a7dba074766b'
MANIFEST_ID='QF-20260914-PRIVATE-DOWNLOAD-SAME-ROOT-CLOSURE-R1'

def main():
    assert B==R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/private-download-20260914'
    old=D/'live-preflight-20260913/freeze_delivery.py'
    spec=importlib.util.spec_from_file_location('retained_freeze_primitives',old)
    h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
    sys.path.insert(0,str(D/'research'))
    from deploy_api_pin_guard import host_identity
    host_identity()
    with (B/'.freeze-delivery.lock').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        parent=D/'live-preflight-20260913/frozen/delivery-manifest.json'
        h.require(h.sha(parent)==PARENT_SHA and h.sha(R/'00_root_seed/current_root_package.json')==ROOT_SHA,'parent_or_root_changed')
        facts=json.loads(h.read(B/'delivery-facts.json'));runtime=json.loads(h.read(B/'runtime/final-runtime.json'))
        proof=json.loads(h.read(B/'runtime/verified-live-chain.json'))
        h.require(proof['canonical_commits']==[3393,3398,3399,3400] and proof['economic_result_increment']==0 and proof['independent_acceptance'] is False,'proof_scope')
        refs=[]
        for row in facts['evidence']:
            p=h.within(B,row['relative_path']);raw=h.read(p)
            h.require(h.digest(raw)==row['sha256'] and len(raw)==row['bytes'],'referenced_evidence_changed')
            refs.append(h.ref(p,row['role'],raw))
        names=['DELIVERY.md','ACCEPTANCE-DELTA.md','delivery-facts.json','OWNER_CONTINUATION.txt',
               'runtime/verified-live-chain.json','runtime/worker-original-evidence.json']
        payload={name:h.read(B/name) for name in names}
        deployed=[]
        for row in runtime['deployed']:
            p=Path(row['path']);raw=h.read(p)
            h.require(h.digest(raw)==row['sha256'] and len(raw)==row['bytes'],'deployed_identity_changed')
            deployed.append(row)
            if p.suffix=='.py':payload['sources/'+str(p.relative_to(R))]=raw
        fingerprint=h.digest(h.encoded({'payload':{k:h.digest(v) for k,v in payload.items()},'refs':refs,'parent':PARENT_SHA}))
        stage=B/('.freeze-stage-'+fingerprint[:20]);folder=F if F.exists() else stage
        folder.mkdir(exist_ok=True)
        for name,raw in payload.items():h.put_once(h.within(folder,name),raw)
        mp=folder/'delivery-manifest.json'
        if mp.exists():
            manifest=json.loads(h.read(mp));h.require(manifest['freeze_input_sha256']==fingerprint,'freeze_input_conflict')
        else:
            manifest={'manifest_id':MANIFEST_ID,'task_id':D.name,'builder':'OpenAI Codex','created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'registry_role':'CURRENT_FROZEN_DELIVERY','immutable_delivery_manifest':True,
              'status':'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE','engineering_status':'READY_FOR_GOVERNANCE',
              'independent_acceptance':False,'whole_mission_complete':False,'freeze_input_sha256':fingerprint,
              'active_root_sha256':ROOT_SHA,'parent_delivery':h.ref(parent,'PRESERVED_ACCEPTED117_PARENT'),
              'criteria_authority':'Original Mission and SOP-2.13; independent native authority required',
              'supersede_semantics':'Scoped transport/diagnostic118 successor. Preserve accepted117 and real117failure; no oldgrant refill, no economic execution or acceptance.',
              'files':[h.ref(F/name,'FROZEN_BUILDER_ARTIFACT',payload[name]) for name in sorted(payload)],
              'deployed_runtime':deployed,'worker_runtime_identity':proof['runtime_identity'],'live_engineering_chain':proof,
              'new_economic_attempts':0,'economic_result_increment':0,'evidence_references':refs}
            h.put_once(mp,h.encoded(manifest))
        h.require({str(p.relative_to(folder)) for p in folder.rglob('*') if p.is_file()}==set(payload)|{'delivery-manifest.json'},'freeze_inventory_conflict')
        for p in folder.rglob('*'):
            if p.is_file():p.chmod(0o444)
        h.fsync_dir(folder)
        if folder!=F:os.rename(folder,F);h.fsync_dir(B)
        receipt_path=B/'frozen-receipt.json'
        if receipt_path.exists():
            receipt=json.loads(h.read(receipt_path));h.require(receipt['manifest']['sha256']==h.sha(F/'delivery-manifest.json'),'receipt_conflict')
        else:
            sys.path.insert(0,str(R/'10_scripts'));import canonical_delivery_registry as registry
            with registry.LOCK.open('a+') as registry_lock:
                fcntl.flock(registry_lock,fcntl.LOCK_EX)
                rows=registry.read_jsonl(registry.LEDGER)
                changes=registry.discover_new({str(x.get('event_id') or '') for x in rows},rows)
                state=registry.project(registry.read_jsonl(registry.LEDGER),changes)
                registry.atomic_json(registry.STATE,state);registry.atomic_json(registry.REPORT,state)
            matches=[x for x in state['deliveries'] if x.get('manifest_path')==str(F/'delivery-manifest.json')]
            h.require(len(matches)==1 and matches[0]['canonical_accepted'] is False,'registry_discovery_scope')
            receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'manifest':h.ref(F/'delivery-manifest.json','FROZEN_DELIVERY_MANIFEST'),
              'delivery':h.ref(F/'delivery-facts.json','BUILDER_FACTS'),'registry_discovery':matches[0],
              'qualified_review_claimed':False,'acceptance_consumed':False,'acceptance_key_accessed':False,
              'previous_manifest_unchanged':h.sha(parent)}
            h.put_once(receipt_path,h.encoded(receipt))
        print(json.dumps(receipt))

if __name__=='__main__':main()
