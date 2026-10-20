"""Fixed physical-Python launch identity. No ancestor search or process control."""
from contextlib import contextmanager
import ctypes as ct
import os
from pathlib import Path, PureWindowsPath
import sys


def need(ok, code):
    if not ok:
        raise ValueError('qualification_parent_' + code)


class Native:
    # Same read-only NT process ABI as fixed179 qf_d_config_origin.NativeProcesses.
    # Kept local: importing the D bootstrap would cross this inert closure.
    def __init__(self):
        need(os.name == 'nt', 'Windows_required')
        class Basic(ct.Structure):
            _fields_ = [('exit_status', ct.c_int32), ('peb', ct.c_void_p),
                        ('affinity', ct.c_size_t), ('priority', ct.c_int32),
                        ('pid', ct.c_size_t), ('parent_pid', ct.c_size_t)]
        self.Basic = Basic
        kernel = ct.WinDLL('kernel32', use_last_error=True)
        nt = ct.WinDLL('ntdll', use_last_error=True)
        def bind(dll, name, result, args):
            f = getattr(dll, name); f.restype, f.argtypes = result, args
            return f
        handle, dword = ct.c_void_p, ct.c_uint32
        self.open = bind(kernel, 'OpenProcess', handle, [dword, ct.c_int, dword])
        self.close = bind(kernel, 'CloseHandle', ct.c_int, [handle])
        self.wait = bind(kernel, 'WaitForSingleObject', dword, [handle, dword])
        self.image = bind(kernel, 'QueryFullProcessImageNameW', ct.c_int,
                          [handle, dword, ct.c_wchar_p, ct.POINTER(dword)])
        self.times = bind(kernel, 'GetProcessTimes', ct.c_int,
                          [handle] + [ct.POINTER(ct.c_uint64)] * 4)
        self.basic = bind(nt, 'NtQueryInformationProcess', ct.c_int32,
                          [handle, dword, ct.c_void_p, dword, ct.POINTER(dword)])

    def snapshot(self, handle, pid):
        need(self.wait(handle, 0) == 258, 'process_not_live')
        info, size = self.Basic(), ct.c_uint32()
        need(self.basic(handle, 0, ct.byref(info), ct.sizeof(info), ct.byref(size)) == 0
             and size.value == ct.sizeof(info) and info.pid == pid, 'native_identity_unknown')
        buf, length = ct.create_unicode_buffer(32768), ct.c_uint32(32768)
        times = [ct.c_uint64() for _ in range(4)]
        need(self.image(handle, 0, buf, ct.byref(length)) and 0 < length.value < len(buf)
             and self.times(handle, *(ct.byref(v) for v in times)) and times[0].value > 0
             and self.wait(handle, 0) == 258, 'native_identity_unknown')
        return {'pid': pid, 'parent_pid': int(info.parent_pid),
                'created_100ns': str(times[0].value), 'image': str(PureWindowsPath(buf.value))}

    @contextmanager
    def held(self, pid):
        need(type(pid) is int and 0 < pid <= 0xffffffff, 'pid_invalid')
        handle = self.open(0x00100400, False, pid)
        need(handle, 'process_unavailable')
        try:
            yield handle, self.snapshot(handle, pid)
        finally:
            need(self.close(handle), 'handle_close_unknown')


def path(value):
    need(type(value) is str and 0 < len(value) < 32768, 'image_invalid')
    p = PureWindowsPath(value)
    need(p.is_absolute() and '..' not in p.parts and not value.startswith(('\\\\', '//')),
         'local_absolute_image_required')
    return p


def physical(row, executable, base_executable):
    # Never merely trust _base_executable: the live OS image must agree.
    need(path(row['image']) == path(base_executable), 'base_image_mismatch')
    path(executable)
    return row['image']


def validate_direct(own, observed_parent, expected_parent, expected_python, expected_pid):
    need(type(expected_pid) is int and observed_parent['pid'] == expected_pid
         and own['parent_pid'] == expected_pid and own['pid'] != expected_pid,
         'original_direct_parent_required')
    need(observed_parent == expected_parent, 'parent_identity_changed')
    need(0 < int(observed_parent['created_100ns']) <= int(own['created_100ns']), 'creation_order')
    need(path(own['image']) == path(expected_python) == path(observed_parent['image']), 'image_changed')


def origin():
    native = Native()
    with native.held(os.getpid()) as (handle, row):
        python = physical(row, sys.executable, getattr(sys, '_base_executable', sys.executable))
        need(native.snapshot(handle, row['pid']) == row, 'origin_drift')
        return {'python': python, 'parent': row, 'launcher': str(Path(sys.executable).resolve())}


def verify(h, expected, expected_pid, role, nonce, manifest):
    h.stage('DIRECT_PARENT_NATIVE_IDENTITY')
    native = Native()
    record = h._DIAGNOSTIC.get()
    with native.held(os.getpid()) as (own_handle, own):
        if record is not None:
            record['parent_observation'] = {'expected_pid': expected_pid, 'actual_parent_pid': own['parent_pid'],
                'driver_pid': own['pid'], 'driver_created_100ns': own['created_100ns'],
                'driver_image_path_sha256': h.sha(own['image'].encode())}
        # Refuse intermediaries here. Only the OS-observed immediate PID is read.
        need(own['parent_pid'] == expected_pid, 'original_direct_parent_required')
        with native.held(own['parent_pid']) as (parent_handle, parent):
            validate_direct(own, parent, expected['parent'], expected['python'], expected_pid)
            need(path(str(Path(sys.executable).resolve())) == path(expected['python']), 'argv0_image_changed')
            need(sys.argv == [str(h.PACKAGE / 'qf_host_native_qualification.py'), '--role', role,
                              '--nonce', nonce, '--manifest', manifest], 'fixed_argv_required')
            need(sys.flags.isolated == 1 and sys.flags.no_site == 1 and sys.dont_write_bytecode,
                 'isolated_no_site_required')
            need(native.snapshot(own_handle, own['pid']) == own
                 and native.snapshot(parent_handle, parent['pid']) == parent, 'parent_drift')
            return {'shape': 'DIRECT_OS_PHYSICAL_PYTHON', 'parent_pid': parent['pid'],
                    'parent_created_100ns': parent['created_100ns'], 'child_pid': own['pid'],
                    'child_created_100ns': own['created_100ns'], 'argv_verified': True,
                    'image_path_sha256': h.sha(own['image'].encode())}
