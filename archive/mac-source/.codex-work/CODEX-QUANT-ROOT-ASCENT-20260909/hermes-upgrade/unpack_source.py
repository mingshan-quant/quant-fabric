"""Bounded exact-source extraction; never preserves archive links or device entries."""
import argparse
import hashlib
from pathlib import Path
import tarfile

COMMIT = '2237be355906fbe6065ce1815711eee52b2d646e'
SHA256 = 'c1f2401c8096e9372c46fa4ef8bdada18ed3cc84c0f5274562b86b7646ed3a87'
p = argparse.ArgumentParser()
p.add_argument('archive', type=Path)
p.add_argument('destination', type=Path)
a = p.parse_args()
if a.destination.exists() or a.destination.is_symlink():
    raise SystemExit('Destination must not exist')
with a.archive.open('rb') as f:
    if hashlib.file_digest(f, 'sha256').hexdigest() != SHA256:
        raise SystemExit('Archive hash mismatch')
with tarfile.open(a.archive) as tar:
    members = tar.getmembers()
    prefix = 'hermes-agent-' + COMMIT + '/'
    if sum(m.size for m in members) > 750 * 1024 * 1024:
        raise SystemExit('Size cap exceeded')
    for m in members:
        if m.name != prefix[:-1] and not m.name.startswith(prefix):
            raise SystemExit('Unexpected archive prefix')
        if m.isfile():
            rel = Path(m.name[len(prefix):])
            if rel.is_absolute() or '..' in rel.parts:
                raise SystemExit('Unsafe archive path')
    a.destination.mkdir(mode=0o755)
    for m in members:
        if not m.isfile():
            continue
        target = a.destination / m.name[len(prefix):]
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as f:
            f.write(tar.extractfile(m).read())
        target.chmod(m.mode & 0o777)
print('EXACT_SOURCE_EXTRACTED; NO_VENV_OR_SERVICE_CHANGE')
