"""Finite scratch handle-inheritance qualification, never production process control."""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes as wt
import os
from pathlib import Path
import subprocess
import sys
import time
import types

CASES = ('inherit', 'control')
PS = 'HostCustodyProbe.ps1'
SCHEMA = 'qf_scratch_custody_lifetime_v1'
_UNKNOWN_PROCESSES = []


def need(ok, code):
    if not ok:
        raise ValueError('custody_probe_' + code)


class FileInfo(ctypes.Structure):
    _fields_ = [('attributes', wt.DWORD), ('created', wt.FILETIME), ('accessed', wt.FILETIME),
                ('written', wt.FILETIME), ('volume', wt.DWORD), ('size_hi', wt.DWORD),
                ('size_lo', wt.DWORD), ('links', wt.DWORD), ('index_hi', wt.DWORD), ('index_lo', wt.DWORD)]


class Native:
    def __init__(self):
        need(os.name == 'nt', 'Windows_required')
        self.k = ctypes.WinDLL('kernel32', use_last_error=True)
        def api(name, result, args):
            f = getattr(self.k, name); f.restype, f.argtypes = result, args
            return f
        self.info = api('GetFileInformationByHandle', wt.BOOL, [wt.HANDLE, ctypes.POINTER(FileInfo)])
        self.open = api('OpenProcess', wt.HANDLE, [wt.DWORD, wt.BOOL, wt.DWORD])
        self.close = api('CloseHandle', wt.BOOL, [wt.HANDLE])
        self.times = api('GetProcessTimes', wt.BOOL, [wt.HANDLE, *([ctypes.POINTER(wt.FILETIME)] * 4)])
        self.image = api('QueryFullProcessImageNameW', wt.BOOL,
                         [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)])
        self.wait = api('WaitForSingleObject', wt.DWORD, [wt.HANDLE, wt.DWORD])
        self.code = api('GetExitCodeProcess', wt.BOOL, [wt.HANDLE, ctypes.POINTER(wt.DWORD)])

    def file_identity(self, handle):
        item = FileInfo()
        need(self.info(handle, ctypes.byref(item)), 'file_identity_unknown')
        need(item.links == 1 and not item.attributes & (0x400 | 0x10), 'plain_scratch_required')
        return {'volume': item.volume, 'index_hi': item.index_hi, 'index_lo': item.index_lo,
                'size': (item.size_hi << 32) | item.size_lo, 'links': item.links,
                'write_hi': item.written.dwHighDateTime, 'write_lo': item.written.dwLowDateTime,
                'attributes': item.attributes}

    def birth(self, handle):
        values = [wt.FILETIME() for _ in range(4)]
        need(self.times(handle, *(ctypes.byref(v) for v in values)), 'process_time_unknown')
        return str((values[0].dwHighDateTime << 32) | values[0].dwLowDateTime)

    @contextmanager
    def process(self, pid, created=None, image=None):
        need(type(pid) is int and pid > 0, 'owned_pid_required')
        handle = self.open(0x1000 | 0x100000, False, pid)
        if not handle:
            need(created is not None and ctypes.get_last_error() == 87, 'process_open_unknown')
            yield None
            return
        try:
            if created is not None and self.birth(handle) != created:
                yield None
                return
            if image is not None:
                buffer, length = ctypes.create_unicode_buffer(32768), wt.DWORD(32768)
                need(self.image(handle, 0, buffer, ctypes.byref(length)), 'process_image_unknown')
                need(os.path.normcase(buffer.value) == os.path.normcase(str(image)), 'process_image_changed')
            yield handle
        finally:
            need(self.close(handle), 'process_handle_close_unknown')

    def alive(self, handle):
        if handle is None: return False
        state = self.wait(handle, 0)
        need(state in (0, 258), 'process_wait_unknown')
        return state == 258

    def exit_code(self, handle):
        need(handle is not None and not self.alive(handle), 'exit_unproven')
        code = wt.DWORD()
        need(self.code(handle, ctypes.byref(code)), 'exit_code_unknown')
        return code.value


def paths(h, nonce):
    h.task_identity(nonce, 'execute')
    return h.ROOT / nonce / 'custody-lifetime'


def once(h, fs, path, value):
    need(not path.exists(), 'receipt_exists_no_retry')
    fs.immutable(path, h.encoded(value))


def plan(h, nonce, manifest):
    root = paths(h, nonce)
    value = h.decode(h.read(root / 'intent.json'))
    need(value['schema'] == SCHEMA and value['nonce'] == nonce and value['manifest'] == manifest,
         'intent_binding')
    need(value['cases'] == list(CASES) and 0 < value['expires_at'] - value['created_at'] <= 55,
         'intent_bound')
    return root, value


def stamp(h, p, case):
    return {'schema': SCHEMA, 'nonce': p['nonce'], 'manifest': p['manifest'], 'case': case}


def same(value, expected):
    need(all(value.get(k) == v for k, v in expected.items()), 'receipt_binding')


def await_file(h, path, expires, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end and time.time() < expires:
        if path.exists(): return h.decode(h.read(path))
        time.sleep(0.05)
    raise ValueError('custody_probe_receipt_timeout_UNKNOWN')


def conflict_open(fs, native, sentinel, expected):
    # Request write access for the sharing test but NEVER write/delete/rename.
    # Only a pre-created fixed scratch sentinel may reach this function.
    need(sentinel.name == 'sentinel.bin' and sentinel.parent.name in CASES
         and sentinel.parent.parent.name == 'custody-lifetime', 'scratch_selector')
    fs.fingerprint(sentinel, 4096)
    handle = fs.create(str(sentinel), 0x40000000, 7, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        error = ctypes.get_last_error()
        need(error == 32, 'conflict_not_sharing_violation')
        return {'opened': False, 'winerror': error}
    need(handle not in (None, 0), 'conflict_open_unknown')
    try:
        need(native.file_identity(handle) == expected, 'conflict_object_changed')
    finally:
        need(fs.close(handle), 'scratch_handle_close_unknown')
    return {'opened': True, 'winerror': 0}


def validate_ready(value, expected, identity, digest, child):
    same(value, expected)
    need(value.get('child') == child, 'child_identity_changed')
    proofs = value.get('proofs')
    need(type(proofs) is list and len(proofs) == (1 if expected['case'] == 'inherit' else 0),
         'child_handle_count')
    if proofs:
        proof = proofs[0]
        need(proof.get('identity_before') == identity == proof.get('identity_after')
             and proof.get('sha256') == digest and proof.get('bytes') == identity['size']
             and proof.get('read_from_supplied_handle') is True, 'child_handle_read_unproven')
    need(value.get('supplied_handles_kept_open_until_process_exit') is True, 'child_lifetime_contract')


@contextmanager
def transfer_custody(h, deadline):
    # Unlike ordinary PS commands, this probe intentionally lets its parent end
    # first. Unknown launch/READY never authorizes an early explicit close.
    custody = h.system_custody(deadline)
    held = custody.__enter__()
    state = {'started': False, 'ready_transfer_proven': False}
    try:
        yield held, state
        need(not state['started'] or state['ready_transfer_proven'], 'transfer_unknown')
    except BaseException:
        if state['started']:
            h._RETAINED_CUSTODY.append(custody)
        else:
            custody.__exit__(*sys.exc_info())
        raise
    else:
        custody.__exit__(None, None, None)


def driver(h, nonce, manifest, seed):
    """One synthetic parent, returns normally without waiting for its PS child."""
    h.stage('E_INTENT_READ')
    root, p = plan(h, nonce, manifest)
    case = seed.get('case'); need(case in CASES and set(seed) == {'case'}, 'fixed_driver_seed')
    need(time.time() < p['expires_at'], 'original_observer_required')
    h.parent_boundary(manifest).verify(h, p['runtime_origin'], p['observer']['pid'],
                                        'custody-driver', nonce, manifest)
    folder = root / case
    h.stage('E_SUBJECT_CLOSURE')
    mod = h.subject(manifest)
    h.stage('E_NATIVE_ABI')
    fs = mod.WindowsFiles(); native = Native()
    h.stage('E_DRIVER_SELF_IDENTITY')
    own = h.self_identity()
    h.stage('E_DRIVER_CREATED_RECEIPT', folder / 'driver-created.json')
    recorded = await_file(h, folder / 'driver-created.json', p['expires_at'], 5)
    same(recorded, stamp(h, p, case))
    need(recorded['process'] == {'pid': own['pid'], 'created': own['created']}, 'driver_custody_required')
    h.stage('E_LAUNCH_INTENT_RECEIPT', folder / 'launch-intent.json')
    task = h.decode(h.read(folder / 'launch-intent.json')); same(task, stamp(h, p, case))
    sentinel = folder / 'sentinel.bin'
    h.stage('E_SENTINEL_FINGERPRINT', sentinel)
    need(fs.fingerprint(sentinel, 4096) == task['fingerprint'], 'sentinel_changed')
    child = None
    phase = 'SYSTEM_AND_SCRATCH_CUSTODY'
    try:
        h.stage('E_SYSTEM_CUSTODY', h.SYSTEM_POWERSHELL)
        with transfer_custody(h, time.monotonic() + 18) as (system, transfer):
            h.stage('E_SENTINEL_HANDLE', sentinel)
            with fs.handle(sentinel) as scratch:
                h.stage('E_SYSTEM_CUSTODY_CHECK', h.SYSTEM_POWERSHELL)
                system.check()
                h.stage('E_SENTINEL_HELD_IDENTITY', sentinel)
                identity = native.file_identity(scratch)
                need(identity == task['identity'], 'held_sentinel_changed')
                records = [*system.records, *(([(scratch,)] if case == 'inherit' else []))]
                # Exact existing R2 inheritance function, not a reimplementation.
                h.stage('E_INHERITANCE_HANDLES')
                with h.execution_inheritance(types.SimpleNamespace(records=records)) as startup:
                    handles = startup['startupinfo'].lpAttributeList['handle_list']
                    supplied = [handles[-1]] if case == 'inherit' else []
                    h.stage('E_SYSTEM_COMMAND_PATH', h.SYSTEM_POWERSHELL)
                    command = [str(h.system_ps()), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                               '-File', str(h.PACKAGE / PS), '-Nonce', nonce, '-ManifestSHA', manifest, '-Case', case]
                    h.stage('E_CHILD_SEED_ENCODE')
                    message = dict(stamp(h, p, case), handles=supplied, identity=identity,
                        sha256=task['fingerprint']['sha256'], driver={'pid': own['pid'], 'created': own['created']},
                        expires_at=min(p['expires_at'], int(time.time()) + 20))
                    raw = h.encoded(message); need(len(raw) < 8192, 'child_seed_bound')
                    h.stage('E_CHILD_SEED_RECEIPT', folder / 'child-seed.json')
                    once(h, fs, folder / 'child-seed.json', message)
                    phase = 'PS_LAUNCH_INTENT_NO_RETRY'
                    h.stage(phase)
                    transfer['started'] = True
                    child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL, env=h.environment(folder), cwd=str(h.PACKAGE),
                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), **startup)
                    h.stage('E_PS_CHILD_IDENTITY')
                    with native.process(child.pid, image=h.SYSTEM_POWERSHELL) as process:
                        need(process is not None, 'child_creation_unknown')
                        child_id = {'pid': child.pid, 'created': native.birth(process)}
                    h.stage('E_CHILD_CREATED_RECEIPT', folder / 'child-created.json')
                    once(h, fs, folder / 'child-created.json', dict(stamp(h, p, case), process=child_id))
                    phase = 'PS_CREATED_WAIT_READY'
                    h.stage('E_INHERITANCE_DUPLICATE_CLOSE')
                h.stage(phase, folder / 'ready.json')
                ready = await_file(h, folder / 'ready.json', message['expires_at'], 8)
                validate_ready(ready, stamp(h, p, case), identity, task['fingerprint']['sha256'], child_id)
                h.stage('E_PS_CHILD_LIVENESS')
                need(child.poll() is None, 'child_ended_before_parent')
                h.stage('E_SYSTEM_CUSTODY_RECHECK', h.SYSTEM_POWERSHELL)
                system.check()
                transfer['ready_transfer_proven'] = True
                h.stage('E_CUSTODY_RELEASE')
        # All ORIGINAL parent sentinel handles and temporary duplicates are now
        # closed. PS keeps inherited copies until its own bounded natural exit.
        return dict(stamp(h, p, case), phase='SYNTHETIC_DRIVER_NATURAL_EXIT', child=child_id,
                    driver={'pid': own['pid'], 'created': own['created']})
    except BaseException as exc:
        if child is not None: _UNKNOWN_PROCESSES.append(child)
        once(h, fs, folder / 'driver-failure.json', dict(stamp(h, p, case), phase=phase,
             exception_class=type(exc).__name__, automatic_retry=False, child_exit='NOT_ASSUMED'))
        raise


def observe_case(h, fs, root, p, case, seed, native):
    folder = root / case; folder.mkdir(exist_ok=False)
    sentinel = folder / 'sentinel.bin'
    fs.immutable(sentinel, ('fixed-custody-sentinel-' + case + '\n').encode())
    fingerprint = fs.fingerprint(sentinel, 4096)
    with fs.handle(sentinel) as handle: identity = native.file_identity(handle)
    before = conflict_open(fs, native, sentinel, identity)
    need(before['opened'], 'baseline_not_openable')
    expected = stamp(h, p, case)
    once(h, fs, folder / 'launch-intent.json', dict(expected, fingerprint=fingerprint, identity=identity,
                                                   max_attempts=1, baseline=before))
    h.stage('CUSTODY_PROBE_' + case.upper() + '_LAUNCH', sentinel)
    command = [seed['python'], '-I', '-S', '-B', str(h.PACKAGE / 'qf_host_native_qualification.py'),
               '--role', 'custody-driver', '--nonce', p['nonce'], '--manifest', p['manifest']]
    with fs.handle(Path(seed['python'])):
        need(fs.fingerprint(Path(seed['python']), 134217728) == seed['python_identity'], 'python_changed')
        need(h.parent_boundary(p['manifest']).origin() == p['runtime_origin'], 'observer_changed')
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=h.environment(folder), cwd=str(h.PACKAGE), creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    try:
        with native.process(process.pid, image=seed['python']) as handle:
            need(handle is not None, 'driver_creation_unknown')
            driver_id = {'pid': process.pid, 'created': native.birth(handle)}
        once(h, fs, folder / 'driver-created.json', dict(expected, process=driver_id))
        h.stage('CUSTODY_PROBE_' + case.upper() + '_DRIVER_RESPONSE', sentinel)
        remaining = min(25, p['expires_at'] - time.time())
        need(remaining > 0, 'deadline_UNKNOWN')
        out, err = process.communicate(h.encoded({'case': case}), timeout=remaining)
        need(len(out) <= 8192 and len(err) <= 8192, 'driver_output_bound')
        once(h, fs, folder / 'driver-returned.json', dict(expected, process=driver_id,
             exit_code=process.returncode, stdout_sha256=h.sha(out), stderr_sha256=h.sha(err)))
        if process.returncode != 0 and out:
            # Preserve a structured child first cause, never infer NO_SEND from exit.
            failure = h.decode(out)
            need(failure.get('nonce') == p['nonce'] and failure.get('qualification_manifest_sha256') == p['manifest']
                 and failure.get('status_ok') is False and failure.get('native_Windows_pass') is False,
                 'failed_driver_receipt_binding')
            once(h, fs, folder / 'driver-first-failure.json', dict(expected, failure=failure))
        need(process.returncode == 0, 'driver_exit_UNKNOWN')
        receipt = h.decode(out); same(receipt, expected)
        need(receipt['driver'] == driver_id and receipt['phase'] == 'SYNTHETIC_DRIVER_NATURAL_EXIT',
             'driver_return_binding')
        once(h, fs, folder / 'driver-exited.json', dict(expected, process=driver_id, exit_code=0,
                                                       stdout_sha256=h.sha(out), stderr_sha256=h.sha(err)))
        child_record = h.decode(h.read(folder / 'child-created.json')); same(child_record, expected)
        need(receipt['child'] == child_record['process'], 'child_record_mismatch')
        child_id = receipt['child']
        ready = h.decode(h.read(folder / 'ready.json'))
        validate_ready(ready, expected, identity, fingerprint['sha256'], child_id)
        with native.process(child_id['pid'], child_id['created'], h.SYSTEM_POWERSHELL) as child_handle:
            h.stage('CUSTODY_PROBE_' + case.upper() + '_AFTER_DRIVER', sentinel)
            need(native.alive(child_handle), 'child_not_alive_after_driver')
            during = conflict_open(fs, native, sentinel, identity)
            need(during['opened'] is (case == 'control'), 'post_driver_lock_mismatch')
            need(native.alive(child_handle), 'child_exited_during_observation')
            once(h, fs, folder / 'after-driver.json', dict(expected, child=child_id, conflict=during,
                  driver_exit_proven=True, child_alive_before_and_after=True))
            once(h, fs, folder / 'release.json', dict(expected, child=child_id))
            end = min(time.monotonic() + 8, time.monotonic() + p['expires_at'] - time.time())
            while native.alive(child_handle) and time.monotonic() < end: time.sleep(0.05)
            need(not native.alive(child_handle) and native.exit_code(child_handle) == 0, 'child_exit_UNKNOWN')
        done = h.decode(h.read(folder / 'done.json')); same(done, expected)
        need(done.get('child') == child_id and done.get('normal_exit_requested') is True, 'child_done_mismatch')
        after = conflict_open(fs, native, sentinel, identity)
        need(after['opened'] and fs.fingerprint(sentinel, 4096) == fingerprint, 'release_unproven')
        result = dict(expected, child=child_id, driver=driver_id, child_read=ready['proofs'],
                      baseline=before, after_driver=during, after_child=after,
                      natural_driver_exit=True, natural_child_exit=True, sentinel_unchanged=True)
        once(h, fs, folder / 'RESULT.json', result)
        return result
    except BaseException:
        _UNKNOWN_PROCESSES.append(process)
        raise


def run(h, fs, qualification_root, nonce, manifest, seed):
    root = paths(h, nonce)
    need(root.parent == qualification_root, 'root_binding')
    original = h.decode(h.read(qualification_root / 'plan.json'))
    now = int(time.time())
    remaining = min(55, original['expires_at'] - now)
    need(remaining >= 25, 'insufficient_existing_window')
    root.mkdir(exist_ok=False)
    p = {'schema': SCHEMA, 'nonce': nonce, 'manifest': manifest, 'cases': list(CASES),
         'created_at': now, 'expires_at': now + remaining,
         'observer': h.self_identity(), 'runtime_origin': h.parent_boundary(manifest).origin()}
    once(h, fs, root / 'intent.json', p)
    try:
        native = Native()
        results = [observe_case(h, fs, root, p, case, seed, native) for case in CASES]
        result = {'schema': SCHEMA, 'status': 'SCRATCH_CUSTODY_LIFETIME_OBSERVED', 'cases': results,
                  'system_file_mutation': False, 'production_process_control': False,
                  'extra_Scheduler_objects': 0, 'automatic_retry': False}
        once(h, fs, root / 'RESULT.json', result)
        return result
    except Exception as exc:
        code = str(exc)
        if not code.startswith('custody_probe_') or len(code) > 120: code = 'custody_probe_native_or_storage_UNKNOWN'
        once(h, fs, root / 'UNKNOWN.json', {'schema': SCHEMA, 'nonce': nonce, 'manifest': manifest,
             'code': code, 'exception_class': type(exc).__name__, 'automatic_retry': False,
             'process_exit': 'NOT_ASSUMED', 'prior_receipts_preserved': True})
        raise


def assert_quiescent(h, nonce, manifest):
    root = paths(h, nonce)
    if not root.exists(): return
    _, p = plan(h, nonce, manifest)
    native = Native()
    for case in CASES:
        folder = root / case
        if not (folder / 'launch-intent.json').exists(): continue
        # Missing creation receipt after intent is UNKNOWN, never assumed NO_SEND.
        names = ['driver-created.json']
        if (folder / 'child-seed.json').exists():
            names.append('child-created.json')
        else:
            returned = h.decode(h.read(folder / 'driver-returned.json'))
            same(returned, stamp(h, p, case))
            need(type(returned.get('exit_code')) is int, 'driver_exit_unknown')
        for name in names:
            record = h.decode(h.read(folder / name)); same(record, stamp(h, p, case))
            process = record['process']
            with native.process(process['pid'], process['created']) as handle:
                need(not native.alive(handle), 'live_or_unknown_child_preserve_active')
