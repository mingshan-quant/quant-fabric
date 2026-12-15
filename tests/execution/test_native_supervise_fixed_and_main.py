"""Native supervisor entry points supervise_fixed and main, with every privileged or long-running step replaced by
a stand-in: the observer's own legacy memory cgroup (swap cap write into a temporary file), the consumer and intake,
the committed-selection recovery, the maintenance record, package preparation, the configured supervisor and its
parent cgroup, the signal handlers, and serve. Nothing here writes a real cgroup, installs a handler, starts an
engine, reads a credential, or reaches a venue or order."""
from dataclasses import dataclass
import logging
import os
from pathlib import Path
import signal
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from executor import freqtrade_native_supervisor as N
from executor import intake_v1, native_test_rotation
from producer.contract_v1 import ContractError

EXPECTED = '/system.slice/qf-native-supervisor.service'
REAL_PATH = N.Path
MIB = 1024 ** 2


class SuperviseFixed(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = REAL_PATH(tmp.name).resolve()
        (self.root / 'proc').mkdir()
        self.cgroup = self.root / 'proc' / 'cgroup'
        self.cgroup.write_text('5:memory:' + EXPECTED + '\n0::' + EXPECTED + '\n')
        self.base = self.root / 'memory' / EXPECTED.lstrip('/')
        self.base.mkdir(parents=True)
        (self.base / 'memory.limit_in_bytes').write_text(str(200 * MIB) + '\n')
        self.target = self.base / 'memory.memsw.limit_in_bytes'
        self.target.write_text('x')
        self.events = []
        self.kernel = None
        mapping = {'/proc/self/cgroup': self.cgroup, '/sys/fs/cgroup/memory': self.root / 'memory'}
        real_write = os.write

        def write(fd, data):
            self.events.append(('write', data))
            if self.kernel is not None:
                data = self.kernel
            return real_write(fd, data)
        for target, name, value in (
                (N, '_configuration', lambda: self.events.append('configuration') or {}),
                (N, 'main', lambda: self.events.append(('main', self.target.read_text()))),
                (N, 'Path', lambda value: REAL_PATH(str(mapping.get(str(value), value)))),
                (os, 'write', write)):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def refused(self, reason):
        with self.assertRaises(ContractError) as caught:
            N.supervise_fixed()
        self.assertEqual(str(caught.exception), reason)
        self.assertNotIn('main', [e[0] for e in self.events if isinstance(e, tuple)])

    def test_legacy_swap_is_capped_to_memory_cap_before_main(self):
        N.supervise_fixed()
        cap = str(200 * MIB)
        self.assertEqual(self.events, ['configuration', ('write', cap.encode()), ('main', cap)])

    def test_cap_at_exactly_256_mib_is_accepted(self):
        (self.base / 'memory.limit_in_bytes').write_text(str(256 * MIB))
        N.supervise_fixed()
        self.assertEqual(self.target.read_text(), str(256 * MIB))
        self.assertEqual(self.events[-1][0], 'main')

    def test_cap_of_one_byte_is_accepted(self):
        (self.base / 'memory.limit_in_bytes').write_text('1')
        N.supervise_fixed()
        self.assertEqual(self.events[-1], ('main', '1'))

    def test_unified_hierarchy_writes_nothing_and_runs_main(self):
        self.cgroup.write_text('0::' + EXPECTED + '\n')
        self.target.unlink()
        with patch.object(N, 'main', lambda: self.events.append('main')):
            N.supervise_fixed()
        self.assertEqual(self.events, ['configuration', 'main'])

    def test_controller_named_like_memory_is_not_memory(self):
        self.cgroup.write_text('5:memoryx,cpu:/elsewhere\n0::' + EXPECTED + '\n')
        self.target.unlink()
        with patch.object(N, 'main', lambda: self.events.append('main')):
            N.supervise_fixed()
        self.assertEqual(self.events, ['configuration', 'main'])

    def test_memory_among_joined_controllers_is_checked(self):
        self.cgroup.write_text('5:cpu,memory:/system.slice/other.service\n')
        self.refused('native_parent_own_cgroup_required')

    def test_memory_in_another_cgroup_is_refused(self):
        self.cgroup.write_text('5:memory:/system.slice/other.service\n0::' + EXPECTED + '\n')
        self.refused('native_parent_own_cgroup_required')
        self.assertEqual(self.target.read_text(), 'x')

    def test_two_memory_rows_are_refused_even_if_both_match(self):
        self.cgroup.write_text('5:memory:' + EXPECTED + '\n6:memory:' + EXPECTED + '\n')
        self.refused('native_parent_own_cgroup_required')

    def test_path_with_colon_is_kept_whole(self):
        self.cgroup.write_text('5:memory:' + EXPECTED + ':x\n')
        self.refused('native_parent_own_cgroup_required')

    def test_zero_cap_is_refused(self):
        (self.base / 'memory.limit_in_bytes').write_text('0')
        self.refused('native_parent_memory_cap_required')
        self.assertEqual(self.target.read_text(), 'x')

    def test_cap_above_256_mib_is_refused(self):
        (self.base / 'memory.limit_in_bytes').write_text(str(256 * MIB + 1))
        self.refused('native_parent_memory_cap_required')
        self.assertNotIn('write', [e[0] for e in self.events if isinstance(e, tuple)])

    def test_symlinked_swap_target_is_refused_before_any_write(self):
        elsewhere = self.root / 'elsewhere'
        elsewhere.write_text('unchanged')
        self.target.unlink()
        self.target.symlink_to(elsewhere)
        self.refused('native_parent_cgroup_physical_required')
        self.assertEqual(elsewhere.read_text(), 'unchanged')

    def test_missing_swap_target_is_not_created(self):
        self.target.unlink()
        with self.assertRaises(FileNotFoundError):
            N.supervise_fixed()
        self.assertFalse(self.target.exists())

    def test_kernel_that_keeps_a_higher_swap_cap_is_refused(self):
        self.kernel = str(200 * MIB + 1).encode()
        self.refused('native_parent_swap_cap_required')

    def test_kernel_that_lowers_swap_below_cap_is_accepted(self):
        self.kernel = str(100 * MIB).encode()
        N.supervise_fixed()
        self.assertEqual(self.events[-1], ('main', str(100 * MIB)))

    def test_configuration_failure_stops_before_cgroup_read(self):
        self.cgroup.unlink()

        def broken():
            raise ContractError('fixture_configuration')
        with patch.object(N, '_configuration', broken):
            with self.assertRaises(ContractError) as caught:
                N.supervise_fixed()
        self.assertEqual(str(caught.exception), 'fixture_configuration')

    def test_swap_fd_is_closed_even_when_write_fails(self):
        opened = []
        real_open = os.open

        def tracking_open(path, flags, *a):
            fd = real_open(path, flags, *a)
            opened.append((fd, flags))
            return fd

        def failing(fd, data):
            raise OSError('fixture')
        with patch.object(os, 'open', tracking_open), patch.object(os, 'write', failing):
            with self.assertRaises(OSError):
                N.supervise_fixed()
        self.assertEqual(len(opened), 1)
        fd, flags = opened[0]
        self.assertEqual(flags, os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        with self.assertRaises(OSError):
            os.fstat(fd)


@dataclass(frozen=True)
class Limits:
    memory_bytes: int
    cpu_millis: int
    pids: int
    uid: int


class Main(unittest.TestCase):
    environment = 'TEST'

    def setUp(self):
        self.events = []
        rec = self.events.append
        self.configs = []
        self.limits = Limits(memory_bytes=1 << 30, cpu_millis=1000, pids=128, uid=65532)
        self.record = {'fixture': 'record'}
        self.maintenance = {'fixture': 'maintenance'}
        self.handlers = {}
        test = self

        class Supervisor:
            limits = self.limits

            def serve(self, record, stop, **kw):
                rec(('serve', record, kw))
                test.stop = stop

        class Parent:
            def __init__(self, consumer, limits):
                rec(('parent', consumer, limits))

            def _cgroup(self, pid, path):
                rec(('parent_cgroup', pid, path))

        class Consumer:
            def __init__(self, intake, directory):
                rec(('consumer', intake, str(directory)))

            def prepare(self, digest, execution_mode):
                rec(('prepare', digest, execution_mode))
                return test.record

        def configuration():
            cfg = self.configs.pop(0)
            rec(('configuration', cfg['selected_package_sha256']))
            return cfg

        def paper(cfg):
            rec(('paper', cfg['selected_package_sha256']))
            if isinstance(self.paper, BaseException):
                raise self.paper
            return self.paper
        self.paper = {'fixture': 'paper'}
        for target, name, value in (
                (N, 'EXECUTION_ENVIRONMENT', self.environment), (N, 'Consumer', Consumer),
                (intake_v1, 'Intake', lambda directory: rec(('intake', str(directory))) or 'intake'),
                (N, '_configuration', configuration),
                (native_test_rotation, 'finish_committed_selection',
                 lambda consumer, **kw: rec(('finish', kw))),
                (N, '_load_maintenance_record',
                 lambda consumer, cfg: rec(('maintenance', cfg['selected_package_sha256'])) or self.maintenance),
                (N, '_configured_supervisor',
                 lambda consumer, cfg: rec(('configured', cfg['selected_package_sha256'])) or Supervisor()),
                (N, 'NativeSupervisor', Parent),
                (N, '_paper_incumbent_configuration', paper),
                (signal, 'signal', lambda number, handler: self.handlers.__setitem__(number, handler))):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def cfg(digest, schema='fixture', **extra):
        return dict({'selected_package_sha256': digest, 'preflight': {'schema': schema}}, **extra)

    def names(self):
        return [e[0] for e in self.events]

    def serve(self):
        return [e for e in self.events if e[0] == 'serve'][0]

    def test_ordinary_path_recovers_then_rereads_then_prepares(self):
        self.configs = [self.cfg('a'), self.cfg('b', commission_source='fixture-source')]
        N.main()
        ledger = str(N.ROOT / '14_ledgers/research_intake_v1')
        self.assertEqual(self.events[:2], [('intake', ledger),
                                           ('consumer', 'intake', str(N.ROOT / '14_ledgers/research_consumer_v1'))])
        self.assertEqual(self.names()[2:], ['configuration', 'finish', 'configuration', 'prepare', 'configured',
                                            'parent', 'parent_cgroup', 'paper', 'serve'])
        self.assertEqual(self.events[3], ('finish', {}))
        self.assertEqual(self.events[5][1:], ('b', 'DRYRUN'))
        self.assertEqual(self.events[6], ('configured', 'b'))
        self.assertEqual(self.events[9], ('paper', 'b'))
        _, record, kw = self.serve()
        self.assertIs(record, self.record)
        self.assertEqual(kw, {'local_preflight': {'schema': 'fixture'}, 'commission_source': 'fixture-source',
                              'paper_incumbent_commission': {'fixture': 'paper'}})

    def test_missing_commission_source_is_passed_as_none(self):
        self.configs = [self.cfg('a'), self.cfg('b')]
        N.main()
        self.assertIsNone(self.serve()[2]['commission_source'])

    def test_parent_gets_reduced_limits_and_own_cgroup(self):
        self.configs = [self.cfg('a'), self.cfg('b')]
        N.main()
        parent = [e for e in self.events if e[0] == 'parent'][0]
        self.assertEqual(parent[2], Limits(memory_bytes=256 * MIB, cpu_millis=250, pids=32, uid=65532))
        self.assertEqual(self.limits.memory_bytes, 1 << 30)
        self.assertIn(('parent_cgroup', os.getpid(), EXPECTED), self.events)

    def test_signals_only_set_the_stop_event_passed_to_serve(self):
        self.configs = [self.cfg('a'), self.cfg('b')]
        N.main()
        self.assertEqual(set(self.handlers), {signal.SIGTERM, signal.SIGINT})
        for number in (signal.SIGTERM, signal.SIGINT):
            self.stop.clear()
            self.handlers[number](number, None)
            self.assertTrue(self.stop.is_set())

    def test_handlers_are_installed_before_serve(self):
        self.configs = [self.cfg('a'), self.cfg('b')]
        seen = []
        with patch.object(signal, 'signal', lambda number, handler: seen.append((number, list(self.names())))):
            N.main()
        self.assertEqual([n for n, _ in seen], [signal.SIGTERM, signal.SIGINT])
        self.assertTrue(all('serve' not in names and 'parent_cgroup' in names for _, names in seen))

    def test_maintenance_schema_loads_record_without_recovery(self):
        self.configs = [self.cfg('m', N.LIVE_GENERATION_SCHEMAS[0])]
        N.main()
        self.assertEqual(self.names()[2:], ['configuration', 'maintenance', 'configured', 'parent', 'parent_cgroup',
                                            'paper', 'serve'])
        self.assertIs(self.serve()[1], self.maintenance)

    def test_retirement_recovers_retiring_digest_then_loads_record(self):
        self.configs = [self.cfg('r', N.LIVE_RETIREMENT_RUNTIME_SCHEMA),
                        self.cfg('s', N.LIVE_RETIREMENT_RUNTIME_SCHEMA)]
        N.main()
        self.assertEqual(self.names()[2:6], ['configuration', 'finish', 'configuration', 'maintenance'])
        self.assertEqual(self.events[3], ('finish', {'retiring_digest': 'r'}))
        self.assertEqual(self.events[5], ('maintenance', 's'))
        self.assertEqual(self.events[6], ('configured', 's'))

    def test_retirement_that_leaves_an_ordinary_runtime_prepares_it(self):
        self.configs = [self.cfg('r', N.LIVE_RETIREMENT_RUNTIME_SCHEMA), self.cfg('s'), self.cfg('t')]
        N.main()
        self.assertEqual(self.names()[2:8], ['configuration', 'finish', 'configuration', 'finish', 'configuration',
                                             'prepare'])
        self.assertEqual(self.events[3], ('finish', {'retiring_digest': 'r'}))
        self.assertEqual(self.events[5], ('finish', {}))
        self.assertEqual(self.events[7][1:], ('t', 'DRYRUN'))
        self.assertEqual(self.configs, [])

    def test_unreadable_paper_commission_is_logged_and_serve_still_runs(self):
        for error in (OSError('fixture'), ValueError('fixture')):
            self.events.clear()
            self.configs = [self.cfg('a'), self.cfg('b')]
            self.paper = error
            with self.assertLogs(N.__name__, logging.ERROR) as logs:
                N.main()
            self.assertEqual(logs.output, ['ERROR:%s:paper_incumbent_commission_config_unavailable error_type=%s'
                                           % (N.__name__, type(error).__name__)])
            self.assertIsNone(self.serve()[2]['paper_incumbent_commission'])

    def test_other_paper_errors_stop_before_serve(self):
        self.configs = [self.cfg('a'), self.cfg('b')]
        self.paper = KeyError('fixture')
        with self.assertRaises(KeyError):
            N.main()
        self.assertNotIn('serve', self.names())


class MainLive(Main):
    environment = 'LIVE'

    def test_live_uses_live_consumer_ledger_and_live_mode(self):
        self.configs = [self.cfg('a'), self.cfg('b')]
        N.main()
        self.assertEqual(self.events[1],
                         ('consumer', 'intake', str(N.ROOT / '14_ledgers/research_live_consumer_v1')))
        self.assertEqual([e for e in self.events if e[0] == 'prepare'], [('prepare', 'b', 'LIVE')])

    test_ordinary_path_recovers_then_rereads_then_prepares = None
    test_retirement_that_leaves_an_ordinary_runtime_prepares_it = None


class CommandLine(unittest.TestCase):
    def test_only_the_three_entry_forms_are_accepted(self):
        source = REAL_PATH(N.__file__).read_text()
        guard = source[source.index('if __name__ == "__main__":'):]
        self.assertIn('_need(sys.argv[1:] in ([], ["--launch-fixed"], ["--supervise-fixed"]), '
                      '"native_no_arbitrary_cli")', guard)
        calls = []
        scope = {'__name__': '__main__', 'sys': SimpleNamespace(argv=None), '_need': N._need,
                 'launch_fixed': lambda: calls.append('launch'), 'supervise_fixed': lambda: calls.append('supervise'),
                 'main': lambda: calls.append('main')}
        for argv, expected in ((['x'], ['main']), (['x', '--launch-fixed'], ['launch']),
                               (['x', '--supervise-fixed'], ['supervise'])):
            calls.clear()
            scope['sys'].argv = argv
            exec(compile(guard, N.__file__, 'exec'), dict(scope))
            self.assertEqual(calls, expected)
        for argv in (['x', '--other'], ['x', '--launch-fixed', '--supervise-fixed'], ['x', '--launch-fixed=1'],
                     ['x', '']):
            calls.clear()
            scope['sys'].argv = argv
            with self.assertRaises(ContractError) as caught:
                exec(compile(guard, N.__file__, 'exec'), dict(scope))
            self.assertEqual(str(caught.exception), 'native_no_arbitrary_cli')
            self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
