#!/usr/bin/env python3
"""Real installed DNF lock falsifiers, exclusively in the owned fixture."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import time
import dnf.exceptions
import dnf.lock

OWN = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/storage/native-dnf')
assert OWN.resolve() == OWN
run = OWN/('lock-tests-'+str(int(time.time())))
run.mkdir(mode=0o700)
builders = [dnf.lock.build_metadata_lock, dnf.lock.build_download_lock, dnf.lock.build_rpmdb_lock]
locks = [f(str(run), True) for f in builders]
with locks[0] and locks[1] and locks[2]:
    actual = [Path(lock.target).exists() for lock in locks]
    assert actual == [False, False, True]
with ExitStack() as stack:
    for lock in locks:
        stack.enter_context(lock)
    assert all(Path(lock.target).exists() for lock in locks)
results = []
for build in builders:
    read_ready, write_ready = os.pipe()
    read_release, write_release = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(read_ready)
        os.close(write_release)
        with build(str(run), True):
            os.write(write_ready, b'1')
            os.read(read_release, 1)
        os._exit(0)
    os.close(write_ready)
    os.close(read_release)
    try:
        assert os.read(read_ready, 1) == b'1'
        blocked = False
        try:
            with build(str(run), True):
                raise AssertionError('another PID entered a held native lock')
        except dnf.exceptions.LockError:
            blocked = True
        assert blocked
        results.append({'lock': build.__name__, 'competing_process_blocked': True})
    finally:
        os.write(write_release, b'1')
        os.close(write_release)
        os.close(read_ready)
        child, status = os.waitpid(pid, 0)
        assert status == 0
receipt = {'status': 'PASS', 'fixture': str(run), 'boolean_with_acquired_only_last': actual,
           'exitstack_acquired_all_three': True, 'native_contention': results, 'production_locks_used': False}
raw = json.dumps(receipt, indent=2, sort_keys=True)+'\n'
(run/'receipt.json').write_text(raw)
print(raw)
