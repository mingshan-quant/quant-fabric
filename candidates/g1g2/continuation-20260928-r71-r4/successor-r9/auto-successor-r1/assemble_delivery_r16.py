"""Create a small source index; references never confer acceptance."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tarfile

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
OUT = BASE / 'delivery-20260930-r16'


def checked(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError('bounded_physical_reference:' + str(path))
    data = path.read_bytes()
    return {'path': str(path.relative_to(ROOT)), 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}


def main():
    OUT.mkdir(exist_ok=True)
    paths = [BASE / 'STAGE_RETURN_20260930_R16.md',
             BASE / 'collect_natural_successor10.py', BASE / 'collect_checkpoint_r16.py',
             BASE / 'jev-engineering-r1/actual-result.json', BASE / 'jev-engineering-r1/CONSUMPTION.md',
             BASE / 'report-adoption-r1/natural-20260930-r1/VERIFICATION.json',
             BASE / 'report-adoption-r1/natural-20260930-r1/RECEIPT.json',
             BASE / 'report-adoption-r1/guidance-deployment.json',
             BASE / 'report-adoption-r1/deploy_guidance_note.py',
             BASE / 'report-adoption-r1/test_guidance_note_deploy.py',
             BASE / 'report-adoption-r1/independent-guidance-review-r1/review.json',
             BASE / 'report-adoption-r1/independent-guidance-review-r1/notes.md',
             BASE / 'knowledge-cloud-922-readback.md',
             BASE / 'choices-compat-r16/test-results-r2.json',
             BASE / 'choices-compat-r16/review.json',
             BASE / 'choices-compat-r16/review-r16/deployment.json']
    registry = json.loads((ROOT / '14_ledgers/canonical_delivery_registry_state.json').read_bytes())['deliveries']
    selected = []
    frozen_manifests = []
    manifests = [BASE / folder / ('review-' + version) / 'manifest.json' for folder, version in
        (('finite-migration-r13', 'r13'), ('receiver-operation-r14', 'r14'),
         ('intake-identity-r15', 'r15'), ('choices-compat-r16', 'r16'))]
    manifests.append(BASE / 'typed-choices-recovery-r16/3c2b5fd2e9c3e8feb733e1754f588b2fca579581fc3cab232b78ee6bb01c9ef1/qualification/manifest.json')
    for manifest in manifests:
        reference = checked(manifest)
        rows = [r for r in registry if r.get('manifest_path') == str(manifest) and
                r.get('manifest_sha256') == reference['sha256'] and r.get('canonical_accepted')]
        if len(rows) != 1:
            raise ValueError('exact_signed_registry_binding:' + str(manifest))
        row = rows[0]
        signature = Path(row['acceptance_evidence_path'])
        if checked(signature)['sha256'] != row['acceptance_evidence_sha256']:
            raise ValueError('acceptance_bytes_changed:' + str(manifest))
        paths.extend([manifest, signature])
        selected.append(row)
        frozen_manifests.append({'reference': reference, 'value': json.loads(manifest.read_bytes())})
    natural = sorted((BASE / 'natural-successor10-receipts').glob('receipt-*.json'))[-1]
    paths.append(natural)
    paths.append(sorted((BASE / 'checkpoint-20260930-r16').glob('facts-*.json'))[-1])
    source = json.loads(natural.read_bytes())
    if not source['decision']:
        raise ValueError('natural_result_not_consumed')
    source_ref = source['decision']['value']['source_reference']
    if checked(Path(source_ref['path']))['sha256'] != source_ref['sha256']:
        raise ValueError('research_source_mutated')
    # Large private/raw sources stay on Hub; only exact custody references leave it.
    policy = ROOT / '11_packages/research_supply/economic-loop-c01-finite-governed-successor-10'
    for name in ('policy.json', 'publication.json', 'requests/001/decision.json'):
        paths.append(policy / name)
    recovery = BASE / 'typed-choices-recovery-r16/3c2b5fd2e9c3e8feb733e1754f588b2fca579581fc3cab232b78ee6bb01c9ef1'
    paths.append(ROOT / '09_configs/research_settlement_receiver_state/3c2b5fd2e9c3e8feb733e1754f588b2fca579581fc3cab232b78ee6bb01c9ef1/repairs/choices-r16/registration-result.json')
    captures = []
    paths.extend(sorted((BASE / 'report-adoption-r1/independent-guidance-review-r1').glob('*.raw.*')))
    for folder in (BASE / 'independent-intake-review-r16', recovery):
        for path in sorted(folder.rglob('receipt.json')):
            value = json.loads(path.read_bytes())
            if value.get('schema') == 'native-run/v1':
                paths.append(path)
                captures.append({'reference': checked(path), 'binding': value['binding'], 'execution': value['execution']})
    index = {'schema_version': 'r16_scoped_delivery_source_index_v1',
        'created_at_utc': datetime.now(timezone.utc).isoformat(),
        'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926',
        'builder_not_acceptor': True, 'full_mission_complete': False,
        'references': [checked(path) for path in dict.fromkeys(paths)],
        'frozen_manifests': frozen_manifests, 'registry_consumption': selected, 'native_captures': captures,
        'hub_only_sources': [source_ref, checked(policy / 'requests/001/request.json')],
        'excluded': ['live_database', 'secrets', 'private_keys', 'full_private_market_artifacts', 'protected_outcomes'],
        'google_readback': 'RECORDED_SEPARATELY_AFTER_UPLOAD',
        'obsidian_coverage': 'RECORDED_SEPARATELY_FROM_ACTUAL_MIRROR_RECEIPT',
        'not_a_new_frozen_implementation_or_acceptance': True}
    index_path = OUT / 'SOURCE_INDEX.json'
    if index_path.exists():
        raise ValueError('delivery_index_exists_no_overwrite')
    with index_path.open('xb') as stream:
        stream.write((json.dumps(index, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode())
    archive = OUT / 'evidence-index-and-receipts.tgz'
    with tarfile.open(archive, 'x:gz') as tar:
        # The cloud archive has selected receipts and an index, not private/raw research input.
        for path in dict.fromkeys(paths + [index_path]):
            if 'checkpoint-20260930-r16' in path.parts:
                continue
            tar.add(path, arcname=str(path.relative_to(ROOT)), recursive=False)
    print(json.dumps({'index': checked(index_path), 'archive': checked(archive),
                      'source_count': len(index['references'])}, ensure_ascii=False))


if __name__ == '__main__':
    main()
