#!/usr/bin/env python3
"""Bounded DNF derivative-cache maintenance; invoked by the existing weekly job.

No directory pruning, package removal, network refresh, service control or data
retention. Main supplies a time-bounded policy; fresh consumer proof is mandatory.
"""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import select
import signal
import socket
import stat
import subprocess
import sys
import time
import urllib.request
import uuid
import xml.etree.ElementTree as ET

ROOT = Path('/opt/quant-fabric')
CACHE = Path('/var/cache/dnf')
IDENTITY = {'host': 'cloud-hub-01', 'region-id': 'cn-hongkong',
            'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'eipv4': '47.239.19.85'}
REPOS = ('alinux3-os', 'alinux3-module', 'alinux3-powertools',
         'alinux3-updates', 'alinux3-plus', 'epel', 'epel-modular')
CLASSES = ('DNF_SOLV', 'DNF_SOLVX')
LOCK_SHA = '53518bb18d056de58a5315b1f84e683ddb5d978d9cd7eafa1354e6c8bfdeddd5'
MAX_FILES, MAX_FILE_BYTES, MAX_HASH_BYTES = 32, 64 * 1024**2, 256 * 1024**2
MAX_DELETE_BYTES, MIN_AGE, MAX_SECONDS = 128 * 1024**2, 7 * 86400, 240
PROOF_TIMEOUT = 18
NS = {'r': 'http://linux.duke.edu/metadata/repo'}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def identity():
    result = {'host': socket.gethostname()}
    for key in ('region-id', 'instance-id', 'eipv4'):
        with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/' + key, timeout=3) as response:
            result[key] = response.read(256).decode().strip()
    if result != IDENTITY:
        raise RuntimeError('host_identity_mismatch')
    return result


class Budget:
    def __init__(self):
        self.started = time.monotonic()
        self.hashed = 0

    def check(self, size=0):
        self.hashed += size
        if self.hashed > MAX_HASH_BYTES or time.monotonic() - self.started > MAX_SECONDS:
            raise RuntimeError('bounded_work_exhausted')


def regular(path, max_bytes=MAX_FILE_BYTES):
    path = Path(path)
    if path.resolve() != path:
        raise RuntimeError('symlink_or_noncanonical_path')
    s = path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_size > max_bytes:
        raise RuntimeError('not_bounded_single_link_regular_file')
    return {'dev': s.st_dev, 'ino': s.st_ino, 'size': s.st_size,
            'allocated': s.st_blocks * 512, 'mtime_ns': s.st_mtime_ns,
            'ctime_ns': s.st_ctime_ns, 'mode': s.st_mode}


def snapshot(path, budget):
    before = regular(path)
    budget.check(before['size'])
    fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW)
    h = hashlib.sha256()
    with os.fdopen(fd, 'rb') as handle:
        st = os.fstat(handle.fileno())
        if (st.st_dev, st.st_ino) != (before['dev'], before['ino']):
            raise RuntimeError('open_identity_race')
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(block)
            budget.check()
    if regular(path) != before:
        raise RuntimeError('hash_identity_race')
    return dict(before, path=str(path), sha256=h.hexdigest())


def cache_class(path):
    if path.parent != CACHE or path.resolve() != path:
        return None
    for repo in REPOS:
        if path.name == repo + '.solv':
            return repo, 'DNF_SOLV', 'primary'
        for suffix, source in (('filenames', 'filelists'), ('updateinfo', 'updateinfo')):
            if path.name == repo + '-' + suffix + '.solvx':
                return repo, 'DNF_SOLVX', source
    return None


def recovery_sources(repo, source_type, budget):
    matches = [p for p in CACHE.iterdir() if re.fullmatch(re.escape(repo) + r'-[0-9a-f]{16}', p.name)]
    if len(matches) != 1:
        raise RuntimeError('recovery_repository_ambiguous')
    base = matches[0]
    index = base / 'repodata/repomd.xml'
    regular(index, 1024 * 1024)
    index_snapshot = snapshot(index, budget)
    raw = index.read_bytes()
    if b'<!DOCTYPE' in raw or b'<!ENTITY' in raw:
        raise RuntimeError('recovery_xml_declaration_forbidden')
    records = ET.fromstring(raw).findall('r:data', NS)
    selected = [r for r in records if r.get('type') in {'primary', source_type, 'modules'}]
    if not {'primary', source_type}.issubset({r.get('type') for r in selected}):
        raise RuntimeError('recovery_metadata_missing')
    result = [index_snapshot]
    for entry in selected:
        location, checksum = entry.find('r:location', NS), entry.find('r:checksum', NS)
        if location is None or checksum is None or checksum.get('type') != 'sha256':
            raise RuntimeError('recovery_checksum_required')
        relative = Path(location.get('href', ''))
        if relative.is_absolute() or relative.parts[:1] != ('repodata',) or '..' in relative.parts:
            raise RuntimeError('recovery_path_escape')
        source = base / relative
        item = snapshot(source, budget)
        if item['sha256'] != checksum.text:
            raise RuntimeError('recovery_checksum_mismatch')
        result.append(item)
    if regular(index) != {k: index_snapshot[k] for k in regular(index)}:
        raise RuntimeError('recovery_index_race')
    return result


PROOF_CODE = '''import json, sys
from pathlib import Path
r=json.load(sys.stdin)
sys.path.insert(0,str(Path(r['root'])/'10_scripts'))
import pre_mutation_consumer_proof as p
if r.get('previous'):
    v=p.revalidate_before_mutate(r['previous'],root=Path(r['root']))
    print(json.dumps({k:v.get(k) for k in ('safe','status','reasons','target_unchanged','control_unchanged','current_proof_id')}))
else:
    v=p.prove_before_mutate(Path(r['path']),'unlink_cache_derivative',root=Path(r['root']),classification='CACHE',declared_role='weekly_dnf_derivative_retention')
    out={k:v.get(k) for k in ('safe','status','reasons','proof_id','target','operation','classification','declared_role','target_snapshot','control_generation')}
    out['consumer_counts']={k:len(x) for k,x in v['consumers'].items()}
    out['unknown_count']=len(v['unknowns'])
    print(json.dumps(out))
'''


def freshproof(path, previous=None, root=ROOT):
    request = {'path': str(path), 'previous': previous, 'root': str(root)}
    proc = subprocess.Popen([sys.executable, '-B', '-c', PROOF_CODE], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            universal_newlines=True, start_new_session=True)
    try:
        stdout, stderr = proc.communicate(json.dumps(request), timeout=PROOF_TIMEOUT)
    finally:
        # A descendant retaining pipe FDs must not turn timeout cleanup into a hang.
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=3)
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            stream.close()
    if proc.returncode or len(stdout) > 65536:
        raise RuntimeError('shared_freshproof_failed')
    return json.loads(stdout)


def plan(root=ROOT, proof_fn=freshproof, budget=None):
    budget = budget or Budget()
    items, skipped = [], []
    if not CACHE.exists():
        return {'items': [], 'skipped': [], 'allocated_bytes': 0, 'hashed_bytes': 0}
    if CACHE.resolve() != CACHE or not CACHE.is_dir():
        raise RuntimeError('cache_root_identity')
    paths = list(CACHE.iterdir())
    if len(paths) > 512:
        raise RuntimeError('cache_root_entry_budget')
    for path in sorted(paths):
        budget.check()
        cls = cache_class(path)
        if not cls:
            continue
        try:
            st = regular(path)
            if time.time() - st['mtime_ns'] / 1e9 < MIN_AGE:
                continue
            if len(items) >= MAX_FILES or sum(i['target']['size'] for i in items) + st['size'] > MAX_DELETE_BYTES:
                break
            sources = recovery_sources(cls[0], cls[2], budget)
            target = snapshot(path, budget)
            budget.check(target['size'])
            proof = proof_fn(path, root=root)
            if proof.get('safe') is not True:
                skipped.append({'name': path.name, 'reason': 'freshproof_blocked', 'proof': proof})
                continue
            items.append({'id': digest(target), 'classification': 'CACHE', 'cache_class': cls[1],
                          'repository': cls[0], 'target': target, 'sources': sources, 'proof': proof,
                          'audit_classification': 'NON_ECONOMIC_DERIVATIVE_CACHE',
                          'recovery': 'DNF rebuilds derived solv databases from retained checksum-verified repodata; no network required for retained inputs.'})
        except (OSError, ValueError, RuntimeError, ET.ParseError, subprocess.TimeoutExpired) as exc:
            skipped.append({'name': path.name, 'reason': type(exc).__name__ + ':' + str(exc)[:160]})
    return {'schema': 'weekly-cache-manifest-v1', 'created_unix': time.time(), 'items': items,
            'skipped': skipped, 'allocated_bytes': sum(i['target']['allocated'] for i in items),
            'hashed_bytes': budget.hashed}


LOCK_CODE = '''import contextlib, hashlib, inspect, json, sys
import dnf.lock
from pathlib import Path
if hashlib.sha256(Path(inspect.getsourcefile(dnf.lock)).read_bytes()).hexdigest()!=sys.argv[1]:
    raise RuntimeError('dnf_lock_implementation_changed')
with contextlib.ExitStack() as stack:
    stack.enter_context(dnf.lock.build_metadata_lock('/var/cache/dnf',True))
    stack.enter_context(dnf.lock.build_download_lock('/var/cache/dnf',True))
    stack.enter_context(dnf.lock.build_rpmdb_lock('/var/lib/dnf',True))
    print('LOCKED',flush=True)
    sys.stdin.read()
'''


@contextlib.contextmanager
def producer_lock():
    broker = subprocess.Popen(['/usr/bin/python3', '-B', '-c', LOCK_CODE, LOCK_SHA],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        ready, _, _ = select.select([broker.stdout], [], [], 8)
        if not ready or broker.stdout.readline() != b'LOCKED\n':
            raise RuntimeError('dnf_producer_lock_unavailable')
        yield broker
        if broker.poll() is not None:
            raise RuntimeError('dnf_producer_lock_lost')
    finally:
        broker.stdin.close()
        try:
            broker.wait(timeout=5)
        except subprocess.TimeoutExpired:
            broker.terminate()
            broker.wait(timeout=5)
        broker.stdout.close()


def authorized(policy, now=None):
    now = time.time() if now is None else now
    if policy.get('schema') != 'weekly-cache-policy-v1' or policy.get('enabled') is not True:
        raise RuntimeError('automatic_retention_not_enabled')
    if policy.get('approved_by_role') not in ('Main', 'Owner'):
        raise RuntimeError('main_or_owner_approval_required')
    if policy.get('identity') != IDENTITY or tuple(policy.get('cache_classes', [])) != CLASSES:
        raise RuntimeError('approval_scope_mismatch')
    start, end = policy.get('approved_unix', 0), policy.get('expires_unix', 0)
    if not start <= now < end or not 0 < end - start <= 90 * 86400:
        raise RuntimeError('approval_expired_or_unbounded')
    if policy.get('engine_sha256') != hashlib.sha256(Path(__file__).read_bytes()).hexdigest():
        raise RuntimeError('approval_engine_hash_mismatch')
    if policy.get('recovery_reviewed') is not True or policy.get('audit_cache_release') is not True:
        raise RuntimeError('recovery_or_audit_review_missing')


def append_event(handle, event):
    handle.write(json.dumps(event, sort_keys=True) + '\n')
    handle.flush()
    os.fsync(handle.fileno())


def durable_json(path, value):
    path = Path(path)
    if path.parent.resolve() != path.parent or path.is_symlink():
        raise RuntimeError('state_path_symlink')
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name('.' + path.name + '.' + uuid.uuid4().hex)
    fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as handle:
        handle.write(canonical(value) + b'\n')
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(str(temp), str(path))
    fd = os.open(str(path.parent), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def restore_claim(claim, original, expected_sha, budget):
    """No overwrite: preserve both files on a concurrent replacement or conflict."""
    current = snapshot(claim, budget)
    if current['sha256'] != expected_sha:
        raise RuntimeError('restore_claim_hash_mismatch')
    os.link(str(claim), str(original), follow_symlinks=False)
    os.unlink(str(claim))
    sync_directory(original.parent)
    sync_directory(claim.parent)


def sync_directory(path):
    fd = os.open(str(path), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def mutate_item(item, receipt, quarantine, root, budget, proof_fn=freshproof, race_hook=None):
    target = item['target']
    path = Path(target['path'])
    if not cache_class(path) or snapshot(path, budget) != target:
        raise RuntimeError('target_drift')
    for source in item['sources']:
        if snapshot(Path(source['path']), budget) != source:
            raise RuntimeError('recovery_source_drift')
    budget.check(target['size'])
    checked = proof_fn(path, previous=item['proof'], root=root)
    if checked.get('safe') is not True:
        raise RuntimeError('freshproof_revalidation_blocked')
    claim = quarantine / (item['id'] + '.claimed')
    append_event(receipt, {'event': 'PRE_DELETE', 'item': item, 'revalidation': checked, 'claim': str(claim)})
    parent_fd = os.open(str(CACHE), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    claim_fd = os.open(str(quarantine), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if race_hook:
            race_hook(path)
        # Anchor both parents; atomic claim never unlinks an unverified replacement.
        os.rename(path.name, claim.name, src_dir_fd=parent_fd, dst_dir_fd=claim_fd)
        os.fsync(parent_fd)
        os.fsync(claim_fd)
    finally:
        os.close(parent_fd)
        os.close(claim_fd)
    current = snapshot(claim, budget)
    same = all(current[k] == target[k] for k in ('dev', 'ino', 'size', 'mtime_ns', 'mode', 'sha256'))
    if not same:
        try:
            restore_claim(claim, path, current['sha256'], budget)
            action = 'RACE_RESTORED'
        except (OSError, RuntimeError):
            action = 'RACE_PRESERVED_IN_QUARANTINE'
        append_event(receipt, {'event': action, 'claim': str(claim), 'sha256': current['sha256']})
        raise RuntimeError('atomic_claim_identity_race')
    budget.check(current['size'])
    if proof_fn(claim, root=root).get('safe') is not True:
        restore_claim(claim, path, current['sha256'], budget)
        append_event(receipt, {'event': 'CONSUMER_RACE_RESTORED', 'id': item['id']})
        raise RuntimeError('claimed_file_has_consumer')
    append_event(receipt, {'event': 'CLAIM_VERIFIED', 'id': item['id'], 'sha256': current['sha256']})
    os.unlink(str(claim))
    sync_directory(quarantine)
    append_event(receipt, {'event': 'DELETED', 'id': item['id'], 'allocated_candidate_bytes': target['allocated'],
                           'original_absent': not path.exists(), 'claim_absent': not claim.exists()})
    return target['allocated']


def run_cycle(policy, root=ROOT, proof_fn=freshproof, approved_manifest=None):
    authorized(policy)
    host = identity()
    sys.path.insert(0, str(root / '10_scripts'))
    from pre_mutation_consumer_proof import mutation_lock
    state_dir = root / '04_reports/maintenance_retention_v2'
    state_dir.mkdir(parents=True, exist_ok=True)
    budget = Budget()
    with mutation_lock(root):
        authorized(policy)
        if list(CACHE.glob('.qf-retention-*')):
            raise RuntimeError('interrupted_claim_requires_restore_review')
        state_path = state_dir / 'last_attempt.json'
        if state_path.exists():
            state = json.loads(state_path.read_text())
            if time.time() - state['at'] < 6 * 86400:
                return {'status': 'NOOP_INTERVAL', 'last_attempt': state['at'], 'previous_status': state.get('status')}
        # Fail closed after an interrupted attempt; main reviews its receipt.
        run_id = uuid.uuid4().hex
        attempt_at = time.time()
        durable_json(state_path, {'at': attempt_at, 'run_id': run_id, 'status': 'IN_PROGRESS'})
        with producer_lock() as broker:
            manifest = plan(root, proof_fn, budget)
            if approved_manifest is not None:
                if approved_manifest.get('identity') != host:
                    raise RuntimeError('reviewed_manifest_host_mismatch')
                reviewed = {i['id']: i for i in approved_manifest['items']}
                fresh = {i['id']: i for i in manifest['items']}
                if not reviewed or not set(reviewed).issubset(fresh):
                    raise RuntimeError('reviewed_manifest_drift_or_consumer_blocked')
                if any(fresh[k]['target'] != v['target'] or fresh[k]['sources'] != v['sources'] for k, v in reviewed.items()):
                    raise RuntimeError('reviewed_recovery_source_drift')
                manifest['items'] = [fresh[k] for k in sorted(reviewed)]
                manifest['allocated_bytes'] = sum(i['target']['allocated'] for i in manifest['items'])
                manifest['reviewed_manifest_sha256'] = digest(approved_manifest)
            manifest.update(identity=host, policy_sha256=digest(policy), run_id=run_id)
            manifest_path = state_dir / (run_id + '.manifest.json')
            durable_json(manifest_path, manifest)
            receipt_path = state_dir / (run_id + '.receipt.jsonl')
            fd = os.open(str(receipt_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            reclaimed, blocked = 0, []
            with os.fdopen(fd, 'w') as receipt:
                append_event(receipt, {'event': 'BEGIN', 'manifest_sha256': digest(manifest), 'identity': host})
                if not manifest['items']:
                    append_event(receipt, {'event': 'NOOP', 'skipped': len(manifest['skipped'])})
                else:
                    quarantine = CACHE / ('.qf-retention-' + run_id)
                    quarantine.mkdir(mode=0o700)
                    for item in manifest['items']:
                        budget.check()
                        authorized(policy)
                        if broker.poll() is not None:
                            raise RuntimeError('dnf_producer_lock_lost')
                        try:
                            reclaimed += mutate_item(item, receipt, quarantine, root, budget, proof_fn)
                        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                            append_event(receipt, {'event': 'BLOCKED', 'id': item['id'], 'reason': str(exc)[:200]})
                            blocked.append(item['id'])
                            break
                    # Remove only our empty transaction directory, never a cache tree.
                    try:
                        quarantine.rmdir()
                    except OSError:
                        append_event(receipt, {'event': 'RECOVERY_REQUIRED', 'quarantine': str(quarantine)})
                append_event(receipt, {'event': 'END', 'allocated_candidate_bytes_removed': reclaimed})
            result = {'status': 'BLOCKED' if blocked or manifest['skipped'] else 'COMPLETE',
                      'manifest': str(manifest_path), 'receipt': str(receipt_path),
                      'allocated_candidate_bytes_removed': reclaimed, 'skipped': len(manifest['skipped']),
                      'blocked': blocked}
            durable_json(state_path, dict(result, at=attempt_at, run_id=run_id))
            return result


def restore_receipt(receipt_path, policy, root=ROOT, proof_fn=freshproof):
    """Restore surviving claims only; a committed deletion is regenerated by DNF."""
    authorized(policy)
    identity()
    directory = root / '04_reports/maintenance_retention_v2'
    if receipt_path.parent != directory or receipt_path.resolve() != receipt_path:
        raise RuntimeError('restore_receipt_scope')
    regular(receipt_path, 1024 * 1024)
    events = [json.loads(line) for line in receipt_path.read_text().splitlines()]
    run_id = receipt_path.name.split('.')[0]
    if not re.fullmatch('[0-9a-f]{32}', run_id):
        raise RuntimeError('restore_run_identity')
    items = [row for row in events if row.get('event') == 'PRE_DELETE']
    if len(items) > MAX_FILES:
        raise RuntimeError('restore_item_budget')
    sys.path.insert(0, str(root / '10_scripts'))
    from pre_mutation_consumer_proof import mutation_lock
    budget, restored = Budget(), []
    quarantine = CACHE / ('.qf-retention-' + run_id)
    with mutation_lock(root), producer_lock():
        for row in items:
            item = row['item']
            original = Path(item['target']['path'])
            claim = quarantine / (item['id'] + '.claimed')
            if not cache_class(original) or digest(item['target']) != item['id'] or str(claim) != row['claim']:
                raise RuntimeError('restore_item_scope')
            if not claim.exists():
                continue
            authorized(policy)
            if proof_fn(claim, root=root).get('safe') is not True:
                raise RuntimeError('restore_consumer_blocked')
            restore_claim(claim, original, item['target']['sha256'], budget)
            restored.append(str(original))
        if quarantine.exists():
            quarantine.rmdir()
    out = {'event': 'RESTORED_SURVIVING_CLAIMS', 'source_receipt': str(receipt_path), 'paths': restored}
    durable_json(directory / (run_id + '.restore.' + uuid.uuid4().hex + '.json'), out)
    return out


@contextlib.contextmanager
def bounded_run():
    def expired(signum, frame):
        raise RuntimeError('maintenance_deadline')
    old = signal.signal(signal.SIGALRM, expired)
    signal.alarm(MAX_SECONDS)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--readonly-plan', action='store_true')
    parser.add_argument('--restore-receipt', type=Path)
    parser.add_argument('--approved-manifest', type=Path)
    parser.add_argument('--policy', type=Path, default=ROOT / '09_configs/weekly_cache_retention_policy.json')
    args = parser.parse_args()
    with bounded_run():
        if args.readonly_plan:
            host = identity()
            result = plan()
            result.update(identity=host, authorization='REVIEW_ONLY_NO_LOCK_OR_MUTATION')
        else:
            policy = json.loads(args.policy.read_text())
            if args.restore_receipt:
                result = restore_receipt(args.restore_receipt, policy)
            else:
                reviewed = json.loads(args.approved_manifest.read_text()) if args.approved_manifest else None
                result = run_cycle(policy, approved_manifest=reviewed)
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
