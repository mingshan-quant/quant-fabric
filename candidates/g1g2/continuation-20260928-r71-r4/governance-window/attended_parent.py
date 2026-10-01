#!/usr/bin/env python3
"""One Main-owned attended session. No service actions or automatic failure release."""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import time

sys.dont_write_bytecode = True
SITE_SHA = '1868337d0c662c6df5f7120d5a84b080213e87c571e41a9a631f056ef60282dd'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def pinned(path, digest):
    require(path.is_absolute() and path.resolve(strict=True) == path, 'physical_absolute_path_required')
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == digest, 'input_sha256_changed:' + str(path))
    return raw


def save(path, value):
    raw = (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def run_session(directory, locks, command, timeout, window_ref):
    """Called once. Main must stay attended until the final explicit resolution."""
    require(not os.path.lexists(directory), 'new_parent_control_directory_required')
    directory.mkdir(mode=0o700)
    owner = {'pid': os.getpid(), 'started_ns': time.time_ns(), 'window': window_ref}
    signal_read, signal_write = os.pipe()
    os.set_blocking(signal_write, False)
    previous_wakeup = signal.set_wakeup_fd(signal_write)
    previous = {}
    for signum in (signal.SIGUSR1, signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        previous[signum] = signal.signal(signum, lambda number, frame: None)
    held, child = [], None
    child_started = False
    sequence = 0

    def record(kind, value):
        nonlocal sequence
        sequence += 1
        data = {'event': kind, 'owner': owner, 'utc_ns': time.time_ns(), **value}
        try:
            save(directory / f'{sequence:03d}-{kind}.json', data)
        except BaseException as error:
            data['receipt_write_error'] = repr(error)
        print(json.dumps(data, sort_keys=True), flush=True)

    try:
        for path in locks:
            require(path.resolve(strict=True) == path, 'physical_existing_lock_required')
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            held.append(fd)
            info = os.fstat(fd)
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'invalid_existing_lock')
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        owner['locks'] = [{'path': str(path), 'fd': fd, 'dev': os.fstat(fd).st_dev,
                           'ino': os.fstat(fd).st_ino} for path, fd in zip(locks, held)]
        save(directory / 'owner.json', owner)
    except BaseException:
        for fd in held:
            os.close(fd)
        for signum, handler in previous.items():
            signal.signal(signum, handler)
        signal.set_wakeup_fd(previous_wakeup)
        os.close(signal_read)
        os.close(signal_write)
        raise  # No child was started, so no service operation occurred.

    argv = list(command)
    for path, fd in zip(locks, held):
        argv.extend(['--outer-lock-fd', str(path), str(fd)])
    try:
        with (directory / 'child.stdout').open('xb') as stdout, (directory / 'child.stderr').open('xb') as stderr:
            child = subprocess.Popen(argv, stdout=stdout, stderr=stderr, pass_fds=held, start_new_session=True)
            child_started = True
            record('child-started', {'child_pid': child.pid, 'argv': argv, 'timeout_seconds': timeout})
            try:
                code = child.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                # Kill only the window group. Main's parent and original flocks survive.
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait(timeout=5)
                raise TimeoutError('window_timeout_Main_resolution_required')
        record('child-ended', {'child_pid': child.pid, 'returncode': code,
            'release_automatic': False, 'next': 'Main resolves state, writes resolution.json, sends SIGUSR1'})
    except BaseException as error:
        record('handoff-required', {'error': repr(error), 'child_started': child_started,
            'child_pid': child.pid if child else None, 'release_automatic': False})

    # Event-driven Main handoff, not a polling worker, retry engine or scheduled daemon.
    # Even success waits for Main; no exception-driven finally can drop the flocks.
    while True:
        pending = list(os.read(signal_read, 4096))
        if signal.SIGUSR1 not in pending:
            record('Main-control-required', {'signals': pending, 'release_automatic': False})
            continue
        try:
            require(child is None or child.poll() is not None, 'child_still_running_no_release')
            request = directory / 'resolution.json'
            require(request.resolve(strict=True) == request and request.stat().st_uid == os.geteuid(),
                    'physical_Main_resolution_required')
            resolution_raw = request.read_bytes()
            resolution = json.loads(resolution_raw)
            require(resolution['owner'] == owner and resolution['action'] == 'RELEASE_AFTER_MAIN_RESOLUTION'
                    and resolution['state'] in ('VERIFIED_STOPPED', 'COHERENT_BASELINE', 'QUALIFIED_FINAL'),
                    'explicit_matching_Main_resolution_required')
            ref = resolution['evidence']
            pinned(Path(ref['path']), ref['sha256'])
            # This records Main's real resolution; the keeper never invents or signs one.
            save(directory / 'release.json', {'owner': owner, 'resolution': resolution,
                'resolution_sha256': hashlib.sha256(resolution_raw).hexdigest(),
                'utc_ns': time.time_ns(), 'acceptance': False})
            break
        except BaseException as error:
            record('resolution-rejected', {'error': repr(error), 'release_automatic': False})
    for fd in held:
        os.close(fd)
    for signum, handler in previous.items():
        signal.signal(signum, handler)
    signal.set_wakeup_fd(previous_wakeup)
    os.close(signal_read)
    os.close(signal_write)
    print(json.dumps({'status': 'MAIN_RESOLVED_PARENT_EXIT', 'owner': owner, 'acceptance': False}), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('window', 'window-sha256', 'args-file', 'args-sha256', 'control-dir'):
        p.add_argument('--' + name, required=True)
    p.add_argument('--child-timeout', type=int, default=600)
    args = p.parse_args()
    require(sys.platform.startswith('linux') and 30 <= args.child_timeout <= 1800, 'bounded_Linux_window_required')
    window = Path(args.window)
    pinned(window, args.window_sha256)
    argv = json.loads(pinned(Path(args.args_file), args.args_sha256))
    require(isinstance(argv, list) and all(isinstance(value, str) for value in argv)
            and '--apply' in argv and not any(value.split('=', 1)[0] in
                ('--candidate-preflight', '--_prepare', '--outer-lock-fd') for value in argv),
            'exact_apply_argument_array_required')
    selected = argparse.ArgumentParser(add_help=False)
    selected.add_argument('--site-helper', required=True)
    helper, _ = selected.parse_known_args(argv)
    helper_path = Path(helper.site_helper)
    raw = pinned(helper_path, SITE_SHA)
    spec = importlib.util.spec_from_loader('reviewed_site_helper', loader=None)
    site = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(helper_path), 'exec'), site.__dict__)
    control = Path(args.control_dir)
    require(control.is_absolute() and control.parent == site.HB / 'governance-site-r4'
            and control.parent.resolve(strict=True) == control.parent, 'bounded_parent_evidence_location')
    run_session(control, site.LOCKS, [site.PYTHON, '-I', '-B', str(window), *argv], args.child_timeout,
                {'path': str(window), 'sha256': args.window_sha256,
                 'args_file': args.args_file, 'args_sha256': args.args_sha256})


if __name__ == '__main__':
    main()
