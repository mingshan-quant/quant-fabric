"""Bounded existing-source custody export. No mutation of production or budgets."""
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
    out = HUB / 'handoff-r9-settlement-20260929'
    assert not out.exists(), 'existing_export_must_be_reused'
    files, missing = {}, []

    def take(path):
        p = Path(path)
        if not p.is_absolute():
            p = ROOT / p
        assert p.is_relative_to(ROOT) and p.resolve() == p
        if not p.exists():
            missing.append(str(p)); return None
        assert p.is_file() and p.stat().st_size <= 524288
        assert p.suffix not in {'.db', '.sqlite3', '.env', '.key'}
        before = p.stat()
        raw = p.read_bytes()
        after = p.stat()
        assert (before.st_ino, before.st_size, before.st_mtime_ns) == (after.st_ino, after.st_size, after.st_mtime_ns)
        assert b'PRIVATE KEY-----' not in raw
        files[p] = raw
        assert sum(map(len, files.values())) <= 4 * 1024 * 1024
        return raw

    gov = HUB / 'successor07-settlement-governance'
    for name in ('decision.json', 'receiving.json', 'request.txt', 'delegation.json',
                 'invocation.json', 'submission.json', 'source-snapshot.json',
                 'wrapper.stdout', 'wrapper.stderr'):
        take(gov / name)
    wrapper = json.loads(files[gov / 'wrapper.stdout'])
    receipt = Path(wrapper['receipt'])
    assert receipt.is_relative_to(gov / 'capture')
    take(receipt)
    for p in receipt.parent.iterdir():
        if p.is_file() and p.stat().st_size <= 524288 and p.suffix in ('.json', '.txt', '.log', '.jsonl'):
            take(p)
    for name in ('cache-closure-evidence-r4.json', 'native-intake-20260928.json',
                 'candidate-inputs.json', 'MANIFEST.json'):
        take(HUB / 'capacity-r4' / name)
    package = ROOT / '11_packages/research_supply/economic-loop-c01-governed-successor-07'
    for name in ('policy.json', 'publication.json', 'registration-intent.json'):
        take(package / name)
    for seq in ('001', '002'):
        for name in ('request.json', 'decision.json'):
            raw = take(package / 'requests' / seq / name)
            if name == 'decision.json':
                ref = json.loads(raw)['source_reference']
                evidence = take(ref['path'])
                assert hashlib.sha256(evidence).hexdigest() == ref['sha256']
    for name in ('research_development_supply_state.json', 'durable_worker_autonomy_orchestrator_state.json'):
        take(ROOT / '14_ledgers' / name)
    out.mkdir()
    rows = []
    for p, raw in files.items():
        target = out / 'sources' / p.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        rows.append(dict(path=str(p), member=str(target.relative_to(out)),
                         sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw)))
    fs = os.statvfs('/')
    used = (fs.f_blocks - fs.f_bfree) * fs.f_frsize
    available = fs.f_bavail * fs.f_frsize
    result = dict(utc=datetime.now(timezone.utc).isoformat(), sources=rows, missing=missing,
                  meaning='Original-source custody, not independent acceptance',
                  native_execution=wrapper['execution'], economic_runs=0,
                  disk=dict(used_bytes=used, available_bytes=available,
                            df_percent=100 * used / (used + available),
                            gap_to_75_bytes=max(0, used - (used + available) * 3 // 4)))
    (out / 'snapshot.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    archive = out.with_suffix('.tar.gz')
    with tarfile.open(archive, 'x:gz') as stream:
        stream.add(out, arcname=out.name)
    print(json.dumps(dict(archive=str(archive), sources=len(rows), missing=missing,
                         sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
                         bytes=archive.stat().st_size, disk=result['disk'])))


if __name__ == '__main__':
    main()
