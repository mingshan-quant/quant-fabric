"""Native supervisor _start_live_maintenance and _resume_live_retirement with stand-in collaborators: each part of
the selection check, the retirement resume's previous-load record taken apart field by field, the boot identity, the
resume work record, and the exact order of quiet, slot, firewall and the one start. No engine, venue or order."""
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import sqlite3
import tempfile
from types import MethodType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from executor import freqtrade_native_supervisor as N
from executor import account_native_client as AC, account_native_root as AR, native_recovery_v1 as R
from producer.contract_v1 import ContractError

PACKAGE = 'f' * 64
PIN = 'b' * 64
BOOT = '0123abcd-4567-89ab-cdef-0123456789ab'
NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


def limits(**kw):
    return ('limits', tuple(sorted(kw.items())))


class Fixture(unittest.TestCase):
    schema = N.LIVE_MAINTENANCE_SCHEMA

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = self.root / PACKAGE
        self.generation = self.base / 'control' / ('live-maintenance-' + PIN)
        self.generation.mkdir(parents=True)
        self.attempt = self.generation / 'start.json'
        self.record = {'mode': 'LIVE', 'run_id': 'live-' + '4' * 32, 'package_sha256': PACKAGE,
                       'account_gate_scope': {'source_commit': 'a' * 40, 'live_switch_file': '/fixture/switch.json'}}
        self.plan = {'unit': 'qf-native-maintenance.service', 'plan_sha256': 'c' * 64, 'argv': ['FIXED_MAINTENANCE']}
        self.proof = {'schema': self.schema, 'live': True, 'generation_sha256': PIN}
        self.limits = limits(uid=65532, local_preflight_sha256='9' * 64)
        self.configured = {'selected_package_sha256': PACKAGE, 'preflight': self.proof,
                           'limits': {'uid': 65532, 'local_preflight_sha256': '9' * 64}}
        self.switch = {'schema_version': 1, 'enabled': True, 'manage_existing': True, 'phase': 'ON',
                       'source_commit': 'a' * 40, 'run_id': self.record['run_id'], 'package_sha256': PACKAGE}
        self.events = []
        self.rows = [None]
        db = self.root / 'consumer.sqlite3'
        self.s = SimpleNamespace(
            consumer=SimpleNamespace(directory=self.root, connect=lambda: sqlite3.connect(db)),
            limits=self.limits, maintenance=PIN, maintenance_schema=self.schema,
            plan=Mock(side_effect=lambda record: dict(self.plan)),
            _preflight=Mock(side_effect=lambda *a: self.events.append('preflight')),
            _inspect=Mock(side_effect=lambda unit: self.events.append(('inspect', unit)) or self.rows.pop(0)),
            _firewall=Mock(side_effect=lambda: self.events.append('firewall')),
            _command=Mock(side_effect=lambda argv: self.events.append(('command', tuple(argv))) or SimpleNamespace(returncode=0)),
            _live_firewall_for_quiet_start=Mock(side_effect=lambda base: self.events.append(('quiet_firewall', base))),
            _wait_for_verified_unit=Mock(side_effect=lambda plan: self.events.append('verified') or {'verified': True}))
        for name in ('_maintenance_start_identity', '_maintenance_reservation', '_maintenance_owner',
                     '_resume_live_retirement'):
            setattr(self.s, name, MethodType(getattr(N.NativeSupervisor, name), self.s))
        self.previous = Mock()
        self.retire = Mock(side_effect=lambda supervisor, record, work: self.events.append(('retire', work.name)))
        read_text = Path.read_text
        self.boot = BOOT

        def boot_or_file(path, *a, **kw):
            if str(path) == '/proc/sys/kernel/random/boot_id':
                return self.boot + '\n'
            return read_text(path, *a, **kw)
        for target, name, value in (
                (N, '_configuration', lambda: self.configured), (N, 'NativeLimits', limits),
                (N, '_maintenance_previous_runtime', self.previous), (N, 'datetime', FixedClock),
                (N, '_read', lambda path, **kwargs: Path(path).read_bytes()),
                (AC, 'read_fixed', lambda path, uid: self.events.append(('switch', path, uid)) or dict(self.switch)),
                (R, '_quiet', lambda supervisor, record: self.events.append('quiet')),
                (R, '_retire_dead_definition', self.retire),
                (AR, 'ordinary_slot', lambda consumer, record, c: self.events.append(('slot', c.in_transaction))),
                (Path, 'read_text', boot_or_file)):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def identity(self):
        return {'schema': self.schema, 'run_id': self.record['run_id'], 'package_sha256': PACKAGE,
                'plan_sha256': self.plan['plan_sha256'], 'generation_sha256': PIN}

    def reserve(self, at='2026-12-15T11:00:00Z'):
        self.attempt.write_text(json.dumps(dict(self.identity(), reserved_at=at)))

    def start(self):
        return N.NativeSupervisor._start_live_maintenance(self.s, self.record, self.plan, self.proof)

    def refused(self, reason, run=None):
        with self.assertRaises(ContractError) as caught:
            (run or self.start)()
        self.assertEqual(str(caught.exception), reason)

    def commands(self):
        return [e for e in self.events if e[0] == 'command']


class MaintenanceStart(Fixture):
    def test_a_first_start_reserves_after_quiet_slot_and_firewall_then_sends_once(self):
        self.assertEqual(self.start(), {'verified': True})
        self.assertEqual(self.events, [
            'preflight', ('switch', '/fixture/switch.json', 0), ('inspect', self.plan['unit']), 'quiet',
            ('slot', True), 'firewall', ('command', ('FIXED_MAINTENANCE',)), 'verified'])
        self.assertEqual(json.loads(self.attempt.read_text()),
                         dict(self.identity(), reserved_at='2026-12-15T12:00:00Z'))
        self.assertEqual(self.s._maintenance_reservation(self.record, self.plan), '2026-12-15T12:00:00Z')
        self.s._preflight.assert_called_once_with(self.record, self.plan, self.proof)
        self.previous.assert_called_once_with(self.s.consumer, self.configured, PIN)
        self.s._wait_for_verified_unit.assert_called_once_with(self.plan)
        self.s._live_firewall_for_quiet_start.assert_not_called()

    def test_the_single_writer_lock_spans_the_send(self):
        held = []

        def probe():
            with open(self.root / 'single_bot.lock', 'a') as other:
                try:
                    fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    held.append(True)
                else:
                    held.append(False)
                    fcntl.flock(other.fileno(), fcntl.LOCK_UN)
        self.s._command.side_effect = lambda argv: probe() or SimpleNamespace(returncode=0)
        self.start()
        probe()
        self.assertEqual(held, [True, False])

    def test_each_part_of_the_selection_must_be_unchanged(self):
        for field, value in (('selected_package_sha256', 'e' * 64), ('preflight', dict(self.proof, live=False)),
                             ('limits', {'uid': 65533, 'local_preflight_sha256': '9' * 64})):
            with self.subTest(field=field):
                self.configured = dict(self.configured, **{field: value})
                self.events.clear()
                self.refused('native_live_maintenance_selection_changed')
                self.assertEqual(self.events, [])
                self.configured[field] = {'selected_package_sha256': PACKAGE, 'preflight': self.proof,
                                          'limits': {'uid': 65532, 'local_preflight_sha256': '9' * 64}}[field]

    def test_a_replanned_unit_is_refused_before_the_preflight(self):
        self.s.plan.side_effect = lambda record: dict(self.plan, plan_sha256='0' * 64)
        self.refused('native_live_maintenance_plan_changed')
        self.s.plan.assert_called_once_with(self.record)
        self.s._preflight.assert_not_called()

    def test_the_switch_must_still_authorize_existing_management(self):
        self.switch['manage_existing'] = False
        self.refused('native_live_maintenance_owner_switch')
        self.s._inspect.assert_not_called()

    def test_an_earlier_reservation_without_a_unit_is_inspect_only(self):
        self.reserve()
        self.refused('native_live_maintenance_start_unknown')
        self.assertNotIn('quiet', self.events)
        self.assertEqual(self.commands(), [])

    def test_a_failed_send_is_inspect_only(self):
        self.s._command.side_effect = lambda argv: SimpleNamespace(returncode=1)
        self.refused('native_live_maintenance_start_unknown')
        self.assertTrue(self.attempt.exists())
        self.s._wait_for_verified_unit.assert_not_called()

    def test_an_active_unit_needs_its_own_reservation(self):
        self.rows = [{'ActiveState': 'active'}]
        self.reserve()
        self.assertEqual(self.start(), {'verified': True})
        self.assertEqual(self.commands(), [])
        self.assertNotIn('quiet', self.events)
        self.rows = [{'ActiveState': 'active'}]
        self.attempt.write_text(json.dumps(dict(self.identity(), plan_sha256='1' * 64, reserved_at='2026-12-15T11:00:00Z')))
        self.refused('native_live_maintenance_reservation_identity')

    def test_any_other_existing_unit_is_inspect_only(self):
        for state in ('failed', 'inactive', 'activating'):
            with self.subTest(state=state):
                self.rows = [{'ActiveState': state}]
                self.refused('native_live_maintenance_previous_unit_inspect')
        self.assertEqual(self.commands(), [])

    def test_only_a_retirement_with_a_previous_load_resumes(self):
        resume = Mock(return_value={'resumed': True})
        self.s._resume_live_retirement = resume
        (self.generation / 'verified_loaded.json').write_text('{}')
        self.rows = [{'ActiveState': 'failed'}]
        self.refused('native_live_maintenance_previous_unit_inspect')
        resume.assert_not_called()
        self.s.maintenance_schema = N.LIVE_RETIREMENT_RUNTIME_SCHEMA
        for row in (None, {'ActiveState': 'failed'}, {'ActiveState': 'inactive'}):
            with self.subTest(row=row):
                self.rows = [row]
                self.assertEqual(self.start(), {'resumed': True})
                resume.assert_called_with(self.record, self.plan, self.base, self.attempt)
        self.rows = [{'ActiveState': 'activating'}]
        self.refused('native_live_maintenance_previous_unit_inspect')
        (self.generation / 'verified_loaded.json').unlink()
        self.rows = [{'ActiveState': 'failed'}]
        self.refused('native_live_maintenance_previous_unit_inspect')
        self.assertEqual(resume.call_count, 3)


class RetirementResume(Fixture):
    schema = N.LIVE_RETIREMENT_RUNTIME_SCHEMA

    def setUp(self):
        super().setUp()
        self.reserve()
        self.verified = {'identity': self.identity(), 'reserved_at': '2026-12-15T11:00:00Z',
                         'process_start_ticks': 1234}
        self.write_verified(self.verified)

    def write_verified(self, value):
        (self.generation / 'verified_loaded.json').write_text(json.dumps(value))

    def resume(self):
        return self.s._resume_live_retirement(self.record, self.plan, self.base, self.attempt)

    def work(self):
        return self.generation / ('resume-' + BOOT)

    def test_the_resume_records_its_intent_retires_then_starts_once(self):
        self.assertEqual(self.resume(), {'verified': True})
        work = self.work()
        self.assertEqual(self.events, ['quiet', ('slot', True), ('retire', work.name), ('quiet_firewall', self.base),
                                       'quiet', ('command', ('FIXED_MAINTENANCE',)), 'verified'])
        self.assertEqual(work.stat().st_mode & 0o777, 0o700)
        self.assertEqual(json.loads((work / 'intent.json').read_text()), dict(self.identity(), boot_id=BOOT))
        self.assertEqual(json.loads((work / 'result.json').read_text()), {'runtime_verified': True})
        self.retire.assert_called_once_with(self.s, self.record, work)

    def test_each_field_of_the_previous_load_must_match(self):
        bad = [dict(self.verified, extra=1),
               {k: v for k, v in self.verified.items() if k != 'process_start_ticks'},
               dict(self.verified, identity=dict(self.identity(), plan_sha256='2' * 64)),
               dict(self.verified, reserved_at='2026-12-15T10:59:59Z')]
        bad += [dict(self.verified, process_start_ticks=v) for v in (0, -1, True, 1.5, '1234')]
        for value in bad:
            with self.subTest(value=value):
                self.write_verified(value)
                self.events.clear()
                self.refused('native_live_retirement_previous_load_required', self.resume)
                self.assertEqual(self.events, [])
        self.assertFalse(self.work().exists())
        self.write_verified(dict(self.verified, process_start_ticks=1))
        self.assertEqual(self.resume(), {'verified': True})

    def test_a_malformed_boot_identity_is_refused(self):
        for boot in ('', BOOT.upper(), BOOT[:-1], BOOT + '0', 'not-a-boot-id'):
            with self.subTest(boot=boot):
                self.boot = boot
                self.refused('native_live_retirement_boot_identity', self.resume)
        self.assertEqual(self.events, [])

    def test_a_resume_already_begun_in_this_boot_is_inspect_only(self):
        self.work().mkdir()
        self.refused('native_live_retirement_resume_inspect_only', self.resume)
        self.assertEqual(self.events, [])
        self.retire.assert_not_called()

    def test_a_failed_send_records_no_result(self):
        self.s._command.side_effect = lambda argv: SimpleNamespace(returncode=1)
        self.refused('native_live_retirement_resume_unknown', self.resume)
        self.assertTrue((self.work() / 'intent.json').exists())
        self.assertFalse((self.work() / 'result.json').exists())
        self.s._wait_for_verified_unit.assert_not_called()

    def test_a_refused_quiet_or_slot_check_creates_no_work_record(self):
        for target, name in ((R, '_quiet'), (AR, 'ordinary_slot')):
            with self.subTest(name=name), patch.object(target, name, side_effect=ContractError(name)):
                self.refused(name, self.resume)
                self.assertFalse(self.work().exists())
        self.retire.assert_not_called()


if __name__ == '__main__':
    unittest.main()
