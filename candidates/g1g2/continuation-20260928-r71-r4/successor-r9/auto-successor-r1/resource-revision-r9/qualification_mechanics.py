"""Bounded facts for an independent actor; this tool never signs or judges."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
MANIFEST = BASE / 'finite-migration-r9/review-r9/manifest.json'


def raw(path):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError('bound_or_symlink:' + str(path))
    return path.read_bytes()


def ref(path):
    data = raw(path)
    return {'path': str(path), 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    if args.out.resolve() != args.out or args.out != BASE / 'independent-consumer-review-r9':
        raise ValueError('review_fact_output_scope')
    manifest = json.loads(raw(MANIFEST))
    errors = [row['path'] for row in manifest['files']
              if ref(ROOT / row['path'])['sha256'] != row['sha256']]
    if errors:
        raise ValueError('manifest_mutated:' + ','.join(errors))
    root_reader = ROOT / '10_scripts/active_root_contract.py'
    if ref(root_reader)['sha256'] != 'd6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68':
        raise ValueError('original_root_reader_mutated')
    spec = importlib.util.spec_from_file_location('original_qualification_root', root_reader)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    root = module.load_active_root(ROOT)
    source = ROOT / '11_packages/research_supply/economic-loop-c01-finite-governed-successor-09'
    policy = json.loads(raw(source / 'policy.json'))
    request = json.loads(raw(source / 'requests/001/request.json'))
    digest = hashlib.sha256(json.dumps(policy, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False).encode()).hexdigest()
    original_hashes = {str(path.relative_to(ROOT)): ref(path)['sha256']
        for path in (source / 'policy.json', source / 'requests/001/request.json',
                     source / 'requests/001/decision.json')}
    for rel, pin in manifest['history_unchanged'].items():
        if ref(ROOT / rel)['sha256'] != pin:
            raise ValueError('immutable_history_changed:' + rel)
    facts = {'schema_version': 'qualification_mechanical_facts_r9_v1',
        'at_utc': datetime.now(timezone.utc).isoformat(),
        'manifest': ref(MANIFEST), 'manifest_files_matched': len(manifest['files']),
        'active_root': {k: root[k] for k in ('path', 'sha256', 'pointer_path', 'pointer_sha256', 'status')},
        'original_request_decision_policy': original_hashes,
        'canonical_policy_digest': digest,
        'request_policy_digest': request['task']['params']['supply_policy_sha256'],
        'policy_digest_matches': digest == request['task']['params']['supply_policy_sha256'],
        'history_unchanged': manifest['history_unchanged'],
        'resource_revision': ref(ROOT / '09_configs/research_settlement_receiver_state/resource-revisions/r9-20260930/revision.json'),
        'original_native_r6_valid_scope': ref(BASE / 'checkpoint-20260930-r8/native-r6-terminal.json'),
        'independent_r8_technical_review': ref(BASE / 'independent-review-r8.json'),
        'independent_r8_probe_custody': ref(BASE / 'independent-r8-probes-custody.json'),
        'signed_qualification': False, 'production_adoption': False, 'economic_evidence': False}
    args.out.mkdir(parents=True, exist_ok=True)
    destination = args.out / 'mechanical-facts.json'
    if destination.exists():
        raise ValueError('mechanical_observation_already_exists_read_original')
    data = (json.dumps(facts, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()
    with destination.open('xb') as stream:
        stream.write(data)
    print(json.dumps({'raw_facts': ref(destination), 'matched_files': len(manifest['files']),
        'policy_digest_matches': facts['policy_digest_matches'], 'no_acceptance_written': True}))


if __name__ == '__main__':
    main()
