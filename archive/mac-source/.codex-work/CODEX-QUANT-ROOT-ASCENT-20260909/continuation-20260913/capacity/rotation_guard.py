"""Fail closed before logrotate could compress/delete an open diagnostic segment."""
import os
from pathlib import Path
import re
import signal
import stat
import sys

ROOT = Path('/opt/quant-fabric/05_logs/cron')
NAMES = ('canonical_delivery_registry.log', 'research_observer.log', 'fast_fail_precheck.log')


def check_log(path):
    path = Path(path)
    assert path.parent == ROOT and path.name in NAMES, 'OUTSIDE_ALLOWLIST'
    assert ROOT.resolve() == ROOT, 'SYMLINK_PARENT'
    parent = ROOT.stat()
    assert parent.st_uid == 0 and not parent.st_mode & 0o022, 'UNSAFE_LOG_DIRECTORY'
    segment = re.compile(re.escape(path.name) + r'\.[0-9]+(?:\.gz)?$')
    inodes = set()
    for p in ROOT.iterdir():
        if p == path or segment.fullmatch(p.name):
            s = p.lstat()
            assert stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_uid == 0, 'UNSAFE_LOG_OBJECT'
            if p != path:
                inodes.add((s.st_dev, s.st_ino))
    if not inodes:
        return
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            for fd in (proc / 'fd').iterdir():
                try:
                    s = fd.stat()
                except FileNotFoundError:
                    continue
                assert (s.st_dev, s.st_ino) not in inodes, 'OPEN_ROTATED_SEGMENT pid=' + proc.name
        except FileNotFoundError:
            continue


if __name__ == '__main__':
    signal.alarm(15)
    try:
        for target in sys.argv[1:] or [ROOT / name for name in NAMES]:
            check_log(target)
    except Exception as exc:
        print('QF_DIAGNOSTIC_ROTATION_BLOCKED: ' + str(exc), file=sys.stderr)
        raise SystemExit(1)
