"""Offline #1167 observation replay with a synthetic SDK and no exchange."""
from contextvars import ContextVar
from datetime import datetime, timezone
import importlib.util
import io
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "AGENTS.md").is_file())
SCRIPT = next(ROOT / d / "freqtrade_bootstrap.py" for d in ("qf/execution", "executor")
              if (ROOT / d / "freqtrade_bootstrap.py").exists())
PAIR = "FIXTURE/USDT:USDT"


class Candle(datetime):
    def to_pydatetime(self):
        return self


class Observation(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("observation_fixture", SCRIPT)
        self.boot = boot = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(boot)
        directory = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.log = directory / "freqtrade.log"
        boot.FREQTRADE_LOG = str(self.log)
        self.sink = RotatingFileHandler(self.log, maxBytes=8192, backupCount=1, encoding="utf-8")
        self.addCleanup(self.sink.close)
        self.logger = logging.Logger("fixture")
        self.logger.handlers = [self.sink]
        self.enterContext(patch.object(boot.logging, "getLogger", return_value=self.logger))
        self.enterContext(patch("sys.stderr", new=io.StringIO()))
        self.heartbeats, self.calls = [], []
        self.row = dict(date=Candle(2026, 1, 1, tzinfo=timezone.utc), enter_long=1, enter_short=0)
        self.original = Mock(return_value="original")
        owner = self

        class Bot:
            def process(self):
                owner.calls.append("process")
                return owner.original(self)

            def execute_entry(self, *args, **kwargs):
                owner.calls.append("entry")
                raise TimeoutError("unknown synthetic result")

            def execute_trade_exit(self, *args):
                raise AssertionError

            def get_valid_enter_price_and_stake(self, *args):
                raise AssertionError

        class Exchange:
            def create_order(self, pair, ordertype, side, amount, rate, leverage,
                             time_in_force, reduceOnly, initial_order):
                raise AssertionError("no orders in the observation fixture")

        self.bot = Bot()
        self.bot.exchange = Exchange()
        self.bot.strategy = NS(timeframe="1m", order_types={"entry": "market"})
        self.bot.dataprovider = NS(get_analyzed_dataframe=lambda *_: (NS(empty=False, iloc=[self.row]), None))
        self.bot._qf_live_wire = NS(recover=lambda *_: False)
        self.guard = NS(allow=lambda: (True, "PASS"), context=ContextVar("ctx", default=None),
                        commission_quote_for=lambda *_: None)
        plan = dict(phase="REQUESTED", body=dict(
            order_plan=dict(ordertype="market", amount="1", notional="2", fee_rate="0"),
            position_plan=dict(leverage="1")))
        self.ordinary = NS(account=None, expire_precreate=lambda: None, frozen_request=lambda *_: plan,
                           begin_entry=Mock(return_value=(True, "fixture", "request")),
                           finish_entry=Mock())
        policy = NS(is_dynamic=lambda _: True, frozen_stake=None, native_plan=None)
        self.enterContext(patch.dict(sys.modules, {
            "executor": NS(position_policy=policy), "executor.position_policy": policy,
            "freqtrade": NS(), "freqtrade.freqtradebot": NS(FreqtradeBot=Bot),
            "freqtrade.exchange": NS(Exchange=Exchange, timeframe_to_seconds=lambda _: 60),
            "freqtrade.enums": NS(State=NS(RUNNING="RUNNING", PAUSED="PAUSED")),
            "freqtrade.exceptions": NS(DependencyException=RuntimeError),
        }))
        self.real_atomic = boot.atomic
        boot.verify_engine_runtime = lambda _: None
        boot.process_start_ticks = lambda: 123
        boot.atomic = self.store
        boot.install_hooks(dict(mode="LIVE", run_id="synthetic", pairs=[PAIR]), self.guard,
                           ordinary=self.ordinary)

    def store(self, path, value):
        self.calls.append(path.name)
        if path.name == "guardian_heartbeat.json":
            self.heartbeats.append(json.loads(json.dumps(value)))

    def records(self):
        return [json.loads(line.split("qf_entry_observation ", 1)[1])
                for line in self.log.read_text().splitlines()]

    def check_recovery(self, reason):
        self.logger.handlers = [self.sink]
        self.assertEqual(self.bot.process(), "original")
        self.assertEqual(self.bot.process(), "original")
        self.assertEqual(len(self.records()), 1)
        record = self.records()[0]
        self.assertEqual((record["kind"], record["enter_long"]), ("ANALYSIS", 1))
        gap = self.heartbeats[-2]["entry_observation_gaps"]
        self.assertEqual(gap["last_reason"], reason)
        self.assertEqual(record["prior_observation_gaps"], gap)
        self.assertNotIn("entry_observation_gaps", self.heartbeats[-1])
        self.assertEqual(sys.stderr.getvalue(), "")
        self.assertEqual(self.calls, ["process", "guardian_heartbeat.json"] * 3)
        self.ordinary.begin_entry.assert_not_called()

    def test_missing_receiver_then_same_signal(self):
        self.logger.handlers = []
        self.assertEqual(self.bot.process(), "original")
        self.assertEqual(self.records(), [])
        self.check_recovery("NO_RECEIVER")

    def test_filtered_then_same_signal(self):
        def deny(record):
            return False
        self.sink.addFilter(deny)
        self.bot.process()
        self.sink.removeFilter(deny)
        self.assertEqual(self.records(), [])
        self.check_recovery("FILTERED")

    def test_handler_busy_does_not_wait(self):
        lock = Mock()
        lock.acquire.return_value = False
        with patch.object(self.sink, "lock", lock):
            self.assertEqual(self.bot.process(), "original")
        lock.acquire.assert_called_once_with(False)
        lock.release.assert_not_called()
        self.check_recovery("BUSY")

    def test_post_write_failure_keeps_one_logical_analysis_key(self):
        def failed_flush():
            self.sink.stream.flush()
            raise OSError("injected after bytes became visible")

        with patch.object(self.sink, "flush", side_effect=failed_flush):
            self.assertEqual(self.bot.process(), "original")
        self.assertEqual(len(self.records()), 1)
        self.bot.process()
        self.bot.process()
        before, after = self.records()
        self.assertEqual(before["analysis_key"], after["analysis_key"])
        self.assertEqual(after["prior_observation_gaps"]["last_reason"], "WRITE_UNKNOWN")
        self.row["enter_short"] = 1
        self.bot.process()
        self.assertNotEqual(self.records()[-1]["analysis_key"], before["analysis_key"])
        self.ordinary.begin_entry.assert_not_called()
        self.assertEqual(sys.stderr.getvalue(), "")

    def test_unknown_callback_is_not_replayed_by_observer(self):
        self.logger.handlers = []
        self.original.side_effect = lambda bot: bot.execute_entry(PAIR, 2, price=2)
        with self.assertRaisesRegex(TimeoutError, "unknown synthetic result"):
            self.bot.process()
        self.original.side_effect = None
        self.logger.handlers = [self.sink]
        self.bot.process()
        self.bot.process()
        self.assertEqual(self.calls.count("entry"), 1)
        self.ordinary.begin_entry.assert_called_once()
        self.ordinary.finish_entry.assert_called_once_with("request")
        self.assertIsNone(self.guard.context.get())
        self.assertEqual([row["kind"] for row in self.records()], ["ANALYSIS"])
        self.assertEqual(self.heartbeats[-2]["entry_observation_gaps"]["CALLBACK"], 1)
        self.assertEqual(self.records()[0]["prior_observation_gaps"]["CALLBACK"], 1)

    def test_full_write_and_flush_are_both_required(self):
        with patch.object(self.sink.stream, "write", return_value=1):
            self.bot.process()
        self.check_recovery("WRITE_UNKNOWN")

    def test_unknown_after_callback_write_does_not_repeat_trade_or_callback(self):
        def failed_flush():
            self.sink.stream.flush()
            raise OSError("synthetic flush failure")

        self.original.side_effect = lambda bot: bot.execute_entry(PAIR, 2, price=2)
        with patch.object(self.sink, "flush", side_effect=failed_flush):
            with self.assertRaisesRegex(TimeoutError, "unknown synthetic result"):
                self.bot.process()
        self.original.side_effect = None
        self.bot.process()
        self.bot.process()
        self.ordinary.begin_entry.assert_called_once()
        self.assertEqual(self.calls.count("entry"), 1)
        callback, analysis = self.records()
        self.assertEqual((callback["kind"], callback["outcome"]), ("CALLBACK", "ORIGINAL_ENTRY_ERROR"))
        self.assertEqual(analysis["kind"], "ANALYSIS")
        self.assertEqual(analysis["prior_observation_gaps"]["last_reason"], "WRITE_UNKNOWN")
        self.assertNotIn("synthetic flush failure", self.log.read_text())
        self.assertEqual(sys.stderr.getvalue(), "")

    def test_inline_source_without_file_and_healthy_dedup(self):
        del self.boot.__file__
        self.bot.process()
        self.bot.process()
        self.assertEqual([r["kind"] for r in self.records()], ["ANALYSIS"])
        self.assertNotIn("entry_observation_gaps", self.heartbeats[-1])

    def test_format_that_removes_the_observation_does_not_ack(self):
        self.sink.setFormatter(logging.Formatter("%(name)s"))
        self.bot.process()
        self.sink.setFormatter(None)
        self.check_recovery("FILTERED")

    def test_sampling_runs_after_decision_and_heartbeat(self):
        # Virtual time only: an expensive sink cannot affect the completed
        # decision or its heartbeat. This does not bound real disk latency.
        timeline = []
        def decide(bot):
            timeline.append(("decision", 59999))
            return "at-boundary"

        def persist(path, value):
            timeline.append((path.name, timeline[-1][1]))

        def slow_filter(record):
            timeline.append(("filter", timeline[-1][1] + 5000))
            return False

        self.original.side_effect = decide
        self.boot.atomic = persist
        self.sink.addFilter(slow_filter)
        self.assertEqual(self.bot.process(), "at-boundary")
        self.assertEqual(timeline, [("decision", 59999), ("guardian_heartbeat.json", 59999),
                                    ("filter", 64999)])
        self.original.assert_called_once_with(self.bot)

    def test_previous_gap_does_not_push_heartbeat_over_reader_limit(self):
        path = self.log.parent / "guardian_heartbeat.json"
        original = {"at": "x" * 16360}
        self.real_atomic(path, dict(original, entry_observation_gaps={"CALLBACK": 3}))
        self.assertEqual(json.loads(path.read_bytes()), original)
        self.assertLessEqual(path.stat().st_size, 16384)


if __name__ == "__main__":
    unittest.main()
