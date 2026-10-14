"""Completion/effect delta only, reusing R2 own-fixture construction, never its frozen files."""
from contextlib import contextmanager
from datetime import datetime, timedelta
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


fixture = load('r2_completion_fixture_reused', HERE.parent / 'repair-r2/test_status_repair_r2.py')
r2 = fixture.c
c = load('r3_completion_fixture_candidate', HERE / 'control_support_r3.py')
NOW = fixture.NOW


class Clock:
    current = NOW
    fromisoformat = staticmethod(datetime.fromisoformat)

    @classmethod
    def now(cls, tz=None):
        return cls.current if tz else cls.current.replace(tzinfo=None)

    @classmethod
    def advance(cls, seconds):
        cls.current += timedelta(seconds=seconds)


class CompletionTests(fixture.StatusTests):
    def setUp(self):
        for p in (patch.object(fixture, 'HERE', HERE), patch.object(fixture, 'c', c)):
            p.start()
            self.addCleanup(p.stop)
        super().setUp()
        Clock.current = NOW
        p = patch.object(c, 'datetime', Clock)
        p.start()
        self.addCleanup(p.stop)

    def prepare_drain(self, age=4.9, hold_age=20):
        Clock.current = NOW
        self.body.update(gateway_state='draining', active_work=None,
                         updated_at=(NOW - timedelta(seconds=age)).isoformat())
        self.write_status()
        owned = self.make_hold(hold_age)
        (self.root / 'tx/hold.result.json').write_bytes(json.dumps({'hold': owned}).encode())
        return owned

    def show_delay(self, seconds):
        def show():
            Clock.advance(seconds)
            return self.unit.copy()
        return show

    def run_stop(self):
        return c.phase('supervised-stop-old', self.layout, self.root / 'tx', main_drained=True)

    def run_release(self):
        return c.phase('release-hold', self.layout, self.root / 'tx', main_native=True)

    def assert_stop_not_published(self, owned, stop):
        self.assertFalse((self.layout.home / '.gateway-planned-stop.json').exists())
        self.assertEqual(c.identity(self.layout.hold, self.layout.uid), owned)
        self.assertFalse((self.root / 'tx/supervised-stop-old.result.json').exists())
        stop.assert_not_called()

    def test_Popper_exact_R2_cached4_9_returns8_4_but_R3_refuses(self):
        owned = self.prepare_drain(age=4.9, hold_age=20)
        with patch.object(r2, 'datetime', Clock), patch.object(r2, 'process_binding', return_value=self.process), \
             patch.object(r2, 'read_kernel_locks', return_value=self.kernel), \
             patch.object(r2, 'system_show', side_effect=self.show_delay(3.5)), \
             patch.object(r2, 'epoch', return_value='fixture:1'):
            previous = r2.fresh_drain_projection(self.layout, self.unit, owned)
        self.assertAlmostEqual(previous['age_seconds'], 4.9)
        self.assertAlmostEqual((Clock.current - datetime.fromisoformat(previous['updated_at'])).total_seconds(), 8.4)
        Clock.current = NOW
        with patch.object(c, 'system_show', side_effect=self.show_delay(3.5)):
            with self.assertRaisesRegex(ValueError, '^fresh_drain_counter_not_within_5s$'):
                c.fresh_drain_projection(self.layout, self.unit, owned)

    def test_Popper_expired3602_5_and_isolated_marker_expiry_refused(self):
        owned = self.prepare_drain(age=4.9, hold_age=3599)
        with patch.object(r2, 'datetime', Clock), patch.object(r2, 'process_binding', return_value=self.process), \
             patch.object(r2, 'read_kernel_locks', return_value=self.kernel), \
             patch.object(r2, 'system_show', side_effect=self.show_delay(3.5)), \
             patch.object(r2, 'epoch', return_value='fixture:1'):
            r2.fresh_drain_projection(self.layout, self.unit, owned)
        self.assertAlmostEqual((Clock.current - (NOW - timedelta(seconds=3599))).total_seconds(), 3602.5)
        Clock.current = NOW
        with patch.object(c, 'system_show', side_effect=self.show_delay(3.5)):
            with self.assertRaisesRegex(ValueError, '^fresh_drain_counter_not_within_5s$'):
                c.fresh_drain_projection(self.layout, self.unit, owned)
        # Isolate the3600s predicate: status finishes3.6s old, marker finishes3602.5s old.
        owned = self.prepare_drain(age=0.1, hold_age=3599)
        with patch.object(c, 'system_show', side_effect=self.show_delay(3.5)):
            with self.assertRaisesRegex(ValueError, '^owned_drain_marker_not_active$'):
                c.fresh_drain_projection(self.layout, self.unit, owned)

    def test_normal120_rechecks_after_show_and_returns_current_age(self):
        self.body['updated_at'] = (NOW - timedelta(seconds=119)).isoformat()
        self.write_status()
        with patch.object(c, 'system_show', side_effect=self.show_delay(3.5)):
            with self.assertRaisesRegex(ValueError, '^normal_runtime_heartbeat_stale_120s$'):
                self.observed()
        Clock.current = NOW
        self.body['updated_at'] = (NOW - timedelta(seconds=1)).isoformat()
        self.write_status()
        with patch.object(c, 'system_show', side_effect=self.show_delay(3.5)):
            value = self.observed()
        self.assertAlmostEqual(value['age_seconds'], 4.5)

    def test_drain_after_last_process_read_is_not_cached(self):
        owned = self.prepare_drain()
        calls = 0
        def process(*args):
            nonlocal calls
            calls += 1
            if calls == 2:
                Clock.advance(0.2)
            return self.process.copy()
        with patch.object(c, 'process_binding', side_effect=process):
            with self.assertRaisesRegex(ValueError, '^fresh_drain_counter_not_within_5s$'):
                c.fresh_drain_projection(self.layout, self.unit, owned)

    def test_completion_after_last_owned_identity_and_epoch_read(self):
        owned = self.prepare_drain()
        original = c.identity
        def identity(path, *args, **kwargs):
            value = original(path, *args, **kwargs)
            if path == self.layout.hold and not kwargs.get('content'):
                Clock.advance(0.2)
            return value
        with patch.object(c, 'identity', side_effect=identity):
            with self.assertRaisesRegex(ValueError, '^fresh_drain_counter_not_within_5s$'):
                c.fresh_drain_projection(self.layout, self.unit, owned)
        owned = self.prepare_drain(age=1)
        with patch.object(c, 'epoch', side_effect=['fixture:1', 'changed:2']):
            with self.assertRaisesRegex(ValueError, '^owned_drain_marker_identity_or_epoch_changed$'):
                c.fresh_drain_projection(self.layout, self.unit, owned)
        owned = self.prepare_drain()
        calls = 0
        def epoch():
            nonlocal calls
            calls += 1
            if calls == 2:
                Clock.advance(0.2)
            return 'fixture:1'
        with patch.object(c, 'epoch', side_effect=epoch):
            with self.assertRaisesRegex(ValueError, '^fresh_drain_counter_not_within_5s$'):
                c.fresh_drain_projection(self.layout, self.unit, owned)

    def test_exact5_and_exclusive3600_not_widened(self):
        for status_age, hold_age, error in (
            (5, 3599.999, None),
            (5.000001, 20, 'fresh_drain_counter_not_within_5s'),
            (1, 3600, 'owned_drain_marker_not_active'),
            (1, -0.001, 'owned_drain_marker_not_active'),
            (-2, 20, None),
            (-2.000001, 20, 'fresh_drain_counter_not_within_5s'),
        ):
            with self.subTest(status_age=status_age, hold_age=hold_age):
                value = {'updated_at': (NOW - timedelta(seconds=status_age)).isoformat(),
                         'owned_marker_requested_at': (NOW - timedelta(seconds=hold_age)).isoformat()}
                if error:
                    with self.assertRaisesRegex(ValueError, '^' + error + '$'):
                        c.drain_clock_check(value)
                else:
                    c.drain_clock_check(value)
                    self.assertAlmostEqual(value['age_seconds'], status_age)
                    self.assertAlmostEqual(value['owned_marker_age_seconds'], hold_age)

    def test_stop_refuses_after_intent_fsync_before_marker(self):
        owned = self.prepare_drain()
        original = c.create
        def create(path, *args, **kwargs):
            value = original(path, *args, **kwargs)
            if path.name == 'supervised-stop-old.intent.json':
                Clock.advance(0.2)
            return value
        with patch.object(c, 'create', side_effect=create), patch.object(c, 'unit_stop_submit') as stop:
            with self.assertRaisesRegex(ValueError, '^fresh_drain_counter_not_within_5s$'):
                self.run_stop()
        self.assert_stop_not_published(owned, stop)
        self.assertTrue((self.root / 'tx/supervised-stop-old.intent.json').exists())

    def test_stop_refuses_after_late_unit_show_before_marker(self):
        owned = self.prepare_drain()
        calls = 0
        def show():
            nonlocal calls
            calls += 1
            if calls == 3:
                Clock.advance(3.5)
            return self.unit.copy()
        with patch.object(c, 'system_show', side_effect=show), patch.object(c, 'unit_stop_submit') as stop:
            with self.assertRaisesRegex(ValueError, '^fresh_drain_counter_not_within_5s$'):
                self.run_stop()
        self.assert_stop_not_published(owned, stop)

    def test_stop_guard_is_inside_create_after_directory_walk(self):
        owned = self.prepare_drain()
        original_create, original_directory = c.create, c.directory
        active = False
        def create(path, *args, **kwargs):
            nonlocal active
            if path == self.layout.home / '.gateway-planned-stop.json':
                active = True
            return original_create(path, *args, **kwargs)
        @contextmanager
        def directory(path, *args, **kwargs):
            nonlocal active
            with original_directory(path, *args, **kwargs) as fd:
                if active and path == self.layout.home:
                    active = False
                    Clock.advance(0.2)
                yield fd
        with patch.object(c, 'create', side_effect=create), patch.object(c, 'directory', side_effect=directory), \
             patch.object(c, 'unit_stop_submit') as stop:
            with self.assertRaisesRegex(ValueError, '^fresh_drain_counter_not_within_5s$'):
                self.run_stop()
        self.assert_stop_not_published(owned, stop)

    def test_release_refuses_after_intent_fsync_status_or_marker_expiry(self):
        for age, hold_age, error in ((4.9, 20, 'fresh_drain_counter_not_within_5s'),
                                     (0.1, 3599.9, 'owned_drain_marker_not_active')):
            with self.subTest(age=age, hold_age=hold_age):
                intent = self.root / 'tx/release-hold.intent.json'
                if intent.exists():
                    intent.unlink()  # Own subcase fixture only; never a Main transaction.
                owned = self.prepare_drain(age=age, hold_age=hold_age)
                original = c.create
                def create(path, *args, **kwargs):
                    value = original(path, *args, **kwargs)
                    if path.name == 'release-hold.intent.json':
                        Clock.advance(0.2)
                    return value
                with patch.object(c, 'create', side_effect=create):
                    with self.assertRaisesRegex(ValueError, '^' + error + '$'):
                        self.run_release()
                self.assertEqual(c.identity(self.layout.hold, self.layout.uid), owned)
                self.assertFalse((self.root / 'tx/release-hold.result.json').exists())

    def test_release_guard_runs_after_last_stat_before_unlink(self):
        owned = self.prepare_drain()
        original_remove, original_stat = c.remove_owned, c.os.stat
        active = False
        count = 0
        def remove(*args, **kwargs):
            nonlocal active
            active = True
            return original_remove(*args, **kwargs)
        def stat(path, *args, **kwargs):
            nonlocal active, count
            value = original_stat(path, *args, **kwargs)
            if active and path == self.layout.hold.name and kwargs.get('dir_fd') is not None:
                count += 1
                if count == 3:  # identity before/after, then original final unlink stat.
                    active = False
                    Clock.advance(0.2)
            return value
        with patch.object(c, 'remove_owned', side_effect=remove), patch.object(c.os, 'stat', side_effect=stat):
            with self.assertRaisesRegex(ValueError, '^fresh_drain_counter_not_within_5s$'):
                self.run_release()
        self.assertEqual(c.identity(self.layout.hold, self.layout.uid), owned)

    def test_stop_Popen_guard_rejects_marker_fsync_delay_without_child(self):
        self.prepare_drain()
        original_create, original_fsync = c.create, c.os.fsync
        active = False
        def create(path, *args, **kwargs):
            nonlocal active
            active = path == self.layout.home / '.gateway-planned-stop.json'
            try:
                return original_create(path, *args, **kwargs)
            finally:
                active = False
        def fsync(fd):
            nonlocal active
            value = original_fsync(fd)
            if active:
                active = False
                Clock.advance(0.2)
            return value
        with patch.object(c, 'create', side_effect=create), patch.object(c.os, 'fsync', side_effect=fsync), \
             patch.object(c.subprocess, 'Popen') as child:
            with self.assertRaisesRegex(ValueError, '^fresh_drain_counter_not_within_5s$'):
                self.run_stop()
            child.assert_not_called()
        # Publication was valid; failure AFTER it is retained, never called a no-effect case.
        self.assertTrue((self.layout.home / '.gateway-planned-stop.json').exists())
        self.assertTrue(self.layout.hold.exists())
        self.assertFalse((self.root / 'tx/supervised-stop-old.result.json').exists())

    def test_epoch_rechecked_at_effect_not_only_completion(self):
        owned = self.prepare_drain(age=1)
        with patch.object(c, 'epoch', side_effect=['fixture:1', 'fixture:1', 'changed:2']), \
             patch.object(c, 'unit_stop_submit') as stop:
            with self.assertRaisesRegex(ValueError, '^owned_drain_marker_identity_or_epoch_changed$'):
                self.run_stop()
        self.assert_stop_not_published(owned, stop)

    def test_valid_positive_stop_and_release_use_real_callbacks_not_waivers(self):
        self.prepare_drain(age=1, hold_age=2)
        def submit(before_effect=None):
            self.assertIsNotNone(before_effect)
            before_effect()
            return {'stop_job_submitted': True, 'fixture_only_not_native': True}
        with patch.object(c, 'unit_stop_submit', side_effect=submit) as stop:
            result = self.run_stop()
            stop.assert_called_once()
        self.assertEqual(result['drain_status_observation']['age_seconds'], 1)
        self.assertEqual(result['drain_status_observation']['owned_marker_age_seconds'], 2)
        self.assertIsNone(result['drain_status_observation']['active_work_kind_counts'])
        result = self.run_release()
        self.assertFalse(self.layout.hold.exists())
        self.assertTrue(result['owned_hold_removed'])
        self.assertEqual(result['runtime_identity_observed']['owned_marker_age_seconds'], 2)
        self.assertIn('NOT_WORK_COMPLETENESS', result['runtime_identity_observed']['freshness_rule'])


def load_tests(loader, tests, pattern):
    # Do not rerun inherited20 or four already accepted source groups.
    return unittest.TestSuite(CompletionTests(name) for name in sorted(CompletionTests.__dict__)
                              if name.startswith('test_'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
