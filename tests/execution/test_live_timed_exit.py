"""Live recognizes the renderer's fixed holding clock, and nothing that only looks like it.

live_account_v1 gives a live rule member a holding duration only when
signed_duration_hours returns one, so a renderer change that this check stops
recognizing would silently drop the timed exit. Existing tests reach the function
only through sources that fail the signed contract first.
"""
from pathlib import Path
import unittest

from executor.live_timed_exit import signed_duration_hours
from producer import frozen_return_paper_strategy, generated_return_probe as probe
from producer import historical_return_strategy

CLASS = probe.STRATEGY_CLASS
BINDING = dict(parents={'ETH/USDT:USDT': {}}, start='2027-01-01T00:00:00+00:00',
               sample_end='2027-01-01T10:00:00+00:00', paper_end='2027-01-01T20:00:00+00:00')


def rendered(lookback=3, hold=2):
    historical = Path(historical_return_strategy.__file__).read_text()
    paper = Path(frozen_return_paper_strategy.__file__).read_text()
    paper = paper.replace("pair != self._pair", "pair not in self._pairs")
    settings = {"lookback_hours": lookback, "hold_hours": hold, "threshold": .15}
    return probe._source(historical + "\n" + paper, settings, BINDING)


class SignedDurationHours(unittest.TestCase):
    def test_renderer_output_carries_its_holding_hours(self):
        self.assertEqual(signed_duration_hours(rendered(3, 2), CLASS), 2)
        self.assertEqual(signed_duration_hours(rendered(48, 24), CLASS), 24)

    def test_hold_must_be_shorter_than_lookback(self):
        self.assertIsNone(signed_duration_hours(rendered(2, 2), CLASS))
        self.assertIsNone(signed_duration_hours(rendered(2, 3), CLASS))

    def test_changed_exit_clock_is_not_recognized(self):
        source = rendered()
        old = "current_time >= trade.open_date_utc + timedelta(hours=self.hold_hours)"
        self.assertEqual(source.count(old), 1)
        self.assertIsNone(signed_duration_hours(source.replace(old, old.replace(">=", ">")), CLASS))
        reason = '"historical_return_duration"'
        self.assertEqual(source.count(reason), 1)
        self.assertIsNone(signed_duration_hours(source.replace(reason, '"other"'), CLASS))

    def test_override_or_reshaped_class_chain_is_not_recognized(self):
        source = rendered()
        override = ("\n    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):\n"
                    "        return None\n")
        head = f"class {CLASS}(_ForwardClock):\n"
        self.assertEqual(source.count(head), 1)
        self.assertIsNone(signed_duration_hours(source.replace(head, head + override), CLASS))
        forward = "class _ForwardClock(_DelayedReturn):\n"
        self.assertIsNone(signed_duration_hours(source.replace(forward, forward + override), CLASS))
        self.assertIsNone(signed_duration_hours(source.replace(forward, "@staticmethod\n" + forward), CLASS))
        self.assertIsNone(signed_duration_hours(source.replace(head, f"class {CLASS}(_DelayedReturn):\n"), CLASS))
        self.assertIsNone(signed_duration_hours(source + "\n\nclass _ForwardClock:\n    pass\n", CLASS))

    def test_short_capable_or_other_signal_is_not_recognized(self):
        source = rendered()
        self.assertIsNone(signed_duration_hours(source.replace("can_short = False", "can_short = True"), CLASS))
        self.assertIsNone(signed_duration_hours(
            source.replace('signal_kind = "past_return"', 'signal_kind = "other"'), CLASS))
        self.assertIsNone(signed_duration_hours(source, "Missing"))
        self.assertIsNone(signed_duration_hours("class (", CLASS))


if __name__ == '__main__':
    unittest.main()
