"""Small source-bound receipt export; no model, registry or production writes."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import os
import socket
import tarfile

ROOT = Path('/opt/quant-fabric')
HUB = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    out = HUB / 'handoff-receipt-r9-20260929'
    assert not out.exists(), 'reuse_existing_export'
    paths = [HUB / 'handoff-semantic-r9-20260929/semantic-receiving-r2.json',
             HUB / 'semantic_custody_r2.py',
             ROOT / '14_ledgers/durable_worker_autonomy_orchestrator_state.json',
             ROOT / '14_ledgers/research_development_supply_state.json']
    snapshots = []
    for path in paths:
        assert path.resolve() == path and path.stat().st_size < 262144
        before = path.stat()
        raw = path.read_bytes()
        after = path.stat()
        assert (before.st_ino, before.st_mtime_ns, before.st_size) == (after.st_ino, after.st_mtime_ns, after.st_size)
        snapshots.append((path, raw))
    assert sum(len(raw) for _, raw in snapshots) < 1048576
    out.mkdir()
    sources = []
    for path, raw in snapshots:
        dst = out / 'sources' / path.relative_to(ROOT)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(raw)
        sources.append({'path': str(path), 'member': str(dst.relative_to(out)),
                        'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
    fs = os.statvfs('/')
    used = (fs.f_blocks - fs.f_bfree) * fs.f_frsize
    available = fs.f_bavail * fs.f_frsize
    live = ROOT / '10_scripts/research_development_supply.py'
    policy = ROOT / '11_packages/research_supply/economic-loop-c01-governed-successor-07/policy.json'
    record = {'at_utc': datetime.now(timezone.utc).isoformat(), 'host': socket.gethostname(),
              'scope': 'custody readback and current projections, not acceptance',
              'sources': sources,
              'production_supply_sha256': hashlib.sha256(live.read_bytes()).hexdigest(),
              'frozen07_policy_sha256': hashlib.sha256(policy.read_bytes()).hexdigest(),
              'disk': {'used_bytes': used, 'available_bytes': available,
                       'df_denominator_bytes': used + available,
                       'df_percent': used * 100 / (used + available),
                       'gap_to_75_bytes': max(0, used - (used + available) * 3 // 4)},
              'native_source_archive': {'path': str(HUB / 'handoff-semantic-r9-20260929.tar.gz'),
                                       'sha256': '3d988de2129315d784d0fb7e2f446a427ec1c00e042b676bf4b72f334fe0b18f'},
              'engineering_acceptance': False, 'new_resource_registration': False}
    (out / 'snapshot.json').write_text(json.dumps(record, ensure_ascii=False, indent=2))
    archive = out.with_suffix('.tar.gz')
    with tarfile.open(archive, 'x:gz') as stream:
        stream.add(out, arcname=out.name)
    print(json.dumps({'archive': str(archive), 'bytes': archive.stat().st_size,
                      'sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
                      'disk': record['disk']}))


if __name__ == '__main__':
    main()
