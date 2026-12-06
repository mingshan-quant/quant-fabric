"""One Host slot for existing and closed-day source queues."""
import unittest
from producer import macos_resident_host as H


class Lane:
    def __init__(self, name):
        self.name = name
        self.child = self.fine_child = None
        self.calls = []
        self.identity = name
        self.allowed = True

    def tick(self, prior, now):
        self.calls.append(('coarse', prior.get('status')))
        if prior.get('status') == 'RUNNING':
            return None
        if not self.allowed:
            return {'status': 'WAIT_CONTROL'}
        self.child = object()
        return {'status': 'RUNNING'}

    def observe_fine_child(self, prior):
        return 'IDENTITY_UNKNOWN'

    def tick_fine(self, prior, now, hints=()):
        self.calls.append(('fine', prior.get('state')))
        return None


class SharedSchedulerTest(unittest.TestCase):
    def setUp(self):
        self.pit = H.PublicPIT.__new__(H.PublicPIT)
        self.pit.state = {'pit_archive': {}}
        self.pit.policy = {'interval_seconds': 60}
        self.pit.coarse, self.pit.coarse_closed = Lane('legacy'), Lane('closed')
        self.pit.save = lambda **kw: self.pit.state['pit_archive'].update(kw)

    def test_one_slot_and_fair_next_coarse(self):
        self.pit.tick_shared_coarse(100)
        self.assertIsNotNone(self.pit.coarse.child)
        self.assertIsNone(self.pit.coarse_closed.child)
        self.pit.tick_shared_coarse(101)
        self.assertEqual(self.pit.coarse_closed.calls, [])
        self.pit.coarse.child = None
        self.pit.save(coarse_blocks={'status': 'RAN'})
        self.pit.tick_shared_coarse(102)
        self.assertIsNotNone(self.pit.coarse_closed.child)
        self.assertIsNone(self.pit.coarse.child)

    def test_unknown_original_child_never_starts_other_lane(self):
        self.pit.save(coarse_blocks={'status': 'RUNNING', 'pid': 123})
        self.pit.tick_shared_coarse(100)
        self.assertEqual(self.pit.coarse_closed.calls, [])
        self.assertIsNone(self.pit.coarse_closed.child)

    def test_unknown_fine_child_is_not_replayed(self):
        self.pit.save(fine_closed_delivery={'state': 'FINE_EXPORT_RUNNING', 'pid': 123})
        self.pit.tick_shared_coarse(100)
        self.assertEqual(self.pit.coarse.calls, [])
        self.assertEqual(self.pit.state['pit_archive']['shared_coarse_status']['state'], 'UNKNOWN_FINE_CHILD')

    def test_detects_two_live_children(self):
        self.pit.coarse.child = object()
        self.pit.coarse_closed.child = object()
        with self.assertRaisesRegex(ValueError, 'shared_coarse_multiple_children'):
            self.pit.tick_shared_coarse(100)
        self.pit.coarse_closed.child = None
        self.pit.coarse.fine_child = object()
        with self.assertRaisesRegex(ValueError, 'shared_coarse_multiple_children'):
            self.pit.tick_shared_coarse(100)

    def test_paused_does_not_dispatch(self):
        self.pit.coarse.allowed = self.pit.coarse_closed.allowed = False
        self.pit.tick_shared_coarse(100)
        self.assertIsNone(self.pit.coarse.child)
        self.assertIsNone(self.pit.coarse_closed.child)


if __name__ == '__main__':
    unittest.main()
