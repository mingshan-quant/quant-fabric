import unittest
from unittest.mock import patch
from qf.research.expression import preheat_research_v1 as P


class StartupResearchTest(unittest.TestCase):
    def test_explicit_and_strategy_startup_are_distinct_and_deduplicated(self):
        with patch.object(P, 'required', return_value={'lookback_hours': 168}):
            result = P.recursive_startups_research({'expression': 'fixture'}, strategy_startup=192)
        self.assertEqual(result['requested'], (168, 173, 183, 193))
        self.assertEqual(result['effective'], (168, 173, 183, 192, 193))
        self.assertEqual(result['insufficient_control'], 167)
        self.assertEqual(result['qualification'], 'NOT_GRANTED')
        with patch.object(P, 'required', return_value={'lookback_hours': 25}):
            result = P.recursive_startups_research({'expression': 'fixture'}, strategy_startup=30)
        self.assertEqual(result['effective'], (25, 30, 40, 50))

    def test_strategy_startup_below_required_or_untyped_is_rejected(self):
        with patch.object(P, 'required', return_value={'lookback_hours': 168}):
            for value in (167, None, True, '168'):
                with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'recursive_strategy_startup_insufficient'):
                    P.recursive_startups_research({'expression': 'fixture'}, strategy_startup=value)

if __name__ == '__main__': unittest.main()
