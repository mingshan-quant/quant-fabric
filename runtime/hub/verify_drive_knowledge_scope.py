#!/usr/bin/env python3
"""Post-consent Drive scope verification: fixed SOP + layered knowledge folders (read side).

Runs after a real re-authorization (invoked by the OAuth receiver's post-auth chain).
Read-only: confirms the fixed SOP file is readable (metadata + content hash/head),
and resolves/reads its parent folder's children to name the 01/02/03 layer folders
if present. Write capability is proven separately by the track-B publish step.
No content is persisted here beyond name/ids/sha/length (no secrets).
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, '/opt/quant-fabric/10_scripts')
from qf_knowledge_publication import native_backend as native  # noqa: E402
from qf_knowledge_publication.contract import ContractError  # noqa: E402

SOP_FILE_ID = '1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m'
MAX_CHILDREN = 100


def run(api=None):
    api = api or native.HermesDrive()
    api.refresh_readonly()
    fh = api.service.files()
    sop = fh.get(fileId=SOP_FILE_ID,
                 fields='id,name,mimeType,version,modifiedTime,parents,size').execute(num_retries=0)
    content = fh.get_media(fileId=SOP_FILE_ID).execute(num_retries=0)
    parents = sop.get('parents') or []
    parent = None
    children = []
    if parents:
        parent = fh.get(fileId=parents[0], fields='id,name,mimeType').execute(num_retries=0)
        listing = fh.list(q="'%s' in parents and trashed = false" % parents[0],
                          fields='files(id,name,mimeType),nextPageToken',
                          pageSize=MAX_CHILDREN).execute(num_retries=0)
        if listing.get('nextPageToken'):
            raise ContractError('PARENT_LISTING_UNBOUNDED')
        children = [{'id': f.get('id'), 'name': f.get('name'), 'mimeType': f.get('mimeType')}
                    for f in listing.get('files', [])]
    layers = [c for c in children if (c.get('name') or '').strip()[:2] in ('01', '02', '03')]
    head = content[:300].decode('utf-8', errors='replace')
    return {
        'status': 'DRIVE_SCOPE_VERIFIED',
        'read_verified': True,
        'sop': {'file_id': sop.get('id'), 'name': sop.get('name'),
                'version': sop.get('version'), 'modified_time': sop.get('modifiedTime'),
                'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest(),
                'first_line': head.splitlines()[0] if head else ''},
        'parent': parent,
        'children_count': len(children),
        'layer_folders': layers,
        'note': 'write capability proven separately by the track-B publish step',
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true', help='validate imports/config only; no Drive calls')
    args = parser.parse_args()
    if args.dry_run:
        print(json.dumps({'mode': 'DRY_RUN', 'sop_file_id': SOP_FILE_ID}, sort_keys=True))
        return 0
    try:
        print(json.dumps(run(), ensure_ascii=False, sort_keys=True))
        return 0
    except (ContractError, native.Gap, native.ApiFailure) as exc:
        print(json.dumps({'status': str(exc), 'read_verified': False}))
        return 3
    except Exception:
        print(json.dumps({'status': 'DRIVE_SCOPE_VERIFY_FAILED_REDACTED', 'read_verified': False}))
        return 4


if __name__ == '__main__':
    raise SystemExit(main())
