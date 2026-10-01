"""Bounded Hermes-only stable cutover using the existing maintenance contract."""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime, timezone

B = Path(__file__).resolve().parent
R = Path('/opt/quant-fabric')
D = R / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
S = B / 'hermes-upgrade'
HOME = R / '09_configs/hermes'
LINK = R / '06_services/hermes/hermes-agent'
OLD = LINK.parent / 'hermes-agent-v0.21.2-939e45c91d75-20260912'
NEW = LINK.parent / 'hermes-agent-v0.21.3-345cd2b057a45-20260919'
OLD_SHA = '939e45c91d751fadd94dcd1b873ac3cb44846213'
SHA = '345cd2b057a452236de401d3534b8502a7465e8d'
UNIT = 'hermes-gateway-cloud-hub.service'
RUN = S / 'main-cutover-attempt1'
TX = S / 'main-upgrade-attempt1'
sys.path.insert(0, str(D / 'hermes-upgrade'))
from hermes_interlock import Interlock
sys.path.insert(0, str(S))
from target_guard import identity
from transaction import production_gate, atomic

events = []
markers = {}
phase = 'preflight'
tick = None
interlock = None
stopped = candidate_started = released = False
started = time.monotonic()
refresh_stop = threading.Event()
refresh_errors = []
digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()


def command(*args, timeout=30):
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=timeout).strip()


def emit(event, **values):
    row = dict(event=event, at=datetime.now(timezone.utc).isoformat(),
               elapsed_seconds=round(time.monotonic() - started, 3), **values)
    events.append(row)
    print(json.dumps(row), flush=True)
    if RUN.exists():
        atomic(RUN / 'receipt.json', dict(phase=phase, events=events))


def service():
    return dict(x.split('=', 1) for x in command('systemctl', 'show', UNIT,
        '-p', 'MainPID', '-p', 'ActiveState', '-p', 'NRestarts', '-p', 'KillMode').splitlines())


def runtime():
    value = json.loads((HOME / 'gateway_state.json').read_bytes())
    return {k: value.get(k) for k in ('pid', 'code_sha', 'code_version', 'active_agents',
                                     'gateway_state', 'session_store', 'platforms')}


def guard():
    assert not refresh_errors, 'interlock_refresh_failed'
    fs = os.statvfs(HOME)
    assert fs.f_bavail * fs.f_frsize > 6 * 1024**3, 'recovery_space_floor'
    if interlock:
        interlock.refresh()


def refresh():
    while not refresh_stop.wait(2):
        try:
            path = Path('/tmp/quant_fabric_qq_soul_healthcheck.lock')
            pin = interlock.owned.get(path)
            if pin:
                assert digest(path) == pin
                os.utime(path, None)
        except Exception as exc:
            refresh_errors.append(type(exc).__name__)
            return


def own_marker(name, value):
    path = HOME / name
    with path.open('xb') as stream:
        stream.write(json.dumps(value).encode())
        stream.flush()
        os.fsync(stream.fileno())
    markers[name] = digest(path)


def clear_markers():
    for name, pin in reversed(list(markers.items())):
        path = HOME / name
        assert digest(path) == pin, 'maintenance_ownership_changed'
        path.unlink()
    markers.clear()


def lock_tick():
    global tick
    assert tick is None
    tick = (HOME / 'cron/.tick.lock').open('a')
    end = time.monotonic() + 30
    while True:
        try:
            fcntl.flock(tick, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            guard()
            assert time.monotonic() < end, 'cron_in_flight'
            time.sleep(.5)


def unlock_tick():
    global tick
    if tick:
        fcntl.flock(tick, fcntl.LOCK_UN)
        tick.close()
        tick = None


native_kernels = {}
KERNEL_SHA = 'cd41f741e141edfed822ffb594300b7cb110500ee9c16f9f97646aff5375a69a'
KERNEL_SOURCE_SHA = '1a755c7d56ef4de0a0113e48a708e706e9dd18838e54ed320dc2b711d8e277c5'


def idle_native_kernel(n, parent, pid, args):
    if parent != pid or len(args) != 2 or args[0] != str(OLD / 'venv/bin/python'):
        return False
    script = Path(args[1])
    if (script.name != 'hermes_kernel_runner.py' or script.parent.parent != Path('/tmp')
            or not script.parent.name.startswith('hermes_kernel_') or script.is_symlink()):
        return False
    if digest(script) != KERNEL_SHA or digest(OLD / 'tools/code_kernel.py') != KERNEL_SOURCE_SHA:
        return False
    proc = Path('/proc') / str(n)
    stat = (proc / 'stat').read_text().rsplit(')', 1)[1].split()
    if stat[0] != 'S' or (proc / 'syscall').read_text().split()[:2] != ['0', '0x0']:
        return False
    stdin_pipe = os.readlink(proc / 'fd/0')
    parent_writers = set()
    for fd in (Path('/proc') / str(pid) / 'fd').iterdir():
        with contextlib.suppress(FileNotFoundError):
            flags = next(line.split()[1] for line in
                         (fd.parent.parent / 'fdinfo' / fd.name).read_text().splitlines()
                         if line.startswith('flags:'))
            if int(flags, 8) & 3 == os.O_WRONLY:
                parent_writers.add(os.readlink(fd))
    if not stdin_pipe.startswith('pipe:[') or stdin_pipe not in parent_writers:
        return False
    threads = list((proc / 'task').iterdir())
    if len(threads) != 2:
        return False
    for thread in threads:
        if thread.name == str(n):
            continue
        call = (thread / 'syscall').read_text().split()
        if len(call) < 2 or call[0] != '0':
            return False
        death_fd = int(call[1], 16)
        if death_fd < 3 or os.readlink(proc / 'fd' / str(death_fd)) not in parent_writers:
            return False
    native_kernels[n] = stat[19]
    return True


def wait_native_exit():
    end = time.monotonic() + 15
    while time.monotonic() < end:
        live = []
        for pid, start in native_kernels.items():
            p = Path('/proc') / str(pid) / 'stat'
            with contextlib.suppress(FileNotFoundError):
                stat = p.read_text().rsplit(')', 1)[1].split()
                if stat[19] == start and stat[0] != 'Z':
                    live.append(pid)
        if not live:
            emit('NATIVE_IDLE_KERNELS_EXITED', prior_identities=native_kernels,
                 method='native_parent_shutdown_no_direct_signal')
            return
        time.sleep(.2)
    raise RuntimeError('native_kernel_outlived_gateway_no_state_transition')


def idle_children(pid):
    records = {}
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():
            continue
        with contextlib.suppress(FileNotFoundError, PermissionError):
            args = [x.decode() for x in (p / 'cmdline').read_bytes().split(b'\0') if x]
            records[int(p.name)] = (int((p / 'stat').read_text().rsplit(')', 1)[1].split()[1]), args)
    descendants = {pid}
    while True:
        more = {n for n, (parent, _) in records.items() if parent in descendants} - descendants
        if not more:
            break
        descendants |= more
    for n in descendants - {pid}:
        parent, args = records[n]
        tee = (len(args) == 3 and Path(args[0]).name == 'tee' and args[1] == '-a'
               and args[2] in (str(R / '05_logs/hermes/gateway.log'), str(R / '05_logs/hermes/gateway.err')))
        wrapper = (len(args) == 2 and Path(args[0]).name == 'bash'
                   and args[1] == str(R / '10_scripts/hermes_gateway_cloud_hub_run.sh') and parent == pid)
        assert tee or wrapper or idle_native_kernel(n, parent, pid, args), 'active_hermes_child'
    connection = sqlite3.connect((HOME / 'cron/executions.db').as_uri() + '?mode=ro', uri=True, timeout=2)
    try:
        assert connection.execute("SELECT count(*) FROM executions WHERE status IN ('claimed','running')").fetchone()[0] == 0
    finally:
        connection.close()


def wait_state(expected, code, after=0):
    end = time.monotonic() + 120
    while time.monotonic() < end:
        guard()
        state, value = service(), runtime()
        qq = (value.get('platforms') or {}).get('qqbot', {})
        if (state['ActiveState'] == 'active' and value.get('pid') == int(state['MainPID'])
                and value.get('code_sha') == code and value.get('gateway_state') == expected
                and value.get('active_agents') == 0 and (value.get('session_store') or {}).get('status') == 'ok'
                and qq.get('state') == 'connected' and qq.get('writer_pid') == int(state['MainPID'])):
            if not after or (HOME / 'cron/ticker_heartbeat').stat().st_mtime > after:
                return value
        time.sleep(1)
    raise TimeoutError('held_gateway_readiness')


def transaction(mode):
    assert tick is None
    args = [str(OLD / 'venv/bin/python'), '-B', str(S / 'transaction.py'), mode,
            '--home', str(HOME), '--link', str(LINK), '--run', str(TX),
            '--start-block-marker', str(interlock.marker), '--main-integrator-authorized']
    if mode == 'prepare':
        args.append('--apply-home-overlay')
    child = subprocess.Popen(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    atomic(RUN / 'transaction-child.json', dict(pid=child.pid, mode=mode))
    stdout, stderr = child.communicate(timeout=600)
    if child.returncode:
        (RUN / ('transaction-' + mode + '.private.log')).write_text(stdout + stderr)
        raise RuntimeError('code_state_transaction_failed')
    return json.loads(stdout)


def main():
    global phase, interlock, stopped, candidate_started, released
    identity()
    assert B == D / 'economic-loop-ascent-20260919'
    assert LINK.resolve() == OLD and not RUN.exists() and not TX.exists()
    assert command('git', '-C', str(NEW), 'rev-parse', 'HEAD') == SHA
    assert not command('git', '-C', str(NEW), 'status', '--porcelain=v1', '--untracked-files=no')
    assert runtime()['code_sha'] == OLD_SHA and runtime()['active_agents'] == 0
    controls = ['ESTOP', '.drain_request.json', '.update_pending.json', '.update_pending.claimed.json', '.restart_pending.json', '.planned_restart.json']
    assert not any((HOME / name).exists() for name in controls)
    assert not any(p.is_file() for p in (HOME / 'pending_messages').rglob('*'))
    assert not any(p.is_file() for p in (HOME / 'hooks').rglob('*'))
    routes = json.loads((HOME / 'sessions/sessions.json').read_bytes())
    assert not any(v.get('resume_pending') or v.get('restart_interrupted') for v in routes.values() if isinstance(v, dict))
    old_pid = int(service()['MainPID'])
    idle_children(old_pid)
    pins = {str(p): digest(p) for p in [R / '00_root_seed/current_root_package.json',
            R / '10_scripts/hermes_gateway_cloud_hub_run.sh', Path('/etc/systemd/system') / UNIT,
            HOME / 'config.yaml', HOME / '.env']}
    RUN.mkdir(mode=0o700)
    guard()
    emit('PREFLIGHT_OK', old_pid=old_pid, pins=pins)
    interlock = Interlock(RUN, command)
    emit('INTERLOCK', proof=interlock.install())
    threading.Thread(target=refresh, daemon=True).start()
    phase = 'drain'
    own_marker('ESTOP', dict(reason='bounded authorized stable Hermes upgrade', at=datetime.now(timezone.utc).isoformat()))
    epoch = Path('/proc/sys/kernel/random/boot_id').read_text().strip() + ':' + Path('/proc/1/stat').read_text().rsplit(')', 1)[1].split()[19]
    own_marker('.drain_request.json', dict(action='drain', requested_at=datetime.now(timezone.utc).isoformat(),
               principal='CODEX-QUANT-ROOT-ASCENT-20260909', epoch=epoch, suppress_notification=True))
    lock_tick()
    wait_state('draining', OLD_SHA)
    idle_children(old_pid)
    command('systemctl', 'stop', UNIT, timeout=245)
    stopped = True
    emit('STOPPED', proof=interlock.prove_blocked_start())
    unlock_tick()
    wait_native_exit()
    production_gate(HOME, interlock.marker)
    jobs_pin = digest(HOME / 'cron/jobs.json')
    phase = 'code_state'
    emit('CODE_STATE_TRANSACTION', proof=transaction('prepare'))
    phase = 'held_start'
    lock_tick()
    interlock.allow_start()
    wall = time.time()
    command('systemctl', 'start', UNIT, timeout=35)
    stopped, candidate_started = False, True
    state = wait_state('draining', SHA, after=wall)
    pid = int(service()['MainPID'])
    assert (Path('/proc') / str(pid) / 'cwd').resolve() == NEW
    assert digest(HOME / 'cron/jobs.json') == jobs_pin
    assert all(digest(Path(p)) == pin for p, pin in pins.items())
    emit('HELD_RUNTIME_SMOKE', service=service(), runtime=state, cwd=str(NEW), jobs_held_unchanged=True)
    interlock.restore_runtime_gate()
    phase = 'release'
    clear_markers()
    unlock_tick()
    released = True
    state = wait_state('running', SHA, after=wall)
    interlock.release_watchdog()
    phase = 'complete'
    emit('CUTOVER_COMPLETE', runtime=state, service=service(), independent_acceptance=False, economic_attempts=0)


def recover():
    global phase, stopped
    if released:
        emit('POST_RELEASE_OBSERVATION_GAP', preserve_state=True)
        return
    if candidate_started:
        interlock.block_start()
        command('systemctl', 'stop', UNIT, timeout=245)
        stopped = True
    unlock_tick()
    path = RUN / 'transaction-child.json'
    if path.exists():
        child = json.loads(path.read_bytes())
        assert not (Path('/proc') / str(child['pid'])).exists(), 'transaction_still_running_no_rewind'
    state_path = TX / 'state.json'
    tx_phase = json.loads(state_path.read_bytes()).get('phase') if state_path.exists() else None
    pointer = LINK.resolve()
    assert pointer in (OLD, NEW)
    if pointer == NEW:
        assert tx_phase == 'CODE_SWITCHED_HELD_NOT_RELEASED'
        emit('PRE_RELEASE_ROLLBACK', proof=transaction('rollback'))
    elif tx_phase not in (None, 'ROLLED_BACK_BEFORE_RELEASE'):
        raise RuntimeError('unknown_state_transition_no_rewind')
    if interlock:
        interlock.restore_runtime_gate()
    clear_markers()
    if stopped:
        command('systemctl', 'start', UNIT, timeout=35)
        wait_state('running', OLD_SHA)
    if interlock:
        interlock.release_watchdog()
    phase = 'restored_original'
    emit('ORIGINAL_RUNTIME_RESTORED', service=service(), link=str(LINK.resolve()))


if __name__ == '__main__':
    os.umask(0o077)
    rc = 1
    try:
        main()
        rc = 0
    except Exception as exc:
        emit('FAILURE', error_type=type(exc).__name__, frames=[dict(function=x.name, line=x.lineno,
             file=Path(x.filename).name) for x in traceback.extract_tb(exc.__traceback__)])
        if RUN.exists():
            try:
                recover()
            except Exception as failure:
                phase = 'recovery_requires_reconciliation'
                emit('NO_UNSAFE_REWIND', error_type=type(failure).__name__, link=str(LINK.resolve()), service=service())
    finally:
        refresh_stop.set()
        unlock_tick()
        if RUN.exists():
            (RUN / 'exit').write_text(str(rc) + '\n')
    raise SystemExit(rc)

