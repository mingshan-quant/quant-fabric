"""Own one detached archive process group; never signal production processes."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B))
from common import EXPECTED, FLOOR, ROOT, available

NAME = sys.argv[1]
assert NAME in EXPECTED
CASE = B / NAME
child = None


def save(name, data):
    temp = CASE / (name + '.tmp')
    temp.write_text(json.dumps(data, indent=2) + '\n')
    os.replace(temp, CASE / name)


def stop(signum=None, frame=None):
    if child is not None and child.poll() is None:
        os.killpg(child.pid, signal.SIGTERM)
        try:
            child.wait(10)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL); child.wait()
    if signum is not None:
        raise RuntimeError('OWN_ARCHIVE_INTERRUPTED')


def main():
    global child
    os.umask(0o077)
    for name, digest in json.loads((B / 'INPUTS.json').read_text()).items():
        assert hashlib.sha256((B / name).read_bytes()).hexdigest() == digest
    with (B / 'exclusive.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        mnt, net = os.readlink('/proc/self/ns/mnt'), os.readlink('/proc/self/ns/net')
        inode = (ROOT / NAME).stat().st_ino
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, stop)
        save('status.json', {'phase': 'RUNNING', 'pid': os.getpid()})
        python = '/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11'
        args = ['/usr/bin/unshare', '--mount', '--net', '--fork', python, '-I', '-B',
                str(B / 'archive_worker.py'), NAME, mnt, net]
        started = time.monotonic()
        with (CASE / 'worker.private.log').open('xb') as log:
            child = subprocess.Popen(args, cwd=B, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                     start_new_session=True)
            while child.poll() is None:
                time.sleep(2)
                assert available(B) > FLOOR
                assert time.monotonic() - started < 3450
        assert child.returncode == 0
        result = json.loads((CASE / 'result.json').read_text())
        assert result['status'] == 'PASS_CLEANED'
        assert (ROOT / NAME).stat().st_ino == inode
        assert os.readlink('/proc/self/ns/mnt') == mnt and os.readlink('/proc/self/ns/net') == net
        assert not (CASE / 'scratch').exists()
        save('completion.json', {'exit': 0, 'parent_namespace_unchanged': True,
                                'source_inode_unchanged_in_host': True, 'scratch_absent': True})
        save('status.json', {'phase': 'PASS_CLEANED', 'pid': os.getpid(), 'exit': 0})


if __name__ == '__main__':
    try:
        main()
    except BaseException as exc:
        stop()
        save('status.json', {'phase': 'HOLD', 'pid': os.getpid(), 'error_type': type(exc).__name__,
                            'scratch_retained': (CASE / 'scratch').exists()})
        raise SystemExit(1)
