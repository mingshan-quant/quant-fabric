"""Frozen two-arm causal clock, input gaps and existing-queue extension."""
from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "core/producer"), str(ROOT / "tools")]
import continuing_plan as C
import build_research_queue as builder


def profile(arm):
    return json.loads((ROOT / "producer/research_profiles" /
                      ("mark_price_deviation_" + arm + ".json")).read_bytes())


def strategy(arm, marks):
    cfg = C.research_configuration(profile(arm))
    _, param, fast, slow, roi, stop = cfg["coordinates"][0]
    row = dict(param_id=param, ema_fast=fast, ema_slow=slow, minimal_roi=roi, stoploss=stop)
    sdk = ModuleType("freqtrade.strategy")
    sdk.IStrategy = object
    namespace = {}
    with patch.dict(sys.modules, {"freqtrade": ModuleType("freqtrade"), "freqtrade.strategy": sdk}):
        exec(C.research_strategy(row, "Test", cfg), namespace)
    algo = namespace["QFThinTest"]()
    def read(**kwargs):
        assert kwargs == dict(pair="BTC/USDT:USDT", timeframe="1h", candle_type="mark")
        return marks.copy()
    algo.dp = SimpleNamespace(get_pair_dataframe=read)
    return algo


def bars():
    dates = pd.date_range("2025-01-01", periods=250, freq="h", tz="UTC")
    basis = np.sin(np.arange(250) * 2 * np.pi / 11) * 0.001
    basis[240] = 0.02
    closes = 100 * np.exp(basis)
    traded = pd.DataFrame(dict(date=dates, open=100., high=np.maximum(100, closes) * 1.001,
                              low=np.minimum(100, closes) * .999, close=closes, volume=10.))
    # Zero mark volume is normal and must not be treated as an untraded market.
    marks = pd.DataFrame(dict(date=dates, open=100., high=100., low=100., close=100., volume=0.))
    return traded, marks


def signals(algo, traded):
    return algo.populate_entry_trend(algo.populate_indicators(traded.copy(), {"pair": "BTC/USDT:USDT"}), {})


class MarkPriceDeviation(unittest.TestCase):
    def test_same_opportunities_opposite_arms_and_extra_closed_hour(self):
        traded, marks = bars()
        fade = signals(strategy("reversion", marks), traded)
        follow = signals(strategy("continuation", marks), traded)
        pd.testing.assert_series_equal(fade["mark_deviation_event"], follow["mark_deviation_event"])
        self.assertTrue(fade.loc[240, "mark_deviation_event"])
        # The strategy outputs at t+1; the native engine's next-open shift is t+2.
        self.assertEqual(fade.loc[240, ["enter_long", "enter_short"]].tolist(), [0, 0])
        self.assertEqual(fade.loc[241, ["enter_long", "enter_short"]].tolist(), [0, 1])
        self.assertEqual(follow.loc[241, ["enter_long", "enter_short"]].tolist(), [1, 0])
        self.assertEqual(fade.loc[242, ["enter_long", "enter_short"]].tolist(), [0, 0])
        self.assertEqual(strategy("reversion", marks).informative_pairs(),
                         [("BTC/USDT:USDT", "1h", "mark"), ("ETH/USDT:USDT", "1h", "mark")])
        missing_delay = signals(strategy("reversion", marks), traded.drop(index=241))
        self.assertEqual(missing_delay.loc[242, ["enter_long", "enter_short"]].tolist(), [0, 0])
        algo = strategy("reversion", marks)
        trade = SimpleNamespace(open_date_utc=traded.loc[242, "date"])
        self.assertIsNone(algo.custom_exit("BTC/USDT:USDT", trade,
                         trade.open_date_utc + timedelta(hours=1, milliseconds=-1), 100., 0.))
        self.assertEqual(algo.custom_exit("BTC/USDT:USDT", trade,
                         trade.open_date_utc + timedelta(hours=1), 100., 0.), "mark_deviation_horizon")

    def test_prefix_and_future_mutation_leave_past_signals_unchanged(self):
        traded, marks = bars()
        expected = signals(strategy("reversion", marks), traded).iloc[:242]
        truncated = signals(strategy("reversion", marks.iloc[:242]), traded.iloc[:242])
        changed_bars, changed_marks = traded.copy(), marks.copy()
        changed_bars.loc[242:, ["open", "high", "low", "close"]] = 1e6
        changed_marks.loc[242:, "close"] = 1e-6
        changed = signals(strategy("reversion", changed_marks), changed_bars).iloc[:242]
        for actual in (truncated, changed):
            pd.testing.assert_frame_equal(expected, actual)

    def test_missing_duplicate_nonpositive_or_zero_variance_is_not_filled(self):
        traded, marks = bars()
        variants = []
        variants.append((traded, marks.drop(index=210)))
        variants.append((traded, pd.concat([marks, marks.iloc[[210]]], ignore_index=True)))
        for field, value in (("close", 0.), ("close", np.nan)):
            changed = marks.copy();changed.loc[210, field] = value
            variants.append((traded, changed))
        for field, value in (("volume", 0.), ("close", -1.)):
            changed = traded.copy();changed.loc[210, field] = value
            variants.append((changed, marks))
        variants.append((traded.drop(index=210).reset_index(drop=True), marks))
        flat = traded.copy();flat.loc[:239, ["open", "high", "low", "close"]] = 100.
        variants.append((flat, marks))
        for index, (price, mark) in enumerate(variants):
            with self.subTest(index=index):
                result = signals(strategy("reversion", mark), price)
                event = result.loc[result.date == traded.loc[241, "date"], ["enter_long", "enter_short"]]
                self.assertEqual(event.iloc[0].tolist(), [0, 0])

    def test_frozen_profile_rejects_ambiguous_clock_and_preserves_holdout(self):
        cfg = profile("reversion")
        self.assertEqual(cfg["training_interval"], "20250101-20260101")
        self.assertEqual(cfg["reserved_intervals"], ["20260301-20260731"])
        for field, value in (("signal_delay_hours", 0), ("lookback_hours", 240),
                             ("entry_z", float("nan")), ("funding_contract", "HOURLY_FLOOR")):
            changed = deepcopy(cfg);changed["mark_price_deviation"][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "mark_price_deviation"):
                C.research_configuration(changed)

    def test_append_keeps_six_old_recipes_and_restart_cursor(self):
        directory = ROOT / "producer/research_profiles"
        prior = json.loads(builder.build(directory, with_range_compression=True))["profiles"]
        raw = builder.build(directory, with_mark_price_deviation=True)
        bundle = json.loads(raw)
        self.assertEqual(bundle["profiles"][:6], prior)
        self.assertEqual(len(bundle["profiles"]), 8)
        with tempfile.TemporaryDirectory() as name:
            root = Path(name);slot = root / C.NODE_RESEARCH_PATH
            slot.parent.mkdir();slot.write_bytes(raw)
            cursor = prior[-1]
            for expected in bundle["profiles"][6:]:
                for _ in range(2):
                    self.assertEqual(C.next_node_research(root, cursor), expected)
                C.freeze_node_research(root, expected)
                cursor = expected
            self.assertIsNone(C.next_node_research(root, cursor))

    def test_sdk_baseline_cannot_certify_raw_settlement_contract(self):
        cfg = profile("reversion")
        job = dict(research_pair=cfg["pairs"][0], research_config_sha256="a"*64,
                   research_question_sha256="b"*64, research_criteria=cfg["criteria"],
                   research_folds=C.research_folds(cfg), data_sha256={},
                   research_funding_contract=cfg["mark_price_deviation"]["funding_contract"])
        record = dict(research_status="LOCAL_UNSIGNED_COMPLETE", runs=[
            {"metrics": {"trades": 40, "Absolute profit": 10.}} for _ in range(7)])
        fields = C.research_result_fields(record, job)
        self.assertTrue(fields["counts_as_trial"])
        self.assertFalse(fields["counts_as_effective_research"])
        self.assertFalse(fields["economic_candidate_criteria_passed"])
        self.assertEqual(fields["funding_evidence"], "UNKNOWN")
        job.pop("research_funding_contract")
        self.assertTrue(C.research_result_fields(record, job)["economic_candidate_criteria_passed"])

    def test_runner_bypasses_old_arms_and_pins_all_new_stage_sources(self):
        sys.path.insert(0, str(ROOT/'core/runner'))
        import research_item as runner
        import supply_core as supply
        module = ROOT/'producer/research_funding_clock.py'
        original = ['-m','freqtrade','backtesting','--cache','none']
        self.assertIs(runner.observation_command(original, '/unused', {}), original)
        pin = dict(path=str(module), bytes=module.stat().st_size, sha256=supply.file_hash(module),
                   contract={'method':'RAW_MS_FUNDING_EXIT_ENTRY_V1'})
        for command in (original, ['-m','freqtrade','lookahead-analysis'],
                        ['-m','freqtrade','recursive-analysis']):
            actual = runner.observation_command(command, '/unused', {'research_funding_clock':pin})
            self.assertEqual(actual[0], '-c')
            self.assertEqual(actual[2:], command[2:])
        changed = dict(pin, sha256='0'*64)
        with self.assertRaisesRegex(ValueError, 'research_funding_runner_source_changed'):
            runner.observation_command(original, '/unused', {'research_funding_clock':changed})
        for command in (['-m','freqtrade','trade'], ['-m','freqtrade','backtesting','--cache']):
            with self.assertRaisesRegex(ValueError, 'research_funding_runner_contract'):
                runner.observation_command(command, '/unused', {'research_funding_clock':pin})

    def test_raw_funding_and_wallet_observation_share_one_validated_child(self):
        sys.path.insert(0, str(ROOT/'core/runner'))
        import research_item as runner
        import supply_core as supply

        def pin(name):
            path = ROOT/'producer'/name
            return dict(path=str(path), bytes=path.stat().st_size, sha256=supply.file_hash(path))

        funding = dict(pin('research_funding_clock.py'), contract={'method': 'RAW_MS_FUNDING_EXIT_ENTRY_V1'})
        observer = dict(pin('backtest_observation.py'), codec='gzip')
        command = ['-m', 'freqtrade', 'backtesting', '--cache', 'none']
        binding = dict(research_funding_clock=funding, backtest_observation=observer)
        actual = runner.observation_command(command, '/unused', binding)
        self.assertEqual(actual[0], '-c')
        self.assertEqual(actual[2:], command[2:])
        compile(actual[1], '<combined runner>', 'exec')
        self.assertLess(actual[1].index('funding_state=m.install'), actual[1].index('_qf_backtest_observation'))
        self.assertIn("funding_state['restore']()", actual[1])
        explicit = dict(binding, backtest_observation=dict(observer, engine='2026.11'))
        with_engine = runner.observation_command(command, '/unused', explicit)
        self.assertIn('"engine":"2026.11"', with_engine[1])
        self.assertEqual(with_engine[2:], command[2:])
        with self.assertRaisesRegex(ValueError, 'backtest_observer_contract'):
            runner.observation_command(command, '/unused',
                dict(binding, backtest_observation=dict(observer, engine='2027.1')))
        with self.assertRaisesRegex(ValueError, 'backtest_observer_source_changed'):
            runner.observation_command(command, '/unused',
                dict(binding, backtest_observation=dict(observer, sha256='0'*64)))
        with self.assertRaisesRegex(ValueError, 'research_funding_runner_source_changed'):
            runner.observation_command(command, '/unused',
                dict(binding, research_funding_clock=dict(funding, sha256='0'*64)))
        with self.assertRaisesRegex(ValueError, 'backtest_observer_contract'):
            runner.observation_command(['-m', 'freqtrade', 'recursive-analysis'], '/unused', binding)

    def test_worker_result_validator_journal_and_followup_consume_raw_model(self):
        """Real queue/worker/ZIP reader/validator/journal; synthetic engine only."""
        import types
        import zipfile
        import test_r55_native_h9_packaging as receipts
        import test_r55_node_research_config as configured
        import loop as loop
        import supply_core as supply
        import node_runtime_v1 as node
        import input_versions as inputs
        import research_item as runner
        import result_delivery as delivery
        from qf.research import runtime_context_v1 as runtime

        cfg = profile("reversion")
        # The reusable original-receipt fixture anchors ETH first.
        cfg["pairs"] = cfg["execution_pairs"] = ["ETH/USDT:USDT", "BTC/USDT:USDT"]
        case = receipts.ConfiguredPackaging("test_configured_real_queue_to_signed_package_and_unique_intake")
        original_setup = configured.ConfiguredQueue.setUp
        original_publish = inputs.publish
        def publish_original_pages(root, plan, receipt):
            receipt = deepcopy(receipt);sources = {}
            stage = inputs.stage_path(root, plan)
            for name in inputs.input_names(plan):
                if not name.endswith("-funding_rate.json"):
                    continue
                symbol = name.split("_")[0] + "USDT"
                rows = json.loads((stage / "futures" / name).read_bytes())
                page = [{"symbol": symbol, "fundingTime": row[0], "fundingRate": str(row[1]),
                         "markPrice": "100"} for row in rows]
                relative = "public-funding/" + symbol + "/" + str(rows[0][0]) + ".json"
                path = stage / relative;supply.exclusive(path, supply.canonical(page))
                sources[name] = dict(verified_original_events=True, rows=len(rows), pages=[
                    dict(path=relative, bytes=path.stat().st_size, sha256=supply.file_hash(path), rows=len(rows))])
            receipt["funding_completion"] = sources
            return original_publish(root, plan, receipt)
        def setup_schema2(self_case):
            original_setup(self_case)
            # The shared legacy fixture predates schema-2 parent identity.
            prior = supply.jobs(self_case.root)[-1]
            path = self_case.root / "items" / prior["item"] / "result.json"
            value = dict(supply.load(path), candidate_hash=prior["candidate_hash"])
            supply.atomic(path, value)
            supply.update_job(self_case.root, prior["candidate_hash"], result_sha256=supply.file_hash(path))
        current_input = runtime._fresh_input
        def original_input(context, **kwargs):
            return current_input(context, settled_original_funding=True)

        with patch.object(runtime, "_fresh_input", side_effect=original_input), \
             patch.object(configured, "configuration", return_value=cfg), \
             patch.object(configured.ConfiguredQueue, "setUp", setup_schema2), \
             patch.object(inputs, "publish", side_effect=publish_original_pages):
            case.setUp()
        self.addCleanup(case.doCleanups)
        original_engine = case.engine

        def joint_engine(self_case, argv, tag, item_dir, **kwargs):
            command = runner.observation_command(argv, item_dir, runner.INPUT_BINDING)
            self.assertEqual(command[:1], ["-c"])
            self.assertIn("research_funding_clock", command[1])
            self.assertEqual(command[2:], argv[2:])
            result = original_engine(argv, tag, item_dir, **kwargs)
            if tag in ("lookahead", "recursive"):
                return result
            cfg = supply.load(Path(argv[argv.index("--config") + 1]))
            archive = Path(result["artifacts"][0]["path"])
            with zipfile.ZipFile(archive) as incoming:
                members = {name: incoming.read(name) for name in incoming.namelist()}
            report = json.loads(members["report.json"])
            values = report["strategy"]["QFThin" + case.job["param_id"]]
            values["pairlist"] = cfg["exchange"]["pair_whitelist"]
            values["starting_balance"] = cfg["dry_run_wallet"]
            values["final_balance"] = cfg["dry_run_wallet"] + values["profit_total_abs"]
            values["profit_total"] = values["profit_total_abs"] / cfg["dry_run_wallet"]
            for trade in values["trades"]:
                trade["stake_amount"] = cfg["stake_amount"]
            members["report.json"] = supply.canonical(report)
            with zipfile.ZipFile(archive, "w") as outgoing:
                for name, raw in members.items():
                    outgoing.writestr(name, raw)
            result["artifacts"][0].update(bytes=archive.stat().st_size, sha256=supply.file_hash(archive))
            path = Path(item_dir) / (tag + ".execution.json")
            receipt = supply.load(path);receipt["result"] = result;supply.atomic(path, receipt)
            return result

        case.engine = types.MethodType(joint_engine, case)
        with case.scope():
            with self.assertRaisesRegex(ValueError, "research_parent_unsettled"):
                runtime.native_active_plan(case.root, supply.state_locked(case.root))
            with patch.object(runtime, "_fresh_input", side_effect=original_input):
                self.assertEqual(node._inside_worker(case.root, case.job["item"]), 0)
                validated = node.validate_local_result(case.root, case.job)
                completed = loop.finish_research(case.root, case.job, 0)
            self.assertEqual(validated["funding_evidence"], "UNKNOWN")
            self.assertEqual(validated["research_funding_execution"], "SIMULATED_RAW_SETTLEMENT_MODEL")
            self.assertEqual(validated["formal_qualification"], "NOT_EVALUATED")
            self.assertTrue(validated["counts_as_effective_research"])
            self.assertEqual(completed["status"], "LOCAL_RESULT_READY")
            rows = [r for r in supply.journal_rows(case.root / "records/qfthin_research.jsonl")
                    if r.get("item") == case.job["item"] and r.get("classification") == "RESEARCH_ITEM"]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["economic_evidence"], "NOT_FORMALLY_EVALUATED")
            decision = C.research_followup(case.root, supply.state_locked(case.root), case.job["local_plan_id"])
            self.assertEqual(decision["reason"], "UNQUALIFIED_DEVELOPMENT_RESULT")
            self.assertEqual(decision["parent_result_sha256"], completed["result_sha256"])
            C.validate_research_followup(case.root, supply.state_locked(case.root), decision)
            state = supply.state_locked(case.root)
            pointer = runtime.local_pointer(state)
            plan_path = case.root / pointer["manifest"]
            plan_bytes = plan_path.read_bytes()
            plan = runtime.native_active_plan(case.root, state)
            self.assertEqual(plan["plan_id"], case.job["local_plan_id"])
            self.assertEqual(plan_path.read_bytes(), plan_bytes)

            context = runtime.local_context(case.root, case.job["input_version"])
            new_input, _ = current_input(context)
            self.assertNotEqual(new_input["research_funding"]["model_sha256"],
                                plan["identity"]["research_funding"]["model_sha256"])

            path = case.item / "result.json"
            original = path.read_bytes()
            result = json.loads(original)
            queued = delivery.queue(case.root, case.job["item"], case.job["param_id"], result, "TEST")
            self.assertEqual(queued, delivery.queue(
                case.root, case.job["item"], case.job["param_id"], result, "TEST"))
            self.assertEqual(queued["result"]["result_file_sha256"], completed["result_sha256"])

            registration = runtime.preregister_fresh(case.root, case.job["input_version"])
            self.assertTrue(registration["state"].startswith("WAIT_"))
            after = supply.state_locked(case.root)
            self.assertEqual(runtime.local_pointer(after), pointer)
            self.assertEqual(after["supply"]["jobs"], state["supply"]["jobs"])

            changed = json.loads(original);changed["funding_evidence"] = "RAW_SETTLEMENT_REPLAY_REQUIRED"
            supply.atomic(path, changed)
            with self.assertRaisesRegex(ValueError, "research_parent_result_changed"):
                runtime.native_active_plan(case.root, state)
            with patch.object(runtime, "_fresh_input", side_effect=original_input), \
                 self.assertRaisesRegex(ValueError, "local_result_scope"):
                node.validate_local_result(case.root, completed)
            path.write_bytes(original)


if __name__ == "__main__":
    unittest.main()
