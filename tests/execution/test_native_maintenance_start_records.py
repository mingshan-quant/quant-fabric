"""Native supervisor maintenance start records without root: the start identity, the reservation it must match, the
owner switch that authorizes managing existing positions, and the one-time retirement observation."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from executor import freqtrade_native_supervisor as N
from producer.contract_v1 import ContractError

NOW = datetime(2026, 12, 16, 3, 0, 0, tzinfo=timezone.utc)
PACKAGE = 'b' * 64
PIN = 'd' * 64
RECORD = dict(run_id='live-' + 'a' * 32, package_sha256=PACKAGE, account_gate_scope={'source_commit': 'c' * 40})
PLAN = {'plan_sha256': 'e' * 64}


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


def stamp(value):
    return value.isoformat().replace('+00:00', 'Z')


class Records(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.generation = self.root / PACKAGE / 'control' / ('live-maintenance-' + PIN)
        self.generation.mkdir(parents=True)
        self.s = SimpleNamespace(maintenance=PIN, maintenance_schema=N.LIVE_RETIREMENT_RUNTIME_SCHEMA,
                                 consumer=SimpleNamespace(directory=self.root))
        for name in ('_maintenance_start_identity', '_maintenance_reservation'):
            setattr(self.s, name, getattr(N.NativeSupervisor, name).__get__(self.s))
        self.reads = []
        for target, value in ((N, '_read'), (N, 'datetime')):
            p = patch.object(N, value, self.fake_read if value == '_read' else FixedClock)
            p.start()
            self.addCleanup(p.stop)

    def fake_read(self, path, maximum=50000, **kwargs):
        self.reads.append((Path(path), maximum))
        return Path(path).read_bytes()

    def identity(self):
        return {'schema': N.LIVE_RETIREMENT_RUNTIME_SCHEMA, 'run_id': RECORD['run_id'], 'package_sha256': PACKAGE,
                'plan_sha256': PLAN['plan_sha256'], 'generation_sha256': PIN}

    def reserve(self, value=None, reserved_at=None):
        value = dict(self.identity() if value is None else value)
        value['reserved_at'] = stamp(NOW - timedelta(minutes=1)) if reserved_at is None else reserved_at
        (self.generation / 'start.json').write_bytes(N._json(value))
        return value['reserved_at']


class StartIdentity(Records):
    def test_the_identity_names_schema_run_package_plan_and_generation(self):
        self.assertEqual(self.s._maintenance_start_identity(RECORD, PLAN), self.identity())
        self.s.maintenance_schema = N.LIVE_MAINTENANCE_SCHEMA
        self.assertEqual(self.s._maintenance_start_identity(RECORD, PLAN)['schema'], N.LIVE_MAINTENANCE_SCHEMA)


class Reservation(Records):
    def test_a_matching_past_reservation_returns_its_time(self):
        started = self.reserve()
        self.assertEqual(self.s._maintenance_reservation(RECORD, PLAN), started)
        self.assertEqual(self.reads, [(self.generation / 'start.json', 50000)])
        started = self.reserve(reserved_at=stamp(NOW))
        self.assertEqual(self.s._maintenance_reservation(RECORD, PLAN), started)

    def test_every_identity_field_and_the_time_are_checked(self):
        for change in (dict(schema=N.LIVE_MAINTENANCE_SCHEMA), dict(run_id='live-' + '9' * 32), dict(package_sha256='9' * 64),
                       dict(plan_sha256='9' * 64), dict(generation_sha256='9' * 64), dict(extra=1)):
            with self.subTest(change=change):
                self.reserve(dict(self.identity(), **change))
                with self.assertRaises(ContractError) as caught:
                    self.s._maintenance_reservation(RECORD, PLAN)
                self.assertEqual(str(caught.exception), 'native_live_maintenance_reservation_identity')
        self.reserve(reserved_at=stamp(NOW + timedelta(microseconds=1)))
        with self.assertRaises(ContractError) as caught:
            self.s._maintenance_reservation(RECORD, PLAN)
        self.assertEqual(str(caught.exception), 'native_live_maintenance_reservation_identity')
        self.reserve(reserved_at='2026-12-16 02:00:00')
        with self.assertRaises(ContractError):
            self.s._maintenance_reservation(RECORD, PLAN)
        (self.generation / 'start.json').write_bytes(N._json(self.identity()))
        with self.assertRaises(KeyError):
            self.s._maintenance_reservation(RECORD, PLAN)


class Owner(Records):
    def switch(self, **change):
        return dict({'schema_version': 1, 'manage_existing': True, 'phase': 'ON', 'enabled': True,
                     'source_commit': 'c' * 40, 'run_id': RECORD['run_id'], 'package_sha256': PACKAGE}, **change)

    def refused(self, switch):
        with self.assertRaises(ContractError) as caught:
            N.NativeSupervisor._maintenance_owner(self.s, RECORD, switch)
        self.assertEqual(str(caught.exception), 'native_live_maintenance_owner_switch')

    def test_on_and_off_managing_are_the_two_owner_states(self):
        self.assertIsNone(N.NativeSupervisor._maintenance_owner(self.s, RECORD, self.switch()))
        self.assertIsNone(N.NativeSupervisor._maintenance_owner(self.s, RECORD, self.switch(phase='OFF_MANAGING', enabled=False)))
        self.assertIsNone(N.NativeSupervisor._maintenance_owner(self.s, RECORD, self.switch(extra='kept')))

    def test_any_other_switch_is_refused(self):
        for change in (dict(phase='ON', enabled=False), dict(phase='OFF_MANAGING', enabled=True), dict(phase='OFF', enabled=False),
                       dict(enabled=1), dict(phase='OFF_MANAGING', enabled=0), dict(manage_existing=1),
                       dict(manage_existing=False), dict(schema_version=2), dict(source_commit='9' * 40),
                       dict(run_id='live-' + '9' * 32), dict(package_sha256='9' * 64)):
            with self.subTest(change=change):
                self.refused(self.switch(**change))
        for key in ('schema_version', 'manage_existing', 'phase', 'enabled', 'source_commit', 'run_id', 'package_sha256'):
            with self.subTest(missing=key):
                self.refused({k: v for k, v in self.switch().items() if k != key})


class RetirementObservation(Records):
    def setUp(self):
        super().setUp()
        p = patch('executor.native_recovery_v1.save')
        self.save = p.start()
        self.addCleanup(p.stop)

    def test_the_first_verified_load_is_saved_once(self):
        started = self.reserve()
        N.NativeSupervisor._retain_retirement_observation(self.s, RECORD, PLAN, {'process_start_ticks': 4242, 'other': 1})
        self.save.assert_called_once_with(self.generation / 'verified_loaded.json',
                                          {'identity': self.identity(), 'reserved_at': started, 'process_start_ticks': 4242})

    def test_an_existing_observation_is_kept_as_it_is(self):
        self.reserve()
        target = self.generation / 'verified_loaded.json'
        target.symlink_to(self.root / 'missing')
        N.NativeSupervisor._retain_retirement_observation(self.s, RECORD, PLAN, {'process_start_ticks': 4242})
        target.unlink()
        target.write_text('{}')
        N.NativeSupervisor._retain_retirement_observation(self.s, RECORD, PLAN, {'process_start_ticks': 4242})
        self.save.assert_not_called()
        self.assertEqual(self.reads, [])

    def test_a_wrong_reservation_saves_nothing(self):
        self.reserve(dict(self.identity(), plan_sha256='9' * 64))
        with self.assertRaises(ContractError):
            N.NativeSupervisor._retain_retirement_observation(self.s, RECORD, PLAN, {'process_start_ticks': 4242})
        self.save.assert_not_called()


if __name__ == '__main__':
    unittest.main()
