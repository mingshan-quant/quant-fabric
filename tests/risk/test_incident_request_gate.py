"""R41 fixed TEST request gates; synthetic SQLite/SDK fixture, no production authorization."""
import copy
import hashlib
import json
import os
import unittest
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from executor import account_native_ordinary as ordinary
from executor import keyless_test_incident_v1 as incident
from executor.keyless_test_incident_root_source_v1 import EXECUTION_SOURCE
from executor.account_native_client import atomic, h
from executor.daily_probe_ctl import Blocked, stamp
from executor.freqtrade_bootstrap import EntryGuard
import test_r40_ordinary_account_bridge as ordinary_fixture

PUBLIC_PACKAGE = '7ef78b4d8f343bdf0ca0b4d2dfab7d28577f44cbc1c318bb1f3c63df62fd31fe'
PUBLIC_RUN = 'dry-2fb8de446a2c0d00ea8ef5245642c9cf'


class FixedRequestGate(unittest.TestCase):
    def setUp(self):
        self.t = ordinary_fixture.OrdinaryBridge()
        self.t.setUp()
        self.addCleanup(self.t.tearDown)
        self.original_control = json.loads((self.t.control / 'entry_gate.json').read_bytes())

    def target(self):
        self.assertEqual(ordinary.INCIDENT_TARGET_PACKAGE_SHA256, PUBLIC_PACKAGE)
        binding = copy.deepcopy(self.t.record)
        binding.update(package_sha256=PUBLIC_PACKAGE, run_id=PUBLIC_RUN)
        binding['account_gate_scope'].update(package_sha256=PUBLIC_PACKAGE, run_id=PUBLIC_RUN)
        binding['account_gate_config_sha256'] = h(binding['account_gate_scope'])
        guard = EntryGuard(binding, self.t.control / 'entry_gate.json', self.t.state)
        allow = guard.allow
        guard.allow = lambda **kw: allow(now=self.t.now)
        client = ordinary.OrdinaryAccount(binding, guard, self.t.lock,
            control_owner=os.getuid(), clock=lambda: self.t.now)
        signal = stamp(self.t.signal_at)
        key = hashlib.sha256(f'{PUBLIC_RUN}|{binding["pairs"][0]}|{signal}|long'.encode()).hexdigest()
        intent = client.account.expected('qf-' + key[:28], signal, binding['pairs'][0])
        control = copy.deepcopy(self.original_control)
        control.update(package_sha256=PUBLIC_PACKAGE, run_id=PUBLIC_RUN)
        control['account_gate'] = {
            'risk_kind': 'KEYLESS_TEST_SINGLE_INCIDENT_R3',
            'incident_new_entries_allowed': True,
            'incident_request_offer': {
                'schema_version': 1, 'kind': 'ONE_FROZEN_REQUEST_NOT_ORDER_PERMISSION',
                'scope': client.account.scope, 'intent': intent, 'intent_sha256': h(intent),
                'expires_at': stamp(self.t.signal_at + timedelta(seconds=client.account.cfg['signal_ttl_seconds'])),
                'effective_source_commit': client.account.cfg['source_commit'],
            },
        }
        atomic(self.t.control / 'entry_gate.json', control, mode=0o444)
        return client, control, signal

    def no_request(self):
        self.assertEqual(self.t.local(), [])
        self.assertFalse((self.t.state / 'account_request.json').exists())
        self.assertEqual(self.t.exchange.calls, [])

    def test_public_pin_matches_existing_consumer_run_formula_and_partial_bindings_reject(self):
        self.assertEqual(ordinary.INCIDENT_TARGET_PACKAGE_SHA256, PUBLIC_PACKAGE)
        self.assertEqual('dry-' + hashlib.sha256((PUBLIC_PACKAGE + ':freqtrade2026.9:v1').encode()).hexdigest()[:32], PUBLIC_RUN)
        good = {'package_sha256': PUBLIC_PACKAGE, 'run_id': PUBLIC_RUN}
        self.assertTrue(ordinary.fixed_incident_target(good))
        self.assertFalse(ordinary.fixed_incident_target({
            'package_sha256': '098a8cd45eab703dc76383428ecb19b70ff4e85be6f0698193ad6fbb5f86d0a1',
            'run_id': 'dry-ac32f847c3bac35c295d131eb651bb25'}))
        for changed in ({'package_sha256': 'f' * 64}, {'run_id': 'dry-' + 'f' * 32}):
            with self.subTest(changed=changed), self.assertRaisesRegex(Blocked, 'fixed_target_binding_mismatch'):
                ordinary.fixed_incident_target({**good, **changed})
        self.no_request()

    def test_fixed_target_complete_offer_creates_only_one_request_and_no_order(self):
        client, _, signal = self.target()
        self.assertTrue(client._fixed_incident_target)
        for _ in range(2):
            okay, why, _ = client.begin_entry(client.binding['pairs'][0], signal, 'long')
            self.assertFalse(okay)
            self.assertEqual(why, 'WAIT_ROOT_ACCOUNT_PERMIT')
        self.assertEqual(len(self.t.local()), 1)
        self.assertEqual(self.t.local()[0][1], 'REQUESTED')
        self.assertEqual(self.t.exchange.calls, [])

    def test_G1_missing_projection_markers_or_flag_never_downgrades_even_when_open(self):
        client, good, signal = self.target()
        allow = client.guard.allow
        for top_open in (False, True):
            for missing in ('account_gate', 'risk_kind', 'incident_request_offer', 'incident_new_entries_allowed', 'both_markers'):
                with self.subTest(top_open=top_open, missing=missing):
                    atomic(self.t.control / 'entry_gate.json', good, mode=0o444)
                    def interleave(**kw):
                        result = allow(**kw)
                        changed = copy.deepcopy(good)
                        changed['new_entries_allowed'] = top_open
                        if missing == 'account_gate':
                            del changed['account_gate']
                        else:
                            keys = ('risk_kind', 'incident_request_offer') if missing == 'both_markers' else (missing,)
                            for key in keys:
                                del changed['account_gate'][key]
                        atomic(self.t.control / 'entry_gate.json', changed, mode=0o444)
                        return result
                    with patch.object(client.guard, 'allow', side_effect=interleave):
                        okay, why, _ = client.begin_entry(client.binding['pairs'][0], signal, 'long')
                    self.assertFalse(okay)
                    self.assertIn('ordinary_incident_request_rejected:', why)
                    self.no_request()

    def test_fixed_mode_is_chosen_once_at_construction_not_reselected_by_G1_or_global(self):
        client, control, signal = self.target()
        del control['account_gate']
        atomic(self.t.control / 'entry_gate.json', control, mode=0o444)
        with patch.object(ordinary, 'INCIDENT_TARGET_PACKAGE_SHA256', None):
            okay, why, _ = client.begin_entry(client.binding['pairs'][0], signal, 'long')
        self.assertTrue(client._fixed_incident_target)
        self.assertFalse(okay)
        self.assertIn('incident_request_rejected', why)
        self.no_request()

    def test_non_target_cannot_opt_in_via_current_projection(self):
        self.assertFalse(self.t.ordinary._fixed_incident_target)
        changed = copy.deepcopy(self.original_control)
        changed['account_gate']['risk_kind'] = 'KEYLESS_TEST_SINGLE_INCIDENT_R3'
        atomic(self.t.control / 'entry_gate.json', changed, mode=0o444)
        okay, why, _ = self.t.ordinary.begin_entry(self.t.record['pairs'][0], stamp(self.t.signal_at), 'long')
        self.assertFalse(okay)
        self.assertIn('fixed_source_target_required', why)
        self.no_request()

    def test_true_v1_keeps_original_root_request_permit_and_single_create_path(self):
        self.assertFalse(self.t.ordinary._fixed_incident_target)
        self.assertNotIn('risk_kind', self.original_control['account_gate'])
        self.assertFalse(self.t.enter())
        self.assertEqual(self.t.local()[0][1], 'REQUESTED')
        self.assertEqual(self.t.exchange.calls, [])
        self.t.poll()
        self.assertTrue(self.t.enter())
        self.assertFalse(self.t.enter())
        self.assertEqual(len(self.t.exchange.calls), 1)


class ExpiredIncidentHealth(unittest.TestCase):
    def test_healthy_expired_intent_never_offers_entry(self):
        contract = object.__new__(incident.IncidentContract)
        contract.record = {
            'run_id': PUBLIC_RUN, 'package_sha256': PUBLIC_PACKAGE,
            'pairs': ['ETH/USDT:USDT'], 'strategy_class': 'SyntheticWarmBuilder',
            'expires_at': '2026-11-03T18:36:02Z',
            'account_gate_scope': {'source_commit': EXECUTION_SOURCE, 'signal_ttl_seconds': 60},
        }
        contract.target = incident.expected_intent(contract.record, '2026-10-26T20:06:00Z')
        contract.historical_pnl = Decimal('-.89406564')
        contract.basis = {'peak_equity': '500', 'day_start_equity': '500', 'risk_day': '2026-10-26',
                          'day_halt': False, 'drawdown_halt': False}
        contract.target_root_state = None
        contract.execution_source = EXECUTION_SOURCE
        contract.doc = {'effective_source_commit': 'e' * 40}
        contract.recovering = False
        adapter = SimpleNamespace(incident=contract)
        facts = {'local_phase': None, 'local_request_body': None, 'local_order_id': None,
                 'signal_consumed': False, 'native_dispatches': []}
        for at in ('2026-10-26T20:07:00Z', '2026-10-26T21:57:00Z',
                   '2026-10-26T22:15:16Z', '2026-10-26T23:59:59Z'):
            with self.subTest(at=at):
                contract.clock = lambda: incident.utc(at)
                contract.frame = {'at': at, 'target_view': {'equity': '500', 'peak_equity': '500'},
                                  'position_margin': '0', 'pair_notionals': {}}
                view = contract.risk_view(facts)
                self.assertFalse(view['incident_new_entries_allowed'])
                self.assertIsNone(view['incident_request_offer'])
                self.assertFalse(incident.native_incident_entry_allowed(adapter, view))


if __name__ == '__main__':
    unittest.main(verbosity=2)
