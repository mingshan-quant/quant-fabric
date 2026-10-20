"""Source-owned FT9 first-native qualification. Unbound is a refusal.

No grant, charge, config write, import of FT, process launch or network. The
original owner supplies its physical no-reparse/stable reader. This separate
profile does not reinterpret old FT8 qualification or release old obligations.
"""
import ast
from copy import deepcopy
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re
import sys
from types import CodeType, FunctionType

PROFILE = {'schema': 'qf_D_FT9_first_native_profile_v1', 'version': '2026.9', 'repo_dir': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo', 'source_commit': None, 'source_receipt_sha256': '4ea0abd906df39b82d5458b196b3a4230d225c8565637eb094ff8586128e685d', 'files': [{'role': 'python', 'path': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\.venv\\Scripts\\python.exe', 'bytes': 262144, 'sha256': 'da39450b4e33ae80583f197b1654bb7e0d5298c7f29ffd2161ac1ad557c7f0c6'}, {'role': 'init', 'path': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\__init__.py', 'bytes': 972, 'sha256': '95845714fc8f4a97c0379e2d2980181e3aac0d81398b89ff134254fe69d5c817'}, {'role': 'trade_model', 'path': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\persistence\\trade_model.py', 'bytes': 87445, 'sha256': '0967c4702b0b57e8fdabeb915d205a7fcfca43b5a224708660b733b7260931c6'}, {'role': 'exchange', 'path': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\exchange\\exchange.py', 'bytes': 185300, 'sha256': 'd37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb'}, {'role': 'backtesting', 'path': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\optimize\\backtesting.py', 'bytes': 82552, 'sha256': '1b185dfe44e5b0cbab0f2e35fae8c6f545c9aa987d556cd019bea1bd8880bfd1'}, {'role': 'freqtradebot', 'path': 'D:\\quant-fabric\\freqtrade-candidates\\2026.9-e31076b6e307a26c14a7-onsite-001\\repo\\freqtrade\\freqtradebot.py', 'bytes': 123483, 'sha256': '74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294'}]}  # Public receipt bound; native adoption remains unproved.
ROOT = r'D:\quant-fabric\freqtrade-candidates\2026.9-e31076b6e307a26c14a7-onsite-001'
PYTHON = ROOT + r'\.venv\Scripts\python.exe'
REPO = ROOT + r'\repo'
COMMIT = '1f394eaebc2f46a83d26971388628707802f8602'
EXPECTED = {
    'python': (PYTHON, 262144, 'da39450b4e33ae80583f197b1654bb7e0d5298c7f29ffd2161ac1ad557c7f0c6'),
    'init': (REPO + r'\freqtrade\__init__.py', None, None),
    'trade_model': (REPO + r'\freqtrade\persistence\trade_model.py', 87445, '0967c4702b0b57e8fdabeb915d205a7fcfca43b5a224708660b733b7260931c6'),
    'exchange': (REPO + r'\freqtrade\exchange\exchange.py', 185300, 'd37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb'),
    'backtesting': (REPO + r'\freqtrade\optimize\backtesting.py', 82552, '1b185dfe44e5b0cbab0f2e35fae8c6f545c9aa987d556cd019bea1bd8880bfd1'),
    'freqtradebot': (REPO + r'\freqtrade\freqtradebot.py', 123483, '74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294'),
}


def need(ok, reason):
    if not ok:
        raise ValueError('D_FT9_first_native:' + reason)


def sha(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None and value != '0' * 64


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def validate_profile(profile):
    need(type(profile) is dict and set(profile) == {
        'schema', 'version', 'repo_dir', 'source_commit', 'source_receipt_sha256', 'files'},
        'complete_actual_profile_required')
    need(profile['schema'] == 'qf_D_FT9_first_native_profile_v1'
         and profile['version'] == '2026.9' and profile['repo_dir'] == REPO
         and (profile['source_commit'] is None or profile['source_commit'] == COMMIT)
         and sha(profile['source_receipt_sha256']),
         'fixed_FT9_profile_identity')
    rows = profile['files']
    need(type(rows) is list and len(rows) == len(EXPECTED), 'six_actual_files_required')
    seen = set()
    for row in rows:
        need(type(row) is dict and set(row) == {'role', 'path', 'bytes', 'sha256'}, 'file_shape')
        role = row['role']
        need(type(role) is str and role in EXPECTED and role not in seen, 'file_role_or_duplicate')
        seen.add(role)
        path, size, pin = EXPECTED[role]
        need(row['path'] == path and type(row['bytes']) is int
             and 0 < row['bytes'] <= (65536 if role == 'init' else 32 * 1024 * 1024)
             and sha(row['sha256']), 'fixed_file_identity_or_bound')
        need((size is None or row['bytes'] == size) and (pin is None or row['sha256'] == pin),
             'original_typed_FT9_contract_mismatch')
    need(seen == set(EXPECTED), 'actual_file_missing')
    return deepcopy(profile)


def runtime_for_profile(profile):
    profile = validate_profile(profile)
    rows = {row['role']: row for row in profile['files']}
    # A missing Git executable is not an invented commit. First-native IO
    # verifies these complete actual files; the research kernel keeps its own
    # separate original contract, including its source-commit requirements.
    value = {'version': '2026.9', 'layout': {'python_exe': PYTHON, 'repo_dir': REPO},
        'pins': [{'path': rows[role]['path'], 'sha256': rows[role]['sha256']} for role in EXPECTED],
        'source': 'qf_D_FT9_first_native_profile_v1:' + profile['source_receipt_sha256']}
    value['identity_sha256'] = digest({key: value[key] for key in ('version', 'layout', 'pins')})
    return value


def literal_data(node, known):
    if type(node) is ast.Constant:
        return node.value
    if type(node) in (ast.List, ast.Tuple):
        values = [literal_data(item, known) for item in node.elts]
        return values if type(node) is ast.List else tuple(values)
    if type(node) is ast.Dict:
        return {literal_data(k, known): literal_data(v, known) for k, v in zip(node.keys, node.values)}
    if type(node) is ast.Name and node.id in known:
        return known[node.id]
    if type(node) is ast.BinOp and type(node.op) is ast.Add:
        left, right = literal_data(node.left, known), literal_data(node.right, known)
        need(type(left) is str and type(right) is str, 'source_literal_expression')
        return left + right
    need(False, 'source_literal_expression')


def source_identity(read_file, expected_source_sha256):
    """Bind loaded functions and literal data to the owner-pinned whole file."""
    own = sys.modules[__name__]
    path = Path(__file__).absolute()
    raw = read_file(path, 65536)
    need(sha(expected_source_sha256) and hashlib.sha256(raw).hexdigest() == expected_source_sha256,
         'profile_source_changed')
    tree = ast.parse(raw)
    compiled = compile(raw, str(path), 'exec', dont_inherit=True)
    members = {item.co_name: item for item in compiled.co_consts if type(item) is CodeType}
    known = {}
    for node in tree.body:
        if type(node) is ast.FunctionDef:
            fn = vars(own).get(node.name)
            need(type(fn) is FunctionType and fn.__globals__ is vars(own)
                 and fn.__code__ == members.get(node.name) and fn.__closure__ is None,
                 'loaded_profile_body_changed')
        elif type(node) is ast.Assign:
            for target in node.targets:
                if type(target) is ast.Name and target.id in ('PROFILE', 'ROOT', 'PYTHON', 'REPO', 'COMMIT', 'EXPECTED'):
                    value = literal_data(node.value, known)
                    need(vars(own).get(target.id) == value,
                         'loaded_profile_literal_changed')
                    known[target.id] = value
    need(ROOT == r'D:\quant-fabric\freqtrade-candidates\2026.9-e31076b6e307a26c14a7-onsite-001'
         and PYTHON == ROOT + r'\.venv\Scripts\python.exe' and REPO == ROOT + r'\repo',
         'loaded_fixed_paths_changed')
    profile = validate_profile(PROFILE)
    return profile


def binding_matches(runtime, read_file, expected_source_sha256):
    profile = source_identity(read_file, expected_source_sha256)
    need(type(runtime) is dict and runtime == runtime_for_profile(profile), 'runtime_profile_changed')
    return True


def validate_file_bytes(row, raw):
    need(type(raw) is bytes and len(raw) == row['bytes']
         and hashlib.sha256(raw).hexdigest() == row['sha256'], 'actual_runtime_file_drift')
    if row['role'] == 'init':
        tree = ast.parse(raw.decode('utf-8'))
        versions = [ast.literal_eval(node.value) for node in tree.body
            if type(node) is ast.Assign and any(type(t) is ast.Name and t.id == '__version__'
                                               for t in node.targets)]
        need(versions == ['2026.9'], 'actual_FT9_version_required')
    return True


def verify_files(runtime, profile, fs, read_file):
    """Purely bounded caller-reader seam, also used by credential-free tests."""
    profile = validate_profile(profile)
    need(runtime == runtime_for_profile(profile), 'runtime_profile_changed')
    for row in profile['files']:
        p = PureWindowsPath(row['path'])
        need(p.is_absolute() and p.drive == 'D:' and '..' not in p.parts, 'fixed_D_path')
        raw = read_file(fs.path(p), row['bytes'])
        validate_file_bytes(row, raw)
    return True


def verify_runtime(runtime, fs, read_file, expected_source_sha256):
    profile = source_identity(read_file, expected_source_sha256)
    return verify_files(runtime, profile, fs, read_file)
