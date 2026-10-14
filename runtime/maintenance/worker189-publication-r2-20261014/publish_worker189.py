"""Exact187/170/169 transaction adapter; source diagnostic package, not dispatch."""
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import types
import zipfile
BASE = Path(__file__).resolve().parent
HUB_RELEASE = Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release189-source-carrier-r6/main-transport-r2')
SCOPE = 'worker189_actual188_preserving_fixed_readonly_source_carrier_r6'
VERDICT = 'QUALIFIED_WORKER189_READONLY_CARRIER_PACKAGE_PUBLICATION_NOT_DISPATCH'
REVIEWER = '01a12469-ab95-7950-b017-861ed7189976'
PRIOR_SHA = '6865e9f696037ecd921da0f2f6e56545bd32646063646988ff7b8975394d9a26'
ENGINE_SHA = '66913246b39e5597c902277e6f8c8877c8606355a0db9409dc2faed315548ae6'
ADAPTER_SHA = 'bc1be304f41e2191cc86028ad105f4ba2127212b66da07bc42f57dea1ec1fbab'
SOURCE_REVIEW_SHA = 'fc69f0b1d42ce0d413750c87af88e410054ffd6af81d562254c3f60e65d25cf3'
CONTRACT_SHA = '6839848a4e3ecc3c4aa434ae745f6c125cdabf77127f644fa7068d5b4ff21d2c'
DEPENDENCIES_SHA = '81d6bdf869d58f3111250b143e8d49159fcec99657c002364ab5d1770d17ec88'
SOURCE_MANIFEST_SHA = 'a826a39d994ef305ea8da428d4e5843a798a1678bc4cae40e710f527d64338c0'
OLD = {'package_sha256': '30fe2d15736c5ab413407195aaeaf685afd1cefe744a21e0044fad59e9f706b9', 'manifest_sha256': '0a4c70ff3ed522bf344c981a4ea0b640b5ddbd611de1a9ea498fe1d1d8fc7af8', 'manifest_identity_hash': 'b0004f4234532976ee4445f2752f550f2454bed682080a0937d7c8ddf5734032', 'source_hash': 'afe14b5ff7225906de0e1c28bac50ce2282c268dc89091aef19eb32f95684dbd'}
sha = lambda raw: hashlib.sha256(raw).hexdigest()

def need(ok, code):
    if not ok:
        raise ValueError(code)

def read(path):
    for ancestor in reversed(path.parents):
        need(stat.S_ISDIR(ancestor.lstat().st_mode), 'plain_ancestor')
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and (before.st_size <= 4 * 1024 * 1024), 'plain_bounded_file')
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as stream:
        opened = os.fstat(stream.fileno())
        raw = stream.read(4 * 1024 * 1024 + 1)
        after = os.fstat(stream.fileno())
    sig = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink)
    need(len(raw) == before.st_size and sig(before) == sig(opened) == sig(after) == sig(path.lstat()), 'read_changed')
    return raw

def pinned(path, expected):
    raw = read(path)
    need(sha(raw) == expected, 'pin:' + path.name)
    return raw

def identity(base=BASE):
    ident = json.loads(read(base / 'RELEASE_IDENTITY.json'))
    build = json.loads(pinned(base / 'BUILD_IDENTITY.json', ident['assembly_build_identity_sha256']))
    for key in ('worker_version', 'scope', 'package_sha256', 'manifest_sha256', 'source_hash', 'manifest_identity_hash'):
        need(ident[key] == build[key], 'identity:' + key)
    need(ident['worker_version'] == '1.1.23.189' and ident['scope'] == SCOPE and (build['base_identity'] == dict(OLD, worker_version='1.1.23.188')), 'actual188_preimage')
    need(ident['actual_generation'] is None and ident['publication'] is False and (ident['dispatch'] is False), 'offline_identity_not_execution')
    return ident

def package_binding(base=BASE):
    ident = identity(base)
    contract = json.loads(pinned(base / 'source/CONTRACT.json', CONTRACT_SHA))
    deps = json.loads(pinned(base / 'source/SOURCE_DEPENDENCIES.json', DEPENDENCIES_SHA))
    source = json.loads(pinned(base / 'review/source-results.json', SOURCE_REVIEW_SHA))
    need(source['verdict'] == 'LIMITED_SOURCE_DELTA_GO_NOT_NATIVE_OR_PARENT_ACK_QUALIFICATION' and source['manifest_sha256'] == SOURCE_MANIFEST_SHA and (source['contract_sha256'] == CONTRACT_SHA) and (source['checks']['PASS'] == 18) and (source['checks']['new_counterexamples'] == 0), 'R6_source_review_not_R5')
    need(contract['source_preimage']['worker_sha256'] == OLD['source_hash'], 'actual188_R6_preimage')
    blob = pinned(base / 'local-worker-client_windows_v1.1.23.189.zip', ident['package_sha256'])
    meta = json.loads(pinned(base / 'local-worker-client_windows_v1.1.23.189_manifest.json', ident['manifest_sha256']))
    need(sha(json.dumps(meta, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()) == ident['manifest_identity_hash'], 'semantic_manifest')
    rows = {r['path']: r for r in meta['files']}
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names = z.namelist()
        need(len(names) == len(set(names)) == len({n.casefold() for n in names}) == len(rows) == len(meta['files']) == 171, 'package_member_inventory')
        for name, row in rows.items():
            raw = z.read(name)
            need(len(raw) == row['size_bytes'] and sha(raw) == row['sha256'], 'package_pin')
        for name, row in contract['runtime_members'].items():
            raw = z.read(name)
            need(len(raw) == row['bytes'] and sha(raw) == row['sha256'], 'R6_runtime_pin')
        need(len(deps['members']) == 61, 'dependency_count')
        for row in deps['members']:
            raw = z.read(row['target'])
            need(len(raw) == row['size_bytes'] and sha(raw) == row['sha256'], 'original61_dependency')
        need(sha(z.read('local_worker_client.py')) == ident['source_hash'], 'Worker_source')
    preserve = json.loads(read(base / 'PRESERVATION.json'))
    need(preserve['base_members'] == preserve['final_members'] == 171 and preserve['byte_identical_original_members'] == 168 and (preserve['changed_members'] == ['build_source_carrier_delta.py', 'local_worker_client.py', 'qf_d_operational_source_carrier_v1.py']) and (preserve['preserved_method_bytes'] == 273) and (preserve['changed_methods'] == ['claim_task', 'execute_task']) and (preserve['all_other_module_AST_exact'] is True) and (preserve['VERSION_only_bytes'] is True) and (preserve['dependency61_exact'] is True), 'exact188_preservation')
    return ident

def adapted_prior(base=BASE):
    tree = ast.parse(pinned(base / 'reuse/publish_worker187.py', PRIOR_SHA))
    function = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'load_engine'))
    changes = {'fixed187_original_publisher': 'fixed189_original_publisher', 'fixed187_original170': 'fixed189_original170', 'publish_worker187.py': 'publish_worker189.py', '1.1.23.187': '1.1.23.189', 'canonical186_preimage_required': 'canonical188_preimage_required', 'qf187': 'qf189', 'version187_occupied_no_takeover': 'version189_occupied_no_takeover', '1.1.23.186': '1.1.23.188', 'worker_not_fresh_idle186': 'worker_not_fresh_idle188', 'worker186_identity_mismatch': 'worker188_identity_mismatch', 'local-worker-client_windows_v1.1.23.187.zip': 'local-worker-client_windows_v1.1.23.189.zip', 'local-worker-client_windows_v1.1.23.187_manifest.json': 'local-worker-client_windows_v1.1.23.189_manifest.json', '.qf187-r1-next': '.qf189-r1-next', 'local-worker-client_windows_v1.zip.qf187-r1-next': 'local-worker-client_windows_v1.zip.qf189-r1-next', 'local-worker-client_windows_v1_manifest.json.qf187-r1-next': 'local-worker-client_windows_v1_manifest.json.qf189-r1-next', 'worker186-preimage.zip': 'worker188-preimage.zip', 'worker186-preimage-manifest.json': 'worker188-preimage-manifest.json', 'source_candidate_manifest_sha256': 'Main_received_source_manifest_sha256', 'install_plan_sha256': 'source_contract_sha256', 'entry_contract_sha256': 'source_dependency_index_sha256', 'actual186_members_preserved_qualified': 'actual188_members_preserved_qualified', 'nine_method_rebase_qualified': 'claim_producer_rebase_qualified', 'final187_source_review_binding': 'final189_source_review_binding'}
    seen = dict.fromkeys(changes, 0)
    for node in ast.walk(function):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and (node.value in changes):
            old = node.value
            node.value = changes[old]
            seen[old] += 1
    need(all((count >= 1 for count in seen.values())), 'prior187_exact_literal_contract')
    namespace = dict(globals())
    ident = identity(base)
    namespace.update(BUILD_SHA=ident['assembly_build_identity_sha256'], PLAN_SHA=CONTRACT_SHA, ENTRY_SHA=DEPENDENCIES_SHA, SOURCE_MANIFEST_SHA=SOURCE_MANIFEST_SHA)
    authority_nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'forbid_authority' or (isinstance(n, ast.Assign) and any((isinstance(t, ast.Name) and t.id == 'FALSE_AUTHORITY' for t in n.targets)))]
    need(len(authority_nodes) == 2, 'original_forbidden_authority_contract')
    exec(compile(ast.fix_missing_locations(ast.Module(body=authority_nodes + [function], type_ignores=[])), str(base / 'reuse/publish_worker187.py'), 'exec'), namespace)
    return namespace['load_engine'](base)

def load_engine(base=BASE):
    engine = adapted_prior(base)
    previous = engine.review_binding

    def review_binding(review_sha):
        result = previous(review_sha)
        review = json.loads(read(base / 'review/results.json'))
        need(review.get('author_participation') is False and review.get('source_probe_dispatch_authorized') is False and (review.get('same7754_retry_authorized') is False) and (review.get('same7801_retry_authorized') is False), 'no_execution_authority')
        for field in ['carrier_source_qualified', 'preparent_nonNone_IO_guard_qualified', 'claim_producer_rebase_qualified']:
            need(review.get(field) is True, 'R6_non_author_composition:' + field)
        need(review.get('carrier_source_sha256') == CARRIER_SHA and review.get('carrier_builder_sha256') == BUILDER_SHA and (review.get('actual188_preimage_sha256') == OLD['source_hash']), 'R6_exact_source_review_binding')
        return result
    engine.review_binding = review_binding
    return engine

def main(argv=None):
    need(BASE == HUB_RELEASE, 'Main_fixed_Hub_staging_only')
    need(os.environ.get('QF_ROOT') in (None, '', '/opt/quant-fabric'), 'root_override')
    return load_engine().main(argv)
CARRIER_SHA = '40b2c7082b44b709416386487cb8733ffc5dc03c3991622432d87f2b43aa8a56'
BUILDER_SHA = '11e77f7e8322a2aec574eb3b25f106606ec0dc2e152f396ee3196f2c87cae7c7'
if __name__ == '__main__':
    main()
