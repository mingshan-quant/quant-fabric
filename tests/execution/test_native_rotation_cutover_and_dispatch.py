"""Native TEST rotation helpers that had no direct test: the signed retirement cutover window, recognizing a
protected worker generation on an already-selected live run, the market network freshness check, and dispatching
deferred development packages. Every supervisor, consumer, file read and custody call is a stand-in; nothing here
starts a worker, changes a firewall, or reaches a venue or order."""
from datetime import datetime, timedelta, timezone
import json
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from executor import account_native_client as AC, freqtrade_native_supervisor as N
from executor import native_development_custody as DC, native_test_rotation as T
from producer.contract_v1 import ContractError

OLD, NEXT, ADMISSION = 'a' * 64, 'b' * 64, 'c' * 64
WORKER = 'd' * 64


class RetirementCutover(unittest.TestCase):
    event = {'old': OLD, 'next': NEXT, 'signed_retirement': {
        'execute_at': '2026-12-01T10:00:00Z', 'expires_at': '2026-12-01T11:00:00Z',
        'writer_package_sha256': OLD, 'successor_package_sha256': NEXT, 'successor_admission_sha256': ADMISSION}}

    def refused(self, event, admission, now):
        with self.assertRaises(ContractError) as caught:
            T.check_retirement_cutover(event, admission, now)
        self.assertEqual(str(caught.exception), 'native_rotation_retirement_cutover_authority_expired')

    def test_window_opens_at_execute_time_and_closes_before_expiry(self):
        for now in ('2026-12-01T10:00:00Z', '2026-12-01T10:59:59.999999Z'):
            self.assertIsNone(T.check_retirement_cutover(self.event, ADMISSION, now))
        for now in ('2026-12-01T09:59:59.999999Z', '2026-12-01T11:00:00Z'):
            self.refused(self.event, ADMISSION, now)

    def test_writer_successor_and_admission_must_match_the_signature(self):
        self.refused(dict(self.event, old=NEXT), ADMISSION, '2026-12-01T10:30:00Z')
        self.refused(dict(self.event, next=OLD), ADMISSION, '2026-12-01T10:30:00Z')
        self.refused(self.event, OLD, '2026-12-01T10:30:00Z')

    def test_times_must_be_utc_text(self):
        with self.assertRaises(ContractError) as caught:
            T.check_retirement_cutover(self.event, ADMISSION, '2026-12-01 10:30:00')
        self.assertEqual(str(caught.exception), 'utc_z_required')


class SameNetWriter(unittest.TestCase):
    def setUp(self):
        self.limits = {'uid': 65532, 'memory_bytes': 1 << 30, 'release_root': '/r/1', 'collector_source_sha256': 'e',
                       'local_preflight_sha256': 'f', 'cpu_millis': 500}
        self.proof = {'schema': 'native_current_LIVE_runtime_v1', 'run_id': 'run-1', 'package_sha256': NEXT}
        self.after = {'selected_package_sha256': NEXT, 'commission_source': {'x': 1}, 'limits': dict(self.limits),
                      'preflight': dict(self.proof)}
        self.actual = json.loads(json.dumps(self.after))
        self.actual['preflight']['live_net_worker_sha256'] = WORKER
        self.actual['limits'].update(release_root='/r/2', collector_source_sha256='g', local_preflight_sha256='h')
        self.record = {'run_id': 'run-1', 'package_sha256': NEXT}
        self.connection = sqlite3.connect(':memory:')
        self.addCleanup(self.connection.close)
        self.connection.execute('CREATE TABLE runs(digest TEXT PRIMARY KEY, record TEXT)')
        self.connection.execute('INSERT INTO runs VALUES(?,?)', (NEXT, json.dumps({'stored': True})))
        self.consumer = SimpleNamespace(_authoritative=Mock(side_effect=lambda stored: self.record))
        self.supervisor = Mock()
        self.supervisor.plan.return_value = {'fixture': 'plan'}
        self.configured = []
        p = patch.object(N, '_configured_supervisor',
                         lambda consumer, cfg: self.configured.append((consumer, cfg)) or self.supervisor)
        p.start()
        self.addCleanup(p.stop)

    def check(self):
        return T._completed_selection_has_same_net_writer(
            self.consumer, self.connection, {'next': NEXT}, json.dumps(self.after).encode(),
            json.dumps(self.actual).encode())

    def assert_refused(self):
        self.assertIs(self.check(), False)
        self.supervisor._preflight.assert_not_called()

    def test_same_writer_generation_is_recognized_and_preflighted(self):
        self.assertIs(self.check(), True)
        self.consumer._authoritative.assert_called_once_with({'stored': True})
        self.assertEqual(self.configured, [(self.consumer, self.actual)])
        self.supervisor._net_worker_artifacts.assert_not_called()
        self.supervisor.plan.assert_called_once_with(self.record)
        self.supervisor._preflight.assert_called_once_with(self.record, {'fixture': 'plan'}, self.actual['preflight'])

    def test_cpu_change_requires_cpu_bound_worker_artifacts(self):
        self.actual['limits']['cpu_millis'] = 750
        self.assertIs(self.check(), True)
        self.supervisor._net_worker_artifacts.assert_called_once_with(self.record, require_cpu_binding=True)

    def test_non_object_configuration_is_not_recognized(self):
        self.after = [self.after]
        self.assert_refused()
        self.after, self.actual = self.actual, 'text'
        self.assert_refused()

    def test_other_configuration_change_is_not_recognized(self):
        self.actual['commission_source'] = {'x': 2}
        self.assert_refused()

    def test_worker_digest_must_be_lowercase_hex(self):
        for value in ('', 'D' * 64, 'd' * 63, 'd' * 64 + '\n', 7):
            self.actual['preflight']['live_net_worker_sha256'] = value
            self.assert_refused()
        del self.actual['preflight']['live_net_worker_sha256']
        self.assert_refused()

    def test_selection_and_proof_must_name_the_next_package(self):
        self.after['selected_package_sha256'] = OLD
        self.actual['selected_package_sha256'] = OLD
        self.assert_refused()

    def test_original_must_be_a_current_live_runtime(self):
        self.after['preflight']['schema'] = 'other'
        self.actual['preflight']['schema'] = 'other'
        self.assert_refused()

    def test_proof_identity_must_be_unchanged(self):
        for key, value in (('schema', 'other'), ('run_id', 'run-2'), ('package_sha256', OLD)):
            self.setUp()
            self.actual['preflight'][key] = value
            self.assert_refused()

    def test_new_proof_run_must_be_the_original_run_even_if_record_follows(self):
        self.actual['preflight']['run_id'] = 'run-2'
        self.record = {'run_id': 'run-2', 'package_sha256': NEXT}
        self.assert_refused()

    def test_both_proofs_naming_another_package_are_refused(self):
        self.after['preflight']['package_sha256'] = OLD
        self.actual['preflight']['package_sha256'] = OLD
        self.assert_refused()

    def test_proof_or_limits_that_are_not_objects_are_refused(self):
        for side, key in (('after', 'preflight'), ('actual', 'preflight'), ('after', 'limits'), ('actual', 'limits')):
            self.setUp()
            getattr(self, side)[key] = ['not', 'object']
            self.assert_refused()

    def test_only_release_collector_preflight_and_cpu_limits_may_change(self):
        for key in ('release_root', 'collector_source_sha256', 'local_preflight_sha256', 'cpu_millis'):
            self.setUp()
            self.actual['limits'][key] = 'changed'
            self.assertIs(self.check(), True)
        for key, value in (('uid', 0), ('memory_bytes', 1), ('extra', 1)):
            self.setUp()
            self.actual['limits'][key] = value
            self.assert_refused()

    def test_record_must_match_proof_run_and_next_package(self):
        self.record = {'run_id': 'run-2', 'package_sha256': NEXT}
        self.assert_refused()
        self.record = {'run_id': 'run-1', 'package_sha256': OLD}
        self.assert_refused()


class MarketNetworkCurrent(unittest.TestCase):
    def setUp(self):
        self.reads = []
        self.raw = b'{"network":"fixture"}'
        self.content = self.raw
        p = patch.object(N, '_read', lambda path, maximum: self.reads.append((path, maximum)) or self.content)
        p.start()
        self.addCleanup(p.stop)
        self.next = Mock()

    def network(self, seconds):
        return ('/fixture/network.json', self.raw, datetime.now(timezone.utc) + timedelta(seconds=seconds), None)

    def test_unexpired_unchanged_network_is_current_after_files_check(self):
        self.assertIs(T._market_network_current(self.network(600), self.next), True)
        self.assertEqual(self.reads, [('/fixture/network.json', 4096)])
        self.next._network_files.assert_called_once_with()

    def test_expired_network_is_not_current_and_not_read(self):
        self.assertIs(T._market_network_current(self.network(-1), self.next), False)
        self.assertEqual(self.reads, [])
        self.next._network_files.assert_not_called()

    def test_reserve_moves_the_expiry_earlier(self):
        self.assertIs(T._market_network_current(self.network(600), self.next, reserve_seconds=900), False)
        self.assertIs(T._market_network_current(self.network(900), self.next, reserve_seconds=600), True)

    def test_expiry_at_this_instant_is_not_current(self):
        instant = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return instant
        network = ('/fixture/network.json', self.raw, instant, None)
        with patch.object(T, 'datetime', Clock):
            self.assertIs(T._market_network_current(network, self.next), False)
            self.assertIs(T._market_network_current(network[:2] + (instant + timedelta(microseconds=1), None),
                                                    self.next), True)
            self.assertIs(T._market_network_current(network[:2] + (instant + timedelta(seconds=30), None),
                                                    self.next, reserve_seconds=30), False)

    def test_changed_network_is_not_current(self):
        self.content = b'{"network":"other"}'
        self.assertIs(T._market_network_current(self.network(600), self.next), False)
        self.next._network_files.assert_not_called()

    def test_read_or_files_failure_is_not_current(self):
        for error in (OSError('fixture'), ValueError('fixture'), ContractError('fixture')):
            self.next._network_files.side_effect = error
            self.assertIs(T._market_network_current(self.network(600), self.next), False)

    def test_other_failures_are_not_hidden(self):
        self.next._network_files.side_effect = KeyError('fixture')
        with self.assertRaises(KeyError):
            T._market_network_current(self.network(600), self.next)


class DeferredDevelopment(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.gate = {'new_entries_allowed': True}
        self.results = {}
        rec = self.events.append

        def schedule(supervisor, controller, record, package, selected):
            rec(('schedule', supervisor, controller, record, package, selected))
            result = self.results.get(package, False)
            if isinstance(result, BaseException):
                raise result
            return result
        for target, name, value in (
                (AC, 'read_fixed', lambda path, owner, limit: rec(('gate', str(path), owner, limit)) or self.gate),
                (DC, 'schedule_development', schedule),
                (DC, 'defer_retry', lambda supervisor, package, now: rec(('retry', package, type(now)))),
                (T.os, 'geteuid', lambda: 4242)):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.base = T.Path('/fixture/run')

    def dispatch(self, deferred):
        T._dispatch_deferred_development('sup', 'ctl', {'run_id': 'r'}, self.base, deferred)

    def test_nothing_deferred_reads_nothing(self):
        self.dispatch([])
        self.assertEqual(self.events, [])

    def test_closed_entry_gate_dispatches_nothing(self):
        for gate in ({'new_entries_allowed': False}, {'new_entries_allowed': 1}, {}):
            self.events.clear()
            self.gate = gate
            self.dispatch([('p1', 's1')])
            self.assertEqual(self.events, [('gate', '/fixture/run/control/entry_gate.json', 4242, 50_000)])

    def test_first_scheduled_package_stops_the_round(self):
        self.results = {'p1': False, 'p2': True}
        self.dispatch([('p1', 's1'), ('p2', 's2'), ('p3', 's3')])
        self.assertEqual([e[4] for e in self.events if e[0] == 'schedule'], ['p1', 'p2'])
        self.assertEqual(self.events[1], ('schedule', 'sup', 'ctl', {'run_id': 'r'}, 'p1', 's1'))

    def test_failed_package_is_deferred_logged_and_next_one_tried(self):
        for error in (OSError('x'), ValueError('x'), TypeError('x'), KeyError('x'), AttributeError('x')):
            self.events.clear()
            self.results = {'p1': error, 'p2': True}
            with self.assertLogs(T.__name__, 'WARNING') as logs:
                self.dispatch([('p1', 's1'), ('p2', 's2')])
            self.assertEqual([e for e in self.events if e[0] != 'gate'],
                             [('schedule', 'sup', 'ctl', {'run_id': 'r'}, 'p1', 's1'), ('retry', 'p1', float),
                              ('schedule', 'sup', 'ctl', {'run_id': 'r'}, 'p2', 's2')])
            self.assertEqual(logs.output, ['WARNING:%s:native development dispatch package=p1 error_type=%s'
                                           % (T.__name__, type(error).__name__)])

    def test_other_failures_stop_the_round(self):
        self.results = {'p1': RuntimeError('fixture')}
        with self.assertRaises(RuntimeError):
            self.dispatch([('p1', 's1'), ('p2', 's2')])
        self.assertNotIn('retry', [e[0] for e in self.events])


if __name__ == '__main__':
    unittest.main()
