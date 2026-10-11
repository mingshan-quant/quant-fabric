"""Fixed170 binding adapter for the original169 publisher, not a second transaction engine."""
import ast
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import types

BASE = Path(__file__).resolve().parent
HUB_RELEASE = Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release170')
ORIGINAL_SHA = '66913246b39e5597c902277e6f8c8877c8606355a0db9409dc2faed315548ae6'
SCOPE = 'worker170_forward_r2_newinspect_no_adoptionintent'
OLD = {'package_sha256': '31c15eaa3bcea5e456aa60d1ba92b9fff7c59e2f4f78e9480391c1e157621af4',
       'manifest_sha256': '28d323c8d7d0d2d6c78b8f9a4b91e7257ad8b81377451778742e2bdec2482274',
       'source_hash': '49d2d1e6b7d9ba65e2251629c62bbd80d7be0191037fb34f11f9a26a51858e2a',
       'manifest_identity_hash': '3c7102657037f399f885abfb520b58c1cd09ab5cc1a1f9572a2f62a4d41acc7e'}
# Exact AST string literals only. No control-flow or transaction-function rewrite.
LITERALS = {
    'fresh': {'1.1.23.168': '1.1.23.169', 'worker_not_fresh_idle168': 'worker_not_fresh_idle169',
              'worker168_identity_mismatch': 'worker169_identity_mismatch'},
    'review_binding': {'QUALIFIED_WORKER169_HANDOFF_OBSERVE': 'QUALIFIED_WORKER170_FORWARD_INSPECT_ONLY'},
    'main': {'local-worker-client_windows_v1.1.23.169.zip': 'local-worker-client_windows_v1.1.23.170.zip',
             'local-worker-client_windows_v1.1.23.169_manifest.json': 'local-worker-client_windows_v1.1.23.170_manifest.json',
             '.qf169-r1-next': '.qf170-r1-next',
             'local-worker-client_windows_v1.zip.qf169-r1-next': 'local-worker-client_windows_v1.zip.qf170-r1-next',
             'local-worker-client_windows_v1_manifest.json.qf169-r1-next': 'local-worker-client_windows_v1_manifest.json.qf170-r1-next',
             'worker168-preimage.zip': 'worker169-preimage.zip',
             'worker168-preimage-manifest.json': 'worker169-preimage-manifest.json'},
}
sha = lambda raw: hashlib.sha256(raw).hexdigest()


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path, limit=4 * 1024 * 1024):
    need(path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1,
         'plain_single_link_required:' + path.name)
    need(path.stat().st_size <= limit, 'file_limit:' + path.name)
    return path.read_bytes()


def load_engine(base=BASE):
    raw = read(base / 'reuse/publish_worker169.py')
    need(sha(raw) == ORIGINAL_SHA, 'original_publisher_identity')
    tree = ast.parse(raw)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in LITERALS:
            changes = LITERALS[node.name]
            seen = {key: 0 for key in changes}
            for item in ast.walk(node):
                if isinstance(item, ast.Constant) and isinstance(item.value, str) and item.value in changes:
                    old = item.value
                    item.value = changes[old]
                    seen[old] += 1
            need(all(n == 1 for n in seen.values()), 'original_literal_count:' + node.name)
    engine = types.ModuleType('fixed170_original_publisher')
    engine.__file__ = str(base / 'publish_worker170.py')
    exec(compile(tree, str(base / 'reuse/publish_worker169.py'), 'exec'), engine.__dict__)
    identity = json.loads(read(base / 'RELEASE_IDENTITY.json'))
    need(identity['worker_version'] == '1.1.23.170' and identity['scope'] == SCOPE, 'release_scope')
    engine.BASE = base
    for key, value in {'NEW_ZIP': identity['package_sha256'], 'NEW_MANIFEST': identity['manifest_sha256'],
                       'NEW_SOURCE': identity['source_hash'], 'NEW_MANIFEST_IDENTITY': identity['manifest_identity_hash'],
                       'BINDING_DELTA_MANIFEST': identity['binding_delta_manifest_sha256'],
                       'OLD_ZIP': OLD['package_sha256'], 'OLD_MANIFEST': OLD['manifest_sha256'],
                       'OLD_SOURCE': OLD['source_hash'], 'SCOPE': SCOPE}.items():
        setattr(engine, key, value)
    original_review = engine.review_binding
    original_fresh = engine.fresh

    def review_binding(review_sha256):
        result = original_review(review_sha256)
        binding = json.loads(read(base / 'binding-delta-MANIFEST.json'))
        need(binding['scope'] == SCOPE, 'binding_scope')
        for row in binding['files']:
            p = PurePosixPath(row['path'])
            need(not p.is_absolute() and '..' not in p.parts and '\\' not in row['path'], 'binding_path')
            raw_member = read(base / row['path'])
            need(sha(raw_member) == row['sha256'] and len(raw_member) == row['bytes'], 'bound_file:' + row['path'])
        review = json.loads(read(base / 'review/results.json'))
        need(review.get('reviewer_thread_id') not in (None, '', '019e40ff-ce83-7791-9a83-5768cfa08586'),
             'independent_reviewer_required')
        need(review.get('adoption_intent_absent') is True
             and review.get('inspect_only_package_qualified') is True
             and review.get('full_forward_research_qualified') is False,
             'inspect_only_no_adoption_or_research_qualification')
        return result

    def fresh(expected_generation=None):
        state = original_fresh(expected_generation)
        need(state.get('manifest_identity_hash') == OLD['manifest_identity_hash']
             and state.get('canonical_authoritative') is True and not state.get('identity_conflict'),
             'canonical169_preimage_required')
        # Before the original receipt exists, any170 name is foreign, even same bytes.
        if not engine.occupied(base / 'publication.json'):
            entries = list(engine.PACKAGES.iterdir())
            need(len(entries) <= 4096, 'package_inventory_limit')
            need(not any('1.1.23.170' in p.name or 'qf170' in p.name for p in entries),
                 'version170_occupied_no_takeover')
        return state

    engine.review_binding = review_binding
    engine.fresh = fresh
    return engine


def main(argv=None):
    # PUBLICATION_STOP.json is immutable historical evidence. The final exact
    # composition still needs the independent review_binding gate below.
    need(BASE == HUB_RELEASE, 'Main_fixed_Hub_staging_only')
    need(os.environ.get('QF_ROOT') in (None, '', '/opt/quant-fabric'), 'root_override')
    return load_engine().main(argv)


if __name__ == '__main__':
    main()
