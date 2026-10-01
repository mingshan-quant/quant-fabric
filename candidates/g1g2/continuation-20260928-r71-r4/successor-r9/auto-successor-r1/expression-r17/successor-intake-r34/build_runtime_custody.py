"""Selected small evidence custody, not a new acceptance or control plane."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tarfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent


def main():
    selected = [HERE / name for name in (
        'STAGE_RETURN_R2_RUNTIME.md', 'STAGE_RETURN_R2_RUNTIME_v1.md',
        'verify_withheld_gates.py', 'verify_withheld_gates_v1.py',
        'receiver-freeze-r2/manifest.json', 'receiver-freeze-r2/deployment.json',
        'receiver-freeze-r2/actual-disposition55.json', 'receiver-freeze-r2/native55-receipt.json',
        'actual-custody-r2/actor-receipt.json', 'actual-custody-r2/registry-event.json',
        'actual-custody-r2/runtime-1219BJ.json',
        'actual-custody-r2/P0.json', 'actual-custody-r2/P1.json', 'actual-custody-r2/P2.json',
        'independent-p2-diagnostic/REPORT.md', 'independent-p2-diagnostic/evidence.json',
        'withheld-gate-facts/20261001T041522Z/receipt.json',
        'withheld-gate-facts/20261001T041522Z/stdout.raw',
        'withheld-gate-facts/20261001T041522Z/stderr.raw',
        'withheld-gate-facts/20261001T041704Z/receipt.json',
        'withheld-gate-facts/20261001T041704Z/stdout.raw',
        'withheld-gate-facts/20261001T041704Z/stderr.raw')]
    selected += [BASE / 'report-human-front-r17/r3-fix' / name for name in (
        '10_scripts/operating_report.py', 'verify_r2.py', 'deploy_display.py',
        'deployment.json', 'independent-results.json', 'tests-local.log')]
    selected.append(BASE / 'report-human-front-r17/independent-front-review/R4_FINAL_REPORT.md')
    output = HERE / 'runtime-custody-20261001'
    output.mkdir(exist_ok=False)
    rows = []
    total = 0
    for path in selected:
        if path.resolve() != path or not path.is_relative_to(BASE) or path.stat().st_size > 262144:
            raise ValueError('selected_small_physical_source')
        value = path.read_bytes()
        total += len(value)
        rows.append(dict(path=str(path.relative_to(BASE)), bytes=len(value),
                         sha256=hashlib.sha256(value).hexdigest()))
    if total > 1048576:
        raise ValueError('one_mib_total_custody_limit')
    index = dict(schema_version='selected_runtime_custody_v1',
        mission='CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926',
        generated_at_utc=datetime.now(timezone.utc).isoformat(),
        business_timezone='Asia/Shanghai', role='AUDIT_ATTACHMENT_NOT_NEW_DELIVERY',
        acceptance=False, new_economic_result=False, final_status='PARTIAL',
        excluded=['live databases', 'private keys', 'tokens', 'protected outcomes',
                  'full raw model stdout: authoritative hash/path retained on Hub'],
        sources=rows, total_uncompressed_source_bytes=total)
    encoded = (json.dumps(index, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()
    with (output / 'custody-index.json').open('xb') as stream:
        stream.write(encoded)
    archive = output / 'selected-evidence.tar.gz'
    with tarfile.open(archive, 'w:gz') as tar:
        for row, path in zip(rows, selected):
            if hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
                raise ValueError('source_changed')
            tar.add(path, arcname=row['path'], recursive=False)
        tar.add(output / 'custody-index.json', arcname='custody-index.json', recursive=False)
    with tarfile.open(archive, 'r:gz') as tar:
        for row in rows:
            material = tar.extractfile(row['path']).read()
            if len(material) != row['bytes'] or hashlib.sha256(material).hexdigest() != row['sha256']:
                raise ValueError('archive_readback_mismatch')
    receipt = dict(source_members=len(rows), source_bytes=total,
        index_sha256=hashlib.sha256(encoded).hexdigest(),
        archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
        archive_bytes=archive.stat().st_size, archive_readback_verified=True,
        authority='custody_only_not_acceptance',
        stage_drive_id='12PZ-Tl8YTMMjiBXS5WFeNAr0oQH-PlFo',
        stage_sha256=hashlib.sha256((HERE / 'STAGE_RETURN_R2_RUNTIME.md').read_bytes()).hexdigest())
    with (output / 'local-receipt.json').open('x') as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
