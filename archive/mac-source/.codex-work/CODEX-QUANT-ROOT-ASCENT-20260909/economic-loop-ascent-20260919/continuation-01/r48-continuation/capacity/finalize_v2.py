"""Settle bounded cleanup accounting and freeze its integration evidence."""
import json
import os
from pathlib import Path
import subprocess
import urllib.request

import batch_cleanup as b

BASE = Path(__file__).resolve().parent
CACHE = {'cache-dnf-metadata': '/var/cache/dnf',
         'cache-uv-simple-v24': '/root/.cache/uv/simple-v24',
         'cache-old-upgrade-simple-v21': '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade/cache/simple-v21'}


def allocated(root):
    total = 0
    seen = set()
    for directory, ds, fs in os.walk(root, followlinks=False):
        for path in [Path(directory), *(Path(directory)/x for x in fs),
                     *(Path(directory)/x for x in ds if (Path(directory)/x).is_symlink())]:
            s = path.lstat()
            key = (s.st_dev, s.st_ino)
            if key not in seen:
                total += s.st_blocks*512
                seen.add(key)
    return total


def execute():
    os.umask(0o077)
    os.nice(10)
    behavior = json.loads((BASE/'functional-recovery-smoke.json').read_text())
    assert behavior['cleanup_adversarial_tests']['exit'] == 0
    # Python is an independently managed runtime here, not an RPM named python3.
    rpm = subprocess.run(['rpm', '-q', 'rpm', 'systemd', 'rsyslog'],
                         capture_output=True, text=True, timeout=20)
    assert rpm.returncode == 0
    b.put(BASE/'installed-query-correction.json', {
          'at': b.now(), 'original_probe': behavior['installed_rpm_offline_query'],
          'correction': 'Absent RPM named python3 is a probe assumption, not removed runtime. Both actual Hermes Python runtimes passed CLI behavior.',
          'actual_installed_packages_query_exit': rpm.returncode, 'stdout': rpm.stdout})
    assert all(x['exit'] == 0 for x in behavior['preserved_hermes_cli_behavior'])
    assert behavior['preserved_freqtrade_cli_behavior']['exit'] == 0
    assert (BASE/'phase-c-result.json').exists()
    purges = []
    for name, source in CACHE.items():
        folder = BASE/'transactions'/name
        manifest = json.loads((folder/'pre-delete-manifest.json').read_text())
        receipt = json.loads((folder/'receipt.json').read_text())
        assert manifest['group']['targets'] == [source]
        archive = folder/'content.tar.gz'
        assert b.digest(archive) == receipt['archive_sha256']
        b.process_guard([archive])
        purges.append({'path': str(archive), 'sha256': receipt['archive_sha256'],
                       'allocated_bytes': archive.stat().st_blocks*512,
                       'original_cache': source, 'classification': 'REGENERABLE_PACKAGE_INDEX_CACHE',
                       'consumer_proof': 'installed rpm, active and hot rollback Hermes, Freqtrade CLI behavior passed without cache',
                       'evidence_check': 'not research input, not execution history or canonical',
                       'rollback_check': 'raw cache bytes are not required to recover installed runtimes',
                       'decision': 'PURGE_OWN_INTERMEDIATE_CACHE_ARCHIVE_KEEP_HASH_AND_MANIFEST'})
    b.put(BASE/'cache-archive-purge-manifest.json', {'at': b.now(), 'items': purges})
    for p in purges:
        path = Path(p['path'])
        assert b.digest(path) == p['sha256']
        path.unlink()
    b.put(BASE/'cache-archive-purge-receipt.json', {'at': b.now(), 'items': purges,
          'released_allocated_bytes': sum(x['allocated_bytes'] for x in purges),
          'semantics': 'Supersedes temporary cache archive locations in original receipts; historical receipts remain unedited.'})
    with urllib.request.urlopen('http://127.0.0.1:18081/health', timeout=10) as response:
        health = {'http_status': response.status, 'body': json.loads(response.read())}
    receipts = [json.loads(p.read_text()) for p in sorted((BASE/'transactions').glob('*/receipt.json'))]
    removed = sum(r.get('attributable_unlinked_lastlink_blocks', r.get('removed', {}).get('attributable_unlinked_lastlink_blocks', 0)) for r in receipts)
    count = sum(r.get('removed_file_or_link_count', r.get('removed', {}).get('removed_file_or_link_count', 0)) for r in receipts)
    files = []
    for directory, ds, ns in os.walk(BASE):
        ds[:] = [x for x in ds if x != '__pycache__']
        for name in sorted(ns):
            p = Path(directory)/name
            if p.is_symlink() or name.endswith('.private.log') or name == 'capacity.lock':
                continue
            files.append({'relative_path': str(p.relative_to(BASE)), 'size': p.stat().st_size,
                          'sha256': b.digest(p)})
    manifest_sha = b.put(BASE/'delivery-manifest.json', {'at': b.now(), 'files': files})
    os.sync()
    fs = b.fs()
    net = b.U0-fs['used']
    footprint = allocated(BASE)
    delivered = {'at': b.now(), 'scope': 'C01/R48 capacity sidecar only',
                 'status': 'BUILDER_CLEANUP_DELIVERED_NET_TARGET_NOT_REACHED',
                 'independent_acceptance': 'PENDING_MAIN_INTEGRATION_REVIEW',
                 'baseline': {'used': b.U0, 'at': '2026-09-20T18:22:05Z',
                              'filesystem': '/dev/vda3', 'mount': '/', 'type': 'ext4'},
                 'after': fs, 'target_net_reduction': b.TARGET,
                 'net_reduction_bytes': net, 'net_fraction': net/b.U0,
                 'exact_shortfall_bytes': max(0, b.TARGET-net),
                 'attributable_original_lastlink_blocks_removed': removed,
                 'file_or_link_removals': count, 'new_capacity_artifacts_allocated': footprint,
                 'attributable_net_after_current_artifacts': removed-footprint,
                 'other_growth_or_accounting_residual_bytes': removed-footprint-net,
                 'residual_caveat': 'Includes concurrent writes, filesystem metadata and probe/drill transients; not claimed as exact producer attribution.',
                 'core_smoke': b.smoke(), 'api_health': health,
                 'journal_recovery': json.loads((BASE/'phase-c-result.json').read_text()),
                 'functional_recovery': 'functional-recovery-smoke.json',
                 'manifest_sha256': manifest_sha,
                 'retained': ['Hermes current 0.21.3 and last accepted 0.21.2 plus shared Python',
                              'Both Freqtrade runtimes: 2026.7 still has real current-script consumers',
                              'Unique V9/root/canonical/economic evidence and preimages',
                              'Unique prior Hermes snapshots; no equivalence or alternative recovery proven',
                              'Credentials and sensitive historical fixture material left unread and untouched',
                              'uv archive-v0 trees with possible installed-environment hardlinks',
                              'Active journal and most recently sealed journald-held segment'],
                 'rollback': {'fixture': 'restore_fixture.py with custody-index.json and unique-content.tar.gz',
                              'old_runtime': 'transactions/cold-hermes*/pre-delete-manifest.json plus content.tar.gz; cold history, not advertised hot rollback',
                              'journal': 'transactions/consumed-closed-journals/content.tar.gz; all 18 extracted and journalctl --verify passed',
                              'cache': 'regenerable indices intentionally purged; installed package/runtimes preserved',
                              'hot': '0.21.2 unchanged, CLI tested; no production switch/restart was needed or simulated'},
                 'side_effects': ['rsyslog 0.794 second transition; pause-time test marker consumed after start',
                                  'New cold archives counted in net disk measurement',
                                  'Historical tmp and obsolete-runtime lookup requires explicit custody-map restore'],
                 'untouched': ['research code', 'acceptance helpers', 'scheduler', 'credentials', 'economic gates', 'canonical ownership'],
                 'gap': 'Safe verified candidates are below target. Larger remaining objects have current consumers or unproven unique recovery/evidence dependencies; no Worker cold transfer attempted.',
                 'next_consumer': 'main C01/R48 integration and independent review; not self-accepted'}
    delivery_sha = b.put(BASE/'delivery.json', delivered)
    receipt = {'at': b.now(), 'delivery_sha256': delivery_sha, 'manifest_sha256': manifest_sha,
               'after_delivery_fsstat': b.fs(), 'hub_path': str(BASE/'delivery.json')}
    b.put(BASE/'delivery-receipt.json', receipt)
    print(json.dumps({'receipt': receipt, 'net': net, 'fraction': net/b.U0,
                      'shortfall': delivered['exact_shortfall_bytes'], 'removed': removed,
                      'new_artifacts': footprint, 'count': count}))


if __name__ == '__main__':
    execute()
