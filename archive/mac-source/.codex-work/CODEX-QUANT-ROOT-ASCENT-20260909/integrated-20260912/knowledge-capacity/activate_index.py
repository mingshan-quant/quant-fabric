"""Use the existing locked index writer, preserving all unrelated roles."""
from pathlib import Path
from run_remote import HERE, remote
import sys

code = (HERE / 'remote_capacity.py').read_text().split("if __name__ == '__main__':")[0]
code += r'''
import fcntl, importlib.util
identity()
spec = importlib.util.spec_from_file_location('existing', BASE / 'offline-collaboration-20260911/existing_index_writer.py')
w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
manifest = json.loads((OUT / 'manifest.json').read_bytes())
for entry in manifest['files']:
    p = (OUT / entry['path']).resolve()
    assert p.is_relative_to(BASE) and digest(p) == entry['sha256'] and p.stat().st_size == entry['bytes']
targets = {'source_record': 'knowledge-closure-20260912-received/receipt.json',
           'coordination': OUT.name + '/coordination.json',
           'google_upload': OUT.name + '/cloud-reference.json',
           'mac_mirror': OUT.name + '/mac-source-readback.json'}
with w.LOCK.open('a+') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    before = w.INDEX.read_bytes()
    current = json.loads(before)
    assert current['mission'] == BASE.name and current['schema'] == 'mission-knowledge-index/v1'
    roles = {e['role']: e for e in current['entries']}
    assert roles['source_record']['path'] in ('knowledge-closure-20260912/receipt.json', targets['source_record']), 'SOURCE_ADVANCED_BY_OTHER_WRITER'
    if all(roles[k]['path'] == v and roles[k]['sha256'] == digest(BASE / v) for k, v in targets.items()):
        print(json.dumps({'status': 'DEDUP_NOOP', 'index_sha256': digest(w.INDEX)}))
    else:
        preimage = OUT / 'index-preimage.json'
        with preimage.open('xb') as f:
            f.write(before); f.flush(); os.fsync(f.fileno())
        for e in current['entries']:
            if e['role'] in targets:
                rel = targets[e['role']]
                e.update(path=rel, sha256=digest(BASE / rel), recorded_at=datetime.datetime.now(datetime.timezone.utc).isoformat())
            w.validate_entry(e)
        # Functional restore of the exact index bytes in a scoped fixture, no production rewind.
        fixture = OUT / 'index-restore-fixture.json'
        w.atomic_json(fixture, current)
        w.atomic_json(fixture, json.loads(before))
        assert fixture.read_bytes() == before, 'ISOLATED_INDEX_RESTORE_MISMATCH'
        fixture.unlink()
        w.atomic_json(w.INDEX, current)
        assert json.loads(w.INDEX.read_bytes()) == current
        proof = {'status': 'INDEX_UPDATED', 'before_sha256': hashlib.sha256(before).hexdigest(),
                 'after_sha256': digest(w.INDEX), 'source_receipt_verified': True,
                 'roles_updated': sorted(targets), 'unrelated_native_approval_preserved':
                 next(e for e in current['entries'] if e['role'] == 'native_approval') == roles['native_approval'],
                 'isolated_index_restore_exact_bytes': True, 'canonical_write': False,
                 'rollback': 'Under existing lock, restore index-preimage.json only if current index SHA equals this after_sha256; otherwise merge/revalidate only this sidecar roles. Never rewind unrelated newer records.'}
        save('index-update-receipt.json', proof)
        print(json.dumps(proof))
'''
result = remote(code, sys.argv[1] if len(sys.argv) > 1 else 'index-activation.json')
raise SystemExit(result.returncode)
