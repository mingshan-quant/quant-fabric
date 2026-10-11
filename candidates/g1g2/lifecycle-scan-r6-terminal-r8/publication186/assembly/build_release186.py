"""Actual185 preservation plus the exact Cloud R8 one-member terminal delta."""
import ast
import copy
from datetime import datetime, timezone
import difflib
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import sys
import textwrap
import types
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).absolute().parent
WORK = HERE.parents[2]
BASE = HERE.parent / 'release185-readonly-stock-v7-r1'
SOURCE = WORK / 'cloud-lifecycle-scan-r6-terminal-r8-20261012'
BUILDER_SHA = 'c26ddef76ce31813b1da96bc5e6585dd9b3f0201209c6c1631747f86cb8c5b0d'
original_path = BASE / 'build_release185.py'
for part in [*reversed(original_path.parents), original_path]:
    if stat.S_ISLNK(part.lstat().st_mode):
        raise ValueError('original_builder_alias')
raw = original_path.read_bytes()
if hashlib.sha256(raw).hexdigest() != BUILDER_SHA:
    raise ValueError('original_builder_changed')
original = types.ModuleType('original_builder185')
original.__file__ = str(original_path)
exec(compile(raw, str(original_path), 'exec', dont_inherit=True), original.__dict__)
need, sha, encode, semantic = original.need, original.sha, original.encode, original.semantic
relative, ancestors, read, methods = original.relative, original.ancestors, original.read, original.methods
create = types.FunctionType(original.create.__code__, dict(original.create.__globals__, HERE=HERE))
SHARED180 = dict(original.SHARED180)
AUTHOR = '01a1244c-5737-7570-824f-de5329d49165'
PACKAGE = 'local-worker-client_windows_v1.1.23.186.zip'
MANIFEST = PACKAGE.replace('.zip', '_manifest.json')
SCOPE = 'worker186_actual185_preserving_terminal_absence_r8_r1'
OLD = dict(worker_version='1.1.23.185',
    package_sha256='0c0ffdef3c148130f96c43ebeb41e438fb1384c931017e5e1cef8c7080c584cc',
    manifest_sha256='d75e6888f00f628a708f24760e1e29296df008aba6e78280d6c492290c03b730',
    manifest_identity_hash='95b008f8b0a482adc9dd5c6cf64cb59512eae6735ef78f7d00e515a4def4069c',
    source_hash='95415a31ca46eab0a808bb8df609546109a780dd6a6a9ffc832e0e0946a7ba1b')
SOURCE_MANIFEST = 'aeea6ad5b60c28b7b886620136cf6889766eed76dbbcdf2e3c63f1cf27595dd9'
RECEPTION_SHA = '3edbac9a412d85a4f6a442379f69bd7549ff8fcaa9f0361851e93ddf239f5014'
REVIEW_PATH = 'review/terminal-r8/SOURCE_REVIEW_FINAL_R8.json'
SOURCE_REVIEW = '1ddb8495788ca446de293b35e45db131f52a5d963a3bcf56239c01818c0364d4'
DELTA_PATH = 'metadata/terminal-r8/INSTALL_DELTA.json'
DELTA_SHA = 'f7a5668b8e1b76907a34b2056756138462ab22e0c5b2fc9f66cf2e5bda5da35e'
CONTRACT_PATH = 'metadata/terminal-r8/DIAGNOSTIC_CONTRACT_FINAL.json'
CONTRACT_SHA = 'd8021b4140030561ef4cc5dcddb4816830552432d86441a0312b9dae5db03078'
DELIVERY_PATH = 'metadata/terminal-r8/DELIVERY_CONTRACT.json'
DELIVERY_SHA = '390da74c86fde1d96f666dbbd46a2254070b1e5bf196efd33a4918953b5f0ff5'
MEMBER = 'qf_d_ft2026_8_unadopted_preflight_v7.py'
MEMBER_OLD = '227c268e85573b446ed14603100cec9db3811b09c17e9a949ae684465945221e'
MEMBER_NEW = 'a843cdc1b1d366d750a178c14d6665ac2ae8ef723362a569af2de22807ca52bf'
BRANCH_SHA = original.BRANCH_SHA
MODE = original.MODE
CHANGED = {'local_worker_client.py', MEMBER}
META_CHANGED = {'worker_version', 'current_worker_version', 'manifest_id', 'generated_at',
    'package_hash', 'zip_sha256', 'package_size_bytes', 'source_hash', 'download_url',
    'files', 'worker186_terminal_absence_r8'}


def version_only(raw):
    need(sha(raw) == OLD['source_hash'], 'exact185_worker_preimage')
    before, after = b'VERSION = "1.1.23.185"', b'VERSION = "1.1.23.186"'
    need(raw.count(before) == 1, 'unique_VERSION')
    result = raw.replace(before, after, 1)
    need(result.replace(after, before, 1) == raw, 'whole_worker_VERSION_reversal')
    old, new = methods(raw), methods(result)
    need(old.keys() == new.keys() and all(ast.dump(old[n]) == ast.dump(new[n]) for n in old),
         'any_Worker_method_changed')
    return result


def compose(stamp):
    need(datetime.fromisoformat(stamp).utcoffset() is not None, 'aware_build_time')
    receipt = json.loads(read(SOURCE / 'RECEIVED.json', RECEPTION_SHA))
    need(receipt['commit'] == 'f2a665be77576d57a8f4abef01e704d5e34eb409' and
         receipt['manifest_sha256'] == SOURCE_MANIFEST and receipt['all_readback_equal'] is True
         and receipt['files'] == 242 and receipt['bytes'] == 3474670, 'Main_reception')
    rows = json.loads(read(SOURCE / 'MANIFEST.json', SOURCE_MANIFEST))
    need(len(rows) == 242 and sum(r['size_bytes'] for r in rows) == 3474670, 'source_inventory')
    carried = {}
    for row in rows:
        name = str(relative(row['path']))
        need(name not in carried, 'duplicate_source_path')
        raw = read(SOURCE / name, row['sha256'])
        need(len(raw) == row['size_bytes'] and
             hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == row['git_blob_sha1'],
             'source_size_or_gitblob')
        carried[name] = raw
    for name, pin in ((REVIEW_PATH, SOURCE_REVIEW), (DELTA_PATH, DELTA_SHA),
                      (CONTRACT_PATH, CONTRACT_SHA), (DELIVERY_PATH, DELIVERY_SHA)):
        need(sha(carried[name]) == pin, 'contract_or_review_pin')
    review, delta, contract, delivery = [json.loads(carried[n]) for n in
        (REVIEW_PATH, DELTA_PATH, CONTRACT_PATH, DELIVERY_PATH)]
    need(review['verdict'] == 'LIMITED_SOURCE_GO' and review['must_fix'] == [], 'source_not_GO')
    need(len(delta['new_members']) == 1 and delta['shared_modules_replaced'] == [] and
         delta['insertion_unchanged_sha256'] == BRANCH_SHA and
         delta['caller_source_pin'] == MEMBER_NEW and delta['admission_issued'] is False and
         delta['dispatch_authorized'] is False, 'exact_one_member_delta')
    row = delta['new_members'][0]
    need(row == dict(source='Worker_diagnostic_runtime/' + MEMBER, install_path=MEMBER,
         size_bytes=19126, sha256=MEMBER_NEW, preimage_sha256=MEMBER_OLD), 'exact_install_mapping')
    need(review['source']['sha256'] == MEMBER_NEW and review['source']['size_bytes'] == 19126 and
         review['preimage']['sha256'] == MEMBER_OLD and
         {DELTA_SHA, CONTRACT_SHA} <= {r['sha256'] for r in review['metadata_propagation']['metadata_identities']},
         'review_metadata_binding')
    oldraw = read(BASE / 'local-worker-client_windows_v1.1.23.185_manifest.json', OLD['manifest_sha256'])
    oldmeta = json.loads(oldraw)
    need(sha(semantic(oldmeta)) == OLD['manifest_identity_hash'], 'base_manifest_semantic')
    oldzip = read(BASE / 'local-worker-client_windows_v1.1.23.185.zip', OLD['package_sha256'])
    with zipfile.ZipFile(io.BytesIO(oldzip)) as archive:
        infos = archive.infolist()
        pins = {r['path']: r for r in oldmeta['files']}
        need(len(infos) == len(pins) == len(oldmeta['files']) == 136, 'actual185_count')
        before = {}
        for info in infos:
            name = str(relative(info.filename))
            need(name not in before and not info.is_dir() and
                 not stat.S_ISLNK(info.external_attr >> 16), 'base_alias')
            raw = archive.read(name)
            need(name in pins and len(raw) == pins[name]['size_bytes'] and
                 sha(raw) == pins[name]['sha256'], 'base_member_pin')
            before[name] = raw
        need(set(before) == set(pins) and len({n.casefold() for n in before}) == 136,
             'base_inventory')
        need(sha(before[MEMBER]) == MEMBER_OLD, 'v7_preimage')
        source_delta = delivery['new_member']['single_change']
        old_piece, new_piece = source_delta['from'].encode(), source_delta['to'].encode()
        new_member = carried[row['source']]
        need(before[MEMBER].count(old_piece) == 1 and
             before[MEMBER].replace(old_piece, new_piece, 1) == new_member and
             sha(new_member) == MEMBER_NEW and len(new_member) == 19126, 'exact16_byte_source_delta')
        branch = read(original.SOURCE / original.BRANCH_PATH, BRANCH_SHA)
        addition = textwrap.indent(branch.decode(), ' ' * 12).encode()
        need(before['local_worker_client.py'].count(addition) == 1, 'actual185_v7_branch')
        files = dict(before)
        files[MEMBER] = new_member
        files['local_worker_client.py'] = worker = version_only(before['local_worker_client.py'])
        need(set(files) == set(before) and len(files) <= 256 and
             {n for n in before if before[n] != files[n]} == CHANGED, 'bounded_package_delta')
        for name, pin in SHARED180.items():
            need(sha(files[name]) == pin and files[name] == before[name], 'shared180_changed:' + name)
        need(contract['worker_insertion_sha256'] == BRANCH_SHA and
             contract['caller_contract']['params']['D_source_preflight'] == MODE and
             contract['caller_contract']['D_project_observer_mode_source_sha256'] == MEMBER_NEW,
             'caller_mode_and_source')
        need(len(contract['producer_source_pins']) == 4, 'four_v7_producers_required')
        for r in contract['producer_source_pins']:
            name = str(relative(r['install_path']))
            need(sha(files[name]) == r['sha256'] and len(files[name]) == r['size_bytes'],
                 'producer_pin:' + name)
        for name in CHANGED:
            compile(files[name], name, 'exec', dont_inherit=True)
        output = io.BytesIO()
        with zipfile.ZipFile(output, 'w') as target:
            target.comment = archive.comment
            for info in infos:
                target.writestr(copy.copy(info), files[info.filename])
    package = output.getvalue()
    note = {'scope': SCOPE, 'base_identity': OLD, 'source_manifest_sha256': SOURCE_MANIFEST,
        'source_review_sha256': SOURCE_REVIEW, 'install_delta_sha256': DELTA_SHA,
        'final_contract_sha256': CONTRACT_SHA, 'source_review_scope': 'LIMITED_SOURCE_GO_NOT_NATIVE',
        'changed_members': sorted(CHANGED), 'insertion_changed': False,
        'old7565_FAILED_retained_not_replayed': True, 'shared180_preserved_sha256': SHARED180,
        'adopt': False, 'grant': False, 'engine': False, 'FT_switch': False, 'Host_changes': False,
        'config_changes': False, 'native_Windows_observed': False}
    meta = copy.deepcopy(oldmeta)
    meta.update(worker_version='V1.1.23.186', current_worker_version='V1.1.23.186',
        manifest_id='local-worker-client_windows_v1_V1.1.23.186', generated_at=stamp,
        package_hash=sha(package), zip_sha256=sha(package), package_size_bytes=len(package),
        source_hash=sha(worker), download_url='https://47.239.19.85:18080/api/package/' + PACKAGE,
        files=[{'path': n, 'size_bytes': len(raw), 'sha256': sha(raw)} for n, raw in sorted(files.items())],
        worker186_terminal_absence_r8=note)
    need({k for k in set(meta) | set(oldmeta) if meta.get(k) != oldmeta.get(k)} == META_CHANGED,
         'manifest_scope')
    rawmanifest, canonical = encode(meta), semantic(meta)
    need(len(rawmanifest) <= 256 * 1024, 'manifest_native_bound')
    identity = dict(worker_version='1.1.23.186', scope=SCOPE,
        state='OFFLINE_CANDIDATE_PACKAGE_PUBLICATION_REVIEW_PENDING',
        package_sha256=sha(package), package_bytes=len(package), source_hash=sha(worker),
        manifest_sha256=sha(rawmanifest), manifest_bytes=len(rawmanifest),
        manifest_identity_hash=sha(canonical), member_count=len(files), base_identity=OLD,
        source_manifest_sha256=SOURCE_MANIFEST, source_review_sha256=SOURCE_REVIEW,
        install_delta_sha256=DELTA_SHA, final_contract_sha256=CONTRACT_SHA,
        publication=False, dispatch=False, actual_generation=None, engine=False, grant=False,
        first_adopt=False, author_thread_id=AUTHOR, future_Hub_occupancy='MAIN_FRESH_CAS_REQUIRED')
    fixed = json.loads(read(BASE / 'FIXED_CONFIG_RELEASE_BOUND.json',
        '3b575c2051417095485f17f63d182f0fa6fb07398849fb949c31d35b626d79ee'))
    params, caller = fixed['params_template'], contract['caller_contract']
    for key, value in caller['params'].items():
        need(params[key] in value if isinstance(value, list) else
             type(params[key]) is type(value) and params[key] == value, 'caller_parameter:' + key)
    need(not set(caller['forbidden_params']) & set(params), 'forbidden_caller_parameter')
    params['D_readonly_bundle_ref'].update(package_hash=sha(package), source_hash=sha(worker),
        manifest_identity_hash=sha(canonical), worker_version='1.1.23.186')
    fixed.update(final_contract_sha256=CONTRACT_SHA,
        D_project_observer_mode_source_sha256=MEMBER_NEW, caller_authorized=False,
        qualification='ASSEMBLY_PARAMS_ONLY_NOT_CALLER_OR_NATIVE_AUTHORITY')
    mapping = [{'member': n, 'action': 'REPLACE' if n in CHANGED else 'PRESERVE',
        'before_sha256': sha(before[n]), 'sha256': sha(files[n]), 'size_bytes': len(files[n]),
        'source': str(SOURCE / row['source']) if n == MEMBER else
                  'exact185 Worker with VERSION only' if n == 'local_worker_client.py' else
                  str(BASE / 'local-worker-client_windows_v1.1.23.185.zip') + '::' + n}
        for n in sorted(files)]
    preservation = dict(base_members=136, final_members=136, byte_identical_original_members=134,
        changed_members=sorted(CHANGED), added_members=[], removed_members=[],
        all_Worker_methods_AST_unchanged=True, Worker_method_count=len(methods(worker)),
        entire_worker_reversed_by_VERSION=True, insertion_unchanged_sha256=BRANCH_SHA,
        v3_v4_v5_v6_v7_routes_unchanged=True, shared180_pins=SHARED180,
        manifest_changed_fields_only=sorted(META_CHANGED))
    source_map = dict(install_source=row['source'], carried_path=str(SOURCE / row['source']),
        review_candidate_path=review['source']['path'], contract_historical_path='runtime/' + MEMBER,
        sha256=MEMBER_NEW, size_bytes=19126, resolution='SAME_EXACT_BYTES_NOT_PATH_GUESS',
        unchanged_contract_preimage=contract['assembly_preimage_reported_by_Main'],
        actual_package_preimage=OLD, historical_preimage_not_used_as_current=True)
    origin = dict(source=str(original_path), sha256=BUILDER_SHA,
        direct_reuse=['need', 'sha', 'encode', 'semantic', 'relative', 'ancestors', 'read', 'methods',
                     'create code object with new HERE only'],
        retained=['ZIP entries/order/metadata/comment', 'create-only/no-follow', 'semantic manifest',
                  'two deterministic compositions before writing'],
        not_executed='old main/compose; no old source overlay or old output writes')
    preimage = dict(base_identity=OLD, base_zip=str(BASE / 'local-worker-client_windows_v1.1.23.185.zip'),
        raw_manifest='preimage/worker185-manifest.json', no_duplicate_base_zip=True,
        old_failed_task7565='RETAINED_NO_REPLAY', native_state_migration=False)
    outputs = {PACKAGE: package, MANIFEST: rawmanifest, 'SEMANTIC_MANIFEST.json': canonical,
        'BUILD_IDENTITY.json': encode(identity), 'PRESERVATION.json': encode(preservation),
        'INSTALL_MAP.json': encode(mapping), 'SOURCE_PATH_MAPPING.json': encode(source_map),
        'PREIMAGE_INDEX.json': encode(preimage), 'BUILDER_ORIGIN.json': encode(origin),
        'FIXED_CONFIG_RELEASE_BOUND.json': encode(fixed), 'BUILD_STAMP.json': encode({'generated_at': stamp}),
        'preimage/worker185-manifest.json': oldraw,
        'FROM_185.patch': ''.join(difflib.unified_diff(before['local_worker_client.py'].decode().splitlines(True),
            worker.decode().splitlines(True), fromfile='actual185/local_worker_client.py',
            tofile='prospective186/local_worker_client.py')).encode(),
        'TERMINAL_MEMBER.patch': ''.join(difflib.unified_diff(before[MEMBER].decode().splitlines(True),
            new_member.decode().splitlines(True), fromfile='actual185/' + MEMBER,
            tofile='prospective186/' + MEMBER)).encode(),
        'source/INSTALL_DELTA.json': carried[DELTA_PATH],
        'source/DIAGNOSTIC_CONTRACT_FINAL.json': carried[CONTRACT_PATH],
        'source/DELIVERY_CONTRACT.json': carried[DELIVERY_PATH],
        'review/source-results.json': carried[REVIEW_PATH]}
    outputs.update({'delta/' + n: files[n] for n in sorted(CHANGED)})
    return outputs, files


def main():
    need(sys.argv[1:] in ([], ['--verify-only']), 'usage: build_release186.py [--verify-only]')
    if sys.argv[1:]:
        outputs, _ = compose(json.loads(read(HERE / 'BUILD_STAMP.json'))['generated_at'])
        for name, raw in outputs.items():
            need(read(HERE / name) == raw, 'rebuild_mismatch:' + name)
        print(json.dumps({'verified_generated_files': len(outputs), 'write': False,
                          'package_sha256': sha(outputs[PACKAGE])}))
        return
    ancestors(HERE / 'build.lock')
    fd = os.open(HERE / 'build.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w'):
        info = os.fstat(fd)
        need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'private_build_lock')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        outputs, files = compose(datetime.now(timezone.utc).isoformat())
        repeat, repeated = compose(json.loads(outputs['BUILD_STAMP.json'])['generated_at'])
        need(outputs == repeat and files == repeated, 'nonreproducible_build')
        for name in outputs:
            ancestors(HERE / name)
            need(not (HERE / name).exists() and not (HERE / name).is_symlink(), 'existing_output:' + name)
        for name, raw in outputs.items():
            create(HERE / name, raw)
        print(outputs['BUILD_IDENTITY.json'].decode())


if __name__ == '__main__':
    main()

