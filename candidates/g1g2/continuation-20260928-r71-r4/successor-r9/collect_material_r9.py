"""Collect bounded R9 raw custody without changing production or governance."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import socket
import tarfile

ROOT = Path('/opt/quant-fabric')
HUB = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    out = HUB / 'handoff-material-r9-20260929'
    assert not out.exists(), 'reuse_existing_export'
    files = {}

    def take(p):
        assert p.is_relative_to(HUB) and p.resolve() == p
        assert p.is_file() and p.stat().st_size <= 1024 * 1024
        assert p.suffix not in {'.db', '.sqlite3', '.env', '.key'}
        before = p.stat()
        raw = p.read_bytes()
        after = p.stat()
        assert (before.st_ino, before.st_size, before.st_mtime_ns) == (after.st_ino, after.st_size, after.st_mtime_ns)
        assert b'PRIVATE KEY-----' not in raw
        files[p] = raw
        assert sum(map(len, files.values())) <= 4 * 1024 * 1024
        return raw

    gov = HUB / 'material-contract-r9/governance-correction'
    for p in gov.iterdir():
        if p.is_file():
            take(p)
    wrapper = json.loads(files[gov / 'wrapper.stdout'])
    receipt = Path(wrapper['receipt'])
    assert receipt.is_relative_to(gov / 'capture')
    for p in receipt.parent.iterdir():
        if p.is_file():
            take(p)
    for p in (HUB / 'material-contract-r9/candidate-r1').iterdir():
        if p.is_file() and p.suffix in {'.py', '.stdout', '.stderr', '.json'}:
            take(p)
    out.mkdir()
    rows = []
    for p, raw in files.items():
        dst = out / 'sources' / p.relative_to(ROOT)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(raw)
        rows.append({'path': str(p), 'member': str(dst.relative_to(out)),
                     'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)})
    fs = os.statvfs('/')
    used = (fs.f_blocks - fs.f_bfree) * fs.f_frsize
    available = fs.f_bavail * fs.f_frsize
    summary = {'utc': datetime.now(timezone.utc).isoformat(), 'sources': rows,
               'native_execution': wrapper['execution'],
               'meaning': 'raw custody, not acceptance or allocation',
               'disk': {'used_bytes': used, 'available_bytes': available,
                        'df_percent': 100 * used / (used + available),
                        'gap_to_75_bytes': max(0, used - (used + available) * 3 // 4)}}
    (out / 'snapshot.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    archive = out.with_suffix('.tar.gz')
    with tarfile.open(archive, 'x:gz') as stream:
        stream.add(out, arcname=out.name)
    print(json.dumps({'archive': str(archive), 'sources': len(rows),
                      'sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
                      'bytes': archive.stat().st_size, 'disk': summary['disk']}))


if __name__ == '__main__':
    main()
