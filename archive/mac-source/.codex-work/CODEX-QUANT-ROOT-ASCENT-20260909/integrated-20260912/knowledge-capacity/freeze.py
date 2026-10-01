"""Freeze bounded sidecar proof in the original Mission's existing report surface."""
import ast
import datetime
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
from run_remote import HERE, SSH, remote
from publish import D, K, STAGE, SOURCE, EXPECTED


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


verification = json.loads((HERE / 'verification.json').read_bytes())
hub = json.loads(json.loads((HERE / 'final-hub-readback.json').read_bytes())['stdout'])
files = sorted(p for p in HERE.iterdir() if p.is_file() and p.suffix in ('.py', '.json'))
static = []
for p in files:
    if p.suffix == '.py':
        ast.parse(p.read_bytes(), filename=str(p))
        static.append({'path': p.name, 'sha256': sha(p), 'parse': 'PASS'})
delivery = {
    'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
    'sidecar': 'QF-20260912-INTEGRATED-ASCENT-R1-knowledge-capacity',
    'frozen_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'status': 'BOUNDED_BUILDER_DELIVERY_WITH_GOOGLE_PUBLICATION_GAP',
    'knowledge': {k: verification[k] for k in ('source_gap_resolved', 'hub_index_sha256', 'hub_publication_revision',
                   'hub_handoff_sha256', 'mac_note', 'mac_note_sha256', 'mac_exact_hub_content_readback',
                   'google_source_upload', 'google_source_readback', 'native_publisher_original_source_support')},
    'source_receipt': D + '/knowledge-closure-20260912-received/receipt.json',
    'source_receipt_sha256': sha(SOURCE / 'receipt.json'),
    'pending_google_manifest': D + '/' + K + '/publication-manifest.json',
    'pending_google_manifest_sha256': sha(STAGE / 'publication-manifest.json'),
    'google_conditions': ['verified authorized connector capable of original-file upload',
                          'or existing native publisher owner adds bounded original-source support after qualified offline grant'],
    'google_queue_semantics': 'Three stable content identities registered under existing google_upload index role. The native daemon currently only publishes the fixed latest_handoff document, not these original files. No automatic original upload claimed.',
    'runtime_manifest_unchanged_clarification': 'contract and fixed document binding unchanged; observer legitimately advances revision/hash for the new index',
    'capacity': hub['capacity'],
    'recovery_test': hub['purge_manifest']['offline_recovery'],
    'purge_manifest': D + '/' + K + '/purge-manifest.json',
    'purge_manifest_sha256': hub['capacity']['manifest_sha256'],
    'existing_retention': 'DNF cache rebuilt by existing dnf-makecache.timer; repository identities replace fixed solver files, not an append-only history. No new timer or broader retention implemented.',
    'tests': verification['tests'],
    'additional_tests': ['locked index replay DEDUP_NOOP', 'isolated exact-byte index restore',
                         'offline DNF rebuild equals 48307-package baseline', 'source bytes unchanged across both hosts and Mac source mirror',
                         'Hub projection contains new source/coordination/Google/Mac reference hashes',
                         'current Mac note includes exact Hub handoff once; checkpoint and source hash match'],
    'static_tests': static,
    'initial_failed_probe': 'First isolated DNF test lacked its scratch logs directory, deleted no production cache; fixed test preparation and preserved failure output.',
    'rollback': {
        'index': 'Existing locked writer; exact index-preimage.json tested in isolated fixture. Restore only with after-index-SHA compare-and-swap; if newer unrelated records exist, merge only this sidecar roles.',
        'cache': 'Retained repository metadata rebuilds derived solver cache offline; actual package-set parity proven. No runtime environment or installed package removed.',
        'obsidian': 'Only new hash-bound source mirrors and Chinese links were added; managed note remains existing pull writer. Removal is optional, only exact sidecar-created hashes after reference review.',
        'old_history': 'prior unread receipt and all frozen/negative/economic artifacts retained'},
    'changed_surfaces': ['existing knowledge/delivery-checkpoint.json supporting references',
                         'new knowledge-closure-20260912-received-publication artifacts',
                         'existing observer generated latest_handoff/publication revision',
                         'existing Mac pull checkpoint/current note', 'new Obsidian source mirrors/Chinese home',
                         '17 proof-bound regenerable /var/cache/dnf solver files removed'],
    'unchanged_surfaces': ['Root', 'canonical', 'research admission/budget', 'runtime services/configs',
                           'Hermes stage/environment', 'protected data', 'Google GPT-owned navigation'],
    'open_items': ['Google original source upload and target readback not complete',
                   'main Mission Builder integrates this scoped proof; qualified independent Acceptor still required'],
    'next_receiver': 'existing same-Mission main Builder for integration; existing observer/Mac pull continue authorized projection',
    'owner_action_for_this_scoped_branch': 'NONE; no additional technical actions requested',
    'canonical_acceptance': False, 'economic_evidence_delta': 0,
}
with (HERE / 'builder-delivery.json').open('x') as f:
    json.dump(delivery, f, ensure_ascii=False, indent=2); f.write('\n')
files.append(HERE / 'builder-delivery.json')
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode='w') as tar:
    for p in files:
        tar.add(p, arcname=K + '/support/' + p.name, recursive=False)
gate = ('test "$(hostname)" = cloud-hub-01 && '
        'test "$(curl -fsS --max-time 3 http://100.100.100.200/latest/meta-data/instance-id)" = i-j6c5p1lit9c8w4oq4wlr && '
        'test "$(curl -fsS --max-time 3 http://100.100.100.200/latest/meta-data/region-id)" = cn-hongkong && '
        'test "$(curl -fsS --max-time 3 http://100.100.100.200/latest/meta-data/eipv4)" = 47.239.19.85 && '
        'test ! -e ' + D + '/' + K + '/support && tar -xf - --no-same-owner -C ' + D)
subprocess.run(SSH + [gate], input=buf.getvalue(), check=True, timeout=40)
code = (HERE / 'remote_capacity.py').read_text().split("if __name__ == '__main__':")[0]
code += r'''
identity()
listed = [{'path': str(p.relative_to(OUT)), 'bytes': p.stat().st_size, 'sha256': digest(p)}
          for p in sorted(OUT.rglob('*')) if p.is_file()]
manifest = {'mission': BASE.name, 'status': 'FROZEN_BUILDER_SIDECAR_NOT_INDEPENDENT_ACCEPTANCE',
            'files': listed, 'original_input_manifest': 'manifest.json',
            'entrypoint': 'support/builder-delivery.json'}
manifest_sha = save('delivery-manifest.json', manifest)
assert all(digest(OUT / e['path']) == e['sha256'] for e in listed)
stats = {'actual_allocated_scoped_hub_artifacts': sum(p.stat().st_blocks * 512 for p in OUT.rglob('*') if p.is_file()),
         'removed_cache_allocated_bytes': json.loads((OUT / 'capacity-result.json').read_bytes())['deleted_allocated_bytes']}
stats['net_removed_less_all_sidecar_hub_artifacts'] = stats['removed_cache_allocated_bytes'] - stats['actual_allocated_scoped_hub_artifacts']
receipt = {'status': 'HUB_FROZEN_FILES_READBACK_MATCH', 'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
           'entrypoint': str(OUT / 'support/builder-delivery.json'),
           'entrypoint_sha256': digest(OUT / 'support/builder-delivery.json'),
           'manifest_path': str(OUT / 'delivery-manifest.json'), 'manifest_sha256': manifest_sha,
           'files_verified': len(listed), 'space_accounting_before_this_small_receipt': stats,
           'google_uploaded': False, 'independent_acceptance': False}
save('freeze-readback-receipt.json', receipt)
print(json.dumps(receipt))
'''
r = remote(code, 'freeze-readback.json')
assert r.returncode == 0
receipt = json.loads(r.stdout)
print(json.dumps({'entrypoint': receipt['entrypoint'], 'manifest_sha256': receipt['manifest_sha256']}))
