"""Native supervisor launch_fixed with every privileged step replaced by a stand-in: the prepared record, the
reviewed collector pin, the launcher's own memory cgroup (legacy swap cap write), the UID and capability drop
checks, and, for LIVE, the owner switch and the in-memory credential pipe onto stdin. Nothing here drops a
privilege, execs, reads a real credential, or reaches an engine, venue or order.

The LIVE cases need Linux: the code under test sizes its pipe with fcntl.F_GETPIPE_SZ. They check that the
two ends of this launch's own pipe were closed, not a process-wide descriptor count, which garbage
collection of unrelated objects can change."""
from contextlib import closing, contextmanager
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from executor import freqtrade_native_supervisor as N
from executor import account_native_client as AC, freqtrade_supervisor as reviewed, live_credentials_v1 as LC
from producer.contract_v1 import ContractError, sha256

PACKAGE = '1' * 64
UID = 65532
UNIT = 'qf-native-launch.service'
EXPECTED = '/system.slice/' + UNIT
REAL_PATH = N.Path
REAL_PIPE = os.pipe
REAL_CLOSE = os.close
STATUS = 'Name:\tpython\nCapPrm:\t0000000000000000\nCapEff:\t0000000000000000\nNoNewPrivs:\t1\n'


class Launch(unittest.TestCase):
    mode = 'DRYRUN'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = REAL_PATH(tmp.name).resolve()
        self.ledger = self.root / 'ledger'
        self.ledger.mkdir()
        self.db = self.ledger / 'consumer.sqlite3'
        self.record = {'mode': self.mode, 'run_id': 'x-' + '3' * 32, 'package_sha256': PACKAGE,
                       'account_gate_scope': {'live_switch_file': '/fixture/switch', 'source_commit': 'a' * 40,
                                              'credentials_file': '/fixture/credentials',
                                              'credentials_identity': 'fixture-identity'}}
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE runs(digest TEXT PRIMARY KEY, record TEXT)')
            c.execute('INSERT INTO runs VALUES(?,?)', (PACKAGE, json.dumps(self.record)))
        self.cfg = {'selected_package_sha256': PACKAGE, 'preflight': {'schema': 'fixture'}, 'limits': {}}
        self.plan = {'unit': UNIT, 'bwrap_argv': ['/usr/bin/bwrap', '--fixture']}
        self.events = []
        self.limits = SimpleNamespace(uid=UID, memory_bytes=1 << 30,
                                      collector_source_sha256=sha256(REAL_PATH(reviewed.__file__).read_bytes()))
        rec = self.events.append
        self.supervisor = SimpleNamespace(
            limits=self.limits, maintenance=None,
            plan=Mock(side_effect=lambda record: rec('plan') or dict(self.plan)),
            _preflight=Mock(side_effect=lambda *a: rec('preflight')),
            _firewall=Mock(side_effect=lambda: rec('firewall')),
            _quota=Mock(side_effect=lambda path: rec(('quota', path))),
            _cgroup=Mock(side_effect=lambda pid, path: rec(('cgroup', pid, path))),
            _maintenance_owner=Mock(side_effect=lambda record, switch: rec('owner')))
        ledger = self.ledger
        db = self.db

        class Prepared:
            directory = ledger

            @contextmanager
            def connect(self):
                conn = sqlite3.connect(db)
                try:
                    yield conn
                finally:
                    conn.close()
        self.proc = self.root / 'proc'
        self.proc.mkdir()
        (self.proc / 'cgroup').write_text('0::' + EXPECTED + '\n')
        (self.proc / 'status').write_text(STATUS)
        self.memory = self.root / 'memory' / EXPECTED.lstrip('/')
        self.memory.mkdir(parents=True)
        (self.memory / 'memory.limit_in_bytes').write_text('536870912\n')
        (self.memory / 'memory.memsw.limit_in_bytes').write_text('')
        mapping = {'/proc/self/cgroup': self.proc / 'cgroup', '/proc/self/status': self.proc / 'status',
                   '/sys/fs/cgroup/memory': self.root / 'memory'}
        self.ids = [(UID, UID, UID), (UID, UID, UID)]
        self.switch = {'manage_existing': True, 'source_commit': 'a' * 40}
        self.credentials = {'apiKey': 'fixture-key', 'secret': 'fixture-secret'}
        self.stdin = []

        self.pipes = []
        self.closed = []

        def dup2(fd, target, inheritable=True):
            self.stdin.append((os.read(fd, 1 << 20), target, inheritable))

        def pipe():
            ends = REAL_PIPE()
            self.pipes.append(ends)
            return ends

        def close(fd):
            self.closed.append((fd, len(self.events)))
            REAL_CLOSE(fd)
        stand_ins = (
            (N, '_configuration', lambda: self.cfg), (N, '_PreparedReadOnly', Prepared),
            (N, '_configured_supervisor', lambda consumer, cfg: rec('configured') or self.supervisor),
            (N, '_read', lambda path, **kw: REAL_PATH(path).read_bytes()),
            (N, 'Path', lambda value: REAL_PATH(str(mapping.get(str(value), value)))),
            (N, '_maintenance_previous_runtime', Mock(side_effect=lambda consumer, cfg, pin: rec(('previous', pin)))),
            (N, '_sandbox_paths', lambda base: rec(('sandbox_paths', base))),
            (N, '_sandbox_stderr', lambda state, uid: rec(('stderr', state, uid))),
            (AC, 'read_fixed', lambda path, uid: rec(('switch', path, uid)) or dict(self.switch)),
            (LC, 'load_protected', lambda path, identity: rec(('credentials', path, identity)) or self.credentials),
            (os, 'setgroups', lambda groups: rec(('setgroups', groups))),
            (os, 'setresgid', lambda *ids: rec(('setresgid',) + ids)),
            (os, 'setresuid', lambda *ids: rec(('setresuid',) + ids)),
            (os, 'getresuid', lambda: self.ids[0]), (os, 'getresgid', lambda: self.ids[1]),
            (os, 'umask', lambda mask: rec(('umask', mask))), (os, 'chdir', lambda path: rec(('chdir', path))),
            (os, 'dup2', dup2), (os, 'pipe', pipe), (os, 'close', close),
            (os, 'execve', lambda path, argv, env: rec(('execve', path, tuple(argv), env))))
        for target, name, value in stand_ins:
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def launch(self):
        return N.launch_fixed()

    def refused(self, reason):
        with self.assertRaises(ContractError) as caught:
            self.launch()
        self.assertEqual(str(caught.exception), reason)
        self.assertNotIn('execve', [e[0] for e in self.events if isinstance(e, tuple)])

    def names(self):
        return [e if isinstance(e, str) else e[0] for e in self.events]

    def assert_pipe_closed_once(self):
        self.assertEqual(len(self.pipes), 1)
        ends = set(self.pipes[0])
        closes = [(fd, at) for fd, at in self.closed if fd in ends]
        self.assertEqual(sorted(fd for fd, _ in closes), sorted(ends))
        return closes


class Dryrun(Launch):
    def test_the_fixed_order_ends_in_one_exec_after_the_drops(self):
        self.assertIsNone(self.launch())
        base = self.ledger / PACKAGE
        self.assertEqual(self.events, [
            'configured', 'plan', 'preflight', 'firewall', ('quota', base / 'state'),
            ('cgroup', os.getpid(), EXPECTED), ('sandbox_paths', base), ('setgroups', []),
            ('setresgid', UID, UID, UID), ('setresuid', UID, UID, UID), ('umask', 0o077), ('chdir', '/'),
            ('stderr', base / 'state', UID), ('execve', '/usr/bin/bwrap', ('/usr/bin/bwrap', '--fixture'), N.ENVIRONMENT)])
        self.supervisor.plan.assert_called_once_with(self.record)
        self.supervisor._preflight.assert_called_once_with(self.record, self.plan, self.cfg['preflight'])
        self.assertEqual(self.stdin, [])
        self.assertEqual((self.memory / 'memory.memsw.limit_in_bytes').read_text(), '')

    def test_the_exec_environment_is_the_fixed_one(self):
        self.assertEqual(N.ENVIRONMENT, {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'HOME': '/nonexistent',
                                         'TZ': 'UTC', 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUNBUFFERED': '1',
                                         'SSL_CERT_FILE': '/etc/qf-public-ca.pem'})

    def test_a_missing_or_oversized_prepared_record_is_refused(self):
        self.cfg = dict(self.cfg, selected_package_sha256='2' * 64)
        self.refused('native_prepared_record_missing')
        self.cfg = dict(self.cfg, selected_package_sha256=PACKAGE)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('UPDATE runs SET record=?', (json.dumps(dict(self.record, pad='x' * 50000)),))
        self.refused('native_prepared_record_missing')
        self.assertNotIn('configured', self.events)

    def test_only_the_reviewed_bounded_collector_may_launch(self):
        for pin in (N.UNBOUNDED_COLLECTOR_V2, '0' * 64):
            with self.subTest(pin=pin):
                self.limits.collector_source_sha256 = pin
                self.refused('native_reviewed_collector_pin_mismatch')
                self.supervisor.plan.assert_not_called()

    def test_the_unbounded_collector_is_barred_even_when_its_file_matches(self):
        self.limits.collector_source_sha256 = N.UNBOUNDED_COLLECTOR_V2
        with patch.object(N, 'sha256', lambda raw: N.UNBOUNDED_COLLECTOR_V2):
            self.refused('native_reviewed_collector_pin_mismatch')
        self.supervisor.plan.assert_not_called()

    def test_a_refused_preflight_firewall_or_quota_stops_before_the_cgroup(self):
        for name in ('_preflight', '_firewall', '_quota'):
            with self.subTest(name=name):
                self.events.clear()
                original = getattr(self.supervisor, name).side_effect
                getattr(self.supervisor, name).side_effect = ContractError(name)
                self.refused(name)
                self.assertNotIn('cgroup', self.names())
                getattr(self.supervisor, name).side_effect = original

    def test_the_uid_drop_must_be_complete(self):
        for ids in ([(UID, UID, 0), (UID, UID, UID)], [(UID, UID, UID), (UID, 0, UID)]):
            with self.subTest(ids=ids):
                self.ids = ids
                self.refused('native_launcher_uid_drop_failed')
                self.assertNotIn('umask', self.names())

    def test_capabilities_must_be_empty_with_no_new_privileges(self):
        for old, new in (('CapEff:\t0000000000000000', 'CapEff:\t0000000000000001'),
                         ('CapPrm:\t0000000000000000', 'CapPrm:\t0000000000200000'),
                         ('NoNewPrivs:\t1', 'NoNewPrivs:\t0')):
            with self.subTest(field=new):
                (self.proc / 'status').write_text(STATUS.replace(old, new))
                self.events.clear()
                self.refused('native_launcher_capability_drop_failed')
                self.assertNotIn('umask', self.names())


class LegacyMemory(Launch):
    def setUp(self):
        super().setUp()
        (self.proc / 'cgroup').write_text('7:memory:' + EXPECTED + '\n6:cpu,cpuacct:' + EXPECTED + '\n0::/\n')

    def test_the_swap_cap_is_written_once_equal_to_the_memory_cap(self):
        self.launch()
        self.assertEqual((self.memory / 'memory.memsw.limit_in_bytes').read_text(), '536870912')
        self.assertIn('execve', self.names())

    def test_a_memory_controller_listed_with_others_counts(self):
        (self.proc / 'cgroup').write_text('7:cpu,memory:' + EXPECTED + '\n')
        self.launch()
        self.assertEqual((self.memory / 'memory.memsw.limit_in_bytes').read_text(), '536870912')

    def test_only_a_controller_named_memory_counts(self):
        (self.proc / 'cgroup').write_text('9:memory_fixture:/system.slice/other.service\n0::' + EXPECTED + '\n')
        self.launch()
        self.assertEqual((self.memory / 'memory.memsw.limit_in_bytes').read_text(), '')
        self.assertIn('execve', self.names())

    def test_the_launcher_must_sit_alone_in_its_own_memory_cgroup(self):
        for text in ('7:memory:/system.slice/other.service\n', '7:memory:' + EXPECTED + '\n8:memory:/\n'):
            with self.subTest(text=text):
                (self.proc / 'cgroup').write_text(text)
                self.refused('native_launcher_own_memory_cgroup_required')

    def test_the_memory_cap_must_be_set_and_within_the_limit(self):
        for cap in ('0', str((1 << 30) + 1), '-1'):
            with self.subTest(cap=cap):
                (self.memory / 'memory.limit_in_bytes').write_text(cap + '\n')
                self.refused('native_launcher_memory_cap_missing')
        (self.memory / 'memory.limit_in_bytes').write_text(str(1 << 30))
        self.launch()
        self.assertEqual((self.memory / 'memory.memsw.limit_in_bytes').read_text(), str(1 << 30))

    def test_the_swap_file_must_be_physical(self):
        target = self.memory / 'memory.memsw.limit_in_bytes'
        real = self.memory / 'elsewhere'
        real.write_text('')
        target.unlink()
        target.symlink_to(real)
        self.refused('native_launcher_cgroup_physical_required')
        self.assertEqual(real.read_text(), '')

    def test_a_swap_cap_the_kernel_did_not_lower_is_refused(self):
        (self.memory / 'memory.memsw.limit_in_bytes').write_text('99999999999')
        self.refused('native_launcher_swap_cap_not_applied')
        self.assertNotIn('cgroup', self.names())


@unittest.skipUnless(hasattr(fcntl, 'F_GETPIPE_SZ'), 'Linux pipe size interface')
class Live(Launch):
    mode = 'LIVE'

    def test_the_credentials_reach_stdin_only_through_a_bounded_pipe(self):
        self.launch()
        self.assertEqual(self.stdin, [(json.dumps({'exchange': self.credentials}, separators=(',', ':')).encode(),
                                       0, True)])
        self.assertIn(('switch', '/fixture/switch', 0), self.events)
        self.assertIn(('credentials', '/fixture/credentials', 'fixture-identity'), self.events)
        self.assertLess(self.names().index('credentials'), self.names().index('sandbox_paths'))
        self.assertGreater(self.names().index('credentials'), self.names().index('cgroup'))
        execve = self.names().index('execve')
        self.assertTrue(all(at <= execve for _, at in self.assert_pipe_closed_once()))
        self.assertNotIn('previous', self.names())
        self.supervisor._maintenance_owner.assert_not_called()

    def test_the_owner_switch_must_arm_existing_management_for_this_commit(self):
        for change in ({'manage_existing': 1}, {'manage_existing': False}, {'source_commit': 'b' * 40}, {}):
            with self.subTest(change=change):
                self.switch = dict({'manage_existing': True, 'source_commit': 'a' * 40}, **change) if change else {}
                self.events.clear()
                self.refused('live_owner_runtime_not_armed')
                self.assertNotIn('credentials', self.names())
        self.assertEqual(self.stdin, [])

    def test_a_maintenance_launch_rechecks_the_previous_runtime_and_owner(self):
        self.supervisor.maintenance = 'e' * 64
        self.launch()
        names = self.names()
        self.assertLess(names.index('previous'), names.index('owner'))
        self.assertLess(names.index('owner'), names.index('credentials'))
        self.assertIn(('previous', 'e' * 64), self.events)
        self.supervisor._maintenance_owner.assert_called_once_with(self.record, self.switch)

    def test_the_payload_must_be_strictly_smaller_than_the_pipe(self):
        reader, writer = os.pipe()
        try:
            size = fcntl.fcntl(writer, fcntl.F_GETPIPE_SZ)
        finally:
            os.close(reader)
            os.close(writer)
        shell = len(json.dumps({'exchange': {'k': ''}}, separators=(',', ':')))
        self.credentials = {'k': 'x' * (size - shell)}
        self.refused('live_credential_pipe_bound')
        self.credentials = {'k': 'x' * (size - shell - 1)}
        self.events.clear()
        self.launch()
        self.assertEqual(len(self.stdin[0][0]), size - 1)

    def test_a_payload_that_does_not_fit_the_pipe_is_refused_with_no_fd_left(self):
        self.credentials = {'pad': 'x' * (1 << 20)}
        self.refused('live_credential_pipe_bound')
        self.assertEqual(self.stdin, [])
        self.assert_pipe_closed_once()


if __name__ == '__main__':
    unittest.main()
