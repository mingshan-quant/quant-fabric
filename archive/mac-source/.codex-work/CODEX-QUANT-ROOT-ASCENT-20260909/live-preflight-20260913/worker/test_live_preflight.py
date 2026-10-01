"""Bounded real wire/client/receiver/quality tests; no economic calculation."""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace
from typing import Optional
import unittest
from unittest.mock import patch
from urllib.request import Request

HERE = Path(__file__).resolve().parent
N = HERE.parent
MISSION = N.parent
FROZEN = MISSION / "paired-readiness-20260913/publication116/worker-v116"
REAL = MISSION / "research-operating-20260913/paired/prepared/qf_research_artifact_ff7d0f833f9e4750474606896e10b97fcdb2488e4bd0fc4bb10cc384523d7131.json"
sys.dont_write_bytecode = True
sys.path.insert(0, str(FROZEN))
sys.path.insert(0, str(HERE / "candidate"))
import qf_paired_worker as W
import qf_research_artifact_transport as T

PROOFS = []


def original_methods(raw, names, version="1.1.23.117"):
    nodes = [n for cls in ast.parse(raw).body if isinstance(cls, ast.ClassDef)
             for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes} == set(names)
    ns = {"Optional": Optional, "VERSION": version, "normalize_worker_version": lambda v: str(v).removeprefix("V"),
          "retry_request": lambda fn, *args, **kwargs: fn(), "os": os, "json": json, "Request": Request}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<actual-worker-methods>", "exec"), ns)
    return type("ActualClientMethods", (), {name: ns[name] for name in names})


class LivePreflightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="test-", dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.package = self.root / "package"
        self.package.mkdir()
        for name in ("qf_paired_calibration.py", "qf_research_cashflow.py"):
            shutil.copyfile(FROZEN / name, self.package / name)
        shutil.copyfile(HERE / "candidate/qf_paired_worker.py", self.package / "qf_paired_worker.py")
        p = patch.object(W, "__file__", str(self.package / "qf_paired_worker.py"))
        p.start(); self.addCleanup(p.stop)
        self.original = json.loads((N / "originals/paired_planned_task_20260913.json").read_bytes())[0]
        self.raw = REAL.read_bytes()
        self.assertEqual(W.sha(self.raw), self.original["params"]["paired_input"]["sha256"])
        self.identity = {"version": "1.1.23.117", "source_hash": "a" * 64,
                         "package_hash": "b" * 64, "manifest_identity_hash": "c" * 64}
        self.task = copy.deepcopy(self.original)
        self.task.update(task_id="paired-live-preflight-" + "1" * 40, require_worker_version="V1.1.23.117",
                         required_capabilities=[W.CAPABILITY, W.PREFLIGHT_CAPABILITY],
                         task_risk_class="RESEARCH_EXECUTION")
        self.task["params"]["require_cashflow_worker_identity"] = dict(self.identity)
        self.task["params"]["paired_live_preflight"] = {
            "schema": W.PREFLIGHT_SCHEMA, "original_task_id": self.original["task_id"],
            "original_params_sha256": W.sha(W.canonical_bytes(self.original["params"])),
            "original_claim_id": "2" * 32, "original_worker_generation": "3" * 32,
            "original_worker_identity": self.original["params"]["require_cashflow_worker_identity"],
            "economic_execution_forbidden": True, "max_seconds": 120}
        self.worker = original_methods((HERE / "candidate/local_worker_client.py").read_bytes(),
                                       {"claim_task", "execute_task"})()
        self.worker.node_id = "local-01"
        self.worker.work_dir = self.root / "work"
        self.worker.work_dir.mkdir()
        self.worker.config = {"current_task": ""}
        self.worker._runtime_instance_id = "4" * 32
        self.worker._runtime_source_hash = self.identity["source_hash"]
        self.worker.logger = SimpleNamespace(info=lambda *a: None, warning=lambda *a: None)
        self.worker.load_valve = SimpleNamespace(current_mode=SimpleNamespace(value="fixture"))
        self.worker._write_active_task_state = lambda *a, **kw: None
        self.worker._write_runtime_identity = lambda *a: None
        self.worker._record_hub_http_success = lambda *a: None
        self.worker._record_hub_http_failure = lambda *a: self.fail("claim HTTP fixture failed")
        self.worker._local_package_identity = lambda **kw: {
            "identity_proven": True, "worker_version": self.identity["version"],
            "runtime_source_hash": self.identity["source_hash"], "package_hash": self.identity["package_hash"],
            "manifest_identity_hash": self.identity["manifest_identity_hash"]}
        self.base_url = "https://47.239.19.85:18080"
        self.worker.client = SimpleNamespace(base_url=self.base_url, ca_file=None, token="INERT-AUTH-DO-NOT-EXPORT")
        self.worker._research_artifact_url_allowed = lambda url: type(url) is str and url.startswith(self.base_url + "/api/research-artifact/")
        self.worker._upload_evidence_once = self.upload
        self.get_calls, self.uploads = [], []
        self.claim = {"claim_id": "5" * 32, "lease_token": "INERT-LEASE-DO-NOT-EXPORT",
                      "worker_generation": self.worker._runtime_instance_id, "lease_expires_at": "2026-09-13T23:59:59Z"}
        self.worker.client.post = lambda *args: {"status": "claimed", "task": copy.deepcopy(self.task), **self.claim}
        self.original_custody = self.worker.work_dir / "paired_execution" / "already-existing-original"
        self.original_custody.mkdir(parents=True)
        (self.original_custody / "original.json").write_bytes(b'{"retained":"original-no-outcomes-read"}')
        self.before_original = self.snapshot(self.worker.work_dir / "paired_execution")
        self.download_mutation = False
        self.after_fetch = lambda: None
        p = patch.object(W, "download_atomic", self.download)
        p.start(); self.addCleanup(p.stop)
        p = patch.object(W, "_execute_locked", side_effect=AssertionError("NO ECONOMIC EXECUTOR"))
        p.start(); self.addCleanup(p.stop)
        p = patch.object(W, "process_once", side_effect=AssertionError("NO EVALUATOR PROCESS"))
        p.start(); self.addCleanup(p.stop)

    def snapshot(self, path):
        return {str(p.relative_to(path)): W.sha(p.read_bytes()) for p in path.rglob("*") if p.is_file()}

    def upload(self, tid, path, category, **kwargs):
        self.assertGreater(kwargs["timeout_seconds"], 0)
        self.assertLessEqual(kwargs["timeout_seconds"], 10)
        raw = Path(path).read_bytes()
        self.assertNotIn(self.claim["lease_token"].encode(), raw)
        self.assertNotIn(b"INERT-AUTH-DO-NOT-EXPORT", raw)
        self.uploads.append({"task_id": tid, "category": category, "sha256": W.sha(raw)})
        return {"status": "stored", "file_id": "fixture-evidence-" + W.sha(raw),
                "content_sha256": W.sha(raw), "size_bytes": len(raw)}

    def download(self, *args, **kwargs):
        def fixed_get(command, input, **run_kwargs):
            self.assertEqual(command[-1], "--fetch")
            self.assertEqual(Path(command[-2]).name, "qf_research_artifact_transport.py")
            job = json.loads(input)
            self.assertEqual(job["authorization"], "Bearer " + self.worker.client.token)
            self.assertEqual(job["auth_origin"], self.base_url)
            self.assertLessEqual(run_kwargs["timeout"], 40)
            content = self.raw + b"mutation" if self.download_mutation else self.raw
            Path(job["temporary"]).write_bytes(content)
            self.get_calls.append({"input_sha256": W.sha(content), "private_auth": True})
            self.after_fetch()
            return SimpleNamespace(returncode=0, stdout=json.dumps({"ok": True, "bytes": len(content)}))
        return T.download_atomic(*args, **kwargs, _run=fixed_get)

    def execute(self, wire=None):
        self.worker.config["current_task"] = ""
        if wire is not None:
            self.worker.client.post = lambda *a: {"status": "claimed", "task": copy.deepcopy(wire), **self.claim}
        task = self.worker.claim_task()
        self.assertIsNotNone(task)
        result = self.worker.execute_task(task)
        self.assertEqual(self.snapshot(self.worker.work_dir / "paired_execution"), self.before_original)
        self.assertFalse(list((self.worker.work_dir / "paired_live_preflight").rglob("started.json")))
        self.assertNotIn(self.claim["lease_token"], json.dumps(result))
        self.assertNotIn("INERT-AUTH-DO-NOT-EXPORT", json.dumps(result))
        return result

    def assert_rejected(self, code=None):
        result = self.execute()
        self.assertEqual(result["status"], "failed", result)
        self.assertEqual(result["details"]["economic_authority_class"], "NON_ECONOMIC_DIAGNOSTIC")
        if code:
            self.assertEqual(result["details"]["diagnostic"]["check"], code)
        return result

    def test_full_wire_real73_actual_client_and_quality_no_economic_effect(self):
        before = copy.deepcopy(self.task["params"])
        result = self.execute()
        self.assertEqual(result["status"], "success", result)
        evidence = result["details"]
        self.assertEqual(evidence["schema"], "qf_paired_live_preflight_evidence_v1")
        self.assertEqual(evidence["economic_authority_class"], "NON_ECONOMIC_DIAGNOSTIC")
        self.assertEqual(evidence["quality"]["events"], 73)
        self.assertTrue(evidence["quality"]["no_economic_results_computed"])
        for key in ("economic_execution_performed", "engine_started", "allocation_created",
                    "reservation_created", "settlement_performed", "formal_acceptance"):
            self.assertIs(evidence[key], False)
        self.assertEqual(evidence["metering"]["execution_attempts"], 0)
        self.assertEqual(self.task["params"], before)
        self.assertEqual(self.task["params"]["timeout_seconds"], 1800)
        self.assertEqual(evidence["preflight_binding"]["current_claim"]["claim_id"], self.claim["claim_id"])
        PROOFS.append({"test": self.id(), "result": result, "transport": self.get_calls})

    def test_old_reduced_wire_actual_claim_rejects_with_exact_diagnostic(self):
        normal = copy.deepcopy(self.original)
        normal["params"]["require_cashflow_worker_identity"] = dict(self.identity)
        normal["require_worker_version"] = "V1.1.23.117"
        reduced = {k: normal.get(k) for k in ("task_id", "task_type", "task_risk_class", "params", "target_node", "created_at")}
        result = self.execute(reduced)
        self.assertEqual(result["details"]["diagnostic"]["check"], "governed_program_required")
        self.assertEqual(result["details"]["diagnostic"]["phase"], "governed_task_contract")
        self.assertFalse(self.get_calls)
        PROOFS.append({"test": self.id(), "result": result})

    def test_missing_version_full_capabilities_diagnostic(self):
        normal = copy.deepcopy(self.original)
        normal["params"]["require_cashflow_worker_identity"] = dict(self.identity)
        normal.pop("require_worker_version")
        result = self.execute(normal)
        self.assertEqual(result["details"]["diagnostic"]["check"], "worker_version_contract")

    def test_marker_false_null_extra_and_wrong_schema_never_fall_through(self):
        for value in (False, None, {}, {**self.task["params"]["paired_live_preflight"], "extra": 1}):
            with self.subTest(marker=value):
                original = self.task["params"]["paired_live_preflight"]
                self.task["params"]["paired_live_preflight"] = value
                self.assert_rejected("preflight_marker_schema")
                self.task["params"]["paired_live_preflight"] = original
        self.assertFalse(self.get_calls)

    def test_marker_budget_and_boundary_strict(self):
        marker = self.task["params"]["paired_live_preflight"]
        for key, val in (("max_seconds", 121), ("max_seconds", True),
                         ("economic_execution_forbidden", 1), ("schema", "other")):
            old = marker[key]; marker[key] = val
            self.assert_rejected("preflight_boundary")
            marker[key] = old

    def test_original_cost_spec_timeout_input_program_drift_fail(self):
        original = copy.deepcopy(self.task["params"])
        for key, val in (("fee", 0), ("timeout_seconds", 120), ("research_program_id", "foreign"),
                         ("dedup_key", "rename"), ("pair", "BTC/USDT:USDT")):
            self.task["params"][key] = val
            self.assert_rejected("preflight_original_params_changed")
            self.task["params"] = copy.deepcopy(original)

    def test_old116_and_missing_capability_fail(self):
        self.task["require_worker_version"] = "V1.1.23.116"
        self.assert_rejected("preflight_worker_contract")
        self.task["require_worker_version"] = "V1.1.23.117"
        self.task["required_capabilities"] = [W.CAPABILITY]
        self.assert_rejected("preflight_worker_contract")

    def test_stale_claim_generation_and_runtime_fail(self):
        self.claim["worker_generation"] = "old-generation"
        self.assert_rejected("stale_generation")
        self.claim["worker_generation"] = self.worker._runtime_instance_id
        self.worker._local_package_identity = lambda **k: {"identity_proven": False}
        self.assert_rejected("runtime_identity_unproven")
        self.assertFalse(self.get_calls)

    def test_missing_private_auth_has_precise_phase(self):
        self.worker.client.token = ""
        result = self.assert_rejected("private_input_credential_missing")
        self.assertEqual(result["details"]["diagnostic"]["phase"], "private_input_auth")
        self.assertFalse(self.get_calls)

    def test_download_and_cached_mutation_fail_closed(self):
        self.download_mutation = True
        result = self.assert_rejected()
        self.assertEqual(result["details"]["diagnostic"]["phase"], "private_input_download")
        self.download_mutation = False
        self.assertEqual(self.execute()["status"], "success")
        path = next((self.worker.work_dir / "paired_live_preflight").rglob("input.json"))
        path.write_bytes(self.raw[:-1])
        self.assert_rejected("preflight_input_integrity")

    def test_cached_claim_replay_no_new_download_or_economic_attempt(self):
        one = self.execute()
        two = self.execute()
        self.assertEqual(one["details"], two["details"])
        self.assertEqual(len(self.get_calls), 1)
        self.assertEqual(len(set(u["sha256"] for u in self.uploads)), 1)

    def test_recovery_missing_original_precise_no_download_no_engine(self):
        task = copy.deepcopy(self.original)
        original = {k: task[k] for k in ("task_id", "task_type", "target_node", "params", "require_worker_version", "required_capabilities")}
        original.update(claim_id="original-claim", worker_generation="original-generation")
        task.update(task_id="recovery-proof", task_type=W.RECOVERY_TYPE, require_worker_version="V1.1.23.117")
        task["params"] = {"research_only": True, "live_forbidden": True, "dry_run_forbidden": True,
            "external_fetch_forbidden": True, "economic_execution_forbidden": True, "automatic_retry": False,
            "max_recoveries": 1, "timeout_seconds": 180, "candidate_stage": "discovery",
            "independent_mechanism_increment": False, "evidence_authority_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
            "paired_recovery_program_id": "fixture-program", "paired_recovery_program_sha256": "a" * 64,
            "original_task": original, "require_cashflow_worker_identity": dict(self.identity)}
        result = self.execute(task)
        self.assertEqual(result["details"]["diagnostic"]["check"], "original_custody_missing")
        self.assertFalse(self.get_calls)

    def test_raw_exception_secret_is_not_exported(self):
        with patch.object(W, "validate", side_effect=AssertionError("INERT-AUTH-DO-NOT-EXPORT secret-path")):
            result = self.assert_rejected("operation_failed")
        self.assertEqual(result["details"]["diagnostic"]["exception_class"], "AssertionError")
        self.assertNotIn("secret-path", json.dumps(result))

    def test_path_traversal_and_wrong_private_origin_contract(self):
        for suffix in ("?token=not-secret", "/../bad"):
            task = copy.deepcopy(self.task)
            task["params"]["paired_input"]["url"] += suffix
            marker = task["params"]["paired_live_preflight"]
            original = {k: v for k, v in task["params"].items() if k != "paired_live_preflight"}
            original["require_cashflow_worker_identity"] = marker["original_worker_identity"]
            marker["original_params_sha256"] = W.sha(W.canonical_bytes(original))
            with self.assertRaisesRegex(W.ExecutionError, "preflight_private_origin"):
                W.validate_live_preflight_contract(task, self.base_url)

    def test_capability_is_117_only_and_claim_method_not_rewritten(self):
        raw = (HERE / "candidate/local_worker_client.py").read_bytes()
        old = (N / "preimage/11_packages/local-worker-client_windows_v1/local_worker_client.py").read_bytes()
        for version in ("1.1.23.116", "1.1.23.117"):
            worker = original_methods(raw, {"capabilities"}, version)()
            worker._verified_release_manifest_runtime_capabilities = lambda: []
            self.assertEqual(W.PREFLIGHT_CAPABILITY in worker.capabilities(), version.endswith("117"))
        method = lambda source: next(ast.dump(n) for n in ast.walk(ast.parse(source))
                                     if isinstance(n, ast.FunctionDef) and n.name == "claim_task")
        self.assertEqual(method(raw), method(old))

    def test_actual_upload_method_bounded_timeout_preserves_claim_and_body(self):
        cls = original_methods((HERE / "candidate/local_worker_client.py").read_bytes(),
                               {"_upload_evidence_once", "_encode_multipart"})
        worker = cls()
        worker.node_id, worker.token, worker.api_url = "local-01", self.worker.client.token, self.base_url
        worker.config = {"upload_timeout_sec": 180}
        worker._claim_context_for_task = lambda tid: dict(self.claim)
        requests = []
        raw = b'{"schema":"inert-upload-fixture"}'
        path = self.root / "upload.json"
        path.write_bytes(raw)
        def open_request(req, timeout):
            requests.append({"timeout": timeout, "method": req.method, "url": req.full_url})
            self.assertEqual(req.get_header("Authorization"), "Bearer " + worker.token)
            self.assertEqual(req.get_header("Claim-id"), self.claim["claim_id"])
            self.assertEqual(req.get_header("Lease-token"), self.claim["lease_token"])
            self.assertEqual(req.get_header("Worker-generation"), self.claim["worker_generation"])
            self.assertIn(raw, req.data)
            return io.BytesIO(json.dumps({"status": "stored", "file_id": "fixture-upload",
                "content_sha256": W.sha(raw), "size_bytes": len(raw)}).encode())
        worker.client = SimpleNamespace(open=open_request)
        receipt = worker._upload_evidence_once("fixture-task", path, "paired_live_preflight", timeout_seconds=3.5)
        self.assertTrue(W.confirmed_upload(receipt, raw))
        self.assertEqual(requests[-1]["timeout"], 3.5)
        worker._upload_evidence_once("fixture-task", path, "paired_live_preflight")
        self.assertEqual(requests[-1]["timeout"], 180)
        for invalid in (0, -1, True, 121, float("nan"), float("inf")):
            with self.assertRaisesRegex(ValueError, "bounded_upload_timeout_invalid"):
                worker._upload_evidence_once("fixture-task", path, "paired_live_preflight", timeout_seconds=invalid)
        self.assertEqual(len(requests), 2)
        PROOFS.append({"test": self.id(), "requests": requests, "actual_method": "_upload_evidence_once",
                       "network": "inert-open-fixture-only", "claim_headers_verified": True})

    def test_upload_wrong_receipt_cannot_claim_confirmed(self):
        original = self.worker._upload_evidence_once
        for field, value in (("status", "success"), ("file_id", "duplicate_local"),
                             ("content_sha256", "0" * 64), ("size_bytes", -1)):
            def bad(*args, **kwargs):
                receipt = original(*args, **kwargs)
                receipt[field] = value
                return receipt
            self.worker._upload_evidence_once = bad
            result = self.execute()
            self.assertEqual(result["status"], "partial")
            self.assertEqual(result["upload"]["status"], "UNCONFIRMED_PRESERVED_LOCALLY")
            self.assertTrue(Path(result["evidence_file"]).is_file())

    def test_engine_hash_mutation_stops_before_transport(self):
        (self.package / "qf_paired_calibration.py").write_bytes(b"raise RuntimeError('must not load')")
        self.assert_rejected("engine_hash_mismatch")
        self.assertFalse(self.get_calls)

    def test_mid_download_claim_or_params_change_fail_closed(self):
        def change_claim():
            self.worker._current_claim_context["claim_id"] = "other-claim"
        self.after_fetch = change_claim
        self.assert_rejected("active_claim_mismatch")
        self.assertFalse(list((self.worker.work_dir / "paired_live_preflight").rglob("evidence.json")))

    def test_preflight_deadline_cannot_start_get_or_unbounded_error_upload(self):
        task = self.worker.claim_task()
        self.worker.config["current_task"] = task["task_id"]
        values = iter((0, 130, 130, 130))
        result = W.execute(self.worker, task, _clock=lambda: next(values, 130))
        self.assertEqual(result["details"]["diagnostic"]["check"], "preflight_input_deadline")
        self.assertFalse(self.get_calls)
        self.assertFalse(self.uploads)
        self.assertEqual(result["upload"]["status"], "UNCONFIRMED_PRESERVED_LOCALLY")

    def test_original_snapshot_absence_not_historical_execution_proof(self):
        result = self.execute()
        snapshot = result["details"]["original_custody_snapshot"]
        self.assertEqual(snapshot["directory"], "ABSENT_PATH_AT_PROBE")
        self.assertIs(snapshot["absence_proves_never_executed"], False)
        self.assertIs(snapshot["execution_or_settlement_authorized"], False)
        self.assertFalse(snapshot["original_modified"])
        self.assertFalse(snapshot["outcome_fields_read"])
        PROOFS.append({"test": self.id(), "snapshot": snapshot})

    def test_original_snapshot_known_files_only_hash_no_parse_no_write(self):
        params = self.task["params"]
        key = W.sha(W.canonical_bytes(params["paired_execution_contract"]["allocation_id"]))
        root = self.worker.work_dir / "paired_execution" / key
        root.mkdir()
        opaque = b"opaque-PNL-SENSITIVE-test-fixture-not-json"
        (root / "engine-output.json").write_bytes(opaque)
        (root / "started.json").write_bytes(b"retained-original-start")
        (root / "unrelated.json").write_bytes(b"never inspect")
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.iterdir()}
        with patch.object(W, "parse", side_effect=AssertionError("MUST NOT PARSE ORIGINAL")), \
             patch.object(W, "allocation_lock", side_effect=AssertionError("NO ORIGINAL LOCK WRITE")):
            result = W.original_custody_snapshot(self.worker, params, deadline=time.monotonic() + 5, clock=time.monotonic)
        self.assertEqual(set(result["files"]), {"binding.json", "started.json", "pins.json", "engine-output.json",
            "engine-output.json.computing", "engine-output.json.completed", "evidence.json", "delivery.json"})
        self.assertEqual(result["files"]["engine-output.json"]["sha256"], W.sha(opaque))
        self.assertNotIn("PNL-SENSITIVE", json.dumps(result))
        self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.iterdir()})
        self.assertFalse((root / ".custody.lock").exists())
        PROOFS.append({"test": self.id(), "snapshot": result})

    def test_original_snapshot_symlink_oversize_fifo_deadline_no_follow(self):
        key = W.sha(W.canonical_bytes(self.task["params"]["paired_execution_contract"]["allocation_id"]))
        root = self.worker.work_dir / "paired_execution" / key
        root.mkdir()
        outside = self.root / "outside-secret.json"
        outside.write_bytes(b"secret-MUST-NOT-HASH")
        (root / "engine-output.json").symlink_to(outside)
        with (root / "evidence.json").open("wb") as f:
            f.truncate(W.MAX_OUTPUT + 1)
        os.mkfifo(root / "delivery.json")
        snap = lambda **kwargs: W.original_custody_snapshot(self.worker, self.task["params"], **kwargs)
        result = snap(deadline=time.monotonic() + 5, clock=time.monotonic)
        self.assertEqual(result["files"]["engine-output.json"]["file_type"], "LINK_OR_REPARSE")
        self.assertNotIn("sha256", result["files"]["engine-output.json"])
        self.assertEqual(result["files"]["delivery.json"]["file_type"], "NON_REGULAR")
        self.assertEqual(result["files"]["evidence.json"]["check"], "snapshot_size_limit")
        limited = snap(deadline=0, clock=lambda: 1)
        self.assertTrue(all(v["check"] == "snapshot_time_limit" for v in limited["files"].values()))
        shutil.rmtree(root)
        root.symlink_to(self.root, target_is_directory=True)
        self.assertEqual(snap(deadline=time.monotonic() + 5, clock=time.monotonic)["directory"], "UNREADABLE_OR_UNSAFE_PATH")

    def test_original_snapshot_expected_binding_and_conflict_neither_authorize_execution(self):
        params, marker = self.task["params"], self.task["params"]["paired_live_preflight"]
        root = self.worker.work_dir / "paired_execution" / W.sha(W.canonical_bytes(params["paired_execution_contract"]["allocation_id"]))
        root.mkdir()
        identity = marker["original_worker_identity"]
        expected = {"schema": W.SCHEMA, "claim": {"task_id": marker["original_task_id"],
            "claim_id": marker["original_claim_id"], "worker_generation": marker["original_worker_generation"]},
            "input": params["paired_input"], "contract": params["paired_execution_contract"],
            "params_sha256": marker["original_params_sha256"], "runtime_identity": {
                "worker_version": identity["version"], "runtime_source_hash": identity["source_hash"],
                "package_hash": identity["package_hash"], "manifest_identity_hash": identity["manifest_identity_hash"]}}
        path = root / "binding.json"
        path.write_bytes(W.canonical_bytes(expected))
        snap = lambda: W.original_custody_snapshot(self.worker, params, deadline=time.monotonic() + 5, clock=time.monotonic)
        first = snap()
        self.assertTrue(first["files"]["binding.json"]["matches_expected_binding_bytes"])
        path.write_bytes(W.canonical_bytes({**expected, "params_sha256": "0" * 64}))
        second = snap()
        self.assertFalse(second["files"]["binding.json"]["matches_expected_binding_bytes"])
        self.assertFalse(first["execution_or_settlement_authorized"])
        self.assertFalse(second["execution_or_settlement_authorized"])

    def test_original_snapshot_windows_reparse_parent_refused_without_content_read(self):
        root = self.worker.work_dir / "paired_execution" / W.sha(W.canonical_bytes(self.task["params"]["paired_execution_contract"]["allocation_id"]))
        root.mkdir()
        original_lstat = Path.lstat
        def reparse(path):
            info = original_lstat(path)
            if path == root:
                return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400)
            return info
        with patch.object(Path, "lstat", reparse):
            result = W.original_custody_snapshot(self.worker, self.task["params"], deadline=time.monotonic() + 5, clock=time.monotonic)
        self.assertEqual(result["directory"], "UNREADABLE_OR_UNSAFE_PATH")
        self.assertTrue(all(v["status"] == "NOT_INSPECTED" for v in result["files"].values()))


def main():
    paths = [REAL, *sorted((HERE / "candidate").glob("*.py")),
             N / "originals/paired_planned_task_20260913.json"]
    before = {str(p): W.sha(p.read_bytes()) for p in paths}
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(LivePreflightTests))
    unchanged = before == {str(p): W.sha(p.read_bytes()) for p in paths}
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    report = {"status": "PASS" if result.wasSuccessful() and unchanged else "FAIL", "tests": result.testsRun,
              "failures": len(result.failures), "errors": len(result.errors), "raw": stream.getvalue(),
              "input_hashes": before, "input_hashes_unchanged": unchanged, "proof": PROOFS,
              "actual_client_methods": ["claim_task", "execute_task"],
              "transport_child": "FIXED_GET_FIXTURE; actual atomic parent implementation",
              "authenticated_endpoint": "FIXTURE_NOT_LIVE", "real73": "QUALITY_ONLY",
              "economic_calculation": False, "production_mutation": False, "formal_acceptance": False}
    with (HERE / ("tests-" + stamp + ".json")).open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2); f.write("\n")
    print(stream.getvalue())
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
