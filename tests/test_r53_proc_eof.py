"""Local fd/short-read regressions; no Root, services, ledger or network.

The READ407 bytes and their 3940-byte prefix match Root's fresh cat/dd hashes;
they remain historical fixture bytes, not a newly downloaded Root envelope.
"""
import errno
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sp = importlib.util.spec_from_file_location('proc_eof_controller', HERE/'tools/r53_native_view_recheck.py')
M = importlib.util.module_from_spec(sp)
sp.loader.exec_module(M)
REAL = json.loads((HERE/'docs/RELEASES/r53-native-view-recheck-spec.json').read_bytes())
MOUNTS = (HERE/'tests/fixtures/r53_systemd239_read407/parent.mountinfo.txt').read_bytes()
OPEN, READ, CLOSE = os.open, os.read, os.close


class CompleteProcReads(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.h = M.Host(REAL, None, self.root)
        self.path = self.root/'source'
        self.fds, self.reads = [], []
        self.redirect = {}

    def opening(self, path, flags):
        self.assertEqual(flags, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        fd = OPEN(str(self.redirect.get(str(path), path)), flags)
        self.fds.append(fd)
        return fd

    def fragmented(self, size):
        def read(fd, requested):
            self.assertGreater(requested, 0)  # A zero-sized read cannot prove EOF.
            value = READ(fd, min(requested, size))
            self.reads.append((requested, len(value)))
            return value
        return read

    def run_read(self, raw, size, cap=65536):
        self.path.write_bytes(raw)
        self.reads.clear()
        with self.chunks(size):
            return self.h.proc_raw(self.path, cap)

    @contextmanager
    def chunks(self, size):
        with patch.object(M.os, 'open', side_effect=self.opening), \
             patch.object(M.os, 'read', side_effect=self.fragmented(size)):
            yield

    def closed(self):
        for fd in self.fds:
            with self.assertRaises(OSError) as error:
                os.fstat(fd)
            self.assertEqual(error.exception.errno, errno.EBADF)

    def test_actual_3940_prefix_requires_remainder_and_positive_request_eof(self):
        self.assertEqual(len(MOUNTS), 6877)
        self.assertEqual(hashlib.sha256(MOUNTS).hexdigest(),
                         '2feb5621686af84623354b26f8b0ebc1329262f50407cbc1302ab09289280c35')
        self.assertEqual(hashlib.sha256(MOUNTS[:3940]).hexdigest(),
                         '07b504b324ed479d97f5da8d8adda347c87ea78fef15c9dbe25194b163976b16')
        self.assertEqual(MOUNTS.index(b'829 747 0:55 / /root '), 6103)
        self.assertEqual(self.run_read(MOUNTS, 3940), MOUNTS)
        self.assertEqual([length for _, length in self.reads], [3940, 2937, 0])
        self.closed()

    def test_empty_and_small_fragments_are_complete(self):
        for raw, size in ((b'', 1), (b'a\x00bc\n', 1), (MOUNTS, 7)):
            with self.subTest(length=len(raw), size=size):
                self.assertEqual(self.run_read(raw, size), raw)
                self.assertEqual(self.reads[-1][1], 0)
                self.assertLessEqual(len(self.reads), len(raw)+1)
                self.closed()

    def test_exact_cap_still_requires_eof_and_one_extra_byte_refuses(self):
        self.assertEqual(self.run_read(b'x'*16, 16, 16), b'x'*16)
        self.assertEqual(self.reads, [(17, 16), (1, 0)])
        with self.assertRaisesRegex(M.Unknown, 'proc_read_bound'):
            self.run_read(b'x'*17, 16, 16)
        self.assertEqual(self.reads, [(17, 16), (1, 1)])
        self.closed()

    def test_errors_and_interrupt_do_not_return_prefix_or_retry(self):
        self.path.write_bytes(b'abcdef')
        for failure in (BlockingIOError(errno.EAGAIN, 'injected'),
                        OSError(errno.EIO, 'injected'), KeyboardInterrupt()):
            calls = []
            def read(fd, count):
                calls.append(count)
                if len(calls) == 1:
                    return READ(fd, 2)
                raise failure
            with self.subTest(error=type(failure).__name__), \
                 patch.object(M.os, 'open', side_effect=self.opening), \
                 patch.object(M.os, 'read', side_effect=read):
                with self.assertRaises(type(failure)):
                    self.h.proc_raw(self.path)
            self.assertEqual(len(calls), 2)
            self.closed()

    def test_deadline_before_read_after_data_and_after_eof_fails_closed(self):
        self.path.write_bytes(b'abcdef')
        for moments, returned, expected_calls in (([0, 2], b'', 0),
                ([0, 0, 2], b'ab', 1), ([0, 0, 2], b'', 1)):
            clock = types.SimpleNamespace(monotonic=iter(moments).__next__)
            with self.subTest(moments=moments, returned=returned), \
                 patch.object(M, 'time', clock), \
                 patch.object(M.os, 'open', side_effect=self.opening), \
                 patch.object(M.os, 'read', return_value=returned) as read:
                with self.assertRaisesRegex(M.Unknown, 'proc_read_deadline'):
                    self.h.proc_raw(self.path)
                self.assertEqual(read.call_count, expected_calls)
            self.closed()

    def test_symlink_is_not_followed(self):
        self.path.write_bytes(b'not a proc source')
        link = self.root/'link'
        link.symlink_to(self.path)
        with self.assertRaises(OSError):
            self.h.proc_raw(link)

    def unit(self, name, pid=42):
        return {'ActiveState': 'active', 'SubState': 'running', 'MainPID': str(pid),
                'ControlPID': '0', 'ControlGroup': '/system.slice/'+name,
                'Restart': 'no', 'DropInPaths': ''}

    def test_cgroup_tail_member_is_seen_by_original_running_check(self):
        for controller in ('memory', 'cpu,cpuacct', 'pids'):
            path = self.root/controller/'system.slice'/M.CHILD/'cgroup.procs'
            path.parent.mkdir(parents=True)
            path.write_bytes(b'42\n99\n')
        self.h.unit = self.unit
        self.h.birth = lambda pid: 123
        with self.chunks(3):
            with self.assertRaisesRegex(M.Unknown, 'process_identity_CHANGED'):
                self.h.running(M.CHILD, 42, 123,
                               {key: [42] for key in ('memory', 'cpu,cpuacct', 'pids')})
        self.closed()

    def test_scalar_caps_and_status_are_not_parsed_from_prefix(self):
        for rel, value in {
            'memory/memory.limit_in_bytes': '134217728',
            'memory/memory.memsw.limit_in_bytes': '134217728',
            'cpu,cpuacct/cpu.cfs_quota_us': '25000',
            'cpu,cpuacct/cpu.cfs_period_us': '100000', 'pids/pids.max': '32'}.items():
            controller, name = rel.split('/')
            p = self.root/controller/'system.slice'/M.PARENT/name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(value+'\n')
        self.path.write_bytes(b'Name:\tfixture\nUid:\t0 0 0 0\nNoNewPrivs:\t1\n')
        self.redirect['/proc/42/status'] = self.path
        with self.chunks(2):
            self.h.parent_caps(42)
        self.closed()

    def test_extra_environment_after_valid_prefix_cannot_be_ignored(self):
        self.h.running = lambda *args: {}
        self.h.birth = lambda pid: 123
        self.h.parent_caps = lambda pid: None
        self.h.parent_access = lambda *args: None
        command = b'\0'.join(x.encode() for x in (M.PYTHON, '-B', '-m',
                            'executor.freqtrade_native_supervisor', '--supervise-fixed'))+b'\0'
        env = dict(M.CLEAN, PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=REAL['new_release'])
        prefix = b'\0'.join((k+'='+v).encode() for k, v in env.items())+b'\0'
        for name, raw in (('cmdline', command), ('environ', prefix+b'EXTRA=denied\0')):
            p = self.root/name
            p.write_bytes(raw)
            self.redirect['/proc/42/'+name] = p
        with self.chunks(len(prefix)):
            with self.assertRaisesRegex(M.Unknown, 'new_parent_env_UNKNOWN'):
                self.h.new_parent({'pid': 42, 'birth': 123})
        self.closed()

    def access(self, raw, size):
        pid, born = 3210301, 173030584
        self.path.write_bytes(raw)
        self.redirect['/proc/'+str(pid)+'/mountinfo'] = self.path
        unit = dict(self.unit(M.PARENT, pid), ProtectHome='tmpfs', UMask='0077', LimitCORE='0')
        self.h.unit = lambda name: unit
        self.h.birth = lambda number: born
        self.h.mount_namespace = lambda number: 'mnt:[1]' if number == 'self' else 'mnt:[2]'
        self.h.parent_tmpfs = lambda: []
        binds = [p.split('=', 1)[1].split(':') for p in REAL['properties'] if p.startswith('BindReadOnlyPaths=')]
        self.h.parent_bind_paths = lambda: [(a, b, False, 16384) for a, b, _ in binds]
        self.h._legacy_parent_preimage = (pid, born)
        with self.chunks(size):
            self.h.parent_access(pid, unit)

    def test_original_access_accepts_full_matched_bytes_after_short_read(self):
        self.access(MOUNTS, 3940)
        self.closed()

    def test_readonly_bind_tail_submount_is_not_ignored(self):
        target = next(p.split('=', 1)[1].split(':')[1] for p in REAL['properties']
                      if p.startswith('BindReadOnlyPaths='))
        tail = ('999 831 0:99 / '+target+'/child rw - tmpfs tmpfs rw\n').encode()
        with self.assertRaisesRegex(M.Unknown, 'parent_readonly_bind_CHANGED'):
            self.access(MOUNTS+tail, len(MOUNTS))
        self.closed()

    @unittest.skipUnless(sys.platform == 'linux', 'actual Linux procfs only')
    def test_actual_linux_proc_and_process_birth_without_root(self):
        expected = Path('/proc/self/mountinfo').read_bytes()
        self.assertEqual(self.h.proc_raw('/proc/self/mountinfo'), expected)
        raw = Path('/proc/self/stat').read_text()
        self.assertEqual(self.h.birth(os.getpid()), int(raw[raw.rfind(')')+2:].split()[19]))
        print('ACTUAL_LINUX_PROCFS bytes='+str(len(expected))+' uid='+str(os.getuid()))


if __name__ == '__main__':
    unittest.main()
