#!/usr/bin/env python3
"""Prepare one existing-file update, or verify an approved connector readback.

No Drive/network writes. Main must revalidate both ends and approve the exact
candidate hash before calling the named native connector action.
"""
import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from publication_contract import (MISSION, FOLDER, ContractError, bounded_read, digest,
                                  load_projection, validate_document, write_json)

FILE = '1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg'
OWNER_INTENT = '1-jfM2Hax2I2GNuG1dkbhI6GntIQeJW5a'
TOOL = 'mcp__codex_apps__google_drive_update_file'

def metadata_guard(meta):
    if (meta.get('id') != FILE or meta.get('title') != 'latest_handoff.md'
        or meta.get('mime_type') != 'text/markdown' or meta.get('parent_ids') != [FOLDER]
        or meta.get('shared') is not False or meta.get('drive_id') is not None
        or meta.get('source_visibility_status') != 'permission_metadata_available'
        or meta.get('permissions') != [{'type':'user','role':'owner','emailAddress':None,
            'domain':None,'displayName':None,'allowFileDiscovery':None}]):
        raise ContractError('PRIVATE_EXISTING_TARGET_CONFLICT')

def compare(before, after):
    old, new = validate_document(before), validate_document(after)
    if new['revision'] < old['revision']:
        raise ContractError('REMOTE_NEWER_DO_NOT_OVERWRITE')
    if new['revision'] == old['revision'] and before != after:
        raise ContractError('SAME_REVISION_IDENTITY_CONFLICT')
    return 'DEDUP_NOOP' if before == after else 'UPDATE_EXISTING_REQUIRED'

def prepare(directory=HERE):
    evidence = json.loads(bounded_read(directory / 'drive_reads.json'))
    meta = next(f for f in evidence['files'] if f['id'] == FILE)
    if (directory / 'drive-current.metadata.json').exists():
        meta = json.loads(bounded_read(directory / 'drive-current.metadata.json'))
    metadata_guard(meta)
    manifest, docs = load_projection(directory / 'publication.json')
    if len(docs) != 1 or docs[0]['name'] != 'latest_handoff.md' or docs[0]['drive_file_id'] != FILE:
        raise ContractError('EXACT_MAIN_DESIGNATED_DOCUMENT_REQUIRED')
    hub = json.loads(bounded_read(directory / 'hub_snapshot.json'))
    body = bounded_read(directory / 'latest_handoff.md')
    old = bounded_read(directory / meta['local_readback'])
    if (hub['body_sha256'] != digest(body) or hub['manifest_sha256'] != digest(bounded_read(directory / 'publication.json'))
        or hub['revision'] != manifest['revision'] or hub['host_identity_verified'] is not True):
        raise ContractError('CAPTURE_IDENTITY_CONFLICT')
    result = {'schema':'same_task_drive_update_candidate/v1','mission':MISSION,
        'status':'PREPARED_NOT_EXECUTED','approval':'MAIN_EXACT_HASH_APPROVAL_REQUIRED',
        'drive_writes':0,'hub_writes':0,'canonical':False,
        'operation':compare(old,body),'source_observed_at':hub['checked_at'],
        'before':{'file_id':FILE,'revision':validate_document(old)['revision'],
            'sha256':digest(old),'modified_time':meta['modified_time']},
        'candidate':{'path':str((directory/'latest_handoff.md').absolute()),'revision':manifest['revision'],
            'sha256':digest(body),'size':len(body),'manifest_sha256':hub['manifest_sha256']},
        'tool':TOOL,'arguments':{'fileId':FILE,'file_uri':str((directory/'latest_handoff.md').absolute()),
            'mime_type':'text/markdown'},
        'unchanged_fields':['fileId','name','parents','permissions','sharing'],
        'owner_intent_reference':{'file_id':OWNER_INTENT,'root_authority':False,'runtime_evidence':False},
        'capability':{'session_reads_verified':True,'session_update_this_revision_exercised':False,
            'hub_offline_grant_verified':False,'durable_hub_drive_writer_verified':False},
        'pre_apply':['Reread Hub pair and require this exact manifest/body hash, otherwise prepare again.',
            'Reread existing Drive metadata/body; reject newer or same-revision conflicting bytes.',
            'If already identical, emit DEDUP_NOOP without calling update_file.',
            'Main coordinates the sole publisher during read/update/readback; connector exposes no atomic If-Match.',
            'No parent/name/permission changes and no new file upload.'],
        'post_apply':['Fetch exact existing file again; compare complete UTF-8 bytes, hash and revision.',
            'Verify private metadata and parent unchanged; repeat read only for duplicate suppression.',
            'If update reply is uncertain, read first. Never retry a mutation without reconciliation.'],
        'coverage_gap':'This revision is a cached projection, not a complete recovery/balance/learning narrative.'}
    if result['operation'] == 'DEDUP_NOOP':
        result['status'] = 'VERIFIED_DEDUP_NOOP'
        result['approval'] = 'NO_WRITE_NEEDED'
        result['arguments'] = None
    main_receipt = directory / 'drive-rev9-main-receipt.json'
    if main_receipt.exists():
        result['main_update_receipt'] = {'path':str(main_receipt), 'sha256':digest(bounded_read(main_receipt)),
            'scope':'Main mutation receipt; this sidecar independently read back only.'}
    write_json(directory / 'drive_update_candidate.json',result)
    return result

def verify_readback(metadata, body, directory=HERE):
    candidate = json.loads(bounded_read(directory / 'drive_update_candidate.json'))
    metadata_guard(metadata)
    if (digest(body) != candidate['candidate']['sha256']
        or validate_document(body)['revision'] != candidate['candidate']['revision']
        or body != bounded_read(directory / 'latest_handoff.md')):
        raise ContractError('ACTUAL_READBACK_MISMATCH')
    return {'schema':'same_task_drive_readback/v1','mission':MISSION,'file_id':FILE,
        'status':'EXACT_READBACK_VERIFIED','revision':candidate['candidate']['revision'],
        'sha256':digest(body),'private_metadata_verified':True,'canonical':False,
        'background_auth_verified':False,'mutation_proven_by_this_read':False}

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--readback-metadata',type=Path)
    p.add_argument('--readback-body',type=Path)
    a=p.parse_args()
    try:
        if a.readback_metadata or a.readback_body:
            if not (a.readback_metadata and a.readback_body): raise ContractError('BOTH_READBACK_INPUTS_REQUIRED')
            result=verify_readback(json.loads(bounded_read(a.readback_metadata)),bounded_read(a.readback_body))
            write_json(HERE/'drive_readback_receipt.json',result)
        else: result=prepare()
        print(json.dumps(result,indent=2))
    except ContractError as exc:
        print(json.dumps({'status':str(exc),'drive_writes':0}))
        raise SystemExit(3)
