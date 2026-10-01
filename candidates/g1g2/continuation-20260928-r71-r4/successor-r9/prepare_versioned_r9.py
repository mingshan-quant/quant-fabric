"""Bounded, append-only code custody preparation, not deployment or allocation."""
import ast
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import tarfile

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
OUT = BASE / 'versioned-source-r9'
START = ('deterministic_hypothesis_dsl', 'research_development_governance',
         'research_development_material_reopen', 'research_development_materializer',
         'research_development_operational_allocation', 'research_development_successor07',
         'research_development_supply', 'research_development_supply_contract',
         'research_material_projection', 'research_proposal_interface',
         'artifact_rebind_template', 'canonical_delivery_registry', 'active_root_contract')
PINS = {
    'research_development_supply.py': 'ab49e341f311292fc462db246f9c29f348a68a5ef7dfb5920af4e832e5773eae',
    'canonical_delivery_registry.py': 'e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff',
    'active_root_contract.py': 'd6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68',
}


def read(path, limit=524288):
    assert path.resolve(strict=True) == path and path.is_file()
    assert path.stat().st_size <= limit
    raw = path.read_bytes()
    assert len(raw) <= limit
    return raw


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


def create(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    assert not OUT.exists(), 'existing capture must be reconciled, not overwritten'
    source = ROOT / '10_scripts'
    pending, files, edges, external = list(START), {}, {}, set()
    while pending:
        name = pending.pop()
        if name in files:
            continue
        assert name.isidentifier() and len(files) < 512
        path = source / (name + '.py')
        raw = read(path)
        assert name + '.py' not in PINS or sha(raw) == PINS[name + '.py']
        files[name] = raw
        assert sum(map(len, files.values())) <= 16777216
        imports = set()
        for node in ast.walk(ast.parse(raw, filename=str(path))):
            if isinstance(node, ast.Import):
                imports.update(x.name.split('.')[0] for x in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.level == 0, 'relative import needs explicit layout'
                imports.add(node.module.split('.')[0])
        local = sorted(x for x in imports if (source / (x + '.py')).is_file())
        edges[name] = local
        external.update(imports - set(local))
        pending.extend(local)
    manifest = {'schema_version': 'research_supply_code_snapshot_v1', 'sources': [
        {'path': '10_scripts/' + n + '.py', 'sha256': sha(raw)} for n, raw in sorted(files.items())]}
    # Verify consistency before retaining the bounded bytes. No database copy.
    assert all(read(source / (n + '.py')) == raw for n, raw in files.items())
    api = ROOT / '06_services/cloud-hub-api/main.py'
    api_raw = read(api)
    assert sha(api_raw) == 'a97a5d15605b413637b4363f03fa562449ae22505aaa97b8ae810755acadb167'
    trace = read(BASE / 'material-site-r4/consumer-source-trace.json', 1048576)
    custody = OUT / 'snapshot'
    for n, raw in sorted(files.items()):
        create(custody / '10_scripts' / (n + '.py'), raw)
    create(custody / 'snapshot.json', encoded(manifest))
    create(OUT / 'api-main.py', api_raw)
    create(OUT / 'consumer-source-trace.json', trace)
    evidence = {'schema_version': 'r9_source_custody_capture_v1',
        'captured_at': datetime.now(timezone.utc).isoformat(), 'hostname': socket.gethostname(),
        'source_paths': {n: str(source / (n + '.py')) for n in files},
        'snapshot_sha256': sha(encoded(manifest)), 'source_count': len(files),
        'source_bytes': sum(map(len, files.values())), 'ast_local_edges': edges,
        'external_import_names': sorted(external),
        'dynamic_import_closure': 'NOT_ASSERTED_PENDING_REAL_READ_ONLY_REPLAY',
        'api': {'path': str(api), 'sha256': sha(api_raw)},
        'writes': 'new report/code-custody only; no live code, registry, database or task change',
        'replay': 'NOT_RUN', 'deployment': False, 'acceptance': False, 'economic_result': None}
    create(OUT / 'capture.json', encoded(evidence))
    archive = BASE / 'versioned-source-r9.tar.gz'
    assert not archive.exists()
    with tarfile.open(archive, 'x:gz') as tar:
        for p in sorted(OUT.rglob('*')):
            if p.is_file():
                raw = p.read_bytes()
                info = tarfile.TarInfo(str(p.relative_to(OUT)))
                info.size, info.mode = len(raw), 0o600
                tar.addfile(info, io.BytesIO(raw))
    print(json.dumps({'source_count': len(files), 'source_bytes': evidence['source_bytes'],
        'archive': str(archive), 'bytes': archive.stat().st_size, 'sha256': sha(archive.read_bytes()),
        'snapshot_sha256': evidence['snapshot_sha256'], 'production_change': False}))


if __name__ == '__main__':
    main()
