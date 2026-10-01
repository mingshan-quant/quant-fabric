"""Bounded, append-only custody of the exact R9 integration and native run."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import socket
import subprocess
import tarfile

ROOT = Path('/opt/quant-fabric')
HUB = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    out = HUB / 'handoff-integration-r9-20260929'
    assert not out.exists(), 'reuse_existing_export'
    unit = subprocess.run(['systemctl', 'show', 'qf-finite-decision-r9-20260929.service',
                           '-p', 'ActiveState', '-p', 'ExecMainStatus',
                           '-p', 'ExecMainStartTimestamp', '-p', 'ExecMainExitTimestamp'],
                          capture_output=True, text=True, check=True).stdout
    assert 'ActiveState=active' not in unit and 'ActiveState=activating' not in unit
    files = {}

    def take(path):
        assert path.is_relative_to(HUB) and path.resolve() == path
        assert path.is_file() and path.stat().st_size <= 1024 * 1024
        assert path.suffix not in {'.db', '.sqlite3', '.env', '.key'}
        before = path.stat()
        raw = path.read_bytes()
        after = path.stat()
        assert (before.st_ino, before.st_size, before.st_mtime_ns) == (after.st_ino, after.st_size, after.st_mtime_ns)
        assert b'PRIVATE KEY-----' not in raw
        files[path] = raw
        assert sum(map(len, files.values())) <= 4 * 1024 * 1024

    gov = HUB / 'material-contract-r9/finite-decision-continuation'
    for path in gov.iterdir():
        if path.is_file():
            take(path)
    wrapper = json.loads(files[gov / 'wrapper.stdout'])
    receipt = Path(wrapper['receipt'])
    assert receipt.is_relative_to(gov / 'capture')
    for path in receipt.parent.iterdir():
        if path.is_file():
            take(path)
    probe = HUB / 'material-contract-r9/integration-r1'
    for name in ('probe.stdout', 'probe.stderr', 'probe.receipt.json', 'probe_hub_integration.py',
                 'source-manifest.json', '10_scripts/research_development_supply.py',
                 '10_scripts/research_material_contract.py'):
        take(probe / name)
    take(HUB / 'material-contract-r9/finite-intake-r1/owner-mission.txt')
    out.mkdir()
    rows = []
    for path, raw in files.items():
        dst = out / 'sources' / path.relative_to(ROOT)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(raw)
        rows.append({'path': str(path), 'member': str(dst.relative_to(out)),
                     'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)})
    fs = os.statvfs('/')
    used = (fs.f_blocks - fs.f_bfree) * fs.f_frsize
    available = fs.f_bavail * fs.f_frsize
    snapshot = {'utc': datetime.now(timezone.utc).isoformat(), 'sources': rows,
                'native_execution': wrapper['execution'], 'systemd': unit,
                'meaning': 'raw custody, not acceptance or resource registration',
                'disk': {'used_bytes': used, 'available_bytes': available,
                         'df_percent': used * 100 / (used + available),
                         'gap_to_75_bytes': max(0, used - (used + available) * 3 // 4)}}
    (out / 'snapshot.json').write_text(json.dumps(snapshot, ensure_ascii=False, indent=2))
    archive = out.with_suffix('.tar.gz')
    with tarfile.open(archive, 'x:gz') as stream:
        stream.add(out, arcname=out.name)
    print(json.dumps({'archive': str(archive), 'sources': len(rows),
                      'sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
                      'bytes': archive.stat().st_size, 'disk': snapshot['disk']}))


if __name__ == '__main__':
    main()
