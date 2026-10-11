"""Offline exact180 + reviewed shared180-preserving R3. No production API."""
import ast
import copy
from datetime import datetime, timezone
import difflib
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import stat
import sys
import textwrap
import zipfile

HERE = Path(__file__).absolute().parent
WORK = HERE.parents[2]
BASE = HERE.parent / 'release180-preparation'
SOURCE = WORK / 'deterministic-grant-intake-20261011/cloud-d-claimed-shared180-preserving-r3'
META = 'metadata/'
PACKAGE = 'local-worker-client_windows_v1.1.23.181.zip'
MANIFEST = PACKAGE.replace('.zip', '_manifest.json')
SCOPE = 'worker181_claimed_unadopted_all11_shared180_preserving_r3'
OLD = {
    'worker_version': '1.1.23.180',
    'package_sha256': '606be67dec33f214b39a6f0fd7a4b7f58a340ecb5b814b7f150321381f956ad2',
    'manifest_sha256': '6c7c0ee9afbe178b478845c4f3d33ece007aaf6f76a462cd2a39a06279521085',
    'manifest_identity_hash': '97cfb8166d688a8e6f9a9360214262d91866b723f5e099d4e5268f6291265963',
    'source_hash': '25b1f7594e73b5cbb9636f7188a2bde861f1458ba0342a1f36630e43ae6ee41a',
}
SOURCE_MANIFEST = 'b626ccc1eafa7e10d09dd5ca3e259d06052b1cf651e186f80d3d0bf5d4ab85d7'
SOURCE_REVIEW = '0afe6e249370ec6d0589d6b8b92934141871143ff802c37a10341eebf937a9ab'
BRANCH_SHA = '922dd133a1b5c010762315eb0de80c04ee45c447b8f12e645ca3d22b83a69979'
CLOSURE_SHA = '52f3c21cb9ac842ec88cea4c58f9e14a4833916ba8ca17a38fe400dc65fe2c41'
CHANGED = {'local_worker_client.py'}
SHARED180 = {
    'qf_freqtrade_candidate_health.py': '3d3d188505cb798fd65e8e4a8da1e15f6c23bd40dca0ad20293ee71a503ea07f',
    'qf_process_scope.py': '25827740b11bd9bf08c5fec0059569a714e4f84501f4ee7cc8bf03d0efd1c326',
    'qf_freqtrade_cost_consumer.py': '1f0d19d841fcc7f22732d1ddd5623a69824f288099f7403c91deb3a43d99da4d',
    'qf_freqtrade_core_maintenance.py': '340ca68310e91d8c1ce08e2178b371d6229c8fb1d4106be64d0cee6567afdc98',
}
R1_NO_GO_PACKAGE = '98280b54122b577e318d063ea8673423be16cb3603a34aaf7e370bed26f91136'
ADDED = {
    'qf_d_project_readonly_absence.py', 'qf_d_project_native_pages_absence.py',
    'qf_d_ft2026_8_unadopted_preflight_v3.py', 'qf_deterministic_preengine.py',
    'qf_d_project_observer.py', 'qf_d_resource_producer.py', 'qf_d_day_charge.py',
    'qf_d_project_allocation.py', 'qf_d_current_job_unavailable_v1.py', 'qf_d_owned_file_producer.py',
}
MANIFEST_CHANGED = {
    'worker_version', 'current_worker_version', 'manifest_id', 'generated_at',
    'package_hash', 'zip_sha256', 'package_size_bytes', 'source_hash', 'download_url', 'files',
    'worker181_claimed_preflight',
}

def need(ok, message):
    if not ok:
        raise ValueError(message)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + '\n').encode()

def semantic(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()

def relative(name):
    p = PurePosixPath(name)
    need(bool(name) and not p.is_absolute() and str(p) == name and
         '..' not in p.parts and '\\' not in name and ':' not in name, 'unsafe_member:' + name)
    return p

def ancestors(path):
    need(path.is_absolute() and '..' not in path.parts, 'absolute_plain_path_required')
    for parent in reversed(path.parents):
        if parent.exists() or parent.is_symlink():
            need(stat.S_ISDIR(parent.lstat().st_mode), 'ancestor_not_plain_directory:' + str(parent))

def read(path, digest=None):
    ancestors(path)
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1, 'not_plain_file:' + str(path))
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as source:
        opened = os.fstat(source.fileno())
        raw = source.read()
        after = os.fstat(source.fileno())
    key = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink)
    need(key(before) == key(opened) == key(after) == key(path.lstat()), 'read_identity_changed')
    need(digest is None or sha(raw) == digest, 'source_sha_mismatch:' + str(path))
    return raw

def create(path, raw):
    need(path.is_relative_to(HERE) and 'main-transport' not in path.relative_to(HERE).parts,
         'outside_builder_write_surface')
    ancestors(path)
    need(not path.exists() and not path.is_symlink(), 'create_only:' + str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    ancestors(path)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, 'wb') as target:
        target.write(raw)
        target.flush()
        os.fsync(target.fileno())

def methods(raw):
    cls = next(n for n in ast.parse(raw).body if isinstance(n, ast.ClassDef) and n.name == 'LocalWorker')
    return {n.name: n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

def insert_branch(raw, branch):
    need(sha(raw) == OLD['source_hash'] and sha(branch) == BRANCH_SHA, 'exact_source_and_branch_required')
    source = raw.decode()
    method = methods(raw)['execute_task']
    tries = [n for n in method.body if isinstance(n, ast.Try)]
    need(len(tries) == 1, 'one_dispatch_try_required')
    first = tries[0].body[0]
    need(isinstance(first, ast.Assign) and ast.unparse(first.targets[0]) == 'normalized_type',
         'normalized_type_first_assignment_required')
    lines = source.splitlines(keepends=True)
    need(lines[first.lineno - 1].strip() == 'normalized_type = str(task_type).lower().replace("-", "_")',
         'normalized_type_exact_anchor_required')
    addition = textwrap.indent(branch.decode(), ' ' * first.col_offset)
    lines.insert(first.end_lineno, addition)
    result = ''.join(lines)
    need(result.count('VERSION = "1.1.23.180"') == 1, 'unique_VERSION_required')
    result = result.replace('VERSION = "1.1.23.180"', 'VERSION = "1.1.23.181"', 1)
    need(result.replace(addition, '', 1).replace('VERSION = "1.1.23.181"',
         'VERSION = "1.1.23.180"', 1) == source, 'whole_source_reversal_failed')
    new_method = methods(result)['execute_task']
    new_try = next(n for n in new_method.body if isinstance(n, ast.Try))
    need(ast.dump(new_try.body[1], include_attributes=False) ==
         ast.dump(ast.parse(branch).body[0], include_attributes=False), 'branch_AST_changed')
    del new_try.body[1]
    need(ast.dump(new_method, include_attributes=False) == ast.dump(method, include_attributes=False),
         'legacy_method_changed')
    before, after = methods(raw), methods(result)
    need(before.keys() == after.keys() and all(ast.dump(before[n], include_attributes=False) ==
         ast.dump(after[n], include_attributes=False) for n in before if n != 'execute_task'),
         'unrelated_Worker_method_changed')
    return result.encode()

def compose(stamp):
    datetime.fromisoformat(stamp)
    source_manifest = read(SOURCE / 'MANIFEST.json', SOURCE_MANIFEST)
    source_rows = json.loads(source_manifest)
    need(len(source_rows) == 49 and sum(r['size_bytes'] for r in source_rows) == 629464, 'source_inventory_changed')
    carried = {}
    for row in source_rows:
        name = str(relative(row['path']))
        need(name not in carried, 'duplicate_source_member')
        raw = read(SOURCE / name, row['sha256'])
        need(len(raw) == row['size_bytes'], 'source_size_changed:' + name)
        if 'git_blob_sha1' in row:
            need(hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == row['git_blob_sha1'],
                 'source_gitblob_changed:' + name)
        carried[name] = raw
    review = json.loads(carried['review/SOURCE_REVIEW_SHARED_PRESERVING_R3.json'])
    need(sha(carried['review/SOURCE_REVIEW_SHARED_PRESERVING_R3.json']) == SOURCE_REVIEW and
         review['verdict'] == 'LIMITED_SOURCE_GO' and review['must_fix'] == [], 'source_review_not_GO')
    closure_raw = carried[META + 'INSTALL_CLOSURE.json']
    need(sha(closure_raw) == CLOSURE_SHA, 'closure_identity_changed')
    closure = json.loads(closure_raw)['members']
    need(len(closure) == len({r['install_path'] for r in closure}) == 33, 'closure_not33')
    oldzip = read(BASE / 'local-worker-client_windows_v1.1.23.180.zip', OLD['package_sha256'])
    oldraw = read(BASE / 'local-worker-client_windows_v1.1.23.180_manifest.json', OLD['manifest_sha256'])
    oldmeta = json.loads(oldraw)
    need(sha(semantic(oldmeta)) == OLD['manifest_identity_hash'], 'base_semantic_identity_changed')
    with zipfile.ZipFile(io.BytesIO(oldzip)) as z:
        infos = z.infolist()
        pins = {r['path']: r for r in oldmeta['files']}
        need(len(infos) == len({i.filename for i in infos}) == len(pins) == len(oldmeta['files']) == 113,
             'base_member_count_changed')
        before = {}
        for info in infos:
            name = str(relative(info.filename))
            need(not info.is_dir() and not stat.S_ISLNK(info.external_attr >> 16), 'zip_alias_or_directory')
            raw = z.read(name)
            need(len(raw) == pins[name]['size_bytes'] and sha(raw) == pins[name]['sha256'], 'base_member_changed:' + name)
            before[name] = raw
        need(set(before) == set(pins), 'base_inventory_mismatch')
        files = dict(before)
        mapping = []
        for row in closure:
            name = str(relative(row['install_path']))
            local = 'install/' + name
            raw = carried.get(local)
            origin = str(SOURCE / local)
            if raw is None:
                need(row.get('source') is None and row.get('bytes_held_locally') is False,
                     'missing_nonasset_member:' + name)
                raw = before[name]
                origin = str(BASE / 'local-worker-client_windows_v1.1.23.180.zip') + '::' + name
            need(len(raw) == row['size_bytes'] and sha(raw) == row['sha256'], 'closure_member_mismatch:' + name)
            files[name] = raw
            mapping.append({'member': name, 'original_source_name': row.get('source'), 'physical_source': origin,
                'sha256': sha(raw), 'size_bytes': len(raw),
                'action': 'ADD' if name not in before else 'REUSE' if before[name] == raw else 'REPLACE',
                'uncarried_asset_from_exact180_zip': local not in carried})
        need(sum(r['uncarried_asset_from_exact180_zip'] for r in mapping) == 4, 'four_assets_required')
        worker = insert_branch(before['local_worker_client.py'], carried[META + 'EXECUTE_TASK_INSERT_BRANCH.py'])
        files['local_worker_client.py'] = worker
        need(set(files) - set(before) == ADDED and not set(before) - set(files), 'unexpected_added_removed')
        need({n for n in before if before[n] != files[n]} == CHANGED, 'unexpected_replacement')
        need(len(files) == 123 and len(files) <= 256, 'member_limit')
        for name, digest in SHARED180.items():
            need(files[name] == before[name] and sha(files[name]) == digest,
                 'original180_shared_consumer_changed:' + name)
        need('qf_d_current_relevant_compute.py' not in files and
             'qf_d_ft2026_8_unadopted_preflight_v2.py' not in files,
             'rejected_R1_module_carried')
        preserve = json.loads(carried[META + 'ADOPTION_AND_REMAINING.json'])['exact_preserve']
        need(all(preserve[name] == SHARED180[name] for name in
                 ('qf_freqtrade_candidate_health.py', 'qf_process_scope.py')),
             'shared180_adoption_pins_mismatch')
        for name in CHANGED | ADDED:
            if name.endswith('.py'):
                compile(files[name], name, 'exec', dont_inherit=True)
        output = io.BytesIO()
        with zipfile.ZipFile(output, 'w') as target:
            target.comment = z.comment
            for info in infos:
                target.writestr(copy.copy(info), files[info.filename])
            for name in sorted(ADDED):
                info = zipfile.ZipInfo(name, infos[0].date_time)
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                target.writestr(info, files[name])
    package = output.getvalue()
    meta = copy.deepcopy(oldmeta)
    meta.update(worker_version='V1.1.23.181', current_worker_version='V1.1.23.181',
        manifest_id='local-worker-client_windows_v1_V1.1.23.181', generated_at=stamp,
        package_hash=sha(package), zip_sha256=sha(package), package_size_bytes=len(package), source_hash=sha(worker),
        download_url='https://47.239.19.85:18080/api/package/' + PACKAGE,
        files=[{'path': n, 'size_bytes': len(b), 'sha256': sha(b)} for n, b in sorted(files.items())],
        worker181_claimed_preflight={'scope': SCOPE, 'base_identity': OLD,
            'source_manifest_sha256': SOURCE_MANIFEST, 'source_review_sha256': SOURCE_REVIEW,
            'source_review_qualification': 'LIMITED_SOURCE_GO_NOT_NATIVE_OR_COMPOSITION_ACCEPTANCE',
            'install_closure_sha256': CLOSURE_SHA, 'branch_sha256': BRANCH_SHA,
            'fixed_config_sha256': sha(carried[META + 'FIXED_CONFIG.json']),
            'revision': 'shared180-preserving-r3', 'shared180_preserved_sha256': SHARED180,
            'superseded_R1_package_NO_GO': R1_NO_GO_PACKAGE,
            'entrypoint': 'LocalWorker.execute_task after normalized_type before all legacy selectors',
            'adopt': False, 'grant': False, 'engine': False, 'FT_switch': False,
            'Host_changes': False, 'config_changes': False, 'native_Windows_observed': False})
    need({k for k in set(meta) | set(oldmeta) if meta.get(k) != oldmeta.get(k)} == MANIFEST_CHANGED,
         'unexpected_manifest_change')
    rawmanifest, sem = encode(meta), semantic(meta)
    need(len(rawmanifest) <= 256 * 1024, 'runtime_manifest_read_bound')
    identity = {'worker_version': '1.1.23.181', 'scope': SCOPE, 'state': 'OFFLINE_CANDIDATE_COMPOSITION_REVIEW_PENDING',
        'package_sha256': sha(package), 'package_bytes': len(package), 'source_hash': sha(worker),
        'manifest_sha256': sha(rawmanifest), 'manifest_bytes': len(rawmanifest), 'manifest_identity_hash': sha(sem),
        'member_count': len(files), 'source_manifest_sha256': SOURCE_MANIFEST, 'source_review_sha256': SOURCE_REVIEW,
        'base_identity': OLD, 'revision': 'shared180-preserving-r3', 'superseded_R1_package_NO_GO': R1_NO_GO_PACKAGE, 'publication': False, 'dispatch': False, 'activation': 'NOT_OBSERVED_FOR_181',
        'native_Windows_executed': False, 'engine': False, 'grant': False, 'first_adopt': False}
    preservation = {'base_identity': OLD, 'base_members': 113, 'final_members': 123,
        'changed_members': sorted(CHANGED), 'added_members': sorted(ADDED), 'removed_members': [],
        'byte_identical_original_members': 112, 'Worker_method_count': len(methods(worker)),
        'only_execute_task_changed': True, 'whole_source_reversible_by_exact_branch_and_VERSION': True,
        'all_other_methods_and_Host_bytes_preserved': True, 'unchanged_manifest_fields_except': sorted(MANIFEST_CHANGED),
        'shared_helpers_cost_core_exact180_preserved': SHARED180,
        'R1_current_relevant_compute_not_installed': True,
        'members': [{'path': n, 'before_sha256': sha(before[n]) if n in before else None,
                    'after_sha256': sha(files[n]), 'unchanged': n in before and files[n] == before[n]} for n in sorted(files)]}
    fixed = json.loads(carried[META + 'FIXED_CONFIG.json'])
    ref = fixed['params_template']['D_readonly_bundle_ref']
    ref.update(package_hash=identity['package_sha256'], source_hash=identity['source_hash'],
               manifest_identity_hash=identity['manifest_identity_hash'], worker_version='1.1.23.181')
    fixed['qualification'] = 'RELEASE_BOUND_PARAMS_ONLY_NOT_TASK_CLAIM_ACTIVATION_OR_GRANT'
    fixed['actual_task_custody'] = 'Main original materializer supplies NEW actual task_id/claim_id/generation/lease only after native activation; not synthesized here'
    preimage = {'base_identity': OLD, 'base_zip': {'path': str(BASE / 'local-worker-client_windows_v1.1.23.180.zip'),
        'sha256': OLD['package_sha256'], 'reference_only_no_duplicate_zip': True},
        'raw_manifest': 'preimage/worker180-manifest.json',
        'changed_members': [{'path': n, 'preimage': 'preimage/' + n, 'sha256': sha(before[n]),
                             'size_bytes': len(before[n])} for n in sorted(CHANGED)],
        'recovery': 'Main original dual-lock/CAS publisher restore desired180 pair only against exact181 postimage; no Windows reverse activation claim or automatic retry',
        'no_native_state_migration': True}
    patch = ''.join(''.join(difflib.unified_diff(before[n].decode().splitlines(True), files[n].decode().splitlines(True),
        fromfile='actual180/' + n, tofile='prospective181/' + n)) for n in sorted(CHANGED))
    outputs = {PACKAGE: package, MANIFEST: rawmanifest, 'SEMANTIC_MANIFEST.json': sem,
        'BUILD_IDENTITY.json': encode(identity), 'PRESERVATION.json': encode(preservation),
        'INSTALL_MAP.json': encode(mapping), 'PREIMAGE_INDEX.json': encode(preimage),
        'FIXED_CONFIG_RELEASE_BOUND.json': encode(fixed), 'FROM_180.patch': patch.encode(),
        'BUILD_STAMP.json': encode({'generated_at': stamp}), 'preimage/worker180-manifest.json': oldraw}
    outputs.update({'preimage/' + n: before[n] for n in sorted(CHANGED)})
    outputs.update({'delta/' + n: files[n] for n in sorted(CHANGED | ADDED)})
    return outputs, files

def main():
    need(sys.argv[1:] in ([], ['--verify-only']), 'usage: build_release181.py [--verify-only]')
    if sys.argv[1:]:
        stamp = json.loads(read(HERE / 'BUILD_STAMP.json'))['generated_at']
        outputs, _ = compose(stamp)
        for name, raw in outputs.items():
            need(read(HERE / name) == raw, 'rebuild_mismatch:' + name)
        print(json.dumps({'verified_generated_files': len(outputs), 'write': False, 'package_sha256': sha(outputs[PACKAGE])}))
        return
    ancestors(HERE / 'build.lock')
    fd = os.open(HERE / 'build.lock', os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w'):
        stamp = datetime.now(timezone.utc).isoformat()
        outputs, files = compose(stamp)
        repeat, again = compose(stamp)
        need(outputs == repeat and files == again, 'nonreproducible_build')
        for name in outputs:
            ancestors(HERE / name)
            need(not (HERE / name).exists() and not (HERE / name).is_symlink(), 'existing_output:' + name)
        for name, raw in outputs.items():
            create(HERE / name, raw)
        print(outputs['BUILD_IDENTITY.json'].decode())

if __name__ == '__main__':
    main()

