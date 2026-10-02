#!/usr/bin/env python3
"""CAS-install the custody-only organ into the existing Hub observer."""
import argparse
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


def install(root, source, config, expected, lock_path, expected_receiver=None):
    root, source, config = map(Path, (root, source, config))
    target = root/'10_scripts/hub_cognitive_observer.py'
    script_target = root/'10_scripts/hub_github_delivery.py'
    live_config = root/'09_configs/github-delivery/receiver.json'
    report = root/'04_reports/github_delivery_receiver_install'
    if any(p.is_symlink() for path in (root, target, source, config, script_target, live_config, report, Path(lock_path))
           for p in (path, *path.parents)):
        raise ValueError('SYMLINK_PATH')
    with Path(lock_path).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for pending in report.glob('transaction-*.json'):
            if pending.is_symlink() or pending.stat().st_size > 65536:
                raise ValueError('INSTALL_JOURNAL_INVALID')
            if json.loads(pending.read_text()).get('status') == 'PREPARED':
                raise ValueError('PENDING_INSTALL_RECOVERY_REQUIRED')
        before = target.read_bytes()
        if sha(before) != expected:
            raise ValueError('OBSERVER_CAS_MISMATCH')
        after = patch(before)
        script_raw = source.read_bytes()
        compile(script_raw, 'hub_github_delivery.py', 'exec')
        config_raw = config.read_bytes()
        cfg = json.loads(config_raw)
        if cfg.get('enabled') is not True or cfg.get('production_execution') is not False:
            raise ValueError('CONFIG_SCOPE')
        if live_config.exists() and live_config.read_bytes() != config_raw:
            raise ValueError('CONFIG_CONFLICT')
        if script_target.exists() and script_target.read_bytes() != script_raw and sha(script_target.read_bytes()) != expected_receiver:
            raise ValueError('RECEIVER_CAS_MISMATCH')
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
        journal = {'schema': 'quant-fabric/github-receiver-install-transaction/2', 'status': 'PREPARED',
                   'transaction': transaction, 'targets': [{'path': str(path), 'new_sha256': sha(raw),
                     'preimage_sha256': sha(originals[path][0]) if originals[path] else None,
                     'preimage_mode': originals[path][1] if originals[path] else None} for path, raw in new_bytes.items()]}
        atomic(journal_path, (json.dumps(journal, sort_keys=True, indent=2)+'\n').encode())
        try:
            for path, raw in new_bytes.items():
                atomic(path, raw, originals[path][1] if originals[path] else 0o600)
            journal['status'] = 'COMMITTED'
            atomic(journal_path, (json.dumps(journal, sort_keys=True, indent=2)+'\n').encode())
        except Exception:
            for path, raw in reversed(list(new_bytes.items())):
                if path.exists() and path.read_bytes() == raw:
                    if originals[path] is None:
                        path.unlink()
                    else:
                        atomic(path, *originals[path])
            journal['status'] = 'ROLLED_BACK'
            atomic(journal_path, (json.dumps(journal, sort_keys=True, indent=2)+'\n').encode())
            raise
        return receipt


def recover(root, journal_path, lock_path):
    root, journal_path = Path(root), Path(journal_path)
    report = root/'04_reports/github_delivery_receiver_install'
    allowed = {root/'10_scripts/hub_github_delivery.py', root/'10_scripts/hub_cognitive_observer.py',
               root/'09_configs/github-delivery/receiver.json'}
    if journal_path.parent != report or any(p.is_symlink() for p in (journal_path, *journal_path.parents, Path(lock_path))):
        raise ValueError('RECOVERY_PATH_REJECTED')
    with Path(lock_path).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        journal = json.loads(journal_path.read_text())
        if journal['status'] != 'PREPARED':
            return {'status': 'NO_PENDING_INSTALL_RECOVERY'}
        if journal.get('schema') == 'quant-fabric/github-receiver-install-transaction/2':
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
            original = None
            if row['preimage_sha256']:
                backup = report/('preimage-'+row['preimage_sha256']+'.bin')
                if backup.is_symlink():
                    raise ValueError('SYMLINK_PATH')
                original = backup.read_bytes()
                if sha(original) != row['preimage_sha256']:
                    raise ValueError('RECOVERY_PREIMAGE_MISMATCH')
            prepared.append((path, original, row['preimage_mode']))
        for path, original, mode in reversed(prepared):
            if original is None:
                if path.exists():
                    path.unlink()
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
