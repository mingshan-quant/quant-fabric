"""Native supervisor: the dedicated strategy UID may run only inside the selected bot cgroup, read from a /proc tree."""
from pathlib import Path
import tempfile
import unittest

from executor import freqtrade_native_supervisor as N
from producer.contract_v1 import ContractError

UID = 65532
GROUP = '/system.slice/qf-native-selected.service'
MINE = 'Name:\tpython\nUid:\t65532\t65532\t65532\t65532\nGid:\t65532\t65532\t65532\t65532\n'
OTHER = 'Name:\tsshd\nUid:\t0\t0\t0\t0\n'


class SingleUidWriter(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.proc = Path(temp.name) / 'proc'
        self.proc.mkdir()

    def process(self, pid, status=MINE, cgroup='0::%s\n' % GROUP):
        p = self.proc / str(pid)
        p.mkdir(exist_ok=True)
        if status is not None:
            (p / 'status').write_text(status)
        if cgroup is not None:
            (p / 'cgroup').write_text(cgroup)
        return p

    def members(self):
        return N._single_uid_writer(UID, GROUP, self.proc)

    def refused(self, reason):
        with self.assertRaises(ContractError) as caught:
            self.members()
        self.assertEqual(str(caught.exception), reason)

    def test_writers_in_the_selected_group_are_returned_and_others_ignored(self):
        self.process(11)
        self.process(12, cgroup='12:pids:%s\n11:memory:%s\n4:cpu,cpuacct:%s\n3:cpuset:/\n2:freezer:/other\n'
                     % (GROUP, GROUP, GROUP))
        self.process(13, status=OTHER, cgroup='0::/system.slice/sshd.service\n')
        self.process(14, status=MINE.replace('65532', '655320'), cgroup='0::/elsewhere\n')
        self.process(15, status='Name:\tUid:\n' + OTHER.split('\n', 1)[1], cgroup='0::/elsewhere\n')
        (self.proc / 'self').mkdir()
        (self.proc / 'self/status').write_text('garbage')
        (self.proc / 'meminfo').write_text('MemTotal: 1 kB\n')
        self.assertEqual(self.members(), {11, 12})

    def test_no_writer_is_refused(self):
        self.refused('native_current_uid_writer_missing')
        self.process(13, status=OTHER)
        self.refused('native_current_uid_writer_missing')

    def test_processes_that_exit_during_the_read_are_skipped(self):
        self.process(11)
        self.process(12, status=None, cgroup=None)
        self.process(13, cgroup=None)
        self.assertEqual(self.members(), {11})

    def test_the_inventory_is_bounded(self):
        for pid in range(100, 100 + 8192):
            (self.proc / str(pid)).mkdir()
        self.refused('native_current_uid_writer_missing')
        (self.proc / '99').mkdir()
        self.refused('native_process_inventory_bound')

    def test_each_status_is_bounded_and_must_name_four_numeric_uids(self):
        self.process(11)
        bounded = MINE + 'x' * (65536 - len(MINE))
        self.process(12, status=bounded)
        self.assertEqual(self.members(), {11, 12})
        self.process(12, status=bounded + 'x')
        self.refused('native_process_status_bound')
        for status in ('Name:\tpython\n', 'Uid:\t0\t0\t0\n', 'Uid:\t0\t0\t0\t0\t0\n', 'Uid:\t0\t0\t0\tx\n',
                       'Uid:\t-1\t0\t0\t0\n', 'Gid:\t65532\t65532\t65532\t65532\n'):
            with self.subTest(status=status):
                self.process(12, status=status)
                self.refused('native_process_uid_unknown')

    def test_the_uid_must_own_every_id_slot(self):
        self.process(11)
        for ids in (('65532', '0', '0', '0'), ('0', '65532', '0', '0'), ('0', '0', '65532', '0'),
                    ('0', '0', '0', '65532'), ('65532', '65532', '65532', '1000')):
            with self.subTest(ids=ids):
                self.process(12, status='Uid:\t%s\n' % '\t'.join(ids))
                self.refused('native_extra_uid_writer')

    def test_the_writer_must_be_in_exactly_the_selected_group(self):
        self.process(11)
        bounded = '0::%s\n' % GROUP
        self.process(12, cgroup=bounded + '9:cpuset:/' + 'x' * (65536 - len(bounded) - 11) + '\n')
        self.assertEqual(self.members(), {11, 12})
        self.process(12, cgroup=bounded + '9:cpuset:/' + 'x' * (65536 - len(bounded) - 10) + '\n')
        self.refused('native_process_cgroup_bound')
        for cgroup in ('0::/system.slice/another.service\n', '', '3:cpuset:%s\n2:freezer:%s\n' % (GROUP, GROUP),
                       '11:memory:%s\n4:cpu,cpuacct:/other\n' % GROUP, '12:pids:/other\n0::%s\n' % GROUP,
                       '11:memory:%s/child\n' % GROUP):
            with self.subTest(cgroup=cgroup):
                self.process(12, cgroup=cgroup)
                self.refused('native_extra_uid_writer')
        for controllers in ('memory', 'cpu', 'pids', 'cpu,cpuacct', 'blkio,memory'):
            with self.subTest(controllers=controllers):
                self.process(12, cgroup='5:%s:%s\n6:cpuset:/elsewhere\n' % (controllers, GROUP))
                self.assertEqual(self.members(), {11, 12})


if __name__ == '__main__':
    unittest.main()
