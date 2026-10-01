"""Freeze only this local adapter, with existing helper and preflight references."""
from datetime import datetime, timezone
import difflib
import json
from pathlib import Path
import publish_knowledge as p

HERE = p.HERE
PRIOR = p.M / 'live-preflight-20260913/knowledge-adapter'


def identity(path):
    raw = p.k.read(path)
    return {'path': str(path), 'sha256': p.k.sha(raw), 'bytes': len(raw)}


test = HERE / 'test-result-277eb3b05d0e3f02450d538cb95b7f43b9abab564d297436e76d6cd5eb2f188f.json'
receipt = p.k.parse(p.k.read(test))
assert receipt['pass'] and receipt['tests'] == 4
assert all(p.k.sha(p.k.read(HERE / name)) == pin for name, pin in receipt['sources'].items())
assert p.k.read(HERE / 'finish_publication.py') == p.k.read(PRIOR / 'finish_publication.py')
preflight = HERE / 'preflight-9e17599d935904c5e114adbdb8fb306fb40da39668c66fbd4e325502189d4352.json'
p.check_native(p.k.parse(p.k.read(preflight)), datetime.now(timezone.utc))
patch = ''.join(difflib.unified_diff((PRIOR / 'publish_knowledge.py').read_text().splitlines(True),
                                   (HERE / 'publish_knowledge.py').read_text().splitlines(True),
                                   fromfile='prior/publish_knowledge.py', tofile='current/publish_knowledge.py'))
p.k.immutable(HERE / 'adapter.diff', patch.encode())
manifest = {
    'at': datetime.now(timezone.utc).isoformat(), 'mission': p.M.name,
    'status': 'LOCAL_ADAPTER_READY_MAIN_FROZEN_FACTS_AND_CLOUD_READBACK_REQUIRED',
    'prior_closure': p.PRIOR, 'target_closure': p.TARGET,
    'preflight': identity(preflight), 'tests': identity(test),
    'prior_sources': [identity(PRIOR / name) for name in ('publish_knowledge.py', 'finish_publication.py')],
    'unchanged_local_finalizer': identity(p.M / p.FINALIZER),
    'writer_sha256': p.WRITER_SHA, 'current_observer_sha256': p.OBSERVER_SHA,
    'owner_source': identity(p.B / 'OWNER_CONTINUATION.txt'),
    'intake_receipt': identity(p.B / 'intake-receipt.json'),
    'rollback': 'No deployment by this adapter preparation. Existing finalizer retains index preimage, lock/CAS and immutable receipts; prior closure untouched.',
    'files': [identity(f) for f in sorted(HERE.rglob('*')) if f.is_file()],
    'Hub_writes': 0, 'Google_calls': 0, 'model_calls': 0, 'new_scheduler': False,
    'publication_performed': False, 'new_acceptance_created': False,
    'old_acceptances_preserved': True,
    'finish_publication_unchanged': True}
path = p.save('DELIVERY.json', manifest)
print(json.dumps({'delivery': identity(path), 'publish': identity(HERE / 'publish_knowledge.py'),
                  'finish': identity(HERE / 'finish_publication.py')}))
