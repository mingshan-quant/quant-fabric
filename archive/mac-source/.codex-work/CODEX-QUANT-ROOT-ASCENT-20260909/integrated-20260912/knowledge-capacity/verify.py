"""Readback both destinations and exercise existing reference rejection without mutation."""
import hashlib
import json
from pathlib import Path
import subprocess
from run_remote import HERE, remote
from publish import LOCAL, SOURCE, EXPECTED, STAGE, K, D, VAULT

code = (HERE / 'remote_capacity.py').read_text().split("if __name__ == '__main__':")[0]
code += r'''
import importlib.util
identity()
spec = importlib.util.spec_from_file_location('existing', BASE / 'offline-collaboration-20260911/existing_index_writer.py')
w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
before = digest(w.INDEX)
entries = json.loads(w.INDEX.read_bytes())['entries']
tests = []
for e in entries:
    w.validate_entry(e)
    tests.append({'case': 'current_' + e['role'], 'result': 'PASS'})
for label, change in [('wrong_hash', {'sha256': '0' * 64}), ('unsafe_path', {'path': '../escape.json'}),
                      ('wrong_role', {'role': 'canonical_acceptance'})]:
    invalid = dict(entries[0], **change)
    try:
        w.validate_entry(invalid)
        raise AssertionError('BAD_REFERENCE_ACCEPTED')
    except ValueError as exc:
        tests.append({'case': label, 'result': 'PASS', 'observed_rejection': str(exc)})
assert digest(w.INDEX) == before
manifest = json.loads((OUT / 'manifest.json').read_bytes())
for item in manifest['files']:
    assert digest((OUT / item['path']).resolve()) == item['sha256']
publication = json.loads((BASE / 'knowledge/publication.json').read_bytes())
handoff = (BASE / 'knowledge/latest_handoff.md').read_bytes()
assert len(publication['documents']) == 1 and publication['documents'][0]['sha256'] == hashlib.sha256(handoff).hexdigest()
for role in ('source_record', 'coordination', 'google_upload', 'mac_mirror'):
    e = next(x for x in entries if x['role'] == role)
    assert e['path'] in handoff.decode() and e['sha256'] in handoff.decode()
proof = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'host_identity': identity(),
         'tests': tests, 'index_sha256': before, 'index_unchanged_by_negative_tests': True,
         'publication': publication, 'handoff': handoff.decode(),
         'consumer': json.loads((BASE / 'knowledge/native-publication/consumer-state.json').read_bytes()),
         'capacity': json.loads((OUT / 'capacity-result.json').read_bytes()),
         'purge_manifest': json.loads((OUT / 'purge-manifest.json').read_bytes()),
         'immutable_manifest_verified': True, 'canonical_acceptance': False}
print(json.dumps(proof))
'''
r = remote(code, 'final-hub-readback.json', show=False)
assert r.returncode == 0
hub = json.loads(r.stdout)
state = json.loads((LOCAL / 'knowledge/runtime/pull-state.json').read_bytes())
last = json.loads((LOCAL / 'knowledge/runtime/last-run.json').read_bytes())
note = VAULT / (LOCAL.name + '.md')
raw = note.read_bytes()
sha = lambda b: hashlib.sha256(b).hexdigest()
assert sha(raw) == state['entry_sha256']
assert state['remote_revision'] == hub['publication']['revision']
assert state['remote_sha256'] == hub['publication']['documents'][0]['sha256']
assert raw.count(hub['handoff'].encode()) == 1
sources = json.loads((STAGE / 'mac-source-readback.json').read_bytes())
for row in sources['documents']:
    assert sha(Path(row['target']).read_bytes()) == row['sha256']
for name, expected in EXPECTED.items():
    assert sha((SOURCE / name).read_bytes()) == expected
queue = json.loads((STAGE / 'publication-manifest.json').read_bytes())
assert len(queue['documents']) == len({x['key'] for x in queue['documents']}) == 3
assert all(x['status'] == 'PENDING_NOT_SENT' and x['attempts'] == 0 and x['drive_file_id'] is None for x in queue['documents'])
result = {'status': 'BUILDER_KNOWLEDGE_AND_CAPACITY_PROOF', 'hub_checked_at': hub['at'],
          'hub_index_sha256': hub['index_sha256'], 'hub_publication_revision': state['remote_revision'],
          'hub_handoff_sha256': state['remote_sha256'], 'mac_note': str(note), 'mac_note_sha256': sha(raw),
          'mac_exact_hub_content_readback': True, 'mac_last_run': last,
          'source_component_readbacks': sources['documents'],
          'source_gap_resolved': True, 'google_source_upload': False, 'google_source_readback': False,
          'google_native_consumer': hub['consumer'], 'pending_sources': queue['documents'],
          'native_publisher_original_source_support': False,
          'queue_reachable_through_existing_index': True, 'new_scheduler_or_runtime_code': False,
          'capacity': hub['capacity'], 'tests': hub['tests'], 'canonical_acceptance': False,
          'economic_evidence_delta': 0}
with (HERE / 'verification.json').open('x') as f:
    json.dump(result, f, indent=2, ensure_ascii=False)
print(json.dumps({k: result[k] for k in ('status', 'source_gap_resolved', 'hub_publication_revision', 'hub_handoff_sha256', 'mac_exact_hub_content_readback', 'google_source_upload', 'google_source_readback')}))
