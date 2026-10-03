"""Synthetic pure-function negatives; expected FAIL on immutable r1 logic."""
import copy
from pathlib import Path
import sys
import unittest
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'candidate'))
sys.path.insert(0, str(HERE / 'fixtures'))
from r1_closed_fact_identity import closed_fact_identity

WINDOW = {'timezone': 'Asia/Shanghai', 'start': '2026-10-02T22:00:00+00:00',
          'end': '2026-10-03T22:00:00+00:00', 'interval': '[start,end)'}
def report(facts=None):
    result = {'window': copy.deepcopy(WINDOW), 'changes': [], 'corrections': []}
    if facts is not None:
        result['owner_evidence'] = {'status': 'READ', 'facts': copy.deepcopy(facts)}
    return result
def fact(ident='SYNTHETIC_A', value='HELD'):
    return {'id': ident, 'category': 'adoption', 'scope': 'SYNTHETIC_OFFLINE',
            'status': 'SOURCE_REPORTED', 'value': value, 'event_at': '2026-10-03T20:00:00+00:00',
            'known_at': '2026-10-03T21:00:00+00:00',
            'period': 'CLOSED_WINDOW_SOURCE_REPORTED_FACT',
            'source': {'path': '04_reports/SYNTHETIC.json', 'sha256': '1' * 64}}
class R1Negatives(unittest.TestCase):
    def test_empty_connection_is_not_material_fact_change(self):
        self.assertEqual(closed_fact_identity(report()), closed_fact_identity(report([])))
    def test_index_order_is_not_material_fact_change(self):
        a, b = fact(), fact('SYNTHETIC_B', 'READY')
        self.assertEqual(closed_fact_identity(report([a, b])), closed_fact_identity(report([b, a])))
if __name__ == '__main__':
    unittest.main(verbosity=2)
