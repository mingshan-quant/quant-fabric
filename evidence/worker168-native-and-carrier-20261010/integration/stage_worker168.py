"""Stage the independently bound Worker168 diagnostic; never publish on import."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shlex
import subprocess


def validate_manifest_bindings(review, manifest):
    identity = hashlib.sha256(json.dumps(
        manifest, sort_keys=True, ensure_ascii=False, separators=(',', ':')
    ).encode()).hexdigest()
    expected = {'source_hash': manifest['source_hash'],
                'manifest_identity_hash': identity}
    for field, value in expected.items():
        if not isinstance(value, str) or len(value) != 64 or review.get(field) != value:
            raise ValueError('review_manifest_binding:' + field)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review', type=Path, required=True)
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    candidate = base / 'worker168-readonly-diagnostic'
    sources = {
        'publish_worker168.py': candidate / 'publisher/publish_worker168.py',
        'binding-delta-MANIFEST.json': candidate / 'publisher/binding-delta-MANIFEST.json',
        'local-worker-client_windows_v1.1.23.168.zip': candidate / 'built/prepared/local-worker-client_windows_v1.1.23.168.zip',
        'local-worker-client_windows_v1.1.23.168_manifest.json': candidate / 'built/prepared/local-worker-client_windows_v1.1.23.168_manifest.json',
        'review/source-results.json': candidate / 'publisher/review/source-results.json',
        'review/results.json': args.review,
    }
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    review = json.loads(args.review.read_bytes())
    assert review['verdict'] == 'QUALIFIED_FIXED_WORKER168_D_READONLY_DIAGNOSTIC'
    assert review['scope'] == 'native_D_root_readonly_diagnostic_only'
    for field, name in (
        ('publisher_sha256', 'publish_worker168.py'),
        ('source_review_sha256', 'review/source-results.json'),
        ('binding_delta_manifest_sha256', 'binding-delta-MANIFEST.json'),
        ('package_sha256', 'local-worker-client_windows_v1.1.23.168.zip'),
        ('manifest_sha256', 'local-worker-client_windows_v1.1.23.168_manifest.json'),
    ):
        assert review[field] == digest(sources[name]), field
    validate_manifest_bindings(review, json.loads(
        sources['local-worker-client_windows_v1.1.23.168_manifest.json'].read_bytes()))
    assert review['blocking_findings'] == []
    for field in ('source_scope_qualified', 'package_binding_qualified', 'publisher_scope_qualified', 'readonly_diagnostic_only'):
        assert review[field] is True, field
    for field in ('formal_research_activation_authorized', 'model_execution_authorized', 'freqtrade_switch_authorized', 'Hermes_signature', 'Registry_signature', 'resource_grant'):
        assert review[field] is False, field
    rows = []
    for name, path in sources.items():
        assert path.is_file() and not path.is_symlink()
        raw = path.read_bytes()
        assert 0 < len(raw) < 2000000
        rows.append({'path': name, 'sha256': hashlib.sha256(raw).hexdigest(),
                     'data': base64.b64encode(raw).decode('ascii')})
    target = '/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009/worker168-publication'
    remote = r'''
import base64,hashlib,json,os,pathlib,sys
os.umask(0o077)
root=pathlib.Path(sys.argv[1]);root.mkdir(exist_ok=True,mode=0o700)
assert root.resolve()==root and root.stat().st_mode&0o077==0
out=[]
for row in json.load(sys.stdin):
 rel=pathlib.PurePosixPath(row['path']);assert not rel.is_absolute() and '..' not in rel.parts
 p=root/rel;p.parent.mkdir(exist_ok=True,mode=0o700)
 assert p.parent.resolve()==p.parent
 raw=base64.b64decode(row['data'],validate=True)
 assert hashlib.sha256(raw).hexdigest()==row['sha256']
 if p.exists():
  assert not p.is_symlink() and p.read_bytes()==raw
 else:
  with os.fdopen(os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600),'wb') as stream:
   stream.write(raw);stream.flush();os.fsync(stream.fileno())
 out.append({'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
print(json.dumps({'files':out,'canonical_changed':False,'publication_run':False}))
'''
    command = '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -c ' + shlex.quote(remote) + ' ' + shlex.quote(target)
    result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-p', '443', 'cloud-hub-01', command],
                            input=json.dumps(rows).encode(), capture_output=True, timeout=60)
    if result.returncode:
        raise RuntimeError('staging_transport_failed:' + str(result.returncode))
    value = json.loads(result.stdout)
    assert len(value['files']) == len(rows)
    for row, received in zip(rows, value['files']):
        assert received['sha256'] == row['sha256'] and received['path'] == target + '/' + row['path']
    value['review_sha256'] = digest(args.review)
    receipt = base / 'worker168-publication-staging.json'
    encoded = (json.dumps(value, indent=2) + '\n').encode()
    if receipt.exists():
        assert receipt.read_bytes() == encoded
    else:
        with receipt.open('xb') as stream:
            stream.write(encoded)
    print(json.dumps(value))


if __name__ == '__main__':
    main()
