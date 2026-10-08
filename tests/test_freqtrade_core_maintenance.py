"""Only typed contract/fault tests; never execute a Cloud module or child."""
import argparse
import ast
import base64
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import asdict, replace
import importlib.util
import json
import io
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
import zipfile
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "runtime/worker"))
import qf_freqtrade_core_maintenance as m

CLOUD = None
BRIDGE = None


def provider_path(name):
    path = REPO / "runtime/worker" / name
    if not path.is_file() or m.digest(path.read_bytes()) != m.TREE_PROVIDER_PINS[name]:
        raise AssertionError("Frozen r2 provider fixture unavailable: " + name)
    return path


def observed_tree_result(code=0, **options):
    """Actual frozen finish/query code, Galileo's isolated Job API doubles; no OS calls."""
    spec = importlib.util.spec_from_file_location("core_scope_test_fixture", REPO / "tests/test_process_scope_exit.py")
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    frozen_spec = importlib.util.spec_from_file_location("core_frozen_scope_fixture", provider_path("qf_process_scope.py"))
    fixture.scope_module = importlib.util.module_from_spec(frozen_spec)
    frozen_spec.loader.exec_module(fixture.scope_module)
    case = fixture.ScopeExitTests()
    try:
        scope, _ = case.job_scope(root=fixture.Root(code), **options)
        receipt = scope.finish(timeout=.05)
        return {"returncode": code, "timeout": False, "tree_exit_confirmed": receipt["tree_exit_confirmed"],
                "tree_exit_receipt": receipt}
    finally:
        case.doCleanups()


def inputs():
    manifest = (CLOUD / "delivery-manifest.json").read_bytes()
    return manifest, {row["path"][len(m.PREFIX):]:
                      (CLOUD / row["path"][len(m.PREFIX):]).read_bytes()
                      for row in json.loads(manifest)["files"]}


def bridge_inputs():
    root = BRIDGE or CLOUD.parent / "cloud-delivery-r5/cloud-payload"
    manifest = (root / "delivery-manifest.json").read_bytes()
    return manifest, {row["path"][len(m.BRIDGE_PREFIX):]:
                      (root / row["path"][len(m.BRIDGE_PREFIX):]).read_bytes()
                      for row in json.loads(manifest)["files"]}


def plan():
    candidate = m.PureWindowsPath(r"D:\quant-fabric\freqtrade-candidates\fixed")
    records = tuple(m.RuntimeRecord(version, str(root / ".venv/Scripts/python.exe"),
                                   "b" * 64, str(root), str(root / ".venv"))
                    for version, root in (("2026.8", m.OLD_REPO), ("2026.9", candidate)))
    return m.MaintenancePlan("typed-task", "claim", "generation", "a" * 64, "b" * 64,
                             "c" * 64, "d" * 64, r"D:\quant-fabric\freqtrade-runtime\fixed",
                             "qf-ft-core-fixed", records)


def successful():
    p = plan()
    artifacts = {}
    returned = {"schema": m.SCHEMA, "status": "COMPLETE_SYNTHETIC_CORE_ENGINEERING",
                "economic_evidence": False, "production_execution": False, "slots": [],
                "comparisons": [{"rows": rows, "repeat": repeat,
                                 "exact_native_equal": {k: True for k in m.EQUAL_KEYS}}
                                for rows, repeat in m.GROUPS]}
    strategy = (CLOUD / "runtime/worker/qf_freqtrade_engineering_strategy.py").read_bytes()
    for runtime in p.runtimes:
        base = runtime.version + "/"
        artifacts[base + "stdout.txt"] = b""
        artifacts[base + "stderr.txt"] = b""
        artifacts[base + "strategy/qf_freqtrade_engineering_strategy.py"] = strategy
        artifacts[base + "capsule.json"] = m.canonical({
            "runtime": asdict(runtime),
            "module_sha256": m.RUNTIME_PINS["qf_freqtrade_backtesting_compare.py"]})
        child = {"schema": m.SCHEMA, "status": returned["status"], "complete": True,
                 "recipe_id": m.INPUT_ID, "runtime": asdict(runtime), "runs": [],
                 "economic_evidence": False, "production_execution": False,
                 "full_core_backtest": True, "cache": "none", "audit_events": []}
        for rows, repeat in m.GROUPS:
            name = f"exports/rows-{rows}-repeat-{repeat}.json"
            raw = m.canonical({"rows": rows, "repeat": repeat, "native_trade_list": [{}],
                "native_result_dataframe": [{}], "diagnostics": [{"consistent": True}],
                "native_counters": {}, "native_final_balance": 10000, "funding_calls": [],
                "complete_engine_path": True, "database_use": False,
                "economic_evidence": False, "cache": "none"})
            artifacts[base + name] = raw
            child["runs"].append({"path": name, "size_bytes": len(raw), "sha256": m.digest(raw)})
        raw = m.canonical(child)
        artifacts[base + "result.json"] = raw
        returned["slots"].append({"version": runtime.version, "status": "COLLECTED",
                                 "exit_confirmed": True, "exit_code": 0, "result_sha256": m.digest(raw)})
    artifacts["receipt.json"] = m.canonical(returned)
    return p, returned, artifacts


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.params = {"core_maintenance": m.CONTRACT, "input_id": m.INPUT_ID}

    def test_fixed_contract(self):
        m.validate_params(self.params)
        self.assertEqual(plan().core_request()["timeout_seconds"], 120)
        self.assertEqual(plan().core_request()["input_id"], m.INPUT_ID)

    def test_no_task_execution_or_runtime_overrides(self):
        for key in ("argv", "path", "sha256", "runtime_records", "run_name", "timeout_seconds",
                    "package_hash", "claim", "generation", "financial_gate", "workspace"):
            with self.subTest(key=key), self.assertRaises(m.CoreMaintenanceError):
                m.validate_params({**self.params, key: "attacker"})

    def test_exact_input_and_contract_required(self):
        for key in self.params:
            with self.assertRaises(m.CoreMaintenanceError):
                m.validate_params({**self.params, key: "other"})

    def test_strict_boolean_guards(self):
        for value in (False, 1, "true", None):
            with self.subTest(value=value), self.assertRaises(m.CoreMaintenanceError):
                m.validate_params({**self.params, "live_forbidden": value})

    def context(self):
        worker = SimpleNamespace(node_id="local-01", config={"current_task": "typed-task"},
            _current_claim_context={"task_id": "typed-task", "claim_id": "claim",
                                    "lease_token": "SECRET_TEST_TOKEN", "worker_generation": "gen"},
            _runtime_instance_id="gen", _runtime_source_hash="a" * 64)
        identity = {"identity_proven": True, "runtime_source_hash": "a" * 64,
                    "disk_source_hash": "a" * 64, "manifest_source_hash": "a" * 64,
                    "package_hash": "b" * 64, "manifest_identity_hash": "c" * 64}
        return worker, identity

    def test_live_claim_pins_no_token_export_or_fixed_generation(self):
        worker, identity = self.context()
        value = m.current_context("typed-task", worker, identity)
        self.assertNotIn("SECRET_TEST_TOKEN", str(value))
        worker._runtime_instance_id = worker._current_claim_context["worker_generation"] = "later-legitimate-gen"
        self.assertEqual(m.current_context("typed-task", worker, identity)[1], "later-legitimate-gen")

    def test_missing_claim_stale_generation_and_wrong_task_rejected(self):
        for key in ("task_id", "claim_id", "lease_token", "worker_generation"):
            worker, identity = self.context()
            worker._current_claim_context[key] = ""
            with self.subTest(key=key), self.assertRaises(m.CoreMaintenanceError):
                m.current_context("typed-task", worker, identity)

    def test_unproved_package_and_source_mismatch_rejected(self):
        for key in ("identity_proven", "runtime_source_hash", "disk_source_hash",
                    "manifest_source_hash", "package_hash", "manifest_identity_hash"):
            worker, identity = self.context()
            identity[key] = False if key == "identity_proven" else ""
            with self.subTest(key=key), self.assertRaises(m.CoreMaintenanceError):
                m.current_context("typed-task", worker, identity)

    def test_wrong_platform_never_reads_worker_or_spawns(self):
        with patch.object(m.platform, "system", return_value="Darwin"):
            held = m.run_maintenance("typed-task", self.params, worker=object())
        self.assertFalse(held["status_ok"])
        self.assertFalse(held["engine_run"])
        self.assertFalse(held["os_sandbox_claimed"])

    def test_unpublished_outer_never_launches_or_admits(self):
        with patch.object(m, "prepare_maintenance", return_value=plan()), patch.object(m, "bounded_process") as run:
            held = m.run_maintenance("typed-task", self.params, worker=object())
        run.assert_not_called()
        self.assertEqual(held["failure_reason"], "outer_delivery_unpublished")
        self.assertFalse(held["status_ok"])
        self.assertFalse(held["financial_gate_passed"])

    def test_frozen_eleven_files_six_runtime_closure(self):
        raw, files = inputs()
        profiles = m.validate_delivery(raw, files)
        self.assertEqual(len(files), 11)
        self.assertEqual(len(m.RUNTIME_PINS), 6)
        self.assertEqual(set(profiles) - {"strategy_sha256", "micro_helper_sha256"}, {"2026.8", "2026.9"})

    def test_missing_same_named_or_modified_cloud_dependencies_rejected(self):
        raw, originals = inputs()
        for name in originals:
            files = dict(originals)
            files[name] += b" "
            with self.subTest(name=name), self.assertRaises(m.CoreMaintenanceError):
                m.validate_delivery(raw, files)
        with self.assertRaises(m.CoreMaintenanceError):
            m.validate_delivery(raw + b" ", originals)

    def test_real_read_interface_rejects_symlink_and_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source"
            path.write_bytes(b"wrong")
            reads = m.observation._Reads()
            with self.assertRaises(ValueError):
                reads.file(path, 10, expected="a" * 64)
            link = Path(directory) / "link"
            link.symlink_to(path)
            with self.assertRaises(ValueError):
                reads.file(link, 10)


class OutcomeTests(unittest.TestCase):
    def setUp(self):
        self.plan, self.returned, self.artifacts = successful()

    def consume(self, exception=None):
        return m.consume_outcome(self.plan, final_return=self.returned,
                                 final_exception=exception, artifacts=self.artifacts)

    def sync(self):
        self.artifacts["receipt.json"] = m.canonical(self.returned)

    def test_full_original_bytes_return_without_financial_or_runtime_acceptance(self):
        result = self.consume()
        self.assertTrue(result["status_ok"], result)
        self.assertFalse(result["runtime_qualified"])
        self.assertFalse(result["financial_gate_passed"])
        restored = {r["path"]: base64.b64decode(r["content_base64"]) for r in result["artifacts"]}
        self.assertEqual(restored, self.artifacts)
        self.assertEqual(len(restored), 23)

    def test_complete_file_never_overrides_final_exception(self):
        for error in (RuntimeError("SECRET_TEST_TOKEN"), KeyboardInterrupt(), SystemExit(0)):
            result = self.consume(error)
            self.assertFalse(result["status_ok"])
            self.assertEqual(result["failure_reason"], "parent_raised")
            self.assertEqual(len(result["artifacts"]), 23)
            self.assertNotIn("SECRET_TEST_TOKEN", json.dumps(result))

    def test_held_unknown_partial_return_cannot_use_complete_disk(self):
        for status in ("HELD", "UNKNOWN", "PRECHECK"):
            self.returned["status"] = status
            self.assertFalse(self.consume()["status_ok"])

    def test_final_return_disk_disagreement_rejected(self):
        self.returned["wall_seconds"] = 1
        self.assertEqual(self.consume()["failure_reason"], "final_return_disk_mismatch")

    def test_literal_true_all_six_fields_all_six_groups(self):
        original = deepcopy(self.returned)
        for index in range(6):
            for field in m.EQUAL_KEYS:
                for value in (False, None, 1, "true"):
                    self.returned = deepcopy(original)
                    self.returned["comparisons"][index]["exact_native_equal"][field] = value
                    self.sync()
                    self.assertFalse(self.consume()["status_ok"])

    def test_missing_extra_or_reordered_group_rejected(self):
        original = deepcopy(self.returned)
        for value in (original["comparisons"][:-1], list(reversed(original["comparisons"])),
                      original["comparisons"] + [original["comparisons"][0]]):
            self.returned = deepcopy(original)
            self.returned["comparisons"] = value
            self.sync()
            self.assertFalse(self.consume()["status_ok"])

    def test_boolean_repeat_alias_rejected(self):
        self.returned["comparisons"][0]["repeat"] = False
        self.sync()
        self.assertFalse(self.consume()["status_ok"])

    def test_missing_or_extra_equality_key_rejected(self):
        equal = self.returned["comparisons"][0]["exact_native_equal"]
        del equal["diagnostics"]
        self.sync()
        self.assertFalse(self.consume()["status_ok"])
        equal["diagnostics"] = True
        equal["invented"] = True
        self.sync()
        self.assertFalse(self.consume()["status_ok"])

    def test_exit_unconfirmed_nonzero_or_bool_rejected(self):
        for field, value in (("exit_confirmed", 1), ("exit_code", 1), ("exit_code", False)):
            original = deepcopy(self.returned)
            self.returned["slots"][0][field] = value
            self.sync()
            self.assertFalse(self.consume()["status_ok"])
            self.returned = original

    def test_every_missing_original_artifact_rejected(self):
        for name in list(self.artifacts):
            raw = self.artifacts.pop(name)
            self.assertFalse(self.consume()["status_ok"], name)
            self.artifacts[name] = raw

    def test_export_tampering_rejected(self):
        key = "2026.9/exports/rows-96-repeat-0.json"
        self.artifacts[key] += b" "
        self.assertEqual(self.consume()["failure_reason"], "native_export_pin")

    def test_path_escape_and_oversize_refused_not_truncated(self):
        for name in ("../secret", "/absolute", "C:/secret", "a/../b", "a//b"):
            with self.assertRaises(m.CoreMaintenanceError):
                m._archive({name: b"data"})
        with self.assertRaises(m.CoreMaintenanceError):
            m._archive({"result.json": b"x" * (m.MAX_FILE + 1)})

    def test_failure_artifacts_not_discarded(self):
        self.artifacts = {"receipt.json": b'{"status":"COMPLETE_SYNTHETIC_CORE_ENGINEERING"}',
                          "2026.9/stderr.txt": b"typed original failure"}
        result = self.consume(RuntimeError())
        self.assertFalse(result["status_ok"])
        self.assertEqual(len(result["artifacts"]), 2)

    def test_false_native_values_with_true_summary_rejected(self):
        path = "2026.9/exports/rows-96-repeat-0.json"
        export = m.document(self.artifacts[path])
        export["native_final_balance"] = 9999
        self.artifacts[path] = m.canonical(export)
        child_path = "2026.9/result.json"
        child = m.document(self.artifacts[child_path])
        child["runs"][0].update(sha256=m.digest(self.artifacts[path]), size_bytes=len(self.artifacts[path]))
        self.artifacts[child_path] = m.canonical(child)
        self.returned["slots"][1]["result_sha256"] = m.digest(self.artifacts[child_path])
        self.sync()
        self.assertEqual(self.consume()["failure_reason"], "native_exports_disagree")

    def test_child_audit_failure_even_with_complete_rejected(self):
        path = "2026.9/result.json"
        child = m.document(self.artifacts[path])
        child["audit_events"] = [{"event": "socket.__new__"}]
        self.artifacts[path] = m.canonical(child)
        self.returned["slots"][1]["result_sha256"] = m.digest(self.artifacts[path])
        self.sync()
        self.assertEqual(self.consume()["failure_reason"], "child_scope_or_audit")

    def test_duplicate_keys_and_nonfinite_rejected(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}'):
            with self.assertRaises(ValueError):
                m.document(raw)


class PreparationTests(unittest.TestCase):
    """Trust seams are doubles; actual frozen delivery bytes remain checked."""
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.worker, self.identity = ContractTests().context()
        self.worker._identity_from_manifest = lambda *args, **kwargs: deepcopy(self.identity)
        raw, files = bridge_inputs()
        self.contents = {"freqtrade-core-r2/" + name: data for name, data in files.items()}
        self.contents["freqtrade-core-r2/delivery-manifest.json"] = raw
        self.contents["qf_freqtrade_core_maintenance.py"] = Path(m.__file__).read_bytes()
        self.delivery = m.Delivery.published_bridge()
        self.contents[m.DELIVERY_FILE] = m.canonical(self.delivery.policy())
        for name in ("qf_freqtrade_candidate_health.py", "qf_process_scope.py"):
            self.contents[name] = provider_path(name).read_bytes()
        manifest = {"files": [{"path": name, "sha256": m.digest(data)}
                              for name, data in self.contents.items()]}
        self.package = Path(m.__file__).resolve().parent
        self.candidate = m.PureWindowsPath(r"D:\quant-fabric\freqtrade-candidates\2026.9-e31076b6e307a26c14a7-onsite-001")
        self.paths = []
        self.corrupt_ready = False
        self.drift = False
        self.missing_suffix = None
        fixture = self
        class Reads:
            def fail_missing(self, path):
                if fixture.missing_suffix and str(path).replace("\\", "/").endswith(fixture.missing_suffix):
                    raise FileNotFoundError(2, "SECRET_TEST_TOKEN", "/private/SECRET_TEST_TOKEN")

            def document(self, path, limit, expected=None):
                self.fail_missing(path)
                if path.name == "worker_release_manifest.json":
                    return manifest, {"sha256": "e" * 64}
                m.need(not fixture.corrupt_ready, "ready_required")
                return {"status": "READY"}, {"sha256": "d" * 64}

            def file(self, path, limit, *, capture=False, expected=None, category="bounded_file"):
                self.fail_missing(path)
                fixture.paths.append((str(path), expected))
                try:
                    name = path.relative_to(fixture.package).as_posix()
                except ValueError:
                    name = ""
                if name in fixture.contents:
                    data = fixture.contents[name]
                    m.need(m.digest(data) == expected, "package_file_drift")
                    return {"sha256": m.digest(data)}, data
                if name == "worker_release_manifest.json" and fixture.drift:
                    fixture.worker._current_claim_context["claim_id"] = "new-claim"
                return {"sha256": expected or "b" * 64}, b""
        for target, name, value in (
            (m.platform, "system", lambda: "Windows"),
            (m.observation, "_Reads", Reads),
            (m.observation, "_package_inputs", lambda worker, reads: ({}, {}, {}, {}, self.candidate, {})),
            (m.observation, "_candidate_observation", lambda *args: {"ready_sha256": "d" * 64}),
            (m.observation, "_no_lock", lambda *args: None),
            (m.binding, "resolve_runtime_binding", lambda *args, **kwargs:
                {"workspace": str(m.binding._workspace(m.observation.IDENTITY, kwargs["task_id"]))}),
        ):
            self.stack.enter_context(patch.object(target, name, value))

    def prepare(self):
        return m.prepare_maintenance("typed-task",
            {"core_maintenance": m.CONTRACT, "input_id": m.INPUT_ID}, worker=self.worker)

    def test_exact_old_and_ready_new_source_venv_pair_with_d_workspace(self):
        p = self.prepare()
        self.assertEqual(p.runtimes[0].source_root, str(m.OLD_REPO))
        self.assertEqual(p.runtimes[0].sys_prefix, str(m.OLD_REPO / ".venv"))
        self.assertEqual(p.runtimes[1].source_root, str(self.candidate / "repo"))
        self.assertEqual(p.runtimes[1].sys_prefix, str(self.candidate / ".venv"))
        self.assertEqual(m.PureWindowsPath(p.workspace_root).drive, "D:")
        self.assertEqual(p, self.prepare())
        self.assertNotIn("SECRET_TEST_TOKEN", str(asdict(p)))
        pins = json.loads(self.contents["freqtrade-core-r2/runtime/worker/qf_freqtrade_backtesting_profiles.json"])
        for runtime in p.runtimes:
            for relative, pin in pins[runtime.version]["pins"].items():
                self.assertIn((str(m.staged._local_path(str(m.PureWindowsPath(runtime.source_root) / relative))), pin),
                              self.paths)

    def test_missing_ready_preparation_refused(self):
        self.corrupt_ready = True
        with self.assertRaisesRegex(ValueError, "ready_required"):
            self.prepare()

    def test_missing_inputs_are_staged_and_redacted_without_launch(self):
        self.worker._current_claim_context.update(claim_id="1" * 32, worker_generation="2" * 32)
        self.worker._runtime_instance_id = "2" * 32
        cases = (
            ("worker_release_manifest.json", "package_manifest", "package/worker_release_manifest.json", False),
            (m.DELIVERY_FILE, "package_delivery", "package/" + m.DELIVERY_FILE, True),
            (m.OUTER_FILE, "package_delivery", "package/" + m.OUTER_FILE, True),
            ("state.json", "candidate_ready", "candidate/state.json", True),
            ("C:/quant-fabric/freqtrade/freqtrade/.venv/Scripts/python.exe",
             "runtime_interpreter_2026.8", "old_source/.venv/Scripts/python.exe", True),
            ("C:/quant-fabric/freqtrade/freqtrade/freqtrade/__init__.py",
             "runtime_source_2026.8", "old_source/freqtrade/__init__.py", True),
            (str(self.candidate).replace("\\", "/") + "/.venv/Scripts/python.exe",
             "runtime_interpreter_2026.9", "candidate/.venv/Scripts/python.exe", True),
        )
        for suffix, stage, relative, validated in cases:
            with self.subTest(stage=stage), patch.object(m, "bounded_process") as child:
                self.missing_suffix = suffix
                result = m.run_maintenance("typed-task", {
                    "core_maintenance": m.CONTRACT, "input_id": m.INPUT_ID}, worker=self.worker)
                diagnostic = result["preparation_diagnostic"]
                self.assertEqual(result["phase"], "HELD_PREPARATION")
                self.assertEqual(result["failure_reason"], "FileNotFoundError")
                self.assertFalse(result["launch_attempted"])
                self.assertFalse(result["execution_checks_passed"])
                self.assertEqual(diagnostic["stage"], stage)
                self.assertEqual(diagnostic["input"]["project_relative_path"], relative)
                self.assertEqual(diagnostic["input"]["status"], "FAILED")
                self.assertEqual(diagnostic["identity_validated"], validated)
                self.assertEqual(diagnostic["source_hash"], "a" * 64)
                self.assertEqual(diagnostic["claim_id"], "1" * 32)
                self.assertEqual(diagnostic["worker_generation"], "2" * 32)
                self.assertNotIn("SECRET_TEST_TOKEN", json.dumps(result))
                self.assertNotIn("/private/", json.dumps(result))
                child.assert_not_called()

    def test_unknown_helper_read_is_not_falsely_named_as_last_success(self):
        def failure(worker, reads):
            reads.file(self.package / m.DELIVERY_FILE, m.MAX_FILE,
                       expected=m.digest(self.contents[m.DELIVERY_FILE]))
            raise FileNotFoundError(2, "SECRET_TEST_TOKEN", "/private/not-an-input")
        with patch.object(m.observation, "_package_inputs", side_effect=failure):
            result = m.run_maintenance("typed-task", {
                "core_maintenance": m.CONTRACT, "input_id": m.INPUT_ID}, worker=self.worker)
        d = result["preparation_diagnostic"]
        self.assertEqual(d["stage"], "observation_package_inputs")
        self.assertEqual(d["input"]["status"], "COMPLETED")
        self.assertNotIn("not-an-input", json.dumps(result))

    def test_diagnostic_paths_do_not_escape_trusted_roots(self):
        d = m._PreparationTrace(self.worker)
        for p in (self.package / "../secret", Path("/private/secret"),
                  self.package / "bad name", self.package / "secret:token"):
            self.assertIsNone(d.relative(p))
        self.assertEqual(d.relative(self.package / "worker_release_manifest.json"),
                         "package/worker_release_manifest.json")

    def test_diagnostic_does_not_validate_stale_claim(self):
        self.worker._current_claim_context["worker_generation"] = "3" * 32
        result = m.run_maintenance("typed-task", {
            "core_maintenance": m.CONTRACT, "input_id": m.INPUT_ID}, worker=self.worker)
        d = result["preparation_diagnostic"]
        self.assertEqual(d["stage"], "package_identity")
        self.assertFalse(d["identity_validated"])
        self.assertEqual(d["claim_generation"], "3" * 32)
        self.assertNotIn("input", d)

    def test_instance_reader_real_missing_file_and_hash_checks(self):
        # Restore the real reader locally; no global patch or native process is needed.
        spec = importlib.util.spec_from_file_location("core_diagnostic_observation_fixture", m.observation.__file__)
        original = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(original)
        with tempfile.TemporaryDirectory() as temp, patch.object(m.observation, "_Reads", original._Reads):
            root = Path(temp).resolve()
            d = m._PreparationTrace(self.worker)
            d.roots = [("package", root)]
            d.stage("package_manifest")
            reader = m._preparation_reads(d)
            with self.assertRaises(FileNotFoundError):
                reader.document(root / "worker_release_manifest.json", m.MAX_FILE)
            self.assertEqual(d.value["input"], {
                "project_relative_path": "package/worker_release_manifest.json",
                "operation": "document", "status": "FAILED"})
            path = root / "source.py"
            path.write_bytes(b"source")
            with self.assertRaisesRegex(ValueError, "file_hash_mismatch"):
                reader.file(path, m.MAX_FILE, expected="0" * 64)
            self.assertEqual(d.value["input"]["expected_sha256"], "0" * 64)
            self.assertEqual(d.value["input"]["status"], "FAILED")
            reader.file(path, m.MAX_FILE, expected=m.digest(b"source"))
            self.assertEqual(d.value["input"]["status"], "COMPLETED")

    def test_changed_claim_during_preparation_refused(self):
        self.drift = True
        with self.assertRaisesRegex(ValueError, "claim_or_package_changed"):
            self.prepare()

    def test_current_source_or_package_drift_refused(self):
        calls = []
        def identity(*args, **kwargs):
            value = deepcopy(self.identity)
            calls.append(1)
            if len(calls) > 1:
                value["package_hash"] = "f" * 64
            return value
        self.worker._identity_from_manifest = identity
        with self.assertRaisesRegex(ValueError, "claim_or_package_changed"):
            self.prepare()

    def test_same_task_new_claim_gets_new_run_not_overwrite(self):
        first = self.prepare()
        self.worker._current_claim_context["claim_id"] = "later-claim"
        second = self.prepare()
        self.assertEqual(first.workspace_root, second.workspace_root)
        self.assertNotEqual(first.run_name, second.run_name)



class ExecutionTests(unittest.TestCase):
    """Real local files/ZIP, stubbed preparation, identity and process launch only."""
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        base, self.returned, self.originals = successful()
        self.plan = replace(base, delivery=replace(base.delivery, outer_sha256="f" * 64))
        self.params = {"core_maintenance": m.CONTRACT, "input_id": m.INPUT_ID}
        self.stack.enter_context(patch.object(m, "prepare_maintenance", return_value=self.plan))
        self.check = self.stack.enter_context(patch.object(m, "_recheck"))
        self.stack.enter_context(patch.object(m.staged, "_local_path", return_value=self.root))
        self.process = {"returncode": 0, "timeout": False, "_stdout_full": "outer output",
                        "_stderr_full": ""}
        self.kind = "RETURN"
        self.no_outcome = False
        self.launch = self.stack.enter_context(patch.object(m, "bounded_process", side_effect=self.fake_child))

    def fake_child(self, argv, **kwargs):
        self.argv, self.kwargs = argv, kwargs
        capsule_path = Path(argv[-2])
        self.cap = json.loads(capsule_path.read_bytes())
        run = self.root / self.plan.run_name
        run.mkdir()
        for name, raw in self.originals.items():
            path = run / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        if not self.no_outcome:
            outcome = {"schema": "qf_core_outer_outcome_v1", "capsule_sha256": argv[-1],
                "kind": self.kind, "final_return": self.returned if self.kind == "RETURN" else None,
                "exception_type": "KeyboardInterrupt" if self.kind == "EXCEPTION" else None,
                "call_seconds": .01}
            (capsule_path.parent / "call-outcome.json").write_bytes(m.canonical(outcome))
        return self.process

    def run_adapter(self):
        return m.run_maintenance(self.plan.task_id, self.params, worker=object())

    def unpack(self, result):
        cap = result["artifact_capsule"]
        raw = Path(cap["path"]).read_bytes()
        self.assertEqual(cap["size_bytes"], len(raw))
        self.assertEqual(cap["sha256"], m.digest(raw))
        self.assertLess(len(raw), m.MAX_CAPSULE)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            return {name: archive.read(name) for name in archive.namelist()}

    def test_fixed_launch_actual_outcome_original_zip_but_no_tree_or_transfer_pass(self):
        with patch.dict(os.environ, {"SECRET_TEST_TOKEN": "must-not-inherit", "HTTP_PROXY": "secret"}):
            result = self.run_adapter()
        self.assertTrue(result["comparison_compatible"], result)
        self.assertFalse(result["status_ok"])
        self.assertIsNone(result["tree_exit_confirmed"])
        self.assertIsNone(result["original_transfer_confirmed"])
        self.assertEqual(self.argv[:3], [self.plan.runtimes[0].python, "-I", "-B"])
        self.assertTrue(self.argv[3].endswith(m.OUTER_FILE))
        self.assertEqual(self.argv[4], "--fixed-core-child")
        self.assertEqual(self.kwargs["timeout"], 150)
        self.assertEqual(self.kwargs["cwd"], self.root / (self.plan.run_name + "-outer"))
        self.assertNotIn("SECRET_TEST_TOKEN", self.kwargs["env"])
        self.assertNotIn("HTTP_PROXY", self.kwargs["env"])
        self.assertNotIn("PYTHONPATH", self.kwargs["env"])
        self.assertEqual(set(self.cap), {"schema", "binding", "request", "runtime_records",
                                        "workspace_root", "delivery"})
        self.assertEqual(self.cap["request"], self.plan.core_request())
        self.assertEqual(self.cap["runtime_records"], [asdict(r) for r in self.plan.runtimes])
        files = self.unpack(result)
        self.assertEqual({k[5:]: v for k, v in files.items() if k.startswith("core/")}, self.originals)
        self.assertTrue(result["inventory_complete"])
        self.assertTrue(result["artifact_capsule"]["snapshot_only"])
        inventory = json.loads(files["inventory.json"])
        for entry in inventory["files"]:
            self.assertEqual(m.digest(files[entry["path"]]), entry["sha256"])
        self.assertNotIn("content_base64", json.dumps(result))
        self.assertEqual(json.loads(files["outer/call-outcome.json"])["final_return"], self.returned)
        self.assertFalse(result["automatic_retry"])

    def test_existing_attempt_blocks_reexecution_without_overwrite(self):
        first = self.run_adapter()
        saved = Path(first["artifact_capsule"]["path"]).read_bytes()
        second = self.run_adapter()
        self.assertFalse(second["launch_attempted"])
        self.assertEqual(self.launch.call_count, 1)
        self.assertEqual(Path(first["artifact_capsule"]["path"]).read_bytes(), saved)

    def test_missing_outcome_never_substitutes_complete_receipt(self):
        self.no_outcome = True
        result = self.run_adapter()
        self.assertFalse(result["comparison_compatible"])
        self.assertEqual(result["phase"], "UNKNOWN_EXECUTION")
        self.assertEqual(self.unpack(result)["core/receipt.json"], self.originals["receipt.json"])

    def test_actual_exception_beats_complete_disk_and_is_preserved(self):
        self.kind = "EXCEPTION"
        result = self.run_adapter()
        self.assertEqual(result["final_exception_type"], "KeyboardInterrupt")
        self.assertFalse(result["comparison_compatible"])
        self.assertEqual(len([k for k in self.unpack(result) if k.startswith("core/")]), 23)

    def test_unknown_return_never_becomes_pass(self):
        self.kind = "UNKNOWN"
        result = self.run_adapter()
        self.assertFalse(result["comparison_compatible"])
        self.assertEqual(result["outcome_kind"], "UNKNOWN")

    def test_timeout_even_with_complete_result_is_unknown(self):
        self.process["timeout"] = True
        result = self.run_adapter()
        self.assertFalse(result["comparison_compatible"])
        self.assertEqual(result["phase"], "UNKNOWN_EXECUTION")
        self.assertIn("core/receipt.json", self.unpack(result))

    def test_nonzero_and_boolean_rc_refused(self):
        self.process["returncode"] = False
        result = self.run_adapter()
        self.assertFalse(result["comparison_compatible"])
        self.assertEqual(result["phase"], "UNKNOWN_EXECUTION")

    def test_runner_exception_preserves_partial_artifacts(self):
        def broken(*args, **kwargs):
            self.fake_child(*args, **kwargs)
            raise RuntimeError("SECRET_TEST_TOKEN")
        self.launch.side_effect = broken
        result = self.run_adapter()
        self.assertFalse(result["comparison_compatible"])
        self.assertNotIn("SECRET_TEST_TOKEN", json.dumps(result))
        self.assertIn("core/receipt.json", self.unpack(result))

    def test_cleared_context_postrun_preserves_originals_but_rejects(self):
        self.check.side_effect = [None, None, m.CoreMaintenanceError("claim_changed")]
        result = self.run_adapter()
        self.assertFalse(result["comparison_compatible"])
        self.assertIn("core/receipt.json", self.unpack(result))

    def test_claim_changes_before_launch_never_executes(self):
        self.check.side_effect = [None, m.CoreMaintenanceError("claim_changed"), None]
        result = self.run_adapter()
        self.launch.assert_not_called()
        self.assertFalse(result["launch_attempted"])
        self.assertIn("artifact_capsule", result)
        self.assertFalse(result["inventory_complete"])
        self.assertEqual(result["preparation_diagnostic"]["stage"], "pre_launch_recheck")

    def test_preexecution_capsule_write_failure_is_named_without_exception_path(self):
        with patch.object(m, "_write_once", side_effect=PermissionError(
                13, "SECRET_TEST_TOKEN", "/private/secret")):
            result = self.run_adapter()
        d = result["preparation_diagnostic"]
        self.assertEqual(d["stage"], "workspace_capsule")
        self.assertEqual(d["input"]["project_relative_path"],
                         "task_workspace/" + self.plan.run_name + "-outer/capsule.json")
        self.assertEqual(d["input"]["status"], "FAILED")
        self.assertEqual(result["phase"], "HELD_PREPARATION")
        self.assertFalse(result["execution_checks_passed"])
        self.assertNotIn("SECRET_TEST_TOKEN", json.dumps(result))
        self.launch.assert_not_called()

    def test_forged_provider_boolean_is_not_owned_tree_proof(self):
        self.process["tree_exit_confirmed"] = True
        self.process["tree_exit_proof"] = {"confirmed": True, "active_processes": 0}
        result = self.run_adapter()
        self.assertIsNone(result["tree_exit_confirmed"])
        self.assertFalse(result["status_ok"])

    def test_outcome_identity_mismatch_and_capsule_tamper_rejected(self):
        def tampered(*args, **kwargs):
            process = self.fake_child(*args, **kwargs)
            path = Path(args[0][-2])
            path.write_bytes(b"{}")
            return process
        self.launch.side_effect = tampered
        result = self.run_adapter()
        self.assertFalse(result["comparison_compatible"])
        self.assertEqual(self.unpack(result)["outer/capsule.json"], b"{}")

    def test_result_file_write_failure_retains_archive(self):
        original = m._write_once
        def write(path, raw, *args):
            if path.name == "result.json":
                raise PermissionError()
            return original(path, raw, *args)
        with patch.object(m, "_write_once", side_effect=write):
            result = self.run_adapter()
        self.assertFalse(result["status_ok"])
        self.assertTrue(Path(result["artifact_capsule"]["path"]).is_file())
        self.assertEqual(result["phase"], "UNKNOWN_EXECUTION")

    def test_observed_job_zero_enables_only_execution_checks_not_transfer_or_runtime(self):
        self.process.update(observed_tree_result())
        result = self.run_adapter()
        self.assertIs(self.kwargs["require_tree_exit"], True)
        self.assertTrue(result["tree_exit_confirmed"])
        self.assertTrue(result["pipe_exit_confirmed"])
        self.assertTrue(result["execution_checks_passed"], result)
        self.assertTrue(result["local_result_persisted"])
        self.assertFalse(json.loads((Path(result["workspace_attempt"]) / "result.json").read_bytes())[
            "local_result_persisted"])
        self.assertEqual(result["phase"], "HELD_ORIGINAL_TRANSFER")
        self.assertFalse(result["status_ok"])
        self.assertFalse(result["runtime_qualified"])
        self.assertFalse(result["artifact_capsule"]["snapshot_only"])
        self.assertIn("ORIGINAL_UPLOADER_RECEIPT_NOT_YET_SUPPLIED", result["qualification_gaps"])
        files = self.unpack(result)
        recorded = json.loads(files["inventory.json"])["result"]
        self.assertEqual(recorded["tree_exit_receipt"], self.process["tree_exit_receipt"])
        capsule = result["artifact_capsule"]
        ack = {"status": "stored", "file_id": "archive.zip", "size_bytes": capsule["size_bytes"],
               "content_sha256": capsule["sha256"]}
        summary = {"status": "stored", "file_id": "summary.json", "size_bytes": 100,
                   "content_sha256": "a" * 64}
        settle = lambda a, b: m.maintenance_settlement_matches(result, a, b,
                                 summary_sha256="a" * 64, summary_size_bytes=100)
        self.assertTrue(settle(ack, summary))
        self.assertFalse(settle({**ack, "status": "queued"}, summary))
        self.assertFalse(settle(ack, {**summary, "status": "skipped_duplicate"}))
        self.assertFalse(settle(ack, {**summary, "content_sha256": "b" * 64}))
        self.assertFalse(settle({**ack, "file_id": "duplicate_local"}, summary))
        result["process_result"]["tree_exit_receipt"]["active_processes"] = 1
        self.assertFalse(settle(ack, summary))

    def test_postbundle_final_write_failure_revokes_qualification_with_two_stored_acks(self):
        self.process.update(observed_tree_result())
        original = m._write_once
        def fail_final(path, raw, *args):
            if path.name == "result.json":
                raise PermissionError("SECRET_TEST_TOKEN")
            return original(path, raw, *args)
        with patch.object(m, "_write_once", side_effect=fail_final):
            result = self.run_adapter()
        capsule = result["artifact_capsule"]
        ack = {"status": "stored", "file_id": "archive.zip", "size_bytes": capsule["size_bytes"],
               "content_sha256": capsule["sha256"]}
        summary = {"status": "stored", "file_id": "summary.json", "size_bytes": 100,
                   "content_sha256": "a" * 64}
        self.assertTrue(result["comparison_compatible"])
        self.assertTrue(result["tree_exit_confirmed"])
        self.assertFalse(result["execution_checks_passed"])
        self.assertEqual(result["phase"], "UNKNOWN_EXECUTION")
        self.assertFalse(result["local_result_persisted"])
        self.assertIn("LOCAL_RESULT_PERSISTENCE_FAILED", result["qualification_gaps"])
        self.assertTrue(result["errors"])
        self.assertEqual(result["failure_reason"], "PermissionError")
        self.assertNotIn("SECRET_TEST_TOKEN", json.dumps(result))
        self.assertTrue(Path(capsule["path"]).is_file())
        self.assertEqual(len([n for n in self.unpack(result) if n.startswith("core/")]), 23)
        self.assertFalse(m.maintenance_settlement_matches(result, ack, summary,
                         summary_sha256="a" * 64, summary_size_bytes=100))
        self.assertFalse(m.maintenance_settlement_matches(
            {**result, "execution_checks_passed": True, "local_result_persisted": True}, ack, summary,
            summary_sha256="a" * 64, summary_size_bytes=100))

    def test_postbundle_cancellation_revokes_execution_and_preserves_archive(self):
        self.process.update(observed_tree_result())
        original = m._write_once
        def interrupt_final(path, raw, *args):
            if path.name == "result.json":
                original(path, raw, *args)
                raise KeyboardInterrupt()
            return original(path, raw, *args)
        with patch.object(m, "_write_once", side_effect=interrupt_final):
            result = self.run_adapter()
        self.assertFalse(result["execution_checks_passed"])
        self.assertFalse(result["local_result_persisted"])
        self.assertEqual(result["failure_reason"], "KeyboardInterrupt")
        self.assertEqual(result["phase"], "UNKNOWN_EXECUTION")
        self.assertIn("LOCAL_RESULT_PERSISTENCE_FAILED", result["qualification_gaps"])
        self.assertTrue(Path(result["artifact_capsule"]["path"]).is_file())
        self.assertFalse(json.loads((Path(result["workspace_attempt"]) / "result.json").read_bytes())[
            "local_result_persisted"])

    def test_unknown_phase_failure_reason_or_gap_cannot_settle_even_with_all_success_values(self):
        self.process.update(observed_tree_result())
        result = self.run_adapter()
        capsule = result["artifact_capsule"]
        ack = {"status": "stored", "file_id": "archive.zip", "size_bytes": capsule["size_bytes"],
               "content_sha256": capsule["sha256"]}
        summary = {"status": "stored", "file_id": "summary.json", "size_bytes": 100,
                   "content_sha256": "a" * 64}
        for changes in ({"phase": "UNKNOWN_EXECUTION"}, {"phase": "COMPLETE"},
                        {"failure_reason": "PermissionError"}, {"failure_reason": None},
                        {"qualification_gaps": []},
                        {"qualification_gaps": ["ORIGINAL_UPLOADER_RECEIPT_NOT_YET_SUPPLIED",
                                                "LOCAL_RESULT_PERSISTENCE_FAILED"]},
                        {"local_result_persisted": False}):
            with self.subTest(changes=changes):
                self.assertFalse(m.maintenance_settlement_matches({**result, **changes}, ack, summary,
                    summary_sha256="a" * 64, summary_size_bytes=100))

    def test_exception_pipe_error_with_zero_receipt_keeps_metadata_never_qualifies(self):
        observed = observed_tree_result()
        def failed(*args, **kwargs):
            self.fake_child(*args, **kwargs)
            error = m.observation.ObservationError("health_child_output_capture_failed")
            error.process_result = observed
            raise error
        self.launch.side_effect = failed
        result = self.run_adapter()
        self.assertTrue(result["tree_exit_confirmed"])
        self.assertIsNone(result["pipe_exit_confirmed"])
        self.assertFalse(result["execution_checks_passed"])
        self.assertFalse(result["comparison_compatible"])
        self.assertEqual(result["process_result"], observed)
        self.assertIn("core/receipt.json", self.unpack(result))

    def test_unknown_exception_receipt_retained_but_never_qualifies(self):
        observed = observed_tree_result(query=False)
        def failed(*args, **kwargs):
            self.fake_child(*args, **kwargs)
            error = m.observation.ObservationError("health_process_tree_exit_unconfirmed")
            error.process_result = observed
            raise error
        self.launch.side_effect = failed
        result = self.run_adapter()
        self.assertIsNone(result["tree_exit_confirmed"])
        self.assertEqual(result["process_result"], observed)
        self.assertFalse(result["execution_checks_passed"])
        self.assertTrue(result["artifact_capsule"]["snapshot_only"])

    def test_timeout_after_real_zero_observation_still_fails(self):
        self.process.update(observed_tree_result(code=124))
        self.process["timeout"] = True
        result = self.run_adapter()
        self.assertTrue(result["tree_exit_confirmed"])
        self.assertFalse(result["execution_checks_passed"])
        self.assertEqual(result["phase"], "UNKNOWN_EXECUTION")

    def test_missing_return_after_real_zero_observation_still_fails(self):
        self.process.update(observed_tree_result())
        self.no_outcome = True
        result = self.run_adapter()
        self.assertTrue(result["tree_exit_confirmed"])
        self.assertFalse(result["execution_checks_passed"])


class BoundaryTests(unittest.TestCase):
    def test_provider_r2_exact_source_pins_without_legacy_fallback(self):
        expected = {
            "qf_process_scope.py": "25827740b11bd9bf08c5fec0059569a714e4f84501f4ee7cc8bf03d0efd1c326",
            "qf_freqtrade_candidate_health.py": "3d3d188505cb798fd65e8e4a8da1e15f6c23bd40dca0ad20293ee71a503ea07f",
        }
        self.assertEqual(m.TREE_PROVIDER_PINS, expected)
        for name, pin in expected.items():
            self.assertEqual(m.digest(provider_path(name).read_bytes()), pin)

    def test_actual_provider_zero_is_valid_but_failure_receipts_are_not(self):
        result = observed_tree_result()
        self.assertEqual(m._validated_tree_receipt(result), result["tree_exit_receipt"])
        for options in ({"query": False}, {"terminate": False}, {"close": False}, {"counts": (1,)}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                m._validated_tree_receipt(observed_tree_result(**options))

    def test_every_proof_predicate_rejects_missing_or_false_and_integer_boolean_aliases(self):
        original = observed_tree_result()
        receipt = original["tree_exit_receipt"]
        for key in receipt:
            changed = deepcopy(original)
            del changed["tree_exit_receipt"][key]
            with self.subTest(missing=key), self.assertRaises(ValueError):
                m._validated_tree_receipt(changed)
        bad_values = {"platform": "posix_process_group", "status": "UNKNOWN", "schema": "future",
            "tree_exit_confirmed": 1, "containment_established": 1, "root_exit_confirmed": None,
            "active_processes": False, "query_count": False, "root_returncode": False,
            "query_method": "CloseHandle", "query_error": "scope_exit_query_failed",
            "termination_requested": False, "termination_succeeded": False,
            "termination_error": "scope_termination_failed", "close_succeeded": False,
            "close_error": "scope_close_failed", "cleanup_timed_out": True,
            "cleanup_timeout_seconds": 3, "cleanup_elapsed_seconds": float("nan")}
        for key, value in bad_values.items():
            changed = deepcopy(original)
            changed["tree_exit_receipt"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                m._validated_tree_receipt(changed)
        for key, value in (("tree_exit_confirmed", 1), ("returncode", 1), ("timeout", 0)):
            with self.subTest(top=key), self.assertRaises(ValueError):
                m._validated_tree_receipt({**original, key: value})

    def test_delivery_pin_must_be_package_supplied_and_outer_exact(self):
        value = m.Delivery.published_bridge().policy()
        self.assertEqual(m.Delivery.parse(value).policy(), value)
        for key, bad in (("outer_file", "../other.py"), ("outer_sha256", ""),
                         ("payload", "latest"), ("runtime_pins", {})):
            with self.subTest(key=key), self.assertRaises((ValueError, TypeError)):
                m.Delivery.parse({**value, key: bad})

    def test_outcome_missing_fields_truthy_duration_and_wrong_hash(self):
        value = {"schema": "qf_core_outer_outcome_v1", "capsule_sha256": "a" * 64,
                 "kind": "RETURN", "final_return": {}, "exception_type": None, "call_seconds": 1}
        self.assertEqual(m._outcome(m.canonical(value), "a" * 64), value)
        for key, bad in (("capsule_sha256", "b" * 64), ("call_seconds", True),
                         ("exception_type", "secret"), ("kind", "COMPLETE")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                m._outcome(m.canonical({**value, key: bad}), "a" * 64)

    def test_snapshot_symlink_hardlink_oversize_and_deadline(self):
        for mode in ("symlink", "hardlink", "oversize", "deadline"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as d:
                root = Path(d).resolve()
                (root / "original").write_bytes(b"failure")
                if mode == "symlink":
                    (root / "link").symlink_to(root / "original")
                if mode == "hardlink":
                    os.link(root / "original", root / "link")
                if mode == "oversize":
                    (root / "oversize").write_bytes(b"x" * 11)
                files, errors = m._snapshot(root, 0 if mode == "deadline" else m.time.monotonic() + 10,
                                           file_limit=10)
                self.assertTrue(errors)
                self.assertTrue((root / "original").exists())

    def test_snapshot_count_overflow_is_not_complete(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            for index in range(3):
                (root / str(index)).write_bytes(b"original")
            files, errors = m._snapshot(root, m.time.monotonic() + 10, max_files=2)
            self.assertEqual(len(files), 2)
            self.assertEqual(errors, ["artifact_count"])

    def test_exclusive_write_preserves_prior_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d).resolve() / "receipt"
            m._write_once(path, b"first")
            with self.assertRaises(FileExistsError):
                m._write_once(path, b"replacement")
            self.assertEqual(path.read_bytes(), b"first")

    def test_real_stored_upload_hash_size_and_id_required(self):
        ack = {"status": "stored", "file_id": "archive_123.zip", "size_bytes": 99,
               "content_sha256": "a" * 64}
        valid = lambda r: m.upload_receipt_matches(r, sha256="a" * 64, size_bytes=99)
        self.assertTrue(valid(ack))
        for key, bad in (("status", "duplicate_local"), ("status", "queued"),
                         ("status", "skipped"), ("file_id", ""), ("file_id", 7),
                         ("size_bytes", True), ("size_bytes", 98), ("content_sha256", "b" * 64)):
            with self.subTest(key=key):
                self.assertFalse(valid({**ack, key: bad}))
        self.assertFalse(valid({"evidence_id": "duplicate_local"}))


class RecheckTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.package = self.root / "package"
        self.package.mkdir()
        self.worker, self.identity = ContractTests().context()
        self.worker._identity_from_manifest = lambda *args, **kwargs: deepcopy(self.identity)
        self.stack.enter_context(patch.object(m, "__file__", str(self.package / "qf_freqtrade_core_maintenance.py")))
        self.stack.enter_context(patch.object(m.observation, "_no_lock"))
        self.native = {}
        base = plan()
        records = []
        for index, runtime in enumerate(base.runtimes):
            prefix = self.root / str(index) / ".venv"
            prefix.mkdir(parents=True)
            native_python = prefix / "python.exe"
            native_python.write_bytes(b"interpreter")
            native_source = prefix.parent / "freqtrade"
            native_source.mkdir()
            (native_source / "source.py").write_bytes(b"source")
            self.native[runtime.python] = native_python
            self.native[str(m.PureWindowsPath(runtime.source_root) / "source.py")] = native_source / "source.py"
            records.append(replace(runtime, python_sha256=m.digest(b"interpreter")))
        self.ready = self.root / "1" / "state.json"
        self.ready.write_bytes(b'{"status":"READY"}')
        self.native[str(m.PureWindowsPath(base.runtimes[1].sys_prefix).parent)] = self.ready.parent
        self.stack.enter_context(patch.object(m.staged, "_local_path", side_effect=lambda path: self.native[path]))
        closure = self.package / "freqtrade-core-r2/runtime/worker"
        closure.mkdir(parents=True)
        _, originals = bridge_inputs()
        pins = {}
        for name in m.RUNTIME_PINS:
            raw = originals["runtime/worker/" + name]
            (closure / name).write_bytes(raw)
            pins[name] = m.digest(raw)
        # Native source files are synthetic fixtures; keep actual profile BYTES/pins,
        # double only their decoded source-file records for this isolated recheck.
        decode = m.document
        profile_raw = originals["runtime/worker/qf_freqtrade_backtesting_profiles.json"]
        source_profiles = {v: {"pins": {"source.py": m.digest(b"source")}} for v in ("2026.8", "2026.9")}
        self.stack.enter_context(patch.object(m, "document", side_effect=lambda raw:
            deepcopy(source_profiles) if raw == profile_raw else decode(raw)))
        outer = self.package / m.OUTER_FILE
        outer.write_bytes(bridge_inputs()[1]["runtime/worker/qf_freqtrade_core_outer.py"])
        delivery = replace(m.Delivery.published_bridge(), runtime_pins=tuple(pins.items()),
                           outer_sha256=m.digest(outer.read_bytes()))
        self.plan = replace(base, generation="gen", package_hash="b" * 64, source_hash="a" * 64,
                            ready_sha256=m.digest(self.ready.read_bytes()), runtimes=tuple(records),
                            delivery=delivery)
        contents = {m.OUTER_FILE: outer.read_bytes(), m.DELIVERY_FILE: m.canonical(delivery.policy()),
                    "qf_freqtrade_core_maintenance.py": b"adapter pin",
                    **{name: provider_path(name).read_bytes() for name in m.TREE_PROVIDER_PINS}}
        for name, raw in contents.items():
            (self.package / name).write_bytes(raw)
        self.manifest = {"files": [{"path": name, "sha256": m.digest(raw)} for name, raw in contents.items()]}
        (self.package / "worker_release_manifest.json").write_bytes(m.canonical(self.manifest))

    def test_real_files_rechecked_with_live_context(self):
        m._recheck(self.plan, self.worker)

    def test_ready_source_outer_closure_and_interpreter_tampering_rejected(self):
        paths = [self.ready, self.package / m.OUTER_FILE,
                 self.package / "freqtrade-core-r2/runtime/worker/qf_freqtrade_engineering_compare.py",
                 self.native[self.plan.runtimes[0].python],
                 self.native[str(m.PureWindowsPath(self.plan.runtimes[0].source_root) / "source.py")]]
        for path in paths:
            before = path.read_bytes()
            path.write_bytes(before + b"tamper")
            with self.subTest(path=str(path)), self.assertRaises(ValueError):
                m._recheck(self.plan, self.worker)
            path.write_bytes(before)

    def test_claim_and_manifest_changed_rejected(self):
        self.worker._current_claim_context["claim_id"] = "new claim"
        with self.assertRaises(ValueError):
            m._recheck(self.plan, self.worker)
        self.worker._current_claim_context["claim_id"] = "claim"
        self.manifest["files"][0]["sha256"] = "0" * 64
        (self.package / "worker_release_manifest.json").write_bytes(m.canonical(self.manifest))
        with self.assertRaises(ValueError):
            m._recheck(self.plan, self.worker)

    def test_self_consistent_new_provider_manifest_cannot_replace_frozen_provider(self):
        name = "qf_process_scope.py"
        (self.package / name).write_bytes(b"different provider")
        for row in self.manifest["files"]:
            if row["path"] == name:
                row["sha256"] = m.digest(b"different provider")
        (self.package / "worker_release_manifest.json").write_bytes(m.canonical(self.manifest))
        with self.assertRaisesRegex(ValueError, "tree_provider_changed"):
            m._recheck(self.plan, self.worker)

    def test_real_r1_provider_bytes_and_updated_manifest_cannot_satisfy_r2_pins(self):
        for name in m.TREE_PROVIDER_PINS:
            path = self.package / name
            original = path.read_bytes()
            old = (CLOUD.parent.parent / "process-scope-exit-r2/preimages" / name).read_bytes()
            self.assertNotEqual(m.digest(old), m.TREE_PROVIDER_PINS[name])
            path.write_bytes(old)
            for row in self.manifest["files"]:
                if row["path"] == name:
                    row["sha256"] = m.digest(old)
            (self.package / "worker_release_manifest.json").write_bytes(m.canonical(self.manifest))
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "tree_provider_changed"):
                m._recheck(self.plan, self.worker)
            path.write_bytes(original)
            for row in self.manifest["files"]:
                if row["path"] == name:
                    row["sha256"] = m.digest(original)


class PublishedDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.raw, self.files = bridge_inputs()
        self.manifest = m.document(self.raw)
        self.delivery = m.Delivery.published_bridge()

    def test_actual_13_member_manifest_descriptor_and_outer_body_agree(self):
        self.assertEqual(m.digest(self.raw), m.BRIDGE_MANIFEST_SHA)
        self.assertEqual(len(self.files), 13)
        self.assertEqual(sum(map(len, self.files.values())), 109288)
        descriptor = m.build_delivery_descriptor(self.raw, self.files)
        self.assertEqual(m.Delivery.parse(descriptor), self.delivery)
        self.assertEqual(descriptor["namespace"], "evidence/freqtrade-core-child-bridge-r1-20261008/")
        self.assertEqual(descriptor["outer_file"], "freqtrade-core-r2/runtime/worker/qf_freqtrade_core_outer.py")
        outer = self.files["runtime/worker/qf_freqtrade_core_outer.py"]
        self.assertEqual(m.digest(outer), descriptor["outer_sha256"])
        tree = ast.parse(outer)
        declared = [ast.literal_eval(n.value) for n in tree.body
                    if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and
                       t.id == "RUNTIME_PINS" for t in n.targets)]
        self.assertEqual(declared, [descriptor["runtime_pins"]])
        for name, data in self.files.items():
            row = next(r for r in self.manifest["files"] if r["path"] == m.BRIDGE_PREFIX + name)
            self.assertEqual(row["sha256"], m.digest(data))
            self.assertEqual(row["size_bytes"], len(data))
            self.assertEqual(row["git_blob"], __import__("hashlib").sha1(
                b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest())

    def test_actual_index_preserves_five_r1_dependencies_and_core_r2_parent(self):
        index = m.document(self.files["SOURCE_INDEX.json"])
        self.assertEqual(index["schema"], "quant-fabric/core-outer-source-index/1")
        self.assertEqual(len(index["runtime_closure"]), 6)
        self.assertEqual(index["outer"], self.manifest["outer"])
        changed = [r for r in index["runtime_closure"] if r["byte_changed"] is True]
        self.assertEqual(len(changed), 1)
        self.assertEqual(changed[0]["name"], "qf_freqtrade_backtesting_compare.py")
        self.assertEqual(changed[0]["original_payload_commit"], m.PAYLOAD)
        self.assertEqual(changed[0]["original_sha256"], m.RUNTIME_PINS[changed[0]["name"]])
        for row in index["runtime_closure"]:
            if row is not changed[0]:
                self.assertIs(row["byte_changed"], False)
                self.assertEqual(row["original_payload_commit"], "fac54399f882e4d82c1861a392fb6e6f64684960")
                self.assertEqual(row["original_sha256"], row["sha256"])
        m.validate_delivery(self.raw, self.files, self.delivery)

    def test_each_missing_tampered_member_including_docs_tests_and_outer_rejected(self):
        for name in self.files:
            with self.subTest(missing=name), self.assertRaises(ValueError):
                m.build_delivery_descriptor(self.raw, {k: v for k, v in self.files.items() if k != name})
            with self.subTest(tampered=name), self.assertRaises(ValueError):
                m.build_delivery_descriptor(self.raw, {**self.files, name: self.files[name] + b" "})
        with self.assertRaises(ValueError):
            m.build_delivery_descriptor(self.raw, {**self.files, "extra.py": b"not executed"})

    def test_legacy_originals_still_validate_but_mixed_manifest_or_outer_never_does(self):
        raw, files = inputs()
        m.validate_delivery(raw, files)
        self.assertEqual(m.Delivery.parse(m.Delivery().policy()).policy(), m.Delivery().policy())
        with self.assertRaises(ValueError):
            m.build_delivery_descriptor(raw, {**files,
                "runtime/worker/qf_freqtrade_core_outer.py": self.files["runtime/worker/qf_freqtrade_core_outer.py"]})
        with self.assertRaises(ValueError):
            m.Delivery.parse({**m.Delivery().policy(), "outer_sha256": m.BRIDGE_OUTER_SHA})
        with self.assertRaises(ValueError):
            m.validate_delivery(self.raw, self.files, m.Delivery())
        with self.assertRaises(ValueError):
            m.build_delivery_descriptor(self.raw, {**self.files,
                "runtime/worker/qf_freqtrade_backtesting_compare.py":
                    files["runtime/worker/qf_freqtrade_backtesting_compare.py"]})

    def test_only_two_actual_namespaces_and_exact_publication_identity(self):
        policy = self.delivery.policy()
        for namespace in ("evidence/freqtrade-backtesting-core-r3-20261008/",
                          "evidence/freqtrade-core-child-bridge-r2-20261008/", "../other/"):
            with self.subTest(namespace=namespace), self.assertRaises(ValueError):
                m.Delivery.parse({**policy, "namespace": namespace})
        for key in ("payload", "manifest_sha256", "index_sha256", "outer_sha256"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                m.Delivery.parse({**policy, key: "0" * len(policy[key])})
        for name in policy["runtime_pins"]:
            with self.subTest(runtime=name), self.assertRaises(ValueError):
                m.Delivery.parse({**policy, "runtime_pins": {**policy["runtime_pins"], name: "0" * 64}})

    def test_manifest_count_is_typed_unique_complete_and_bounded_not_just_thirteen(self):
        self.assertEqual(len(m._manifest_members(self.manifest, m.BRIDGE_PREFIX)), 13)
        for count in (True, 13.0, 12, 14, 0, 33):
            with self.subTest(count=count), self.assertRaises(ValueError):
                m._manifest_members({**self.manifest, "total_files": count}, m.BRIDGE_PREFIX)
        duplicate = deepcopy(self.manifest)
        duplicate["files"].append(deepcopy(duplicate["files"][0]))
        duplicate["total_files"] = 14
        with self.assertRaisesRegex(ValueError, "duplicate"):
            m._manifest_members(duplicate, m.BRIDGE_PREFIX)
        too_many = deepcopy(self.manifest)
        too_many["files"] = [deepcopy(too_many["files"][0]) for _ in range(33)]
        too_many["total_files"] = 33
        with self.assertRaisesRegex(ValueError, "delivery_count"):
            m._manifest_members(too_many, m.BRIDGE_PREFIX)

    def test_path_escape_namespace_alias_row_types_and_total_bytes_rejected(self):
        for value in ("../README.md", "/README.md", "runtime/../README.md", "a//b", "a\\b", "C:/file"):
            changed = deepcopy(self.manifest)
            changed["files"][0]["path"] = m.BRIDGE_PREFIX + value
            with self.subTest(path=value), self.assertRaises(ValueError):
                m._manifest_members(changed, m.BRIDGE_PREFIX)
        for key, value in (("size_bytes", True), ("size_bytes", -1), ("sha256", "bad")):
            changed = deepcopy(self.manifest)
            changed["files"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                m._manifest_members(changed, m.BRIDGE_PREFIX)
        for value in (True, 109287, 109288.0):
            with self.subTest(total=value), self.assertRaises(ValueError):
                m._manifest_members({**self.manifest, "total_bytes": value}, m.BRIDGE_PREFIX)
        with self.assertRaises(ValueError):
            m._manifest_members({**self.manifest, "namespace": m.PREFIX.rstrip("/")}, m.BRIDGE_PREFIX)

    def test_changed_manifest_payload_and_sourceindex_cannot_use_real_wholemanifest_pin(self):
        for key, value in (("commit", m.PAYLOAD), ("total_files", 11), ("total_bytes", 0)):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "delivery_manifest_drift"):
                m.build_delivery_descriptor(m.canonical({**self.manifest, key: value}), self.files)
        index = m.document(self.files["SOURCE_INDEX.json"])
        index["runtime_closure"][1]["byte_changed"] = True
        with self.assertRaises(ValueError):
            m.build_delivery_descriptor(self.raw, {**self.files, "SOURCE_INDEX.json": m.canonical(index)})

    def test_descriptor_builder_never_imports_cloud_or_executes_docs_tests(self):
        before = set(sys.modules)
        with patch.object(m, "bounded_process") as launch:
            m.build_delivery_descriptor(self.raw, self.files)
        launch.assert_not_called()
        self.assertEqual(set(sys.modules), before)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cloud-fixture", type=Path, required=True)
    parser.add_argument("--bridge-fixture", type=Path)
    args, rest = parser.parse_known_args()
    CLOUD = args.cloud_fixture.resolve()
    BRIDGE = args.bridge_fixture.resolve() if args.bridge_fixture else None
    unittest.main(argv=[sys.argv[0], *rest])
