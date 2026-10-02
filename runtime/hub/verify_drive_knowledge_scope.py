#!/usr/bin/env python3
"""Post-consent Drive scope verification: fixed SOP + layered knowledge folders (read side).

Runs after a real re-authorization (invoked by the OAuth receiver's post-auth chain).
Read-only: confirms the fixed SOP file is readable (metadata + content hash/head),
and resolves/reads its parent folder's children to name the 01/02/03 layer folders
if present. Write capability is proven separately by the track-B publish step.
No content is persisted here beyond name/ids/sha/length (no secrets).
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import signal
import sys
import threading
import time

sys.path.insert(0, '/opt/quant-fabric/10_scripts')
from qf_knowledge_publication import native_backend as native  # noqa: E402
from qf_knowledge_publication.contract import ContractError  # noqa: E402

SOP_FILE_ID = '1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m'
PAGE_SIZE = 100
MAX_LISTING_ITEMS = 10000
MAX_LISTING_PAGES = 200
MAX_PAGE_BYTES = 256 * 1024
MAX_LISTING_BYTES = 16 * 1024 * 1024
MAX_LISTING_SECONDS = 60
FOLDER_MIME = 'application/vnd.google-apps.folder'


@contextmanager
def _listing_deadline():
    # A monotonic check alone cannot interrupt a stalled SDK execute(). Do not
    # displace an existing process timer, or pretend threads have a hard bound.
    if (threading.current_thread() is not threading.main_thread()
            or not hasattr(signal, 'setitimer')
            or any(signal.getitimer(signal.ITIMER_REAL))):
        raise ContractError('PARENT_LISTING_TIME_BOUND_UNAVAILABLE')
    previous = signal.getsignal(signal.SIGALRM)

    def expired(signum, frame):
        raise ContractError('PARENT_LISTING_BUDGET_TIME')

    signal.signal(signal.SIGALRM, expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, MAX_LISTING_SECONDS)
        yield time.monotonic() + MAX_LISTING_SECONDS
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def _text(value, max_bytes):
    if not isinstance(value, str) or not value or len(value) > max_bytes:
        raise ContractError('PARENT_LISTING_BAD_RESPONSE')
    try:
        if len(value.encode('utf-8')) > max_bytes or '\x00' in value:
            raise ContractError('PARENT_LISTING_BAD_RESPONSE')
    except UnicodeError:
        raise ContractError('PARENT_LISTING_BAD_RESPONSE') from None
    return value


def _page(listing):
    if (not isinstance(listing, dict) or 'files' not in listing
            or set(listing) - {'files', 'nextPageToken', 'incompleteSearch'}
            or not isinstance(listing['files'], list)):
        raise ContractError('PARENT_LISTING_BAD_RESPONSE')
    if 'incompleteSearch' in listing:
        if type(listing['incompleteSearch']) is not bool:
            raise ContractError('PARENT_LISTING_BAD_RESPONSE')
        if listing['incompleteSearch']:
            raise ContractError('PARENT_LISTING_INCOMPLETE_SEARCH')
    if len(listing['files']) > PAGE_SIZE:
        raise ContractError('PARENT_LISTING_BAD_RESPONSE')
    token = None
    if 'nextPageToken' in listing:
        token = _text(listing['nextPageToken'], 4096)
    for row in listing['files']:
        if not isinstance(row, dict) or set(row) != {'id', 'name', 'mimeType'}:
            raise ContractError('PARENT_LISTING_BAD_RESPONSE')
        _text(row['id'], 1024)
        _text(row['name'], 4096)
        _text(row['mimeType'], 256)
    # Bound decoded metadata without a second whole-page buffer. The SDK has
    # already received/decoded the response; this is not a wire-byte limit.
    size = 0
    for chunk in json.JSONEncoder(ensure_ascii=False).iterencode(listing):
        size += len(chunk.encode('utf-8'))
        if size > MAX_PAGE_BYTES:
            raise ContractError('PARENT_LISTING_BUDGET_PAGE_BYTES')
    return listing['files'], token, size


def _list_layers(fh, parent_id):
    seen_ids, seen_tokens, layers = {}, set(), []
    count = pages = response_bytes = 0
    token = None
    with _listing_deadline() as deadline:
        while True:
            if time.monotonic() >= deadline:
                raise ContractError('PARENT_LISTING_BUDGET_TIME')
            if pages >= MAX_LISTING_PAGES:
                raise ContractError('PARENT_LISTING_BUDGET_PAGES')
            if count >= MAX_LISTING_ITEMS:
                raise ContractError('PARENT_LISTING_BUDGET_ITEMS')
            if response_bytes >= MAX_LISTING_BYTES:
                raise ContractError('PARENT_LISTING_BUDGET_RESPONSE_BYTES')
            kwargs = dict(q="'%s' in parents and trashed = false" % parent_id,
                          fields='files(id,name,mimeType),nextPageToken,incompleteSearch',
                          pageSize=PAGE_SIZE)
            if token is not None:
                kwargs['pageToken'] = token
            listing = fh.list(**kwargs).execute(num_retries=0)
            rows, next_token, size = _page(listing)
            pages += 1
            if time.monotonic() >= deadline:
                raise ContractError('PARENT_LISTING_BUDGET_TIME')
            if count + len(rows) > MAX_LISTING_ITEMS:
                raise ContractError('PARENT_LISTING_BUDGET_ITEMS')
            response_bytes += size
            if response_bytes > MAX_LISTING_BYTES:
                raise ContractError('PARENT_LISTING_BUDGET_RESPONSE_BYTES')
            if next_token is not None:
                if next_token in seen_tokens:
                    raise ContractError('PARENT_LISTING_REPEATED_TOKEN')
                seen_tokens.add(next_token)
            for row in rows:
                file_id = row['id']
                fingerprint = hashlib.sha256(json.dumps(
                    [row['name'], row['mimeType']], ensure_ascii=False).encode('utf-8')).digest()
                if file_id in seen_ids:
                    reason = ('DUPLICATE_ID' if seen_ids[file_id] == fingerprint else 'CONFLICTING_ID')
                    raise ContractError('PARENT_LISTING_' + reason)
                seen_ids[file_id] = fingerprint
                count += 1
                if row['mimeType'] == FOLDER_MIME and row['name'].strip()[:2] in ('01', '02', '03'):
                    layers.append(dict(row))
            # Keep only layer metadata and bounded ID digests between requests.
            del rows, listing
            if next_token is None:
                break
            token = next_token
        if time.monotonic() >= deadline:
            raise ContractError('PARENT_LISTING_BUDGET_TIME')
    return count, layers, {'complete': True, 'pages': pages, 'response_bytes': response_bytes}


def run(api=None):
    api = native.HermesDrive() if api is None else api
    api.refresh_readonly()
    fh = api.service.files()
    sop = fh.get(fileId=SOP_FILE_ID,
                 fields='id,name,mimeType,version,modifiedTime,parents,size').execute(num_retries=0)
    content = fh.get_media(fileId=SOP_FILE_ID).execute(num_retries=0)
    parents = sop.get('parents') or []
    parent = None
    children_count, layers = 0, []
    listing_status = {'complete': True, 'pages': 0, 'response_bytes': 0}
    if parents:
        parent = fh.get(fileId=parents[0], fields='id,name,mimeType').execute(num_retries=0)
        children_count, layers, listing_status = _list_layers(fh, parents[0])
    head = content[:300].decode('utf-8', errors='replace')
    return {
        'status': 'DRIVE_SCOPE_VERIFIED',
        'read_verified': True,
        'sop': {'file_id': sop.get('id'), 'name': sop.get('name'),
                'version': sop.get('version'), 'modified_time': sop.get('modifiedTime'),
                'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest(),
                'first_line': head.splitlines()[0] if head else ''},
        'parent': parent,
        'children_count': children_count,
        'parent_listing': listing_status,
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
