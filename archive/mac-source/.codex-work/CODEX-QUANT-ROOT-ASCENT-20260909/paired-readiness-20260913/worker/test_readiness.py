"""Local engineering tests. Real 73-event input is quality-only, never calculate."""
import ast
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from typing import Optional
import unittest
from unittest.mock import patch

B = Path(__file__).resolve().parent
C = B / "candidate"
sys.path.insert(0, str(C))
import qf_paired_readiness as h
import qf_paired_calibration as core
from qf_research_artifact_transport import request_headers

PREPARED = B.parents[1] / "research-operating-20260913/paired/prepared"
REAL = PREPARED / "qf_research_artifact_ff7d0f833f9e4750474606896e10b97fcdb2488e4bd0fc4bb10cc384523d7131.json"
ORIGIN = "https://hub.invalid:8443"
REVISION = "59b7ae45a028b6175d2def3ad2198af88b0658166ac73087a9f3f7b2bd99507c"


def pins(raw):
    return h.synthetic_pins(raw)


class Worker:
    def __init__(self, root, task):
        self.node_id = "local-01"
        self.work_dir = Path(root)
        self.client = SimpleNamespace(base_url=ORIGIN, token="inert-local-token", ca_file=None)
        self.identity = {"identity_proven": True, "worker_version": "1.1.23.116",
                         "runtime_source_hash": "a" * 64, "package_hash": "b" * 64,
                         "manifest_identity_hash": "c" * 64}
        self.receipts = []
        self.activate(task)

    def activate(self, task):
        self.config = {"current_task": task["task_id"]}
        self._runtime_instance_id = task["worker_generation"]
        self._current_claim_context = {k: task[k] for k in ("task_id", "claim_id", "lease_token", "worker_generation")}

    def _local_package_identity(self, force=False):
        return dict(self.identity)

    def _research_artifact_url_allowed(self, url):
        return url.startswith(ORIGIN + "/api/research-artifact/")

    def upload_evidence(self, task_id, path, task_type):
        raw = Path(path).read_bytes()
        self.receipts.append((task_id, task_type, h.sha(raw)))
        return {"status": "stored", "file_id": "evidence-" + h.sha(raw),
                "content_sha256": h.sha(raw), "size_bytes": len(raw)}

    _upload_evidence_once = upload_evidence


def task(raw):
    return {"task_id": "engineering-readiness-001", "task_type": h.TASK_TYPE, "target_node": "local-01",
        "claim_id": "claim-001", "lease_token": "inert-lease", "worker_generation": "generation-001",
        "params": {"schema": h.SCHEMA, "action": "prove", "engineering_only": True,
        "increment_economic_trial": False, "model_calls": 0,
        "require_worker_identity": {"version": "1.1.23.116", "source_hash": "a" * 64,
                                    "package_hash": "b" * 64, "manifest_identity_hash": "c" * 64},
        "module_sha256": {name: h.sha((C / name).read_bytes()) for name in h.MODULES},
        "private_input": {"url": ORIGIN + "/api/research-artifact/private/" + REVISION + "/qf_research_artifact_" + h.sha(raw) + ".json",
                          "sha256": h.sha(raw), "bytes": len(raw), "pins": pins(raw)},
        "synthetic_fixture_sha256": h.sha((C / h.FIXTURE).read_bytes()), "max_seconds": 120}}


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=B)
        self.root = Path(self.temp.name).resolve()
        self.raw = REAL.read_bytes()
        self.task = task(self.raw)
        self.worker = Worker(self.root, self.task)
        self.downloads, self.commands = [], []
        self.original_run = h.run_child

    def tearDown(self):
        self.temp.cleanup()

    def fetch(self, url, dest, sha256, **kwargs):
        headers = request_headers(url, kwargs["user_agent"], kwargs["authorization"], kwargs["auth_origin"])
        self.assertTrue(any(str(k).lower() == "authorization" for k in headers))
        self.assertEqual(sha256, h.sha(self.raw))
        self.assertEqual(kwargs["max_bytes"], len(self.raw))
        self.downloads.append({"private": True, "sha256": sha256})
        dest.write_bytes(self.raw)
        return {"sha256": sha256, "bytes": len(self.raw), "attempts": 1, "events": [{"ok": True}]}

    def run_child(self, command, directory, label, timeout):
        self.commands.append((command, label))
        if label == "engine":
            source = Path(command[command.index("--input") + 1])
            self.assertEqual(source.read_bytes(), (C / h.FIXTURE).read_bytes())
            self.assertNotEqual(h.sha(source.read_bytes()), h.sha(self.raw))
            self.assertEqual(source.parent.name, "synthetic")
        return self.original_run(command, directory, label, timeout)

    def execute(self, t=None):
        with patch.object(h, "download_atomic", side_effect=self.fetch), patch.object(h, "run_child", side_effect=self.run_child):
            return h.execute(self.worker, self.task if t is None else t)

    def good(self):
        result = self.execute()
        self.assertEqual(result["status"], "success", result)
        return result

    def custody(self):
        return self.root / "paired_readiness" / h.sha(self.task["task_id"].encode())

    def recover_task(self, result):
        t = copy.deepcopy(self.task)
        t.update(task_id="engineering-recovery-002", claim_id="claim-002", worker_generation="generation-002")
        p = t["params"]
        for k in ("private_input", "synthetic_fixture_sha256", "max_seconds"):
            p.pop(k)
        p.update(action="recover_only", original_task_id=self.task["task_id"],
                 original_binding_sha256=result["details"]["original_binding_sha256"])
        self.worker.activate(t)
        return t

    def test_01_real73_quality_synthetic_only_cli_and_stored_receipt(self):
        r = self.good()
        d = r["details"]
        q = d["private_quality"]["quality"]
        self.assertEqual(q["events"], 73)
        self.assertEqual(sum(i["rows"] for i in q["provenance"] if i["kind"] == "funding"), 81)
        self.assertTrue(q["no_economic_results_computed"])
        self.assertEqual(d["private_quality"]["loaded_module_sha256"], self.task["params"]["module_sha256"])
        self.assertTrue(d["private_transport"]["authenticated_private"])
        self.assertEqual(d["synthetic_original"]["result"]["quality"]["events"], 2)
        self.assertEqual(d["authority_class"], h.AUTHORITY)
        self.assertEqual(d["economic_trial_increment"], 0)
        self.assertEqual(d["independent_economic_evidence_increment"], 0)
        self.assertNotIn("paired_result", d)
        self.assertNotIn(self.worker.client.token, json.dumps(r))
        self.assertNotIn(self.task["lease_token"], json.dumps(r))
        self.assertEqual([label for _, label in self.commands], ["quality", "engine"])

    def test_02_replay_is_stored_original_without_fetch_or_spawn(self):
        first = self.good()
        with patch.object(h, "download_atomic", side_effect=AssertionError("refetch")), patch.object(h, "process_once", side_effect=AssertionError("recalculate")):
            second = h.execute(self.worker, self.task)
        self.assertEqual(first, second)

    def test_03_new_generation_maintenance_recovery_no_fetch_or_spawn(self):
        first = self.good()
        t = self.recover_task(first)
        with patch.object(h, "download_atomic", side_effect=AssertionError("refetch")), patch.object(h, "process_once", side_effect=AssertionError("spawn")):
            r = h.execute(self.worker, t)
        self.assertEqual(r["status"], "success", r)
        self.assertEqual(r["details"]["synthetic_output_sha256"], first["details"]["synthetic_output_sha256"])
        self.assertEqual(r["details"]["execution_binding"]["claim"]["worker_generation"], "generation-002")

    def test_04_pure_grammar_no_files_native_or_auth(self):
        reduced = {k: self.task[k] for k in ("task_id", "task_type", "params", "target_node")}
        with patch.object(Path, "open", side_effect=AssertionError("IO")), patch.object(h, "input_download_auth", side_effect=AssertionError("auth")):
            self.assertEqual(h.validate_contract(reduced, ORIGIN), self.task["params"])

    def test_05_extra_control_fields_rejected(self):
        for key, value in {"command": "arbitrary", "program_id": "x", "allocation_id": "x",
                           "reopen_sha256": "f" * 64, "synthetic_input": self.raw.decode(),
                           "profile": "x", "live_forbidden": True}.items():
            with self.subTest(key=key):
                t = copy.deepcopy(self.task)
                t["params"][key] = value
                with self.assertRaises(h.ExecutionError):
                    h.validate_contract(t, ORIGIN)

    def test_06_private_origin_path_and_query_attacks(self):
        good = self.task["params"]["private_input"]["url"]
        for url in (good.replace("/private/", "/"), good.replace("hub.invalid", "evil.invalid"),
                    good.replace("https:", "http:"), good + "?token=x", good + "#x",
                    good.replace("/private/", "/private/../"), good.replace("/private/", "/private/%2e%2e/"),
                    good.replace("https://", "https://user:pw@"), good.replace(":8443", ":8444")):
            with self.subTest(url=url):
                t = copy.deepcopy(self.task)
                t["params"]["private_input"]["url"] = url
                with self.assertRaises(h.ExecutionError): h.validate_contract(t, ORIGIN)

    def test_07_missing_auth_refuses_before_any_attempt(self):
        self.worker.client.token = None
        r = self.execute()
        self.assertEqual(r["details"]["failure_code"], "private_input_credential_missing")
        self.assertFalse(self.downloads or self.commands)

    def test_08_stale_generation_rejected(self):
        self.worker._runtime_instance_id = "new"
        r = self.execute()
        self.assertEqual(r["details"]["failure_code"], "stale_generation")
        self.assertFalse(self.downloads)

    def test_09_claim_token_mismatch_rejected(self):
        self.task["lease_token"] = "wrong"
        self.assertEqual(self.execute()["status"], "failed")
        self.assertFalse(self.downloads)

    def test_10_runtime_identity_missing_or_false(self):
        for value in (None, False, "true"):
            with self.subTest(value=value):
                self.worker.identity["identity_proven"] = value
                self.assertEqual(self.execute()["status"], "failed")
        self.assertFalse(self.downloads)

    def test_11_wrong_module_fails_before_fetch(self):
        self.task["params"]["module_sha256"]["qf_paired_calibration.py"] = "f" * 64
        self.assertEqual(self.execute()["details"]["failure_code"], "module_hash_mismatch")
        self.assertFalse(self.downloads)

    def test_12_fixture_cannot_be_selected_as_real_payload(self):
        self.task["params"]["synthetic_fixture_sha256"] = h.sha(self.raw)
        self.assertEqual(self.execute()["details"]["failure_code"], "synthetic_fixture_mismatch")
        self.assertFalse(self.downloads or self.commands)

    def test_13_downloaded_content_hash_mismatch_no_quality_or_execution(self):
        def wrong(url, dest, sha256, **kwargs):
            dest.write_bytes(b"{}"); return {"sha256": sha256, "bytes": 2}
        with patch.object(h, "download_atomic", side_effect=wrong):
            r = h.execute(self.worker, self.task)
        self.assertEqual(r["status"], "failed")
        self.assertFalse((self.custody() / "synthetic/started.json").exists())

    def test_14_quality_content_mutation_rejected_on_recovery(self):
        first = self.good()
        path = self.custody() / "quality.json"
        q = json.loads(path.read_bytes()); q["quality"]["events"] = 999
        path.write_bytes(h.canonical_bytes(q))
        r = self.execute(self.recover_task(first))
        self.assertEqual(r["details"]["failure_code"], "quality_binding_conflict")

    def test_15_output_mutation_preserves_original_no_recompute(self):
        first = self.good()
        path = self.custody() / "synthetic/engine-output.json"
        original = path.read_bytes()
        path.write_bytes(original + b" ")
        t = self.recover_task(first)
        r = self.execute(t)
        self.assertEqual(r["details"]["failure_code"], "sealed_output_custody_mismatch")
        self.assertEqual(path.read_bytes(), original + b" ")
        self.assertEqual(len(self.commands), 2)

    def test_16_missing_completed_receipt_never_reexecutes(self):
        self.good()
        (self.custody() / "synthetic/engine-output.json.completed").unlink()
        with patch.object(h, "process_once", side_effect=AssertionError("rerun")):
            r = h.execute(self.worker, self.task)
        self.assertEqual(r["status"], "failed")

    def test_17_recovery_missing_original_does_not_create_or_fetch(self):
        t = self.recover_task({"details": {"original_binding_sha256": "f" * 64}})
        self.assertEqual(self.execute(t)["details"]["failure_code"], "original_custody_missing")
        self.assertFalse(self.downloads or self.commands)

    def test_18_recovery_wrong_binding_rejected(self):
        first = self.good()
        t = self.recover_task(first); t["params"]["original_binding_sha256"] = "f" * 64
        self.assertEqual(self.execute(t)["details"]["failure_code"], "original_binding_mismatch")

    def test_19_upload_receipt_reconciliation_and_idempotence(self):
        with patch.object(self.worker, "upload_evidence", return_value={"status": "skipped_duplicate"}):
            r = self.good()
        self.assertTrue(r["evidence_id"].startswith("evidence-"))

    def test_20_unconfirmed_upload_not_success(self):
        with patch.object(self.worker, "upload_evidence", return_value={"status": "stored", "file_id": "x"}):
            r = self.execute()
        self.assertEqual(r["details"]["failure_code"], "engineering_evidence_receipt_unconfirmed")
        self.assertEqual(len(self.commands), 2)
        good = self.good()
        self.assertEqual(len(self.commands), 2)

    def test_21_transport_receipt_mutation_rejected(self):
        first = self.good()
        path = self.custody() / "transport.json"
        value = json.loads(path.read_bytes()); value["authenticated_private"] = False
        path.write_bytes(h.canonical_bytes(value))
        self.assertEqual(self.execute(self.recover_task(first))["details"]["failure_code"], "transport_binding_conflict")

    def test_22_user_path_symlink_refused(self):
        outside = self.root / "outside"; outside.mkdir()
        (self.root / "paired_readiness").symlink_to(outside, target_is_directory=True)
        self.assertEqual(self.execute()["status"], "failed")
        self.assertEqual(list(outside.iterdir()), [])

    def test_23_timeout_reaped_and_custody_not_retried(self):
        calls = []
        def fail(command, directory, label, timeout):
            calls.append(label)
            if label == "engine": raise subprocess.TimeoutExpired(command, timeout)
            return self.original_run(command, directory, label, timeout)
        with patch.object(h, "download_atomic", side_effect=self.fetch), patch.object(h, "run_child", side_effect=fail):
            self.assertEqual(h.execute(self.worker, self.task)["status"], "failed")
            self.assertEqual(h.execute(self.worker, self.task)["details"]["failure_code"], "synthetic_attempt_recover_only")
        self.assertEqual(calls, ["quality", "engine"])

    def test_24_task_input_replacement_not_replay(self):
        self.good()
        self.task["params"]["private_input"]["pins"]["research_id"] = "renamed"
        self.assertEqual(self.execute()["details"]["failure_code"], "immutable_custody_conflict")

    def test_25_quality_call_never_invokes_cashflows(self):
        with patch.object(core, "calculate", side_effect=AssertionError("real outcome")), patch.object(core, "_leg", side_effect=AssertionError("leg")):
            quality = core.validate_bundle(self.raw, pins(self.raw), deadline_monotonic=time.monotonic() + 25)
        self.assertEqual(quality["events"], 73)

    def test_30_actual_frozen_revision_url_and_bad_revision_grammar(self):
        self.assertEqual(h.sha(self.raw), "ff7d0f833f9e4750474606896e10b97fcdb2488e4bd0fc4bb10cc384523d7131")
        self.assertEqual(h.validate_contract(self.task, ORIGIN), self.task["params"])
        for bad in ("", "a" * 63, "g" * 64, "../" + REVISION, "%2e%2e", REVISION + "/extra"):
            t = copy.deepcopy(self.task)
            t["params"]["private_input"]["url"] = t["params"]["private_input"]["url"].replace(REVISION, bad)
            with self.assertRaises(h.ExecutionError): h.validate_contract(t, ORIGIN)

    def test_31_cross_python_process_recovery_without_fetch_spawn(self):
        first = self.good()
        recovery = self.recover_task(first)
        task_path = self.root / "maintenance-task.json"
        task_path.write_text(json.dumps(recovery))
        command = [sys.executable, "-B", "-c", """
import json,sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,sys.argv[1])
import test_readiness as t
task=json.loads(Path(sys.argv[2]).read_bytes())
worker=t.Worker(Path(sys.argv[2]).parent,task)
with patch.object(t.h,'download_atomic',side_effect=AssertionError('fetch')), patch.object(t.h,'process_once',side_effect=AssertionError('spawn')):
 result=t.h.execute(worker,task)
print(json.dumps({'status':result['status'],'details':result['details']}))
""", str(B), str(task_path)]
        process = subprocess.run(command, capture_output=True, text=True, timeout=20)
        self.assertEqual(process.returncode, 0, process.stderr)
        result = json.loads(process.stdout)
        self.assertEqual(result["status"], "success", result)
        self.assertEqual(result["details"]["synthetic_output_sha256"], first["details"]["synthetic_output_sha256"])

    def test_32_real_subprocess_timeout_killed_and_reaped(self):
        with (self.root / "sleep.stdout").open("wb") as out, (self.root / "sleep.stderr").open("wb") as err:
            with self.assertRaises(subprocess.TimeoutExpired) as caught:
                h.process_once([sys.executable, "-B", "-c", "import time;time.sleep(10)"],
                               timeout=0.05, stdout=out, stderr=err, stdin=subprocess.DEVNULL)
        self.assertGreater(caught.exception.started_pid, 0)
        if os.name != "nt":
            with self.assertRaises(ProcessLookupError): os.kill(caught.exception.started_pid, 0)

    def test_33_expired_shared_deadline_fails_before_replay(self):
        self.good()
        directory = self.custody()
        binding = h.stored(directory / "binding.json")
        with self.assertRaisesRegex(h.ExecutionError, "proof_deadline"):
            h.verify_original(directory, binding, time.monotonic() - 1)


class ActualClientIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=B)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / "local_worker_client.py"
        self.source.write_bytes((C / "local_worker_client.py").read_bytes())
        tree = ast.parse(self.source.read_text())
        names = {"_local_package_identity", "_identity_from_manifest", "_manifest_identity_hash", "_verify_manifest_files"}
        methods = [m for cl in tree.body if isinstance(cl, ast.ClassDef) for m in cl.body
                   if isinstance(m, ast.FunctionDef) and m.name in names]
        self.assertEqual(len(methods), 4)
        ns = {"Path": Path, "Optional": Optional, "time": time, "json": json, "hashlib": hashlib,
              "__file__": str(self.source), "VERSION": "1.1.23.116", "now_iso": lambda: "TEST",
              "normalize_worker_version": lambda s: str(s or "").lstrip("Vv"),
              "file_hash": lambda p: h.sha(Path(p).read_bytes()),
              "atomic_write_json": lambda p, obj: p.write_text(json.dumps(obj))}
        node = ast.ClassDef(name="Actual", bases=[], keywords=[], body=methods, decorator_list=[])
        module = ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[]))
        exec(compile(module, str(self.source), "exec"), ns)
        self.worker = ns["Actual"]()
        self.worker._package_identity_cache = {"identity_proven": True, "package_hash": "old-true"}
        self.worker._package_identity_checked_monotonic = time.monotonic()
        self.worker._runtime_source_hash = h.sha(self.source.read_bytes())
        self.worker._installed_identity_path = self.root / "no-cached-manifest.json"
        self.worker._fetch_worker_manifest = lambda timeout: (_ for _ in ()).throw(RuntimeError("OFFLINE"))
        self.manifest = {"worker_version": "1.1.23.116", "package_hash": "b" * 64,
                         "source_hash": h.sha(self.source.read_bytes()), "files": [
                         {"path": self.source.name, "sha256": h.sha(self.source.read_bytes())}]}

    def tearDown(self): self.temp.cleanup()

    def test_26_actual_valid_manifest_returns_identity_proven_true(self):
        (self.root / "worker_release_manifest.json").write_text(json.dumps(self.manifest))
        result = self.worker._local_package_identity(force=True)
        self.assertIs(result["identity_proven"], True)
        self.assertEqual(result["package_hash"], "b" * 64)

    def test_27_missing_manifest_cannot_borrow_old_true(self):
        result = self.worker._local_package_identity(force=True)
        self.assertIs(result["identity_proven"], False)
        self.assertEqual(result["package_hash"], "")

    def test_28_invalid_manifest_cannot_borrow_old_true(self):
        for mutation in ("wrong-source", "wrong-member", "wrong-version", "malformed"):
            with self.subTest(mutation=mutation):
                m = copy.deepcopy(self.manifest)
                if mutation == "wrong-source": m["source_hash"] = "f" * 64
                if mutation == "wrong-member": m["files"][0]["sha256"] = "f" * 64
                if mutation == "wrong-version": m["worker_version"] = "1.1.23.115"
                (self.root / "worker_release_manifest.json").write_text("{" if mutation == "malformed" else json.dumps(m))
                result = self.worker._local_package_identity(force=True)
                self.assertIs(result["identity_proven"], False)
                self.assertEqual(result["package_hash"], "")

    def test_29_valid_then_missing_forced_recheck_resets_true(self):
        path = self.root / "worker_release_manifest.json"
        path.write_text(json.dumps(self.manifest))
        self.assertIs(self.worker._local_package_identity(force=True)["identity_proven"], True)
        path.unlink()
        self.assertIs(self.worker._local_package_identity(force=True)["identity_proven"], False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
