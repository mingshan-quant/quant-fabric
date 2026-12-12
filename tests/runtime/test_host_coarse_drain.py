import unittest
from types import SimpleNamespace
from producer.macos_resident_host import drain_coarse_child, PublicPIT


class Pit:
    def __init__(self, results, *, owned=True, previous='RUNNING'):
        self.results = iter(results)
        self.calls = 0
        self.saved = []
        self.state = {'pit_archive': {'coarse_blocks': {'status': previous}}}
        self.coarse = SimpleNamespace(child=object() if owned else None, fine_child=None, tick=self.tick)
        self.child = None
        self.venue_child = None

    def tick(self, prior, now):
        self.calls += 1
        return next(self.results)

    def save(self, **fields):
        self.saved.append(fields)
        self.state['pit_archive'].update(fields)


class HostDrain(unittest.TestCase):
    def test_running_child_waits_and_preserves_overbudget_observation(self):
        pit = Pit([None, {'status': 'RUNNING', 'over_budget': True}, {'status': 'RAN', 'result_sha256': 'a'*64}])
        self.assertEqual(drain_coarse_child(pit, 1), 'WAIT')
        self.assertEqual(drain_coarse_child(pit, 2), 'WAIT')
        self.assertEqual(drain_coarse_child(pit, 3), 'DRAINED')
        self.assertEqual(pit.calls, 3)
        self.assertEqual(pit.saved[-1]['coarse_blocks']['result_sha256'], 'a'*64)

    def test_failed_original_is_saved_without_starting_successor(self):
        pit = Pit([{'status': 'FAILED', 'exit_code': 1}])
        self.assertEqual(drain_coarse_child(pit, 1), 'DRAINED')
        self.assertEqual(pit.saved[0]['coarse_blocks']['exit_code'], 1)
        self.assertEqual(pit.calls, 1)

    def test_unowned_running_or_busy_child_stays_unknown(self):
        self.assertEqual(drain_coarse_child(Pit([], owned=False), 1), 'UNKNOWN')
        self.assertEqual(drain_coarse_child(Pit([{'status': 'WAIT_RUNNING'}]), 1), 'UNKNOWN')

    def test_live_fine_export_waits_then_reaps_its_receipt(self):
        pit = Pit([], owned=False, previous='RAN')
        class Child:
            done = False
            def poll(self): return 0 if self.done else None
        child = Child()
        pit.coarse.fine_child = child
        def finish(now, **kwargs):
            pit.coarse.fine_child = None
            pit.save(fine_delivery={'state': 'FINE_BOOK_READY'})
        pit.tick_fine_delivery = finish
        self.assertEqual(drain_coarse_child(pit, 1), 'WAIT')
        child.done = True
        self.assertEqual(drain_coarse_child(pit, 2), 'DRAINED')
        self.assertEqual(pit.saved[-1]['fine_delivery']['state'], 'FINE_BOOK_READY')

    def test_unowned_persisted_fine_children_are_unknown_in_both_lanes(self):
        for field in ('fine_delivery', 'fine_closed_delivery'):
            for state in ('FINE_DEVELOPMENT_PLANNING', 'FINE_EXPORT_RUNNING'):
                with self.subTest(field=field, state=state):
                    pit = Pit([], owned=False, previous='RAN')
                    pit.coarse_closed = SimpleNamespace(child=None, fine_child=None)
                    original = {'state': state, 'pid': 61967, 'child_identity': 'original'}
                    pit.state['pit_archive'][field] = original.copy()
                    self.assertEqual(drain_coarse_child(pit, 1), 'UNKNOWN')
                    self.assertEqual(pit.state['pit_archive'][field], original)
                    self.assertEqual(pit.calls, 0)

    def test_missing_closed_lane_does_not_hide_persisted_child(self):
        pit = Pit([], owned=False, previous='RAN')
        pit.state['pit_archive']['fine_closed_delivery'] = {'state': 'FINE_DEVELOPMENT_PLANNING'}
        self.assertEqual(drain_coarse_child(pit, 1), 'UNKNOWN')

    def test_live_collector_waits_and_unknown_receipt_holds(self):
        pit = Pit([], owned=False, previous='RAN')
        pit.state['pit_archive']['phase'] = 'STARTING'
        class Child:
            done = False
            def poll(self): return 0 if self.done else None
        child = Child(); pit.child = child
        def finish(now):
            pit.child = None
            pit.save(phase='UNKNOWN_ORPHANED', unobserved_child=True)
        pit.finish_collector_child = finish
        self.assertEqual(drain_coarse_child(pit, 1), 'WAIT')
        child.done = True
        self.assertEqual(drain_coarse_child(pit, 2), 'UNKNOWN')
        self.assertTrue(pit.saved[-1]['unobserved_child'])

    def test_collector_real_completion_preserves_original_receipt(self):
        pit = PublicPIT.__new__(PublicPIT)
        pit.state = {'pit_archive': {'phase': 'STARTING'}}
        pit.child = SimpleNamespace(poll=lambda: 0, communicate=lambda: (b'', b''))
        calls = []
        pit.result = lambda prior: {'exit_code': 0, 'original': 'same'}
        pit.finish = lambda prior, receipt, now: calls.append((receipt, now))
        self.assertTrue(pit.finish_collector_child(5))
        self.assertIsNone(pit.child)
        self.assertEqual(calls, [({'exit_code': 0, 'original': 'same'}, 5)])

    def test_collector_missing_receipt_is_not_success(self):
        pit = PublicPIT.__new__(PublicPIT)
        pit.state = {'pit_archive': {'phase': 'STARTING'}}
        pit.child = SimpleNamespace(poll=lambda: 0, communicate=lambda: (b'', b''))
        pit.result = lambda prior: None
        saved = []
        pit.save = lambda **kwargs: saved.append(kwargs)
        self.assertTrue(pit.finish_collector_child(5))
        self.assertEqual(saved, [{'phase': 'UNKNOWN_ORPHANED', 'unobserved_child': True}])

    def test_pending_venue_requires_owned_child(self):
        pit = Pit([], owned=False, previous='RAN')
        pit.state['pit_archive']['venue_pending'] = {'fixture': True}
        self.assertEqual(drain_coarse_child(pit, 1), 'UNKNOWN')

    def test_restart_recognizes_persisted_terminal(self):
        pit = Pit([], owned=False, previous='RAN')
        self.assertEqual(drain_coarse_child(pit, 1), 'DRAINED')
        self.assertEqual(pit.calls, 0)


if __name__ == '__main__':
    unittest.main()
