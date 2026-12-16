"""Consumer container plan: the exact fixed Docker argument list for a prepared dry run, the checks that come before
it, and the plan record it returns.  The plan is only built, never launched.  The runtime adapter check and the stored
run lookup are stand-ins; the Consumer and its limits are real, over a temporary folder.  No container is started and
no account, venue or credential is used."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import tempfile
import unittest

from executor import freqtrade_consumer as C
from executor import native_prepare_profile

DIGEST = 'c' * 64
ENTRY = '/opt/quant-fabric/06_services/freqtrade/venv/bin/python'
VENV = '/opt/quant-fabric/06_services/freqtrade/venv'
LIMITS = C.Limits(image='registry.local/ft@sha256:' + 'a' * 64, memory_bytes=600_000_000, cpu_millis=700, pids=64,
                  state_bytes=64_000_000, local_preflight_sha256='b' * 64, python_entry=ENTRY,
                  readonly_runtime_mounts=((VENV, VENV),))


def expected_argv(base, run_id, strategy, limits=LIMITS, cpus='0.700'):
    argv = ['docker', 'run', '--detach', '--pull=never', '--read-only', '--init',
            '--name', 'qf-' + run_id, '--restart=no', '--stop-timeout=30',
            '--user', '65532:65532', '--cap-drop=ALL',
            '--security-opt=no-new-privileges:true', '--pids-limit', str(limits.pids),
            '--memory', str(limits.memory_bytes), '--memory-swap', str(limits.memory_bytes),
            '--cpus', cpus, '--network', 'qf-thin-paper-egress',
            '--ulimit', 'core=0', '--ulimit', 'nofile=1024:1024', '--log-driver=none',
            '--tmpfs', '/tmp:rw,noexec,nosuid,nodev,size=16777216',
            '--mount', 'type=bind,src=%s/input,dst=/input,readonly,bind-propagation=rprivate' % base,
            '--mount', 'type=bind,src=%s/state,dst=/state,bind-propagation=rprivate' % base,
            '--env', 'HOME=/state/home']
    for source, target in limits.readonly_runtime_mounts:
        argv += ['--mount', 'type=bind,src=%s,dst=%s,readonly,bind-propagation=rprivate' % (source, target)]
    return argv + ['--entrypoint', limits.python_entry, limits.image,
                   '-B', '-m', 'freqtrade', 'trade', '--dry-run', '--config', '/input/config.json',
                   '--userdir', '/state/user_data', '--strategy-path', '/input/strategies',
                   '--strategy', strategy, '--db-url', 'sqlite:////state/trades.dryrun.sqlite',
                   '--logfile', '/state/freqtrade.log']


def plan_digest(argv):
    return hashlib.sha256(json.dumps(argv, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                                     allow_nan=False).encode()).hexdigest()


class Plan(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.consumer = C.Consumer(None, self.root / 'consumer')
        self.log = []
        self.stored = {'package_sha256': DIGEST, 'run_id': 'dry-' + 'e' * 32, 'strategy_class': 'StoredStrategy'}
        patcher = mock.patch.object(native_prepare_profile, 'require_runtime_adapter', self.adapter)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(C.Consumer, '_authoritative', self.authoritative)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.given = {'package_sha256': DIGEST, 'run_id': 'given-run', 'strategy_class': 'GivenStrategy'}

    def adapter(self, record):
        self.log.append(('adapter', record))

    def authoritative(self, record):
        self.log.append(('authoritative', record))
        return self.stored

    def plan(self, record=None, limits=LIMITS, consumer=None):
        consumer = self.consumer if consumer is None else consumer
        return consumer.container_plan(self.given if record is None else record, limits)

    def refused(self, code, **kwargs):
        with self.assertRaises(C.ContractError) as caught:
            self.plan(**kwargs)
        self.assertEqual(str(caught.exception), code)

    def test_plan_is_the_exact_fixed_argv_from_the_stored_record(self):
        plan = self.plan()
        base = self.consumer.directory / DIGEST
        argv = expected_argv(base, self.stored['run_id'], 'StoredStrategy')
        self.assertEqual(plan['argv'], argv)
        self.assertEqual(plan, {'argv': argv, 'package_sha256': DIGEST, 'run_id': self.stored['run_id'],
                                'plan_sha256': plan_digest(argv), 'local_preflight_sha256': 'b' * 64,
                                'state_hard_quota_required': 64_000_000, 'launched': False,
                                'isolation': 'UNVERIFIED',
                                'blocker': 'runtime_guardian_and_local_preflight_required'})
        self.assertIs(plan['launched'], False)
        self.assertEqual(self.log, [('adapter', self.given), ('authoritative', self.given)])

    def test_plan_digest_covers_every_argument(self):
        first = self.plan()
        self.stored = dict(self.stored, run_id='dry-' + 'f' * 32)
        second = self.plan()
        self.assertNotEqual(first['plan_sha256'], second['plan_sha256'])
        self.assertEqual(second['plan_sha256'], plan_digest(second['argv']))

    def test_digest_is_written_without_ascii_escapes(self):
        self.stored = dict(self.stored, strategy_class='Stratégie')
        plan = self.plan()
        self.assertEqual(plan['plan_sha256'], plan_digest(plan['argv']))
        self.assertNotEqual(plan['plan_sha256'], hashlib.sha256(json.dumps(
            plan['argv'], sort_keys=True, separators=(',', ':')).encode()).hexdigest())

    def test_cpu_share_has_three_decimals(self):
        # Odd thousandths show that the share is not rounded to two places before it is written with three.
        for millis, cpus in ((100, '0.100'), (700, '0.700'), (1250, '1.250'), (2000, '2.000'), (1251, '1.251'),
                             (101, '0.101'), (1999, '1.999')):
            with self.subTest(millis=millis):
                limits = replace(LIMITS, cpu_millis=millis)
                argv = self.plan(limits=limits)['argv']
                self.assertEqual(argv[argv.index('--cpus') + 1], cpus)

    def test_memory_swap_equals_memory_and_limits_come_from_the_limits(self):
        limits = replace(LIMITS, memory_bytes=1_000_000_000, pids=17, state_bytes=99_000_000,
                         local_preflight_sha256='d' * 64, image='registry.local/other@sha256:' + 'c' * 64,
                         python_entry='/opt/quant-fabric/06_services/freqtrade/venv2/bin/python')
        plan = self.plan(limits=limits)
        self.assertEqual(plan['argv'], expected_argv(self.consumer.directory / DIGEST, self.stored['run_id'],
                                                     'StoredStrategy', limits))
        self.assertEqual((plan['local_preflight_sha256'], plan['state_hard_quota_required']), ('d' * 64, 99_000_000))

    def test_every_runtime_mount_is_read_only_and_in_order(self):
        mounts = ((VENV, VENV), ('/opt/quant-fabric/06_services/freqtrade/lib', '/opt/quant-fabric/06_services/freqtrade/lib'))
        limits = replace(LIMITS, readonly_runtime_mounts=mounts)
        argv = self.plan(limits=limits)['argv']
        self.assertEqual(argv, expected_argv(self.consumer.directory / DIGEST, self.stored['run_id'],
                                             'StoredStrategy', limits))
        at = argv.index('--entrypoint')
        self.assertEqual(argv[at - 4:at], ['--mount', 'type=bind,src=%s,dst=%s,readonly,bind-propagation=rprivate'
                                           % (VENV, VENV), '--mount', 'type=bind,src=%s,dst=%s,readonly,'
                                           'bind-propagation=rprivate' % (mounts[1][0], mounts[1][1])])

    def test_adapter_refusal_comes_first(self):
        def refuse(record):
            raise C.ContractError('stand_in_adapter')
        with mock.patch.object(native_prepare_profile, 'require_runtime_adapter', refuse):
            self.refused('stand_in_adapter', limits=replace(LIMITS, image='bad'))
        self.assertEqual(self.log, [])

    def test_native_profile_run_needs_the_original_observer(self):
        for value in ('9' * 64, '', None):
            with self.subTest(value=value):
                record = dict(self.given, native_profile_sha256=value)
                self.refused('account_bridge_requires_original_native_observer', record=record,
                             limits=replace(LIMITS, image='bad'))
                self.assertEqual(self.log[-1], ('adapter', record))
        self.assertNotIn('authoritative', [entry[0] for entry in self.log])

    def test_limits_are_validated_before_the_stored_record(self):
        self.refused('pinned_runtime_preflight_required', limits=replace(LIMITS, image='ft:latest'))
        self.refused('finite_consumer_limits_required', limits=replace(LIMITS, pids=200))
        self.assertNotIn('authoritative', [entry[0] for entry in self.log])

    def test_stored_record_refusal_stops_the_plan(self):
        def refuse(consumer, record):
            raise C.ContractError('stand_in_binding')
        with mock.patch.object(C.Consumer, '_authoritative', refuse):
            self.refused('stand_in_binding')

    def test_mount_path_must_not_hold_a_comma_or_line_break(self):
        for name in ('a,b', 'a\nb', 'a\rb'):
            with self.subTest(name=name):
                consumer = C.Consumer(None, self.root / name)
                with self.assertRaises(C.ContractError) as caught:
                    self.plan(consumer=consumer)
                self.assertEqual(str(caught.exception), 'container_mount_path')
                self.assertEqual(self.log[-1], ('authoritative', self.given))
        consumer = C.Consumer(None, self.root / 'a b;c')
        argv = self.plan(consumer=consumer)['argv']
        self.assertEqual(argv[argv.index('--mount') + 1],
                         'type=bind,src=%s/input,dst=/input,readonly,bind-propagation=rprivate'
                         % (consumer.directory / DIGEST))

    def test_the_stored_digest_names_the_mounts(self):
        self.stored = dict(self.stored, package_sha256='7' * 64)
        plan = self.plan()
        self.assertEqual(plan['package_sha256'], '7' * 64)
        self.assertIn('type=bind,src=%s/state,dst=/state,bind-propagation=rprivate'
                      % (self.consumer.directory / ('7' * 64)), plan['argv'])

    def test_limits_validate_is_called(self):
        calls = []
        limits = SimpleNamespace(validate=lambda: calls.append('validate') or (_ for _ in ()).throw(
            C.ContractError('stand_in_limits')))
        self.refused('stand_in_limits', limits=limits)
        self.assertEqual(calls, ['validate'])


if __name__ == '__main__':
    unittest.main()
