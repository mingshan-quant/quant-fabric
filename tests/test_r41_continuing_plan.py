"""Finite continuing plans: synthetic local inputs only, no production adoption."""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
PRODUCER = (ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer'
sys.path.insert(0, str(PRODUCER))
# Explicit reviewed helper source for the CI -I per-file entry point.
sys.path.insert(1, str(ROOT / "producer"))
import continuing_plan as C
import historical_research_v1 as H
import input_versions as I
import supply_core as S
import pack_new as P


class ContinuingPlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for name in ("freeze/history", "config", "data/original/futures", "strategies", "items", "records"):
            (self.root / name).mkdir(parents=True)
        self.cfg = {"datadir": str(self.root / "data/original"), "timeframe": "1h", "trading_mode": "futures",
                    "fee": 0.0005, "exchange": {"pair_whitelist": [H.PAIRS[0]]}}
        self.rules = {"ranges": {"in_sample": H.IS_RANGE, "out_of_sample_reserved": H.OLD_OOS},
            "engine": {"version_expected": "2026.9"},
            "params": {"consumption": "KEEP -> same param promoted to reserved out-of-sample"},
            "costs": {"fee_declared": 0.0005, "funding_rate": "application UNKNOWN"},
            "keep_rules": {"min_trades": 20, "min_profit_factor": 1.05}}
        S.atomic(self.root / "config/qfthin_bt.json", self.cfg)
        S.atomic(self.root / "freeze/rules.json", self.rules)
        S.atomic(self.root / "freeze/freeze_manifest.json", {"variants": [H.frozen_row(f) for f in H.FAMILIES]})
        for name in S.DATA_NAMES:
            (self.root / "data/original/futures" / name).write_bytes(b"[[1,2,3,4,5,6]]\n")
        identity = {"request": {"authority": {"kind": "R41_CONTINUING_OWNER", "source_sha256": C.OWNER_SOURCE_SHA256}}}
        old_id = S.digest(identity)
        old_manifest = {"version": old_id, "identity": identity}
        path = self.root / "freeze/history" / (old_id + ".json")
        S.atomic(path, old_manifest)
        self.state = {"supply": {"version": S.VERSION, "jobs": [], "last_batch": None},
            "historical_research": {"version": old_id, "enabled": True, "manifest_sha256": S.file_hash(path),
                "cumulative_search_count": 63, "old_record_count": 84}}

    def options(self):
        with S.lock(self.root / "state/.core-write.lock"):
            return C.options(self.root, self.state)

    def attempt(self, spec, status="PACKAGED"):
        # Same strategy rendering and lineage that Main's S.replenish publishes.
        param = spec["legacy_param_id"]
        raw = S.render(spec["row"], param).encode()
        (self.root / ("strategies/qfthin_" + param.lower() + ".py")).write_bytes(raw)
        job = {"item": str(len(self.state["supply"]["jobs"]) + 1), "param_id": param,
            "stage": "IS", "timerange": H.IS_RANGE, "status": status,
            "candidate_hash": S.digest({"spec": spec, "source": S.digest(raw)}),
            "strategy_sha256": S.digest(raw), "data_sha256": S.data_identity(self.root, self.rules),
            "config_sha256": S.file_hash(self.root / "config/qfthin_bt.json"),
            "evaluation_sha256": S.digest(self.rules),
            **{k: spec[k] for k in C.LINEAGE_FIELDS}}
        self.state["supply"]["jobs"].append(job)
        return job

    def test_no_existing_continuing_authority_preserves_legacy_callers(self):
        self.state.pop("historical_research")
        with patch.object(C, "_basis", side_effect=AssertionError("must not read new basis")):
            self.assertEqual(self.options(), ([], {}, {}))
        self.assertNotIn("continuing_research", self.state)

    def test_wrong_owner_source_and_changed_original_provenance(self):
        active = self.state["historical_research"]
        path = self.root / "freeze/history" / (active["version"] + ".json")
        identity = {"request": {"authority": {"kind": "R41_CONTINUING_OWNER", "source_sha256": "0" * 64}}}
        version = S.digest(identity)
        bad = self.root / "freeze/history" / (version + ".json")
        S.atomic(bad, {"version": version, "identity": identity})
        active.update(version=version, manifest_sha256=S.file_hash(bad))
        self.assertEqual(self.options(), ([], {}, {}))
        bad.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "owner_provenance_changed"):
            self.options()
        self.assertTrue(path.exists())

    def test_first_twelve_real_semantics_round_robin_and_actual_bindings(self):
        specs, rules, sources = self.options()
        self.assertEqual(len(specs), 12)
        self.assertEqual([s["family"] for s in specs], list(H.FAMILIES) * 4)
        self.assertEqual(len({s["mechanism_semantic_sha256"] for s in specs}), 12)
        self.assertEqual(rules, self.rules)
        self.assertEqual(C.LINEAGE_FIELDS, ("continuing_plan_id", "research_purpose", "mechanism_semantic_sha256"))
        for spec in specs:
            self.assertEqual(H.mechanism_semantic_hash(S.render(spec["row"], "AnyAlias")), spec["mechanism_semantic_sha256"])
            self.assertEqual(spec["research_purpose"], "DEVELOPMENT_ONLY")
            self.assertEqual((spec["stage"], spec["timerange"]), ("IS", H.IS_RANGE))
            self.assertNotIn("historical_version", spec)
            self.assertNotIn("input_version", spec)
        pointer = self.state["continuing_research"]
        plan = S.load(self.root / "freeze/continuing" / (pointer["plan_id"] + ".json"))
        self.assertEqual(plan["identity"]["basis"]["data_sha256"], S.data_identity(self.root, self.rules))
        self.assertEqual(plan["identity"]["basis"]["config_sha256"], S.file_hash(self.root / "config/qfthin_bt.json"))
        self.assertEqual(plan["identity"]["basis"]["evaluation_sha256"], S.digest(self.rules))
        self.assertEqual(plan["identity"]["formal_qualification"], "NOT_EVALUATED")
        self.assertFalse(plan["identity"]["new_forward_evidence"])
        self.assertEqual(sources["continuing_plan_manifest"], pointer["manifest_sha256"])
        self.assertNotIn("expires_at", plan["identity"])

    def test_replay_is_same_plan_and_lost_pointer_freeze_is_recoverable(self):
        initial = copy.deepcopy(self.state)
        first = self.options()
        pointer = copy.deepcopy(self.state["continuing_research"])
        self.assertEqual(first, self.options())
        self.state = initial  # Simulate crash after exclusive manifest, before original intent persists pointer.
        self.assertEqual(first, self.options())
        self.assertEqual(pointer, self.state["continuing_research"])
        self.assertEqual(len(list((self.root / "freeze/continuing").glob("*.json"))), 1)

    def test_two_exhaustions_make_next_finite_plans_without_old_charge_reset(self):
        old_raw = S.render(H.frozen_row("trend"), "Old").encode()
        (self.root / "strategies/qfthin_old.py").write_bytes(old_raw)
        old_job = {"item": "90", "param_id": "Old", "stage": "HISTORICAL_IS", "timerange": H.IS_RANGE,
            "candidate_hash": "f" * 64, "strategy_sha256": S.digest(old_raw), "status": "WAIT_HISTORY_BUDGET",
            "historical_version": self.state["historical_research"]["version"],
            "history_stage_charges": {"main": {"cpu_seconds": 7200, "wall_seconds": 100}},
            "history_wait": {"reason": "HISTORY_BUDGET_EXHAUSTED"}}
        self.state["supply"]["jobs"].append(copy.deepcopy(old_job))
        old_active = copy.deepcopy(self.state["historical_research"])
        seen, parents = set(), []
        for _ in range(3):
            specs, _, _ = self.options()
            self.assertEqual(len(specs), 12)
            parents.append(specs[0]["continuing_plan_id"])
            self.assertFalse(seen & {s["mechanism_semantic_sha256"] for s in specs})
            seen.update(s["mechanism_semantic_sha256"] for s in specs)
            for spec in specs:
                self.attempt(spec)
        self.assertEqual(len(seen), 36)
        self.assertEqual(len(set(parents)), 3)
        self.assertEqual(self.state["continuing_research"]["closed_plan_count"], 2)
        self.assertEqual(self.state["supply"]["jobs"][0], old_job)
        self.assertEqual(self.state["historical_research"], old_active)
        last = S.load(self.root / "freeze/continuing" / (parents[-1] + ".json"))
        self.assertEqual(last["identity"]["parent_plan"], parents[-2])

    def test_actual_replenish_intents_cross_two_plan_exhaustions_and_keep_lineage(self):
        import history_runtime as history
        S.save_state(self.root, self.state)
        seen, plan_ids = set(), set()
        with patch.object(S, "catalogue", return_value=([], self.rules, {})), \
                patch.object(history, "replenish_locked", return_value=[]):
            for _ in range(9):
                jobs = S.replenish(self.root)
                self.assertEqual(len(jobs), 3)
                for job in jobs:
                    self.assertNotIn(job["mechanism_semantic_sha256"], seen)
                    seen.add(job["mechanism_semantic_sha256"])
                    plan_ids.add(job["continuing_plan_id"])
                    self.assertEqual(job["research_purpose"], "DEVELOPMENT_ONLY")
                    self.assertNotIn("historical_version", job)
                    source = self.root / ("strategies/qfthin_" + job["param_id"].lower() + ".py")
                    self.assertEqual(H.mechanism_semantic_hash(source.read_text()), job["mechanism_semantic_sha256"])
                    S.update_job(self.root, job["candidate_hash"], status="PACKAGED")
        actual = S.load(self.root / "state/continuation.json")
        self.assertEqual(len(seen), 27)
        self.assertEqual(len(plan_ids), 3)
        self.assertEqual(actual["continuing_research"]["closed_plan_count"], 2)
        self.assertNotIn("pending_batch", actual["supply"])
        self.assertEqual(actual["historical_research"], self.state["historical_research"])
        self.assertEqual(len(list((self.root / "freeze").glob("batch*.json"))), 9)

    def test_alias_and_warmup_only_prior_source_are_not_new(self):
        spec = self.options()[0][0]
        semantic = spec["mechanism_semantic_sha256"]
        self.state.pop("continuing_research")
        source = S.render(spec["row"], "RenamedOld").replace("startup_candle_count = 30", "startup_candle_count = 240")
        path = self.root / "strategies/qfthin_renamedold.py"
        path.write_text(source)
        S.append_once(self.root / "records/qfthin_research.jsonl", {"classification": "RESEARCH_ITEM",
            "param_id": "RenamedOld", "stage": "OOS", "timerange": H.OLD_OOS, "record_id": "r"}, "record_id", "r")
        specs, _, _ = self.options()
        self.assertNotIn(semantic, {s["mechanism_semantic_sha256"] for s in specs})

    def test_started_reserved_and_packaging_work_cannot_close_plan_early(self):
        specs = self.options()[0]
        for spec in specs:
            self.attempt(spec, "RESERVED")
        old_id = self.state["continuing_research"]["plan_id"]
        self.assertEqual(self.options()[0], [])
        self.assertEqual(self.state["continuing_wait"]["reason"], "CONTINUING_CURRENT_PLAN_NOT_TERMINAL")
        self.assertEqual(self.state["continuing_research"]["plan_id"], old_id)
        for job in self.state["supply"]["jobs"]:
            job["status"] = "PACKAGED"
        self.state["supply"]["jobs"][0]["status"] = "PACK_ERROR"
        self.assertEqual(self.options()[0], [])
        self.state["supply"]["jobs"][0]["status"] = "FAILED"
        self.assertEqual(len(self.options()[0]), 12)

    def test_unknown_inflight_and_unsettled_reservation_preserve_old_jobs(self):
        spec = self.options()[0][0]
        job = self.attempt(spec)
        for status, reservation in (("STARTING", None), ("RESEARCHING", None),
                ("RECONCILE_REQUIRED", None), ("FAILED", {"tag": "wf3", "binding": "a" * 64})):
            job.update(status=status)
            if reservation:
                job["history_stage_reservation"] = reservation
            before = copy.deepcopy(self.state["supply"])
            self.assertEqual(self.options()[0], [])
            self.assertEqual(self.state["supply"], before)
            self.assertEqual(self.state["continuing_wait"]["reason"], "CONTINUING_PRIOR_EXECUTION_OR_RESERVATION")
            job.pop("history_stage_reservation", None)
        job["status"] = "UNRECOGNIZED"
        with self.assertRaisesRegex(ValueError, "job_state_unknown"):
            self.options()

    def test_existing_batch_intent_has_priority_and_is_not_overwritten(self):
        pending = {"number": 42, "batch": {"batch_id": "B42"}, "jobs": []}
        self.state["supply"]["pending_batch"] = pending
        self.assertEqual(self.options()[0], [])
        self.assertEqual(self.state["supply"]["pending_batch"], pending)
        self.assertNotIn("continuing_research", self.state)

    def test_changed_basis_manifest_or_prior_source_fail_closed(self):
        specs = self.options()[0]
        job = self.attempt(specs[0])
        data = self.root / "data/original/futures" / S.DATA_NAMES[0]
        before = data.read_bytes()
        data.write_bytes(before + b" ")
        with self.assertRaisesRegex(ValueError, "frozen_basis_changed"):
            self.options()
        data.write_bytes(before)
        path = self.root / ("strategies/qfthin_" + job["param_id"].lower() + ".py")
        raw = path.read_bytes()
        path.write_bytes(raw + b"# changed\n")
        with self.assertRaisesRegex(ValueError, "prior_source_changed"):
            self.options()
        path.write_bytes(raw)
        pointer = self.state["continuing_research"]
        manifest = self.root / "freeze/continuing" / (pointer["plan_id"] + ".json")
        manifest.write_bytes(manifest.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "manifest_pin"):
            self.options()

    def test_forged_semantic_lineage_does_not_replace_actual_source(self):
        job = self.attempt(self.options()[0][0])
        job["mechanism_semantic_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "prior_semantic_binding"):
            self.options()

    def test_freeze_interruption_does_not_publish_a_pointer(self):
        before = copy.deepcopy(self.state)
        with patch.object(S, "exclusive", side_effect=OSError("synthetic interruption")):
            with self.assertRaisesRegex(OSError, "synthetic interruption"):
                self.options()
        self.assertEqual(self.state, before)
        self.assertEqual(len(self.options()[0]), 12)

    def test_old_oos_profit_never_changes_selection_or_claims_blind_data(self):
        first = self.options()[0]
        self.state.pop("continuing_research")
        # Only old source identities are read, never their outcome as a ranking signal.
        p = self.root / "items/99"
        p.mkdir()
        row = H.frozen_row("trend")
        (self.root / "strategies/qfthin_alreadyseen.py").write_text(S.render(row, "AlreadySeen"))
        record = {"param_id": "AlreadySeen", "stage": "OOS", "timerange": H.OLD_OOS,
                  "main": {"metrics": {"Absolute profit": 1000000}}}
        S.atomic(p / "result.json", record)
        positive = self.options()[0]
        self.state.pop("continuing_research")
        record["main"]["metrics"]["Absolute profit"] = -1000000
        S.atomic(p / "result.json", record)
        self.assertEqual(positive, self.options()[0])
        self.assertTrue(all(s["research_purpose"] == "DEVELOPMENT_ONLY" for s in first))

    def test_finite_grid_exhaustion_is_honest_and_idempotent(self):
        count = 0
        while True:
            specs = self.options()[0]
            if not specs:
                break
            self.assertLess(count, 20)  # The rule is finite, not an unlimited counter.
            self.assertLessEqual(len(specs), 12)
            for spec in specs:
                self.attempt(spec)
            count += 1
        pointer = copy.deepcopy(self.state["continuing_research"])
        self.assertEqual(pointer["state"], "EXHAUSTED")
        self.assertEqual(self.state["continuing_wait"]["reason"], "CONTINUING_DECLARED_GRID_EXHAUSTED")
        self.assertEqual(self.options()[0], [])
        self.assertEqual(pointer, self.state["continuing_research"])

    def test_default_input_resolver_and_real_runner_four_stages_remain_compatible(self):
        job = self.attempt(self.options()[0][0], "RESERVED")
        S.save_state(self.root, self.state)
        self.assertEqual(I.resolve(self.root, job)["config_path"], self.root / "config/qfthin_bt.json")
        spec = importlib.util.spec_from_file_location("continuing_actual_runner", (ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'runner/research_item.py')
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        calls = []
        def fake_engine(args, tag, item_dir):
            calls.append((tag, args))
            return {"exit_code": 0, "timed_out": False, "resource_stop": None,
                    "metrics": {"trades": 30, "Absolute profit": 5, "Profit factor": 1.2, "Absolute drawdown": 1}}
        argv = ["runner", "--item", job["item"], "--param", job["param_id"], "--stage", "IS", "--timerange", H.IS_RANGE, "--skip-extra"]
        with patch.object(runner, "ROOT", str(self.root)), patch.object(runner, "PY", sys.executable), \
                patch.object(runner.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "2026.9\n", "")), \
                patch.object(runner, "run_freqtrade", side_effect=fake_engine), patch.object(sys, "argv", argv):
            self.assertEqual(runner.main(), 0)
        result = S.load(self.root / "items" / job["item"] / "result.json")
        self.assertEqual([r[0] for r in calls], ["main", "cost2x", "wf1", "wf2"])
        self.assertEqual(len(result["walk_forward"]), 2)
        P.validate_result(result, job["item"], job["param_id"])
        from analysis_gate_v1 import AnalysisEvidenceRequired
        with self.assertRaises(AnalysisEvidenceRequired):
            P.build_files(self.root,result,job['param_id'])
        sys.path.insert(0,str(ROOT/'tests'))
        from test_windows_supply_core import synthetic_analysis_contract
        synthetic_analysis_contract(self.root,result,I.resolve(self.root,job)['config_path'])
        S.atomic(self.root/'items'/job['item']/'result.json',result)
        files = P.build_files(self.root, result, job["param_id"])
        evidence = json.loads(files["evidence.json"])
        self.assertEqual(evidence["qualification"], "NOT_QUALIFIED_TWO_FOLDS_ONLY")
        self.assertEqual(evidence["decision"], "TEST")
        self.assertEqual(evidence["lookahead"], "PASS")  # Synthetic gate contract only.
        # Main's existing OOS successor gate must explicitly exclude this lineage.
        self.state["supply"]["jobs"][0]["status"] = "PACKAGED"
        self.assertEqual(S.keep_validation_options(self.root, self.state, self.rules, job["data_sha256"]), [])


class MomentumNormalizationTests(unittest.TestCase):
    """Execute generated algorithms with Pandas; stub only IStrategy lifecycle."""
    PAIRS = ['ETH/USDT:USDT', 'SOL/USDT:USDT']

    def configuration(self, normalized=True, lookback=24):
        cross = dict(lookback_hours=lookback, rebalance_utc_hour=0)
        if normalized:cross.update(score_mode='LAGGED_RETURN_STD', volatility_lookback_hours=168)
        return dict(schema_version=2, purpose='DEVELOPMENT_ONLY', pairs=self.PAIRS,
            execution_pairs=self.PAIRS, training_interval='20230101-20240101',
            training_clock='FIXED_CLOSED_UTC_WINDOW', reserved_intervals=['20240102-20240116'],
            timeframe='1h', preheat_hours=240, concurrency=1, fee_per_side=.0007,
            coordinates=[['trend', 'CSM24', lookback, 24, '0', '-0.035']],
            cross_sectional_momentum=cross, criteria=dict(walk_forward_folds=5,
                cost_multiplier=2, minimum_trades=30, positive_doubled_cost_required=True,
                positive_folds_required=True, funding_required=True, lookahead_required=True, recursive_required=True))

    def render(self, cfg, name='StdUnit'):
        row = cfg['coordinates'][0]
        return C.research_strategy(dict(param_id=row[1], ema_fast=row[2], ema_slow=row[3],
            minimal_roi=row[4], stoploss=row[5]), name, cfg)

    def test_sprint_draft_is_offline_metadata_and_does_not_change_old_strategy(self):
        cfg = self.configuration()
        original = self.render(C.research_configuration(cfg))
        draft = json.loads((ROOT / 'producer/node_research_current.json').read_text())['comparison_sprint']
        cfg['comparison_sprint'] = copy.deepcopy(draft)
        self.assertEqual(self.render(C.research_configuration(cfg)), original)
        for field, value in (('state', 'FROZEN'), ('rankings_enabled', True),
                             ('execution_scope', 'LIVE')):
            changed = copy.deepcopy(cfg)
            changed['comparison_sprint'][field] = value
            with self.assertRaisesRegex(ValueError, 'research_comparison_sprint_scope'):
                C.research_configuration(changed)

    def frames(self, length=320):
        import pandas as pd
        dates = pd.date_range('2025-01-01', periods=length, freq='h', tz='UTC')
        # Deliberate high-variance daily steps vs low-variance linear prices.
        # These are correctness inputs, never evidence of market advantage.
        prices = ([100. if (i//24) % 2 == 0 else 120. for i in range(length)],
                  [100. + .1*i for i in range(length)])
        return {pair:pd.DataFrame(dict(date=dates, close=price, volume=1.))
                for pair, price in zip(self.PAIRS, prices)}

    def analyze(self, frames, pair, cfg=None, capture_ranked=False):
        import ast
        from types import SimpleNamespace
        cfg = self.configuration() if cfg is None else cfg
        tree = ast.parse(self.render(cfg))
        tree.body = [n for n in tree.body if not (isinstance(n, ast.ImportFrom) and n.module=='freqtrade.strategy')]
        namespace = {'IStrategy': object}
        exec(compile(tree, '<generated-csm-unit>', 'exec'), namespace)
        strategy = namespace['QFThinStdUnit']()
        strategy.dp = SimpleNamespace(get_pair_dataframe=lambda pair,timeframe:frames[pair].copy())
        capture = {}
        previous = sys.getprofile()
        def observe(frame, event, value):
            if (event=='return' and frame.f_code.co_filename=='<generated-csm-unit>'
                    and frame.f_code.co_name=='populate_indicators' and 'scale' in frame.f_locals):
                capture['scale'] = frame.f_locals['scale'].copy()
                capture['ranked'] = frame.f_locals['ranked'].copy()
        try:
            sys.setprofile(observe)
            result = strategy.populate_indicators(frames[pair].copy(), {'pair':pair})
        finally:sys.setprofile(previous)
        result = strategy.populate_entry_trend(result, {'pair':pair})
        answer = strategy.populate_exit_trend(result, {'pair':pair}), capture.get('scale')
        return answer + (capture.get('ranked'),) if capture_ranked else answer

    def test_raw_default_bytes_and_mechanism_remain_frozen(self):
        import hashlib
        for lookback, name, expected in ((24, 'CSMDailyR407',
                '96ef69c2ef1d4a76b63de81f4f207625722c9fe325262080f0bfc527655b80f4'),
                (168, 'CSMRaw168', '2314a79c399120c80ccaf1be36e32a96a83cdb6e8ef04c48fe04b72c331488d2')):
            cfg = self.configuration(False, lookback)
            raw = self.render(C.research_configuration(cfg), name)
            self.assertEqual(hashlib.sha256(raw.encode()).hexdigest(), expected)
            cfg['cross_sectional_momentum']['score_mode'] = 'RAW'
            self.assertEqual(self.render(C.research_configuration(cfg), name), raw)
        raw = self.render(self.configuration(False))
        normalized = self.render(C.research_configuration(self.configuration()))
        self.assertNotEqual(H.mechanism_semantic_hash(raw), H.mechanism_semantic_hash(normalized))
        self.assertEqual(raw.split('    def populate_entry_trend', 1)[1],
                         normalized.split('    def populate_entry_trend', 1)[1])

    def test_closed_scale_matches_scalar_oracle_and_changes_choice(self):
        import statistics
        import numpy as np
        frames = self.frames()
        outputs = {p:self.analyze(frames,p,capture_ranked=True) for p in self.PAIRS}
        for pair in self.PAIRS:
            scale = outputs[pair][1]
            self.assertTrue(scale.iloc[:192].isna().all().all())
            self.assertTrue(np.isfinite(scale.iloc[192:]).all().all())
            for i in (192, 239, 263, 299):
                for other in self.PAIRS:
                    close = frames[other]['close'].tolist()
                    prior = [close[j]/close[j-24]-1 for j in range(i-168,i)]
                    expected = statistics.pstdev(prior)
                    self.assertAlmostEqual(scale[other].iloc[i], expected, delta=max(1e-14, expected*1e-10))
                    percent_score = 100*(close[i]/close[i-24]-1)/statistics.pstdev(100*r for r in prior)
                    self.assertAlmostEqual(outputs[pair][2][other].iloc[i], percent_score,
                                           delta=max(1e-10,abs(percent_score)*1e-9))
        for i in range(263,320,24):
            ratios = {}; returns = {}
            for pair in self.PAIRS:
                c = frames[pair]['close'].tolist(); returns[pair] = c[i]/c[i-24]-1
                ratios[pair] = returns[pair]/statistics.pstdev(c[j]/c[j-24]-1 for j in range(i-168,i))
            winner = max(self.PAIRS, key=lambda p:abs(ratios[p]))
            for pair in self.PAIRS:
                result = outputs[pair][0]
                self.assertEqual(result.enter_long.iloc[i], int(pair==winner and returns[pair]>0))
                self.assertEqual(result.enter_short.iloc[i], int(pair==winner and returns[pair]<0))
        raw, _ = self.analyze(frames,self.PAIRS[0],self.configuration(False))
        self.assertEqual(raw.enter_short.iloc[263], 1)
        self.assertEqual(outputs[self.PAIRS[1]][0].enter_long.iloc[263], 1)
        self.assertTrue(outputs[self.PAIRS[0]][1].iloc[240].notna().all())  # 240 >= 24+168.

    def test_future_current_and_price_units_preserve_causal_scale(self):
        import pandas as pd
        frames = self.frames(); prefix = {p:f.iloc[:264].copy() for p,f in frames.items()}
        before, before_scale = self.analyze(prefix,self.PAIRS[0])
        extended = copy.deepcopy(frames)
        for frame in extended.values():frame.loc[264:, 'close'] *= 10000
        after, _ = self.analyze(extended,self.PAIRS[0])
        pd.testing.assert_frame_equal(before, after.iloc[:264])
        current = copy.deepcopy(prefix); current[self.PAIRS[0]].loc[263,'close'] *= 100
        _, current_scale = self.analyze(current,self.PAIRS[0])
        pd.testing.assert_series_equal(before_scale.iloc[263], current_scale.iloc[263])
        converted = {p:f.assign(close=f.close*1024) for p,f in prefix.items()}
        changed, scale = self.analyze(converted,self.PAIRS[0])
        pd.testing.assert_frame_equal(before, changed.assign(close=changed.close/1024))
        pd.testing.assert_frame_equal(before_scale, scale)

    def test_invalid_common_panel_never_fills_scale_or_selects_other_coin(self):
        import numpy as np
        frames = self.frames()
        for field, value in (('close',0.),('close',np.nan),('close',np.inf),('volume',0.)):
            with self.subTest(field=field,value=value):
                broken = copy.deepcopy(frames); broken[self.PAIRS[0]].loc[251,field] = value
                result, _ = self.analyze(broken,self.PAIRS[1])
                self.assertEqual(result.enter_long.iloc[263]+result.enter_short.iloc[263], 0)
        gapped = {p:f.drop(index=251) for p,f in frames.items()}
        result, _ = self.analyze(gapped,self.PAIRS[1])
        self.assertEqual(result.loc[263,'enter_long']+result.loc[263,'enter_short'], 0)
        frames[self.PAIRS[1]]['close'] = 100.
        for pair in self.PAIRS:
            result, scale = self.analyze(frames,pair)
            self.assertEqual(result.enter_long.sum()+result.enter_short.sum(), 0)
            self.assertTrue(scale[self.PAIRS[1]].isna().all())
        frames = self.frames(); frames[self.PAIRS[1]]['close'] = frames[self.PAIRS[0]].close
        first, _ = self.analyze(frames,self.PAIRS[0]); second, _ = self.analyze(frames,self.PAIRS[1])
        self.assertGreater(first.enter_long.sum()+first.enter_short.sum(), 0)
        self.assertEqual(second.enter_long.sum()+second.enter_short.sum(), 0)  # Stable ETH tie.

    def test_configuration_expresses_only_fixed_normalization_and_enough_preheat(self):
        for field, value in (('score_mode','ADAPTIVE'),('volatility_lookback_hours',167),
                             ('volatility_lookback_hours',168.),('volatility_lookback_hours',True),
                             ('lookback_hours',168),('epsilon',1e-6)):
            cfg = self.configuration();cfg['cross_sectional_momentum'][field] = value
            with self.subTest(field=field,value=value), self.assertRaises(ValueError):
                C.research_configuration(cfg)
        cfg = self.configuration(); cfg['cross_sectional_momentum']['score_mode'] = 'RAW'
        with self.assertRaises(ValueError):C.research_configuration(cfg)
        cfg = self.configuration();cfg['preheat_hours'] = 191
        with self.assertRaisesRegex(ValueError,'research_cross_sectional_normalization'):
            self.render(cfg)


if __name__ == "__main__":
    unittest.main()
