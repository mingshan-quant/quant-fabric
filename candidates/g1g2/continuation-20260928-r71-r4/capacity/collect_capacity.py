#!/usr/bin/env python3
"""One-shot metadata intake. Writes only a new manifest; never a consumer proof."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import time

ROOT = Path('/opt/quant-fabric')
def identity(s):
    return {k: getattr(s, 'st_' + k) for k in ('dev', 'ino', 'mode', 'size', 'nlink', 'ctime_ns', 'mtime_ns', 'blocks')}

def collect(item, device, deadline):
    result = dict(item, status='METADATA_ONLY', released_bytes=None)
    p = Path(item['path'])
    try:
        before = p.lstat()
        result.update(identity=identity(before), same_filesystem=before.st_dev == device)
        if stat.S_ISLNK(before.st_mode):
            result.update(link_target=os.readlink(p), status='LINK_NOT_FOLLOWED')
            return result
        if item['mode'] == 'metadata':
            return result
        if p.resolve(strict=True) != p or before.st_dev != device:
            raise ValueError('alias_or_other_filesystem')
        if item['mode'] == 'hash':
            fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, 'rb') as f:
                if not stat.S_ISREG(before.st_mode) or before.st_size > 131072:
                    raise ValueError('not_bounded_code_file')
                raw = f.read(131073)
                if len(raw) > 131072 or identity(os.fstat(f.fileno())) != identity(before):
                    raise ValueError('code_changed_or_oversized')
            result['sha256'] = hashlib.sha256(raw).hexdigest()
        elif item['mode'] == 'du':
            budget = min(2.0, deadline - time.monotonic())
            if budget <= 0:
                raise ValueError('intake_time_budget')
            run = subprocess.run(['du', '-sx', '-B1', '--', str(p)], timeout=budget,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False)
            if run.returncode:
                raise ValueError('du_incomplete_exit_' + str(run.returncode))
            result['one_target_du_allocated_bytes_not_release'] = int(run.stdout.split()[0])
            result['status'] = 'ESTIMATE_ONLY_NOT_CONSUMER_PROOF'
        elif item['mode'] == 'dnf':
            result['dbcache_files'] = []
            with os.scandir(p) as entries:
                for count, entry in enumerate(entries):
                    if count >= 512 or time.monotonic() >= deadline:
                        raise ValueError('dnf_listing_budget')
                    if re.fullmatch(r'.+\.(solv|solvx)', entry.name):
                        s = entry.stat(follow_symlinks=False)
                        if not stat.S_ISREG(s.st_mode) or s.st_dev != device:
                            raise ValueError('dnf_nonregular_or_other_filesystem')
                        result['dbcache_files'].append(dict(path=entry.path, identity=identity(s)))
            result['status'] = 'TOP_LEVEL_SAMPLE_NOT_RECURSIVE_NATIVE_MANIFEST'
        if identity(p.lstat()) != identity(before):
            raise ValueError('target_changed_during_intake')
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired) as exc:
        result.update(status='UNKNOWN', error=type(exc).__name__ + ':' + str(exc)[:240])
    return result

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--inputs', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    if os.uname().sysname != 'Linux' or socket.gethostname() != 'cloud-hub-01':
        raise SystemExit('WRONG_HOST_NO_COLLECTION')
    with open(args.inputs, 'rb') as f:
        raw = f.read(32769)
    if len(raw) > 32768:
        raise SystemExit('INPUT_TOO_LARGE')
    config, dest = json.loads(raw), Path(args.output).absolute()
    targets = config['targets']
    if dest.parent.resolve() != dest.parent or not 1 <= len(targets) <= 16 or any(dest == Path(x['path']) or Path(x['path']) in dest.parents for x in targets):
        raise SystemExit('INVALID_COUNT_OR_OUTPUT_INSIDE_TARGET')
    deadline, v, device = time.monotonic() + 12, os.statvfs(ROOT), ROOT.stat().st_dev
    used, available = (v.f_blocks - v.f_bfree) * v.f_frsize, v.f_bavail * v.f_frsize
    report = dict(scope=config['scope'], host=socket.gethostname(), utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                  used=used, available=available, denominator=used + available, device=device,
                  net_needed_to_75_percent=max(0, used - (3 * (used + available) // 4)),
                  inputs_sha256=hashlib.sha256(raw).hexdigest(), consumer_proof='NOT_COLLECTED',
                  items=[collect(x, device, deadline) for x in targets])
    body = (json.dumps(report, sort_keys=True, indent=2) + '\n').encode()
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    print(json.dumps(dict(manifest=str(dest), sha256=hashlib.sha256(body).hexdigest(), bytes=len(body),
                         unknown=sum(x['status'] == 'UNKNOWN' for x in report['items']), consumer_proof='NOT_COLLECTED')))

if __name__ == '__main__':
    main()
