#!/usr/bin/env python3
"""Candidate ONLY: original installer transaction plus one proven legacy marker."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import time

ROOT = Path('/opt/quant-fabric')
OUTER = Path('/run/lock/quant-fabric-canonical-control-cycle.lock')
STATE_REL = Path('11_packages/github-delivery')
REPORT_REL = Path('04_reports/github_delivery_receiver_install')
IDENTITY = '7fa4a7f26b189fd6116a961d6ef105072864d29569ef0b655b81d4349e1cb6df'
OLD_COMMIT = '3e308181412368d82b26752e755cc10e8fc7dc3f'
ORIGIN = '01ade16e2c0dbc35ea394fbd54357f66ad989ccc'
RECEIPT_SHA = 'c2b7e276869734b79269680b97f96107ee740468985d989512f872d14fe72822'
RECEIPT_SIZE = 823
RECEIVED = '2026-10-04T02:13:10.244088+00:00'
R2_SHA = 'bcfecafc6cf8d87d4cd5ee8979f4c383b18b86fb84263be5bc64e8317d676f7f'
INSTALLER_SHA = 'ece10ef2dfc205e5d55a0dbb7998ae53d3f5506702468d94147789b4184fd9d2'
BASE = {
    'receiver': ('10_scripts/hub_github_delivery.py', 24080, '52560ca7ed7822af24440460a6bd9a5ddefe7cab30f1ea91b0846497814cc3ee', 0o600),
    'config': ('09_configs/github-delivery/receiver.json', 666, '97ed2f6af2243a89fbde4cd208f256bea94342d1779859567a197c6635875c37', 0o600),
    'observer': ('10_scripts/hub_cognitive_observer.py', 39226, '6bdd6f5d22b6c1d0720de7165fe8470c74a8bea6aa31daffbc99cee0cb9d5c19', 0o755),
    'binding': ('04_reports/github_delivery_receiver_install/receipt.json', 815, 'f3dfe6e13d4f9180eac6872c6a4be80d4d507fd14e69f415b1d7f97c0a93ecce', 0o600),
}
PRIOR_TRANSACTION = 'bc6ea72fa079aafeb92386b3047d8c1467a57fbd3fb42d7a81bdd0fd841fe14b'
PRIOR_JOURNAL_SHA = '99d545fd603940c46750798e87d21c407278c2c83659af15af9e9cd53e6a2e8c'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def no_links(path):
    require(not any(p.is_symlink() for p in (path, *path.parents)), 'SYMLINK_PATH')


def read(path, limit=65536):
    path = Path(path)
    no_links(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        before = os.fstat(stream.fileno())
        require(stat.S_ISREG(before.st_mode) and before.st_size <= limit, 'INPUT_NOT_BOUNDED_REGULAR')
        raw = stream.read(limit+1)
        after = os.fstat(stream.fileno())
        require(len(raw) <= limit and (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
                (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns), 'INPUT_DRIFT')
    return raw


def load(name, path, expected):
    raw = read(path)
    require(sha(raw) == expected, 'CANDIDATE_PIN_DRIFT')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module


@contextmanager
def both_locks(root, outer=OUTER):
    root, outer = Path(root), Path(outer)
    if root == ROOT:
        require(outer == OUTER, 'PRODUCTION_LOCK_CONTRACT')
    inner = root/STATE_REL/'receiver.lock'
    require(outer.absolute() != inner.absolute(), 'LOCKS_MUST_DIFFER')
    held = []
    try:
        for path in (outer, inner):
            no_links(path)
            # Existing locks only: never create a new namespace/guard.
            fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
            stream = os.fdopen(fd, 'a+')
            held.append(stream)
            info = os.fstat(fd)
            require(stat.S_ISREG(info.st_mode), 'LOCK_NOT_REGULAR')
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('CONTROL_CYCLE_BUSY' if path == outer else 'RECEIVER_BUSY')
        yield held[-1]
    finally:
        for stream in reversed(held):
            stream.close()


def original_contract(root, installer):
    originals = {}
    for name, (rel, size, expected, mode) in BASE.items():
        path = root/rel
        raw = read(path)
        require(len(raw) == size and sha(raw) == expected and stat.S_IMODE(path.stat().st_mode) == mode,
                name.upper()+'_PREIMAGE_MISMATCH')
        originals[name] = raw
    binding = json.loads(originals['binding'])
    require(binding['transaction'] == PRIOR_TRANSACTION, 'PRIOR_BINDING_TRANSACTION_MISMATCH')
    journal_raw = read(root/REPORT_REL/('transaction-'+PRIOR_TRANSACTION+'.json'))
    require(sha(journal_raw) == PRIOR_JOURNAL_SHA, 'PRIOR_JOURNAL_PREIMAGE_MISMATCH')
    journal = json.loads(journal_raw)
    require(journal.get('status') == 'COMMITTED' and journal['transaction'] == PRIOR_TRANSACTION,
            'PRIOR_INSTALL_NOT_COMMITTED')
    require(binding['receiver_sha256'] == sha(originals['receiver']) and
            binding['config_sha256'] == sha(originals['config']) and
            binding['observer_sha256'] == sha(originals['observer']), 'PRIOR_BINDING_DRIFT')
    require(installer.patch(originals['observer']) == originals['observer'], 'EXISTING_HOOK_NOT_EXACT')
    return originals


def configured_git(receiver, cfg, root):
    require(Path(cfg['state_dir']) == root/STATE_REL, 'STATE_ROOT_MISMATCH')
    key, hosts = Path(cfg['identity_file']), Path(cfg['known_hosts_file'])
    for path in (key, hosts):
        no_links(path)
        require(re.fullmatch(r'/[A-Za-z0-9_./-]+', str(path)), 'INVALID_AUTH_PATH')
    require(key.is_file() and stat.S_IMODE(key.stat().st_mode) & 0o077 == 0, 'PRIVATE_KEY_PERMISSIONS')
    # Same SSH boundary as pinned r2; only Git handles credential bytes.
    ssh = ('ssh -F /dev/null -p 443 -i '+str(key)+' -o IdentitiesOnly=yes -o BatchMode=yes'
           ' -o StrictHostKeyChecking=yes -o CheckHostIP=no -o UserKnownHostsFile='+str(hosts)
           +' -o ConnectTimeout=8 -o ServerAliveInterval=5 -o ServerAliveCountMax=1')
    env = {**receiver.clean_git_env(os.environ), 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
           'GIT_TERMINAL_PROMPT': '0', 'GIT_SSH_COMMAND': ssh}
    cache = root/STATE_REL/'cache.git'
    no_links(cache)
    require(cache.is_dir(), 'EXISTING_FEEDBACK_CACHE_REQUIRED')
    return receiver.Git(cache, env=env, deadline=time.monotonic()+45)


def prove_legacy(root, receiver, installer, cfg, git):
    state = root/STATE_REL
    require(Path(cfg['state_dir']) == state, 'STATE_ROOT_MISMATCH')
    marker = state/'published'/(IDENTITY+'.json')
    metadata = installer.marker_metadata(marker)
    require(read(marker) == installer.LEGACY_BEFORE, 'LEGACY_MARKER_PREIMAGE_MISMATCH')
    request = receiver.request(receiver.parse(read(state/'staged'/IDENTITY/'request.json')),
                               cfg.get('allowed_source_branches', []), cfg.get('allowed_source_branch_prefixes', []))
    require(receiver.digest(receiver.encode(request)) == IDENTITY, 'LEGACY_REQUEST_IDENTITY_MISMATCH')
    require(receiver.parse(read(state/'bindings'/(request['task_id']+'.json'))) == {'delivery_identity': IDENTITY},
            'LEGACY_TASK_BINDING_MISMATCH')
    local = read(state/'receipts'/(IDENTITY+'.json'))
    require(len(local) == RECEIPT_SIZE and sha(local) == RECEIPT_SHA and
            receiver.parse(local).get('received_at_utc') == RECEIVED, 'LEGACY_RECEIPT_PIN_MISMATCH')
    tip = receiver.feedback_tip(git)
    witness = receiver.immutable_feedback_receipt(git, tip, IDENTITY)
    require(witness is not None and witness == (ORIGIN, local), 'LEGACY_ORIGIN_WITNESS_MISMATCH')
    require(git.ancestor(OLD_COMMIT, tip) and git.ancestor(ORIGIN, OLD_COMMIT), 'LEGACY_COMMIT_NOT_REACHABLE')
    require(receiver.feedback_blob(git, OLD_COMMIT, 'receipts/'+IDENTITY+'.json') == local,
            'LEGACY_DESCENDANT_RECEIPT_MISMATCH')
    # Reuse the REAL completed interface, including stage/payload/manifest guards.
    # Only its already-proved, precise old marker/origin mismatch is expected.
    try:
        receiver.completed_delivery(request, state, git, lambda: tip)
    except ValueError as exc:
        require(str(exc) == 'FEEDBACK_COMMIT_BINDING_CONFLICT', 'LEGACY_COMPLETED_CHECK:'+str(exc))
    else:
        raise ValueError('LEGACY_COUNTEREXAMPLE_NOT_REPRODUCED')
    installer.marker_cas(marker, installer.LEGACY_BEFORE, metadata)
    return {'path': marker, 'before': installer.LEGACY_BEFORE, 'after': installer.LEGACY_AFTER,
            'metadata': metadata, 'evidence': {'delivery_identity': IDENTITY, 'feedback_snapshot': tip,
                'old_feedback_commit': OLD_COMMIT, 'canonical_origin': ORIGIN,
                'receipt_sha256': sha(local), 'receipt_size_bytes': len(local), 'received_at_utc': RECEIVED,
                'request_sha256': IDENTITY, 'production_execution': False, 'independent_acceptance': False}}


def adopt(root, source, config, *, outer=OUTER, git=None):
    root, source, config = map(Path, (root, source, config))
    installer = load('_adoption_installer', Path(__file__).with_name('installer.py'), INSTALLER_SHA)
    receiver = load('_adoption_receiver', source, R2_SHA)
    with both_locks(root, outer) as inner:
        originals = original_contract(root, installer)
        require(read(config) == originals['config'], 'CONFIG_CONFLICT')
        cfg = receiver.parse(originals['config'])
        require(cfg.get('schema') == 'quant-fabric/hub-github-receiver-config/1' and
                cfg.get('enabled') is True and cfg.get('production_execution') is False, 'CONFIG_SCOPE')
        witness_git = git if git is not None else configured_git(receiver, cfg, root)
        marker = prove_legacy(root, receiver, installer, cfg, witness_git)
        # Revalidate every preimage after bounded Git reads, before PREPARED.
        original_contract(root, installer)
        result = installer.install(root, source, config, BASE['observer'][2], root/STATE_REL/'receiver.lock',
                                   BASE['receiver'][2], lock_file=inner, marker_plan=marker,
                                   expected_source_sha256=R2_SHA, expected_config_sha256=BASE['config'][2])
        return {'status': 'COMMITTED', 'installation': result, 'marker_evidence': marker['evidence'],
                'production_execution': False, 'independent_acceptance': False}


def recover(root, journal_path, *, outer=OUTER):
    root = Path(root)
    installer = load('_adoption_recovery_installer', Path(__file__).with_name('installer.py'), INSTALLER_SHA)
    with both_locks(root, outer) as inner:
        return installer.recover(root, journal_path, root/STATE_REL/'receiver.lock', lock_file=inner)


def reverse_install(root, previous_source, config, transaction, *, outer=OUTER):
    """A NEW inverse install transaction; never recover(COMMITTED) as rollback.

    Canonical marker stays canonical. Restore the exact old receiver, keep config
    and observer, and construct a NEW binding/journal through the original API.
    """
    root, previous_source, config = map(Path, (root, previous_source, config))
    require(re.fullmatch('[0-9a-f]{64}', transaction), 'INVALID_TRANSACTION')
    installer = load('_adoption_inverse_installer', Path(__file__).with_name('installer.py'), INSTALLER_SHA)
    with both_locks(root, outer) as inner:
        binding = json.loads(read(root/REPORT_REL/'receipt.json'))
        require(binding.get('transaction') == transaction, 'INVERSE_BINDING_CAS_MISMATCH')
        journal = json.loads(read(root/REPORT_REL/('transaction-'+transaction+'.json')))
        require(journal.get('status') == 'COMMITTED' and journal.get('transaction') == transaction and
                journal.get('schema') == 'quant-fabric/github-receiver-install-transaction/3', 'INVERSE_INSTALL_NOT_COMMITTED')
        targets = {root/BASE[k][0] for k in BASE} | {root/STATE_REL/'published'/(IDENTITY+'.json')}
        require(len(journal['targets']) == 5 and {Path(row['path']) for row in journal['targets']} == targets,
                'INVERSE_TARGET_MISMATCH')
        for row in journal['targets']:
            require(sha(read(Path(row['path']))) == row['new_sha256'], 'INVERSE_TARGET_CAS_MISMATCH')
        require(sha(read(root/BASE['receiver'][0])) == R2_SHA and binding['receiver_sha256'] == R2_SHA,
                'INVERSE_RECEIVER_PIN')
        for name in ('config', 'observer'):
            raw = read(root/BASE[name][0])
            require(sha(raw) == BASE[name][2] and binding[name+'_sha256'] == sha(raw), 'INVERSE_'+name.upper()+'_PIN')
        old = read(previous_source)
        require(len(old) == BASE['receiver'][1] and sha(old) == BASE['receiver'][2], 'INVERSE_OLD_SOURCE_PIN')
        require(read(config) == read(root/BASE['config'][0]) and
                read(root/STATE_REL/'published'/(IDENTITY+'.json')) == installer.LEGACY_AFTER,
                'INVERSE_CONFIG_OR_MARKER_DRIFT')
        return installer.install(root, previous_source, config, BASE['observer'][2], root/STATE_REL/'receiver.lock',
                                 R2_SHA, lock_file=inner, expected_source_sha256=BASE['receiver'][2],
                                 expected_config_sha256=BASE['config'][2])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source')
    parser.add_argument('--config')
    parser.add_argument('--recover-transaction')
    parser.add_argument('--reverse-transaction')
    args = parser.parse_args()
    if args.recover_transaction and args.reverse_transaction:
        parser.error('recovery and inverse install are distinct operations')
    if args.recover_transaction:
        result = recover(ROOT, args.recover_transaction)
    elif args.reverse_transaction:
        if not args.source or not args.config:
            parser.error('inverse install requires pinned old source and unchanged config')
        result = reverse_install(ROOT, args.source, args.config, args.reverse_transaction)
    else:
        if not args.source or not args.config:
            parser.error('pinned source and original config required')
        result = adopt(ROOT, args.source, args.config)
    print(json.dumps(result, sort_keys=True))
