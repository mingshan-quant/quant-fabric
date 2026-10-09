"""Bounded read-only capture of the exact integration objects. No imports of consumers."""
import base64
import datetime
import hashlib
import json
import os
import stat
import subprocess

SCRIPTS = '/opt/quant-fabric/10_scripts/'
PATHS = [
    SCRIPTS + 'hermes_generation_dispatch.py',
    SCRIPTS + 'hermes_qq_guard_v2.py',
    SCRIPTS + 'hermes-generation-bindings.json',
    SCRIPTS + 'hermes_qq_patch_guard.py',
    '/etc/systemd/system/hermes-dashboard-cloud-hub.service',
    SCRIPTS + 'canonical_delivery_notification_dispatch.py',
    SCRIPTS + 'qf_knowledge_publication/consumer.py',
]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def stable_stat(s):
    # A read may update relatime; retain write/replacement and ownership identity.
    return (s.st_dev, s.st_ino, s.st_mode, s.st_nlink, s.st_uid, s.st_gid,
            s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def read_file(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return {'exists': False}
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_size > 1024 * 1024:
            raise RuntimeError('NOT_BOUNDED_REGULAR_FILE: ' + path)
        data = os.read(fd, 1024 * 1024 + 1)
        after = os.fstat(fd)
        if stable_stat(before) != stable_stat(after) or stable_stat(os.stat(path, follow_symlinks=False)) != stable_stat(after):
            raise RuntimeError('CAPTURE_DRIFT: ' + path)
        attrs = {k: base64.b64encode(os.getxattr(fd, k)).decode()
                 for k in sorted(os.listxattr(fd))}
        return {'exists': True, 'sha256': digest(data), 'size': len(data),
                'data_b64': base64.b64encode(data).decode(),
                'mode': stat.S_IMODE(before.st_mode), 'uid': before.st_uid,
                'gid': before.st_gid, 'xattrs': attrs}
    finally:
        os.close(fd)


def read_object(path):
    resolved = os.path.realpath(path)
    return {'path': resolved, 'logical_path': path,
            'link': os.readlink(path) if os.path.islink(path) else None,
            'image': read_file(resolved)}


if __name__ == '__main__':
    cron = subprocess.check_output(['/usr/bin/crontab', '-u', 'root', '-l'], timeout=10)
    result = {'schema': 1, 'captured_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'files': {p: read_object(p) for p in PATHS},
              'cron': {'sha256': digest(cron), 'data_b64': base64.b64encode(cron).decode()},
              'dashboard': subprocess.check_output(['systemctl', 'show',
                  'hermes-dashboard-cloud-hub.service', '-p', 'ActiveState', '-p', 'MainPID'],
                  timeout=10).decode(),
              'spool': read_file('/var/spool/cron/root')}
    if subprocess.check_output(['/usr/bin/crontab', '-u', 'root', '-l'], timeout=10) != cron:
        raise RuntimeError('CRON_CAPTURE_DRIFT')
    print(json.dumps(result, indent=2, sort_keys=True))
