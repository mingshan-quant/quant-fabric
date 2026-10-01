"""One-shot report-source/checkpoint CAS; no research or authority mutation."""
import copy
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

MISSION='CODEX-QUANT-ROOT-ASCENT-20260909'
DOC='qf-research-recovery-20260915.md'
MANIFEST='qf-publication-manifest-20260915.json'
DEST='knowledge-closure-20260921-r48-economic-truth'
MAPPING={'source_record':'source-reference.json','coordination':'coordination.json'}

def module(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod

def check(ok,why):
    if not ok: raise ValueError(why)

def apply(root,bundle,io,facts,contract,publisher,fault=lambda _:None):
    root=Path(root);bundle=Path(bundle)
    plan=json.loads((bundle/'plan.json').read_bytes())
    inputs={n:(bundle/n).read_bytes() for n in plan['files']}
    check(all(io.sha(raw)==plan['files'][n] for n,raw in inputs.items()),'bundle_hash')
    d=root/'04_reports'/MISSION;k=root/'04_reports/knowledge_publication_20260916'
    destination=plan.get('destination',DEST)
    check(destination in {DEST,DEST+'-r27'},'destination_scope')
    index=d/'knowledge/delivery-checkpoint.json';dest=d/destination
    for ref in plan['references'].values(): io.checked(root,ref)
    new_manifest=json.loads(inputs[MANIFEST]);old_manifest=json.loads(inputs['manifest.preimage.json'])
    revision=old_manifest['revision']+1
    check(revision in {26,27} and contract.validate_document(inputs[DOC])['revision']==revision,'source_revision')
    expected=copy.deepcopy(old_manifest);expected['revision']=revision
    expected['documents'][0]['sha256']=io.sha(inputs[DOC])
    check(new_manifest==expected,'manifest_scope')
    check(len(expected['documents'])==1 and expected['documents'][0]['key']=='research-recovery-20260915','document_scope')
    # Use the two existing writer locks; retain a recoverable byte-bound intent.
    with publisher.writer(k),io.lock(d/'knowledge/runtime/delivery-checkpoint.lock'):
        source_before=inputs['source.preimage.md'];manifest_before=inputs['manifest.preimage.json']
        index_before=inputs['checkpoint.preimage.json'];after=inputs['checkpoint.json']
        for path,before,target in [(k/DOC,source_before,inputs[DOC]),(k/MANIFEST,manifest_before,inputs[MANIFEST]),(index,index_before,after)]:
            check(not path.is_symlink() and path.read_bytes() in (before,target),'foreign_update:'+str(path))
        old=json.loads(index_before);new=json.loads(after)
        check({e['role']:e for e in old['entries'] if e['role'] not in MAPPING}=={e['role']:e for e in new['entries'] if e['role'] not in MAPPING},'unrelated_role_changed')
        check(set(new)==set(old)=={'schema','mission','entries'} and new['mission']==MISSION,'checkpoint_scope')
        def reader(path,limit):
            raw=after if path==index else inputs[path.name] if path.parent==dest else path.read_bytes()
            check(len(raw)<=limit,'reader_limit');return raw
        coord={};now=datetime.now(timezone.utc)
        view=facts.knowledge_records(root,reader,{},coord,now)
        check(view['status']=='EXPLICIT_REFERENCES' and all(e['status']=='HASH_BOUND_RECORD_NOT_LIVE_PROBE' for e in view['records']),'reference_contract')
        check(coord['status']=='HASH_BOUND_ATTRIBUTED_CLAIMS','coordination_contract')
        io.frozen(bundle/'intent.json',io.encoded({'plan_sha256':io.sha((bundle/'plan.json').read_bytes()),'targets':[str(k/DOC),str(k/MANIFEST),str(index)]}))
        io.frozen(k/('qf-research-recovery-20260915.r'+str(old_manifest['revision'])+'.md'),source_before)
        for name in MAPPING.values():io.frozen(dest/name,inputs[name])
        io.frozen(dest/'delivery-checkpoint.preimage.json',index_before)
        for stage,path,before,target in [('source',k/DOC,source_before,inputs[DOC]),('manifest',k/MANIFEST,manifest_before,inputs[MANIFEST]),('index',index,index_before,after)]:
            if path.read_bytes()!=target:io.replace_checked(path,before,target)
            fault(stage)
        contract.load_projection(k/MANIFEST)
        receipt={'at':now.isoformat(),'status':'SOURCE_AND_EXISTING_CHECKPOINT_COMMITTED','source':{'path':str(k/DOC),'sha256':io.sha(inputs[DOC]),'revision':revision},'checkpoint':{'path':str(index),'sha256':io.sha(after)},'history_preserved':True,'other_roles_preserved':True,'google':'NOT_PROVEN_BY_SOURCE_COMMIT','mac':'NOT_PROVEN_BY_SOURCE_COMMIT','new_scheduler':False,'research_authority_mutations':False,'independent_acceptance':False}
        receipt_path=bundle/'commit-receipt.json'
        if receipt_path.exists():return dict(json.loads(receipt_path.read_bytes()),replay=True)
        io.frozen(receipt_path,io.encoded(receipt));return receipt
