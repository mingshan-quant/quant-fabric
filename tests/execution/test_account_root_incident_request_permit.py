"""Native account Root incident request: the permit it publishes after the gate decides, the projection it returns,
and the rewrite to REJECTED when the final sample expires during the write.  The gate, the incident, the clock and
the permit writer are stand-ins; no account, venue, order, credential or real control file is touched."""
import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import unittest

from executor import account_native_root as A
from executor.account_gate_v1 import digest, stamp
from executor.account_native_client import h
from executor.keyless_test_incident_v1 import FinalSampleExpired
from producer.contract_v1 import ContractError

UTC = timezone.utc
SIGNAL = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)
NOW = SIGNAL + timedelta(seconds=10)
TTL = 60
FRAME_DEADLINE = SIGNAL + timedelta(seconds=300)
PROJECTED = ('equity', 'day_start_equity', 'peak_equity', 'day_halt', 'drawdown_halt', 'live_enabled',
             'risk_kind', 'historical_reconciliation', 'native_history_reconciled', 'incident_held_notional',
             'base_policy_source_commit', 'effective_source_commit', 'target_dispatch_state',
             'incident_new_entries_allowed', 'incident_request_offer')


def body(**changes):
    value = {'intent_id': 'intent-1', 'run_id': 'run-1', 'package_sha256': 'p' * 64, 'execution_version': 3,
             'signal_at': stamp(SIGNAL), 'client_order_id': 'qf-1'}
    value.update(changes)
    return value


def account():
    value = {key: 'v-' + key for key in PROJECTED}
    value.update(risk_day='2026-12-01', unrelated='left out')
    return value


class Incident:
    def __init__(self, log, now=NOW, fail_at=None, frame_deadline=FRAME_DEADLINE):
        self.log, self.now, self.fail_at, self.calls = log, now, fail_at, 0
        self.frame = {'deadline': stamp(frame_deadline), 'at': '2026-12-01T12:00:09Z', 'target_view': {}}
        self.doc = {'baseline_sha256': 'b' * 64}
        self.hids = {'run-0', 'run-2'}

    def final_sample_fresh(self):
        self.calls += 1
        self.log.append(('fresh', self.calls))
        if self.fail_at == self.calls:
            raise ContractError('stale_sample')
        return self.now

    def risk_view(self, view):
        self.log.append(('risk_view', view))
        return account()


class Request(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.written = []
        patcher = mock.patch.object(A, 'atomic', lambda path, value, *, mode: (
            self.log.append(('write', value['state'])), self.written.append((path, dict(value), mode))))
        patcher.start()
        self.addCleanup(patcher.stop)

    def root(self, outcome=None, clock=NOW, **incident):
        r = A.NativeAccountRoot.__new__(A.NativeAccountRoot)
        outcome = {'allowed': True, 'reason': 'ALLOWED'} if outcome is None else outcome

        def authorize(value, root, control, quotes, collector):
            self.log.append(('authorize', value, root, control, quotes, collector))
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome
        r.gate = SimpleNamespace(authorize_incident_request=authorize, scope='SCOPE')
        r.incident = Incident(self.log, **incident)
        r.cfg = {'signal_ttl_seconds': TTL}
        r.record = {'run_id': 'run-1'}
        r.base = Path('/srv/base')
        r.clock = lambda: clock
        return r

    def request(self, r, value=None):
        return r._incident_request(body() if value is None else value, 'CONTROL', 'QUOTES', 'COLLECTOR')

    def permit(self, state='AUTHORIZED', reason='ALLOWED', now=NOW, valid_until=NOW + timedelta(seconds=15),
               value=None):
        value = body() if value is None else value
        return {'schema_version': 1, 'scope': 'SCOPE', 'intent_sha256': h(value), 'intent_id': 'intent-1',
                'run_id': 'run-1', 'package_sha256': 'p' * 64, 'execution_version': 3,
                'expires_at': '2026-12-01T12:01:00Z', 'observed_at': stamp(now), 'valid_until': stamp(valid_until),
                'risk_day': '2026-12-01', 'state': state, 'reason': reason,
                'source_sha256': digest({'history': 'b' * 64, 'frame': self.frame})}

    def test_an_allowed_request_publishes_an_authorized_permit_and_returns_the_projection(self):
        r = self.root()
        self.frame = copy.deepcopy(r.incident.frame)
        source = digest({'history': 'b' * 64, 'frame': self.frame})
        state = self.request(r)
        self.assertEqual(r.incident.frame, self.frame)
        self.assertEqual(self.written, [(Path('/srv/base/control/account_permit.json'), self.permit(), 0o444)])
        self.assertEqual(self.written[0][1]['source_sha256'], source)
        expected = {key: 'v-' + key for key in PROJECTED}
        expected.update(scope='SCOPE', observed_at='2026-12-01T12:00:09Z', source_sha256=source,
                        scope_run_ids=['run-0', 'run-1', 'run-2'], risk_day_utc='2026-12-01',
                        last_intent_id='intent-1', permit_state='AUTHORIZED')
        self.assertEqual(state, expected)
        self.assertEqual([event[0] for event in self.log],
                         ['authorize', 'fresh', 'risk_view', 'fresh', 'write', 'fresh'])
        self.assertEqual(self.log[0], ('authorize', body(), r, 'CONTROL', 'QUOTES', 'COLLECTOR'))
        self.assertEqual(self.log[2], ('risk_view', {'local_phase': 'REQUESTED', 'local_request_body': body(),
                                                     'local_order_id': None, 'signal_consumed': False,
                                                     'native_dispatches': []}))

    def test_a_refused_outcome_is_published_as_rejected_with_its_reason(self):
        r = self.root({'allowed': False, 'reason': 'DAY_HALT'}, clock=NOW + timedelta(days=1))
        self.frame = copy.deepcopy(r.incident.frame)
        state = self.request(r)
        self.assertEqual(r.incident.frame, self.frame)
        self.assertEqual([w[1] for w in self.written], [self.permit('REJECTED', 'DAY_HALT')])
        self.assertEqual(state['permit_state'], 'REJECTED')

    def test_the_signal_window_is_closed_at_the_ttl_and_open_at_the_signal(self):
        cases = [(SIGNAL - timedelta(microseconds=1), 'REJECTED'), (SIGNAL, 'AUTHORIZED'),
                 (SIGNAL + timedelta(seconds=TTL) - timedelta(microseconds=1), 'AUTHORIZED'),
                 (SIGNAL + timedelta(seconds=TTL), 'REJECTED')]
        for now, state in cases:
            with self.subTest(now=now):
                self.written.clear()
                r = self.root(now=now, clock=now)
                self.request(r)
                self.assertEqual(self.written[0][1]['state'], state)
                self.assertEqual(self.written[0][1]['reason'], 'ALLOWED')
                self.assertEqual(self.written[0][1]['observed_at'], stamp(now))

    def test_valid_until_is_the_earliest_of_fifteen_seconds_frame_and_signal_deadline(self):
        cases = [
            (dict(), NOW + timedelta(seconds=15)),
            (dict(frame_deadline=NOW + timedelta(seconds=5)), NOW + timedelta(seconds=5)),
            (dict(now=SIGNAL + timedelta(seconds=50)), SIGNAL + timedelta(seconds=TTL)),
        ]
        for incident, until in cases:
            with self.subTest(until=until):
                self.written.clear()
                r = self.root(clock=incident.get('now', NOW), **incident)
                self.request(r)
                self.assertEqual(self.written[0][1]['valid_until'], stamp(until))
                self.assertEqual(self.written[0][1]['expires_at'], '2026-12-01T12:01:00Z')
            with self.subTest(until=until, clock='at the limit after the write'):
                self.written.clear()
                self.assert_rewritten(self.root(clock=until, **incident))
                self.assertEqual(self.written[0][1]['state'], 'AUTHORIZED')
                self.assertEqual(self.written[0][1]['valid_until'], stamp(until))
            with self.subTest(until=until, clock='just inside the limit after the write'):
                self.written.clear()
                self.request(self.root(clock=until - timedelta(microseconds=1), **incident))
                self.assertEqual([w[1]['state'] for w in self.written], ['AUTHORIZED'])

    def test_the_ttl_comes_from_the_configuration(self):
        r = self.root()
        r.cfg = {'signal_ttl_seconds': 5}
        self.request(r)
        self.assertEqual(self.written[0][1]['state'], 'REJECTED')
        self.assertEqual(self.written[0][1]['expires_at'], '2026-12-01T12:00:05Z')

    def test_the_permit_names_the_request_run_and_the_projection_the_root_run(self):
        r = self.root()
        r.record = {'run_id': 'root-run'}
        state = self.request(r, body(run_id='request-run'))
        self.assertEqual(self.written[0][1]['run_id'], 'request-run')
        self.assertEqual(state['scope_run_ids'], ['root-run', 'run-0', 'run-2'])

    def test_the_intent_hash_covers_the_whole_body(self):
        value = body(extra='x')
        r = self.root()
        self.request(r, value)
        self.assertEqual(self.written[0][1]['intent_sha256'], h(value))
        self.assertNotEqual(h(value), h(body()))

    def assert_rewritten(self, r):
        with self.assertRaises(FinalSampleExpired) as raised:
            self.request(r)
        self.assertEqual(str(raised.exception), 'incident_final_sample_expired')
        self.assertIsNone(raised.exception.__cause__)
        self.assertTrue(raised.exception.__suppress_context__)
        self.assertEqual(len(self.written), 2)
        first, second = self.written
        self.assertEqual(second[0], first[0])
        self.assertEqual(second[2], 0o444)
        self.assertEqual(second[1], dict(first[1], state='REJECTED', reason='FINAL_SAMPLE_EXPIRED_DURING_WRITE'))

    def test_a_sample_that_expires_during_the_write_rewrites_the_permit_as_rejected(self):
        self.assert_rewritten(self.root(fail_at=3))

    def test_an_authorized_permit_that_outlived_its_validity_while_written_is_rejected(self):
        for clock in (NOW + timedelta(seconds=15), NOW + timedelta(seconds=16)):
            with self.subTest(clock=clock):
                self.written.clear()
                self.assert_rewritten(self.root(clock=clock))
        self.written.clear()
        self.request(self.root(clock=NOW + timedelta(seconds=15) - timedelta(microseconds=1)))
        self.assertEqual(len(self.written), 1)

    def test_a_signal_that_expires_after_a_late_sample_rewrites_the_permit(self):
        sampled = SIGNAL + timedelta(seconds=50)
        expired = SIGNAL + timedelta(seconds=TTL)
        self.assert_rewritten(self.root(now=sampled, clock=expired))
        first, second = self.written
        self.assertEqual((first[1]['state'], first[1]['reason']), ('AUTHORIZED', 'ALLOWED'))
        self.assertEqual(first[1]['observed_at'], stamp(sampled))
        self.assertEqual(first[1]['valid_until'], stamp(expired))
        self.assertEqual((second[1]['state'], second[1]['reason']), ('REJECTED', 'FINAL_SAMPLE_EXPIRED_DURING_WRITE'))

    def test_a_rejected_permit_is_not_rewritten_for_a_late_clock(self):
        self.request(self.root({'allowed': False, 'reason': 'X'}, clock=NOW + timedelta(days=1)))
        self.assertEqual(len(self.written), 1)

    def test_failures_before_the_write_publish_nothing(self):
        for fail_at in (1, 2):
            with self.subTest(fail_at=fail_at):
                self.written.clear()
                with self.assertRaisesRegex(ContractError, '^stale_sample$') as raised:
                    self.request(self.root(fail_at=fail_at))
                self.assertNotIsInstance(raised.exception, FinalSampleExpired)
                self.assertEqual(self.written, [])
        with self.assertRaisesRegex(ContractError, '^gate_refused$'):
            self.request(self.root(ContractError('gate_refused')))
        self.assertEqual(self.written, [])
        self.assertEqual([event[0] for event in self.log][-1], 'authorize')


class Projection(unittest.TestCase):
    def test_only_the_listed_fields_and_the_scope_are_projected(self):
        r = A.NativeAccountRoot.__new__(A.NativeAccountRoot)
        r.gate = SimpleNamespace(scope='SCOPE')
        r.incident = SimpleNamespace(doc={'baseline_sha256': 'c' * 64}, hids={'run-9', 'run-1'})
        r.record = {'run_id': 'run-1'}
        frame = {'at': 'AT', 'deadline': 'D', 'other': 1}
        original = copy.deepcopy(frame)
        source = digest({'history': 'c' * 64, 'frame': original})
        got = r._incident_projection(account(), frame)
        self.assertEqual(frame, original)
        expected = {key: 'v-' + key for key in PROJECTED}
        expected.update(scope='SCOPE', observed_at='AT', source_sha256=source,
                        scope_run_ids=['run-1', 'run-9'], risk_day_utc='2026-12-01')
        self.assertEqual(got, expected)

    def test_a_missing_listed_field_is_an_error(self):
        r = A.NativeAccountRoot.__new__(A.NativeAccountRoot)
        r.gate = SimpleNamespace(scope='SCOPE')
        r.incident = SimpleNamespace(doc={'baseline_sha256': 'c' * 64}, hids=set())
        r.record = {'run_id': 'run-1'}
        for key in PROJECTED + ('risk_day',):
            with self.subTest(key=key):
                value = account()
                del value[key]
                with self.assertRaises(KeyError):
                    r._incident_projection(value, {'at': 'AT'})


if __name__ == '__main__':
    unittest.main()
