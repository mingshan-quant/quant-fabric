"""NativeSupervisor._verify_unit: each control of the running unit on its own input.

No systemd, cgroups, firewall or processes: /proc reads and host checks are patched.
"""
import sys, types, unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
from executor import freqtrade_native_supervisor as N
from producer.contract_v1 import ContractError
from test_native_supervisor import limits

LIMITS = limits()
MEM = LIMITS.memory_bytes
UID = LIMITS.uid


def row(**kw):
    r = {'MemoryMax': str(MEM), 'MemoryLimit': str(MEM), 'User': '0', 'Group': '0', 'Restart': 'no',
         'NoNewPrivileges': 'yes', 'MemorySwapMax': '0', 'TasksMax': str(LIMITS.pids),
         'ActiveState': 'active', 'SubState': 'running', 'MainPID': '4242',
         'ControlGroup': '/system.slice/qf-native.service'}
    r.update(kw)
    return {k: v for k, v in r.items() if v is not None}


def status(uid=(UID,) * 4, eff='0000000000000000', prm='0000000000000000', nnp='1'):
    return ('Name:\tbwrap\nUid:\t%s\nCapEff:\t%s\nCapPrm:\t%s\nNoNewPrivs:\t%s\n'
            % ('\t'.join(map(str, uid)), eff, prm, nnp))


PLAN = {'unit': 'qf-native.service', 'bwrap_argv': ['/usr/bin/bwrap', '--die-with-parent', 'python'],
        'plan_sha256': 'a' * 64}


class VerifyUnit(unittest.TestCase):
    def verify(self, r=None, plan=None, proc_status=None, cmdline=None):
        plan = plan or PLAN
        files = {'/proc/4242/status': proc_status if proc_status is not None else status(),
                 '/proc/4242/cmdline': cmdline if cmdline is not None else b'\0'.join(x.encode() for x in PLAN['bwrap_argv']) + b'\0'}
        self.read = []
        def read_text(p, *a, **k):
            self.read.append(str(p)); return files[str(p)]
        def read_bytes(p):
            self.read.append(str(p)); return files[str(p)]
        s = N.NativeSupervisor(types.SimpleNamespace(directory=Path('/nonexistent')), LIMITS, runner=Mock())
        self.cgroup, self.firewall = Mock(), Mock()
        s._cgroup, s._firewall = self.cgroup, self.firewall
        with ExitStack() as st:
            st.enter_context(patch.object(N.Path, 'read_text', read_text))
            st.enter_context(patch.object(N.Path, 'read_bytes', read_bytes))
            self.writer = st.enter_context(patch.object(N, '_single_uid_writer'))
            return s._verify_unit(row() if r is None else r, plan)

    def refused(self, reason, **kw):
        with self.assertRaisesRegex(ContractError, reason):
            self.verify(**kw)

    def test_accepts_exact_running_unit_and_checks_host_side(self):
        out = self.verify()
        self.assertEqual(out, {'unit': 'qf-native.service', 'main_pid': 4242, 'state': 'STARTED_NOT_DRYRUN_ACCEPTED',
                               'plan_sha256': 'a' * 64, 'live': False})
        self.cgroup.assert_called_once_with(4242, '/system.slice/qf-native.service')
        self.writer.assert_called_once_with(UID, '/system.slice/qf-native.service')
        self.firewall.assert_called_once_with()
        self.assertEqual(self.read, ['/proc/4242/status', '/proc/4242/cmdline'])

    def test_live_flag_follows_plan_mode(self):
        self.assertTrue(self.verify(plan=dict(PLAN, mode='LIVE'))['live'])
        self.assertFalse(self.verify(plan=dict(PLAN, mode='DRYRUN'))['live'])

    def test_memory_limit_bound_uses_smallest_declared(self):
        self.verify(r=row(MemoryMax=str(MEM), MemoryLimit=str(MEM + 1)))
        self.verify(r=row(MemoryMax=str(MEM + 1), MemoryLimit=str(MEM)))
        self.verify(r=row(MemoryMax='infinity', MemoryLimit=str(MEM)))
        self.verify(r=row(MemoryMax=None, MemoryLimit=str(MEM - 1)))
        for mm, ml in ((str(MEM + 1), str(MEM + 1)), ('infinity', None), (None, None), ('infinity', 'infinity')):
            with self.subTest(mm=mm, ml=ml):
                self.refused('native_unit_controls_mismatch', r=row(MemoryMax=mm, MemoryLimit=ml))

    def test_each_unit_control_checked(self):
        for key, bad in (('User', '65532'), ('Group', '65532'), ('Restart', 'on-failure'),
                         ('NoNewPrivileges', 'no'), ('MemorySwapMax', '1'), ('TasksMax', str(LIMITS.pids + 1))):
            with self.subTest(key=key):
                self.refused('native_unit_controls_mismatch', r=row(**{key: bad}))
        self.verify(r=row(TasksMax=str(LIMITS.pids)))
        self.verify(r=row(TasksMax=str(LIMITS.pids - 1)))

    def test_empty_row_refused(self):
        self.refused('native_unit_controls_mismatch', r={})

    def test_unit_must_be_active_running_with_pid(self):
        for change in ({'ActiveState': 'activating'}, {'SubState': 'start'}, {'MainPID': '0'}):
            with self.subTest(change=change):
                self.refused('native_unit_not_running', r=row(**change))

    def test_host_uid_drop_and_capabilities_proved(self):
        for kw in ({'uid': (UID, UID, UID, 0)}, {'uid': (0,) * 4}, {'uid': (UID,) * 3},
                   {'eff': '0000000000000001'}, {'prm': '0000000000000400'}, {'nnp': '0'}):
            with self.subTest(kw=kw):
                self.refused('native_host_uid_drop_not_proved', proc_status=status(**kw))

    def test_running_command_must_equal_plan(self):
        argv = PLAN['bwrap_argv']
        for cmd in (b'\0'.join(x.encode() for x in argv[:-1]) + b'\0',
                    b'\0'.join(x.encode() for x in argv + ['extra']) + b'\0',
                    b'\0'.join(x.encode() for x in reversed(argv)) + b'\0'):
            with self.subTest(cmd=cmd):
                self.refused('native_running_command_mismatch', cmdline=cmd)
        self.verify(cmdline=b'\0'.join(x.encode() for x in argv))

    def test_unit_cgroup_must_be_its_own_slice_path(self):
        for cg in ('/system.slice/other.service', '/user.slice/qf-native.service', None):
            with self.subTest(cg=cg):
                self.refused('native_unit_cgroup_mismatch', r=row(ControlGroup=cg))
        self.cgroup.assert_not_called(); self.firewall.assert_not_called()


if __name__ == '__main__':
    unittest.main()
