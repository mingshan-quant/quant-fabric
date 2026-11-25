from hashlib import sha256
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from producer import generated_history_supply as supply
from producer import freqai_historical_run as history, freqai_research as research


class NativeGeneratedSupply(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / "state").mkdir()
        data = self.root / "market"
        (data / "futures").mkdir(parents=True)
        pins = {}
        for suffix in ("1h-futures", "1h-mark", "1h-funding_rate"):
            market = data/"futures"/f"BTC_USDT_USDT-{suffix}.json.gz"
            market.write_bytes(suffix.encode())
            pins[market.name] = dict(bytes=market.stat().st_size, sha256=sha256(market.read_bytes()).hexdigest())
        source_root = Path(history.__file__).resolve().parents[1]
        names = set(history.SOURCES) - {"producer/freqai_historical_strategy.py",
            "producer/freqai_multi_target_strategy.py", "producer/freqai/QFMultiTargetRegressor.py"} | {
            "producer/historical_return_strategy.py", "producer/research_funding_clock.py"}
        sources = {name: dict(bytes=(source_root/name).stat().st_size,
                              sha256=sha256((source_root/name).read_bytes()).hexdigest()) for name in names}
        funding = self.pin(data / "MANIFEST.json", {"funding": "fixture"})
        identity = dict(strategy=history.RETURN_STRATEGY, pair="BTC/USDT:USDT", timeframe="1h",
                        timerange="20261001-20261015", fee_per_side=.0015, capital=2500, stake_amount=100,
                        public_metadata_sha256="2"*64, data_sha256={name: pin["sha256"] for name,pin in pins.items()},
                        raw_funding_manifest_sha256=funding["sha256"])
        template = self.pin(self.root / "template.json", dict(
            schema="QF_NATIVE_RULE_HISTORY_V1", recipe_identity=identity,
            source_files=sources, raw_funding_manifest=funding,
            datadir=str(data), data_files=pins, warmup_bars=8))
        spec = supply.generator.example_spec()
        spec["decision_delay"] = "1h"
        spec["split"]["windows"][0]["role"] = "development"
        spec["families"][0]["parameter_grid"]["lookback"] = ["6h"]
        spec["data_snapshot"]["sha256"] = history._generated_digest(identity["data_sha256"])
        spec["evaluator"]["sha256"] = history._generated_digest(dict(
            sources=sources, capital=2500, stake_amount=100, public_metadata_sha256="2"*64,
            raw_funding_manifest=funding["sha256"],
            fill_assumption="FREQTRADE_NATIVE_BAR_OPEN_WITH_PER_NOTIONAL_COST"))
        universe = dict(schema="pit_universe/v1", source_kind="historical_events",
                        coverage="complete", events=[dict(symbol="BTCUSDT",
                        exchange="binance_usdm", market="perpetual", quote="USDT",
                        effective_at="2026-09-01T00:00:00Z", known_at="2026-09-01T00:00:00Z",
                        eligible=True)])
        self.request = dict(campaign=self.pin(self.root/"campaign.json", spec),
                            universe=self.pin(self.root/"universe.json", universe),
                            templates={"BTCUSDT": template})
        self.pin(self.root/supply.REQUEST, self.request)
        guard = patch.dict(os.environ, QF_LOCAL_RESEARCH_ONLY="1", QF_NATIVE_TEST_OFFLINE_ONCE="1")
        guard.start()
        self.addCleanup(guard.stop)
        coverage = patch.object(history, "_trend_history_coverage", return_value=None)
        coverage.start()
        self.addCleanup(coverage.stop)

    def pin(self, path, content):
        raw = supply.core.canonical(content) + b"\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return dict(path=str(path), bytes=len(raw), sha256=sha256(raw).hexdigest())

    def test_native_ready_is_durable_and_not_repeated(self):
        with patch.object(research, "_joint_once_loopback"):
            row = supply.refill(self.root)
            selected = research.next_registered_evaluation(self.root)
            self.assertEqual(selected["registration_record_id"], row["record_id"])
            journal = self.root / "records/qfthin_research.jsonl"
            before = journal.read_bytes()
            self.assertIsNone(supply.refill(self.root))
            (self.root/supply.SCAN_STATE).unlink()
            self.assertIsNone(supply.refill(self.root))
            self.assertEqual(journal.read_bytes(), before)

    def test_recovery_reuses_frozen_candidate_after_failed_ready_append(self):
        with patch.object(research, "_joint_once_loopback"):
            with patch.object(research, "append_trial", side_effect=OSError("interrupted")):
                with self.assertRaisesRegex(OSError, "interrupted"):
                    supply.refill(self.root)
            frozen, = list(self.root.glob("records/*/generated/*/plan.json"))
            raw = frozen.read_bytes()
            row = supply.refill(self.root)
            self.assertEqual(frozen.read_bytes(), raw)
            self.assertEqual(row["result"]["state"], "READY")

    def test_mutated_frozen_bars_never_enter_ready(self):
        (self.root/"market/futures/BTC_USDT_USDT-1h-futures.json.gz").write_bytes(b"changed")
        with patch.object(research, "_joint_once_loopback"):
            self.assertIsNone(supply.refill(self.root))
            recorded = supply.core.load(self.root/supply.SCAN_STATE, {})
            self.assertEqual(recorded["last_rejected"]["reason"], "historical_input_changed")
            self.assertIsNone(supply.refill(self.root))
        self.assertFalse((self.root/"records/qfthin_research.jsonl").exists())
        self.assertEqual(supply.core.load(self.root/supply.SCAN_STATE, {}), recorded)

    def test_paused_or_signing_loop_cannot_offer_a_candidate(self):
        with patch.object(research, "_joint_once_loopback"):
            with patch.dict(os.environ, QF_LOCAL_RESEARCH_ONLY="0"):
                self.assertIsNone(supply.refill(self.root))
            self.pin(self.root/"state/research_control.json",
                     dict(schema_version=1, pause_new=True, pause_upload=False))
            self.assertIsNone(supply.refill(self.root))
            self.assertFalse((self.root/"records/qfthin_research.jsonl").exists())
