"""Native supervisor _preflight: the live maintenance proof, the current runtime configuration, and the independent
host preflight with its hash, identity, freshness and exact proof sets."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from executor import freqtrade_native_supervisor as N
from producer.contract_v1 import ContractError

NOW = datetime(2026, 12, 16, 3, 0, 0, tzinfo=timezone.utc)
RUN = 'live-' + 'a' * 32
PACKAGE = 'b' * 64
PLAN = dict(plan_sha256='c' * 64, network_mode='QF_NATIVE_PUBLIC')
UID = 65532


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


def stamp(value):
    return value.isoformat().replace('+00:00', 'Z')


class Preflight(unittest.TestCase):
    def setUp(self):
        self.s = SimpleNamespace(maintenance=None, maintenance_schema='native_live_maintenance_ft11_v1',
                                 limits=SimpleNamespace(uid=UID, local_preflight_sha256='0' * 64))
        self.record = dict(run_id=RUN, package_sha256=PACKAGE, mode='DRYRUN', account_execution_role='ORIGINAL_STRATEGY',
                           account_gate_scope=dict(live_enabled=False))
        p = patch.object(N, 'datetime', FixedClock)
        p.start()
        self.addCleanup(p.stop)

    def run_preflight(self, proof, record=None, plan=PLAN, pin=True):
        if pin:
            self.s.limits.local_preflight_sha256 = N.sha256(N._json(proof))
        return N.NativeSupervisor._preflight(self.s, record or self.record, plan, proof)

    def refused(self, reason, proof, record=None, plan=PLAN, pin=True):
        with self.assertRaises(ContractError) as caught:
            self.run_preflight(proof, record, plan, pin)
        self.assertEqual(str(caught.exception), reason)


class Maintenance(Preflight):
    def setUp(self):
        super().setUp()
        self.s.maintenance = 'd' * 64
        self.proof = dict(schema='native_live_maintenance_ft11_v1', live=True, run_id=RUN, package_sha256=PACKAGE,
                          plan_sha256=PLAN['plan_sha256'], uid=UID, generation_sha256='d' * 64,
                          previous_config_sha256='e' * 64, previous_start_attempt_sha256='f' * 64)

    def test_the_exact_bound_maintenance_proof_passes(self):
        self.assertIsNone(self.run_preflight(self.proof))

    def test_every_field_must_match_this_generation(self):
        for change in (dict(schema='native_current_LIVE_runtime_v1'), dict(live=False), dict(run_id='live-' + '9' * 32),
                       dict(package_sha256='9' * 64), dict(plan_sha256='9' * 64), dict(uid=UID + 1),
                       dict(generation_sha256='9' * 64), dict(extra=1)):
            with self.subTest(change=change):
                self.refused('native_live_maintenance_preflight', dict(self.proof, **change))
        for key in ('live', 'uid', 'schema'):
            with self.subTest(missing=key):
                self.refused('native_live_maintenance_preflight', {k: v for k, v in self.proof.items() if k != key})

    def test_the_previous_identities_must_be_full_hashes(self):
        for key in ('previous_config_sha256', 'previous_start_attempt_sha256'):
            for value in ('E' * 64, 'e' * 63, 'e' * 65, None, 64):
                with self.subTest(key=key, value=value):
                    self.refused('native_live_maintenance_preflight', dict(self.proof, **{key: value}))
            with self.subTest(missing=key):
                self.refused('native_live_maintenance_preflight', {k: v for k, v in self.proof.items() if k != key})

    def test_the_proof_must_be_the_pinned_one(self):
        self.refused('native_live_maintenance_preflight', self.proof, pin=False)


class CurrentRuntime(Preflight):
    def setUp(self):
        super().setUp()
        self.configuration = dict(schema='native_current_TEST_runtime_v1', run_id=RUN, value='fixture')
        p = patch('executor.native_test_rotation.runtime_configuration', side_effect=lambda *a: dict(self.configuration))
        self.built = p.start()
        self.addCleanup(p.stop)

    def test_the_built_configuration_passes_for_dry_and_live_originals(self):
        self.assertIsNone(self.run_preflight(dict(self.configuration)))
        self.built.assert_called_once_with(self.record, PLAN, self.s.limits)
        self.configuration['schema'] = 'native_current_LIVE_runtime_v1'
        live = dict(self.record, mode='LIVE', account_gate_scope=dict(live_enabled=True))
        self.assertIsNone(self.run_preflight(dict(self.configuration), live))

    def test_the_mode_live_flag_and_role_must_agree(self):
        reason = 'native_current_TEST_configuration_binding'
        for change in (dict(mode='TEST'), dict(mode='PAPER'), dict(account_gate_scope=dict(live_enabled=True)),
                       dict(account_gate_scope=dict(live_enabled=0)), dict(account_gate_scope={}),
                       dict(account_execution_role='SHADOW'), dict(mode='LIVE'),
                       dict(mode='LIVE', account_gate_scope=dict(live_enabled=1))):
            with self.subTest(change=change):
                self.refused(reason, dict(self.configuration), dict(self.record, **change))
        for key in ('mode', 'account_gate_scope', 'account_execution_role'):
            with self.subTest(missing=key):
                self.refused(reason, dict(self.configuration), {k: v for k, v in self.record.items() if k != key})

    def test_the_proof_must_equal_the_rebuilt_configuration_and_its_pin(self):
        reason = 'native_current_TEST_configuration_binding'
        self.refused(reason, dict(self.configuration, value='changed'))
        self.refused(reason, dict(self.configuration), pin=False)


class Independent(Preflight):
    def setUp(self):
        super().setUp()
        self.proof = dict(schema='native_freqtrade_preflight_v1', run_id=RUN, plan_sha256=PLAN['plan_sha256'], uid=UID,
                          network_mode=PLAN['network_mode'], observed_at=stamp(NOW - timedelta(minutes=5)),
                          valid_until=stamp(NOW + timedelta(minutes=20)),
                          proofs={name: '1' * 64 for name in N.PROOFS},
                          network_negatives={name: 'DENIED' for name in N.NEGATIVES},
                          binance_public_https='TLS_VERIFIED_PUBLIC_DATA')

    def test_a_fresh_complete_proof_passes(self):
        self.assertIsNone(self.run_preflight(self.proof))

    def test_the_hash_is_checked_first(self):
        self.refused('native_preflight_hash_mismatch', self.proof, pin=False)
        self.refused('native_preflight_hash_mismatch', dict(self.proof, schema='other'), pin=False)

    def test_identity_fields_must_match_the_run_and_plan(self):
        reason = 'native_independent_effective_preflight_required'
        for change in (dict(schema='native_freqtrade_preflight_v2'), dict(run_id='live-' + '9' * 32),
                       dict(plan_sha256='9' * 64), dict(uid=UID + 1), dict(network_mode='HOST'),
                       dict(binance_public_https='TLS_UNVERIFIED')):
            with self.subTest(change=change):
                self.refused(reason, dict(self.proof, **change))
        for key in ('schema', 'run_id', 'plan_sha256', 'uid', 'network_mode', 'binance_public_https'):
            with self.subTest(missing=key):
                self.refused(reason, {k: v for k, v in self.proof.items() if k != key})

    def test_the_observation_window_is_thirty_minutes(self):
        reason = 'native_independent_effective_preflight_required'
        for observed, until in ((NOW, NOW + timedelta(minutes=30)), (NOW - timedelta(seconds=1799), NOW + timedelta(seconds=1)),
                                (NOW - timedelta(minutes=10), NOW + timedelta(microseconds=1))):
            with self.subTest(ok=(observed, until)):
                self.assertIsNone(self.run_preflight(dict(self.proof, observed_at=stamp(observed), valid_until=stamp(until))))
        for observed, until in ((NOW + timedelta(seconds=1), NOW + timedelta(minutes=10)),
                                (NOW - timedelta(seconds=1801), NOW + timedelta(seconds=1)),
                                (NOW - timedelta(minutes=10), NOW),
                                (NOW - timedelta(minutes=10), NOW - timedelta(seconds=1)),
                                (NOW, NOW + timedelta(minutes=30, microseconds=1)),
                                (NOW - timedelta(minutes=5), NOW + timedelta(minutes=25, microseconds=1))):
            with self.subTest(refused=(observed, until)):
                self.refused(reason, dict(self.proof, observed_at=stamp(observed), valid_until=stamp(until)))

    def test_the_proof_sets_are_exact(self):
        reason = 'native_independent_effective_preflight_required'
        proofs, negatives = self.proof['proofs'], self.proof['network_negatives']
        name = sorted(N.PROOFS)[0]
        for changed in ({k: v for k, v in proofs.items() if k != name}, dict(proofs, extra='1' * 64),
                        dict(proofs, **{name: 'F' * 64}), dict(proofs, **{name: '1' * 63}), dict(proofs, **{name: None}), {}):
            with self.subTest(proofs=changed):
                self.refused(reason, dict(self.proof, proofs=changed))
        name = sorted(N.NEGATIVES)[0]
        for changed in ({k: v for k, v in negatives.items() if k != name}, dict(negatives, extra='DENIED'),
                        dict(negatives, **{name: 'TIMEOUT'}), dict(negatives, **{name: 'ALLOWED'}), {}):
            with self.subTest(negatives=changed):
                self.refused(reason, dict(self.proof, network_negatives=changed))


if __name__ == '__main__':
    unittest.main()
