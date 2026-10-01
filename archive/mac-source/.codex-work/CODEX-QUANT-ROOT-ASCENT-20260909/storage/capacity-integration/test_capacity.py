#!/usr/bin/env python3
import ast
from contextlib import contextmanager
import fcntl
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import capacity_guard as cap

HERE = Path(__file__).resolve().parent
T0 = 1700002800


def point(used=50, hour=0, **values):
    row = {'at': T0+hour*3600, 'device': 1, 'total_bytes': 105*cap.GIB,
           'used_bytes': int(used*cap.GIB), 'available_bytes': int((100-used)*cap.GIB),
           'inodes': 1000000, 'free_inodes': 900000, 'recovery_floor_bytes': 4*cap.GIB}
    row.update(values)
    return row


def functions(name, names, env):
    tree = ast.parse((HERE/'proposed'/name).read_text())
    selected = ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names], type_ignores=[])
    exec(compile(selected, name, 'exec'), env)
    return env


class CapacityTests(unittest.TestCase):
    def test_effective_85_90_inclusive(self):
        for used, state in ((84, 'OK'), (85, 'WARN'), (89, 'WARN'), (90, 'CRITICAL')):
            p = cap.evaluate(point(used))
            self.assertEqual(p['pressure'], state)
            self.assertEqual(p['usage_percent'], used)
            self.assertEqual(p['admission_allowed'], used < 85)

    def test_unknown_growth_does_not_freeze_known_100k(self):
        for used in (50, 85, 90):
            p = cap.evaluate(point(used), requested_bytes=100*1024, requested_inodes=4)
            self.assertTrue(p['admission_allowed'])
            self.assertEqual(p['growth']['status'], 'UNKNOWN')
            self.assertIsNone(p['growth']['forecast_72h_bytes'])

    def test_bounded_large_allowed_at_warn_but_not_critical(self):
        self.assertTrue(cap.evaluate(point(85), requested_bytes=cap.GIB, requested_inodes=100)['admission_allowed'])
        self.assertFalse(cap.evaluate(point(90), requested_bytes=cap.GIB, requested_inodes=100)['admission_allowed'])
        self.assertFalse(cap.evaluate(point(89), requested_bytes=cap.GIB, requested_inodes=100)['admission_allowed'])

    def test_reserve_bytes_and_pending_peak(self):
        self.assertTrue(cap.evaluate(point(95), requested_bytes=100*1024, requested_inodes=4)['admission_allowed'])
        self.assertFalse(cap.evaluate(point(97), requested_bytes=100*1024, requested_inodes=4)['admission_allowed'])
        p = cap.evaluate(point(80), requested_bytes=100*1024, requested_inodes=4, pending_bytes=17*cap.GIB)
        self.assertIn('recovery_byte_reserve', p['blockers'])

    def test_inode_thresholds_and_pending_floor(self):
        for free, expected in ((160000, 'OK'), (150000, 'WARN'), (100000, 'CRITICAL'), (0, 'CRITICAL')):
            self.assertEqual(cap.evaluate(point(free_inodes=free))['pressure'], expected)
        p = cap.evaluate(point(free_inodes=110000), requested_bytes=100*1024, requested_inodes=4, pending_inodes=10000)
        self.assertIn('inode_reserve', p['blockers'])
        p = cap.evaluate(point(free_inodes=110000), requested_bytes=2*1024**2, requested_inodes=10000)
        self.assertIn('new_large_work_at_critical', p['blockers'])

    def test_invalid_budget_or_filesystem(self):
        for v in (-1, True, float('inf'), 1.5, '100'):
            with self.assertRaises(ValueError):
                cap.evaluate(point(), requested_bytes=v)
        p = cap.evaluate({})
        self.assertFalse(p['admission_allowed'])
        self.assertTrue(p['existing_state_and_returns_preserved'])

    def test_100_second_install_burst_is_not_72h_forecast(self):
        rows = [point(hour=0), point(65, at=T0+100)]
        p = cap.evaluate(point(at=T0+200), rows, requested_bytes=100*1024, requested_inodes=4)
        self.assertIsNone(p['growth']['forecast_72h_bytes'])
        self.assertTrue(p['admission_allowed'])

    def test_long_history_ignores_isolated_spike_and_release(self):
        rows = [point(hour=i) for i in range(9)]
        rows[3] = point(70, hour=3)
        p = cap.evaluate(point(hour=9), rows)
        self.assertEqual(p['growth']['forecast_72h_bytes'], 0)
        self.assertTrue(p['admission_allowed'])

    def test_sustained_growth_is_not_discarded(self):
        rows = [point(50+i, hour=i) for i in range(9)]
        p = cap.evaluate(point(59, hour=9), rows)
        self.assertEqual(p['growth']['forecast_72h_bytes'], 72*cap.GIB)
        self.assertIn('sustained_growth_headroom', p['blockers'])
        small = cap.evaluate(point(59, hour=9), rows, requested_bytes=100*1024, requested_inodes=4)
        self.assertTrue(small['admission_allowed'])
        self.assertTrue(small['maintenance_required'])

    def test_history_stale_future_device_change_and_gaps(self):
        for rows in ([point(hour=i) for i in range(6)],
                     [point(hour=11)], [point(hour=i, device=2) for i in range(10)],
                     [point(hour=i) for i in range(0, 10, 2)]):
            p = cap.evaluate(point(hour=10), rows, requested_bytes=100*1024, requested_inodes=4)
            self.assertEqual(p['growth']['status'], 'UNKNOWN')
            self.assertTrue(p['admission_allowed'])

    def test_malformed_peak_cannot_break_an_existing_consumer(self):
        rows = [point(hour=i, peak_used_bytes='invalid') for i in range(9)]
        p = cap.evaluate(point(hour=10), rows, requested_bytes=100*1024, requested_inodes=4)
        self.assertEqual(p['growth']['status'], 'UNKNOWN')
        self.assertTrue(p['admission_allowed'])

    def test_corrupt_or_oversized_history_not_a_lightwork_blocker(self):
        with tempfile.TemporaryDirectory(dir=HERE) as directory:
            root = Path(directory)
            (root/'14_ledgers').mkdir()
            target = root/'14_ledgers'/cap.HISTORY_NAME
            for raw in ('bad', 'x'*(cap.MAX_HISTORY_BYTES+1)):
                target.write_text(raw)
                with patch.object(cap, 'sample', return_value=point()):
                    p = cap.current_policy(root, requested_bytes=100*1024, requested_inodes=4)
                self.assertTrue(p['admission_allowed'])
                self.assertEqual(p['growth']['status'], 'UNKNOWN')

    def test_sampler_bounded_hourly_ring_and_burst_peak(self):
        with tempfile.TemporaryDirectory(dir=HERE) as directory:
            root = Path(directory)
            for i in range(175):
                with patch.object(cap, 'sample', return_value=point(hour=i)):
                    cap.record_observer_sample(root)
            target = root/'14_ledgers'/cap.HISTORY_NAME
            self.assertLessEqual(target.stat().st_size, cap.MAX_HISTORY_BYTES)
            self.assertEqual(len(cap.read_history(root)[0]), cap.MAX_HOURS)
            for at, used in ((174*3600+100, 70), (174*3600+200, 50)):
                with patch.object(cap, 'sample', return_value=point(used, at=T0+at)):
                    result = cap.record_observer_sample(root)
            self.assertEqual(result['growth']['forecast_72h_bytes'], 0)
            self.assertEqual(cap.read_history(root)[0][-1]['peak_used_bytes'], 70*cap.GIB)

    def test_sampler_competing_writer_cannot_overwrite(self):
        with tempfile.TemporaryDirectory(dir=HERE) as directory:
            root = Path(directory)
            (root/'14_ledgers').mkdir()
            lock = root/'14_ledgers'/Path(cap.HISTORY_NAME).with_suffix('.lock')
            with lock.open('a') as handle, patch.object(cap, 'sample', return_value=point()):
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with self.assertRaises(BlockingIOError):
                    cap.record_observer_sample(root)
            self.assertFalse((root/'14_ledgers'/cap.HISTORY_NAME).exists())


class CallerTests(unittest.TestCase):
    def env(self, percent=50):
        return {'Any': object, 'ROOT': HERE, 'Path': Path,
                'os': types.SimpleNamespace(getloadavg=lambda: (0,0,0), cpu_count=lambda: 2),
                'capacity_policy': lambda root, **kw: cap.evaluate(point(percent), **kw)}

    def test_daemon_actual_resource_functions_share_effective_threshold(self):
        for percent, blocked in ((84, False), (85, True), (90, True)):
            env = functions('self_operating_daemon.py',
                            {'system_resources','resource_tight','resource_tight_for_task_generation'}, self.env(percent))
            resource = env['system_resources']()
            self.assertEqual(resource['disk_percent'], percent)
            self.assertEqual(env['resource_tight_for_task_generation'](resource), blocked)
            self.assertEqual(env['resource_tight'](resource), blocked)

    def test_supply_bounded_review_unknown_growth_remains_available(self):
        env = functions('research_supply_starvation_detector.py', {'_resource_snapshot'}, self.env(85))
        result = env['_resource_snapshot'](HERE)
        self.assertTrue(result['headroom_available'])
        self.assertEqual(result['capacity']['pressure'], 'WARN')
        self.assertEqual(result['capacity']['growth']['status'], 'UNKNOWN')

    def ingest(self, percent, budget=None, raw_override=None):
        events = []
        @contextmanager
        def authority_lock(raw, root):
            events.append('program_lock_enter')
            try:
                yield
            finally:
                events.append('program_lock_exit')
        authority = types.SimpleNamespace(admission_guard=authority_lock)
        raw = {'task_id':'fixture', 'priority':1, 'target_node':'local-01', 'status':'pending'}
        raw.update(raw_override or {})
        env = {'ROOT': HERE, 'json': json, 'now': lambda: 'fixture',
               'latest_status_by_id': lambda: {}, 'normalize_task': lambda raw, *a: dict(raw),
               'sha_obj': lambda value: hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest(),
               'TASKS': HERE/'fixture-tasks.jsonl', 'MANIFEST': HERE/'fixture-manifest.jsonl',
               'v8_submit_command': lambda *a, **kw: events.append('canonical_commit') or {'ok': True},
               'post_write_confirm': lambda ids: [{'task_id':i,'ok':True} for i in ids],
               'append_jsonl': lambda *a: events.append('existing_manifest_write')}
        env = functions('safe_task_ingestion.py', {'ingest_tasks','_ingest_tasks_locked'}, env)
        with patch.dict(sys.modules, {'research_program_controller': authority}), patch.object(
                cap, 'current_policy', side_effect=lambda root, **kw: cap.evaluate(point(percent), **kw)):
            result = env['ingest_tasks']([raw], write_evidence=False, capacity_budget=budget)
        return result, events

    def test_shared_admission_blocks_unbounded_before_canonical_commit(self):
        result, events = self.ingest(85)
        self.assertEqual(result['manifest']['ingested'], [])
        self.assertEqual(result['manifest']['errors'][0]['error'], 'capacity_admission_blocked')
        self.assertNotIn('canonical_commit', events)
        self.assertIn('existing_manifest_write', events)
        self.assertEqual(events[0], 'program_lock_enter')
        self.assertEqual(events[-1], 'program_lock_exit')

    def test_shared_admission_known_100k_under_program_lock(self):
        result, events = self.ingest(85, {'requested_bytes':100*1024, 'requested_inodes':4})
        self.assertEqual(len(result['manifest']['ingested']), 1)
        self.assertEqual(events[1], 'canonical_commit')
        self.assertEqual(events[-1], 'program_lock_exit')

    def test_payload_cannot_self_attest_small_and_zero_budget_rejected(self):
        result, events = self.ingest(85, raw_override={'capacity_budget':{'requested_bytes':100, 'requested_inodes':1}})
        self.assertNotIn('canonical_commit', events)
        result, events = self.ingest(85, {'requested_bytes':0, 'requested_inodes':0})
        self.assertNotIn('canonical_commit', events)

    def test_fresh_shared_guard_blocks_when_initial_daemon_snapshot_was_ok(self):
        env = functions('self_operating_daemon.py', {'system_resources','resource_tight_for_task_generation'}, self.env(84))
        self.assertFalse(env['resource_tight_for_task_generation'](env['system_resources']()))
        _, events = self.ingest(90)
        self.assertNotIn('canonical_commit', events)

    def observer_cli(self, argv, sampler_error=False, env_dry=False):
        tree = ast.parse((HERE/'proposed/observer_candidate_bridge.py').read_text())
        events = []
        env = {'__name__':'__main__', 'json':json, 'sys':sys,
               'os':types.SimpleNamespace(environ={'OBSERVER_BRIDGE_DRY_RUN':'1'} if env_dry else {}),
               'main': lambda: events.append('terminal_absorption_continues') or {'status':'fixture'},
               'project_research_lifecycle_truth':lambda **kw: {'status':'fixture'}}
        env = functions('observer_candidate_bridge.py', {'observer_capacity_snapshot'}, env)
        cli = next(n for n in tree.body if isinstance(n, ast.If) and "__name__" in ast.unparse(n.test))
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(sys, 'argv', ['observer']+argv), patch.object(
                cap, 'record_observer_sample', side_effect=OSError('fixture') if sampler_error else None,
                return_value=cap.evaluate(point())) as writer, patch.object(
                cap, 'current_policy', return_value=cap.evaluate(point())), patch('sys.stdout', new=stdout), patch('sys.stderr', new=stderr):
            exec(compile(ast.Module(body=[cli], type_ignores=[]), '<actual-cli>', 'exec'), env)
        result = json.loads(stdout.getvalue())
        return result, writer.call_count, events, stderr.getvalue()

    def test_observer_sampler_error_does_not_skip_terminal_absorption(self):
        result, calls, events, error = self.observer_cli([], sampler_error=True)
        self.assertEqual(events, ['terminal_absorption_continues'])
        self.assertEqual(result['capacity']['pressure'], 'UNKNOWN')
        self.assertIn('capacity_sampler_failed', error)

    def test_observer_dry_run_does_not_write_history(self):
        for args, env_dry in ((['--dry-run'], False), ([], True)):
            result, calls, events, error = self.observer_cli(args, env_dry=env_dry)
            self.assertEqual(calls, 0)
            self.assertIs(result['capacity']['history_mutation'], False)

    def test_observer_normal_cli_is_one_json_result_with_bounded_capacity(self):
        result, calls, events, error = self.observer_cli([])
        self.assertEqual(calls, 1)
        self.assertLess(len(json.dumps(result['capacity'])), 2048)
        self.assertFalse(error)

    def test_dry_snapshot_preserves_real_history_bytes_and_metadata(self):
        env = functions('observer_candidate_bridge.py', {'observer_capacity_snapshot'}, {'sys':sys})
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'14_ledgers').mkdir()
            history = root/'14_ledgers'/cap.HISTORY_NAME
            history.write_text(json.dumps({'schema':cap.HISTORY_NAME, 'samples':[point()]}))
            before = (history.read_bytes(), history.stat().st_mtime_ns, history.stat().st_ino)
            original_policy = cap.current_policy
            with patch.object(cap, 'current_policy', side_effect=lambda:original_policy(root)), patch.object(
                    cap, 'sample', return_value=point()), patch.object(
                    cap, 'record_observer_sample', side_effect=AssertionError('dry_run_writer_called')):
                result = env['observer_capacity_snapshot'](True)
            self.assertFalse(result['history_mutation'])
            self.assertEqual(before, (history.read_bytes(), history.stat().st_mtime_ns, history.stat().st_ino))
            self.assertEqual(sorted(p.name for p in history.parent.iterdir()), [cap.HISTORY_NAME])

    def test_old_nongoverned_and_mixed_batches_do_not_invoke_program_validator(self):
        env = functions('observer_candidate_bridge.py', {'trusted_program_capacity_budget'}, {'json':json})
        from unittest.mock import Mock
        validator = Mock(side_effect=AssertionError('nongoverned_validator_called'))
        with patch.dict(sys.modules, {'research_program_controller':types.SimpleNamespace(validate_registered_task=validator)}):
            for tasks in ([], [{}], [{'params':None}], [{'task_type':'maintenance'}],
                          [{'params':{'research_program_id':'fixture'}}, {'task_type':'maintenance'}]):
                self.assertIsNone(env['trusted_program_capacity_budget'](tasks))
        validator.assert_not_called()

    def program_budget(self, reject=False, **changes):
        task = {'task_id':'frozen', 'task_type':'freqtrade_min_backtest', 'target_node':'local-01',
                'source_metric':'governed_research_program', 'params':{'research_program_id':'fixture',
                'require_trade_cashflows':True, 'research_only':True}}
        task.update(changes)
        from unittest.mock import Mock
        validator = Mock(side_effect=ValueError('unregistered_producer_claim') if reject else None)
        env = functions('observer_candidate_bridge.py', {'trusted_program_capacity_budget'}, {'json':json})
        with patch.dict(sys.modules, {'research_program_controller':types.SimpleNamespace(validate_registered_task=validator)}):
            budget = env['trusted_program_capacity_budget']([task])
        validator.assert_called_once_with(task)
        return budget

    def test_frozen_program_132_mib_is_heavy_admitted_85_refused_90(self):
        budget = self.program_budget()
        self.assertEqual(budget['requested_bytes'], 132*1024**2)
        for percent, allowed in ((85, True), (90, False)):
            result, events = self.ingest(percent, budget)
            self.assertEqual('canonical_commit' in events, allowed)
            self.assertEqual(result['manifest']['capacity_admission']['work_class'], 'BOUNDED_LARGE')

    def test_program_budget_requires_frozen_validator_and_payload_bound(self):
        with self.assertRaises(ValueError):
            self.program_budget(reject=True)
        with self.assertRaises(ValueError):
            self.program_budget(extra='x'*1024**2)
        with self.assertRaises(ValueError):
            self.program_budget(target_node='local-02')

    def test_actual_small_maintenance_still_admits_at_90_with_recovery_room(self):
        result, events = self.ingest(90, {'requested_bytes':100*1024, 'requested_inodes':4})
        self.assertIn('canonical_commit', events)
        self.assertEqual(result['manifest']['capacity_admission']['work_class'], 'BOUNDED_SMALL')
        self.assertTrue(result['manifest']['capacity_admission']['existing_state_and_returns_preserved'])

    def test_only_scoped_functions_changed(self):
        allowed = {'self_operating_daemon.py': {'system_resources','resource_tight','resource_tight_for_task_generation'},
                   'research_supply_starvation_detector.py': {'_resource_snapshot'},
                   'safe_task_ingestion.py': {'ingest_tasks','_ingest_tasks_locked'},
                   'observer_candidate_bridge.py': {'main','observer_capacity_snapshot','trusted_program_capacity_budget'}}
        for name, changed in allowed.items():
            def untouched(folder):
                t = ast.parse((HERE/folder/name).read_text())
                return {n.name:ast.dump(n) for n in t.body if isinstance(n, ast.FunctionDef) and n.name not in changed}
            self.assertEqual(untouched('live'), untouched('proposed'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
