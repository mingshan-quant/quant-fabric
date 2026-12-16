"""Native registered evaluation releases snapshot readers, not its original slot."""
from contextlib import ExitStack
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO/'core/producer'), str(REPO/'producer')]
import loop as L
import supply_core as S
import consume_feedback as Feedback
import result_delivery as Delivery
from producer import freqai_research as F, freqai_historical_run as History
from producer import paired_backtest as Paired, runtime_context_v1 as R
from qf.runtime.mini.backup_v1 import snapshot_boundary, Refusal


class NativeRegisteredSnapshotScope(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root/'state').mkdir()
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        for target, name, value in (
                (R, 'native_policy', None), (R, 'native_mode', True),
                (R, 'bootstrap_native', None), (R, 'local_pointer', None),
                (R, 'execution_guard', {'ok': True}), (S, 'jobs', []),
                (S, 'state_locked', {}), (S, 'control', {'pause_new': False}),
                (Feedback, 'advance_bar_replay', None),
                (L, 'guardrails', {'ok': True}), (Delivery, '_capacity', False)):
            self.stack.enter_context(patch.object(target, name, return_value=value))
        self.observations = []
        self.stack.enter_context(patch.object(S, 'observe', side_effect=self.observe))
        self.stack.enter_context(patch.object(S, 'observe_changed', side_effect=self.observe))

    def in_thread(self, function):
        result = []
        def run():
            try: result.append((True, function()))
            except BaseException as error: result.append((False, error))
        thread = threading.Thread(target=run, daemon=True)
        thread.start(); thread.join(3)
        self.assertFalse(thread.is_alive(), 'bounded lock probe did not return')
        self.assertTrue(result)
        if not result[0][0]: raise result[0][1]
        return result[0][1]

    def backup_available(self):
        def probe():
            try:
                with snapshot_boundary(self.root, timeout=0): return True
            except Refusal as error:
                self.assertEqual(str(error), 'WAIT_BUSY')
                return False
        return self.in_thread(probe)

    def observe(self, root, **value):
        self.assertFalse(self.backup_available(), 'observation escaped its snapshot fence')
        self.observations.append(value)

    def register(self, name, backend='NATIVE_RULE_BACKTEST'):
        body = dict(schema='QF_NATIVE_RULE_HISTORY_V1', recipe_identity={'case': name})
        if backend == 'PAIRED_COST_BACKTEST':
            body = dict(schema='QF_PAIRED_COST_PLAN_V1', recipe_identity={'case': name}, sources={})
        plan = self.root/(name+'.json')
        plan.write_text(json.dumps(body))
        spec = dict(backend=backend, hypothesis='Synthetic snapshot boundary',
            data_use='SEEN_DEVELOPMENT', source_sha256=F.digest(Path(F.__file__).read_bytes()),
            as_of='2026-11-18T00:00:00Z', ready_at='2026-11-18T00:00:00Z',
            inputs={'plan': dict(path=str(plan), bytes=plan.stat().st_size,
                                sha256=F.digest(plan.read_bytes()))})
        F._offline_spec_key(spec)  # Fail a malformed boundary fixture before starting a resident.
        return F.append_trial(self.root, name, dict(kind=F.OFFLINE_BATCH_KIND,
                                                   state='READY', spec=spec))

    def resident_evaluation(self, backend, module, scope):
        self.register('first', backend); self.register('second', backend)
        stop = threading.Event(); io_seen = threading.Event(); workers = []
        real_worker = L.SideWork
        def worker(*args, **kwargs):
            instance = real_worker(*args, **kwargs)
            workers.append(instance)
            return instance
        def evaluate(root, name, spec):
            stop.set()
            self.assertEqual(Feedback.advance_bar_replay.call_count, 1,
                             'original feedback prefix repeated before evaluation')
            self.assertTrue(io_seen.wait(2), 'original SideWork did not start')
            self.assertTrue(workers[0].thread.is_alive())
            self.assertTrue(self.backup_available(), 'registered callback retains parent SH')
            def second_loop():
                with self.assertRaises(BlockingIOError):
                    with S.lock(self.root/'state/.core-loop.lock', wait=False): pass
            self.in_thread(second_loop)
            journal = self.root/'records/qfthin_research.jsonl'
            before = journal.read_bytes()
            rejected = self.in_thread(lambda: F.run_registered_batch(self.root, ['second']))
            self.assertEqual(rejected['experiments'][0]['state'], 'WAIT_RESEARCH_SLOT')
            self.assertEqual(journal.read_bytes(), before)
            return dict(scope=scope, fits=0)
        with patch.object(L, 'SideWork', side_effect=worker), \
                patch.object(L, 'native_sidework', side_effect=lambda *a: io_seen.set()), \
                patch.object(module, 'execute', side_effect=evaluate) as engine:
            timeout = threading.Timer(10, stop.set)
            timeout.start()
            try: L.native_resident(self.root, signer=object(), opener=lambda: None, stop=stop)
            finally: timeout.cancel()
        self.assertEqual(engine.call_count, 1)
        Feedback.advance_bar_replay.assert_called_once()
        self.assertFalse(workers[0].thread.is_alive())
        result = F._offline_records(self.root, ['first'])[0]['first']['latest']['result']
        self.assertEqual(result['state'], 'DECIDED', result)
        self.assertTrue(self.backup_available())

    def test_history_callback_allows_backup_but_retains_loop_and_research_slot(self):
        self.resident_evaluation('NATIVE_RULE_BACKTEST', History, 'NATIVE_RULE_COST_SCENARIO')

    def test_paired_callback_allows_backup_but_retains_loop_and_research_slot(self):
        self.resident_evaluation('PAIRED_COST_BACKTEST', Paired, 'PAIRED_SUPPLIED_PRICE_COST_SCENARIO')

    def test_recovery_and_feedback_still_precede_registry_without_repeating_prefix(self):
        active = [{}]*96 + [{'status': 'RESEARCHING'}]
        with patch.object(S, 'jobs', return_value=active) as jobs, \
                patch.object(L, 'recover', return_value={'status': 'RESEARCHING'}) as recover, \
                patch.object(F, 'next_registered_evaluation', side_effect=AssertionError('registry ran before recovery')):
            self.assertEqual(L.native_iteration(self.root), 'WAIT_RECOVERY')
        self.assertEqual(jobs.call_count, 1); self.assertEqual(recover.call_count, 1)
        with patch.object(Feedback, 'advance_bar_replay', return_value='PROGRESS') as replay, \
                patch.object(F, 'next_registered_evaluation', side_effect=AssertionError('registry ran before feedback')):
            self.assertEqual(L.native_iteration(self.root), 'PROGRESS')
        self.assertEqual(replay.call_count, 1)
        self.assertTrue(self.backup_available())

    def test_registry_observation_and_old_suffix_keep_short_snapshot_fences(self):
        def no_ready(root, *, observations):
            self.assertTrue(self.backup_available())
            observations.extend(notes)
        def capacity(root):
            self.assertFalse(self.backup_available(), 'old suffix escaped its fence')
            return False
        for notes in ([{'state': 'WAIT_MATURITY'}], []):
            with self.subTest(notes=notes), \
                    patch.object(F, 'next_registered_evaluation', side_effect=no_ready) as registry, \
                    patch.object(Delivery, '_capacity', side_effect=capacity) as suffix:
                self.assertEqual(L.native_iteration(self.root), 'WAIT_RESULT_CAPACITY_POLICY')
            self.assertEqual(registry.call_count, 1); self.assertEqual(suffix.call_count, 1)
            self.assertEqual(self.observations[-1]['nr_evaluation'],
                             {'state': 'NO_READY_EVALUATION', 'bounded_observations': notes})

    def test_exception_releases_fences_and_preserves_resident_wait_logging(self):
        stop = threading.Event()
        original_observe = self.observe
        def observe(root, **value):
            original_observe(root, **value)
            if value.get('action'): stop.set()
        def broken_suffix(root):
            self.assertFalse(self.backup_available())
            raise ValueError('synthetic_suffix_failure')
        with patch.object(F, 'next_registered_evaluation', side_effect=OSError('synthetic_registry_failure')), \
                patch.object(Delivery, '_capacity', side_effect=broken_suffix), \
                patch.object(S, 'observe', side_effect=observe):
            L.native_resident(self.root, research_only=True, stop=stop)
        self.assertEqual(self.observations[0]['nr_evaluation']['state'], 'INCOMPLETE')
        waits = [v for v in self.observations if v.get('action') == 'WAIT_NATIVE_REPAIR']
        self.assertEqual(waits[0]['native_reason'], 'synthetic_suffix_failure')
        self.assertEqual(waits[-1]['next_check_seconds'], 30)
        self.assertTrue(self.backup_available())

    def test_unknown_running_is_not_reclaimed_without_parent_snapshot_reader(self):
        self.register('unknown')
        with patch.object(History, 'execute', side_effect=History.InspectRunning('synthetic_unknown_child')):
            first = F.run_registered_batch(self.root, ['unknown'])
        self.assertEqual(first['experiments'][0]['state'], 'INSPECT_RUNNING_UNKNOWN')
        journal = self.root/'records/qfthin_research.jsonl'
        before = journal.read_bytes()
        with patch.object(F, '_offline_evaluate', side_effect=AssertionError('unknown child reclaimed')):
            self.assertEqual(L.native_iteration(self.root), 'WAIT_RESULT_CAPACITY_POLICY')
        self.assertEqual(journal.read_bytes(), before)
        self.assertTrue(self.backup_available())


if __name__ == '__main__': unittest.main()
