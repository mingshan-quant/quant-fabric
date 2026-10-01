"""Two explicit old Hermes trees only. Main executes through guarded control.py."""
from __future__ import annotations

import ctypes
import datetime
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import types

sys.dont_write_bytecode = True
ROOT = Path('/opt/quant-fabric')
BATCH = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919'
HOT = ROOT / '06_services/hermes'
ARCHIVE = BATCH / 'hermes-upgrade/cold-archive'
RECEIVER = BATCH / 'cold-retirement'
OLD = {
    'hermes-agent-v0.21.0-20260902T003000+0800': '29112bef099274229cadff79cdff7bf7b99c4b77',
    'hermes-agent-v0.21.1-2237be355906-20260909': '2237be355906fbe6065ce1815711eee52b2d646e',
}
ACTIVE = 'hermes-agent-v0.21.3-345cd2b057a45-20260919'
ACTIVE_HEAD = '345cd2b057a452236de401d3534b8502a7465e8d'
ROLLBACK = 'hermes-agent-v0.21.2-939e45c91d75-20260912'
ROLLBACK_HEAD = '939e45c91d751fadd94dcd1b873ac3cb44846213'
PINS = {
    'MANIFEST.json': '2c99b9e24c36551c5f773c536d26df5609201abb041ab40d33aeaaffd3cbf672',
    'CUSTODY.json': 'fe61202a78822cbbe6a3a53743d7d7d2bd8c00cca215bb126105918bca9b0145',
    'ADOPTION.manifest.json': '6dd9e050942a076d1ddc9a5ccc1850e922190864c7e350b1e532cc881e5e544f',
    'common.py': 'eaab0350f2911ce2f3633ba86b50ea97558cbacdf4c35051f8772d28070128a7',
    'archive_index_check.py': '58e63b09aebd53ec100f9d93cc74dfe6de995667ab93d6f1f4a6577e3beb171b',
}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def stable(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def identity(path):
    s = Path(path).lstat()
    require(stat.S_ISDIR(s.st_mode), 'NOT_A_REAL_DIRECTORY:' + str(path))
    return [s.st_dev, s.st_ino, s.st_uid, stat.S_IMODE(s.st_mode)]


def file_pin(path):
    p = Path(path)
    require(p.is_file() and not p.is_symlink(), 'PIN_NOT_REGULAR:' + str(p))
    return digest(p)


def durable(path, value):
    """Immutable receipt; a torn file stops replay instead of overwriting history."""
    raw = (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    sync_dir(Path(path).parent)


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def private_dir(path):
    path.mkdir(mode=0o700, exist_ok=False)
    require(identity(path)[2:] == [os.geteuid(), 0o700], 'PRIVATE_DIRECTORY_OWNERSHIP')
    sync_dir(path.parent)


def rename_noreplace(source, destination):
    libc = ctypes.CDLL(None, use_errno=True)
    rename = libc.renameat2
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(source))


def remove_named_tree(quarantine, name, expected):
    require(name in OLD, 'DELETE_NAME_NOT_ALLOWLISTED')
    require(identity(quarantine)[2:] == [os.geteuid(), 0o700], 'QUARANTINE_NOT_PRIVATE')
    require(shutil.rmtree.avoids_symlink_attacks, 'FD_SAFE_RMTREE_REQUIRED')
    fd = os.open(quarantine, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        s = os.stat(name, dir_fd=fd, follow_symlinks=False)
        require(stat.S_ISDIR(s.st_mode) and [s.st_dev, s.st_ino, s.st_uid, stat.S_IMODE(s.st_mode)] == expected,
                'QUARANTINE_CHILD_CAS_FAILED')
        shutil.rmtree(name, dir_fd=fd)
        os.fsync(fd)
    finally:
        os.close(fd)


def helpers():
    out = []
    for name in ('common.py', 'archive_index_check.py'):
        require(file_pin(ARCHIVE / name) == PINS[name], 'HELPER_HASH_MISMATCH')
        module = types.ModuleType(name[:-3])
        exec(compile((ARCHIVE / name).read_bytes(), str(ARCHIVE / name), 'exec'), module.__dict__)
        out.append(module)
    return out


def footprint(path):
    total, seen = 0, set()
    for parent, dirs, files in os.walk(path, followlinks=False):
        for p in [Path(parent)] + [Path(parent) / n for n in files] + [Path(parent) / n for n in dirs if (Path(parent) / n).is_symlink()]:
            s = p.lstat()
            if (s.st_dev, s.st_ino) not in seen:
                total += s.st_blocks * 512
                seen.add((s.st_dev, s.st_ino))
    return total


def space():
    s = os.statvfs(HOT)
    return {'available_bytes': s.f_bavail * s.f_frsize, 'free_bytes': s.f_bfree * s.f_frsize,
            'free_inodes': s.f_favail, 'archive_and_proof_allocated_bytes': footprint(ARCHIVE),
            'retirement_receipts_allocated_bytes': footprint(RECEIVER)}


def guard(common):
    import tomllib
    link = HOT / 'hermes-agent'
    require(link.is_symlink() and link.resolve() == HOT / ACTIVE, 'ACTIVE_LINK_DRIFT')
    heads = {}
    for name, expected, version in ((ACTIVE, ACTIVE_HEAD, '0.21.3'), (ROLLBACK, ROLLBACK_HEAD, '0.21.2')):
        path = HOT / name
        identity(path)
        require(common.git(path, 'rev-parse', 'HEAD') == expected, 'RETAINED_HEAD_DRIFT')
        require(tomllib.loads((path / 'pyproject.toml').read_text())['project']['version'] == version, 'RETAINED_VERSION_DRIFT')
        heads[name] = {'head': expected, 'directory': identity(path), 'pyproject': file_pin(path / 'pyproject.toml')}
    python = HOT / ROLLBACK / 'venv/bin/python'
    require(os.access(python, os.X_OK), 'ROLLBACK_NOT_EXECUTABLE')
    smoke = subprocess.check_output([str(python), '-I', '-B', '-c',
        'import sys,sqlite3;print(sys.version.split()[0],sqlite3.sqlite_version)'], text=True, timeout=20).strip()
    pointer = ROOT / '00_root_seed/current_root_package.json'
    root = read(pointer)
    require(file_pin(root['path']) == root['sha256'], 'ROOT_PACKAGE_MISMATCH')
    require(file_pin(pointer) == 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
            and root['sha256'] == '30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619', 'MISSION_ROOT_DRIFT')
    tx = BATCH / 'hermes-upgrade/main-upgrade-attempt1'
    state = read(tx / 'state.json')
    require(state['phase'] == 'CODE_SWITCHED_HELD_NOT_RELEASED', 'CURRENT_ROLLBACK_PHASE_DRIFT')
    require(state['old'] == str(HOT / ROLLBACK) and state['new'] == str(HOT / ACTIVE), 'CURRENT_ROLLBACK_TARGET_DRIFT')
    require(file_pin(tx / 'preimage/manifest.private.json') == state['preimage_sha256'], 'PRIVATE_PREIMAGE_MANIFEST_DRIFT')
    cutover = BATCH / 'hermes-upgrade/main-cutover-attempt1'
    require(read(cutover / 'receipt.json')['phase'] == 'complete' and (cutover / 'exit').read_text().strip() == '0', 'CUTOVER_NOT_COMPLETE')
    services = subprocess.check_output(['systemctl', 'show', 'hermes-gateway-cloud-hub.service',
        'cloud-hub-api.service', 'cloud-hub-api-tls.service', '-p', 'Id', '-p', 'ActiveState',
        '-p', 'MainPID', '-p', 'NRestarts'], text=True, timeout=20)
    require(services.count('ActiveState=active') == 3, 'SERVICES_NOT_ACTIVE')
    return {'pointer_sha256': file_pin(pointer), 'root_sha256': root['sha256'],
            'active_link': os.readlink(link), 'retained_runtimes': heads, 'rollback_smoke': smoke,
            'shared_python': str(python.resolve()), 'shared_python_sha256': file_pin(python.resolve()),
            'private_preimage_metadata': common.inventory(tx / 'preimage')['aggregate_sha256'],
            'private_preimage_directory': identity(tx / 'preimage'),
            'private_preimage_manifest': state['preimage_sha256'], 'transaction_sha256': file_pin(tx / 'state.json'),
            'cutover_receipt_sha256': file_pin(cutover / 'receipt.json'), 'services': services}


def assets(common, check_index, full=True):
    pins = {str(ARCHIVE / name): file_pin(ARCHIVE / name) for name in PINS}
    require(all(pins[str(ARCHIVE / name)] == sha for name, sha in PINS.items()), 'ARCHIVE_SEAL_DRIFT')
    for manifest in (read(ARCHIVE / 'MANIFEST.json'), read(ARCHIVE / 'ADOPTION.manifest.json')['files']):
        for rel, row in manifest.items():
            path = ARCHIVE / rel
            require(path.resolve().is_relative_to(ARCHIVE) and '..' not in Path(rel).parts, 'ARCHIVE_MANIFEST_PATH')
            require(file_pin(path) == row['sha256'], 'ARCHIVE_PROOF_DRIFT:' + rel)
            pins[str(path)] = row['sha256']
    cases = {}
    for name, head in OLD.items():
        case = ARCHIVE / name
        custody, result = read(case / 'custody.json'), read(case / 'result.json')
        require(custody['original_path'] == str(HOT / name) and custody['source_commit'] == head, 'CUSTODY_SOURCE_IDENTITY')
        require(custody['archive_path'] == str(case / 'release.tar.gz') and custody['source_index_path'] == str(case / 'source-index.private.json.gz'), 'CUSTODY_ARCHIVE_PATH')
        require(result['status'] == 'PASS_CLEANED' and result['restored_tree_same_hash'] is True
                and result['tar_source_and_restored_compare'] is True, 'RESTORE_EVIDENCE_NOT_PASS')
        require(result['native']['status'] == 'SYNTHETIC_RESTORED_RUNTIME_PASS'
                and result['native']['sha'] == head and result['source_before_after_final_hash'] == custody['source_tree_aggregate_sha256'], 'NATIVE_RESTORE_IDENTITY')
        require(result['custody_sha256'] == file_pin(case / 'custody.json'), 'CUSTODY_RESULT_BINDING')
        require(file_pin(custody['source_index_path']) == custody['source_index_sha256'], 'FULL_INDEX_HASH_MISMATCH')
        with gzip.open(custody['source_index_path'], 'rb') as stream:
            raw = stream.read(64 * 1024**2 + 1)
        require(len(raw) <= 64 * 1024**2, 'FULL_INDEX_SIZE_BOUND')
        index = json.loads(raw)
        require(stable(index['rows']) == index['aggregate_sha256'] == custody['source_tree_aggregate_sha256'], 'FULL_INDEX_AGGREGATE')
        if full:
            require(file_pin(custody['archive_path']) == custody['sha256'], 'ARCHIVE_HASH_MISMATCH')
            require(check_index.check(custody['archive_path'], name)['members'] == len(index['rows']), 'ARCHIVE_INDEX_COUNT')
        for row in custody['historical_consumers']:
            require(file_pin(row['path']) == row['sha256'], 'HISTORICAL_CONSUMER_CHANGED')
            pins[row['path']] = row['sha256']
        for key, sha in ((custody['archive_path'], custody['sha256']), (custody['source_index_path'], custody['source_index_sha256'])):
            s = Path(key).lstat()
            cases.setdefault(name, {})[key] = {'sha256': sha, 'stat': [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]}
        cases[name].update(custody=custody, entries=len(index['rows']))
    return {'pins': pins, 'cases': cases}


def no_mounts(paths):
    raw = Path('/proc/self/mountinfo').read_text()
    require(len(raw) < 2 * 1024**2, 'MOUNT_TABLE_BOUND')
    for line in raw.splitlines():
        mount = Path(re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), line.split()[4]))
        require(not any(mount == p or mount.is_relative_to(p) for p in paths), 'SOURCE_OR_QUARANTINE_MOUNT')


def source_equal(common, path, name, expected):
    require(identity(path) == expected['identity'], 'SOURCE_DIRECTORY_CAS_FAILED')
    require(common.git(path, 'rev-parse', 'HEAD') == OLD[name], 'OLD_HEAD_MISMATCH')
    require(common.inventory(path, content=True)['aggregate_sha256'] == expected['aggregate_sha256'], 'SOURCE_FULL_CONTENT_CHANGED')


def consumer_proofs(common, scope, quarantine=None):
    out = {}
    for name in OLD:
        targets = [name] + ([str(quarantine.relative_to(HOT) / name)] if quarantine else [])
        for target in targets:
            proof = common.consumers(scope, target)
            require(proof['clear'], 'CONSUMER_OR_UNKNOWN:' + target)
            out[target] = proof
    return out


def prepare(operation, supports):
    require(os.geteuid() == 0 and sys.platform == 'linux', 'ROOT_LINUX_REQUIRED')
    require(re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}', operation), 'OPERATION_ID_INVALID')
    common, check_index = helpers()
    require(supports and all(Path(p).resolve().is_relative_to(BATCH / 'independent-review-02') for p in supports), 'EXISTING_REVIEW_SUPPORT_REQUIRED')
    evidence = assets(common, check_index)
    scope = read(ARCHIVE / 'scope.json')
    before = guard(common)
    no_mounts([HOT / name for name in OLD])
    proof = consumer_proofs(common, scope)
    sources = {}
    for name in OLD:
        row = {'identity': identity(HOT / name), 'aggregate_sha256': evidence['cases'][name]['custody']['source_tree_aggregate_sha256']}
        source_equal(common, HOT / name, name, row)
        sources[name] = row
    require(guard(common) == before, 'GUARD_CHANGED_DURING_PREPARE')
    return {'schema': 'two_hermes_tree_retirement_plan_v1', 'operation': operation,
            'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'hot': str(HOT), 'receiver': str(RECEIVER), 'quarantine': str(HOT / ('.cold-retirement-' + operation)),
            'sources': sources, 'guard': before, 'assets': evidence,
            'review_support': {p: file_pin(p) for p in supports}, 'consumers': proof,
            'space': space(), 'adoption_kind': 'MAIN_CUSTODY_ADOPTION_NOT_INDEPENDENT_ACCEPTANCE',
            'historical_recovery_entrypoints': [
                str(ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade/LIVE_CUTOVER_REPORT.md') + ':103',
                str(ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade/live-duplicate-archive-reference.json'),
                str(ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/integrated-20260912/hermes-upgrade/INTEGRATION.md') + ':82']}


def execute(plan, common, check_index, *, authorized=False):
    require(authorized, 'MAIN_EXPLICIT_EXECUTION_AUTHORIZATION_REQUIRED')
    require(set(plan['sources']) == set(OLD), 'EXACT_TWO_SOURCES_REQUIRED')
    require(re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}', plan['operation']), 'OPERATION_ID_INVALID')
    quarantine = HOT / ('.cold-retirement-' + plan['operation'])
    require(plan['hot'] == str(HOT) and plan['receiver'] == str(RECEIVER)
            and plan['quarantine'] == str(quarantine), 'PLAN_PATH_MISMATCH')
    require(HOT.resolve() == HOT and RECEIVER.parent.resolve() == RECEIVER.parent, 'PARENT_PATH_ALIAS')
    require(not RECEIVER.is_symlink(), 'RECEIVER_SYMLINK')
    if not RECEIVER.exists():
        private_dir(RECEIVER)
    fd = os.open(RECEIVER, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        s = os.fstat(fd)
        require(s.st_uid == os.geteuid() and stat.S_IMODE(s.st_mode) in (0o700, 0o755), 'RECEIVER_OWNER_OR_MODE')
        if stat.S_IMODE(s.st_mode) == 0o755:
            os.fchmod(fd, 0o700)
            os.fsync(fd)
        require(identity(RECEIVER)[:2] == [s.st_dev, s.st_ino], 'RECEIVER_INODE_CHANGED')
    finally:
        os.close(fd)
    require(identity(RECEIVER)[2:] == [os.geteuid(), 0o700], 'RECEIVER_NOT_PRIVATE')
    lock = os.open(RECEIVER / 'retirement.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return locked_execute(plan, common, check_index, quarantine)
    finally:
        os.close(lock)


def locked_execute(plan, common, check_index, quarantine):
    run = RECEIVER / plan['operation']
    plan_sha = stable(plan)
    if run.exists():
        require(identity(run)[2:] == [os.geteuid(), 0o700], 'RUN_NOT_PRIVATE')
        require((run / 'COMPLETE.json').is_file(), 'INCOMPLETE_REQUIRES_MAIN_RECONCILIATION:' + str(run))
        result = read(run / 'COMPLETE.json')
        require(result['plan_sha256'] == plan_sha, 'REPLAY_PLAN_MISMATCH')
        require(all(not os.path.lexists(HOT / n) and not os.path.lexists(quarantine / n) for n in OLD), 'REPLAY_SOURCE_REAPPEARED')
        require(guard(common) == plan['guard'], 'REPLAY_RETAINED_GUARD_DRIFT')
        return {'status': 'ALREADY_RETIRED_NO_DELETE', 'receipt': str(run / 'COMPLETE.json')}
    require(not os.path.lexists(quarantine), 'QUARANTINE_ALREADY_EXISTS')
    private_dir(run)
    phase = 'admission'
    step = 0
    def event(kind, payload):
        nonlocal step
        step += 1
        durable(run / ('%02d-%s.json' % (step, kind)),
                {'recorded_at': datetime.datetime.now(datetime.timezone.utc).isoformat(), **payload})
    try:
        require(guard(common) == plan['guard'], 'RETAINED_GUARD_DRIFT')
        require(assets(common, check_index) == plan['assets'], 'ARCHIVE_OR_HISTORY_DRIFT')
        require(all(file_pin(p) == h for p, h in plan['review_support'].items()), 'REVIEW_SUPPORT_DRIFT')
        scope = read(ARCHIVE / 'scope.json')
        no_mounts([HOT / n for n in OLD])
        for name, expected in plan['sources'].items():
            source_equal(common, HOT / name, name, expected)
        proofs = consumer_proofs(common, scope)
        before = space()
        durable(run / 'PURGE.json', {'plan_sha256': plan_sha, 'plan': plan,
            'recorded_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'classification': 'REDUNDANT_OLD_HOT_RUNTIME_WITH_COMPLETE_COLD_ARCHIVE',
            'reason': 'Only the two allowlisted old hot runtime trees: full archive and index verified, actual isolated restore evidence retained, fresh current consumers clear. No unique history, private state, current runtime or current rollback is deleted.',
            'action': 'RENAME_TWO_EXACT_SOURCES_THEN_DELETE_ONLY_NAMED_QUARANTINE_CHILDREN',
            'recovery': 'Before DELETE_STARTED: verify full index then Main-only no-replace rename back. After DELETE_STARTED: possible partial tree; use existing custody archive and separately authorized restore. Never replay a private database.'})
        durable(run / 'MAIN-CUSTODY-ADOPTION.json', {'adopted_by': 'Main', 'kind': plan['adoption_kind'],
            'recorded_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'plan_sha256': plan_sha, 'custody_sha256': PINS['CUSTODY.json'],
            'custody_path': str(ARCHIVE / 'CUSTODY.json'), 'review_support': plan['review_support'],
            'historical_recovery_entrypoints': plan['historical_recovery_entrypoints'],
            'independent_acceptance_granted': False})
        event('ADMITTED', {'before': before, 'consumers': proofs})
        private_dir(quarantine)
        q_identity = identity(quarantine)
        for name, expected in plan['sources'].items():
            phase = 'rename:' + name
            require(guard(common) == plan['guard'], 'GUARD_BEFORE_RENAME')
            require(identity(HOT / name) == expected['identity'], 'SOURCE_CAS_BEFORE_RENAME')
            event('RENAME_STARTED', {'source': str(HOT / name), 'destination': str(quarantine / name), 'identity': expected['identity']})
            rename_noreplace(HOT / name, quarantine / name)
            sync_dir(HOT)
            sync_dir(quarantine)
            require(identity(quarantine / name) == expected['identity'], 'RENAMED_IDENTITY_MISMATCH')
            event('RENAMED', {'name': name, 'identity': expected['identity']})
        for name, expected in plan['sources'].items():
            phase = 'pre-delete:' + name
            require(identity(quarantine) == q_identity, 'QUARANTINE_REPLACED')
            no_mounts([HOT / n for n in OLD] + [quarantine])
            source_equal(common, quarantine / name, name, expected)
            require(guard(common) == plan['guard'], 'GUARD_BEFORE_DELETE')
            require(assets(common, check_index, full=False) == plan['assets'], 'ARCHIVE_CHANGED_BEFORE_DELETE')
            proofs = consumer_proofs(common, scope, quarantine)
            require(all(not os.path.lexists(HOT / n) for n in OLD), 'ORIGINAL_REAPPEARED_BEFORE_DELETE')
            event('DELETE_STARTED', {'name': name, 'identity': expected['identity'], 'consumers': proofs})
            phase = 'delete:' + name
            remove_named_tree(quarantine, name, expected['identity'])
            require(not os.path.lexists(quarantine / name) and not os.path.lexists(HOT / name), 'SOURCE_NOT_ABSENT')
            event('DELETED', {'name': name, 'space': space()})
        phase = 'post-verification'
        require(guard(common) == plan['guard'], 'GUARD_AFTER_DELETE')
        require(assets(common, check_index, full=False) == plan['assets'], 'ARCHIVE_CHANGED_AFTER_DELETE')
        proofs = consumer_proofs(common, scope, quarantine)
        after = space()
        result = {'status': 'TWO_OLD_TREES_RETIRED_NOT_INDEPENDENT_ACCEPTANCE', 'plan_sha256': plan_sha,
            'before': before, 'after': after, 'observed_available_delta_bytes': after['available_bytes'] - before['available_bytes'],
            'accounting_caveat': 'statvfs delta includes concurrent writers; not attributable net savings. Never use the 1.6GB du sum as exclusive reclamation.',
            'source_absent': {name: not os.path.lexists(HOT / name) and not os.path.lexists(quarantine / name) for name in OLD},
            'root_services_active_rollback_private_preimage_unchanged': True, 'historical_hashes_unchanged': True,
            'archive_and_full_index_retained': True, 'quarantine_retained_empty': str(quarantine), 'consumers': proofs}
        durable(run / 'COMPLETE.json', result)
        return {**result, 'post_receipt_space': space()}
    except BaseException as exc:
        durable(run / 'FAILURE.json', {'phase': phase, 'error_type': type(exc).__name__, 'error': str(exc),
            'quarantine': str(quarantine), 'run': str(run), 'plan_sha256': plan_sha,
            'sources': {name: {'original_exists': os.path.lexists(HOT / name), 'quarantine_exists': os.path.lexists(quarantine / name)} for name in OLD},
            'retry': 'STOP; no automatic resume or deletion. Main reconciles immutable events and existing custody.'})
        raise
