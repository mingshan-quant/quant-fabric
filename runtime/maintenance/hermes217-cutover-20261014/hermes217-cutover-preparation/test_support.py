"""Own temporary fixtures and mocks only; no Hermes/SDK/unit execution."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def module(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value


c = module('cutover_fixture_control', 'control_support.py')
m = module('cutover_fixture_merge', 'merge_native_evidence.py')


class Controls(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE, prefix='fixture-')
        self.root = Path(self.tmp.name)
        self.uid = os.getuid()
        for name in ('home/installs', 'pointer', 'old-selection', 'new-selection', 'old', 'new', 'tx'):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        self.layout = c.Layout(home=self.root / 'home', pointer=self.root / 'pointer/current',
                               old=self.root / 'old', new=self.root / 'new',
                               old_selection=self.root / 'old-selection',
                               new_selection=self.root / 'new-selection',
                               wrapper=self.root / 'wrapper', writer_lock=self.root / 'writer.lock', uid=self.uid)
        self.tx = self.root / 'tx'
        os.symlink(self.layout.old, self.layout.pointer)
        for path in (self.layout.writer_lock, self.layout.old_selection / '.install.lock',
                     self.layout.new_selection / '.install.lock'):
            path.touch(mode=0o600)
        self.row = dict(Id=c.SERVICE, MainPID='0', ActiveState='inactive', SubState='dead',
                        ControlGroup='', Result='success', ExecMainStatus='0',
                        TimeoutStopUSec='1min 30s', KillMode='control-group', KillSignal='15',
                        Restart='on-failure', RestartUSec='10s')
        self.pins = patch.object(c, 'control_pins', return_value=None)
        self.show = patch.object(c, 'system_show', side_effect=lambda: self.row.copy())
        self.pins.start(); self.show.start()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.pins.stop); self.addCleanup(self.show.stop)

    def hold_and_bind(self):
        with patch.object(c, 'epoch', return_value='fixture:1'):
            c.phase('hold', self.layout, self.tx)
        c.phase('bind-pm', self.layout, self.tx)

    def test_forward_then_restore_exact_controls(self):
        self.hold_and_bind()
        with patch.object(c, 'stopped', return_value=None):
            forward = c.phase('forward', self.layout, self.tx, main_drained=True)
            self.assertEqual(forward['pointer']['target'], str(self.layout.new))
            restored = c.phase('restore', self.layout, self.tx, main_drained=True)
            self.assertEqual(restored['pointer']['target'], str(self.layout.old))
        self.assertTrue(self.layout.hold.exists())
        self.assertTrue(self.layout.pm_link.is_symlink())

    def test_not_drained_cannot_switch(self):
        self.hold_and_bind()
        with self.assertRaisesRegex(ValueError, 'drained_ack'):
            c.phase('forward', self.layout, self.tx)
        self.assertEqual(os.readlink(self.layout.pointer), str(self.layout.old))

    def test_preexisting_hold_is_unchanged(self):
        self.layout.hold.write_bytes(b'foreign hold')
        with self.assertRaisesRegex(ValueError, 'preexisting_hold'):
            c.phase('hold', self.layout, self.tx)
        self.assertEqual(self.layout.hold.read_bytes(), b'foreign hold')

    def test_preexisting_same_target_PM_link_not_adopted(self):
        os.symlink(self.layout.new_selection, self.layout.pm_link)
        with self.assertRaisesRegex(ValueError, 'preexisting_PM'):
            c.phase('bind-pm', self.layout, self.tx)

    def test_foreign_pointer_same_target_inode_refused(self):
        before = c.identity(self.layout.pointer, self.uid)
        replacement = self.layout.pointer.with_name('replacement')
        os.symlink(self.layout.old, replacement)
        os.replace(replacement, self.layout.pointer)
        with self.assertRaisesRegex(ValueError, 'preimage'):
            c.pointer_cas(self.layout.pointer, before, self.layout.new, 'fixture', self.uid)

    def test_drift_hold_release_refused(self):
        self.hold_and_bind()
        self.layout.hold.write_bytes(b'foreign subsequent hold')
        self.row.update(MainPID='123', ActiveState='active', SubState='running')
        with self.assertRaisesRegex(ValueError, 'owned_hold_drift'):
            c.phase('release-hold', self.layout, self.tx, main_native=True)
        self.assertEqual(self.layout.hold.read_bytes(), b'foreign subsequent hold')

    def test_release_needs_Main_native_ack(self):
        self.hold_and_bind()
        with self.assertRaisesRegex(ValueError, 'native_and_current_state'):
            c.phase('release-hold', self.layout, self.tx)

    def test_owned_release_preserves_ESTOP(self):
        self.hold_and_bind()
        (self.layout.home / 'ESTOP').write_bytes(b'foreign')
        self.row.update(MainPID='123', ActiveState='active', SubState='running')
        with patch.object(c, 'status_projection', return_value={'zero_counter': True, 'gateway_state': 'draining',
                         'active_work_kind_counts': {}}):
            c.phase('release-hold', self.layout, self.tx, main_native=True)
        self.assertFalse(self.layout.hold.exists())
        self.assertEqual((self.layout.home / 'ESTOP').read_bytes(), b'foreign')

    def test_symlink_ancestor_refused(self):
        os.symlink(self.root / 'tx', self.root / 'alias')
        with self.assertRaises(OSError):
            c.create(self.root / 'alias/x', b'x', self.uid)
        self.assertFalse((self.root / 'tx/x').exists())

    def test_create_only_and_hardlink_content_refused(self):
        p = self.root / 'tx/a'
        c.create(p, b'first', self.uid)
        with self.assertRaises(FileExistsError): c.create(p, b'second', self.uid)
        os.link(p, self.root / 'tx/b')
        with self.assertRaisesRegex(ValueError, 'regular_leaf'):
            c.identity(p, self.uid, content=True)

    def test_traversal_refused(self):
        with self.assertRaisesRegex(ValueError, 'absolute_plain'):
            c.create(self.root / 'tx/../escape', b'x', self.uid)

    def test_read_bound(self):
        p = self.root / 'tx/large'; p.write_bytes(b'x' * 32)
        with self.assertRaisesRegex(ValueError, 'regular_leaf'):
            c.identity(p, self.uid, bound=16)

    def test_missing_original_writer_lock_not_created(self):
        self.layout.writer_lock.unlink()
        with self.assertRaisesRegex(ValueError, 'original_lock_required'):
            c.phase('bind-pm', self.layout, self.tx)
        self.assertFalse(self.layout.writer_lock.exists())
        self.assertFalse(self.layout.pm_link.is_symlink())

    def test_running_or_failed_unit_cannot_be_stopped_proof(self):
        for field, value in [('MainPID', '1'), ('ActiveState', 'failed'), ('Result', 'timeout')]:
            row = self.row.copy(); row[field] = value
            with self.assertRaises(ValueError): c.stopped(row)

    def test_restore_requires_real_forward_receipt(self):
        self.hold_and_bind()
        with patch.object(c, 'stopped', return_value=None):
            with self.assertRaises(KeyError):
                c.phase('restore', self.layout, self.tx, main_drained=True)
        self.assertEqual(os.readlink(self.layout.pointer), str(self.layout.old))

    def test_planned_stop_matches_original_contract_without_service_call(self):
        self.hold_and_bind()
        self.row.update(MainPID='123', ActiveState='active', SubState='running')
        binding = {'pid': 123, 'start_time': 456, 'exe': 'fixture-python', 'cwd': str(self.layout.old)}
        with patch.object(c, 'process_binding', return_value=binding), patch.object(c, 'status_projection',
             return_value={'gateway_state': 'draining', 'zero_counter': True, 'active_work_kind_counts': {}}):
            result = c.phase('planned-stop-old', self.layout, self.tx, main_drained=True)
        body = json.loads((self.layout.home / '.gateway-planned-stop.json').read_bytes())
        self.assertEqual(set(body), {'target_pid', 'target_start_time', 'stopper_pid', 'written_at'})
        self.assertEqual((body['target_pid'], body['target_start_time']), (123, 456))
        self.assertFalse(result['service_stop_invoked'])

    def test_always_restart_planned_stop_refused(self):
        self.hold_and_bind()
        self.row.update(MainPID='123', ActiveState='active', SubState='running', Restart='always')
        with self.assertRaisesRegex(ValueError, 'auto_respawn'):
            c.phase('planned-stop-old', self.layout, self.tx, main_drained=True)
        self.assertFalse((self.layout.home / '.gateway-planned-stop.json').exists())

    def test_preexisting_planned_stop_not_replaced(self):
        self.hold_and_bind()
        self.row.update(MainPID='123', ActiveState='active', SubState='running')
        marker = self.layout.home / '.gateway-planned-stop.json'; marker.write_bytes(b'foreign')
        with patch.object(c, 'process_binding', return_value={'pid': 123, 'start_time': 456}), patch.object(c, 'status_projection',
             return_value={'gateway_state': 'draining', 'zero_counter': True, 'active_work_kind_counts': {}}):
            with self.assertRaisesRegex(ValueError, 'preexisting_planned_stop'):
                c.phase('planned-stop-old', self.layout, self.tx, main_drained=True)
        self.assertEqual(marker.read_bytes(), b'foreign')

    def test_PID_drift_before_planned_stop_refused(self):
        self.hold_and_bind()
        self.row.update(MainPID='123', ActiveState='active', SubState='running')
        with patch.object(c, 'process_binding', side_effect=[{'pid': 123, 'start_time': 456},
                                                            {'pid': 123, 'start_time': 457}]), patch.object(c, 'status_projection',
             return_value={'gateway_state': 'draining', 'zero_counter': True, 'active_work_kind_counts': {}}):
            with self.assertRaisesRegex(ValueError, 'Gateway_changed_before_create'):
                c.phase('planned-stop-old', self.layout, self.tx, main_drained=True)
        self.assertFalse((self.layout.home / '.gateway-planned-stop.json').exists())

    def test_only_exact_stop_no_start_restart_or_application_in_source(self):
        import ast
        tree = ast.parse((HERE / 'control_support.py').read_text())
        imported = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        imported |= {a.name for node in ast.walk(tree) if isinstance(node, ast.Import) for a in node.names}
        self.assertTrue(imported.isdisjoint({'sqlite3', 'hermes_bootstrap', 'hermes_cli', 'openai', 'httpx', 'socket'}))
        self.assertNotIn("'restart'", (HERE / 'control_support.py').read_text())
        self.assertNotIn("'start'", (HERE / 'control_support.py').read_text())

    def test_actual_always_policy_combined_stop_submits_only_exact_unit(self):
        self.hold_and_bind()
        self.row.update(MainPID='123', ActiveState='active', SubState='running', Restart='always',
                        TimeoutStopUSec='4min', KillMode='process')
        binding = {'pid': 123, 'start_time': 456, 'exe': 'fixture-python', 'cwd': str(self.layout.old)}
        with patch.object(c, 'process_binding', return_value=binding), patch.object(c, 'status_projection',
             return_value={'gateway_state': 'draining', 'zero_counter': True, 'active_work_kind_counts': {}}), \
             patch.object(c, 'unit_stop_submit', return_value={'unit': c.SERVICE, 'stop_job_submitted': True}) as submit:
            row = c.phase('supervised-stop-old', self.layout, self.tx, main_drained=True)
        submit.assert_called_once_with()
        self.assertEqual(row['service_stopped_or_children_reaped'], 'NOT_PROVEN_BY_SUBMISSION')
        self.assertEqual(os.readlink(self.layout.pointer), str(self.layout.old))

    def test_changed_restart_delay_refuses_combined_stop(self):
        self.hold_and_bind()
        self.row.update(MainPID='123', ActiveState='active', SubState='running', Restart='always',
                        RestartUSec='0', TimeoutStopUSec='4min', KillMode='process')
        with patch.object(c, 'unit_stop_submit') as submit:
            with self.assertRaisesRegex(ValueError, 'supervisor_policy_changed'):
                c.phase('supervised-stop-old', self.layout, self.tx, main_drained=True)
            submit.assert_not_called()

    def test_stop_submission_failure_never_changes_pointer(self):
        self.hold_and_bind()
        self.row.update(MainPID='123', ActiveState='active', SubState='running', Restart='always',
                        TimeoutStopUSec='4min', KillMode='process')
        with patch.object(c, 'process_binding', return_value={'pid': 123, 'start_time': 456}), \
             patch.object(c, 'status_projection', return_value={'gateway_state': 'draining', 'zero_counter': True,
                         'active_work_kind_counts': {}}), \
             patch.object(c, 'unit_stop_submit', side_effect=TimeoutError('fixture_submit_timeout')):
            with self.assertRaises(TimeoutError):
                c.phase('supervised-stop-old', self.layout, self.tx, main_drained=True)
        self.assertEqual(os.readlink(self.layout.pointer), str(self.layout.old))
        self.assertTrue(self.layout.hold.exists())
        self.assertFalse((self.tx / 'supervised-stop-old.result.json').exists())

    def state_body(self, **delta):
        from datetime import datetime, timezone
        body = {'pid': 123, 'start_time': 456, 'hermes_home': str(self.layout.home),
                'code_sha': '818c13be1dc4fd28987e1e881a9408224afd4535',
                'gateway_state': 'draining', 'active_agents': 0, 'active_work': [],
                'updated_at': datetime.now(timezone.utc).isoformat(),
                'argv': ['FIXTURE_PRIVATE_DO_NOT_EXPORT'], 'arbitrary': 'FIXTURE_PRIVATE_DO_NOT_EXPORT'}
        body.update(delta)
        (self.layout.home / 'gateway_state.json').write_bytes(json.dumps(body).encode())
        self.row.update(MainPID='123', ActiveState='active', SubState='running')

    def projection(self):
        binding = {'pid': 123, 'start_time': 456, 'exe': 'fixture-python', 'cwd': str(self.layout.old)}
        with patch.object(c, 'process_binding', return_value=binding):
            return c.status_projection(self.layout, self.row)

    def test_fresh_zero_status_is_advisory_and_content_not_exported(self):
        self.state_body()
        row = self.projection()
        self.assertTrue(row['zero_counter'])
        self.assertIn('NOT_ALL_INFLIGHT', row['qualification'])
        self.assertNotIn('FIXTURE_PRIVATE', json.dumps(row))

    def test_absent_count_not_defaulted_to_zero(self):
        self.state_body(active_agents=None)
        with self.assertRaisesRegex(ValueError, 'count_missing'):
            self.projection()

    def test_stale_status_held(self):
        self.state_body(updated_at='2020-01-01T00:00:00+00:00')
        with self.assertRaisesRegex(ValueError, 'not_fresh'):
            self.projection()

    def test_status_process_drift_held(self):
        self.state_body(start_time=457)
        with self.assertRaisesRegex(ValueError, 'process_or_HOME'):
            self.projection()

    def test_status_timestamp_bait_not_in_error(self):
        self.state_body(updated_at='FIXTURE_PRIVATE_DO_NOT_EXPORT')
        with self.assertRaisesRegex(ValueError, '^runtime_timestamp_shape_invalid$'):
            self.projection()

    def test_gate_not_observed_cannot_plan_stop(self):
        self.hold_and_bind()
        self.row.update(MainPID='123', ActiveState='active', SubState='running')
        with patch.object(c, 'status_projection', return_value={'gateway_state': 'running',
             'zero_counter': True, 'active_work_kind_counts': {}}):
            with self.assertRaisesRegex(ValueError, 'drain_watcher'):
                c.phase('planned-stop-old', self.layout, self.tx, main_drained=True)
        self.assertFalse((self.layout.home / '.gateway-planned-stop.json').exists())


class Supplement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.supplement = json.loads((HERE.parent / 'HERMES217_NATIVE_EXISTING_SUPPLEMENT.json').read_text())
        cls.current = json.loads((HERE.parent / 'HERMES217_PRE_CUTOVER_CURRENT_IDENTITY.json').read_text())
        cls.checks = m.artifact(m.transport(json.loads((HERE.parent / 'HERMES217_LINUX_PROBE_FIRST_READBACK.json').read_text()))['files']['LINUX_PROBE.json'])

    def test_real_existing_six_receipts_and_Nice_zero(self):
        value = m.merge(self.supplement, self.checks, self.current)
        self.assertEqual(len(value['six_children']), 6)
        for unit in value['unit_resource_notes']:
            self.assertEqual(unit['Nice']['systemctl_property_observed'], 0)
            self.assertEqual(unit['Nice']['requested_in_submission'], 10)
            self.assertEqual(unit['Nice']['per_child_running_process_observation'], 'NOT_SAMPLED')
        self.assertTrue(value['mount_visibility'].startswith('NOT_SAMPLED'))

    def mutate_child(self, field, value):
        result = copy.deepcopy(self.supplement)
        data = m.transport(result)
        row = data['files']['PROBE_CHILD_version.json']
        child = m.artifact(row); child[field] = value
        raw = json.dumps(child).encode()
        row.update(text=raw.decode(), bytes=len(raw), sha256=m.sha(raw))
        result['stdout'] = json.dumps(data)
        return result

    def test_failed_child_refused(self):
        with self.assertRaisesRegex(ValueError, 'child_not_completed'):
            m.merge(self.mutate_child('returncode', 1), self.checks, self.current)

    def test_unowned_child_refused(self):
        with self.assertRaisesRegex(ValueError, 'child_not_completed'):
            m.merge(self.mutate_child('owned_child_exit_proven', False), self.checks, self.current)

    def test_over_deadline_child_refused(self):
        with self.assertRaisesRegex(ValueError, 'child_deadline'):
            m.merge(self.mutate_child('elapsed_seconds', 35), self.checks, self.current)

    def test_wrong_actual_resource_refused(self):
        result = copy.deepcopy(self.supplement); data = m.transport(result)
        data['unit'] = data['unit'].replace('MemoryMax=1073741824', 'MemoryMax=infinity')
        result['stdout'] = json.dumps(data)
        with self.assertRaisesRegex(ValueError, 'unit_property:MemoryMax'):
            m.merge(result, self.checks, self.current)


if __name__ == '__main__':
    unittest.main(verbosity=2)
