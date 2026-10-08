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
import os
import re
import math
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
    env = {"Path": Path, "os": os, "re": re, "math": math, "now_iso": lambda: "2000-01-01T00:01:40+00:00"}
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
        changed = {"_extract_backtest_metrics", "_run_structured_backtest",
                   "_freqtrade_execution_command", "_execute_freqtrade_min_backtest"}
        for name, node in old.items():
            if name not in changed:
                with self.subTest(method=name):
                    self.assertEqual(ast.dump(node), ast.dump(new[name]))
        fake._freqtrade_command = lambda layout, *args: ["legacy-python", "-m", "freqtrade", *args]
        for metadata in (None, {"required": False}):
            self.assertEqual(client_method("_freqtrade_execution_command")(fake, {}, metadata, "--version"),
                client_method("_freqtrade_execution_command", self.baseline_client)(fake, {}, metadata, "--version"))
        fake._run_structured_backtest = lambda task_id, params: {"legacy": True}
        fake._finalize_light_evidence = lambda task_id, kind, evidence: evidence
        self.assertEqual(client_method("_execute_freqtrade_min_backtest")(fake, "legacy", self.old_params),
            client_method("_execute_freqtrade_min_backtest", self.baseline_client)(fake, "legacy", self.old_params))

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



    def producer_fixture(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve() / ("native-cost-" + m.sha(self.context.claim_id.encode())[:24])
        root.mkdir()
        current = (self.context.claim_id, self.context.worker_generation, self.context.package_sha256,
                   self.context.worker_source_sha256, "e"*64)
        plan = {"root": root, "params": self.params, "request_raw": self.request,
                "task_id": self.context.task_id, "context": current, "manifest": {},
                "timeout": 60, "route": {"workspace": self.context.workspace, "cwd": self.context.workspace}}
        m.persist_original(root / "observation.json", self.observation)
        for relative, raw in self.sources.items():
            m.persist_original(root / ("source-" + Path(relative).name), raw)
        outcome = {"schema": m.PRODUCER, "context": m.context_fields(self.context),
                   "normal_return": True, "exit_code": 0, "exception_type": None,
                   "capture_complete": True, "observation_sha256": m.sha(self.observation)}
        m.persist_original(root / "outcome.json", m.canonical(outcome))
        import importlib.util
        spec = importlib.util.spec_from_file_location("cost_job_fixture", REPO / "tests/test_process_scope_exit.py")
        fixture = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fixture)
        case = fixture.ScopeExitTests()
        try:
            scope, _ = case.job_scope(root=fixture.Root(0))
            tree = scope.finish(timeout=.05)
        finally:
            case.doCleanups()
        process = {"returncode": 0, "timeout": False, "provider_returned": True,
                   "tree_exit_confirmed": True, "tree_exit_receipt": tree,
                   "started_at": datetime.fromtimestamp(self.context.window[0], timezone.utc).isoformat(),
                   "finished_at": datetime.fromtimestamp(self.context.window[1], timezone.utc).isoformat()}
        uploads = []
        def upload(task_id, path, kind):
            raw = Path(path).read_bytes()
            uploads.append((task_id, path, kind, raw))
            return {"status": "stored", "file_id": "SYNTHETIC-" + str(len(uploads)),
                    "size_bytes": len(raw), "content_sha256": m.sha(raw)}
        worker = SimpleNamespace(upload_evidence=upload)
        return plan, process, worker, uploads

    def test_producer_two_uploads_then_same_worker_hub_recovery(self):
        plan, process, worker, uploads = self.producer_fixture()
        with patch.object(m, "live_context", return_value=plan["context"]):
            result = m.finalize_producer(worker, plan, self.snapshot, m.canonical(self.audit),
                                        self.summary, process, True, "")
        self.assertTrue(result["status_ok"], result)
        self.assertEqual(result["structured_backtest_result"], self.summary)
        self.assertFalse(result["promotion_decision"]["promote_candidate"])
        self.assertEqual([x[2] for x in uploads],
                         ["freqtrade_native_cost_sources_v2", "freqtrade_native_cost_settlement_v2"])
        authority = m.SourceAuthority(**dict(result["source_authority"],
                                            window=tuple(result["source_authority"]["window"])))
        hub = artifact.settle_versioned_cost_originals(uploads[0][3], uploads[1][3],
            original_authority=authority, capsule_receipt=result["capsule_receipt"],
            report_receipt=result["report_receipt"])
        self.assertTrue(hub["conformant"], hub)
        self.assertEqual(hub["source_authority"], result["source_authority"])
        self.assertEqual(hub["financial_status"], "HELD")
        self.assertFalse(hub["runtime_authorization"])
        recovered = client_method("_consume_versioned_cost_originals")(
            object(), uploads[0][3], original_authority=authority, stored_receipt=result["capsule_receipt"],
            settlement_raw=uploads[1][3], settlement_receipt=result["report_receipt"])
        self.assertEqual(recovered, hub)
        changed = replace(authority, worker_generation="recovery-current-generation")
        self.assertFalse(artifact.settle_versioned_cost_originals(uploads[0][3], uploads[1][3],
            original_authority=changed, capsule_receipt=result["capsule_receipt"],
            report_receipt=result["report_receipt"])["conformant"])

    def test_producer_queued_duplicate_wrongsize_or_second_upload_error_keeps_partial(self):
        for stage, response in ((0, {"status": "queued"}), (1, {"status": "queued"}),
                                (1, {"status": "stored", "file_id": "duplicate_local"}),
                                (1, {"status": "stored", "size_bytes": 1}), (1, RuntimeError("TEST"))):
            with self.subTest(stage=stage, response=type(response).__name__):
                plan, process, worker, uploads = self.producer_fixture()
                original = worker.upload_evidence
                counter = [0]
                def upload(*args):
                    index = counter[0]
                    counter[0] += 1
                    receipt = original(*args)
                    if index == stage:
                        if isinstance(response, Exception):
                            raise response
                        receipt.update(response)
                    return receipt
                worker.upload_evidence = upload
                with patch.object(m, "live_context", return_value=plan["context"]):
                    result = m.finalize_producer(worker, plan, self.snapshot, m.canonical(self.audit),
                                                self.summary, process, True, "")
                self.assertFalse(result["status_ok"], result)
                self.assertTrue((plan["root"] / "originals.zip").exists())
                self.assertTrue((plan["root"] / "settlement.json").exists())

    def test_return_exception_tree_and_parent_guards_override_complete_cashflow(self):
        for parent_ok, reason in ((False, ""), (True, "preexisting_failure")):
            plan, process, worker, uploads = self.producer_fixture()
            with patch.object(m, "live_context", return_value=plan["context"]):
                result = m.finalize_producer(worker, plan, self.snapshot, m.canonical(self.audit),
                                            self.summary, process, parent_ok, reason)
            self.assertFalse(result["status_ok"])
        for change in ({"returncode": 1}, {"provider_returned": False}, {"timeout": True},
                       {"tree_exit_confirmed": False}, {"provider_error_type": "OSError"}):
            with self.subTest(change=change):
                plan, process, worker, uploads = self.producer_fixture()
                process.update(change)
                with patch.object(m, "live_context", return_value=plan["context"]):
                    result = m.finalize_producer(worker, plan, self.snapshot, m.canonical(self.audit),
                                                self.summary, process, True, "")
                self.assertFalse(result["status_ok"])
                self.assertEqual(len(uploads), 2)
        for key, value in (("normal_return", False), ("exit_code", 1), ("exception_type", "OSError"),
                           ("capture_complete", False), ("observation_sha256", "0"*64)):
            plan, process, worker, uploads = self.producer_fixture()
            path = plan["root"] / "outcome.json"
            outcome = json.loads(path.read_bytes())
            path.write_bytes(m.canonical(outcome | {key: value}))
            with patch.object(m, "live_context", return_value=plan["context"]):
                result = m.finalize_producer(worker, plan, self.snapshot, m.canonical(self.audit),
                                            self.summary, process, True, "")
            self.assertFalse(result["status_ok"], key)

    def test_persistence_failure_or_claim_change_never_settles(self):
        for filename in ("originals.zip", "settlement.json"):
            plan, process, worker, uploads = self.producer_fixture()
            persist = m.persist_original
            def fail(path, raw):
                if Path(path).name == filename:
                    raise OSError("SYNTHETIC_DISK")
                return persist(path, raw)
            with patch.object(m, "live_context", return_value=plan["context"]), \
                 patch.object(m, "persist_original", side_effect=fail):
                result = m.finalize_producer(worker, plan, self.snapshot, m.canonical(self.audit),
                                            self.summary, process, True, "")
            self.assertFalse(result["status_ok"])
            self.assertEqual(result["failure_stage"], "persist_capsule" if filename == "originals.zip" else "persist_settlement")
        plan, process, worker, uploads = self.producer_fixture()
        with patch.object(m, "live_context", return_value=("OTHER",)):
            result = m.finalize_producer(worker, plan, self.snapshot, m.canonical(self.audit),
                                        self.summary, process, True, "")
        self.assertFalse(result["status_ok"])
        self.assertEqual(uploads, [])

    def test_child_finally_persists_normal_systemexit_and_exception_without_real_engine(self):
        import runpy
        for effect in (None, SystemExit(0), SystemExit(2), RuntimeError("SYNTHETIC_ENGINE")):
            with self.subTest(effect=type(effect).__name__):
                temp = tempfile.TemporaryDirectory()
                self.addCleanup(temp.cleanup)
                root = Path(temp.name).resolve() / ("native-cost-" + m.sha(self.context.claim_id.encode())[:24])
                root.mkdir()
                real_windows = m.PureWindowsPath
                def windows(path):
                    return real_windows(self.context.workspace if str(path) == str(Path(temp.name).resolve()) else path)
                context = m.context_fields(self.context)
                with patch.object(m, "PureWindowsPath", side_effect=windows), \
                     patch.object(m, "capture_loaded_runtime", return_value=(self.observation, self.sources)), \
                     patch.object(runpy, "run_path", return_value={"install_from_env": lambda: None}) as metadata, \
                     patch.object(runpy, "run_module", side_effect=effect) as engine, patch.object(sys, "argv", []):
                    if effect is None:
                        m.child_main(context, str(root), "FIXED_METADATA", ["backtesting"])
                    else:
                        with self.assertRaises(type(effect)):
                            m.child_main(context, str(root), "FIXED_METADATA", ["backtesting"])
                outcome = m.decode((root / "outcome.json").read_bytes())
                self.assertTrue(outcome["capture_complete"])
                self.assertEqual(outcome["normal_return"], effect is None or isinstance(effect, SystemExit) and effect.code == 0)
                self.assertEqual((root / "observation.json").read_bytes(), self.observation)
                engine.assert_called_once_with("freqtrade", run_name="__main__")
                metadata.assert_called_once_with("FIXED_METADATA")

    def test_child_capture_write_error_cannot_leave_success_outcome(self):
        import runpy
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve() / ("native-cost-" + m.sha(self.context.claim_id.encode())[:24])
        root.mkdir()
        real_windows = m.PureWindowsPath
        def windows(path):
            return real_windows(self.context.workspace if str(path) == str(Path(temp.name).resolve()) else path)
        original = m.persist_original
        def fail(path, raw):
            if Path(path).name.startswith("source-"):
                raise OSError("SYNTHETIC_DISK")
            original(path, raw)
        with patch.object(m, "PureWindowsPath", side_effect=windows), \
             patch.object(m, "capture_loaded_runtime", return_value=(self.observation, self.sources)), \
             patch.object(runpy, "run_path", return_value={"install_from_env": lambda: None}), \
             patch.object(runpy, "run_module", return_value=None), patch.object(sys, "argv", []), \
             patch.object(m, "persist_original", side_effect=fail):
            with self.assertRaises(OSError):
                m.child_main(m.context_fields(self.context), str(root), "FIXED_METADATA", ["backtesting"])
        outcome = m.decode((root / "outcome.json").read_bytes())
        self.assertFalse(outcome["capture_complete"])
        self.assertEqual(outcome["capture_error"], "OSError")

    def test_r3_child_first_object_and_secondary_errors(self):
        import runpy
        # Includes all child combinations from the frozen independent R2 review.
        for primary_type in (RuntimeError, KeyboardInterrupt, SystemExit, type(None)):
            for failure_stage in ("capture_loaded_runtime", "persist_capture", "persist_outcome"):
                with self.subTest(primary=primary_type.__name__, stage=failure_stage):
                    temp = tempfile.TemporaryDirectory()
                    self.addCleanup(temp.cleanup)
                    parent = Path(temp.name).resolve()
                    root = parent / ("native-cost-" + m.sha(self.context.claim_id.encode())[:24])
                    root.mkdir()
                    real_windows = m.PureWindowsPath
                    def windows(path):
                        return real_windows(self.context.workspace if str(path) == str(parent) else path)
                    primary = None if primary_type is type(None) else primary_type("PRIVATE_PRIMARY")
                    secondary = FileNotFoundError("PRIVATE_CAPTURE") if failure_stage == "capture_loaded_runtime" else OSError("PRIVATE_WRITE")
                    original = m.persist_original
                    calls = []
                    def persist(path, raw):
                        name = Path(path).name
                        calls.append(name)
                        if ((failure_stage == "persist_outcome" and name == "outcome.json") or
                                (failure_stage == "persist_capture" and name.startswith("source-"))):
                            raise secondary
                        return original(path, raw)
                    with patch.object(m, "PureWindowsPath", side_effect=windows), \
                         patch.object(runpy, "run_path", return_value={"install_from_env": lambda: None}), \
                         patch.object(runpy, "run_module", side_effect=primary) as engine, \
                         patch.object(m, "capture_loaded_runtime", return_value=(self.observation, self.sources),
                                      side_effect=secondary if failure_stage == "capture_loaded_runtime" else None) as capture, \
                         patch.object(m, "persist_original", side_effect=persist), patch.object(sys, "argv", []):
                        with self.assertRaises(BaseException) as caught:
                            m.child_main(m.context_fields(self.context), str(root), "FIXED_METADATA", ["backtesting"])
                    self.assertIs(caught.exception, secondary if primary is None else primary)
                    outcome = caught.exception.child_outcome
                    self.assertFalse(outcome["normal_return"])
                    expected_secondary = [] if primary is None else [{"stage": failure_stage, "exception_type": type(secondary).__name__}]
                    self.assertEqual(caught.exception.secondary_errors, expected_secondary)
                    self.assertEqual(outcome["secondary_errors"], expected_secondary)
                    self.assertNotIn("PRIVATE_", m.canonical(outcome).decode())
                    self.assertEqual(len(calls), len(set(calls)))
                    engine.assert_called_once()
                    capture.assert_called_once()
                    if failure_stage == "persist_outcome":
                        self.assertFalse((root / "outcome.json").exists())
                        self.assertTrue(outcome["capture_complete"])
                        self.assertEqual((root / "observation.json").read_bytes(), self.observation)
                        for name, raw in self.sources.items():
                            self.assertEqual((root / ("source-" + Path(name).name)).read_bytes(), raw)
                    else:
                        self.assertFalse(outcome["capture_complete"])
                        self.assertEqual(m.decode((root / "outcome.json").read_bytes()), outcome)

    def test_r3_successful_exit_does_not_mask_cleanup_and_first_capture_wins(self):
        import runpy
        for cli_exit in (None, SystemExit(0), SystemExit(None)):
            for capture_failed in (False, True):
                with self.subTest(exit=repr(cli_exit), capture_failed=capture_failed):
                    temp = tempfile.TemporaryDirectory()
                    self.addCleanup(temp.cleanup)
                    parent = Path(temp.name).resolve()
                    root = parent / ("native-cost-" + m.sha(self.context.claim_id.encode())[:24])
                    root.mkdir()
                    real_windows = m.PureWindowsPath
                    capture_error, write_error = FileNotFoundError("PRIVATE_CAPTURE"), OSError("PRIVATE_WRITE")
                    original = m.persist_original
                    def persist(path, raw):
                        if Path(path).name == "outcome.json":
                            raise write_error
                        return original(path, raw)
                    with patch.object(m, "PureWindowsPath", side_effect=lambda p: real_windows(self.context.workspace if str(p) == str(parent) else p)), \
                         patch.object(runpy, "run_path", return_value={"install_from_env": lambda: None}), \
                         patch.object(runpy, "run_module", side_effect=cli_exit), \
                         patch.object(m, "capture_loaded_runtime", return_value=(self.observation, self.sources),
                                      side_effect=capture_error if capture_failed else None), \
                         patch.object(m, "persist_original", side_effect=persist), patch.object(sys, "argv", []):
                        with self.assertRaises(BaseException) as caught:
                            m.child_main(m.context_fields(self.context), str(root), "FIXED_METADATA", ["backtesting"])
                    self.assertIs(caught.exception, capture_error if capture_failed else write_error)
                    self.assertFalse(caught.exception.child_outcome["normal_return"])
                    self.assertEqual(caught.exception.secondary_errors, [{"stage": "persist_outcome", "exception_type": "OSError"}] if capture_failed else [])
                    self.assertFalse((root / "outcome.json").exists())

    def test_r3_provider_first_object_and_safe_metadata_survive_process_write(self):
        import qf_freqtrade_candidate_health as health
        for primary_type in (KeyboardInterrupt, RuntimeError, type(None)):
            for write_failed in (False, True):
                with self.subTest(primary=primary_type.__name__, write_failed=write_failed):
                    plan, process, worker, uploads = self.producer_fixture()
                    plan["route"]["layout"] = {"python_exe": str(m.PREFIX / "Scripts/python.exe")}
                    process["stdout"] = "SAFE_COMPLETED_OUTPUT"
                    primary = None if primary_type is type(None) else primary_type("PRIVATE_PRIMARY")
                    if primary is not None:
                        primary.process_result = deepcopy(process)
                    secondary = OSError("PRIVATE_WRITE")
                    original = m.persist_original
                    with patch.object(m, "live_context", return_value=plan["context"]), \
                         patch.object(health, "bounded_process", side_effect=primary, return_value=process) as provider, \
                         patch.object(m, "persist_original", side_effect=secondary if write_failed else original) as persist:
                        if write_failed or primary_type is KeyboardInterrupt:
                            with self.assertRaises(BaseException) as caught:
                                m.run_producer(worker, plan, ["FIXED"], {})
                            self.assertIs(caught.exception, primary if primary is not None else secondary)
                            result = caught.exception.process_result
                            self.assertFalse(result["provider_returned"])
                            self.assertEqual(caught.exception.secondary_errors, [{"stage": "persist_process", "exception_type": "OSError"}] if primary is not None and write_failed else [])
                        else:
                            result = m.run_producer(worker, plan, ["FIXED"], {})
                            self.assertEqual(result["provider_returned"], primary is None)
                    self.assertEqual(result["tree_exit_receipt"], process["tree_exit_receipt"])
                    self.assertEqual(result["stdout"], "SAFE_COMPLETED_OUTPUT")
                    self.assertNotIn("PRIVATE_", m.canonical(result).decode())
                    self.assertEqual(uploads, [])
                    provider.assert_called_once()
                    persist.assert_called_once()
                    self.assertEqual((plan["root"] / "process.json").exists(), not write_failed)
                    if not write_failed:
                        self.assertEqual(m.decode((plan["root"] / "process.json").read_bytes()), result)

    def test_r4_strategy_source_aliases_block_before_prepare_or_resolver(self):
        import qf_freqtrade_runtime_binding as binding
        inputs = {"strategy_file": "/outside/strategy.py", "strategy_path": "/outside/strategy.py",
                  "strategy_file_url": "https://invalid.example/strategy.py",
                  "strategy_url": "https://invalid.example/strategy.py",
                  "strategy_file_content": "# SYNTHETIC_NOT_EXECUTED",
                  "strategy_file_base64": "IyBTWU5USEVUSUM=",
                  "strategy_file_content_base64": "IyBTWU5USEVUSUM="}
        for key, value in inputs.items():
            for supplied in (value, "", None):
                with self.subTest(key=key, supplied=supplied):
                    params = deepcopy(self.params)
                    params[key] = supplied
                    params["runtime_profile"] = binding.PROFILE
                    # Actual Cloud validator, not the independent review's stub.
                    m.validate_request(params)
                    if key != "strategy_path":
                        self.assertEqual(binding.task_profile(params), binding.PROFILE)
                    original = deepcopy(params)
                    resolver = unittest.mock.Mock(side_effect=AssertionError("RESOLVER_REACHED"))
                    worker = SimpleNamespace(_resolve_backtest_strategy=resolver)
                    with patch.object(m, "prepare_producer", side_effect=AssertionError("PREPARE_REACHED")) as prepare:
                        result = client_method("_run_structured_backtest")(worker, "synthetic", params)
                    self.assertTrue(result["preflight_blocked"])
                    self.assertFalse(result["engine_started"])
                    self.assertFalse(result["economic_outcome"])
                    self.assertFalse(result["external_fetch_allowed"])
                    self.assertEqual(result["failure_reason"], "cost_strategy_source_override_forbidden")
                    self.assertEqual(params, original)
                    prepare.assert_not_called()
                    resolver.assert_not_called()

    def test_r4_real_preflight_and_resolver_reproduce_frozen_client_gap(self):
        import platform
        import qf_freqtrade_runtime_binding as binding
        old_source = (OPTIONS.fixtures.parent.parent /
                      "cost-consumer-glue-r4/preimages/local_worker_client.py").read_text()
        self.assertEqual(m.sha(old_source.encode()), "7838d2848a032fbb9aac8bcf7b915ae9ebbe085c18ff7f753ddbf81982a0d4d2")
        class ReachedSource(Exception):
            pass
        node = next(n for n in ast.parse((REPO / "runtime/worker/qf_freqtrade_cost_consumer.py").read_text()).body
                    if isinstance(n, ast.FunctionDef) and n.name == "prepare_producer")
        end = next(i for i, n in enumerate(node.body) if isinstance(n, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == "package" for t in n.targets))
        # Only package/filesystem observation is replaced; all actual request,
        # Cloud contract, profile and finite-scope validation runs unchanged.
        node.body = node.body[:end] + [ast.Return(value=ast.Name(id="plan", ctx=ast.Load()))]
        plan = {"route": {"layout": {}}, "context": ("SYNTHETIC-claim",)}
        env = dict(m.__dict__, plan=plan)
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), "actual-preflight-prefix", "exec"), env)
        prefix = env["prepare_producer"]
        for key in ("strategy_file", "strategy_file_url", "strategy_url"):
            params = dict(self.params, runtime_profile=binding.PROFILE, timeout_seconds=60,
                          research_only=True, candidate_stage="discovery", live_forbidden=True,
                          dry_run_forbidden=True, auto_download_missing_data=False)
            params[key] = "/outside/strategy.py" if key == "strategy_file" else "https://invalid.example/strategy.py"
            for source in (old_source, None):
                with self.subTest(key=key, frozen_old=source is not None):
                    resolver = client_method("_resolve_backtest_strategy", old_source)
                    deploy = client_method("_deploy_strategy_payload_file", old_source)
                    network = unittest.mock.Mock(side_effect=ReachedSource("URL_SINK"))
                    hint = unittest.mock.Mock(side_effect=ReachedSource("FILE_HINT_SINK"))
                    deploy.__globals__.update(Request=lambda *a, **k: "SYNTHETIC_REQUEST", urlopen=network, VERSION="SYNTHETIC")
                    worker = SimpleNamespace(_prepare_research_input_artifact=lambda *a: {"requested": False},
                        _ensure_freqtrade_dirs=lambda *a: None, _sync_packaged_strategies=lambda *a: [],
                        _safe_identifier=lambda value, default: value, _resolve_strategy_file_hint=hint)
                    worker._deploy_strategy_payload_file = lambda *a: deploy(worker, *a)
                    worker._resolve_backtest_strategy = lambda *a, **k: resolver(worker, *a, **k)
                    with patch.object(platform, "system", return_value="Windows"), \
                         patch.object(m, "prepare_producer", side_effect=prefix) as prepare:
                        if source is not None:
                            with self.assertRaises(ReachedSource):
                                client_method("_run_structured_backtest", source)(worker, "synthetic", params)
                            prepare.assert_called_once()
                            (hint if key == "strategy_file" else network).assert_called_once()
                        else:
                            result = client_method("_run_structured_backtest")(worker, "synthetic", params)
                            self.assertTrue(result["preflight_blocked"])
                            self.assertEqual(result["failure_reason"], "cost_strategy_source_override_forbidden")
                            prepare.assert_not_called()
                            hint.assert_not_called()
                            network.assert_not_called()

    def test_r4_class_selection_and_legacy_strategy_sources_keep_original_route(self):
        class StopBeforeInputs(Exception):
            pass
        selectors = {"strategy_class": "SyntheticOnly", "class_name": "SyntheticOnly",
                     "strategy": "SyntheticOnly", "strategy_file_name": "SyntheticOnly.py",
                     "strategy_file_sha256": "a" * 64, "roi": 0.02, "stoploss": -0.03}
        params = deepcopy(self.params)
        params.update(selectors)
        original = deepcopy(params)
        with patch.object(m, "prepare_producer", side_effect=m.CostSourceError("FIXTURE_PREPARE_REACHED")) as prepare:
            result = client_method("_run_structured_backtest")(object(), "synthetic", params)
        self.assertEqual(result["failure_reason"], "FIXTURE_PREPARE_REACHED")
        prepare.assert_called_once()
        self.assertEqual(params, original)
        for key in ("strategy_file", "strategy_path", "strategy_file_url", "strategy_url",
                    "strategy_file_content", "strategy_file_base64", "strategy_file_content_base64"):
            with self.subTest(legacy_key=key):
                legacy_params = {"freqtrade_version": "2026.8", key: "SYNTHETIC_EXISTING_SOURCE"}
                for source in (None, self.baseline_client):
                    worker = SimpleNamespace(_prepare_research_input_artifact=unittest.mock.Mock(side_effect=StopBeforeInputs))
                    with patch.object(m, "prepare_producer") as prepare, self.assertRaises(StopBeforeInputs):
                        client_method("_run_structured_backtest", source)(worker, "legacy", legacy_params)
                    worker._prepare_research_input_artifact.assert_called_once_with("legacy", legacy_params)
                    prepare.assert_not_called()

    def test_command_keeps_original_isolated_bootstrap_and_one_cli(self):
        import qf_freqtrade_runtime_binding as binding
        plan, process, worker, uploads = self.producer_fixture()
        plan["route"].update(runtime_profile=binding.PROFILE,
            layout={"python_exe": str(m.PREFIX / "Scripts/python.exe")},
            launch_checks={"fixed": "a"*64}, expected_loaded={"TEST_ONLY": True})
        command = m.producer_command(plan, {"required": True, "all_ready": True}, ("backtesting", "--cache", "none"))
        self.assertEqual(command[:4], [str(m.PREFIX / "Scripts/python.exe"), "-I", "-B", "-c"])
        self.assertTrue(command[4].startswith(binding._BOOTSTRAP))
        self.assertIn("cost.child_main", command[4])
        self.assertEqual(command[6:], ["probe", "backtesting", "--cache", "none"])
        payload = m.decode(command[5].encode())
        self.assertNotIn("lease_token", payload["cost_context"])
        self.assertEqual(payload["cost_context"]["claim_id"], self.context.claim_id)
        self.assertEqual(payload["cost_metadata"], str(Path(m.__file__).resolve().parent / "qf_freqtrade_offline_metadata.py"))
        with self.assertRaises(m.CostSourceError):
            m.producer_command(plan, {"required": False, "all_ready": True}, ("backtesting",))

    def test_bounded_provider_normal_return_and_exception_are_distinct(self):
        import qf_freqtrade_candidate_health as health
        for error in (False, True):
            plan, process, worker, uploads = self.producer_fixture()
            plan["route"]["layout"] = {"python_exe": str(m.PREFIX / "Scripts/python.exe")}
            with patch.object(m, "live_context", return_value=plan["context"]), \
                 patch.object(health, "bounded_process") as run:
                if error:
                    exc = OSError("NOT_EXPORTED_SECRET_SENTINEL")
                    exc.process_result = process
                    run.side_effect = exc
                else:
                    run.return_value = process | {"_stdout_full": "SYNTHETIC", "_stderr_full": ""}
                result = m.run_producer(worker, plan, ["FIXED"], {"QF_TEST": "fixed", "HTTP_PROXY": "DROP"})
            self.assertEqual(result["provider_returned"], not error)
            self.assertNotIn("NOT_EXPORTED_SECRET_SENTINEL", m.canonical(result).decode())
            self.assertNotIn("HTTP_PROXY", run.call_args.kwargs["env"])
            self.assertIs(run.call_args.kwargs["require_tree_exit"], True)
            self.assertTrue((plan["root"] / "process.json").exists())



    def test_queued_first_upload_can_recover_only_with_later_exact_two_stored_originals(self):
        plan, process, worker, uploads = self.producer_fixture()
        original = worker.upload_evidence
        def upload(*args):
            ack = original(*args)
            return ack | {"status": "queued"} if len(uploads) == 1 else ack
        worker.upload_evidence = upload
        with patch.object(m, "live_context", return_value=plan["context"]):
            result = m.finalize_producer(worker, plan, self.snapshot, m.canonical(self.audit),
                                        self.summary, process, True, "")
        self.assertFalse(result["status_ok"])
        capsule, report_raw = uploads[0][3], uploads[1][3]
        report = m.decode(report_raw)
        self.assertEqual(report["initial_capsule_upload"]["status"], "queued")
        authority = m.SourceAuthority(**dict(report["authority"], window=tuple(report["authority"]["window"])))
        ack = {"status": "stored", "file_id": "SYNTHETIC-later-capsule",
               "size_bytes": len(capsule), "content_sha256": m.sha(capsule)}
        proof = {"status": "stored", "file_id": "SYNTHETIC-later-report",
                 "size_bytes": len(report_raw), "content_sha256": m.sha(report_raw)}
        recovered = m.settle_produced(capsule, report_raw, authority=authority,
                                      capsule_receipt=ack, report_receipt=proof)
        self.assertTrue(recovered["conformant"], recovered)
        self.assertEqual((plan["root"] / "settlement.json").read_bytes(), report_raw)
        self.assertFalse(m.settle_produced(capsule, report_raw, authority=authority,
            capsule_receipt=ack, report_receipt=proof | {"file_id": ack["file_id"]})["conformant"])

    def test_client_full_producer_route_and_legacy_structured_regression(self):
        from types import MethodType
        import qf_freqtrade_runtime_binding as binding
        plan, process, worker, uploads = self.producer_fixture()
        params = dict(self.params, runtime_profile=binding.PROFILE, timeout_seconds=60,
                      research_only=True, candidate_stage="discovery", live_forbidden=True,
                      dry_run_forbidden=True, auto_download_missing_data=False)
        plan.update(params=params, request_raw=m.canonical(params))
        base = plan["root"] / "layout"
        base.mkdir()
        layout = {key: base / key for key in ("install_base", "repo_dir", "venv_path", "user_data_path",
                  "data_path", "strategies_path", "config_path", "backtest_results_path",
                  "logs_path", "reports_path", "python_exe")}
        for key in ("user_data_path", "data_path", "strategies_path", "backtest_results_path"):
            layout[key].mkdir()
        exports = plan["root"] / "exports"
        exports.mkdir()
        resultfile = exports / self.snapshot["basename"]
        resultfile.write_bytes(self.archive)
        resultfile.with_suffix(".meta.json").write_bytes(m.canonical(self.metadata))
        auditfile = plan["root"] / "audit.json"
        auditfile.write_bytes(m.canonical(self.audit))
        launcher = plan["root"] / "unused-legacy-launcher.py"
        launcher.write_bytes(b"# test: never executed")
        meta = {"required": True, "all_ready": True,
                "environment": {"QF_FREQTRADE_OFFLINE_METADATA_BUNDLE": "SYNTHETIC_FIXED"},
                "runtime_audit_path": str(auditfile), "bundle_sha256": "a"*64,
                "execution_contract_sha256": "b"*64, "launcher_path": str(launcher)}
        plan["route"].update(layout={k: str(v) for k, v in layout.items()}, runtime_profile=binding.PROFILE,
                             launch_checks={"SYNTHETIC": "0"*64}, expected_loaded={"TEST": True})
        fake = worker
        fake._prepare_research_input_artifact = lambda *args: {"requested": False}
        fake._freqtrade_layout = lambda params: layout
        fake._ensure_freqtrade_dirs = lambda layout: None
        fake._resolve_backtest_strategy = lambda *args, **kwargs: ("SyntheticOnly", base / "strategy.py", {})
        fake._normalize_market_type = lambda *args: "futures"
        fake._normalize_pairs_for_market = lambda pairs, market: pairs
        fake._freqai_backtest_profile = lambda *args: {"enabled": False}
        fake._write_public_freqtrade_config = lambda *args: base / "config.json"
        fake._read_json_config_safe = lambda *args: {}
        fake._prepare_backtest_data = lambda *args: {"all_ready": True}
        fake._prepare_feature_sidecars = lambda *args: {"all_ready": True, "environment": {}}
        fake._prepare_deterministic_validator_metadata = lambda *args, **kwargs: meta
        fake._backtest_input_dataset_manifest = lambda *args: {}
        fake._freqtrade_execution_command = MethodType(client_method("_freqtrade_execution_command"), fake)
        fake._run_process = lambda *args, **kwargs: process | {"stdout": "", "stderr": ""}
        fake._latest_backtest_result_file = lambda *args, **kwargs: resultfile
        fake._backtest_export_diagnostics = lambda *args, **kwargs: {}
        fake._load_backtest_export_json = lambda *args, **kwargs: m.legacy.load_export_bytes(self.stats)
        fake._extract_backtest_metrics = MethodType(client_method("_extract_backtest_metrics"), fake)
        fake._extract_exit_reason_from_trade = lambda trade: ("unknown", "missing")
        fake._recover_exit_reason_counts_from_stdout = lambda raw: ({}, {})
        fake._native_profit_fields_for_json = m.legacy.native_profit_fields_for_json
        fake._futures_risk_evidence = lambda *args: {}
        fake._classify_backtest_failure = lambda *args: ""
        fake._metadata_compact_workspace = lambda *args: (None, None, auditfile)
        fake._base_freqtrade_checks = lambda *args: {k: True for k in
            ("no_exchange_key_confirmed", "no_dry_run_process", "no_live_process", "no_trade_process")}
        fake._decision_from_structured_backtest = lambda *args: {"promote_candidate": False}
        fake._safe_deterministic_metadata_error_observations = lambda *args: []
        fake._safe_deterministic_metadata_error_codes = lambda *args: []
        fake._cleanup_ephemeral_strategy_artifact = lambda *args: {}
        run = client_method("_run_structured_backtest")
        with patch.object(m, "prepare_producer", return_value=plan) as prepare, \
             patch.object(m, "run_producer", return_value=process) as child, \
             patch.dict(os.environ, {"QF_TEST_UNTRUSTED": "SYNTHETIC_DROP"}), \
             patch.object(m, "live_context", return_value=plan["context"]):
            result = run(fake, self.context.task_id, params)
        self.assertTrue(result["status_ok"], result)
        self.assertEqual(len(uploads), 2)
        prepare.assert_called_once_with(fake, self.context.task_id, params)
        child.assert_called_once()
        self.assertEqual(child.call_args.args[2][1:4], ["-I", "-B", "-c"])
        self.assertEqual(child.call_args.args[3], meta["environment"])
        self.assertNotIn("QF_TEST_UNTRUSTED", child.call_args.args[3])
        # Original legacy body really runs, not just an AST assertion.
        with patch.object(m, "prepare_producer", side_effect=AssertionError("legacy must not prepare")):
            new_legacy = run(fake, "LEGACY", deepcopy(self.old_params))
            old_legacy = client_method("_run_structured_backtest", self.baseline_client)(
                fake, "LEGACY", deepcopy(self.old_params))
        self.assertEqual(new_legacy, old_legacy)



    def test_prepare_binds_only_package_ready_and_live_claim_inputs(self):
        import platform
        import qf_freqtrade_candidate_observation as observation
        import qf_freqtrade_runtime_binding as binding
        import qf_freqtrade_staged_upgrade as staged
        from contextlib import ExitStack
        params = dict(self.params, runtime_profile=binding.PROFILE, timeout_seconds=60,
                      research_only=True, candidate_stage="discovery", live_forbidden=True,
                      dry_run_forbidden=True, auto_download_missing_data=False)
        names = ("qf_freqtrade_cost_consumer.py", "qf_native_execution_artifact.py",
                 "qf_freqtrade_core_maintenance.py", "qf_research_cashflow.py",
                 "qf_native_execution_contract.py", "qf_freqtrade_offline_metadata.py",
                 *m.TREE_PINS, *("freqtrade-cost-v2/" + n for n in m.PROVIDERS))
        rows = [{"path": n, "sha256": m.TREE_PINS.get(n, "a"*64)} for n in names]
        manifest = {"files": rows}
        identity = dict(identity_proven=True, runtime_source_hash="c"*64, disk_source_hash="c"*64,
                        manifest_source_hash="c"*64, package_hash="d"*64, manifest_identity_hash="e"*64)
        worker = SimpleNamespace(node_id="local-01", _runtime_source_hash="c"*64,
            _runtime_instance_id=self.context.worker_generation, config={"current_task": self.context.task_id},
            _current_claim_context={"task_id": self.context.task_id, "claim_id": self.context.claim_id,
                                    "worker_generation": self.context.worker_generation, "lease_token": "NOT_EXPORTED"},
            _identity_from_manifest=lambda *args, **kwargs: identity, _run_process=lambda *a, **k: None)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        workspace = Path(temp.name).resolve() / "workspace"
        route = {"candidate_path": str(m.CANDIDATE), "workspace": str(workspace), "cwd": str(workspace),
                 "layout": {}, "runtime_profile": binding.PROFILE}
        state = {"loaded": {"synthetic": True}}
        source_files = {p: {"sha256": m.sha(raw)} for p, raw in self.sources.items()}
        source_files.update({p: {"sha256": "f"*64} for p in
            ("freqtrade/__init__.py", "freqtrade/__main__.py", "ft_client/freqtrade_client/__init__.py")})
        policy, request, receipt, contract = {"volume_id": "FIXED_VOLUME"}, {}, {}, {}
        observed = {"ready_sha256": "f"*64, "venv_config": {"sha256": "a"*64},
                    "executables": {"candidate_python": {"sha256": "b"*64}}}
        reads = SimpleNamespace(document=lambda path, limit, **kwargs:
            (manifest, {}) if path.name == "worker_release_manifest.json" else (state, {"sha256": "f"*64}),
            file=lambda *args, **kwargs: ({}, b""))
        with ExitStack() as stack:
            stack.enter_context(patch.object(platform, "system", return_value="Windows"))
            stack.enter_context(patch.object(observation, "_Reads", return_value=reads))
            inputs = stack.enter_context(patch.object(observation, "_package_inputs",
                return_value=(policy, request, receipt, contract, m.CANDIDATE, source_files)))
            observe = stack.enter_context(patch.object(observation, "_candidate_observation", return_value=observed))
            resolver = stack.enter_context(patch.object(binding, "resolve_runtime_binding", return_value=route))
            stack.enter_context(patch.object(staged, "_volume_probe", return_value={
                "volume_id": "FIXED_VOLUME", "drive_type": 3, "boot_volume": False, "system_volume": False}))
            plan = m.prepare_producer(worker, self.context.task_id, params)
            self.assertEqual(plan["context"][0], self.context.claim_id)
            self.assertEqual((plan["root"] / "request.json").read_bytes(), m.canonical(params))
            self.assertNotIn("lease_token", m.canonical(plan["params"]).decode())
            self.assertEqual(plan["route"]["launch_checks"][str(staged._local_path(str(m.CANDIDATE)) / "state.json")], "f"*64)
            resolver.assert_called_once_with(binding.PROFILE, policy=policy, request=request, receipt=receipt,
                                             ready_state=state, task_id=self.context.task_id)
            inputs.assert_called_once_with(worker, reads)
            observe.assert_called_once()
            with self.assertRaises(FileExistsError):
                m.prepare_producer(worker, self.context.task_id, params)
            worker._current_claim_context["worker_generation"] = "CHANGED"
            with self.assertRaises(ValueError):
                m.prepare_producer(worker, self.context.task_id, params)
            worker._current_claim_context["worker_generation"] = self.context.worker_generation
            with patch.object(observation, "_candidate_observation", side_effect=ValueError("BAD_READY")):
                with self.assertRaises(ValueError):
                    m.prepare_producer(worker, self.context.task_id, params)
            manifest["files"] = rows[1:]
            with self.assertRaises(m.CostSourceError):
                m.prepare_producer(worker, self.context.task_id, params)
            for field, value in (("install_path", r"C:\OTHER"), ("runtime_records", {}),
                                  ("argv", []), ("runtime_profile", "004"), ("timeout_seconds", True),
                                  ("auto_download_missing_data", True)):
                with self.subTest(field=field):
                    with self.assertRaises(ValueError):
                        m.prepare_producer(worker, self.context.task_id, params | {field: value})

    def test_r1_pure_functions_preserved_except_updated_preflight_wording(self):
        old = (OPTIONS.fixtures.parent / "candidate/qf_freqtrade_cost_consumer.py").read_text()
        current = (REPO / "runtime/worker/qf_freqtrade_cost_consumer.py").read_text()
        def nodes(source):
            return {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(source).body
                    if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        for name, node in nodes(old).items():
            if name != "execution_held":
                with self.subTest(name=name):
                    self.assertEqual(node, nodes(current)[name])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--worker-package", type=Path, required=True)
    parser.add_argument("--preimages", type=Path, required=True)
    OPTIONS, rest = parser.parse_known_args()
    unittest.main(argv=[sys.argv[0], *rest], verbosity=2)
