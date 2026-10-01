"""Bounded Hub package CAS126->127. No task creation or Worker activation."""
import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import zipfile
NAME = 'local-worker-client_windows_v1'
ARCHIVE = NAME + '.zip'
MANIFEST = NAME + '_manifest.json'
CLIENT = 'local_worker_client.py'
LOCK = '.worker_package_publication.lock'
ROOT_POINTER = '00_root_seed/current_root_package.json'
RECEIPT_SHA = 'b3abd33ffd28cbd296ad75a32a9d37af9cb879c0dda09e81c2d58895c9df0680'
PINS = {126: {'archive': 'a045705848bb4250de8e72674e15e8b3fcb6b274861f514b4747e5eff83853fc', 'manifest': 'd496a3ae47acd6684902a5f019e0475a34c32b1415116a69edf90981e273dd9d', 'source': 'da6e0f4592758acc5d9412d751b3d265a4c6e62890bf9c800595b0d90d297dbc'}, 127: {'archive': '5eea60233463ef23d4956d18811b5971d15a9b60704ec5cc0ad45f9e9b7e8c06', 'manifest': '8a5676ddd0ca6fa2afb8adbe71bf462ad2693f51619ea6ffe319bfe73ea5f34c', 'source': '68a69138905689e2f034240d20336f24e3be31e204b0bde2d7790d052d00d2fe'}}

class Refused(RuntimeError):
    pass

def require(condition, code):
    if not condition:
        raise Refused(code)

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')

def regular(path):
    require(stat.S_ISREG(path.lstat().st_mode), 'not_regular:' + path.name)
    return path.read_bytes()

def directory(path):
    require(stat.S_ISDIR(path.lstat().st_mode), 'not_directory:' + path.name)

def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

def atomic(path, raw, mode=420, temp_dir=None):
    temp_dir = temp_dir or path.parent
    fd, temp = tempfile.mkstemp(prefix='.v127-', dir=temp_dir)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(raw)
            os.fchmod(handle.fileno(), mode)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
        sync_dir(path.parent)
        if temp_dir != path.parent:
            sync_dir(temp_dir)
    finally:
        Path(temp).unlink(missing_ok=True)

@dataclass
class Release:
    archive: bytes
    manifest: bytes
    members: dict
    version: int

    def files(self):
        return {**{NAME + '/' + n: b for n, b in self.members.items()}, ARCHIVE: self.archive, MANIFEST: self.manifest}

def decode_release(archive, manifest, version, pins):
    require(digest(archive) == pins['archive'], 'archive_CAS')
    require(digest(manifest) == pins['manifest'], 'manifest_CAS')
    data = json.loads(manifest)
    require(data.get('worker_version') == f'V1.1.23.{version}', 'version_CAS')
    require(data.get('package_hash') == data.get('zip_sha256') == pins['archive'], 'manifest_archive_identity')
    require(data.get('source_hash') == pins['source'], 'manifest_source_identity')
    expected = {}
    for row in data['files']:
        name = row['path']
        require(isinstance(name, str) and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]*', name), 'unsafe_member')
        require(name.casefold() not in {n.casefold() for n in expected}, 'duplicate_manifest_member')
        expected[name] = row['sha256']
    with zipfile.ZipFile(io.BytesIO(archive)) as stream:
        entries = stream.infolist()
        require(len(entries) == len(expected) <= 64, 'member_count')
        require(len({e.filename.casefold() for e in entries}) == len(entries), 'duplicate_zip_member')
        require({e.filename for e in entries} == set(expected), 'member_set')
        require(sum((e.file_size for e in entries)) <= 16 * 1024 * 1024, 'expanded_size')
        members = {}
        for entry in entries:
            kind = stat.S_IFMT(entry.external_attr >> 16)
            require(not entry.is_dir() and kind in (0, stat.S_IFREG), 'non_regular_zip_member')
            raw = stream.read(entry)
            require(digest(raw) == expected[entry.filename], 'member_hash:' + entry.filename)
            if entry.filename.endswith('.py'):
                compile(raw, entry.filename, 'exec')
            members[entry.filename] = raw
    require(digest(members[CLIENT]) == pins['source'], 'client_CAS')
    return Release(archive, manifest, members, version)

def staged_release(stage):
    directory(stage)
    receipt_raw = regular(stage / 'CAS_RECEIPT.json')
    require(digest(receipt_raw) == RECEIPT_SHA, 'frozen_receipt_CAS')
    receipt = json.loads(receipt_raw)
    for key, field in (('source', 'source_sha256'), ('archive', 'package_sha256'), ('manifest', 'manifest_sha256')):
        require(receipt[field] == PINS[127][key], 'receipt_binding')
    release = decode_release(regular(stage / (NAME + '_v127.zip')), regular(stage / (NAME + '_v127_manifest.json')), 127, PINS[127])
    require(digest(encoded(json.loads(release.manifest))) == receipt['manifest_identity_sha256'], 'manifest_identity_CAS')
    require(len(release.members) == receipt['package_members'] == 28, 'receipt_member_count')
    for name, raw in release.members.items():
        require(regular(stage / name) == raw, 'staged_source_zip_mismatch:' + name)
    return release

def current_release(packages, version):
    release = decode_release(regular(packages / ARCHIVE), regular(packages / MANIFEST), version, PINS[version])
    verify_tree(packages, release)
    return release

def verify_tree(packages, release):
    directory(packages / NAME)
    require({p.name for p in (packages / NAME).iterdir()} == set(release.members), 'source_inventory_mismatch')
    for relative, raw in release.files().items():
        require(regular(packages / relative) == raw, 'source_zip_manifest_mismatch:' + relative)

def check_root(root, expected):
    require(re.fullmatch('[0-9a-f]{64}', expected or ''), 'expected_root_pin_required')
    directory(root / '00_root_seed')
    require(digest(regular(root / ROOT_POINTER)) == expected, 'current_root_changed')

@contextmanager
def publication_lock(packages):
    fd = os.open(packages / LOCK, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        require(stat.S_ISREG(os.fstat(fd).st_mode), 'invalid_lock')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)

def native_gate(root, rollback_manifest=None):
    sys.path.insert(0, str(root / '10_scripts'))
    from worker_dispatch_gate import evaluate_worker_dispatch, _load_snapshots
    kwargs = {}
    if rollback_manifest is not None:
        require(digest(rollback_manifest) == PINS[126]['manifest'], 'rollback_gate_manifest_CAS')
        snapshots, _, hashes, errors = _load_snapshots(root)
        require(not errors, 'rollback_gate_unreadable_sources')
        require(hashes.get('manifest') in (PINS[126]['manifest'], PINS[127]['manifest']), 'rollback_gate_current_manifest_CAS')
        snapshots = {**snapshots, 'manifest': json.loads(rollback_manifest)}
        kwargs['snapshots'] = snapshots
    return evaluate_worker_dispatch('local-01', root=root, require_idle=True, task_risk_class='PACKAGE_ATTESTATION', task_type='worker_package_attestation', **kwargs)

def idle(root, gate, rollback_manifest=None):
    result = gate() if gate else native_gate(root, rollback_manifest)
    require(result.get('dispatch_eligible') is True, 'worker_not_idle_eligible')

def inventory(packages, release):
    return {p: {'sha256': digest(b), 'mode': stat.S_IMODE((packages / p).lstat().st_mode)} for p, b in release.files().items()}

def save_preimage(state, packages, old, new, root, root_sha):
    state.mkdir(parents=True, exist_ok=True)
    directory(state)
    sync_dir(state.parent)
    pre = state / 'preimage126'
    if not pre.exists():
        temp = Path(tempfile.mkdtemp(prefix='.preparing-', dir=state))
        (temp / NAME).mkdir()
        for relative, raw in old.files().items():
            atomic(temp / relative, raw, stat.S_IMODE((packages / relative).lstat().st_mode))
        sync_dir(temp)
        os.rename(temp, pre)
        sync_dir(state)
    verify_tree(pre, old)
    require(inventory(pre, old) == inventory(packages, old), 'preimage_mode_mismatch')
    for name, raw in (('target127.zip', new.archive), ('target127_manifest.json', new.manifest)):
        path = state / name
        if path.exists() or path.is_symlink():
            require(regular(path) == raw, 'retained_target_CAS')
        else:
            atomic(path, raw)
    claim = {'schema_version': 'worker_package_publication_cas_v1', 'root': str(root), 'root_sha256': root_sha, 'from': PINS[126], 'to': PINS[127], 'candidate_receipt_sha256': RECEIPT_SHA, 'preimage': inventory(pre, old)}
    atomic(state / 'transaction.json', encoded(claim))
    return (claim, old)

def load_preimage(state, root, root_sha):
    directory(state)
    claim = json.loads(regular(state / 'transaction.json'))
    require(claim.get('root') == str(root) and claim.get('root_sha256') == root_sha, 'transaction_root_binding')
    require(claim.get('from') == PINS[126] and claim.get('to') == PINS[127] and (claim.get('candidate_receipt_sha256') == RECEIPT_SHA), 'transaction_release_binding')
    directory(state / 'preimage126')
    old = current_release(state / 'preimage126', 126)
    require(inventory(state / 'preimage126', old) == claim['preimage'], 'preimage_inventory_CAS')
    return (claim, old)

def mixed_check(packages, old, new, claim):
    directory(packages / NAME)
    before, after = (old.files(), new.files())
    names = {p.name for p in (packages / NAME).iterdir()}
    require(set(old.members) <= names <= set(new.members), 'foreign_inventory')
    for relative in after:
        path = packages / relative
        if not path.exists() and (not path.is_symlink()):
            require(relative not in before, 'missing_preimage_member')
            continue
        raw = regular(path)
        require(raw in (before.get(relative), after[relative]), 'foreign_bytes:' + relative)
        expected_mode = claim['preimage'].get(relative, {}).get('mode', 420)
        require(stat.S_IMODE(path.lstat().st_mode) == expected_mode, 'foreign_mode:' + relative)

def write_transition(packages, old, new, claim, root, root_sha, state, rollback=False, event=None):
    require(state.stat().st_dev == packages.stat().st_dev, 'transaction_must_share_package_filesystem')
    before, after = (old.files(), new.files())
    target = before if rollback else after
    order = [NAME + '/' + n for n in sorted(new.members)] + [ARCHIVE, MANIFEST]
    for relative in order:
        check_root(root, root_sha)
        mixed_check(packages, old, new, claim)
        path = packages / relative
        wanted = target.get(relative)
        if wanted is None:
            if path.exists():
                path.unlink()
                sync_dir(path.parent)
        elif not path.exists() or regular(path) != wanted:
            atomic(path, wanted, claim['preimage'].get(relative, {}).get('mode', 420), temp_dir=state)
        if event:
            event(relative)
    verify_tree(packages, old if rollback else new)
    check_root(root, root_sha)
    if rollback:
        require(inventory(packages, old) == claim['preimage'], 'rollback_mode_postcondition')

def record(state, status, root_sha):
    transaction = regular(state / 'transaction.json')
    result = {'status': status, 'current_root_sha256': root_sha, 'package_pins': PINS[126 if 'ROLL' in status else 127], 'candidate_receipt_sha256': RECEIPT_SHA, 'transaction_sha256': digest(transaction), 'preimage_inventory_sha256': digest(encoded(json.loads(transaction)['preimage'])), 'worker_activation': 'NOT_PERFORMED', 'task_created': False, 'formal_acceptance': False, 'economic_acceptance': False}
    raw = encoded(result)
    path = state / 'result.json'
    if not path.exists() or regular(path) != raw:
        atomic(path, raw)
    return result

def operate(root, stage, state, root_sha, action='dry-run', gate=None, event=None):
    new = staged_release(stage) if action != 'rollback' else None
    if action == 'validate-stage':
        return {'status': 'FROZEN_127_VALIDATED_NOT_PUBLISHED', 'members': len(new.members), 'pins': PINS[127], 'candidate_receipt_sha256': RECEIPT_SHA}
    require(action in {'dry-run', 'publish', 'rollback'}, 'invalid_action')
    directory(root)
    root = root.resolve()
    packages = root / '11_packages'
    directory(packages)
    require(not state.is_symlink(), 'state_symlink')
    state = state.resolve()
    require(not state.is_relative_to(packages) and (not state.is_relative_to(stage.resolve())), 'state_overlaps_publication_or_stage')
    with publication_lock(packages):
        check_root(root, root_sha)
        claim = old = None
        if (state / 'transaction.json').exists():
            claim, old = load_preimage(state, root, root_sha)
        if action == 'rollback':
            require(claim is not None, 'rollback_requires_preimage')
            new = decode_release(regular(state / 'target127.zip'), regular(state / 'target127_manifest.json'), 127, PINS[127])
            mixed_check(packages, old, new, claim)
            idle(root, gate, old.manifest)
            write_transition(packages, old, new, claim, root, root_sha, state, rollback=True, event=event)
            return record(state, 'ROLLED_BACK_126_VERIFIED', root_sha)
        try:
            current_release(packages, 127)
            check_root(root, root_sha)
        except (Refused, FileNotFoundError):
            pass
        else:
            require(claim is not None, '127_without_126_preimage')
            mixed_check(packages, old, new, claim)
            if action == 'dry-run':
                return {'status': 'DRY_RUN_ALREADY_127', 'writes': False}
            return record(state, 'PUBLISHED_127_ACTIVATION_PENDING', root_sha)
        current = current_release(packages, 126)
        require(set(new.members) == set(current.members) and {n for n in current.members if current.members[n] != new.members[n]} == {CLIENT, 'deepseek_harness_canary.py', 'qf_research_profile_guard.mjs'}, 'unexpected_member_change')
        idle(root, gate)
        if action == 'dry-run':
            check_root(root, root_sha)
            return {'status': 'DRY_RUN_CAS126_TO127_VALID', 'writes': False, 'base_members': len(current.members), 'target_members': len(new.members), 'added_members': sorted(set(new.members) - set(current.members)), 'current_root_sha256': root_sha, 'idle_gate': 'ELIGIBLE_UNDER_PUBLICATION_LOCK'}
        if claim is None:
            claim, old = save_preimage(state, packages, current, new, root, root_sha)
        require(inventory(packages, current) == claim['preimage'], 'current_preimage_mismatch')
        idle(root, gate)
        try:
            write_transition(packages, old, new, claim, root, root_sha, state, event=event)
        except Exception:
            idle(root, gate, old.manifest)
            write_transition(packages, old, new, claim, root, root_sha, state, rollback=True)
            record(state, 'ROLLED_BACK_126_AFTER_PUBLICATION_FAILURE', root_sha)
            raise
        return record(state, 'PUBLISHED_127_ACTIVATION_PENDING', root_sha)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', choices=['validate-stage', 'dry-run', 'publish', 'rollback'], default='dry-run')
    parser.add_argument('--root', type=Path, default=Path('/opt/quant-fabric'))
    parser.add_argument('--stage', type=Path, required=True)
    parser.add_argument('--state-dir', type=Path, default=Path(__file__).resolve().parent / 'transaction-126-to-127')
    parser.add_argument('--expected-root-sha256', default='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d')
    args = parser.parse_args()
    require(args.expected_root_sha256 == 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d', 'root_scope_pin_mismatch')
    try:
        result = operate(args.root, args.stage, args.state_dir, args.expected_root_sha256, args.action)
    except Exception as exc:
        print(json.dumps({'status': 'REFUSED_OR_FAILED', 'error_type': type(exc).__name__, 'reason': str(exc), 'activation_performed': False}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0
if __name__ == '__main__':
    sys.exit(main())
