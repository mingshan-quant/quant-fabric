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

FUNCTION = '''\n\ndef run_github_delivery_consumer(root, python, *, runner=subprocess.run):
    config = Path(root)/'09_configs/github-delivery/receiver.json'
    script = Path(root)/'10_scripts/hub_github_delivery.py'
    if not config.exists() or not script.exists():
        return {'status': 'NOT_CONFIGURED'}
    try:
        result = runner([str(python), str(script), '--config', str(config)],
                        capture_output=True, text=True, timeout=50,
                        env={**os.environ, 'QF_DELIVERY_TRIGGER': 'hub_cognitive_observer'})
        if len(result.stdout) > 65536:
            raise ValueError('OUTPUT_LIMIT')
        payload = json.loads(result.stdout)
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


def install(root, source, config, expected, lock_path):
    root, source, config = map(Path, (root, source, config))
    target = root/'10_scripts/hub_cognitive_observer.py'
    if any(p.is_symlink() for path in (root, target, source, config) for p in (path, *path.parents)):
        raise ValueError('SYMLINK_PATH')
    with Path(lock_path).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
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
        live_config = root/'09_configs/github-delivery/receiver.json'
        if live_config.exists() and live_config.read_bytes() != config_raw:
            raise ValueError('CONFIG_CONFLICT')
        report = root/'04_reports/github_delivery_receiver_install'
        report.mkdir(parents=True, exist_ok=True)
        preimage = report/('observer-'+sha(before)+'.py')
        if preimage.exists() and preimage.read_bytes() != before:
            raise ValueError('PREIMAGE_CONFLICT')
        if not preimage.exists():
            atomic(preimage, before)
        atomic(root/'10_scripts/hub_github_delivery.py', script_raw)
        atomic(live_config, config_raw)
        atomic(target, after, target.stat().st_mode & 0o777)
        receipt = {'schema': 'quant-fabric/github-receiver-install/1',
                   'installed_at_utc': datetime.now(timezone.utc).isoformat(),
                   'observer_preimage_sha256': sha(before), 'observer_sha256': sha(after),
                   'receiver_sha256': sha(script_raw), 'config_sha256': sha(config_raw),
                   'preimage': str(preimage), 'scheduler_added': False,
                   'production_execution': False, 'independent_acceptance': False}
        atomic(report/'receipt.json', (json.dumps(receipt, sort_keys=True, indent=2)+'\n').encode())
        return receipt


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', default='/opt/quant-fabric')
    ap.add_argument('--source', required=True)
    ap.add_argument('--config', required=True)
    ap.add_argument('--expected-observer-sha256', required=True)
    ap.add_argument('--lock', default='/run/lock/quant-fabric-canonical-control-cycle.lock')
    args = ap.parse_args()
    print(json.dumps(install(args.root, args.source, args.config, args.expected_observer_sha256, args.lock), sort_keys=True))
