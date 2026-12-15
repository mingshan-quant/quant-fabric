"""NativeSupervisor._inspect, _verify_unit and _cgroup read systemd and the kernel's own files, not accepted settings."""
from pathlib import Path
from types import SimpleNamespace
import subprocess
import unittest
from unittest.mock import patch

from executor import freqtrade_native_supervisor as N

UNIT = 'qf-native-live-' + 'a' * 32 + '.service'
GROUP = '/system.slice/' + UNIT
UID = 65532
ARGV = ['/usr/bin/bwrap', '--die-with-parent', 'python']


class Kernel(unittest.TestCase):
    """A fake /proc and /sys/fs/cgroup; every other path is the real file system."""

    def setUp(self):
        self.fs = {}
        real_text, real_bytes, real_is_file = Path.read_text, Path.read_bytes, Path.is_file

        def fake(path):
            text = str(path)
            return text.startswith('/proc/') or text.startswith('/sys/fs/cgroup')

        def read_text(path, *a, **k):
            if not fake(path):
                return real_text(path, *a, **k)
            try:
                value = self.fs[str(path)]
            except KeyError:
                raise FileNotFoundError(str(path)) from None
            return value.decode() if type(value) is bytes else value

        def read_bytes(path):
            if not fake(path):
                return real_bytes(path)
            value = read_text(path)
            return value.encode()

        def is_file(path, *a, **k):
            return str(path) in self.fs if fake(path) else real_is_file(path, *a, **k)
        for name, value in (('read_text', read_text), ('read_bytes', read_bytes), ('is_file', is_file)):
            p = patch.object(Path, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.n = object.__new__(N.NativeSupervisor)
        self.n.limits = SimpleNamespace(memory_bytes=1000, pids=64, cpu_millis=500, uid=UID)
        self.calls = []
        self.n._firewall = lambda: self.calls.append('firewall')
        p = patch.object(N, '_single_uid_writer', lambda uid, expected: self.calls.append(('single', uid, expected)))
        p.start()
        self.addCleanup(p.stop)

    def reason(self, call, *args):
        with self.assertRaises(N.ContractError) as caught:
            call(*args)
        return str(caught.exception)


class Inspect(Kernel):
    def command(self, code=0, out=b''):
        def run(argv):
            self.calls.append(tuple(argv))
            return subprocess.CompletedProcess(argv, code, stdout=out, stderr=b'')
        self.n._command = run

    def test_the_unit_properties_are_read_as_a_mapping(self):
        self.command(out=b'LoadState=loaded\nActiveState=active\nControlGroup=/a=b\nnoise\n')
        self.assertEqual(self.n._inspect(UNIT), {'LoadState': 'loaded', 'ActiveState': 'active', 'ControlGroup': '/a=b'})
        argv = self.calls[0]
        self.assertEqual(argv[:3], ('/usr/bin/systemctl', 'show', UNIT))
        self.assertEqual(argv[4], '--no-pager')
        self.assertEqual(argv[3].split('=', 1)[1].split(','), [
            'LoadState', 'ActiveState', 'SubState', 'MainPID', 'ControlPID', 'ControlGroup', 'User', 'Group', 'MemoryMax',
            'MemoryLimit', 'MemorySwapMax', 'TasksMax', 'CPUQuotaPerSecUSec', 'Restart', 'NoNewPrivileges'])
        self.assertTrue(argv[3].startswith('--property='))

    def test_a_missing_unit_is_none_and_a_failed_read_is_refused(self):
        self.command(out=b'LoadState=not-found\n')
        self.assertIsNone(self.n._inspect(UNIT))
        self.command(code=1, out=b'LoadState=loaded\n')
        self.assertEqual(self.reason(self.n._inspect, UNIT), 'native_unit_inspect_failed')
        self.command(out='LoadState=loäded\n'.encode())
        with self.assertRaises(UnicodeDecodeError):
            self.n._inspect(UNIT)


class VerifyUnit(Kernel):
    def setUp(self):
        super().setUp()
        self.row = {'MemoryMax': '1000', 'MemoryLimit': 'infinity', 'User': '0', 'Group': '0', 'Restart': 'no',
                    'NoNewPrivileges': 'yes', 'MemorySwapMax': '0', 'TasksMax': '64', 'ActiveState': 'active',
                    'SubState': 'running', 'MainPID': '4321', 'ControlGroup': GROUP}
        self.plan = {'unit': UNIT, 'bwrap_argv': ARGV, 'plan_sha256': 'p' * 64}
        self.fs['/proc/4321/status'] = ('Name:\tbwrap\nUid:\t%d\t%d\t%d\t%d\nCapEff:\t0000000000000000\n'
                                        'CapPrm:\t0000000000000000\nNoNewPrivs:\t1\n') % ((UID,) * 4)
        self.fs['/proc/4321/cmdline'] = '\0'.join(ARGV) + '\0'
        self.groups = []
        self.n._cgroup = lambda pid, expected: self.calls.append(('cgroup', pid, expected))

    def verify(self):
        return self.n._verify_unit(dict(self.row), self.plan)

    def test_a_running_dropped_unit_is_accepted_after_every_kernel_check(self):
        self.assertEqual(self.verify(), {'unit': UNIT, 'main_pid': 4321, 'state': 'STARTED_NOT_DRYRUN_ACCEPTED',
                                         'plan_sha256': 'p' * 64, 'live': False})
        self.assertEqual(self.calls, [('cgroup', 4321, GROUP), ('single', UID, GROUP), 'firewall'])
        self.plan['mode'] = 'LIVE'
        self.assertTrue(self.verify()['live'])
        self.plan['mode'] = 'DRYRUN'
        self.assertFalse(self.verify()['live'])

    def test_unit_controls_must_match_the_limits(self):
        self.assertEqual(self.reason(self.n._verify_unit, None, self.plan), 'native_unit_controls_mismatch')
        self.assertEqual(self.reason(self.n._verify_unit, {}, self.plan), 'native_unit_controls_mismatch')
        for change in (dict(MemoryMax='1001'), dict(MemoryMax='infinity'), dict(User='65532'), dict(Group='1'),
                       dict(Restart='on-failure'), dict(NoNewPrivileges='no'), dict(MemorySwapMax='infinity'),
                       dict(TasksMax='65')):
            with self.subTest(change=change):
                saved = dict(self.row)
                self.row.update(change)
                self.assertEqual(self.reason(self.verify), 'native_unit_controls_mismatch')
                self.row = saved
        self.row.update(MemoryMax='infinity', MemoryLimit='900')
        self.verify()
        self.row.update(MemoryMax='5000', MemoryLimit='900')
        self.verify()
        self.row.update(MemoryMax='5000', MemoryLimit='1001')
        self.assertEqual(self.reason(self.verify), 'native_unit_controls_mismatch')
        del self.row['MemoryLimit']
        self.row['MemoryMax'] = '1000'
        self.verify()
        self.row['TasksMax'] = '63'
        self.verify()

    def test_the_unit_must_be_running_with_a_main_process(self):
        for change in (dict(ActiveState='activating'), dict(SubState='exited'), dict(MainPID='0')):
            with self.subTest(change=change):
                saved = dict(self.row)
                self.row.update(change)
                self.assertEqual(self.reason(self.verify), 'native_unit_not_running')
                self.row = saved
        del self.row['MainPID']
        self.assertEqual(self.reason(self.verify), 'native_unit_not_running')

    def test_the_host_process_has_dropped_every_privilege(self):
        good = self.fs['/proc/4321/status']
        for old, new in (('Uid:\t%d\t%d\t%d\t%d' % ((UID,) * 4), 'Uid:\t%d\t%d\t%d\t0' % ((UID,) * 3)),
                         ('Uid:\t%d\t%d\t%d\t%d' % ((UID,) * 4), 'Uid:\t0\t%d\t%d\t%d' % ((UID,) * 3)),
                         ('Uid:\t%d\t%d\t%d\t%d' % ((UID,) * 4), 'Uid:\t%d\t%d\t%d' % ((UID,) * 3)),
                         ('CapEff:\t0000000000000000', 'CapEff:\t0000000000000001'),
                         ('CapPrm:\t0000000000000000', 'CapPrm:\t0000000000000400'),
                         ('NoNewPrivs:\t1', 'NoNewPrivs:\t0')):
            with self.subTest(new=new):
                self.fs['/proc/4321/status'] = good.replace(old, new)
                self.assertEqual(self.reason(self.verify), 'native_host_uid_drop_not_proved')
        self.assertEqual(self.calls, [])

    def test_the_running_command_and_cgroup_are_the_planned_ones(self):
        self.fs['/proc/4321/cmdline'] = '\0'.join(ARGV[:-1]) + '\0'
        self.assertEqual(self.reason(self.verify), 'native_running_command_mismatch')
        self.fs['/proc/4321/cmdline'] = '\0'.join(ARGV + ['x']) + '\0'
        self.assertEqual(self.reason(self.verify), 'native_running_command_mismatch')
        self.fs['/proc/4321/cmdline'] = '\0'.join(ARGV)
        self.verify()
        for group in ('/system.slice/other.service', GROUP + '/child', None):
            self.row['ControlGroup'] = group
            with self.subTest(group=group):
                self.assertEqual(self.reason(self.verify), 'native_unit_cgroup_mismatch')
        self.assertEqual([c for c in self.calls if c != 'firewall' and c[0] != 'cgroup' and c[0] != 'single'], [])


class Cgroup(Kernel):
    def unified(self, memory='1000', swap='0', pids='64', cpu='50000 100000'):
        self.fs.clear()
        self.fs['/proc/7/cgroup'] = '0::' + GROUP + '\n'
        base = '/sys/fs/cgroup' + GROUP
        self.fs.update({base + '/memory.max': memory + '\n', base + '/memory.swap.max': swap + '\n',
                        base + '/pids.max': pids + '\n', base + '/cpu.max': cpu + '\n'})

    def legacy(self, memory='1000', memsw=None, swap_kb='0', pids='64', quota='50000', period='100000'):
        self.fs.clear()
        self.fs['/proc/7/cgroup'] = ('12:pids:%s\n11:cpu,cpuacct:%s\n10:memory:%s\n9:freezer:/elsewhere\n'
                                     '1:name=systemd:%s\n') % (GROUP, GROUP, GROUP, GROUP)
        mem, cpu, pid = ('/sys/fs/cgroup/' + kind + GROUP for kind in ('memory', 'cpu', 'pids'))
        self.fs.update({mem + '/memory.limit_in_bytes': memory, pid + '/pids.max': pids, cpu + '/cpu.cfs_quota_us': quota,
                        cpu + '/cpu.cfs_period_us': period,
                        '/proc/meminfo': 'MemTotal: 100 kB\nSwapCached: 0 kB\nSwapTotal:   %s kB\nSwapFree: 0 kB\n' % swap_kb})
        if memsw is not None:
            self.fs[mem + '/memory.memsw.limit_in_bytes'] = memsw

    def check(self):
        return self.n._cgroup(7, GROUP)

    def test_unified_limits_are_read_from_the_kernel(self):
        self.unified()
        self.assertIsNone(self.check())
        self.unified(memory='999', pids='1', cpu='1 100000')
        self.check()
        for change in (dict(memory='1001'), dict(memory='max'), dict(swap='1'), dict(pids='65'), dict(cpu='50001 100000'),
                       dict(cpu='max 100000')):
            with self.subTest(change=change):
                self.unified(**change)
                with self.assertRaises((N.ContractError, ValueError)) as caught:
                    self.check()
                if type(caught.exception) is N.ContractError:
                    self.assertEqual(str(caught.exception), 'native_kernel_cgroup_limits_not_effective')

    def test_every_listed_group_must_be_the_unit_itself(self):
        for path in ('/system.slice/other.service', GROUP + '/../x', '/'):
            with self.subTest(path=path):
                self.unified()
                self.fs['/proc/7/cgroup'] = '0::' + path + '\n'
                self.assertEqual(self.reason(self.check), 'native_cgroup_membership')
        self.legacy()
        self.fs['/proc/7/cgroup'] = self.fs['/proc/7/cgroup'].replace('11:cpu,cpuacct:' + GROUP, '11:cpu,cpuacct:/other')
        self.assertEqual(self.reason(self.check), 'native_cgroup_membership')
        dotted = '/system.slice/x/../' + UNIT
        self.unified()
        self.fs['/proc/7/cgroup'] = '0::' + dotted + '\n'
        with self.assertRaises(N.ContractError) as caught:
            self.n._cgroup(7, dotted)
        self.assertEqual(str(caught.exception), 'native_cgroup_membership')
        self.legacy()
        self.fs['/proc/7/cgroup'] = self.fs['/proc/7/cgroup'].replace('9:freezer:/elsewhere', '9:freezer:/elsewhere/..')
        self.check()

    def test_legacy_controllers_must_all_be_present(self):
        self.legacy()
        self.check()
        self.fs['/proc/7/cgroup'] = '12:pids:%s\n11:cpu:%s\n10:memory:%s\n' % (GROUP, GROUP, GROUP)
        self.check()
        for line in ('12:pids:', '11:cpu,cpuacct:', '10:memory:'):
            with self.subTest(line=line):
                self.legacy()
                self.fs['/proc/7/cgroup'] = '\n'.join(r for r in self.fs['/proc/7/cgroup'].splitlines()
                                                     if not r.startswith(line))
                self.assertEqual(self.reason(self.check), 'native_kernel_controllers_missing')

    def test_legacy_limits_and_no_swap_are_effective(self):
        for change in (dict(memory='999'), dict(swap_kb='4', memsw='1000'), dict(swap_kb='4', memsw='999'),
                       dict(pids='1'), dict(quota='1'), dict(quota='50000', period='100000')):
            with self.subTest(ok=change):
                self.legacy(**change)
                self.check()
        for change in (dict(memory='0'), dict(memory='1001'), dict(swap_kb='4'), dict(swap_kb='4', memsw='1001'),
                       dict(pids='65'), dict(quota='-1'), dict(quota='0'), dict(quota='50001')):
            with self.subTest(bad=change):
                self.legacy(**change)
                self.assertEqual(self.reason(self.check), 'native_legacy_limits_or_no_swap_not_effective')


if __name__ == '__main__':
    unittest.main()
