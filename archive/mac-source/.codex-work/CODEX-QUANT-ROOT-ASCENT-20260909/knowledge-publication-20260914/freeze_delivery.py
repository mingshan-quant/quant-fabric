"""One scoped Builder freeze and existing registry discovery, never acceptance."""
import datetime
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import sys

B=Path(__file__).resolve().parent;D=B.parent;R=Path('/opt/quant-fabric');F=B/'frozen'
ROOT='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
ID='QF-20260914-KNOWLEDGE-PUBLICATION-CLOSURE-R1'

def main():
    assert B==R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge-publication-20260914'
    spec=importlib.util.spec_from_file_location('existing_freeze',D/'live-preflight-20260913/freeze_delivery.py')
    h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
    sys.path.insert(0,str(R/'10_scripts'))
    from qf_knowledge_publication.reader import identity
    identity()
    with (B/'.freeze.lock').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        h.require(h.sha(R/'00_root_seed/current_root_package.json')==ROOT,'ROOT_CHANGED')
        facts=json.loads(h.read(B/'delivery-facts.json'));proof=json.loads(h.read(B/'runtime/natural-proof.json'))
        h.require(proof['status']=='NATURAL_PROJECTION_VERIFIED' and facts['new_economic_attempts']==0,'RUNTIME_SCOPE')
        refs=[]
        for r in facts['evidence_references']:
            p=h.within(B,r['relative_path']);raw=h.read(p)
            h.require(h.digest(raw)==r['sha256'] and len(raw)==r['bytes'],'EVIDENCE_CHANGED')
            refs.append(h.ref(p,r['role'],raw))
        source=proof['source_custody'];p=h.within(B,Path(source['path']).relative_to(B))
        h.require(h.sha(p)==source['sha256'] and p.stat().st_size==source['bytes'],'SOURCE_CUSTODY_CHANGED')
        refs.append(h.ref(p,'HUB_ONLY_SOURCE_CUSTODY_EXCLUDE_CLOUD_EXPORT'))
        deployed=json.loads(h.read(B/'runtime/deployment.json'))['deployed']
        for r in deployed:h.require(h.sha(Path(r['path']))==r['sha256'],'DEPLOYED_SOURCE_CHANGED')
        names=['DELIVERY.md','ACCEPTANCE.md','delivery-facts.json','runtime/natural-proof.json',
               'projection/candidate/observer_knowledge_projection.py','projection/candidate/mission_live_facts.py']
        payload={name:h.read(B/name) for name in names}
        fingerprint=h.digest(h.encoded({'payload':{n:h.digest(v) for n,v in payload.items()},'refs':refs}))
        stage=B/('.freeze-stage-'+fingerprint[:20]);folder=F if F.exists() else stage;folder.mkdir(exist_ok=True)
        for n,raw in payload.items():h.put_once(h.within(folder,n),raw)
        mp=folder/'delivery-manifest.json'
        if mp.exists():h.require(json.loads(h.read(mp))['freeze_input_sha256']==fingerprint,'FREEZE_CONFLICT')
        else:
            manifest={'manifest_id':ID,'task_id':D.name,'created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'builder':'OpenAI Codex','registry_role':'CURRENT_FROZEN_DELIVERY','immutable_delivery_manifest':True,
              'status':'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE','independent_acceptance':False,
              'whole_mission_complete':False,'active_root_sha256':ROOT,'freeze_input_sha256':fingerprint,
              'files':[h.ref(F/n,'FROZEN_BUILDER_ARTIFACT',payload[n]) for n in sorted(payload)],
              'evidence_references':refs,'deployed_runtime':deployed,
              'scope':'Knowledge projection input bound, attributed coordination and existing pending-reference repair only.',
              'supersede_semantics':'Append-only knowledge successor; preserve prior defect, C1, accepted118 and settled73 economic history. No new research allocation.',
              'next_receiver':'cloud-hub-01 / Hermes','qualified_review_claimed':False,
              'external_gaps':facts['external_gaps'],'economic_result_increment':0,'new_economic_attempts':0}
            h.put_once(mp,h.encoded(manifest))
        for p in folder.rglob('*'):
            if p.is_file():p.chmod(0o444)
        h.fsync_dir(folder)
        if folder!=F:os.rename(folder,F);h.fsync_dir(B)
        import canonical_delivery_registry as registry
        with registry.LOCK.open('a+') as rlock:
            fcntl.flock(rlock,fcntl.LOCK_EX)
            rows=registry.read_jsonl(registry.LEDGER)
            changed=registry.discover_new({str(r.get('event_id') or '') for r in rows},rows)
            state=registry.project(registry.read_jsonl(registry.LEDGER),changed)
            registry.atomic_json(registry.STATE,state);registry.atomic_json(registry.REPORT,state)
        matches=[r for r in state['deliveries'] if r.get('manifest_path')==str(F/'delivery-manifest.json')]
        h.require(len(matches)==1,'REGISTRY_IDENTITY_AMBIGUITY')
        receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
          'manifest':h.ref(F/'delivery-manifest.json','FROZEN_BUILDER_MANIFEST'),'registry_discovery':matches[0],
          'named_next_receiver':'cloud-hub-01 / Hermes','review_claim_proved':False,
          'native_review_started_by_builder':False,'acceptance_written_by_builder':False,
          'notification_is_not_review_receipt':True}
        h.put_once(B/'frozen-receipt.json',h.encoded(receipt));print(json.dumps(receipt))

if __name__=='__main__':main()
