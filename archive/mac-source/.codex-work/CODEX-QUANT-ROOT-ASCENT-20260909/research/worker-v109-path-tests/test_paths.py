"""Offline candidate tests: real materialization/transport with injected Windows opens."""
import ast
import builtins
import copy
import errno
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent
CANDIDATE = BASE / "worker-v109"
sys.dont_write_bytecode = True
sys.path.insert(0, str(CANDIDATE))
import local_worker_client as worker
import qf_research_artifact_transport as transport

WIN_WORK = PureWindowsPath(r"C:\quant-fabric\workers\local-01\work")
V7 = json.loads((HERE.parent / "v7-result.json").read_bytes())
V8 = json.loads((HERE.parent / "v8-result.json").read_bytes())
START = 1704067200000
END = START + 86400000
CANARY = "SECRET_PATH_OR_TOKEN_MUST_NOT_ESCAPE"
BASE_DOWNLOAD = transport.download_atomic


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def os_error(number=errno.ENOENT, native=None):
    error = OSError(number, CANARY, "C:\\" + CANARY)
    if native is not None:
        error.winerror = native
    return error


def fixture(record=V8):
    art = record["research_input_artifact"]
    params = dict(candidate_id="synthetic-v109-only", pair="BNB/USDT:USDT",
                  timeframe="1h", timerange="20240101-20240102", required_components=["ohlcv"],
                  strategy_artifact_sha256="a" * 64, strategy_contract_sha256="b" * 64,
                  execution_contract_sha256="c" * 64)
    identity = {k: v for k, v in params.items() if k != "required_components"}
    manifest = copy.deepcopy(V7["research_input_artifact"]["manifest"])
    manifest.update(artifact_id=art["artifact_id"], artifact_version=art["artifact_version"],
                    research_identity=identity, requested_window=dict(start_inclusive_ms=START,
                        end_exclusive_ms=END, semantics="start_inclusive_end_exclusive_utc_v1"))
    row = [START, 1, 2, 1, 2, 3]
    component = dict(component="ohlcv", artifact_path="data/futures/BNB_USDT_USDT-1h-futures.json",
                     artifact_type="freqtrade_json_rows_v1", pair=params["pair"], timeframe="1h",
                     row_count=1, expected_cadence_ms=3600000, first_timestamp_ms=START,
                     last_timestamp_ms=START, data_completeness="complete",
                     coverage=dict(start_inclusive_ms=START, end_exclusive_ms=END), sha256=sha(encode([row])))
    manifest["components"] = [component]
    spec = dict(source_mode="hub_prepared_offline", artifact_id=art["artifact_id"],
                artifact_version=art["artifact_version"], research_identity=identity,
                research_identity_sha256=sha(encode(identity)),
                bundle_url="https://hub.invalid/api/research-artifact/qf_research_artifact_test.zip",
                manifest_url="https://hub.invalid/api/research-artifact/qf_research_artifact_test.json")
    params["research_input_artifact"] = spec
    return params, manifest, {component["artifact_path"]: encode([row])}


def package(params, manifest, members, embedded=None):
    manifest_bytes = encode(manifest)
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as archive:
        archive.writestr("manifest.json", manifest_bytes if embedded is None else embedded)
        for name, body in members.items():
            archive.writestr(name, body)
    bundle = raw.getvalue()
    params["research_input_artifact"].update(manifest_sha256=sha(manifest_bytes), bundle_sha256=sha(bundle))
    return {"manifest": manifest_bytes, "bundle": bundle}


class PathTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE, prefix="t")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.obj = worker.LocalWorker.__new__(worker.LocalWorker)
        self.obj.work_dir = self.root / "work"
        self.obj.work_dir.mkdir()
        self.obj.api_url = "https://hub.invalid"
        self.obj.node_id = "local-01"
        self.obj.client = Mock(ca_file="synthetic-unused")
        self.obj._run_process = Mock(side_effect=AssertionError("engine forbidden"))
        self.obj._freqtrade_layout = Mock(side_effect=AssertionError("live fallback forbidden"))
        self.params, self.manifest, self.members = fixture()
        self.jobs = []
        self.opens = []
        self.injected_error = None
        # Model the target's absolute Windows base while all real test files
        # remain under the two owned directories. The production budget runs.
        original_budget = worker.LocalWorker._research_artifact_path_budget
        def budget(path):
            with patch.object(worker.os.path, "abspath", return_value=str(self.windows(path))):
                original_budget(path)
        self.budget_patch = patch.object(worker.LocalWorker, "_research_artifact_path_budget", staticmethod(budget))
        self.budget_patch.start()
        self.addCleanup(self.budget_patch.stop)

    def windows(self, path):
        relative = Path(path).relative_to(self.obj.work_dir)
        return WIN_WORK.joinpath(*relative.parts)

    def fake_child(self, argv, **kw):
        job = json.loads(kw["input"])
        self.jobs.append(job)
        stage = "manifest" if job["url"].endswith(".json") else "bundle"
        body = self.payload[stage]
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.status = 200
        response.geturl.return_value = job["url"]
        response.headers = {"Content-Length": str(len(body))}
        response.isclosed.return_value = False
        response.read1.side_effect = [body, b""]
        real_open = builtins.open
        def windows_open(path, mode="r", *args, **kwargs):
            if mode == "xb":
                length = len(str(self.windows(path)).encode("utf-16-le")) // 2
                self.opens.append(length)
                if self.injected_error:
                    raise self.injected_error
                if length >= 260:
                    raise os_error(errno.ENOENT, 206)
            return real_open(path, mode, *args, **kwargs)
        with patch.object(transport.ssl, "create_default_context"), patch.object(
            transport, "build_opener") as opener, patch("builtins.open", side_effect=windows_open):
            opener.return_value.open.return_value = response
            result = transport.fetch_once(job)
        return subprocess.CompletedProcess(argv, 0, json.dumps(result), "")

    def invoke(self, task=None, obj=None, repack=True, pipeline=False):
        if repack:
            self.payload = package(self.params, self.manifest, self.members)
        def download(*args, **kwargs):
            return BASE_DOWNLOAD(*args, **kwargs, _run=self.fake_child)
        with patch.object(transport, "download_atomic", side_effect=download), patch(
                "socket.socket", side_effect=AssertionError("network forbidden")):
            method = (obj or self.obj)._run_structured_backtest if pipeline else (obj or self.obj)._prepare_research_input_artifact
            return method(task or V8["task_id"], self.params)

    def require_blocked(self, result, expected=None):
        self.assertFalse(result["ok"], result)
        self.assertNotEqual(result.get("source_mode"), "worker_self_fetch")
        if expected:
            self.assertIn(expected, result["errors"])
        self.obj._run_process.assert_not_called()
        self.obj._freqtrade_layout.assert_not_called()

    def prepared(self):
        result = self.invoke()
        self.assertTrue(result["ok"], result)
        return Path(result["root"])

    def test_exact_legacy_v7_253_pass_v8_271_fail_compact_both_pass(self):
        old = load("v108_path_negative_control", BASE / "worker-v108/local_worker_client.py")
        old_transport = load("v108_transport_negative_control", BASE / "worker-v108/qf_research_artifact_transport.py")
        for record, length in ((V7, 253), (V8, 271)):
            with self.subTest(length=length):
                self.params, self.manifest, self.members = fixture(record)
                obj = old.LocalWorker.__new__(old.LocalWorker)
                obj.__dict__.update(self.obj.__dict__)
                self.jobs.clear()
                self.opens.clear()
                original_fetch = transport.fetch_once
                # Actual old child classifier, not just old directory arithmetic.
                with patch.object(transport, "fetch_once", old_transport.fetch_once), patch.object(
                        old_transport, "build_opener", side_effect=lambda *args: transport.build_opener(*args)):
                    legacy = self.invoke(record["task_id"], obj)
                self.assertIs(transport.fetch_once, original_fetch)
                self.assertEqual(self.opens[0], length)
                self.assertEqual(legacy["ok"], record is V7)
                if record is V8:
                    self.assertEqual(legacy["download_failure"]["code"], "local_io_failed")
                    self.assertNotIn("errno", legacy["download_failure"])
                self.jobs.clear()
                self.opens.clear()
                compact = self.invoke(record["task_id"])
                self.assertTrue(compact["ok"], compact)
                self.assertEqual(len(self.jobs), 2)
                self.assertLessEqual(max(self.opens), 240)
                print(json.dumps({"case": "windows_open_injection", "version": "v7" if record is V7 else "v8",
                                  "legacy_partial_units": length, "legacy_ok": legacy["ok"],
                                  "compact_partial_units": self.opens, "compact_ok": True}, sort_keys=True))

    def test_same_identity_cache_revalidated_no_download(self):
        first = self.prepared()
        self.jobs.clear()
        result = self.invoke(repack=False)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["cache_hit"])
        self.assertEqual(Path(result["root"]), first)
        self.assertEqual(self.jobs, [])

    def test_various_ids_bounded_and_no_task_normalization_collision(self):
        roots = set()
        for task, artifact_id, version in (("a/b", "ab", "1"), ("a_b", "ab", "1"),
                ("x" * 500, "a" * 161, "v" * 81), ("TASK", "CON", "1"),
                ("task", "con", "1"), ("id\x00separator", "normal.id-1", "1")):
            with self.subTest(task_length=len(task)):
                self.params, self.manifest, self.members = fixture()
                self.params["research_input_artifact"].update(artifact_id=artifact_id, artifact_version=version)
                self.manifest.update(artifact_id=artifact_id, artifact_version=version)
                result = self.invoke(task)
                self.assertTrue(result["ok"], result)
                self.assertEqual(len(Path(result["root"]).name), 64)
                roots.add(result["root"])
        self.assertEqual(len(roots), 6)
        self.assertLessEqual(max(self.opens), 240)

    def test_full_identity_key_each_dimension_and_canonical_order(self):
        identity = dict(task_id="a", consumer_node="local-01", artifact_id="ab", artifact_version="1",
                        bundle_sha256="a" * 64, manifest_sha256="b" * 64, research_identity_sha256="c" * 64)
        original = self.obj._research_artifact_compact_workspace(identity)[1]
        self.assertEqual(original, self.obj._research_artifact_compact_workspace(dict(reversed(list(identity.items()))))[1])
        for key in identity:
            mutated = dict(identity, **{key: identity[key] + "x"})
            self.assertNotEqual(original, self.obj._research_artifact_compact_workspace(mutated)[1])

    def test_cached_manifest_corruption_is_not_repaired_or_downloaded(self):
        root = self.prepared()
        manifest = json.loads((root / "manifest.json").read_bytes())
        manifest["components"] = []
        (root / "manifest.json").write_bytes(encode(manifest))
        self.jobs.clear()
        self.require_blocked(self.invoke(repack=False), "artifact_manifest_hash_mismatch")
        self.assertEqual(self.jobs, [])

    def test_cached_bundle_corruption_no_download(self):
        root = self.prepared()
        (root / "transport.zip").write_bytes(b"bad")
        self.jobs.clear()
        self.require_blocked(self.invoke(repack=False), "artifact_cached_bundle_hash_mismatch")
        self.assertEqual(self.jobs, [])

    def test_cached_member_corruption_no_download(self):
        root = self.prepared()
        (root / next(iter(self.members))).write_bytes(b"bad")
        self.jobs.clear()
        self.require_blocked(self.invoke(repack=False), "artifact_component_hash_mismatch")
        self.assertEqual(self.jobs, [])

    def test_replay_marker_wrong_task_consumer_research_or_hash(self):
        root = self.prepared()
        marker = root / ".materialization.json"
        original = json.loads(marker.read_bytes())
        for key in ("schema_version", "task_id", "consumer_node", "artifact_id", "artifact_version",
                    "research_identity_sha256", "bundle_sha256", "manifest_sha256"):
            with self.subTest(key=key):
                marker.write_bytes(encode(dict(original, **{key: "wrong"})))
                self.jobs.clear()
                self.require_blocked(self.invoke(repack=False), "artifact_cached_identity_mismatch")
                self.assertEqual(self.jobs, [])

    def test_cross_task_cache_copy_cannot_replay(self):
        root = self.prepared()
        identity = json.loads((root / ".materialization.json").read_bytes())
        identity.pop("materialized_at")
        identity["task_id"] = "other-task"
        other = self.obj._research_artifact_compact_workspace(identity)[1]
        shutil.copytree(root, other)
        self.jobs.clear()
        self.require_blocked(self.invoke("other-task", repack=False), "artifact_cached_identity_mismatch")
        self.assertEqual(self.jobs, [])

    def test_missing_marker_manifest_bundle_member_cache_failclosed(self):
        for name in (".materialization.json", "manifest.json", "transport.zip", next(iter(self.members))):
            with self.subTest(name=name):
                root = self.prepared()
                (root / name).unlink()
                self.jobs.clear()
                self.require_blocked(self.invoke(repack=False))
                self.assertEqual(self.jobs, [])
                shutil.rmtree(root)

    def test_cached_required_component_and_pair_contract_rechecked(self):
        self.prepared()
        self.params["required_components"].append("funding")
        self.require_blocked(self.invoke(repack=False), "artifact_required_components_missing")
        self.params["required_components"] = ["ohlcv"]
        self.params["data_pairs"] = ["WRONG"]
        self.require_blocked(self.invoke(repack=False), "artifact_component_pair_mismatch")

    def test_manifest_task_research_identity_mismatch(self):
        self.manifest["research_identity"] = dict(self.manifest["research_identity"], candidate_id="wrong")
        self.require_blocked(self.invoke(), "artifact_research_identity_mismatch")
        self.assertEqual(len(self.jobs), 1)

    def test_task_declared_identity_and_identity_hash_mismatch(self):
        self.params["candidate_id"] = "wrong"
        self.require_blocked(self.invoke(), "task_artifact_research_identity_mismatch")
        self.params, self.manifest, self.members = fixture()
        self.params["research_input_artifact"]["research_identity_sha256"] = "0" * 64
        self.require_blocked(self.invoke(), "task_research_identity_hash_mismatch")
        self.assertEqual(self.jobs, [])

    def test_missing_or_invalid_spec_fields_no_network(self):
        original = copy.deepcopy(self.params)
        for key in ("source_mode", "artifact_id", "artifact_version", "manifest_url", "bundle_url", "research_identity"):
            self.params = copy.deepcopy(original)
            self.params["research_input_artifact"].pop(key)
            self.require_blocked(self.invoke())
        self.assertEqual(self.jobs, [])

    def test_missing_required_bundle_component(self):
        self.members.clear()
        self.require_blocked(self.invoke(), "artifact_declared_component_missing_from_bundle")

    def test_future_rows_failclosed_with_matching_hashes(self):
        item = self.manifest["components"][0]
        rows = [[END, 1, 2, 1, 2, 3]]
        self.members[item["artifact_path"]] = encode(rows)
        item.update(sha256=sha(encode(rows)), first_timestamp_ms=END, last_timestamp_ms=END,
                    coverage=dict(start_inclusive_ms=START, end_exclusive_ms=END + 3600000))
        self.require_blocked(self.invoke(), "artifact_component_future_data")

    def test_bundle_manifest_mismatch(self):
        self.payload = package(self.params, self.manifest, self.members, embedded=b"{}")
        self.require_blocked(self.invoke(repack=False), "artifact_bundle_manifest_mismatch")

    def test_traversal_windows_drive_ads_reserved_and_alias_paths(self):
        for name in ("../outside", "/tmp/outside", "data/../../outside", "data/C:/outside",
                     "data/a:stream", "data/CON.json", "data/dir./f.json", "data/f.json ",
                     "data/../x", "data\\..\\x", "data/\x00x", "data/abc?/x"):
            with self.subTest(name=repr(name)):
                self.params, self.manifest, self.members = fixture()
                self.manifest["components"][0]["artifact_path"] = name
                self.require_blocked(self.invoke(), "artifact_component_path_duplicate_or_invalid")

    def test_undeclared_zip_pathescape(self):
        self.members["../outside"] = b"secret"
        self.require_blocked(self.invoke(), "artifact_member_name_invalid_or_duplicate")
        self.assertFalse((self.obj.work_dir / "outside").exists())

    def test_windows_case_alias_components(self):
        second = copy.deepcopy(self.manifest["components"][0])
        second.update(component="mark", artifact_path=second["artifact_path"].upper().replace("DATA/", "data/"))
        self.manifest["components"].append(second)
        self.require_blocked(self.invoke(), "artifact_component_path_duplicate_or_invalid")

    def test_symlink_root_member_parent_and_hardlink_cache_blocked(self):
        root = self.prepared()
        member = root / next(iter(self.members))
        outside = self.root / "outside"
        outside.write_bytes(member.read_bytes())
        member.unlink()
        member.symlink_to(outside)
        self.require_blocked(self.invoke(repack=False), "artifact_local_path_link")
        member.unlink()
        os.link(outside, member)
        self.require_blocked(self.invoke(repack=False), "artifact_local_path_link")
        member.unlink()
        member.parent.rmdir()
        member.parent.symlink_to(self.root, target_is_directory=True)
        self.require_blocked(self.invoke(repack=False), "artifact_local_path_link")
        shutil.rmtree(root)
        root.symlink_to(self.root, target_is_directory=True)
        self.require_blocked(self.invoke(repack=False), "artifact_local_path_link")

    def test_too_long_member_rejected_before_bundle_download(self):
        self.manifest["components"][0]["artifact_path"] = "data/" + "x" * 200 + ".json"
        self.require_blocked(self.invoke(), "artifact_workspace_path_budget_exceeded")
        self.assertEqual(len(self.jobs), 1)

    def test_too_long_base_rejected_before_any_download(self):
        with patch.dict(globals(), WIN_WORK=PureWindowsPath("C:/" + "x" * 220)):
            self.require_blocked(self.invoke(), "artifact_workspace_path_budget_exceeded")
        self.assertEqual(self.jobs, [])

    def test_exact_partial_budget_240_pass_241_preflight_blocked(self):
        item = self.manifest["components"][0]
        payload = self.members.pop(item["artifact_path"])
        item["artifact_path"] = "data/r.json"
        self.members[item["artifact_path"]] = payload
        for extra, expected in ((93, True), (94, False)):
            self.jobs.clear()
            self.opens.clear()
            with patch.dict(globals(), WIN_WORK=PureWindowsPath(str(WIN_WORK) + "x" * extra)):
                result = self.invoke("budget-" + str(extra))
            self.assertEqual(result["ok"], expected, result)
            if expected:
                self.assertEqual(max(self.opens), 240)
            else:
                self.assertEqual(self.jobs, [])
                self.require_blocked(result, "artifact_workspace_path_budget_exceeded")

    def test_invalid_id_version_and_hash_fields_no_download(self):
        self.payload = package(self.params, self.manifest, self.members)
        original = copy.deepcopy(self.params)
        for key, value in (("artifact_id", "a" * 162), ("artifact_id", "../escape"),
                           ("artifact_version", "v" * 82), ("artifact_version", "a:b"),
                           ("bundle_sha256", "invalid"), ("manifest_sha256", "")):
            self.params = copy.deepcopy(original)
            self.params["research_input_artifact"][key] = value
            self.require_blocked(self.invoke(repack=False))
        self.assertEqual(self.jobs, [])

    def test_manifest_provenance_time_policy_and_required_semantics_failclosed(self):
        original = copy.deepcopy(self.manifest)
        for key, value in (("schema_version", "wrong"), ("artifact_id", "wrong"),
                           ("source_mode", "live"), ("producer_node", "wrong"),
                           ("consumer_nodes", []), ("source_identity", "wrong"),
                           ("source_provenance", ""), ("acquisition", {}),
                           ("semantic_separation", {}), ("time_semantics", {}),
                           ("fill_policy", "forward_fill"), ("missing_data_policy", None)):
            with self.subTest(key=key):
                self.manifest = copy.deepcopy(original)
                self.manifest[key] = value
                self.require_blocked(self.invoke())

    def test_stage_uuid_collision_preserves_foreign_directory(self):
        self.payload = package(self.params, self.manifest, self.members)
        fixed = Mock(hex="d" * 32)
        collision = self.obj.work_dir / ".qf_ra" / ("." + fixed.hex + ".part")
        collision.mkdir(parents=True)
        sentinel = collision / "owned-by-other-attempt"
        sentinel.write_bytes(b"untouched")
        with patch.object(worker.uuid, "uuid4", return_value=fixed):
            self.require_blocked(self.invoke(repack=False))
        self.assertEqual(sentinel.read_bytes(), b"untouched")
        self.assertEqual(self.jobs, [])

    def test_pipeline_local_io_no_retry_no_engine_no_live_fallback(self):
        self.injected_error = os_error(errno.ENOENT, 206)
        result = self.invoke(pipeline=True)
        self.assertFalse(result["engine_started"])
        self.assertFalse(result["economic_outcome"])
        self.assertFalse(result["external_fetch_allowed"])
        self.assertTrue(result["no_stale_or_future_fill"])
        detail = result["research_input_artifact"]["download_failure"]
        self.assertEqual((detail["code"], detail["errno"], detail["winerror"]), ("local_io_path_too_long", errno.ENOENT, 206))
        self.assertFalse(detail["retryable_same_economic_intent_only"])
        self.assertIsNone(result["research_input_artifact"]["transport_failure"])
        self.assertNotIn(CANARY, json.dumps(result))
        self.assertEqual(len(self.jobs), 1)
        self.obj._run_process.assert_not_called()
        self.obj._freqtrade_layout.assert_not_called()


class TransportClassificationTests(unittest.TestCase):
    def test_errno_winerror_finite_mapping_and_redaction(self):
        cases = [(errno.ENAMETOOLONG, None, "path_too_long"), (errno.ENOENT, 206, "path_too_long"),
                 (errno.ENOENT, None, "path_not_found"), (errno.EACCES, 5, "permission_denied"),
                 (errno.EACCES, 32, "sharing_violation"), (errno.ENOSPC, 112, "no_space"),
                 (errno.EEXIST, 183, "path_exists"), (errno.EINVAL, 123, "path_invalid"),
                 (errno.ENOTDIR, 267, "not_directory"), (errno.EISDIR, None, "is_directory"),
                 (errno.EROFS, None, "read_only"), (errno.EIO, None, "device_error"),
                 (999, 999, "failed")]
        for number, native, reason in cases:
            for phase in ("write", "activate", "cleanup", "hash", "spawn"):
                with self.subTest(number=number, native=native, phase=phase):
                    result = transport.classify(os_error(number, native), phase)
                    self.assertEqual(result["code"], "local_io_" + reason)
                    self.assertEqual(result["errno"], number)
                    self.assertEqual(result["winerror"], native)
                    self.assertFalse(result["transient"])
                    self.assertNotIn(CANARY, json.dumps(result))

    def test_no_raw_errno_strings_unbounded_numbers_or_exception_text(self):
        for number in (CANARY, -1, 999999999999999999999, True):
            exc = os_error()
            exc.errno = exc.winerror = number
            result = transport.classify(exc, "write")
            self.assertIsNone(result["errno"])
            self.assertIsNone(result["winerror"])
            self.assertEqual(result["code"], "local_io_failed")
            self.assertNotIn(CANARY, json.dumps(result))

    def test_read_timeout_remains_transient_but_write_timeout_is_local(self):
        self.assertTrue(transport.classify(TimeoutError(CANARY), "read")["transient"])
        self.assertFalse(transport.classify(TimeoutError(CANARY), "write")["transient"])

    def test_parent_activation_and_cleanup_oserror_redacted_and_not_retried(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            dest = Path(tmp) / "result"
            dest.write_bytes(b"old")
            calls = []
            def child(argv, **kwargs):
                job = json.loads(kwargs["input"])
                calls.append(job)
                Path(job["temporary"]).write_bytes(b"new")
                return subprocess.CompletedProcess(argv, 0, '{"ok":true}', "")
            for cleanup in (False, True):
                calls.clear()
                target = patch.object(transport.Path, "unlink", side_effect=os_error(errno.EACCES, 5)) if cleanup else patch.object(
                    transport.os, "replace", side_effect=os_error(errno.EACCES, 32))
                with target, self.assertRaises(transport.ArtifactDownloadError) as caught:
                    transport.download_atomic("https://hub.invalid/test", dest, sha(b"new"), stage="manifest",
                        ca_file="unused", user_agent="test", max_bytes=10, total_seconds=1, _run=child)
                detail = caught.exception.detail
                self.assertEqual(detail["phase"], "cleanup" if cleanup else "activate")
                self.assertEqual(detail["winerror"], 5 if cleanup else 32)
                self.assertFalse(detail["transient"])
                self.assertEqual(len(calls), 1)
                self.assertNotIn(CANARY, json.dumps(detail))


class ScopeTests(unittest.TestCase):
    def test_v108_inputs_and_v7_v8_records_unchanged(self):
        for name, expected in json.loads((HERE / "BASE_PINS.json").read_bytes()).items():
            self.assertEqual(sha((BASE / name).read_bytes()), expected, name)

    def test_only_research_methods_and_capability_can_change(self):
        def methods(path):
            tree = ast.parse(path.read_bytes())
            cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "LocalWorker")
            return {n.name: ast.dump(n) for n in cls.body if isinstance(n, ast.FunctionDef)}
        old = methods(BASE / "worker-v108/local_worker_client.py")
        new = methods(CANDIDATE / "local_worker_client.py")
        allowed = {"_research_artifact_member_name", "_prepare_research_input_artifact", "capabilities"}
        for name in old:
            if name not in allowed:
                self.assertEqual(old[name], new[name], name)
        self.assertEqual(set(new) - set(old), {"_research_artifact_path_budget", "_research_artifact_local_path", "_research_artifact_compact_workspace"})
        manifest = json.loads((BASE / "worker-v108/local-worker-client_windows_v1_v108_manifest.json").read_bytes())
        for item in manifest["files"]:
            if item["path"] not in {"local_worker_client.py", "qf_research_artifact_transport.py"}:
                self.assertEqual(sha((CANDIDATE / item["path"]).read_bytes()), item["sha256"])

    def test_absolute_utf16_budget_boundary_including_non_bmp(self):
        for units in (239, 240, 241):
            value = "C:/" + "x" * (units - 5) + "\U0001f680"
            self.assertEqual(len(value.encode("utf-16-le")) // 2, units)
            with patch.object(worker.os.path, "abspath", return_value=value):
                if units > 240:
                    with self.assertRaisesRegex(RuntimeError, "artifact_workspace_path_budget_exceeded"):
                        worker.LocalWorker._research_artifact_path_budget("relative")
                else:
                    worker.LocalWorker._research_artifact_path_budget("relative")


if __name__ == "__main__":
    unittest.main(verbosity=2)
