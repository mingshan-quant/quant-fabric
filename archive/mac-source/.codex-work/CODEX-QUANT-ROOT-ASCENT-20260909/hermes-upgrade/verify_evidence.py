"""Recheck saved evidence and helper syntax without reaching production."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys

BASE = Path(__file__).resolve().parent
def read(name):
    return json.loads((BASE / name).read_text())

before, after = read('hub-before.json'), read('hub-after.json')
for key in ('identity', 'repo_realpath', 'head', 'status', 'packages', 'entrypoint_shebang'):
    assert before[key] == after[key], key
for path, metadata in before['paths'].items():
    assert metadata['sha256'] == after['paths'][path]['sha256'], path
def service(data):
    return dict(line.split('=', 1) for line in data['service']['stdout'].splitlines())
for key in ('MainPID', 'NRestarts', 'ExecMainStartTimestamp', 'ActiveState', 'SubState', 'KillMode'):
    assert service(before)[key] == service(after)[key], key
official = read('official-provenance.json')
assert official['commit'] == '2237be355906fbe6065ce1815711eee52b2d646e'
assert official['release']['tag_name'] == 'v2026.9.7'
assert not official['release']['draft'] and not official['release']['prerelease']
with (BASE / 'candidate.tar.gz').open('rb') as f:
    assert hashlib.file_digest(f, 'sha256').hexdigest() == official['archive_sha256']
for row in read('candidate-files.json'):
    p = BASE / 'candidate' / row['path']
    data = p.read_bytes()
    assert len(data) == row['bytes'] and hashlib.sha256(data).hexdigest() == row['sha256']
old_tree = BASE.parents[1] / 'CODEX_FABRIC_EVIDENCE_ASCENT_20260909/hermes-preflight/candidate-tree.json'
tree = json.loads(old_tree.read_text())
assert tree['sha'] == official['commit'] and tree['truncated'] is False
exact, normalized = 0, []
for row in tree['tree']:
    if row['type'] != 'blob':
        continue
    data = (BASE / 'candidate' / row['path']).read_bytes()
    def blob(v):
        return hashlib.sha1(b'blob ' + str(len(v)).encode() + b'\0' + v).hexdigest()
    if blob(data) == row['sha']:
        exact += 1
    else:
        assert row['path'].endswith('.ps1') and blob(data.replace(b'\r\n', b'\n')) == row['sha']
        normalized.append(row['path'])
runtime = read('runtime-smoke.json')
assert len(runtime['checks']) == 13 and all(c['passed'] for c in runtime['checks'])
assert (BASE / 'build.exit').read_text().strip() == '0'
rows = [json.loads(line) for line in (BASE / 'migration-smoke.log').read_text().splitlines() if line.startswith('{')]
assert [(r['mode'], r['schema_version']) for r in rows] == [('create', 26), ('migrate', 30), ('restored', 26)]
assert all(r['fixture_session_preserved'] for r in rows)
for p in BASE.glob('*.py'):
    ast.parse(p.read_text(), filename=str(p))
for p in BASE.glob('*.sh'):
    subprocess.run(['bash', '-n', str(p)], check=True)
p = subprocess.run([sys.executable, '-B', str(BASE / 'test_state_preimage.py')], capture_output=True, text=True)
(BASE / 'preimage-unit-tests.log').write_text(p.stdout + p.stderr)
assert p.returncode == 0
result = {'result': 'EVIDENCE_AND_HELPER_CHECKS_PASS_NOT_ACCEPTANCE',
          'official_source_files': exact + len(normalized), 'exact_git_blobs': exact,
          'upstream_gitattributes_crlf_normalization': normalized,
          'runtime_contract_checks': len(runtime['checks']), 'preimage_unit_tests': 4,
          'synthetic_schema_roundtrip': [26, 30, 26],
          'production_pid_unchanged': service(after)['MainPID'],
          'production_observed_at': after['observed_at']}
(BASE / 'evidence-verification.json').write_text(json.dumps(result, indent=2) + '\n')
artifacts = []
for path in sorted(BASE.iterdir()):
    if path.is_file() and path.name != 'ARTIFACT_SHA256.json':
        with path.open('rb') as f:
            value = hashlib.file_digest(f, 'sha256').hexdigest()
        artifacts.append({'path': path.name, 'bytes': path.stat().st_size, 'sha256': value})
(BASE / 'ARTIFACT_SHA256.json').write_text(json.dumps(artifacts, indent=2) + '\n')
print(json.dumps(result, indent=2))
