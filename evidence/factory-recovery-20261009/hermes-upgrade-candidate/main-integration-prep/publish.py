"""Narrow Main-operated CAS publication. Never controls a service or a window.

CAS is serialized by publication.lock. Main must coordinate all current publishers
of these seven files and root crontab on that lock for the duration of each command.
This is not a kernel compare-and-rename primitive against uncoordinated writers.
"""
import argparse
import base64
import fcntl
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from capture import PATHS, digest, read_file

HERE = Path(__file__).resolve().parent


def decode(image):
    data = base64.b64decode(image['data_b64'], validate=True)
    if digest(data) != image['sha256']:
        raise RuntimeError('PAYLOAD_HASH_MISMATCH')
    return data


def same(actual, expected):
    return actual == expected


def generation(path):
    try:
        s = os.stat(path, follow_symlinks=False)
    except FileNotFoundError:
        return None
    return [s.st_dev, s.st_ino, s.st_mtime_ns, s.st_ctime_ns, s.st_size]


def assert_alias(obj):
    logical = obj['logical_path']
    link = os.readlink(logical) if os.path.islink(logical) else None
    if link != obj['link'] or os.path.realpath(logical) != obj['path']:
        raise RuntimeError('ALIAS_DRIFT: ' + logical)


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_file(obj, before, after, expected_generation, hook=lambda: None):
    path = Path(obj['path'])
    assert_alias(obj)
    if not same(read_file(str(path)), before) or generation(path) != expected_generation:
        raise RuntimeError('FILE_CAS_DRIFT: ' + str(path))
    if same(before, after):
        return False
    temporary = None
    try:
        if after['exists']:
            fd, temporary = tempfile.mkstemp(prefix='.hermes-C1-publish-', dir=path.parent)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(decode(after))
                stream.flush()
                os.fchown(stream.fileno(), after['uid'], after['gid'])
                os.fchmod(stream.fileno(), after['mode'])
                for key, value in after['xattrs'].items():
                    os.setxattr(stream.fileno(), key, base64.b64decode(value))
                os.fsync(stream.fileno())
            if read_file(temporary) != after:
                raise RuntimeError('STAGED_METADATA_MISMATCH')
        hook()
        assert_alias(obj)
        if read_file(str(path)) != before or generation(path) != expected_generation:
            raise RuntimeError('FILE_CAS_DRIFT_BEFORE_RENAME: ' + str(path))
        # The publication lease is the serialization boundary, not this comparison.
        if not after['exists']:
            path.unlink()
        elif not before['exists']:
            os.link(temporary, path)  # Atomic no-clobber creation.
        else:
            os.replace(temporary, path)
            temporary = None
        sync_dir(path.parent)
        if read_file(str(path)) != after:
            raise RuntimeError('POST_WRITE_DRIFT: ' + str(path))
        return True
    finally:
        # Only our mkstemp name is reclaimed, never an installation or staged tree.
        if temporary is not None:
            os.unlink(temporary)


class Cron:
    def read(self):
        return subprocess.check_output(['/usr/bin/crontab', '-u', 'root', '-l'], timeout=10)

    def write(self, data):
        subprocess.run(['/usr/bin/crontab', '-u', 'root', '-'], input=data,
                       check=True, timeout=10, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def cron_cas(backend, before, after, hook=lambda: None):
    if backend.read() != before:
        raise RuntimeError('CRON_CAS_DRIFT')
    if before == after:
        return False
    hook()
    if backend.read() != before:
        raise RuntimeError('CRON_CAS_DRIFT_BEFORE_INSTALL')
    backend.write(after)
    if backend.read() != after:
        raise RuntimeError('CRON_POST_WRITE_DRIFT')
    return True


class Journal:
    def __init__(self, path, plan_sha):
        self.path = Path(path)
        self.plan_sha = plan_sha
        self.events = []
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                event = json.loads(line)
                if event['plan_sha256'] != plan_sha:
                    raise RuntimeError('JOURNAL_PLAN_MISMATCH')
                self.events.append(event)

    def record(self, event, **fields):
        value = dict(event=event, utc_ns=time.time_ns(), plan_sha256=self.plan_sha, **fields)
        fd = os.open(self.path, os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        try:
            raw = (json.dumps(value, sort_keys=True) + '\n').encode()
            if os.write(fd, raw) != len(raw):
                raise RuntimeError('JOURNAL_SHORT_WRITE')
            os.fsync(fd)
        finally:
            os.close(fd)
        sync_dir(self.path.parent)
        self.events.append(value)

    def latest(self, key):
        for event in reversed(self.events):
            if event.get('object') == key:
                if event['event'].endswith('_INTENT'):
                    raise RuntimeError('UNFINISHED_INTENT_MANUAL_RECONCILIATION: ' + key)
                return event
        return None


def files_action(plan, journal, restore=False):
    pending = []
    objects = list(reversed(plan['objects'])) if restore else plan['objects']
    # Validate the entire selected closure before making any change.
    for obj in objects:
        assert_alias(obj)
        key = obj['logical_path']
        last = journal.latest(key)
        current = read_file(obj['path'])
        token = generation(obj['path'])
        installed = last is not None and last['event'] == 'FILE_APPLIED'
        expected = obj['after'] if installed else obj['before']
        if current != expected or (last is not None and token != last['generation']):
            raise RuntimeError('FILE_CAS_DRIFT: ' + key)
        if installed == (not restore):
            continue
        pending.append((obj, token))
    for obj, token in pending:
        before, after = (obj['after'], obj['before']) if restore else (obj['before'], obj['after'])
        if before == after:
            continue
        key = obj['logical_path']
        journal.record('FILE_RESTORE_INTENT' if restore else 'FILE_APPLY_INTENT',
                       object=key, generation=token)
        atomic_file(obj, before, after, token)
        journal.record('FILE_RESTORED' if restore else 'FILE_APPLIED', object=key,
                       generation=generation(obj['path']), sha256=after.get('sha256'))


def cron_action(plan, journal, backend, restore=False):
    last = journal.latest('root.crontab')
    paused = last is not None and last['event'] == 'CRON_PAUSED'
    expected = decode(plan['cron']['after' if paused else 'before'])
    if backend.read() != expected:
        raise RuntimeError('CRON_CAS_DRIFT')
    if paused == (not restore):
        return
    desired = decode(plan['cron']['before' if restore else 'after'])
    journal.record('CRON_RESTORE_INTENT' if restore else 'CRON_PAUSE_INTENT', object='root.crontab')
    cron_cas(backend, expected, desired)
    journal.record('CRON_RESTORED' if restore else 'CRON_PAUSED', object='root.crontab',
                   sha256=digest(desired))


def load_plan(expected_sha):
    raw = (HERE / 'PLAN.json').read_bytes()
    if digest(raw) != expected_sha:
        raise RuntimeError('PLAN_HASH_MISMATCH')
    plan = json.loads(raw)
    if sorted(o['logical_path'] for o in plan['objects']) != sorted(PATHS):
        raise RuntimeError('OBJECT_ALLOWLIST_MISMATCH')
    for obj in plan['objects']:
        allowed = obj['logical_path']
        if allowed.endswith('/canonical_delivery_notification_dispatch.py'):
            allowed = '/opt/quant-fabric/09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py'
        if obj['path'] != allowed:
            raise RuntimeError('PHYSICAL_TARGET_NOT_ALLOWED')
        for side in ('before', 'after'):
            if obj[side]['exists']:
                decode(obj[side])
    decode(plan['cron']['before'])
    decode(plan['cron']['after'])
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'publish-consumers', 'restore-consumers',
                                         'pause-cron', 'restore-cron'])
    parser.add_argument('--plan-sha256', required=True)
    parser.add_argument('--main-coordinated-publication', action='store_true')
    args = parser.parse_args()
    plan = load_plan(args.plan_sha256)
    if args.action == 'check':
        out = []
        for obj in plan['objects']:
            assert_alias(obj)
            current = read_file(obj['path'])
            out.append({'path': obj['path'], 'before': current == obj['before'],
                        'after': current == obj['after'], 'sha256': current.get('sha256')})
        cron = Cron().read()
        print(json.dumps({'files': out, 'cron_before': cron == decode(plan['cron']['before']),
                          'cron_after': cron == decode(plan['cron']['after']),
                          'window_activated': False}, indent=2))
        if any(not (o['before'] or o['after']) for o in out) or cron not in [
                decode(plan['cron']['before']), decode(plan['cron']['after'])]:
            raise RuntimeError('READONLY_CHECK_DRIFT')
        return
    if not args.main_coordinated_publication:
        raise RuntimeError('MAIN_MUST_COORDINATE_CURRENT_PUBLISHERS_ON_PUBLICATION_LOCK')
    fd = os.open(HERE / 'publication.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        journal = Journal(HERE / 'publication.journal.jsonl', args.plan_sha256)
        if not journal.events:
            journal.record('PREPARED', window_activated=False)
        if args.action.endswith('consumers'):
            files_action(plan, journal, restore=args.action.startswith('restore'))
        else:
            cron_action(plan, journal, Cron(), restore=args.action.startswith('restore'))
        journal.record('COMMAND_RETURNED', command=args.action, window_activated=False)
        print(json.dumps({'command': args.action, 'result': 'OBJECT_OPERATIONS_RECORDED',
                          'window_activated': False, 'production_health_claimed': False}))
    finally:
        os.close(fd)


if __name__ == '__main__':
    main()
