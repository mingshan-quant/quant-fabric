"""Own only this drill's detached process and regenerable scratch."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time

B = Path(__file__).resolve().parent
S = B.parent
HOME = Path('/opt/quant-fabric/09_configs/hermes')
OLD = Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912')
scratch = B / 'scratch'
child = None


def save(name, data):
    tmp = B / (name + '.tmp')
    tmp.write_text(json.dumps(data, indent=2) + '\n')
    os.replace(tmp, B / name)


def available():
    fs = os.statvfs(B)
    return fs.f_bavail * fs.f_frsize


def stat_id(path):
    stat = path.stat()
    return [stat.st_dev, stat.st_ino]


def stop_own(signum=None, frame=None):
    if child is not None and child.poll() is None:
        os.killpg(child.pid, signal.SIGTERM)
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait()
    if signum is not None:
        raise RuntimeError('OWN_DRILL_INTERRUPTED')


def main():
    global child
    os.umask(0o077)
    assert str(B) == '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/hermes-upgrade/real-restore-drill'
    assert not B.is_symlink() and not scratch.exists()
    assert json.loads((S / 'main-cutover-attempt1/receipt.json').read_text())['phase'] == 'complete'
    assert (S / 'main-cutover-attempt1/exit').read_text().strip() == '0'
    before = json.loads((B / 'preflight.json').read_text())
    assert before['eligible'] and before['capacity_ok']
    inputs = json.loads((B / 'INPUTS.json').read_text())
    for name, digest in inputs.items():
        assert hashlib.sha256((B / name).read_bytes()).hexdigest() == digest
    assert available() > before['free_floor_bytes'] + before['expanded_bytes'] + 256 * 1024**2
    parent_ns = os.readlink('/proc/self/ns/mnt')
    parent_home = stat_id(HOME)
    initial_available = available()
    scratch.mkdir(mode=0o700)
    for name in ('restored-home', 'process-home', 'tmp'):
        (scratch / name).mkdir(mode=0o700)
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, stop_own)
    save('status.json', {'phase': 'RUNNING', 'pid': os.getpid(), 'at': datetime.datetime.now(datetime.timezone.utc).isoformat()})
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(scratch / 'process-home'),
           'TMPDIR': str(scratch / 'tmp'), 'PYTHONDONTWRITEBYTECODE': '1', 'LANG': 'C.UTF-8',
           'OMP_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1'}
    args = ['/usr/bin/unshare', '--mount', '--net', '--fork', str(OLD / 'venv/bin/python'),
            '-I', '-B', str(B / 'worker.py')]
    started = time.monotonic()
    with (B / 'worker.private.log').open('xb') as log:
        child = subprocess.Popen(args, cwd=B, env=env, stdin=subprocess.DEVNULL,
                                 stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            while child.poll() is None:
                time.sleep(2)
                assert available() > before['free_floor_bytes'], 'FREE_SPACE_FLOOR'
                assert time.monotonic() - started < 1200, 'DRILL_TIMEOUT'
            assert child.returncode == 0, 'WORKER_FAILED'
        except BaseException:
            stop_own()
            raise
    result = json.loads((B / 'worker-result.json').read_text())
    assert result['status'] == 'ACTUAL_PREIMAGE_FUNCTIONAL_RESTORE_PASS'
    assert os.readlink('/proc/self/ns/mnt') == parent_ns == before['host_mount_ns']
    assert stat_id(HOME) == parent_home and stat_id(HOME) != stat_id(scratch / 'restored-home')
    pre_cleanup_free = available()
    scratch_bytes = int(subprocess.check_output(['du', '-sxB1', str(scratch)], text=True).split()[0])
    assert scratch.resolve() == B / 'scratch' and not scratch.is_symlink()
    assert not os.path.ismount(scratch) and not os.path.ismount(scratch / 'restored-home')
    shutil.rmtree(scratch)
    assert not scratch.exists() and stat_id(HOME) == parent_home
    final_free = available()
    result.update({'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'main_cutover_complete_exit_zero_checked': True, 'worker_exit': child.returncode,
        'parent_mount_namespace_unchanged': True, 'live_home_inode_unchanged': True,
        'scratch_removed_after_pass': True, 'scratch_allocated_before_cleanup': scratch_bytes,
        'scratch_allocated_after_cleanup': 0, 'available_before_drill': initial_available,
        'available_before_cleanup': pre_cleanup_free, 'available_after_cleanup': final_free,
        'observed_cleanup_available_delta': final_free - pre_cleanup_free,
        'filesystem_delta_caveat': 'Other live writers may affect available-space delta; owned scratch is absent',
        'original_preimage_retained': True, 'live_link_config_service_canonical_mutated': False})
    save('result.json', result)
    save('status.json', {'phase': 'PASS_CLEANED', 'pid': os.getpid(), 'at': result['at']})


if __name__ == '__main__':
    try:
        main()
    except BaseException as exc:
        stop_own()
        save('status.json', {'phase': 'FAILED_SCRATCH_RETAINED', 'pid': os.getpid(),
             'error_type': type(exc).__name__, 'at': datetime.datetime.now(datetime.timezone.utc).isoformat()})
        raise SystemExit(1)
