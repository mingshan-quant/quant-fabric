"""Worker186 literal/source binding of the original169 transaction via original170."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import types

BASE = Path(__file__).resolve().parent
HUB_RELEASE = Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release186-terminal-r8/main-transport')
SCOPE = 'worker186_actual185_preserving_terminal_absence_r8_r1'
VERDICT = 'QUALIFIED_WORKER186_TERMINAL_ABSENCE_R8_PUBLICATION'
AUTHOR = '01a1244c-5737-7570-824f-de5329d49165'
REVIEWER = '01a12469-ab95-7950-b017-861ed7189976'
ENGINE_SHA = '66913246b39e5597c902277e6f8c8877c8606355a0db9409dc2faed315548ae6'
ADAPTER_SHA = 'bc1be304f41e2191cc86028ad105f4ba2127212b66da07bc42f57dea1ec1fbab'
BUILD_SHA = '8318f69f6e4fb32e924923b4a46168257fb508c1b77dc292a4ed0a4feacae30c'
CONFIG_SHA = '050e796ef4fbf23483ae51616ab56a458bb8fc68733e3cbc8ce45dda8618c711'
SOURCE_REVIEW_SHA = '1ddb8495788ca446de293b35e45db131f52a5d963a3bcf56239c01818c0364d4'
SOURCE_MANIFEST_SHA = 'aeea6ad5b60c28b7b886620136cf6889766eed76dbbcdf2e3c63f1cf27595dd9'
CONTRACT_SHA = 'd8021b4140030561ef4cc5dcddb4816830552432d86441a0312b9dae5db03078'
INSTALL_SHA = 'f7a5668b8e1b76907a34b2056756138462ab22e0c5b2fc9f66cf2e5bda5da35e'
MEMBER_OLD = '227c268e85573b446ed14603100cec9db3811b09c17e9a949ae684465945221e'
MEMBER_NEW = 'a843cdc1b1d366d750a178c14d6665ac2ae8ef723362a569af2de22807ca52bf'
OLD = dict(package_sha256='0c0ffdef3c148130f96c43ebeb41e438fb1384c931017e5e1cef8c7080c584cc',
    manifest_sha256='d75e6888f00f628a708f24760e1e29296df008aba6e78280d6c492290c03b730',
    source_hash='95415a31ca46eab0a808bb8df609546109a780dd6a6a9ffc832e0e0946a7ba1b',
    manifest_identity_hash='95b008f8b0a482adc9dd5c6cf64cb59512eae6735ef78f7d00e515a4def4069c')
sha = lambda raw: hashlib.sha256(raw).hexdigest()


def need(ok, code):
    if not ok:
        raise ValueError(code)


def read(path):
    for part in reversed(path.parents):
        need(stat.S_ISDIR(part.lstat().st_mode), 'plain_ancestor_required')
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= 4 * 1024 * 1024,
         'plain_bounded_file:' + path.name)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        opened = os.fstat(stream.fileno())
        raw = stream.read(4 * 1024 * 1024 + 1)
        after = os.fstat(stream.fileno())
    key = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink)
    need(len(raw) == before.st_size and key(before) == key(opened) == key(after) == key(path.lstat()),
         'changed_file:' + path.name)
    return raw


def pinned(path, expected):
    need(type(expected) is str and re.fullmatch('[0-9a-f]{64}', expected), 'full_sha_required')
    raw = read(path)
    need(sha(raw) == expected, 'pin:' + path.name)
    return raw


def identity(base=BASE):
    value = json.loads(read(base / 'RELEASE_IDENTITY.json'))
    build = json.loads(pinned(base / 'BUILD_IDENTITY.json', BUILD_SHA))
    need(value['worker_version'] == '1.1.23.186' and value['scope'] == SCOPE and
         value['author_thread_ids'] == [AUTHOR], 'release_scope_author')
    for key in ('worker_version', 'scope', 'package_sha256', 'manifest_sha256',
                'source_hash', 'manifest_identity_hash'):
        need(value[key] == build[key], 'exact_build:' + key)
    need(build['base_identity'] == dict(OLD, worker_version='1.1.23.185') and
         build['source_manifest_sha256'] == SOURCE_MANIFEST_SHA and
         build['source_review_sha256'] == SOURCE_REVIEW_SHA and
         value['assembly_build_identity_sha256'] == BUILD_SHA, 'actual185_R8_preimage')
    need(re.fullmatch('[0-9a-f]{64}', value['binding_delta_manifest_sha256']), 'binding_identity')
    return value


def source_binding(base):
    source = json.loads(pinned(base / 'review/source-results.json', SOURCE_REVIEW_SHA))
    delta = json.loads(pinned(base / 'source/INSTALL_DELTA.json', INSTALL_SHA))
    contract = json.loads(pinned(base / 'source/DIAGNOSTIC_CONTRACT_FINAL.json', CONTRACT_SHA))
    cfg = json.loads(pinned(base / 'FIXED_CONFIG_RELEASE_BOUND.json', CONFIG_SHA))
    need(source['verdict'] == 'LIMITED_SOURCE_GO' and source['must_fix'] == [] and
         source['source']['sha256'] == MEMBER_NEW and source['preimage']['sha256'] == MEMBER_OLD
         and {INSTALL_SHA, CONTRACT_SHA} <=
         {r['sha256'] for r in source['metadata_propagation']['metadata_identities']}, 'real_R8_source_review')
    need(len(delta['new_members']) == 1 and delta['new_members'][0]['sha256'] == MEMBER_NEW and
         delta['new_members'][0]['preimage_sha256'] == MEMBER_OLD and
         delta['caller_source_pin'] == MEMBER_NEW and delta['shared_modules_replaced'] == [] and
         contract['worker_insertion_sha256'] == delta['insertion_unchanged_sha256'],
         'one_member_unchanged_selector')
    caller, params = contract['caller_contract'], cfg['params_template']
    need(cfg['task_type'] in caller['task_type'] and cfg['caller_authorized'] is False and
         cfg['D_project_observer_mode_source_sha256'] ==
         caller['D_project_observer_mode_source_sha256'] == MEMBER_NEW, 'fixed_caller_source')
    for key, expected in caller['params'].items():
        need(params[key] in expected if type(expected) is list else
             type(params[key]) is type(expected) and params[key] == expected, 'caller_param:' + key)
    need(not set(caller['forbidden_params']) & set(params), 'forbidden_params')
    ident = identity(base)
    ref = params['D_readonly_bundle_ref']
    for key, target in (('worker_version', 'worker_version'), ('source_hash', 'source_hash'),
                        ('package_hash', 'package_sha256'), ('manifest_identity_hash', 'manifest_identity_hash')):
        need(ref[key] == ident[target], 'config_release_binding:' + key)


def load_engine(base=BASE):
    ident = identity(base)
    pinned(base / 'reuse/publish_worker169.py', ENGINE_SHA)
    raw = pinned(base / 'reuse/publish_worker170.py', ADAPTER_SHA)
    tree = ast.parse(raw)
    changes = {
        'fixed170_original_publisher': 'fixed186_original_publisher',
        'publish_worker170.py': 'publish_worker186.py',
        '1.1.23.170': '1.1.23.186',
        'canonical169_preimage_required': 'canonical185_preimage_required',
        'qf170': 'qf186', 'version170_occupied_no_takeover': 'version186_occupied_no_takeover',
        'inspect_only_package_qualified': 'claimed_preflight_only_package_qualified',
    }
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'load_engine')
    seen = dict.fromkeys(changes, 0)
    for node in ast.walk(function):
        if isinstance(node, ast.Constant) and type(node.value) is str and node.value in changes:
            old = node.value
            node.value = changes[old]
            seen[old] += 1
    need(all(n >= 1 for n in seen.values()), 'original170_literal_contract_changed')
    adapter = types.ModuleType('fixed186_original170')
    adapter.__file__ = str(base / 'publish_worker186.py')
    exec(compile(tree, str(base / 'reuse/publish_worker170.py'), 'exec'), adapter.__dict__)
    adapter.BASE, adapter.HUB_RELEASE, adapter.OLD, adapter.SCOPE = base, HUB_RELEASE, OLD, SCOPE
    adapter.LITERALS = {
        'fresh': {'1.1.23.168': '1.1.23.185', 'worker_not_fresh_idle168': 'worker_not_fresh_idle185',
                  'worker168_identity_mismatch': 'worker185_identity_mismatch'},
        'review_binding': {'QUALIFIED_WORKER169_HANDOFF_OBSERVE': VERDICT},
        'main': {
            'local-worker-client_windows_v1.1.23.169.zip': 'local-worker-client_windows_v1.1.23.186.zip',
            'local-worker-client_windows_v1.1.23.169_manifest.json': 'local-worker-client_windows_v1.1.23.186_manifest.json',
            '.qf169-r1-next': '.qf186-r1-next',
            'local-worker-client_windows_v1.zip.qf169-r1-next': 'local-worker-client_windows_v1.zip.qf186-r1-next',
            'local-worker-client_windows_v1_manifest.json.qf169-r1-next': 'local-worker-client_windows_v1_manifest.json.qf186-r1-next',
            'worker168-preimage.zip': 'worker185-preimage.zip',
            'worker168-preimage-manifest.json': 'worker185-preimage-manifest.json',
        },
    }
    engine = adapter.load_engine(base)
    previous = engine.review_binding

    def review_binding(review_sha256):
        result = previous(review_sha256)
        review = json.loads(read(base / 'review/results.json'))
        need(review.get('reviewer_thread_id') == REVIEWER and REVIEWER not in ident['author_thread_ids'],
             'exact_nonauthor_review')
        need(result['source_review_sha256'] == SOURCE_REVIEW_SHA and
             review.get('source_candidate_manifest_sha256') == SOURCE_MANIFEST_SHA and
             review.get('diagnostic_contract_sha256') == CONTRACT_SHA and
             review.get('install_delta_sha256') == INSTALL_SHA and
             review.get('assembly_build_identity_sha256') == BUILD_SHA, 'R8_review_identity')
        for key in ('source_preflight_only', 'shared180_consumers_preserved_qualified',
                    'actual185_members_preserved_qualified', 'terminal_absence_only_qualified'):
            need(review.get(key) is True, 'limited_package_review:' + key)
        for key in ('Provider_authorized', 'new_budget_authorized', 'engine_authorized',
                    'first_adopt_mutation_qualified', 'research_grant', 'native_Windows_already_passed',
                    'requires_full_D_or_first_adopt'):
            need(review.get(key) is False, 'forbidden_authority:' + key)
        source_binding(base)
        return result

    engine.review_binding = review_binding
    return engine


def main(argv=None):
    need(BASE == HUB_RELEASE, 'Main_fixed_Hub_staging_only')
    need(os.environ.get('QF_ROOT') in (None, '', '/opt/quant-fabric'), 'root_override')
    return load_engine().main(argv)


if __name__ == '__main__':
    main()

