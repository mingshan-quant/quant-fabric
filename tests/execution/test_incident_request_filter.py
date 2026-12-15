"""Ordinary account incident request filter: the one frozen request offer a fixed incident target may consume, and the
unchanged flow of a non-target account.  The protected control reader is a stand-in and the account object is built
without its constructor; no account, venue, order, credential or real control file is touched."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import copy
import unittest

from executor import account_native_ordinary as O

NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
PACKAGE = 'a' * 64
RUN = 'dry-run-1'
PAIR = 'BTC/USDT:USDT'
CONTROL = Path('/srv/qf-guard/control.json')
TTL = 300
SOURCE = 'c' * 40
SCOPE = {'package_sha256': PACKAGE, 'run_id': RUN, 'scope': 'test'}


def z(t):
    return t.isoformat().replace('+00:00', 'Z')


SIGNAL = z(NOW - timedelta(seconds=60))


class Gate(dict):
    pass


class Filter(unittest.TestCase):
    def setUp(self):
        self.now = NOW
        self.calls = []
        self.reads = []
        self.ordinary = object.__new__(O.OrdinaryAccount)
        self.ordinary.binding = {'run_id': RUN}
        self.ordinary.clock = lambda: self.now
        self.ordinary._fixed_incident_target = True
        self.ordinary.guard = SimpleNamespace(control=CONTROL, binding={
            'package_sha256': PACKAGE, 'run_id': RUN, 'expires_at': z(NOW + timedelta(hours=1))})
        self.ordinary.account = SimpleNamespace(owner=4321, scope=copy.deepcopy(SCOPE), expected=self.expected,
                                                cfg={'signal_ttl_seconds': TTL, 'source_commit': SOURCE})
        intent = self.intent_for(RUN)
        self.control = {
            'package_sha256': PACKAGE, 'run_id': RUN, 'observed_at': z(NOW - timedelta(seconds=5)),
            'valid_until': z(NOW + timedelta(seconds=60)), 'reconciliation': 'PASS', 'new_entries_allowed': True,
            'equity': '1000', 'day_start_equity': '1000', 'peak_equity': '1100',
            'account_gate': {
                'risk_kind': 'KEYLESS_TEST_SINGLE_INCIDENT_R3', 'incident_new_entries_allowed': True,
                'incident_request_offer': {
                    'schema_version': 1, 'kind': 'ONE_FROZEN_REQUEST_NOT_ORDER_PERMISSION', 'scope': copy.deepcopy(SCOPE),
                    'intent': intent, 'intent_sha256': O.h(intent),
                    'expires_at': z(NOW - timedelta(seconds=60) + timedelta(seconds=TTL)),
                    'effective_source_commit': SOURCE}}}
        patcher = mock.patch.object(O, 'read_fixed', self.read)
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def client_for(run):
        return 'qf-' + hashlib.sha256(f'{run}|{PAIR}|{SIGNAL}|long'.encode()).hexdigest()[:28]

    def intent_for(self, run):
        return {'client_id': self.client_for(run), 'signal_at': SIGNAL, 'pair': PAIR, 'side': 'long'}

    def expected(self, client, signal_at, pair):
        self.calls.append((client, signal_at, pair))
        return {'client_id': client, 'signal_at': signal_at, 'pair': pair, 'side': 'long'}

    def read(self, path, owner, limit):
        self.reads.append((path, owner, limit))
        return copy.deepcopy(self.control)

    def gate(self):
        return self.control['account_gate']

    def offer(self):
        return self.gate()['incident_request_offer']

    def call(self, pair=PAIR, signal_at=SIGNAL):
        return self.ordinary._incident_request_filter(pair, signal_at)

    def blocked(self, code, **kw):
        with self.assertRaises(O.Blocked) as caught:
            self.call(**kw)
        self.assertEqual(str(caught.exception), code)

    def test_complete_offer_passes_reads_protected_control_once_and_asks_intent_from_this_signal(self):
        self.assertIsNone(self.call())
        self.assertEqual(self.reads, [(CONTROL, 4321, 50000)])
        self.assertEqual(self.calls, [(self.client_for(RUN), SIGNAL, PAIR)])

    def test_request_key_uses_account_binding_run_not_guard_binding(self):
        self.ordinary.binding = {'run_id': 'dry-other'}
        intent = self.intent_for('dry-other')
        self.offer().update(intent=intent, intent_sha256=O.h(intent))
        self.assertIsNone(self.call())
        self.assertEqual(self.calls, [(self.client_for('dry-other'), SIGNAL, PAIR)])

    def test_projection_must_be_a_complete_incident_dict(self):
        self.gate_copy = copy.deepcopy(self.gate())
        for value in (None, [], 'x', SimpleNamespace()):
            with self.subTest(value=value):
                self.control['account_gate'] = value
                self.blocked('ordinary_incident_complete_account_projection')
        self.control['account_gate'] = {}
        self.blocked('ordinary_incident_projection_version')
        self.control['account_gate'] = Gate(self.gate_copy)
        self.blocked('ordinary_incident_complete_account_projection')

    def test_projection_version_must_be_exact(self):
        for kind in ('KEYLESS_TEST_SINGLE_INCIDENT_R2', 'keyless_test_single_incident_r3', None):
            with self.subTest(kind=kind):
                self.gate()['risk_kind'] = kind
                self.blocked('ordinary_incident_projection_version')

    def test_control_must_be_bound_to_this_package_and_run(self):
        for key, value in (('package_sha256', 'b' * 64), ('run_id', 'dry-run-2')):
            with self.subTest(key=key):
                saved = self.control[key]
                self.control[key] = value
                self.blocked('ordinary_incident_current_entry_control_closed')
                self.control[key] = saved
        self.assertIsNone(self.call())

    def test_control_times_must_be_utc_z_stamps(self):
        for key in ('observed_at', 'valid_until'):
            with self.subTest(key=key):
                saved = self.control[key]
                self.control[key] = saved[:-1] + '+00:00'
                self.blocked('ordinary_incident_current_entry_control_closed')
                self.control[key] = saved

    def test_observation_age_is_from_zero_to_twenty_seconds(self):
        for age, ok in ((-0.001, False), (0, True), (20, True), (20.001, False)):
            with self.subTest(age=age):
                self.control['observed_at'] = z(NOW - timedelta(seconds=age))
                if ok:
                    self.assertIsNone(self.call())
                else:
                    self.blocked('ordinary_incident_current_entry_control_closed')

    def test_control_and_binding_must_still_be_valid(self):
        for until, ok in ((NOW, False), (NOW + timedelta(microseconds=1), True)):
            with self.subTest(until=until):
                self.control['valid_until'] = z(until)
                if ok:
                    self.assertIsNone(self.call())
                else:
                    self.blocked('ordinary_incident_current_entry_control_closed')
        for expires, ok in ((NOW, False), (NOW + timedelta(microseconds=1), True)):
            with self.subTest(expires=expires):
                self.ordinary.guard.binding['expires_at'] = z(expires)
                if ok:
                    self.assertIsNone(self.call())
                else:
                    self.blocked('ordinary_incident_current_entry_control_closed')

    def test_reconciliation_and_both_entry_flags_must_be_exactly_open(self):
        cases = (('reconciliation', 'FAIL'), ('reconciliation', 'pass'),
                 ('new_entries_allowed', 1), ('new_entries_allowed', False), ('new_entries_allowed', 'true'))
        for key, value in cases:
            with self.subTest(key=key, value=value):
                saved = self.control[key]
                self.control[key] = value
                self.blocked('ordinary_incident_current_entry_control_closed')
                self.control[key] = saved
        for value in (1, False, 'true', None):
            with self.subTest(incident=value):
                self.gate()['incident_new_entries_allowed'] = value
                self.blocked('ordinary_incident_current_entry_control_closed')

    def test_risk_basis_must_be_finite_and_positive(self):
        for key in ('equity', 'day_start_equity', 'peak_equity'):
            for value in ('NaN', 'Infinity', '0', '-1'):
                with self.subTest(key=key, value=value):
                    saved = self.control[key]
                    self.control[key] = value
                    self.blocked('ordinary_incident_current_risk_basis_or_loss_limit')
                    self.control[key] = saved

    def test_daily_and_peak_loss_limits_are_strict(self):
        self.control.update(day_start_equity='1000', peak_equity='1000')
        for equity, ok in (('950', False), ('950.0001', True)):
            with self.subTest(equity=equity):
                self.control['equity'] = equity
                if ok:
                    self.assertIsNone(self.call())
                else:
                    self.blocked('ordinary_incident_current_risk_basis_or_loss_limit')
        self.control.update(day_start_equity='800', peak_equity='1000')
        for equity, ok in (('800', False), ('800.0001', True)):
            with self.subTest(peak_equity=equity):
                self.control['equity'] = equity
                if ok:
                    self.assertIsNone(self.call())
                else:
                    self.blocked('ordinary_incident_current_risk_basis_or_loss_limit')

    def test_risk_basis_is_checked_before_the_offer(self):
        self.control['equity'] = '1'
        self.gate()['incident_request_offer'] = None
        self.blocked('ordinary_incident_current_risk_basis_or_loss_limit')
        self.assertEqual(self.calls, [])

    def test_offer_must_be_a_dict_with_exactly_its_fields(self):
        for value in (None, [], 'offer'):
            with self.subTest(value=value):
                self.gate()['incident_request_offer'] = value
                self.blocked('ordinary_incident_offer_schema')
        self.setUp()
        self.offer()['extra'] = 1
        self.blocked('ordinary_incident_offer_schema')
        self.setUp()
        del self.offer()['effective_source_commit']
        self.blocked('ordinary_incident_offer_schema')

    def test_offer_schema_version_kind_and_scope_are_exact(self):
        cases = (('schema_version', True), ('schema_version', 1.0), ('schema_version', 2), ('schema_version', '1'),
                 ('kind', 'ORDER_PERMISSION'), ('scope', dict(SCOPE, scope='other')))
        for key, value in cases:
            with self.subTest(key=key, value=value):
                saved = self.offer()[key]
                self.offer()[key] = value
                self.blocked('ordinary_incident_offer_schema')
                self.offer()[key] = saved
        self.assertEqual(self.calls, [])

    def test_offer_must_name_this_exact_frozen_signal(self):
        intent = self.offer()['intent']
        other = dict(intent, side='short')
        cases = (('intent', other), ('intent_sha256', O.h(other)), ('intent_sha256', O.h(intent).upper()),
                 ('effective_source_commit', 'd' * 40),
                 ('expires_at', z(NOW - timedelta(seconds=60) + timedelta(seconds=TTL + 1))))
        for key, value in cases:
            with self.subTest(key=key):
                saved = self.offer()[key]
                self.offer()[key] = value
                self.blocked('ordinary_incident_only_frozen_signal')
                self.offer()[key] = saved
        self.assertIsNone(self.call())

    def test_offer_for_another_pair_is_refused(self):
        self.blocked('ordinary_incident_only_frozen_signal', pair='ETH/USDT:USDT')

    def test_signal_window_starts_at_the_signal_and_ends_before_its_deadline(self):
        for now, ok in ((NOW - timedelta(seconds=60, microseconds=1), False), (NOW - timedelta(seconds=60), True),
                        (NOW - timedelta(seconds=60) + timedelta(seconds=TTL, microseconds=-1), True),
                        (NOW - timedelta(seconds=60) + timedelta(seconds=TTL), False)):
            with self.subTest(now=now):
                self.now = now
                self.control['observed_at'] = z(now)
                self.control['valid_until'] = z(now + timedelta(seconds=60))
                self.ordinary.guard.binding['expires_at'] = z(now + timedelta(hours=1))
                if ok:
                    self.assertIsNone(self.call())
                else:
                    self.blocked('ordinary_incident_only_frozen_signal')

    def test_offer_expiry_follows_configured_signal_ttl(self):
        self.ordinary.account.cfg['signal_ttl_seconds'] = 120
        self.blocked('ordinary_incident_only_frozen_signal')
        self.offer()['expires_at'] = z(NOW - timedelta(seconds=60) + timedelta(seconds=120))
        self.assertIsNone(self.call())


class NonTarget(unittest.TestCase):
    def setUp(self):
        self.ordinary = object.__new__(O.OrdinaryAccount)
        self.ordinary._fixed_incident_target = False
        self.ordinary.guard = SimpleNamespace(control=CONTROL)
        self.ordinary.account = SimpleNamespace(owner=99)
        self.reads = []
        self.control = {'account_gate': {'entry_source': {'kind': 'ORIGINAL'}, 'other': 1}}
        patcher = mock.patch.object(O, 'read_fixed', self.read)
        patcher.start()
        self.addCleanup(patcher.stop)

    def read(self, path, owner, limit):
        self.reads.append((path, owner, limit))
        return self.control

    def test_returns_entry_source_unchanged_from_protected_control(self):
        source = self.control['account_gate']['entry_source']
        self.assertIs(self.ordinary._incident_request_filter(PAIR, SIGNAL), source)
        self.assertEqual(self.reads, [(CONTROL, 99, 50000)])

    def test_missing_gate_or_entry_source_yields_none(self):
        self.control['account_gate'] = {}
        self.assertIsNone(self.ordinary._incident_request_filter(PAIR, SIGNAL))
        del self.control['account_gate']
        self.assertIsNone(self.ordinary._incident_request_filter(PAIR, SIGNAL))

    def test_any_incident_marker_or_non_dict_projection_is_refused(self):
        for marker in ('risk_kind', 'incident_request_offer', 'incident_new_entries_allowed'):
            with self.subTest(marker=marker):
                self.control['account_gate'] = {'entry_source': None, marker: None}
                with self.assertRaises(O.Blocked) as caught:
                    self.ordinary._incident_request_filter(PAIR, SIGNAL)
                self.assertEqual(str(caught.exception), 'ordinary_incident_fixed_source_target_required')
        for value in (None, [], 'x', Gate(entry_source=None)):
            with self.subTest(value=value):
                self.control['account_gate'] = value
                with self.assertRaises(O.Blocked) as caught:
                    self.ordinary._incident_request_filter(PAIR, SIGNAL)
                self.assertEqual(str(caught.exception), 'ordinary_incident_fixed_source_target_required')


if __name__ == '__main__':
    unittest.main()
