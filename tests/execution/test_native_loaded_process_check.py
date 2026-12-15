"""NativeSupervisor.check_loaded_process: the loaded receipt, the heartbeat and one live host process must agree."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from executor import freqtrade_native_supervisor as N
from producer.contract_v1 import canonical, sha256

NOW = datetime(2026, 12, 16, 3, 0, 0, tzinfo=timezone.utc)
RUN = 'live-' + 'a' * 32
PACKAGE = '1' * 64
UID = 65532
PROCS = '/sys/fs/cgroup/pids/system.slice/qf-native-' + RUN + '.service/cgroup.procs'
ENGINE = {'freqtrade_version': '2026.11', 'image': 'img', 'platform': 'linux/amd64', 'python_entry_sha256': 'e' * 64,
          'sdk_sha256': 's' * 64}


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


class LoadedProcess(unittest.TestCase):
    def setUp(self):
        self.fs = {}
        self.links = {'/proc/1/ns/pid': 'pid:[1]', '/proc/900/ns/pid': 'pid:[2]', '/proc/901/ns/pid': 'pid:[3]'}
        real_text, real_bytes = Path.read_text, Path.read_bytes

        def fake(path):
            return str(path).startswith(('/proc/', '/sys/fs/cgroup'))

        def read_text(path, *a, **k):
            if not fake(path):
                return real_text(path, *a, **k)
            if str(path) not in self.fs:
                raise FileNotFoundError(str(path))
            return self.fs[str(path)]

        def read_bytes(path):
            return read_text(path).encode() if fake(path) else real_bytes(path)

        def readlink(path):
            if str(path) not in self.links:
                raise FileNotFoundError(str(path))
            return self.links[str(path)]
        self.reads, self.engines, self.births = [], [], []
        self.birth = True

        def read(path, maximum=50000, *, owner=0):
            self.reads.append((Path(path).relative_to(self.directory).as_posix(), owner))
            return json.dumps(self.heartbeat).encode()

        def same_birth(loaded, heartbeat, host_stat):
            self.births.append(host_stat)
            return self.birth if type(self.birth) is bool else host_stat in self.birth
        for target, name, value in ((Path, 'read_text', read_text), (Path, 'read_bytes', read_bytes),
                                    (N.os, 'readlink', readlink), (N, '_read', read), (N, 'datetime', Clock),
                                    (N, '_same_birth', same_birth),
                                    (N, '_check_process_engine', lambda pid, profile: self.engines.append((pid, profile)))):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.directory = Path('/ledger')
        self.n = object.__new__(N.NativeSupervisor)
        self.n.consumer = SimpleNamespace(directory=self.directory)
        self.n.limits = SimpleNamespace(uid=UID, pids=4, python_entry='/venv/bin/python', execution_profile=None)
        self.n.maintenance = None
        self.n.net_worker = None
        self.profile = {'engine': ENGINE}
        self.record = {'run_id': RUN, 'package_sha256': PACKAGE, 'strategy_class': 'S', 'strategy_sha256': 'a' * 64,
                       'params_sha256': 'b' * 64, 'mode': 'LIVE', 'execution_profile': self.profile,
                       'execution_profile_sha256': 'f' * 64}
        self.loaded = {'run_id': RUN, 'package_sha256': PACKAGE, 'strategy_class': 'S', 'strategy_sha256': 'a' * 64,
                       'params_sha256': 'b' * 64, 'freqtrade_version': '2026.9', 'live_maintenance_sha256': None,
                       'live_net_worker_sha256': None, 'dry_run': False, 'exchange_credentials_present': True, 'pid': 7,
                       'execution_profile_sha256': 'f' * 64, 'engine_image': 'img', 'engine_platform': 'linux/amd64',
                       'python_entry_sha256': 'e' * 64, 'sdk_sha256': 's' * 64}
        self.heartbeat = {'run_id': RUN, 'pid': 7, 'at': '2026-12-16T02:59:50Z'}
        self.fs[PROCS] = '900\n'
        self.process('900')

    def process(self, pid, *, inner=7, uid=UID, cap='0000000000000000', nnp='1', argv=None):
        self.fs['/proc/%s/status' % pid] = ('Name:\tpython\nUid:\t%s\nCapEff:\t%s\nNoNewPrivs:\t%s\nNSpid:\t%s\t%d\n'
                                            % ('\t'.join([str(uid)] * 4), cap, nnp, pid, inner))
        argv = argv or ['/venv/bin/python', '-B', '/input/qf_runtime_bootstrap.py']
        self.fs['/proc/%s/cmdline' % pid] = '\0'.join(argv) + '\0'
        self.fs['/proc/%s/stat' % pid] = 'stat-of-' + pid

    def check(self, **kwargs):
        return self.n.check_loaded_process(self.record, self.loaded, **kwargs)

    def refused(self, reason, **kwargs):
        with self.assertRaises(N.ContractError) as caught:
            self.check(**kwargs)
        self.assertEqual(str(caught.exception), reason)

    def test_a_bound_fresh_live_process_returns_the_heartbeat(self):
        measured = {}
        self.assertEqual(self.check(measured=measured), self.heartbeat)
        self.assertEqual(measured, {'age': 10.0})
        self.assertEqual(self.reads, [(PACKAGE + '/state/guardian_heartbeat.json', UID)])
        self.assertEqual(self.engines, [('900', self.profile)])
        self.assertEqual(self.births, ['stat-of-900'])

    def test_every_identity_field_of_the_loaded_receipt_must_match(self):
        for field in ('run_id', 'package_sha256', 'strategy_class', 'strategy_sha256', 'params_sha256'):
            with self.subTest(field=field):
                saved = self.loaded[field]
                self.loaded[field] = 'other'
                self.refused('native_loaded_or_heartbeat_not_fresh_bound')
                self.loaded[field] = saved
        for field, value in (('freqtrade_version', '2026.11'), ('live_maintenance_sha256', 'm' * 64),
                             ('live_net_worker_sha256', 'n' * 64), ('dry_run', True), ('dry_run', 0),
                             ('exchange_credentials_present', False), ('exchange_credentials_present', 1)):
            with self.subTest(field=field, value=value):
                saved = self.loaded[field]
                self.loaded[field] = value
                self.refused('native_loaded_or_heartbeat_not_fresh_bound')
                self.loaded[field] = saved
        self.check()

    def test_the_version_maintenance_and_worker_pins_come_from_the_supervisor(self):
        self.record['freqtrade_version_required'] = '2026.11'
        self.refused('native_loaded_or_heartbeat_not_fresh_bound')
        self.loaded['freqtrade_version'] = '2026.11'
        self.check()
        self.n.net_worker = 'n' * 64
        self.refused('native_loaded_or_heartbeat_not_fresh_bound')
        self.loaded['live_net_worker_sha256'] = 'n' * 64
        self.check()

    def test_maintenance_uses_its_own_profile_and_pins(self):
        maintenance_profile = {'engine': dict(ENGINE, image='maint')}
        self.n.maintenance = 'm' * 64
        self.n.limits.execution_profile = maintenance_profile
        self.loaded.update(live_maintenance_sha256='m' * 64, freqtrade_version='2026.11', engine_image='maint')
        self.refused('native_actual_bootstrap_process_not_alive')
        self.loaded['execution_profile_sha256'] = sha256(canonical(maintenance_profile))
        self.check()
        self.assertEqual(self.engines[-1], ('900', maintenance_profile))

    def test_dry_run_records_are_bound_the_other_way(self):
        self.record['mode'] = 'DRYRUN'
        self.refused('native_loaded_or_heartbeat_not_fresh_bound')
        self.loaded.update(dry_run=True, exchange_credentials_present=False)
        self.check()

    def test_the_heartbeat_must_be_this_run_and_this_pid_and_fresh(self):
        for change in (dict(run_id='live-' + 'b' * 32), dict(pid=8), dict(pid='7'), dict(pid=None),
                       dict(at='2026-12-16T02:59:29Z'), dict(at='2026-12-16T03:00:01Z')):
            with self.subTest(change=change):
                saved = dict(self.heartbeat)
                self.heartbeat.update(change)
                self.refused('native_loaded_or_heartbeat_not_fresh_bound')
                self.heartbeat = saved
        self.heartbeat['at'] = '2026-12-16T02:59:30Z'
        self.check()
        self.heartbeat['at'] = '2026-12-16T03:00:00Z'
        self.check()
        self.heartbeat['at'] = '2026-12-16T02:59:00Z'
        self.check(max_age_seconds=60)
        self.refused('native_loaded_or_heartbeat_not_fresh_bound', max_age_seconds=59)
        del self.heartbeat['pid']
        self.refused('native_loaded_or_heartbeat_not_fresh_bound', max_age_seconds=60)
        self.heartbeat.update(pid=True, at='2026-12-16T02:59:50Z')
        self.loaded['pid'] = True
        self.process('900', inner=1)
        self.refused('native_loaded_or_heartbeat_not_fresh_bound')

    def test_the_unit_holds_a_bounded_set_of_numeric_pids(self):
        self.fs[PROCS] = ''
        self.refused('native_live_pid_set_bound')
        self.fs[PROCS] = '900 1 2 3 4\n'
        self.refused('native_live_pid_set_bound')
        self.fs[PROCS] = '900 1 2 3\n'
        self.check()
        self.fs[PROCS] = '900 x\n'
        self.refused('native_kernel_pid_shape')
        del self.fs[PROCS]
        with self.assertRaises(FileNotFoundError):
            self.check()

    def test_only_a_matching_process_counts_as_alive(self):
        cases = {'argv': dict(argv=['/venv/bin/python', '/input/qf_runtime_bootstrap.py']),
                 'entry': dict(argv=['/other/python', '-B', '/input/qf_runtime_bootstrap.py']),
                 'inner': dict(inner=8), 'uid': dict(uid=0), 'cap': dict(cap='0000000000000001'), 'nnp': dict(nnp='0')}
        for name, change in cases.items():
            with self.subTest(name=name):
                self.process('900', **change)
                self.refused('native_actual_bootstrap_process_not_alive')
                self.assertEqual(self.engines, [])
        self.process('900')
        self.birth = False
        self.refused('native_actual_bootstrap_process_not_alive')
        self.birth = True
        self.links['/proc/900/ns/pid'] = 'pid:[1]'
        self.refused('native_actual_bootstrap_process_not_alive')
        del self.links['/proc/900/ns/pid']
        self.refused('native_actual_bootstrap_process_not_alive')

    def test_one_matching_process_among_others_is_enough(self):
        self.fs[PROCS] = '901\n900\n902\n'
        self.process('901', inner=99)
        self.check()
        self.assertEqual(self.engines, [('900', self.profile)])
        self.fs[PROCS] = '900\n901\n'
        self.check()
        self.fs['/proc/901/status'] = 'Name:\tbroken\n'
        self.check()

    def test_the_loaded_engine_must_be_the_profile_engine(self):
        # The engine refusal is a ValueError raised inside the per-pid loop, so it ends as "not alive".
        for field, value in (('execution_profile_sha256', 'g' * 64), ('engine_image', 'x'), ('engine_platform', 'arm'),
                             ('python_entry_sha256', 'x'), ('sdk_sha256', 'x')):
            with self.subTest(field=field):
                saved = self.loaded[field]
                self.loaded[field] = value
                self.refused('native_actual_bootstrap_process_not_alive')
                self.assertEqual(len(self.engines), 1)
                self.engines.clear()
                self.loaded[field] = saved

    def test_without_a_profile_the_engine_is_not_checked(self):
        self.record['execution_profile'] = None
        for field in ('engine_image', 'sdk_sha256', 'execution_profile_sha256'):
            del self.loaded[field]
        self.check()
        self.assertEqual(self.engines, [])


if __name__ == '__main__':
    unittest.main()
