"""Publish scoped receipts through the existing mission knowledge index."""
from datetime import datetime,timezone
import fcntl
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

BASE=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
DELTA=BASE/'offline-collaboration-20260911'
OUT=BASE/'knowledge-closure-20260911-offline'
INDEX=BASE/'knowledge/delivery-checkpoint.json'

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def save(name,value):
    path=OUT/name;raw=(json.dumps(value,sort_keys=True,indent=2)+'\n').encode()
    if path.exists():
        if path.read_bytes()!=raw:raise RuntimeError('RECEIPT_IDENTITY_CONFLICT:'+name)
    else:path.write_bytes(raw)
    return path

def main():
    # Reuse the already deployed atomic index/validation implementation.
    spec=importlib.util.spec_from_file_location('existing_index_writer',DELTA/'existing_index_writer.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    OUT.mkdir(exist_ok=True)
    receipt=json.loads((DELTA/'frozen-receipt.json').read_text())
    if sha(DELTA/'frozen/manifest.json')!=receipt['frozen_manifest_sha256']:raise RuntimeError('FROZEN_HASH_CONFLICT')
    for row in json.loads((DELTA/'frozen/manifest.json').read_text())['files']:
        p=DELTA/'frozen'/row['path']
        if p.resolve()!=p or sha(p)!=row['sha256']:raise RuntimeError('FROZEN_FILE_CONFLICT')
    source=save('source-reference.json',{'mission':BASE.name,'source':'../offline-collaboration-20260911/received-contract.txt',
        'source_sha256':sha(DELTA/'received-contract.txt'),'receipt_path':str(DELTA/'reception-receipt.json'),
        'receipt_sha256':sha(DELTA/'reception-receipt.json'),'classification':'OWNER_CONTINUATION_RECEIVED_NOT_NEW_ROOT'})
    coordination=save('coordination.json',{'mission':BASE.name,'current_delivery':str(DELTA/'frozen/builder_delivery.json'),
        'manifest_sha256':receipt['frozen_manifest_sha256'],'entry':'https://drive.google.com/file/d/160AM1Z3m4vUS5iqVSjjwcknqIrAknCnE/view',
        'mature_target':str(BASE/'monitor-daily-20260911/independent_acceptance_package.json'),
        'mature_standard_unchanged':True,'offline_delta_separate_acceptance':True,
        'receiver':'cloud-hub-01/Hermes existing native acceptance when Owner available',
        'native_approval_status':'STOPPED_NO_NEW_APPROVAL_ATTEMPT','acceptance_result':None,'canonical_acceptance_receipt':None,
        'automatic_model_receiver':'UNPROVED_OFFICIAL_CONTROL_SOCKET_ABSENT_NOT_ENABLED',
        'deterministic_receiver':'EXISTING_MAC_KNOWLEDGE_PULL_900_SECONDS',
        'new_economic_attempts':0,'new_scheduler':False})
    cloud=save('cloud-reference.json',json.loads((DELTA/'cloud-reference.json').read_text()))
    mac=save('mac-reference.json',{'mission':BASE.name,
        'receipt_path':str(DELTA/'frozen/evidence/mac-final-last-run.json'),
        'receipt_sha256':sha(DELTA/'frozen/evidence/mac-final-last-run.json'),
        'note_sha256':sha(DELTA/'frozen/evidence/mac-final-note.md'),
        'status':'REAL_RECEIVE_RECONCILE_AND_READBACK','natural_first_run':'2026-09-11T04:33:21.912221+00:00',
        'later_corrected_receipt':'CONTROLLED_VALIDATION','model_calls_by_receiver':0,
        'owner_read_status':'UNKNOWN_NOT_INFERRED_FROM_MIRROR'})
    with (BASE/'knowledge/runtime/delivery-checkpoint.lock').open('a+') as lock:
        fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
        before=INDEX.read_bytes();current=json.loads(before)
        if current.get('mission')!=BASE.name or current.get('schema')!='mission-knowledge-index/v1':raise RuntimeError('INDEX_SCOPE')
        entries={e['role']:e for e in current['entries']}
        for role,p in [('source_record',source),('coordination',coordination),('google_upload',cloud),('mac_mirror',mac)]:
            prev=entries.get(role,{})
            if prev.get('path')==str(p.relative_to(BASE)) and prev.get('sha256')==sha(p):continue
            entries[role]={'role':role,'path':str(p.relative_to(BASE)),'sha256':sha(p),'recorded_at':datetime.now(timezone.utc).isoformat()}
        for e in entries.values():mod.validate_entry(e)
        pre=OUT/'delivery-checkpoint.preimage.json'
        if not pre.exists():pre.write_bytes(before)
        value={'schema':'mission-knowledge-index/v1','mission':BASE.name,'entries':list(entries.values())}
        mod.atomic_json(INDEX,value)
        record={'at':datetime.now(timezone.utc).isoformat(),'before_sha256':hashlib.sha256(before).hexdigest(),
                'after_sha256':sha(INDEX),'preimage_sha256':sha(pre),'acceptance_started':False,
                'source_scope':'DERIVATIVE_KNOWLEDGE_INDEX_NOT_CANONICAL_ACCEPTANCE','receipt':'UPDATED_REFERENCES'}
        mod.atomic_json(OUT/'publication-receipt.json',record)
        print(json.dumps(record))

if __name__=='__main__':main()
