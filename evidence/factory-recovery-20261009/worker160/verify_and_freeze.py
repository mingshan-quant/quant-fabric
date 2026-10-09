"""Read back and index fixed160 locally; no publication or qualification."""
import ast
import hashlib
import json
from pathlib import Path
import zipfile

B = Path(__file__).resolve().parent
BASE = B.parent / 'worker159-candidate'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
b = json.loads((B / 'build.json').read_bytes())
for name, key in [('local-worker-client_windows_v1.1.23.160.zip', 'package_sha256'),
                  ('local-worker-client_windows_v1.1.23.160_manifest.json', 'manifest_sha256'),
                  ('publish_worker160.py', 'publisher_sha256')]:
    assert sha((B / name).read_bytes()) == b[key]
m = json.loads((B / 'local-worker-client_windows_v1.1.23.160_manifest.json').read_bytes())
with zipfile.ZipFile(B / 'local-worker-client_windows_v1.1.23.160.zip') as z, \
     zipfile.ZipFile(BASE / 'local-worker-client_windows_v1.1.23.159.zip') as old:
    assert len(z.namelist()) == len(set(z.namelist())) == len(m['files']) == 72
    assert set(z.namelist()) == set(old.namelist()) == {e['path'] for e in m['files']}
    changed = []
    for e in m['files']:
        raw = z.read(e['path'])
        assert len(raw) == e['size_bytes'] and sha(raw) == e['sha256']
        if raw != old.read(e['path']):
            changed.append(e['path'])
    assert sorted(changed) == b['changed'] and len(changed) == 3
    expected = old.read('qf_windows_private_maintenance.py').replace(
        b'preflight-20261009-v6', b'preflight-20261009-v7').replace(
        b'private-preflight-006', b'private-preflight-007')
    assert z.read('qf_windows_private_maintenance.py') == expected
    expected_client = old.read('local_worker_client.py').replace(
        b'VERSION = "1.1.23.159"', b'VERSION = "1.1.23.160"').replace(
        b'preflight-20261009-v6', b'preflight-20261009-v7')
    assert z.read('local_worker_client.py') == expected_client
    assert z.read('qf_system_executable_custody.py') == (B / 'cloud/runtime/worker/qf_system_executable_custody.py').read_bytes()
    assert z.read('qf_factory_maintenance_snapshot.py') == old.read('qf_factory_maintenance_snapshot.py')
    for path in (B / 'runtime/worker').glob('*.py'):
        assert path.read_bytes() == z.read(path.name)
assert m['package_hash'] == m['zip_sha256'] == b['package_sha256']
assert m['source_hash'] == b['source_hash']
assert sha((B / b['payload']['filename']).read_bytes()) == b['payload']['sha256']
assert not (B / 'review/results.json').exists() and not (B / 'publication.json').exists()
assert not list(B.glob('ingest-*.json'))
assert [p.name for p in B.glob('*preflight-*.json')] == [b['payload']['filename']]

# Preserve all publisher control flow, replacing only exact identity constants.
old_source = (BASE / 'publish_worker159.py').read_text()
new_source = (B / 'publish_worker160.py').read_text()
def normalize(text):
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            s = node.value
            if len(s) == 64 and all(c in '0123456789abcdef' for c in s):
                node.value = 'HASH'
                continue
            for v in ('158', '159', '160'):
                s = s.replace(v, 'VERSION')
            if s.startswith('fixed_zero_model_readonly_private'):
                s = 'FIXED_DIAGNOSTIC_SCOPE'
            node.value = s
    return ast.dump(tree)
assert normalize(old_source) == normalize(new_source), 'unexpected_publisher_logic_delta'
for old_name, new_name in [('run_maintenance006.py', 'run_maintenance007.py'),
                           ('collect_maintenance006_r2.py', 'collect_maintenance007_r2.py')]:
    expected = (BASE / old_name).read_text().replace('159', '160').replace('006', '007').replace('20261009-v6', '20261009-v7')
    assert ast.dump(ast.parse(expected)) == ast.dump(ast.parse((B / new_name).read_text()))
old_common = (BASE / 'maintenance006_common.py').read_text()
old_b = json.loads((BASE / 'build.json').read_bytes())
# Simultaneous replacement prevents accidentally rewriting hexadecimal digests.
import re
changes = {'159': '160', '006': '007', '20261009-v6': '20261009-v7',
           old_b['payload']['sha256']: b['payload']['sha256']}
old_builder = next(n.value.value for n in ast.parse(old_common).body
                   if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
                   and n.targets[0].id == 'BUILDER')
changes[old_builder] = b['builder_thread_id']
for k in ('package_sha256', 'manifest_sha256', 'source_hash', 'publisher_sha256'):
    changes[old_b[k]] = b[k]
pattern = re.compile('|'.join(re.escape(k) for k in sorted(changes, key=len, reverse=True)))
expected_common = pattern.sub(lambda match: changes[match[0]], old_common)
assert ast.dump(ast.parse(expected_common)) == ast.dump(ast.parse((B / 'maintenance007_common.py').read_text()))
for name in ('tests-evidence/test-summary.json', 'invocation-tests/summary.json', 'collector-r2-tests/summary.json'):
    report = json.loads((B / name).read_bytes())
    assert report.get('passed', report.get('all_assertions_pass')) is True
files = [{'path': str(p.relative_to(B)), 'bytes': p.stat().st_size, 'sha256': sha(p.read_bytes())}
         for p in sorted(B.rglob('*')) if p.is_file() and p.name not in ('DELIVERY_INDEX.json', 'READBACK.json') and '__pycache__' not in p.parts]
result = {'schema': 'worker160_local_candidate_closure_v1',
          'phase': 'BUILT_TESTED_LOCALLY_STAGED_PENDING_AMPERE_REVIEW_NOT_PUBLISHED',
          'package': b, 'publisher_logic_unchanged_after_identity_normalization': True,
          'caller_and_collector_identity_only_delta_from159': True,
          'file_count': len(files), 'files': files, 'real_dispatches': 0,
          'independent_signature': False, 'native_qualification': False,
          'hub_staging_performed_by_this_builder': False,
          'next_receivers': ['Ampere independent review', 'Main sole publisher after applicable qualification']}
index = B / 'DELIVERY_INDEX.json'
index.write_text(json.dumps(result, indent=2) + '\n')
loaded = json.loads(index.read_bytes())
for f in loaded['files']:
    raw = (B / f['path']).read_bytes()
    assert len(raw) == f['bytes'] and sha(raw) == f['sha256']
readback = {'index_sha256': sha(index.read_bytes()), 'files_read_back': len(files),
            'all_content_matched': True, 'package_sha256': b['package_sha256'],
            'manifest_sha256': b['manifest_sha256'], 'builder_test_only': True}
(B / 'READBACK.json').write_text(json.dumps(readback, indent=2) + '\n')
print(json.dumps(readback))
