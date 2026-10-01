"""Freeze a local, explicitly undeployed checkpoint; never publish or deploy it."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
DOWNLOADS = Path('/Users/dengmingshan/Downloads')
EXPECTED = {
    'fresh-source-r1.tar.gz': '094bbd7271e4fbc08847dd615d1899e4fd5858dea7c146a716d2da3b8f620712',
    'fresh-dependencies-r1.tar.gz': 'fb0fef5765d38f4a3f86903de3cf925f7b29a098c5d4decf955620fb2590c9e6',
    'fresh-report-r1.tar.gz': 'd1821a806e8c256ba62a981dc3589416e384b8caaa1970f5c41ad8b5224c71c0',
    'fresh-report-proof-r1.tar.gz': '6337c2b4a7f38ae34d8618e4b14b4ffe46a037c4ea7a0d3ced65c1bead89e05f',
    'fresh-runtime-cutoff-r2.json': '6f383daa09db84a755e634ebe4076ee0c3e74d61a23420c81480f4abe40275c5',
    'report-alert-proof-r1.json': '2d8e7d9662433ca7721cee82abf351f54a2c94213b6a511b677f6b3e00aa3da9',
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def preserve(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError('immutable checkpoint conflict: ' + str(path))
        return
    with path.open('xb') as handle:
        handle.write(raw)


def main():
    manifest_path = BASE / 'LOCAL_CHECKPOINT_MANIFEST_R1.json'
    if manifest_path.exists():
        raise ValueError('already frozen; retain this manifest and make a successor')
    test_evidence = BASE / 'research/test-runs/20260926T192423.930754Z/offline-test-evidence.json'
    external_inputs = []
    for item in json.loads(test_evidence.read_bytes())['source_identities']:
        path = Path(item['path']).resolve(strict=True)
        raw = path.read_bytes()
        if sha(raw) != item['sha256'] or len(raw) != item['bytes']:
            raise ValueError('research test input changed: ' + str(path))
        if BASE not in path.parents:
            external_inputs.append(item)
    for name, expected in EXPECTED.items():
        raw = (DOWNLOADS / name).read_bytes()
        if sha(raw) != expected:
            raise ValueError('download identity mismatch: ' + name)
        preserve(BASE / 'p0-artifacts' / name, raw)
    alert = DOWNLOADS / 'report-alert-proof-r1.json'
    if alert.exists():
        preserve(BASE / 'p0-artifacts' / alert.name, alert.read_bytes())
    for name in ('last-run.json', 'pull-state.json'):
        preserve(BASE / 'p0-artifacts' / ('mac-knowledge-' + name),
                 (BASE.parent / 'knowledge' / 'runtime' / name).read_bytes())
    files = []
    for path in sorted(BASE.rglob('*')):
        if not path.is_file() or '__pycache__' in path.parts or path.suffix == '.pyc':
            continue
        if path.is_symlink():
            raise ValueError('unresolved symlink: ' + str(path))
        raw = path.read_bytes()
        files.append({'path': str(path.relative_to(BASE)), 'bytes': len(raw), 'sha256': sha(raw)})
    now = datetime.now(timezone.utc).isoformat()
    value = {
        'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
        'batch': 'g1g2-ascent-20260926', 'frozen_at_utc': now,
        'business_timezone': 'Asia/Shanghai',
        'role': 'LOCAL_BUILDER_CHECKPOINT_NOT_PRODUCTION_DELIVERY',
        'production_deployed': False, 'independent_hermes_acceptance': 'NOT_PERFORMED',
        'canonical_acceptance_consumed': False, 'new_economic_results': 0,
        'google_upload_is_knowledge_only_not_hub_code_transport': True,
        'external_retained_replay_inputs': external_inputs,
        'replay_dependency_gap': (
            'Retained helper imports outside this checkpoint are not a fresh Hub '
            'dependency-closure proof; do not treat this as a standalone deployment package.'
        ),
        'remote_blockers': [
            'Mac direct SSH/API still times out; authenticated native Workbench Shell works',
            'Browser local-file upload denied until user enables extension file URL access',
        ],
        'not_authorized_by_this_manifest': [
            'bypass upload refusal', 'modify denied knowledge 02 target',
            'revive stopped native-approval sessions', 'economic promotion', 'real-money trading',
            'silently refill, extend or refund settled research allocations',
        ],
        'files': files,
    }
    raw = (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()
    preserve(manifest_path, raw)
    preserve(BASE / 'LOCAL_CHECKPOINT_MANIFEST_R1.sha256',
             (sha(raw) + '  LOCAL_CHECKPOINT_MANIFEST_R1.json\n').encode())
    print(json.dumps({'manifest': str(manifest_path), 'sha256': sha(raw),
                      'files': len(files), 'bytes': sum(f['bytes'] for f in files)}, indent=2))


if __name__ == '__main__':
    main()
