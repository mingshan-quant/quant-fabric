"""Synthetic transaction/plan contracts using retained real E parent bytes.

No public network, business run, new discovery or field recovery is asserted.
Eight catalogue additions and public metadata are synthetic; native candles are BTC only.
"""
from datetime import datetime, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
SOURCE = BASE
sys.path[:0] = [str(SOURCE / "core/producer"), str(SOURCE / "producer")]
import supply_core as S
import input_versions as I
import native_input_v1 as N
import continuing_plan as C
import historical_research_v1 as H

FIXTURE = BASE / "tests/fixtures/r53_native_parent"
E = FIXTURE / "current_E"
D = FIXTURE / "D_freeze"
METRICS = BASE / "tests/fixtures/r53_ft2026_9"


class NativeInputContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / "runtime"
        self.root.mkdir()
        self.data = Path(self.temp.name).resolve() / "data"
        shutil.copytree(METRICS / "futures", self.data / "futures")
        (self.data / "public_metadata").mkdir()
        (self.data / "public_metadata/exchangeInfo.json").write_bytes(b'{"synthetic_contract_metadata":true}\n')
        origin = json.loads((FIXTURE / "ORIGIN.json").read_bytes())
        for name, pin in origin["files"].items():
            self.assertEqual(S.file_hash(FIXTURE / name), pin["sha256"])
        for relative in ("freeze", "original_input/current_E", "config", "producer", "items", "records"):
            (self.root / relative).mkdir(parents=True, exist_ok=True)
        for filename in ("MANIFEST.json", "config.json", "rules.json"):
            shutil.copyfile(E / filename, self.root / N.PARENT / filename)
        for filename in ("rules.json", "freeze_manifest.json"):
            shutil.copyfile(D / filename, self.root / "freeze" / filename)
        batch = json.loads((D / "batch1851.json").read_bytes())
        for number in range(2, 10):
            row = {"candidates": [{"param_id": "P" + str(number), "ema_fast": 10, "ema_slow": 30,
                                    "minimal_roi": "0.018", "stoploss": "-0.035"}]}
            path = self.root / "freeze" / ("batch%d.json" % number)
            S.atomic(path, row)
            batch["baseline_sources"]["freeze\\batch%d.json" % number] = S.file_hash(path)
        S.atomic(self.root / "original_input/batch1851.json", batch)
        self.cfg = json.loads((METRICS / "config.json").read_bytes())
        self.cfg["datadir"] = str(self.data)
        S.atomic(self.root / "config/qfthin_bt.json", self.cfg)
        S.atomic(self.root / N.POLICY, {"schema_version": 1, "purpose": "LOCAL_RESEARCH_RETEST",
                 "parent_manifest_sha256": S.file_hash(E / "MANIFEST.json"),
                 "parent_batch_sha256": S.file_hash(self.root / "original_input/batch1851.json"), "historical_dedup": "UNKNOWN"})
        for filename in ("native_input_v1.py", "input_versions.py", "public_market_proxy_v1.py", "supply_core.py", "semantic_ast_v1.py"):
            shutil.copyfile(SOURCE / "core/producer" / filename, self.root / "producer" / filename)
        S.atomic(self.root / "freeze/public_egress.json", {"metadata_sha256": S.file_hash(self.data / "public_metadata/exchangeInfo.json")})
        inventory = {p.relative_to(self.data).as_posix(): {"bytes": p.stat().st_size, "sha256": S.file_hash(p)}
                     for p in self.data.rglob("*") if p.is_file()}
        S.atomic(self.root / "freeze/mini_data_manifest.json", {"schema_version": 1, "files": inventory})
        self.env = patch.dict(os.environ, QF_LOCAL_RESEARCH_ONLY="1", QF_THIN_DATA_DIR=str(self.data))
        self.env.start(); self.addCleanup(self.env.stop)

    def fake_child(self, root, plan, python):
        stage = I.safe(root, "data/input_staging/" + plan["execution_id"])
        stage.mkdir(parents=True)
        files = {}
        for name in I.required_names(plan):
            raw = (self.data / "futures" / name).read_bytes()
            S.exclusive(stage / "futures" / name, raw)
            files[name] = {"source": "VERIFIED_LOCAL_CACHE", "sha256": S.digest(raw), "http_gets": 0}
        public = {"schema_version": 1, "plan_id": plan["plan_id"], "execution_id": plan["execution_id"], "files": files}
        S.exclusive(stage / "NATIVE_PUBLIC_DATA_RECEIPT.json", S.canonical(public) + b"\n")
        receipt = {"status": "EXITED", "exit_code": 0, "resource_stop": None,
                   "plan_id": plan["plan_id"], "execution_id": plan["execution_id"], "native_public_data": public,
                   "closed_snapshot": I.freeze_closed_snapshot(root, plan)}
        S.atomic(I.safe(root, "state/input_download/" + plan["execution_id"] + ".receipt.json"), receipt)

    def publish(self):
        result = I.advance(self.root, sys.executable, at=datetime(2026, 10, 30, tzinfo=timezone.utc), run=self.fake_child)
        self.assertEqual(result["state"], "PUBLISHED")
        return I.current(self.root)

    def test_bootstrap_new_version_preserves_original_parent_and_native_paths(self):
        context = self.publish()
        manifest = context["manifest"]
        self.assertNotEqual(context["input_version"], json.loads((E / "MANIFEST.json").read_bytes())["version"])
        self.assertEqual(manifest["identity"]["scope"], N.SCOPE)
        self.assertEqual(manifest["identity"]["timerange"], "20261027-20261029")
        self.assertEqual(manifest["identity"]["historical_dedup"], "UNKNOWN")
        self.assertIs(manifest["identity"]["first_discovery_countable"], False)
        self.assertEqual(context["config"]["datadir"], str(context["config_path"].parent))
        for name in ("MANIFEST.json", "config.json", "rules.json"):
            self.assertEqual((self.root / N.PARENT / name).read_bytes(), (E / name).read_bytes())

    def test_missing_exact_catalogue_ref_fails_instead_of_skipping(self):
        (self.root / "freeze/batch4.json").unlink()
        with self.assertRaisesRegex(ValueError, "freeze/batch4.json"):
            N.policy(self.root)

    def test_boolean_schema_cannot_alias_native_authority(self):
        doc = S.load(self.root / N.POLICY); doc["schema_version"] = True
        S.atomic(self.root / N.POLICY, doc)
        with self.assertRaisesRegex(ValueError, "policy_schema"):
            N.policy(self.root)

    def test_changed_parent_config_rejected(self):
        path = self.root / N.PARENT / "config.json"
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "source_changed"):
            N.policy(self.root)

    def test_account_key_and_unreviewed_proxy_cannot_enter_native_execution(self):
        original = json.loads((self.root / "config/qfthin_bt.json").read_bytes())
        for field, value in (("key", "SYNTHETIC-NEVER-A-REAL-KEY"), ("ccxt_async_config", {"httpsProxy": "http://unexpected.invalid"})):
            config = json.loads(json.dumps(original)); config["exchange"][field] = value
            S.atomic(self.root / "config/qfthin_bt.json", config)
            with self.assertRaisesRegex(ValueError, "credentials_forbidden|config_scope"):
                N.make_plan(self.root, datetime(2026, 10, 30, tzinfo=timezone.utc))
        S.atomic(self.root / "config/qfthin_bt.json", original)

    def test_retired_download_config_is_a_parent_reference_and_not_an_execution_dependency(self):
        self.assertFalse((self.root / "original_input/qfthin_dl.json").exists())
        retired = N.policy(self.root)["retired_download_config"]
        self.assertIs(retired["used_for_native_execution"], False)
        self.assertIs(retired["retained_in_parent_manifest"], True)

    def test_command_uses_same_watched_child_and_not_unbounded_ft_downloader(self):
        plan = N.make_plan(self.root, datetime(2026, 10, 30, tzinfo=timezone.utc))
        command = I.command(self.root, plan, sys.executable, "native_public")
        self.assertEqual(command[2], str(self.root / "producer/native_input_v1.py"))
        self.assertNotIn("download-data", command)
        self.assertEqual(plan["download_timerange"], "20261025-20261029")

    def fake_public_modules(self, calls, *, wrong_metadata=False):
        fixture = self
        class Exchange:
            apiKey = secret = ""
            last_http_response = ""
            def load_markets(self):
                self.last_http_response = "{}" if wrong_metadata else (fixture.data / "public_metadata/exchangeInfo.json").read_text()
            def answer(self, pair, kind, since, limit, params):
                calls.append((pair, kind, since, limit, dict(params)))
                fixture.assertEqual(params["until"], int(I.day("20261029").timestamp() * 1000) - 1)
                rows = json.loads((fixture.data / "futures" / ("BTC_USDT_USDT-1h-" + kind + ".json")).read_bytes())
                self.last_http_response = json.dumps({"synthetic": True, "pair": pair, "kind": kind})
                return rows
            def fetch_ohlcv(self, pair, timeframe, since, limit, params):
                return self.answer(pair, "mark" if params.get("price") == "mark" else "futures", since, limit, params)
            def fetch_funding_rate_history(self, pair, since, limit, params):
                return [{"timestamp": r[0], "fundingRate": r[1]} for r in self.answer(pair, "funding_rate", since, limit, params)]
        def factory(config):
            self.assertEqual(config["urls"]["api"]["fapiPublic"], N.ENDPOINT)
            self.assertEqual(config["maxRetriesOnFailure"], 0)
            self.assertNotIn("apiKey", config)
            return Exchange()
        def converter(rows, timeframe, pair, **kwargs):
            self.assertIs(kwargs["fill_missing"], False)
            self.assertIs(kwargs["drop_incomplete"], False)
            return rows  # Synthetic contract only; actual converter separately proved in fixed ARM image.
        class Handler:
            def __init__(self, stage): self.stage = stage
            def ohlcv_store(self, pair, timeframe, rows, candle):
                S.exclusive(self.stage / "futures" / (pair.split("/")[0] + "_USDT_USDT-1h-" + candle + ".json"), S.canonical(rows) + b"\n")
        modules = {}
        for name in ("ccxt", "freqtrade", "freqtrade.data", "freqtrade.data.converter", "freqtrade.data.history",
                     "freqtrade.data.history.datahandlers", "freqtrade.data.history.datahandlers.jsondatahandler", "freqtrade.enums"):
            modules[name] = types.ModuleType(name)
        modules["ccxt"].binance, modules["ccxt"].__version__ = factory, "SYNTHETIC"
        modules["freqtrade.data.converter"].ohlcv_to_dataframe = converter
        modules["freqtrade.data.history.datahandlers.jsondatahandler"].JsonDataHandler = Handler
        modules["freqtrade.enums"].CandleType = types.SimpleNamespace(FUNDING_RATE="funding_rate", MARK="mark", FUTURES="futures")
        return patch.dict(sys.modules, modules)

    def test_explicit_btc_three_file_closure_does_not_grab_unconsumed_pairs(self):
        plan = N.make_plan(self.root, datetime(2026, 10, 30, tzinfo=timezone.utc))
        (self.root / "data/input_staging" / plan["execution_id"]).mkdir(parents=True)
        calls = []
        with self.fake_public_modules(calls):
            result = N.download(self.root, plan)
        self.assertEqual(calls, [])
        self.assertEqual(set(result["files"]), set(S.DATA_NAMES))
        self.assertEqual(plan["identity"]["selected_pair"], "BTC/USDT:USDT")
        self.assertTrue(all(r["source"] == "VERIFIED_LOCAL_CACHE" for r in result["files"].values()))

    def test_only_the_missing_selected_file_uses_one_closed_get(self):
        manifest = S.load(self.root / "freeze/mini_data_manifest.json")
        manifest["files"].pop("futures/BTC_USDT_USDT-1h-mark.json")
        S.atomic(self.root / "freeze/mini_data_manifest.json", manifest)
        plan = N.make_plan(self.root, datetime(2026, 10, 30, tzinfo=timezone.utc))
        (self.root / "data/input_staging" / plan["execution_id"]).mkdir(parents=True)
        calls = []
        with self.fake_public_modules(calls):
            result = N.download(self.root, plan)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:2], ("BTC/USDT:USDT", "mark"))
        self.assertEqual(sum(r["http_gets"] for r in result["files"].values()), 1)

    def test_wrong_public_metadata_stops_before_any_data_get(self):
        plan = N.make_plan(self.root, datetime(2026, 10, 30, tzinfo=timezone.utc))
        (self.root / "data/input_staging" / plan["execution_id"]).mkdir(parents=True)
        calls = []
        with self.fake_public_modules(calls, wrong_metadata=True):
            with self.assertRaisesRegex(ValueError, "metadata_changed"):
                N.download(self.root, plan)
        self.assertEqual(calls, [])

    def test_unknown_child_exit_never_blindly_repeats_the_download(self):
        calls = []
        def unknown(root, plan, python):
            calls.append(plan["execution_id"])
            (Path(root) / "data/input_staging" / plan["execution_id"]).mkdir(parents=True)
        at = datetime(2026, 10, 30, tzinfo=timezone.utc)
        one = I.advance(self.root, sys.executable, at=at, run=unknown)
        two = I.advance(self.root, sys.executable, at=at, run=unknown)
        self.assertEqual(one["state"], "DOWNLOAD_RECONCILE_REQUIRED")
        self.assertEqual(two["state"], "DOWNLOAD_RECONCILE_REQUIRED")
        self.assertEqual(len(calls), 1)

    def test_missing_native_original_receipt_fails_publication_and_backs_off(self):
        calls = []
        def broken(root, plan, python):
            calls.append(plan["execution_id"])
            self.fake_child(root, plan, python)
            (Path(root) / "data/input_staging" / plan["execution_id"] / "NATIVE_PUBLIC_DATA_RECEIPT.json").unlink()
        at = datetime(2026, 10, 30, tzinfo=timezone.utc)
        one = I.advance(self.root, sys.executable, at=at, run=broken)
        two = I.advance(self.root, sys.executable, at=at, run=broken)
        self.assertEqual(one["state"], "DOWNLOAD_FAILED")
        self.assertEqual(two["state"], "DOWNLOAD_FAILED")
        self.assertEqual(len(calls), 1)
        self.assertIsNone(I.current(self.root))

    def test_native_jobs_have_explicit_input_version_current_range_and_unknown_labels(self):
        context = self.publish()
        jobs = S.replenish(self.root, limit=1, include_continuing=False)
        self.assertEqual(len(jobs), 1)
        job = jobs[0]
        self.assertEqual(job["input_version"], context["input_version"])
        self.assertEqual(job["timerange"], "20261027-20261029")
        self.assertEqual(job["historical_dedup"], "UNKNOWN")
        self.assertIs(job["first_discovery_countable"], False)
        self.assertNotIn("historical_version", job)

    def test_two_plan_exhaustions_are_synthetic_contract_only(self):
        self.publish()
        state = {"supply": {"jobs": [], "pending_batch": None}}
        plan_ids, keys = [], set()
        for index in range(3):
            specs, rules, _ = C.options(self.root, state)
            self.assertEqual(len(specs), 12)
            plan_ids.append(state["continuing_research"]["plan_id"])
            self.assertEqual(state["continuing_research"]["closed_plan_count"], index)
            for spec in specs:
                self.assertEqual(spec["timerange"], "20261027-20261029")
                self.assertNotEqual(spec["timerange"], H.IS_RANGE)
                self.assertIs(spec["first_discovery_countable"], False)
                self.assertNotIn(spec["mechanism_semantic_sha256"], keys)
                keys.add(spec["mechanism_semantic_sha256"])
                param = spec["legacy_param_id"]
                raw = S.render(spec["row"], param).encode()
                S.exclusive(self.root / "strategies" / ("qfthin_" + param.lower() + ".py"), raw)
                state["supply"]["jobs"].append({"param_id": param, "status": "FAILED", "synthetic": True,
                    "item": str(len(state["supply"]["jobs"]) + 1), "candidate_hash": S.digest(raw),
                    "strategy_sha256": S.digest(raw), "mechanism_semantic_sha256": spec["mechanism_semantic_sha256"],
                    "continuing_plan_id": spec["continuing_plan_id"]})
        self.assertEqual(len(set(plan_ids)), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
