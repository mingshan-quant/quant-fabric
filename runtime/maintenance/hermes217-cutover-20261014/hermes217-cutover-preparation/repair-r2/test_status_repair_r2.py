"""Own fixtures and exact actual-schema repro only. No network, DB, unit or live proc."""
import copy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value


c = load('cutover_r2_fixture', HERE / 'control_support_r2.py')
old = load('cutover_r1_fixture', HERE.parent / 'control_support.py')
ACTUAL = json.loads((HERE.parents[1] / 'HERMES217_ACTUAL_STATUS_PRODUCER_SCHEMA.json').read_bytes())
NOW = datetime.fromisoformat(ACTUAL['utc'])


class Clock:
    fromisoformat = staticmethod(datetime.fromisoformat)

    @staticmethod
    def now(tz=None):
        return NOW if tz else NOW.replace(tzinfo=None)


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE, prefix='fixture-')
        self.root = Path(self.tmp.name)
        for name in ('home', 'home/installs', 'pointer', 'old', 'new', 'host', 'old-selection', 'new-selection', 'tx'):
            (self.root / name).mkdir()
        self.layout = c.Layout(home=self.root / 'home', pointer=self.root / 'pointer/current',
                               old=self.root / 'old', new=self.root / 'new',
                               old_selection=self.root / 'old-selection', new_selection=self.root / 'new-selection',
                               writer_lock=self.root / 'writer.lock', wrapper=self.root / 'wrapper', uid=os.getuid())
        object.__setattr__(self.layout, 'host_root', self.root / 'host')
        os.symlink(self.layout.old, self.layout.pointer)
        self.process = {'pid': 436990, 'start_time': 26845353,
                        'exe': 'fixture-python', 'cwd': str(self.layout.old)}
        self.unit = dict(Id=c.SERVICE, MainPID='436990', ActiveState='active', SubState='running',
                         ControlGroup='/system.slice/' + c.SERVICE, Result='success', ExecMainStatus='0',
                         TimeoutStopUSec='4min', KillMode='process', KillSignal='15', Restart='always', RestartUSec='10s')
        self.body = {'pid': 436990, 'start_time': 26845353, 'kind': 'hermes-gateway',
                     'code_sha': ACTUAL['safe_fields']['code_sha'], 'gateway_state': 'running',
                     'updated_at': ACTUAL['safe_fields']['updated_at'], 'active_agents': 0, 'active_work': None,
                     'argv': ['FIXTURE_PRIVATE_DO_NOT_EXPORT'], 'arbitrary': 'FIXTURE_PRIVATE_DO_NOT_EXPORT'}
        pid_record = {'pid': 436990, 'start_time': 26845353, 'kind': 'hermes-gateway',
                      'hermes_home': str(self.layout.home), 'argv': ['FIXTURE_PRIVATE_DO_NOT_EXPORT']}
        for name in ('gateway.pid', 'gateway.lock'):
            (self.layout.home / name).write_bytes(json.dumps(pid_record).encode())
        (self.root / 'host/host-gateway.json').write_bytes(json.dumps({'role': 'gateway', 'home': str(self.layout.home),
             'pid': 436990, 'startTime': 26845353, 'tokenFingerprint': 'FIXTURE_PRIVATE_DO_NOT_EXPORT'}).encode())
        (self.root / 'host/host-gateway.lock').touch()
        self.write_status()
        self.kernel = self.kernel_text()
        for path in (self.layout.writer_lock, self.layout.old_selection / '.install.lock', self.layout.new_selection / '.install.lock'):
            path.touch(mode=0o600)
        self.patches = [patch.object(c, 'datetime', Clock), patch.object(c, 'system_show', side_effect=lambda: self.unit.copy()),
                        patch.object(c, 'process_binding', side_effect=lambda *_: self.process.copy()),
                        patch.object(c, 'read_kernel_locks', side_effect=lambda: self.kernel),
                        patch.object(c, 'control_pins', return_value=None), patch.object(c, 'epoch', return_value='fixture:1')]
        for item in self.patches: item.start()
        self.addCleanup(self.tmp.cleanup)
        for item in self.patches: self.addCleanup(item.stop)

    def write_status(self):
        (self.layout.home / 'gateway_state.json').write_bytes(json.dumps(self.body).encode())

    def kernel_text(self, gateway=436990, host=436990):
        values = []
        for index, path, pid in [(1, self.layout.home / 'gateway.lock', gateway),
                                 (2, self.root / 'host/host-gateway.lock', host)]:
            s = path.stat()
            values.append(f'{index}: FLOCK ADVISORY WRITE {pid} {os.major(s.st_dev):02x}:{os.minor(s.st_dev):02x}:{s.st_ino} 0 EOF')
        values.append('3: OFDLCK ADVISORY WRITE -1 ff:01:999999 120 120')
        return '\n'.join(values) + '\n'

    def observed(self):
        return c.status_projection(self.layout, self.unit)

    def make_hold(self, age=2):
        body = {'action': 'drain', 'requested_at': (NOW - timedelta(seconds=age)).isoformat(),
                'principal': 'Main-hermes217-fixture', 'epoch': 'fixture:1', 'suppress_notification': True}
        self.layout.hold.write_bytes(json.dumps(body).encode())
        return c.identity(self.layout.hold, self.layout.uid)

    def drain(self, age=1, active_work=None, hold_age=2):
        self.body.update(gateway_state='draining', updated_at=(NOW - timedelta(seconds=age)).isoformat(), active_work=active_work)
        self.write_status()
        owned = self.make_hold(hold_age)
        return c.fresh_drain_projection(self.layout, self.unit, owned)

    def test_exact_source_schema_reproduces_original_R1_failure(self):
        with patch.object(old, 'datetime', Clock), patch.object(old, 'system_show', return_value=self.unit), \
             patch.object(old, 'process_binding', return_value=self.process):
            with self.assertRaisesRegex(ValueError, '^runtime_status_process_or_HOME_mismatch$'):
                old.status_projection(self.layout, self.unit)

    def test_actual_39_second_no_HOME_normal_status_passes_no_drain_badge(self):
        value = self.observed()
        self.assertAlmostEqual(value['age_seconds'], 39.534897, places=4)
        self.assertEqual(value['active_work_serialization'], 'NATIVE_NULL')
        self.assertIsNone(value['active_work_kind_counts'])
        self.assertIn('NOT_DRAIN_ADMISSION', value['freshness_rule'])
        self.assertIn('NOT_ALL_INFLIGHT', value['qualification'])
        self.assertNotIn('FIXTURE_PRIVATE', json.dumps(value))
        self.assertNotIn('hermes_home', self.body)

    def test_normal_original_120s_TTL_bound_not_60s_or_5s(self):
        self.body['updated_at'] = (NOW - timedelta(seconds=120)).isoformat(); self.write_status()
        self.observed()
        self.body['updated_at'] = (NOW - timedelta(seconds=120.01)).isoformat(); self.write_status()
        with self.assertRaisesRegex(ValueError, 'heartbeat_stale_120s'): self.observed()

    def test_no_HOME_in_pid_record_is_not_accepted(self):
        path = self.layout.home / 'gateway.pid'; body = json.loads(path.read_bytes()); body.pop('hermes_home')
        path.write_bytes(json.dumps(body).encode())
        with self.assertRaisesRegex(ValueError, 'HOME_pid_lock_record_mismatch'): self.observed()

    def test_conflicting_retained_status_HOME_refused(self):
        self.body['hermes_home'] = str(self.root / 'foreign'); self.write_status()
        with self.assertRaisesRegex(ValueError, 'retained_HOME_field_conflict'): self.observed()

    def test_foreign_live_gateway_lock_owner_refused(self):
        self.kernel = self.kernel_text(gateway=123)
        with self.assertRaisesRegex(ValueError, 'singleton_holder_unproven'): self.observed()

    def test_OFD_unknown_on_singleton_is_not_dead_or_owner(self):
        self.kernel = self.kernel_text(host=-1)
        with self.assertRaisesRegex(ValueError, 'singleton_holder_unproven'): self.observed()

    def test_absent_kernel_owner_not_inferred_from_disk(self):
        self.kernel = ''
        with self.assertRaisesRegex(ValueError, 'singleton_holder_unproven'): self.observed()

    def test_same_PID_wrong_start_in_host_record_refused(self):
        path = self.root / 'host/host-gateway.json'; body = json.loads(path.read_bytes()); body['startTime'] += 1
        path.write_bytes(json.dumps(body).encode())
        with self.assertRaisesRegex(ValueError, 'HOME_host_record_mismatch'): self.observed()

    def test_HOME_leaf_alias_refused(self):
        path = self.layout.home / 'gateway.pid'; target = path.with_name('fixture-target'); path.rename(target); path.symlink_to(target)
        with self.assertRaisesRegex(ValueError, 'content_alias'): self.observed()

    def test_running_counter0_with_fresh_stamp_still_not_drain(self):
        owned = self.make_hold(2)
        self.body['updated_at'] = (NOW - timedelta(seconds=1)).isoformat(); self.write_status()
        with self.assertRaisesRegex(ValueError, 'drain_watcher_zero'):
            c.fresh_drain_projection(self.layout, self.unit, owned)

    def test_actual39s_age_not_accepted_for_drain(self):
        self.body['gateway_state'] = 'draining'; self.write_status(); owned = self.make_hold(50)
        with self.assertRaisesRegex(ValueError, 'not_within_5s'):
            c.fresh_drain_projection(self.layout, self.unit, owned)

    def test_native_null_zero_drain_is_eligible_observation_not_completion(self):
        value = self.drain()
        self.assertEqual(value['active_work_serialization'], 'NATIVE_NULL')
        self.assertIsNone(value['active_work_kind_counts'])
        self.assertIn('NOT_WORK_COMPLETENESS', value['freshness_rule'])

    def test_old_nonempty_work_snapshot_not_called_current_or_dropped(self):
        value = self.drain(active_work=[{'kind': 'chat', 'session': 'FIXTURE_PRIVATE_DO_NOT_EXPORT'}])
        self.assertEqual(value['active_work_kind_counts']['chat'], 1)
        self.assertTrue(value['zero_counter'])
        self.assertIn('NOT_REFRESHED', value['active_work_currentness'])
        self.assertNotIn('FIXTURE_PRIVATE', json.dumps(value))

    def test_pre_marker_draining_stamp_not_admission(self):
        with self.assertRaisesRegex(ValueError, 'predates_owned_hold'): self.drain(age=3, hold_age=2)

    def test_changed_marker_identity_refused(self):
        owned = self.make_hold(); self.layout.hold.write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'identity_or_epoch_changed'):
            c.fresh_drain_projection(self.layout, self.unit, owned)

    def test_foreign_epoch_marker_not_drain(self):
        owned = self.make_hold(); body = json.loads(self.layout.hold.read_bytes()); body['epoch'] = 'foreign:1'
        self.layout.hold.write_bytes(json.dumps(body).encode()); owned = c.identity(self.layout.hold, self.layout.uid)
        with self.assertRaisesRegex(ValueError, 'identity_or_epoch_changed'):
            c.fresh_drain_projection(self.layout, self.unit, owned)

    def test_nonzero_counter_blocks_drain_with_native_null(self):
        self.body['active_agents'] = 1
        with self.assertRaisesRegex(ValueError, 'drain_watcher_zero'): self.drain()

    def test_positive_stop_and_release_preserve_null_and_known_work_ack(self):
        owned = self.make_hold(); tx = self.root / 'tx'
        (tx / 'hold.result.json').write_bytes(json.dumps({'hold': owned}).encode())
        self.body.update(gateway_state='draining', updated_at=(NOW - timedelta(seconds=1)).isoformat()); self.write_status()
        with patch.object(c, 'unit_stop_submit', return_value={'stop_job_submitted': True}) as stop:
            result = c.phase('supervised-stop-old', self.layout, tx, main_drained=True)
        stop.assert_called_once_with()
        self.assertIsNone(result['drain_status_observation']['active_work_kind_counts'])
        c.phase('release-hold', self.layout, tx, main_native=True)
        self.assertFalse(self.layout.hold.exists())

    def test_no_external_work_ack_no_stop(self):
        with patch.object(c, 'unit_stop_submit') as stop:
            with self.assertRaisesRegex(ValueError, 'actual_drained_ack'):
                c.phase('supervised-stop-old', self.layout, self.root / 'tx')
            stop.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
