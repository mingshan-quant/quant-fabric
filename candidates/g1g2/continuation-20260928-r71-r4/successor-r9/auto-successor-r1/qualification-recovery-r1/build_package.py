"""Create a bounded offline-tested transfer artifact, never a deployment."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
FILES = ['resume.py', 'request-prefix.txt', 'preflight.py', 'test_resume.py', 'test_preflight.py',
         'HANDOFF.md', 'REVIEW.md', 'REVIEW.json', 'REVIEW-R2.md', 'REVIEW-R2.json', 'build_package.py']


def encoded(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=True) + '\n').encode()


def main():
    data = {name: (HERE / name).read_bytes() for name in FILES}
    data['settlement_relay.py'] = (HERE.parent / 'NEW/repair-r1/settlement_relay.py').read_bytes()
    result = subprocess.run([sys.executable, '-B', '-m', 'unittest', '-v', 'test_resume', 'test_preflight'],
                            cwd=HERE, capture_output=True, timeout=90)
    data['test-stdout.txt'], data['test-stderr.txt'] = result.stdout, result.stderr
    data['test-result.json'] = encoded({'returncode': result.returncode,
        'kind': 'OFFLINE_SYNTHETIC_NOT_PRODUCTION_OR_ACCEPTANCE', 'interpreter': sys.executable,
        'python': sys.version, 'command': ['python', '-B', '-m', 'unittest', '-v', 'test_resume', 'test_preflight']})
    if result.returncode:
        raise RuntimeError(result.stderr.decode())
    manifest = encoded({'schema': 'qualification_remainder_transfer_v1', 'authority': 'none',
        'files': {name: {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)} for name, raw in data.items()}})
    identity = hashlib.sha256(manifest).hexdigest()
    data['package-manifest.json'] = manifest
    target = HERE / ('qualification-remainder-' + identity[:16] + '.tgz')
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode='w:gz') as archive:
        for name, raw in sorted(data.items()):
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.mtime = len(raw), 0o644, 0
            archive.addfile(info, io.BytesIO(raw))
    raw = output.getvalue()
    with target.open('xb') as stream:
        stream.write(raw)
    print(json.dumps({'path': str(target), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
                      'manifest_sha256': identity, 'files': len(data)}))


if __name__ == '__main__':
    main()
