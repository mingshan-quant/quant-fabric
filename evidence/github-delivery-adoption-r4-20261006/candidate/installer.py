#!/usr/bin/env python3
"""CAS-install the custody-only organ into the existing Hub observer."""
import argparse
from contextlib import contextmanager, nullcontext
import stat
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile

FUNCTION = '''\n\ndef run_github_delivery_consumer(root, python, *, runner=None):
    config = Path(root)/'09_configs/github-delivery/receiver.json'
    script = Path(root)/'10_scripts/hub_github_delivery.py'
    if not config.exists() or not script.exists():
        return {'status': 'NOT_CONFIGURED'}
    try:
        import hashlib
        binding_path = Path(root)/'04_reports/github_delivery_receiver_install/receipt.json'
        binding = json.loads(binding_path.read_text())
        transaction = binding['transaction']
        if len(transaction) != 64 or any(c not in '0123456789abcdef' for c in transaction):
            raise ValueError('INSTALL_TRANSACTION_INVALID')
        journal = json.loads((binding_path.parent/('transaction-'+transaction+'.json')).read_text())
        if (journal.get('status') != 'COMMITTED' or
                hashlib.sha256(script.read_bytes()).hexdigest() != binding['receiver_sha256'] or
                hashlib.sha256(config.read_bytes()).hexdigest() != binding['config_sha256']):
            raise ValueError('INSTALL_RECOVERY_REQUIRED')
        command = [str(python), str(script), '--config', str(config)]
        env = {**os.environ, 'QF_DELIVERY_TRIGGER': 'hub_cognitive_observer',
               'QF_RECEIVER_SUPERVISED_GROUP': '1', 'QF_RECEIVER_SUPERVISOR_PID': str(os.getpid())}
        if runner is None:
            from hub_github_delivery import bounded_process
            code, raw = bounded_process(command, env, 50, 65536)
            result = subprocess.CompletedProcess(command, code, raw.decode())
        else:
            result = runner(command, capture_output=True, text=True, timeout=50, env=env)
        if len(result.stdout) > 65536:
            raise ValueError('OUTPUT_LIMIT')
        payload = json.loads(result.stdout)
        if (not isinstance(payload, dict) or payload.get('status') not in
                ('COMPLETED', 'FAILED_CLOSED', 'POLL_INTERVAL_NOT_DUE') or
                payload.get('production_execution') is not False or
                payload.get('economic_evidence_created') is not False or
                payload.get('independent_acceptance', False) is not False):
            raise ValueError('CHILD_RECEIPT_SCOPE_INVALID')
        if result.returncode != 0 and payload.get('status') != 'FAILED_CLOSED':
            raise ValueError('CHILD_FAILED_WITHOUT_RECEIPT')
    except Exception as exc:
        payload = {'status': 'CONSUMER_FAILURE', 'error_class': type(exc).__name__}
    print('GITHUB_DELIVERY_CONSUMER '+json.dumps(payload, sort_keys=True))
    return payload
'''
CALL = "    run_github_delivery_consumer(ROOT, PYTHON)\n"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def patch(raw):
    text = raw.decode()
    if 'def run_github_delivery_consumer(' in text:
        if FUNCTION not in text or text.count(CALL) != 1:
            raise ValueError('INCOMPATIBLE_EXISTING_HOOK')
        return raw
    anchor = '\ndef run_third_eye_consumer('
    call_anchor = '    now = datetime.now(timezone.utc)\n    \n    # Read latest self_question'
    if text.count(anchor) != 1 or text.count(call_anchor) != 1:
        raise ValueError('OBSERVER_LAYOUT_CHANGED')
    text = text.replace(anchor, FUNCTION+anchor, 1)
    text = text.replace(call_anchor, '    now = datetime.now(timezone.utc)\n'+CALL+'    \n    # Read latest self_question', 1)
    compile(text, 'hub_cognitive_observer.py', 'exec')
    return text.encode()


def remove_hook(raw):
    text = raw.decode()
    if FUNCTION not in text or text.count(CALL) != 1:
        raise ValueError('INCOMPATIBLE_EXISTING_HOOK')
    restored = text.replace(FUNCTION, '', 1).replace(CALL, '', 1)
    compile(restored, 'hub_cognitive_observer.py', 'exec')
    return restored.encode()


def atomic(path, raw, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())
    tmp.chmod(mode)
    os.replace(tmp, path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)



LEGACY_ID = '7fa4a7f26b189fd6116a961d6ef105072864d29569ef0b655b81d4349e1cb6df'
LEGACY_BEFORE = b'{\n  "feedback_commit": "3e308181412368d82b26752e755cc10e8fc7dc3f"\n}\n'
LEGACY_AFTER = b'{\n  "feedback_commit": "01ade16e2c0dbc35ea394fbd54357f66ad989ccc"\n}\n'


@contextmanager
def install_lock(lock_path, lock_file=None):
    # A caller retaining BOTH existing locks can lend the SAME inner FD.
    with (nullcontext(lock_file) if lock_file is not None else Path(lock_path).open('a')) as lock:
        info = os.fstat(lock.fileno())
        named = Path(lock_path).stat()
        if (not stat.S_ISREG(info.st_mode) or
                (info.st_dev, info.st_ino) != (named.st_dev, named.st_ino)):
            raise ValueError('INSTALL_LOCK_FD_MISMATCH')
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield lock


def marker_metadata(path):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('MARKER_NOT_REGULAR')
    return {key: getattr(info, 'st_'+key) for key in
            ('dev', 'ino', 'mode', 'uid', 'gid', 'size', 'atime_ns', 'mtime_ns', 'ctime_ns')}


def marker_cas(path, raw, metadata):
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('SYMLINK_PATH')
    current = marker_metadata(path)
    # Reading may update atime. Preserve its original observation, not a CAS gate.
    if any(current[key] != value for key, value in metadata.items() if key != 'atime_ns') or path.read_bytes() != raw:
        raise ValueError('MARKER_CAS_MISMATCH')


def known_marker_metadata(path, raw, metadata, strict_preimage=True):
    current = marker_metadata(path)
    keys = ('mode', 'uid', 'gid', 'size', 'mtime_ns')
    if strict_preimage and raw == LEGACY_BEFORE:
        keys += ('dev', 'ino', 'ctime_ns')
    return all(current[key] == metadata[key] for key in keys)


def atomic_marker(path, raw, metadata):
    # Preserve original mode/owner/timestamps; inode/ctime cannot survive rename.
    # Their observed originals remain in the transaction. Never claim identical inode.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(raw)
            out.flush()
            info = os.fstat(out.fileno())
            if (info.st_uid, info.st_gid) != (metadata['uid'], metadata['gid']):
                os.fchown(out.fileno(), metadata['uid'], metadata['gid'])
            os.fchmod(out.fileno(), stat.S_IMODE(metadata['mode']))
            os.utime(out.fileno(), ns=(metadata['atime_ns'], metadata['mtime_ns']))
            os.fsync(out.fileno())
            os.replace(tmp, path)
            fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            if tmp.exists():
                tmp.unlink()


def fixed_marker_plan(root, plan):
    # Private transaction extension has ONE path and TWO exact byte states.
    path = Path(root)/'11_packages/github-delivery/published'/(LEGACY_ID+'.json')
    if (set(plan) != {'path', 'before', 'after', 'metadata', 'evidence'} or
            plan['path'] != path or plan['before'] != LEGACY_BEFORE or plan['after'] != LEGACY_AFTER):
        raise ValueError('FIXED_LEGACY_MARKER_ONLY')
    marker_cas(path, plan['before'], plan['metadata'])
    return path


def pinned_input(path, expected):
    if expected is None:
        return path.read_bytes()  # Original API semantics for other legacy callers.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > 65536:
            raise ValueError('INSTALL_INPUT_NOT_BOUNDED_REGULAR')
        raw = stream.read(65537)
        after = os.fstat(stream.fileno())
        if ((info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) !=
                (after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) or
                sha(raw) != expected):
            raise ValueError('INSTALL_INPUT_PIN_MISMATCH')
        return raw


def install(root, source, config, expected, lock_path, expected_receiver=None, *, lock_file=None, marker_plan=None, expected_source_sha256=None, expected_config_sha256=None):
    root, source, config = map(Path, (root, source, config))
    target = root/'10_scripts/hub_cognitive_observer.py'
    script_target = root/'10_scripts/hub_github_delivery.py'
    live_config = root/'09_configs/github-delivery/receiver.json'
    report = root/'04_reports/github_delivery_receiver_install'
    if any(p.is_symlink() for path in (root, target, source, config, script_target, live_config, report, Path(lock_path))
           for p in (path, *path.parents)):
        raise ValueError('SYMLINK_PATH')
    with install_lock(lock_path, lock_file):
        for pending in report.glob('transaction-*.json'):
            if pending.is_symlink() or pending.stat().st_size > 65536:
                raise ValueError('INSTALL_JOURNAL_INVALID')
            if json.loads(pending.read_text()).get('status') in ('PREPARED', 'ROLLBACK_PREPARED', 'UNKNOWN'):
                raise ValueError('PENDING_INSTALL_RECOVERY_REQUIRED')
        before = target.read_bytes()
        if sha(before) != expected:
            raise ValueError('OBSERVER_CAS_MISMATCH')
        after = patch(before)
        script_raw = pinned_input(source, expected_source_sha256)
        compile(script_raw, 'hub_github_delivery.py', 'exec')
        config_raw = pinned_input(config, expected_config_sha256)
        cfg = json.loads(config_raw)
        if cfg.get('enabled') is not True or cfg.get('production_execution') is not False:
            raise ValueError('CONFIG_SCOPE')
        if live_config.exists() and live_config.read_bytes() != config_raw:
            raise ValueError('CONFIG_CONFLICT')
        if script_target.exists() and script_target.read_bytes() != script_raw and sha(script_target.read_bytes()) != expected_receiver:
            raise ValueError('RECEIVER_CAS_MISMATCH')
        marker_target = fixed_marker_plan(root, marker_plan) if marker_plan is not None else None
        report.mkdir(parents=True, exist_ok=True)
        preimage = report/('observer-'+sha(before)+'.py')
        if preimage.exists() and preimage.read_bytes() != before:
            raise ValueError('PREIMAGE_CONFLICT')
        if not preimage.exists():
            atomic(preimage, before)
        transaction = sha(before+script_raw+config_raw+os.urandom(16))
        journal_path = report/('transaction-'+transaction+'.json')
        originals = {}
        new_bytes = {script_target: script_raw, live_config: config_raw, target: after}
        for path in new_bytes:
            originals[path] = (path.read_bytes(), path.stat().st_mode & 0o777) if path.exists() else None
            if originals[path]:
                atomic(report/('preimage-'+sha(originals[path][0])+'.bin'), originals[path][0])
        receipt = {'schema': 'quant-fabric/github-receiver-install/1',
                   'transaction': transaction,
                   'installed_at_utc': datetime.now(timezone.utc).isoformat(),
                   'observer_preimage_sha256': sha(before), 'observer_sha256': sha(after),
                   'receiver_sha256': sha(script_raw), 'config_sha256': sha(config_raw),
                   'preimage': str(preimage), 'scheduler_added': False,
                   'production_execution': False, 'independent_acceptance': False}
        # The consumer's binding must roll back atomically with its guarded code/config.
        receipt_path = report/'receipt.json'
        if receipt_path.is_symlink():
            raise ValueError('SYMLINK_PATH')
        originals[receipt_path] = (receipt_path.read_bytes(), receipt_path.stat().st_mode & 0o777) if receipt_path.exists() else None
        if originals[receipt_path]:
            atomic(report/('preimage-'+sha(originals[receipt_path][0])+'.bin'), originals[receipt_path][0])
        new_bytes[receipt_path] = (json.dumps(receipt, sort_keys=True, indent=2)+'\n').encode()
        if marker_target is not None:
            originals[marker_target] = (marker_plan['before'], stat.S_IMODE(marker_plan['metadata']['mode']))
            atomic(report/('preimage-'+sha(marker_plan['before'])+'.bin'), marker_plan['before'])
            new_bytes[marker_target] = marker_plan['after']
        journal = {'schema': 'quant-fabric/github-receiver-install-transaction/2', 'status': 'PREPARED',
                   'transaction': transaction, 'targets': [{'path': str(path), 'new_sha256': sha(raw),
                     'preimage_sha256': sha(originals[path][0]) if originals[path] else None,
                     'preimage_mode': originals[path][1] if originals[path] else None} for path, raw in new_bytes.items()]}
        if marker_target is not None:
            journal['schema'] = 'quant-fabric/github-receiver-install-transaction/3'
            journal['marker_evidence'] = marker_plan['evidence']
            journal['targets'][-1]['preimage_metadata'] = marker_plan['metadata']
        atomic(journal_path, (json.dumps(journal, sort_keys=True, indent=2)+'\n').encode())
        try:
            for path, raw in new_bytes.items():
                if path == marker_target:
                    marker_cas(path, marker_plan['before'], marker_plan['metadata'])
                    atomic_marker(path, raw, marker_plan['metadata'])
                else:
                    atomic(path, raw, originals[path][1] if originals[path] else 0o600)
            journal['status'] = 'COMMITTED'
            atomic(journal_path, (json.dumps(journal, sort_keys=True, indent=2)+'\n').encode())
        except Exception:
            if marker_target is not None and (any(
                    path.is_symlink() or not path.exists() or path.read_bytes() not in (raw, originals[path][0])
                    for path, raw in new_bytes.items()) or
                    not known_marker_metadata(marker_target, marker_target.read_bytes(), marker_plan['metadata'])):
                journal['status'] = 'UNKNOWN'
                atomic(journal_path, (json.dumps(journal, sort_keys=True, indent=2)+'\n').encode())
                raise ValueError('INSTALL_TARGET_DRIFT_UNKNOWN')
            # Even if COMMITTED rename happened but its durability ACK failed,
            # NEVER touch targets until rollback intent has a successful ACK.
            journal['rollback_from'] = journal['status']
            journal['status'] = 'ROLLBACK_PREPARED'
            atomic(journal_path, (json.dumps(journal, sort_keys=True, indent=2)+'\n').encode())
            for path, raw in reversed(list(new_bytes.items())):
                if path.exists() and path.read_bytes() == raw:
                    if originals[path] is None:
                        path.unlink()
                    else:
                        if path == marker_target:
                            atomic_marker(path, originals[path][0], marker_plan['metadata'])
                        else:
                            atomic(path, *originals[path])
            journal['status'] = 'ROLLED_BACK'
            atomic(journal_path, (json.dumps(journal, sort_keys=True, indent=2)+'\n').encode())
            raise
        return receipt


def recover(root, journal_path, lock_path, *, lock_file=None):
    root, journal_path = Path(root), Path(journal_path)
    report = root/'04_reports/github_delivery_receiver_install'
    allowed = {root/'10_scripts/hub_github_delivery.py', root/'10_scripts/hub_cognitive_observer.py',
               root/'09_configs/github-delivery/receiver.json'}
    if journal_path.parent != report or any(p.is_symlink() for p in (journal_path, *journal_path.parents, Path(lock_path))):
        raise ValueError('RECOVERY_PATH_REJECTED')
    with install_lock(lock_path, lock_file):
        journal = json.loads(journal_path.read_text())
        if journal['status'] == 'UNKNOWN':
            raise ValueError('INSTALL_RECOVERY_UNKNOWN')
        status = journal['status']
        if status not in ('PREPARED', 'ROLLBACK_PREPARED', 'COMMITTED', 'ROLLED_BACK', 'RECOVERED_ROLLBACK'):
            raise ValueError('INSTALL_RECOVERY_STATE_INVALID')
        if status == 'ROLLBACK_PREPARED' and journal.get('rollback_from') not in ('PREPARED', 'COMMITTED'):
            raise ValueError('ROLLBACK_TRANSITION_INVALID')
        if journal.get('schema') == 'quant-fabric/github-receiver-install-transaction/3':
            allowed.add(report/'receipt.json')
            allowed.add(root/'11_packages/github-delivery/published'/(LEGACY_ID+'.json'))
        elif journal.get('schema') == 'quant-fabric/github-receiver-install-transaction/2':
            allowed.add(report/'receipt.json')
        elif journal.get('schema') != 'quant-fabric/github-receiver-install-transaction/1':
            raise ValueError('RECOVERY_SCHEMA_REJECTED')
        if {Path(row['path']) for row in journal['targets']} != allowed or len(journal['targets']) != len(allowed):
            raise ValueError('RECOVERY_TARGET_REJECTED')
        prepared = []
        for row in journal['targets']:
            path = Path(row['path'])
            if any(p.is_symlink() for p in (path, *path.parents)):
                raise ValueError('SYMLINK_PATH')
            current = sha(path.read_bytes()) if path.exists() else None
            if current not in (row['new_sha256'], row['preimage_sha256']):
                raise ValueError('RECOVERY_CAS_MISMATCH')
            if status == 'COMMITTED' and current != row['new_sha256']:
                raise ValueError('COMMITTED_TARGET_MISMATCH_HELD')
            if status in ('ROLLED_BACK', 'RECOVERED_ROLLBACK') and current != row['preimage_sha256']:
                raise ValueError('ROLLED_BACK_TARGET_MISMATCH_HELD')
            if path.exists() and stat.S_IMODE(path.stat().st_mode) != (row['preimage_mode'] if row['preimage_mode'] is not None else 0o600):
                raise ValueError('RECOVERY_TARGET_MODE_MISMATCH')
            original = None
            if row['preimage_sha256']:
                backup = report/('preimage-'+row['preimage_sha256']+'.bin')
                if backup.is_symlink():
                    raise ValueError('SYMLINK_PATH')
                original = backup.read_bytes()
                if sha(original) != row['preimage_sha256']:
                    raise ValueError('RECOVERY_PREIMAGE_MISMATCH')
            metadata = row.get('preimage_metadata')
            if metadata is not None:
                fixed = root/'11_packages/github-delivery/published'/(LEGACY_ID+'.json')
                if (path != fixed or original != LEGACY_BEFORE or
                        row['new_sha256'] != sha(LEGACY_AFTER) or
                        row['preimage_mode'] != stat.S_IMODE(metadata['mode']) or
                        not known_marker_metadata(path, path.read_bytes(), metadata, strict_preimage=False)):
                    raise ValueError('FIXED_LEGACY_RECOVERY_ONLY')
            elif path == root/'11_packages/github-delivery/published'/(LEGACY_ID+'.json'):
                raise ValueError('MARKER_METADATA_MISSING')
            prepared.append((path, original, row['preimage_mode'], metadata))
        if status in ('COMMITTED', 'ROLLED_BACK', 'RECOVERED_ROLLBACK'):
            # NO_PENDING is a verified complete combination, never blind status trust.
            return {'status': 'NO_PENDING_INSTALL_RECOVERY', 'verified_state': status}
        journal.setdefault('rollback_from', status)
        journal['status'] = 'ROLLBACK_PREPARED'
        # Re-ACK the intent before any recovery write, including an earlier unknown ACK.
        atomic(journal_path, (json.dumps(journal, sort_keys=True, indent=2)+'\n').encode())
        for path, original, mode, metadata in reversed(prepared):
            if original is None:
                if path.exists():
                    path.unlink()
            else:
                if metadata is not None:
                    if path.read_bytes() != original:
                        atomic_marker(path, original, metadata)
                else:
                    atomic(path, original, mode)
        journal['status'] = 'RECOVERED_ROLLBACK'
        atomic(journal_path, (json.dumps(journal, sort_keys=True, indent=2)+'\n').encode())
        return {'status': 'RECOVERED_ROLLBACK', 'transaction': journal['transaction']}


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', default='/opt/quant-fabric')
    ap.add_argument('--source')
    ap.add_argument('--config')
    ap.add_argument('--expected-observer-sha256')
    ap.add_argument('--expected-receiver-sha256')
    ap.add_argument('--recover-transaction')
    ap.add_argument('--lock', default='/run/lock/quant-fabric-canonical-control-cycle.lock')
    args = ap.parse_args()
    if args.recover_transaction:
        result = recover(args.root, args.recover_transaction, args.lock)
    else:
        if not all((args.source, args.config, args.expected_observer_sha256)):
            ap.error('install requires source, config and expected observer SHA256')
        result = install(args.root, args.source, args.config, args.expected_observer_sha256,
                         args.lock, args.expected_receiver_sha256)
    print(json.dumps(result, sort_keys=True))
