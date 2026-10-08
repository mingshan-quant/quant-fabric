"""Isolated synthetic protocol tests; no engine, API, SDK or provider I/O.

Run this file directly with --fixtures and --worker-package from the freeze.
All runtime observations below are SYNTHETIC, not field qualification.
"""
import argparse
import ast
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sys
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "runtime/worker"))
sys.dont_write_bytecode = True
import qf_freqtrade_cost_consumer as m
import qf_native_execution_artifact as artifact

OPTIONS = None


def zip_bytes(parts):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, raw in sorted(parts.items()):
            archive.writestr(name, raw)
    return stream.getvalue()


def client_method(name, source=None):
    tree = ast.parse(source or (REPO / "runtime/worker/local_worker_client.py").read_text())
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)
    env = {}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "isolated-client-method", "exec"), env)
    return env[name]


class CostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if OPTIONS is None:
            raise RuntimeError("Direct isolated invocation requires fixed fixture/package paths")
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        root = Path(cls.temp.name)
        package = root / "freqtrade-cost-v2"
        package.mkdir()
        cls.provider_paths = {}
        for name, expected in m.PROVIDERS.items():
            raw = (OPTIONS.fixtures / name).read_bytes()
            assert m.sha(raw) == expected
            dest = package / name
            dest.write_bytes(raw)
            cls.provider_paths[name] = dest
        cls.module_patch = patch.dict(sys.modules)
        cls.module_patch.start()
        cls.addClassCleanup(cls.module_patch.stop)
        cls.file_patch = patch.object(m, "__file__", str(root / "qf_freqtrade_cost_consumer.py"))
        cls.file_patch.start()
        cls.addClassCleanup(cls.file_patch.stop)
        cls.cash, cls.native = m.providers()
        cls.fixture = json.loads((OPTIONS.fixtures / "synthetic_export.json").read_bytes())
        cls.baseline_client = subprocess.check_output(
            ["git", "show", "cd344e5174198f401ff07f39bcf323b9f97d1135:runtime/worker/local_worker_client.py"],
            cwd=REPO, timeout=10).decode()
        assert m.sha(cls.baseline_client.encode()) == "254d95d0ae0e7ee9f15b488125dd59043744394b642d5b1fb9be36889774433f"
        with zipfile.ZipFile(OPTIONS.worker_package) as package_zip:
            with zipfile.ZipFile(io.BytesIO(package_zip.read("freqtrade-staged/source.zip"))) as source_zip:
                cls.sources = {path: source_zip.read(path) for path in m.SOURCE_FILES.values()}
        for key, relative in m.SOURCE_FILES.items():
            assert m.sha(cls.sources[relative]) == m.PROFILE[key]

    def setUp(self):
        f = deepcopy(self.fixture)
        self.export, self.metadata = f["export"], f["metadata"]
        self.old_params = deepcopy(f["params"])
        self.params = f["params"]
        self.params.update(freqtrade_version="2026.9", strategy_class="SyntheticOnly",
                           native_execution_contract=dict(m.EXECUTION),
                           deterministic_validator_metadata={
                               "bundle_sha256": "a" * 64, "execution_contract_sha256": "b" * 64,
                               "freqtrade_version_expected": "2026.9"})
        self.params["cashflow_evidence_contract"].update(
            schema="cashflow_evidence_v2", freqtrade_version="2026.9",
            source_commit=m.PROFILE["source_commit"], export_order_profile="native_bt_data_columns_minified",
            funding_basis="native_signed_trade_aggregate_positive_income_added_once")
        self.request = m.canonical(self.params)
        self.strategy = f["embedded_strategy_utf8"].encode()
        self.summary = {
            "native_profit_fields": m.legacy.native_profit_fields_for_json(self.export["strategy"]["SyntheticOnly"]),
            "total_trades": 1, "profit_total_abs": 9.79, "profit_total_pct": .979,
            "strategy": "SyntheticOnly", "pairs": ["BTC/USDT:USDT"], "timeframe": "1h",
            "timerange": "20000101-20000103",
            "trade_cashflow_evidence": self.cash.build_cashflow_evidence_v2(
                self.export, "SyntheticOnly", self.params, runtime_version="2026.9", runtime_identity=dict(m.PROFILE))}
        self.summary_raw = m.canonical(self.summary)
        self.stats = m.canonical(self.export)
        self.archive = zip_bytes({"backtest-result.json": self.stats,
                                  "backtest-result_SyntheticOnly.py": self.strategy})
        self.context = m.CaptureContext(
            task_id="SYNTHETIC-cost", claim_id="SYNTHETIC-claim", worker_generation="SYNTHETIC-gen",
            worker_source_sha256="c" * 64, package_sha256="d" * 64,
            workspace=r"D:\quant-fabric\workspaces\SYNTHETIC-cost", window=(946684899, 946684902))
        self.obs = {
            **{k: v for k, v in asdict(self.context).items() if k != "window"},
            "schema": m.OBSERVATION, "producer": "same_cli_loaded_modules_and_source_bytes",
            "observed_at": 946684900, "runtime_identity": dict(m.PROFILE),
            "python": str(m.PREFIX / "Scripts/python.exe"), "prefix": str(m.PREFIX),
            "source_root": str(m.SOURCE_ROOT), "source_commit_basis": "fixed_source_pins_not_task_value",
            "loaded_modules": {p[:-3].replace("/", "."): str(m.SOURCE_ROOT / p)
                               for k, p in m.SOURCE_FILES.items() if k != "freqtradebot_sha256"}}
        self.observation = m.canonical(self.obs)
        self.authority = m.SourceAuthority(**asdict(self.context), archive_basename="backtest-result.zip",
            archive_sha256=m.sha(self.archive), request_sha256=m.sha(self.request),
            summary_sha256=m.sha(self.summary_raw), observation_sha256=m.sha(self.observation))
        self.audit = {
            "schema_version": "freqtrade_offline_metadata_runtime_audit_v1", "status": "installed",
            "freqtrade_version": "2026.9", "bundle_sha256": "a" * 64, "contract_sha256": "b" * 64,
            "network_block": "ccxt_sync_and_async_fetch_for_binanceusdm",
            "installed_at": datetime.fromtimestamp(946684900, timezone.utc).isoformat()}
        self.snapshot = dict(archive=self.archive, basename="backtest-result.zip", stats=self.stats,
                             metadata=m.canonical(self.metadata), embedded=self.strategy)
        self.capsule = self.build()

    def build(self):
        return artifact.make_versioned_cost_capsule(
            self.snapshot, m.canonical(self.audit), self.observation, self.sources,
            self.request, self.summary_raw, authority=self.authority)

    def ack(self, raw=None, **overrides):
        raw = self.capsule if raw is None else raw
        return dict(status="stored", file_id="SYNTHETIC-file-not-real-ack",
                    size_bytes=len(raw), content_sha256=m.sha(raw), **overrides)

    def consume(self, raw=None, authority=None, receipt=None):
        raw = self.capsule if raw is None else raw
        return artifact.recompute_versioned_cost_capsule(raw, authority=authority or self.authority,
                                                        receipt=self.ack(raw) if receipt is None else receipt)

    def parts(self):
        with zipfile.ZipFile(io.BytesIO(self.capsule)) as z:
            return {n: z.read(n) for n in z.namelist()}

    def mutated(self, change, *, resign=True):
        parts = self.parts()
        change(parts)
        if resign and "binding.json" in parts:
            binding = m.decode(parts["binding.json"])
            binding["files"] = {k: {"sha256": m.sha(v), "size_bytes": len(v)}
                                for k, v in parts.items() if k != "binding.json"}
            parts["binding.json"] = m.canonical(binding)
        return zip_bytes(parts)

    def assertHeld(self, result):
        self.assertFalse(result["conformant"], result)
        self.assertEqual(result["financial_status"], "HELD")
        self.assertFalse(result["formal_acceptance"])
        self.assertFalse(result["runtime_authorization"])

    def test_worker_hub_recovery_exact_same_finite_result(self):
        hub = self.consume()
        self.assertEqual(hub["status"], "MATCH", hub)
        self.assertTrue(hub["conformant"], hub)
        self.assertEqual(len(hub["report"]["checks"]), 8)
        worker = client_method("_consume_versioned_cost_originals")(
            object(), self.capsule, original_authority=self.authority, stored_receipt=self.ack())
        recovery = artifact.recover_versioned_cost_capsule(
            self.capsule, original_authority=self.authority, original_receipt=self.ack())
        self.assertEqual(worker, hub)
        self.assertEqual(recovery, hub)
        self.assertFalse(hub["formal_acceptance"])
        self.assertFalse(hub["runtime_authorization"])
        self.assertEqual(hub["financial_status"], "HELD")
        self.assertEqual(self.capsule, self.build())

    def test_legacy_arithmetic_unchanged_and_request_not_mutated(self):
        before = deepcopy(self.old_params)
        expected = m.legacy.build_cashflow_evidence(self.export, "SyntheticOnly", self.old_params)
        self.assertEqual(m.dispatch_cashflow(self.export, "SyntheticOnly", self.old_params), expected)
        self.assertEqual(self.old_params, before)

    def test_client_legacy_metrics_behavior_and_untouched_methods(self):
        fake = SimpleNamespace(
            _extract_exit_reason_from_trade=lambda trade: ("unknown", "missing"),
            _recover_exit_reason_counts_from_stdout=lambda raw: ({}, {}),
            _native_profit_fields_for_json=m.legacy.native_profit_fields_for_json,
            _normalize_market_type=lambda params, pairs: "futures",
            _futures_risk_evidence=lambda structured, params, market: {})
        args = (fake, self.export, "SyntheticOnly", "BTC/USDT:USDT",
                "1h", "20000101-20000103", None, {}, self.old_params)
        self.assertEqual(client_method("_extract_backtest_metrics")(*args),
                         client_method("_extract_backtest_metrics", self.baseline_client)(*args))
        def nodes(source):
            return {n.name: n for n in ast.walk(ast.parse(source))
                    if isinstance(n, ast.FunctionDef)}
        old = nodes(self.baseline_client)
        new = nodes((REPO / "runtime/worker/local_worker_client.py").read_text())
        changed = {"_extract_backtest_metrics", "_run_structured_backtest"}
        for name, node in old.items():
            if name not in changed:
                with self.subTest(method=name):
                    self.assertEqual(ast.dump(node), ast.dump(new[name]))
        self.assertEqual(
            ast.dump(ast.Module(body=old["_run_structured_backtest"].body, type_ignores=[])),
            ast.dump(ast.Module(body=new["_run_structured_backtest"].body[2:], type_ignores=[])))

    def test_new_client_metrics_attach_exact_cloud_v2_report(self):
        fake = SimpleNamespace(
            _extract_exit_reason_from_trade=lambda trade: ("unknown", "missing"),
            _recover_exit_reason_counts_from_stdout=lambda raw: ({}, {}),
            _native_profit_fields_for_json=m.legacy.native_profit_fields_for_json,
            _normalize_market_type=lambda params, pairs: "futures",
            _futures_risk_evidence=lambda structured, params, market: {})
        bound = m.bind_runtime(self.observation, self.sources, self.authority)
        result = client_method("_extract_backtest_metrics")(
            fake, self.export, "SyntheticOnly", "BTC/USDT:USDT", "1h", "20000101-20000103",
            None, {}, self.params, observed_cost_runtime=bound)
        self.assertEqual(result["trade_cashflow_evidence"], self.summary["trade_cashflow_evidence"])

    def test_unknown_native_cost_is_not_zero(self):
        bound = m.bind_runtime(self.observation, self.sources, self.authority)
        for key in ("fee_open", "funding_fees"):
            with self.subTest(key=key):
                export = deepcopy(self.export)
                export["strategy"]["SyntheticOnly"]["trades"][0][key] = None
                result = m.dispatch_cashflow(export, "SyntheticOnly", self.params, runtime=bound)
                self.assertFalse(result["valid"])
                self.assertIsNone(result["totals"])

    def test_exact_observed_dispatch_and_request_binding(self):
        bound = m.bind_runtime(self.observation, self.sources, self.authority)
        got = m.dispatch_cashflow(self.export, "SyntheticOnly", self.params, runtime=bound)
        self.assertEqual(got, self.summary["trade_cashflow_evidence"])
        for value in (None, dict(m.PROFILE), {"runtime_profile": "004"}):
            with self.subTest(value=value):
                self.assertEqual(m.dispatch_cashflow(self.export, "SyntheticOnly", self.params,
                                                     runtime=value)["status"], "UNKNOWN")
        for key, val in (("fee", "0"), ("native_execution_contract", {}), ("freqtrade_version", "2026.8")):
            with self.subTest(key=key):
                changed = dict(self.params, **{key: val})
                self.assertEqual(m.dispatch_cashflow(self.export, "SyntheticOnly", changed,
                                                     runtime=bound)["status"], "UNKNOWN")

    def test_malformed_new_selectors_never_start_legacy_engine(self):
        run = client_method("_run_structured_backtest")
        for params in (self.params, {"freqtrade_version": "2026.9"},
                       {"cashflow_evidence_contract": {"schema": "cashflow_evidence_v2"}},
                       {"native_execution_contract": {"schema": "qf_native_execution_contract_v3"}}):
            with self.subTest(params=params):
                result = run(object(), "SYNTHETIC-cost", params)
                self.assertFalse(result["engine_started"])
                self.assertTrue(result["preflight_blocked"])
                self.assertEqual(result["structured_backtest_result"]["trade_cashflow_evidence"]["status"], "UNKNOWN")

    def test_capsule_preserves_full_native_archive_originals(self):
        parts = self.parts()
        self.assertEqual(parts["native.zip"], self.archive)
        self.assertEqual(parts["request.json"], self.request)
        self.assertEqual(parts["summary.json"], self.summary_raw)
        for path, raw in self.sources.items():
            self.assertEqual(parts["source/" + path], raw)

    def test_each_external_authority_field_cannot_be_substituted(self):
        changes = dict(task_id="OTHER", claim_id="OTHER", worker_generation="CURRENT",
                       worker_source_sha256="e"*64, package_sha256="e"*64,
                       workspace=r"D:\quant-fabric\workspaces\OTHER", window=(946684899, 946684903),
                       archive_basename="other.zip", archive_sha256="e"*64, request_sha256="e"*64,
                       summary_sha256="e"*64, observation_sha256="e"*64)
        for key, value in changes.items():
            with self.subTest(key=key):
                self.assertHeld(self.consume(authority=replace(self.authority, **{key: value})))

    def test_invalid_authority_not_a_capsule_self_declaration(self):
        for auth in (asdict(self.authority), self.context, replace(self.authority, workspace=r"C:\temp"),
                     replace(self.authority, workspace=r"D:\quant-fabric\..\escape"),
                     replace(self.authority, window=(True, 946684903)),
                     replace(self.authority, claim_id="token/secret")):
            with self.subTest(auth=type(auth)):
                self.assertHeld(self.consume(authority=auth))

    def test_strict_stored_ack_required(self):
        for change in ({"status": "queued"}, {"status": "skipped_duplicate"}, {"file_id": "duplicate_local"},
                       {"evidence_id": "duplicate_local"}, {"file_id": ""}, {"file_id": None},
                       {"file_id": 17}, {"size_bytes": True}, {"size_bytes": len(self.capsule)+1},
                       {"content_sha256": "a"*64}):
            with self.subTest(change=change):
                self.assertHeld(self.consume(receipt=self.ack() | change))

    def test_each_member_corruption_is_rejected_even_with_stored_ack(self):
        for name in self.parts():
            with self.subTest(name=name):
                raw = self.mutated(lambda p: p.__setitem__(name, b"corrupt"), resign=False)
                self.assertHeld(self.consume(raw))

    def test_missing_extra_duplicate_and_traversal_members(self):
        for name in self.parts():
            with self.subTest(name=name):
                self.assertHeld(self.consume(self.mutated(lambda p: p.pop(name), resign=False)))
        self.assertHeld(self.consume(self.mutated(lambda p: p.__setitem__("../escape", b"x"))))
        output = io.BytesIO(self.capsule)
        with zipfile.ZipFile(output, "a") as z:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                z.writestr("summary.json", self.summary_raw)
        self.assertHeld(self.consume(output.getvalue()))

    def test_source_tampering_cannot_be_resigned_into_profile(self):
        for path in self.sources:
            with self.subTest(path=path):
                self.assertHeld(self.consume(self.mutated(lambda p: p.__setitem__("source/"+path, b"# forged"))))

    def test_foreign_claim_observation_is_rejected_even_with_updated_hash(self):
        for key, value in (("claim_id", "OTHER"), ("worker_generation", "CURRENT"),
                           ("worker_source_sha256", "0"*64), ("package_sha256", "0"*64),
                           ("observed_at", 946684910), ("prefix", r"C:\venv"),
                           ("source_root", r"C:\source"), ("loaded_modules", {}),
                           ("runtime_identity", dict(m.PROFILE, freqtrade_version="2026.8"))):
            with self.subTest(key=key):
                raw = m.canonical(self.obs | {key: value})
                with self.assertRaises(m.CostSourceError):
                    m.bind_runtime(raw, self.sources, replace(self.authority, observation_sha256=m.sha(raw)))

    def test_summary_mismatch_not_pass_with_resigned_authority(self):
        self.summary["profit_total_abs"] = 0
        self.summary_raw = m.canonical(self.summary)
        self.authority = replace(self.authority, summary_sha256=m.sha(self.summary_raw))
        self.capsule = self.build()
        result = self.consume()
        self.assertHeld(result)
        self.assertEqual(result["status"], "MISMATCH")
        self.assertEqual(result["report"]["checks"]["result_binding"]["quality"], "MISMATCH")

    def test_native_stats_mismatch_not_masked_by_filtered_snapshot(self):
        changed = deepcopy(self.export)
        changed["strategy"]["SyntheticOnly"]["total_trades"] = 2
        self.snapshot["archive"] = zip_bytes({"backtest-result.json": m.canonical(changed),
                                            "backtest-result_SyntheticOnly.py": self.strategy})
        self.authority = replace(self.authority, archive_sha256=m.sha(self.snapshot["archive"]))
        self.capsule = self.build()
        self.assertHeld(self.consume())

    def test_metadata_and_audit_not_accept_unknown_or_extra_secret_fields(self):
        for change in ({"freqtrade_version": "2026.8"}, {"bundle_sha256": None},
                       {"contract_sha256": None}, {"status": "unknown"},
                       {"installed_at": "2001-01-01T00:00:00Z"}, {"network_block": None},
                       {"secret": "NOT_A_SECRET_TEST_SENTINEL"}):
            with self.subTest(change=change):
                raw = self.mutated(lambda p: p.__setitem__("runtime_audit.json", m.canonical(self.audit | change)))
                self.assertHeld(self.consume(raw))

    def test_provider_byte_drift_and_namespace_conflict(self):
        for path in self.provider_paths.values():
            raw = path.read_bytes()
            try:
                path.write_bytes(raw + b"\n")
                self.assertHeld(self.consume())
            finally:
                path.write_bytes(raw)
        fake = SimpleNamespace(__file__=str(self.provider_paths["qf_native_cashflow_v2.py"]))
        with patch.dict(sys.modules, {"qf_native_cashflow_v2": fake}):
            self.assertHeld(self.consume())

    def test_provider_missing_and_symlink_rejected(self):
        path = self.provider_paths["qf_native_cashflow_v2.py"]
        backup = path.with_suffix(".backup")
        path.rename(backup)
        try:
            self.assertHeld(self.consume())
            path.symlink_to(backup)
            self.assertHeld(self.consume())
        finally:
            if path.is_symlink():
                path.unlink()
            backup.rename(path)

    def test_capture_context_needs_no_future_receipt_and_never_imports_engine(self):
        modules = {"freqtrade": SimpleNamespace(__version__="2026.9",
                    __file__=str(m.SOURCE_ROOT / "freqtrade/__init__.py"))}
        modules.update({name: SimpleNamespace(__file__=path) for name, path in self.obs["loaded_modules"].items()})
        def read(path, limit):
            relative = m.PureWindowsPath(str(path)).relative_to(m.SOURCE_ROOT).as_posix()
            return self.sources[relative]
        with patch.dict(sys.modules, modules), patch.object(sys, "executable", str(m.PREFIX / "Scripts/python.exe")), \
             patch.object(sys, "prefix", str(m.PREFIX)), patch.object(m, "plain_read", side_effect=read), \
             patch.object(m.Path, "cwd", return_value=Path(self.context.workspace)), \
             patch.object(m.time, "time", return_value=946684900):
            raw, sources = m.capture_loaded_runtime(self.context)
            self.assertEqual(raw, self.observation)
            self.assertEqual(sources, self.sources)
            with patch.object(m.Path, "cwd", return_value=Path("C:/other-task")):
                with self.assertRaises(m.CostSourceError):
                    m.capture_loaded_runtime(self.context)
            with patch.object(sys, "prefix", r"C:\wrong"):
                with self.assertRaises(m.CostSourceError):
                    m.capture_loaded_runtime(self.context)
            with patch.dict(sys.modules, {"freqtrade.optimize.backtesting": None}):
                with self.assertRaises(m.CostSourceError):
                    m.capture_loaded_runtime(self.context)

    def test_worker_process_cannot_substitute_profile_for_observation(self):
        with patch.dict(sys.modules, {"freqtrade": None}):
            with self.assertRaises(m.CostSourceError):
                m.capture_loaded_runtime(self.context)

    def test_client_summary_missing_observation_cannot_use_permissive_parser(self):
        extract = client_method("_extract_backtest_metrics")
        for params in (self.params, dict(self.params, require_trade_cashflows=False)):
            result = extract(object(), self.export, "SyntheticOnly", "BTC/USDT:USDT",
                             "1h", "20000101-20000103", "not-read", {}, params)
            self.assertEqual(set(result), {"trade_cashflow_evidence"})
            self.assertEqual(result["trade_cashflow_evidence"]["status"], "UNKNOWN")

    def test_json_duplicate_keys_and_bool_receipt_sizes_rejected(self):
        raw = self.mutated(lambda p: p.__setitem__("observation.json", b'{"schema":1,"schema":2}'))
        self.assertHeld(self.consume(raw))
        with self.assertRaises(ValueError):
            m.decode(b'{"x": NaN}')

    def test_native_metadata_drift_is_not_adopted(self):
        meta = deepcopy(self.metadata)
        meta["SyntheticOnly"]["timeframe"] = "4h"
        raw = self.mutated(lambda p: p.__setitem__("metadata.json", m.canonical(meta)))
        self.assertHeld(self.consume(raw))

    def test_legacy_capsule_and_functions_remain_strict(self):
        old = (OPTIONS.preimages / "qf_native_execution_artifact.py").read_text()
        new = (REPO / "runtime/worker/qf_native_execution_artifact.py").read_text()
        def functions(source):
            return {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(source).body
                    if isinstance(n, ast.FunctionDef)}
        for name, node in functions(old).items():
            with self.subTest(function=name):
                self.assertEqual(node, functions(new)[name])
        old_raw = artifact.make_capsule(self.snapshot, m.canonical(self.audit), self.authority.window)
        self.assertHeld(self.consume(old_raw))
        with self.assertRaises(artifact.SourceError):
            artifact.read_capsule(self.capsule)

    def test_cloud_native_v2_remains_unqualified(self):
        profile = {k: m.PROFILE[k] for k in ("freqtrade_version", "source_commit", "freqtradebot_sha256")}
        profile["schema"] = self.native.NATIVE_FACTS_V2_SCHEMA
        result = self.native.check_execution_v2(
            self.export, self.metadata, self.old_params, "SyntheticOnly", self.strategy, "2026.9",
            execution_contract=profile, runtime_identity=dict(m.PROFILE))
        self.assertEqual(result["cashflow"]["status"], "UNKNOWN")
        self.assertIsNone(result["cashflow"]["totals"])

    def test_raw_malformed_inputs_fail_closed(self):
        for raw in (b"", b"notzip", self.capsule[:-64]):
            self.assertHeld(self.consume(raw))
        for receipt in (None, {}, [], True):
            result = m.recompute_v2(self.capsule, authority=self.authority, receipt=receipt)
            self.assertHeld(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--worker-package", type=Path, required=True)
    parser.add_argument("--preimages", type=Path, required=True)
    OPTIONS, rest = parser.parse_known_args()
    unittest.main(argv=[sys.argv[0], *rest], verbosity=2)
