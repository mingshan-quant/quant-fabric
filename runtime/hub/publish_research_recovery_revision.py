#!/usr/bin/env python3
"""Publish the next research-recovery revision (original identity) to its fixed Drive file.

Track B publisher for 04_reports/knowledge_publication_20260916/:
- content = the local doc bytes as-is (verified: published sha == local archive sha);
- target file/folder pinned; update -> byte readback -> drive version readback;
- state/bindings/last-verified updated under the existing writer lock;
- reuses the existing credential (native backend); no discovery, no header transform.
"""
import argparse
import io
import json
import re
import sys
from datetime import datetime, timezone
from hashlib import sha256 as _sha
from pathlib import Path

sys.path.insert(0, '/opt/quant-fabric/10_scripts')
from qf_knowledge_publication import native_backend as native  # noqa: E402
from qf_knowledge_publication import publisher  # noqa: E402
from qf_knowledge_publication.contract import (  # noqa: E402
    ContractError, bounded_read, write_json,
)

DOC = Path('/opt/quant-fabric/04_reports/knowledge_publication_20260916/qf-research-recovery-20260915.md')
STATE_DIR = DOC.parent
FILE_ID = '1MnbJ9AfYPwyj0e8sJwiGcPcZZ_-vpJi0'
FOLDER_ID = '19r4lwCLfx6p9HggPqLWTmXv1kClrU70V'
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
KEY = 'research-recovery-20260915'
NAME = 'qf-research-recovery-20260915.md'
TITLE_RE = re.compile(r'^# qf-research-recovery-20260915\.md（修订 (\d+)）')
MAX_BYTES = 65536


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def load_content():
    content = bounded_read(DOC, limit=MAX_BYTES)
    text = content.decode('utf-8')
    m = TITLE_RE.match(text.splitlines()[0])
    if not m:
        raise ContractError('REVISION_TITLE_REQUIRED')
    return content, int(m.group(1))


def run(api=None, state_dir=None, content=None, revision=None):
    state_dir = Path(state_dir) if state_dir else STATE_DIR
    if content is None or revision is None:
        loaded, rev = load_content()
        if content is None:
            content = loaded
        if revision is None:
            revision = rev
    if len(content) > MAX_BYTES:
        raise ContractError('CONTENT_SIZE_REJECTED')
    state_path = state_dir / 'publication-state.json'
    lv_path = state_dir / 'publication-last-verified.json'
    with publisher.writer(state_dir):
        state = json.loads(bounded_read(state_path)) if state_path.exists() else {}
        if state.get('folder_id') != FOLDER_ID or state.get('mission') != MISSION:
            raise ContractError('PUBLICATION_STATE_IDENTITY_REJECTED')
        binding = (state.get('bindings') or {}).get(KEY)
        if not binding or binding.get('file_id') != FILE_ID:
            raise ContractError('BINDING_REQUIRED_AND_PINNED')
        prior_rev = int(binding.get('revision') or 0)
        if revision <= prior_rev:
            raise ContractError('NON_INCREMENTAL_REVISION')
        api = api or native.HermesDrive()
        api.refresh_readonly()
        fh = api.service.files()
        meta = fh.get(fileId=FILE_ID, fields='id,name,parents,shared,trashed,version,mimeType').execute(num_retries=0)
        if (meta.get('id') != FILE_ID or meta.get('name') != NAME
                or meta.get('parents') != [FOLDER_ID] or meta.get('shared') is not False
                or meta.get('trashed') is not False):
            raise ContractError('FILE_IDENTITY_REJECTED')
        remote = fh.get_media(fileId=FILE_ID).execute(num_retries=0)
        digest = _sha(content).hexdigest()
        result = {'key': KEY, 'file_id': FILE_ID, 'revision': revision, 'sha256': digest,
                  'verified_at': now_iso(), 'canonical': False}
        if remote == content:
            result['outcome'] = 'DEDUP_NOOP'
        else:
            from googleapiclient.http import MediaIoBaseUpload
            media = MediaIoBaseUpload(io.BytesIO(content), mimetype='text/markdown', resumable=False)
            fh.update(fileId=FILE_ID, media_body=media, fields='id,version').execute(num_retries=0)
            if fh.get_media(fileId=FILE_ID).execute(num_retries=0) != content:
                raise ContractError('PUBLICATION_READBACK_MISMATCH')
            result['outcome'] = 'UPDATED'
        result['drive_version'] = fh.get(fileId=FILE_ID, fields='id,version').execute(num_retries=0).get('version')
        result['readback_verified'] = True
        binding.update(name=NAME, file_id=FILE_ID, revision=revision, sha256=digest,
                       verified=True, version=result['drive_version'])
        state.setdefault('bindings', {})[KEY] = binding
        state['drive_publish'] = {
            'status': 'UPDATED_VERIFIED', 'at': result['verified_at'],
            'detail': 'revision %d published, byte readback + drive version %s' % (revision, result['drive_version']),
            'local_ready': {'current': '%s (revision %d published+readback)' % (NAME, revision)},
        }
        write_json(state_path, state)
        write_json(lv_path, {'verified_at': result['verified_at'], 'revision': revision,
                             'sha256': digest, 'drive_version': result['drive_version']})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true', help='validate content/state only; no Drive calls')
    args = parser.parse_args()
    try:
        content, revision = load_content()
        if args.dry_run:
            state = json.loads(bounded_read(STATE_DIR / 'publication-state.json'))
            binding = (state.get('bindings') or {}).get(KEY) or {}
            print(json.dumps({'mode': 'DRY_RUN', 'revision': revision,
                              'sha256': _sha(content).hexdigest(), 'bytes': len(content),
                              'prior_revision': binding.get('revision'),
                              'binding_pinned': binding.get('file_id') == FILE_ID,
                              'target_file': FILE_ID, 'folder': FOLDER_ID}, sort_keys=True))
            return 0
        result = run()
        print(json.dumps(result, sort_keys=True))
        return 0
    except (ContractError, native.Gap, native.ApiFailure) as exc:
        print(json.dumps({'status': str(exc), 'published': False, 'readback_verified': False}))
        return 3
    except Exception:
        print(json.dumps({'status': 'PUBLICATION_FAILURE_REDACTED', 'published': False}))
        return 4


if __name__ == '__main__':
    raise SystemExit(main())
