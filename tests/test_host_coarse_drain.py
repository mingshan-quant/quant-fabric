import unittest
from types import SimpleNamespace
from producer.macos_resident_host import drain_coarse_child


class Pit:
    def __init__(self, results, *, owned=True, previous='RUNNING'):
        self.results = iter(results)
        self.calls = 0
        self.saved = []
        self.state = {'pit_archive': {'coarse_blocks': {'status': previous}}}
        self.coarse = SimpleNamespace(child=object() if owned else None, tick=self.tick)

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

    def test_restart_recognizes_persisted_terminal(self):
        pit = Pit([], owned=False, previous='RAN')
        self.assertEqual(drain_coarse_child(pit, 1), 'DRAINED')
        self.assertEqual(pit.calls, 0)


if __name__ == '__main__':
    unittest.main()
