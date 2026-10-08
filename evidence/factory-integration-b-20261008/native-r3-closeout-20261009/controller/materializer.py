"""Materialize only the exact fixed Cloud graph; never import candidate actors."""
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile

BASE = Path(__file__).resolve().parent
REPO = BASE.parent / 'r72-research-continuation-20261002/main-docs'
OUT = BASE / 'factory-integration-20261008-b/cloud-runtime-r3-native'
META = 'fe52f1264d4b8005ea01457b4471393281d621d3'
PAYLOAD = 'bc9a3082d3035cc34027ab89472f67afbeaa0928'
PREFIX = 'evidence/source-namespace-runtime-r3-20261009'
sha = lambda raw: hashlib.sha256(raw).hexdigest()

def read(commit, path):
    assert re.fullmatch('[0-9a-f]{40}', commit)
    assert not path.startswith('/') and '..' not in PurePosixPath(path).parts
    return subprocess.run(['git', 'show', commit + ':' + path], cwd=REPO,
                          check=True, capture_output=True, timeout=10).stdout

manifest_raw = read(META, PREFIX + '/delivery-manifest.json')
assert sha(manifest_raw) == 'deff66b87edb907773428eb971d6ecad75061cd1bfa397a84399066fa89c50be'
manifest = json.loads(manifest_raw)
assert manifest['commit'] == PAYLOAD and manifest['repository_id'] == 1400728485
index_raw = read(PAYLOAD, PREFIX + '/SOURCE_INDEX.json')
definition_raw = read(PAYLOAD, PREFIX + '/INSTALLATION_DEFINITION.json')
index = json.loads(index_raw)
definition = json.loads(definition_raw)
members = {}
rows = []
for row in index['runtime_files']:
    name = row['materialize_relative']
    assert not PurePosixPath(name).is_absolute() and '..' not in PurePosixPath(name).parts
    assert name not in members
    source = row.get('original_source') or {'commit': PAYLOAD, 'path': row['delivery_path']}
    raw = read(source['commit'], source['path'])
    assert sha(raw) == row['sha256'] and len(raw) <= 524288
    assert not re.search(rb'apikey_[a-f0-9]{20}', raw)
    assert b'BEGIN OPENSSH PRIVATE KEY' not in raw
    if name.endswith('.py'):
        compile(raw, name, 'exec')
    members[name] = raw
    rows.append({'path': name, 'sha256': sha(raw), 'bytes': len(raw), 'source': source})
assert len(members) == 49 and len([n for n in members if n.startswith('source/')]) == 42
assert sum(map(len, members.values())) <= 8 * 1024**2
assert sha(members['namespace_installer.py']) == manifest['namespace_installer_sha256']
OUT.mkdir(parents=True, exist_ok=True)
archive = OUT / 'runtime49.tar.gz'
assert not archive.exists(), 'existing_materialization_reconcile_do_not_repeat'
with archive.open('xb') as stream:
    with tarfile.open(fileobj=stream, mode='w:gz') as tf:
        for name, raw in sorted(members.items()):
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.mtime = len(raw), 0o600, 0
            tf.addfile(info, io.BytesIO(raw))
record = {'schema': 'qf_cloud_runtime_r3_fixed_materialization/1',
          'observed_utc': datetime.now(timezone.utc).isoformat(),
          'metadata': META, 'payload': PAYLOAD, 'manifest_sha256': sha(manifest_raw),
          'source_index_sha256': sha(index_raw), 'definition_sha256': sha(definition_raw),
          'rows': rows, 'pins': {n: sha(b) for n, b in members.items()},
          'archive_sha256': sha(archive.read_bytes()), 'archive_bytes': archive.stat().st_size,
          'runtime_bytes': sum(map(len, members.values())),
          'preconditions': definition['cas_preconditions'],
          'activation': False, 'formal_acceptance': False}
for name, raw in [('MATERIALIZATION.json', (json.dumps(record, indent=2) + '\n').encode()),
                  ('delivery-manifest.json', manifest_raw), ('INSTALLATION_DEFINITION.json', definition_raw)]:
    with (OUT / name).open('xb') as stream:
        stream.write(raw)
print(json.dumps({k: record[k] for k in ('archive_sha256', 'archive_bytes', 'runtime_bytes', 'manifest_sha256')}))
