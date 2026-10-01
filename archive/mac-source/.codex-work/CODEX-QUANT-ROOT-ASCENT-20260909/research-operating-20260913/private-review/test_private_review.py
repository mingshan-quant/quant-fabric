"""Bounded reviewer fixtures: no production API, credentials, allocations or PnL."""
import ast
import copy
import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
N = HERE.parent
HUB = N / "hub-paired"
CANDIDATE = Path(os.environ.get("PRIVATE_REVIEW_SNAPSHOT", N / "private-artifact/candidate"))
PREIMAGE = N / "private-artifact/preimage"
sys.path[:0] = [str(CANDIDATE / "10_scripts"), str(CANDIDATE / "worker"), str(HUB),
               str(HUB / "dependencies"), str(N / "source/10_scripts"), str(N / "paired"),
               str(N / "publication114/worker-v114")]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


private = load("private_paired_artifact", CANDIDATE / "10_scripts/private_paired_artifact.py")
transport = load("qf_research_artifact_transport", CANDIDATE / "worker/qf_research_artifact_transport.py")
worker_module = load("review_worker", CANDIDATE / "worker/qf_paired_worker.py")
gate = load("paired_research_contract", CANDIDATE / "10_scripts/paired_research_contract.py")
controller = load("research_program_controller", HUB / "program-compat/research_program_controller.py")
import test_hub_paired as fixtures
import paired_program_runtime as recovery

TOKEN = "SYNTHETIC_CLIENT_TOKEN_ONLY"
OTHER_TOKEN = "SYNTHETIC_OTHER_NODE_TOKEN_ONLY"
ORIGIN = "https://hub.invalid"


def raw(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(value):
    return hashlib.sha256(value).hexdigest()


def frozen_private(root, data, pins, name="qf_research_artifact_synthetic_private.json"):
    manifest = {"schema": "qf_private_paired_artifact_v1", "artifact_type": "research_paired_calibration_input",
                "filename": name, "sha256": sha(data), "bytes": len(data), "pins": pins}
    encoded = raw(manifest)
    revision = sha(encoded)
    folder = root / "private" / revision
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_bytes(encoded)
    (folder / name).write_bytes(data)
    return revision, name, {"url": ORIGIN + "/api/research-artifact/private/" + revision + "/" + name,
                            "sha256": sha(data), "bytes": len(data), "pins": pins}


class HttpError(Exception):
    def __init__(self, status_code, detail):
        self.status_code, self.detail = status_code, detail
        super().__init__(detail)


def api_namespace(root, original=False):
    path = (PREIMAGE if original else CANDIDATE) / "06_services/cloud-hub-api/main.py"
    wanted = {"credential_id", "derive_node_bound_token", "verify_token", "auth_required",
              "require_node_auth", "research_artifact_download", "private_research_artifact_download"}
    tree = ast.parse(path.read_bytes())
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in wanted]
    for node in nodes:
        node.decorator_list = []
    env = dict(Path=Path, re=re, hashlib=hashlib, hmac=hmac, Optional=Optional,
        HTTPException=HttpError, Response=lambda **kwargs: SimpleNamespace(**kwargs),
        Depends=lambda fn: fn, Header=lambda default: default, RESEARCH_ARTIFACT_DIR=root,
        WORKER_API_TOKEN="SYNTHETIC_MASTER_NOT_REAL", WORKER_BOOTSTRAP_TOKEN="SYNTHETIC_BOOTSTRAP",
        WORKER_BOOTSTRAP_TOKEN_ACCEPT=True, WORKER_DERIVED_NODE_TOKEN_ACCEPT=True,
        WORKER_NODE_TOKEN_CONTEXT="SYNTHETIC_DERIVED_CONTEXT", WORKER_NODE_IDS=["local-01", "other-02"],
        worker_credential_registry=lambda: {
            "local-01": {"token_sha256": sha(TOKEN.encode()), "credential_id": "synthetic-local-01"},
            "other-02": {"token_sha256": sha(OTHER_TOKEN.encode()), "credential_id": "synthetic-other-02"}})
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), str(path), "exec"), env)
    return env


def worker_url_method():
    path = PREIMAGE / "publication114/worker-v114/local_worker_client.py"
    tree = ast.parse(path.read_bytes())
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                and n.name == "_research_artifact_url_allowed")
    env = dict(urlparse=urlparse, Path=Path, re=re)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), str(path), "exec"), env)
    return env[node.name]


class PrivateTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory(prefix="private-review-fixture-", dir=HERE))
        self.root = Path(tmp)
        self.data = b'{"fixture":"SYNTHETIC_PRIVATE_NO_MARKET_DATA"}\n'
        self.pins = {k: "a" * 64 for k in ("bundle_sha256", "spec_sha256", "schedule_sha256",
                                           "cost_spec_sha256", "semantic_sha256", "lineage_sha256")}
        self.pins.update(bundle_sha256=sha(self.data), research_id="SYNTHETIC_RESEARCH", consumer_node="local-01")
        self.revision, self.name, self.inp = frozen_private(self.root, self.data, self.pins)
        self.path = self.root / "private" / self.revision / self.name
        self.api = api_namespace(self.root)
        self.worker = SimpleNamespace(api_url=ORIGIN, token="WRONG_TOP_LEVEL_TOKEN",
            client=SimpleNamespace(base_url=ORIGIN, token=TOKEN))
        self.worker._research_artifact_url_allowed = lambda url: worker_url_method()(self.worker, url)

    def request(self, token):
        auth = self.api["auth_required"](self.api["verify_token"](None if token is None else "Bearer " + token))
        return self.api["private_research_artifact_download"](self.revision, self.name, auth)

    def test_actual_auth_node_bound_only(self):
        response = self.request(TOKEN)
        self.assertEqual(response.content, self.data)
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")
        self.assertEqual(response.headers["Vary"], "Authorization")
        self.assertEqual(response.headers["X-Content-SHA256"], sha(self.data))
        for token, code in ((None, 401), ("INVALID", 401), (OTHER_TOKEN, 404),
                            ("SYNTHETIC_MASTER_NOT_REAL", 403), ("SYNTHETIC_BOOTSTRAP", 403),
                            (self.api["derive_node_bound_token"]("SYNTHETIC_MASTER_NOT_REAL", "local-01"), 403)):
            with self.subTest(token_class=code), self.assertRaises(HttpError) as ctx:
                self.request(token)
            self.assertEqual(ctx.exception.status_code, code)
            self.assertNotIn(TOKEN, str(ctx.exception))

    def test_route_dependency_is_original_auth_required(self):
        tree = ast.parse((CANDIDATE / "06_services/cloud-hub-api/main.py").read_bytes())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "private_research_artifact_download")
        self.assertEqual(ast.unparse(node.args.defaults[-1]), "Depends(auth_required)")
        self.assertEqual(ast.unparse(node.decorator_list[0]), "app.get('/api/research-artifact/private/{revision}/{filename}')")

    def test_no_public_symlink_to_private(self):
        alias = self.root / "qf_research_artifact_symlink_alias.json"
        alias.symlink_to(self.path)
        with self.assertRaises(HttpError):
            self.api["research_artifact_download"](alias.name)

    def test_no_public_hardlink_to_private(self):
        alias = self.root / "qf_research_artifact_hardlink_alias.json"
        os.link(self.path, alias)
        with self.assertRaises(HttpError):
            self.api["research_artifact_download"](alias.name)

    def test_private_symlink_hardlink_and_revision_symlink_fail(self):
        self.path.unlink()
        outside = self.root / "fixture-outside.txt"
        outside.write_bytes(self.data)
        self.path.symlink_to(outside)
        with self.assertRaises(private.PrivateArtifactError):
            private.read_private(self.root, self.revision, self.name, "local-01")
        self.path.unlink()
        os.link(outside, self.path)
        with self.assertRaises(private.PrivateArtifactError):
            private.read_private(self.root, self.revision, self.name, "local-01")
        self.path.unlink()
        self.path.write_bytes(self.data)
        folder = self.path.parent
        moved = self.root / "moved-revision"
        folder.rename(moved)
        folder.symlink_to(moved, target_is_directory=True)
        with self.assertRaises(private.PrivateArtifactError):
            private.read_private(self.root, self.revision, self.name, "local-01")

    def test_private_bytes_revision_receiver_and_task_pins(self):
        self.assertEqual(private.read_private(self.root, self.revision, self.name, "local-01", self.inp), self.data)
        for key, value in (("sha256", "0" * 64), ("bytes", len(self.data) + 1),
                           ("pins", dict(self.pins, semantic_sha256="b" * 64))):
            with self.subTest(key=key), self.assertRaises(private.PrivateArtifactError):
                private.read_private(self.root, self.revision, self.name, "local-01", dict(self.inp, **{key: value}))
        for revision, name, node in (("0" * 64, self.name, "local-01"),
                                    (self.revision, "../" + self.name, "local-01"),
                                    (self.revision, self.name, "other-02")):
            with self.assertRaises(private.PrivateArtifactError):
                private.read_private(self.root, revision, name, node)
        self.path.write_bytes(self.data + b" ")
        with self.assertRaises(private.PrivateArtifactError):
            private.read_private(self.root, self.revision, self.name, "local-01")

    def test_private_manifest_mutation_duplicate_keys_and_wrong_schema(self):
        manifest_path = self.path.parent / "manifest.json"
        manifest_raw = manifest_path.read_bytes()
        manifest_path.write_bytes(manifest_raw + b" ")
        with self.assertRaises(private.PrivateArtifactError):
            private.read_private(self.root, self.revision, self.name, "local-01")
        for content in (manifest_raw[:-1] + b',"schema":"qf_private_paired_artifact_v1"}',
                        raw(dict(json.loads(manifest_raw), schema="wrong"))):
            revision = sha(content)
            folder = self.root / "private" / revision
            folder.mkdir()
            (folder / "manifest.json").write_bytes(content)
            (folder / self.name).write_bytes(self.data)
            with self.assertRaises(private.PrivateArtifactError):
                private.read_private(self.root, revision, self.name, "local-01")

    def test_regular_old_public_json_and_zip_unchanged(self):
        old = api_namespace(self.root, original=True)
        for ext in ("json", "zip"):
            name = "qf_research_artifact_public_direct." + ext
            (self.root / name).write_bytes(b"SYNTHETIC_PUBLIC_BYTES")
            a = old["research_artifact_download"](name)
            b = self.api["research_artifact_download"](name)
            self.assertEqual(vars(a), vars(b))

    def test_exact_api_client_token_and_no_public_credentials(self):
        auth = worker_module.input_download_auth(self.worker, self.inp)
        self.assertEqual(auth, {"authorization": "Bearer " + TOKEN, "auth_origin": ORIGIN})
        self.worker.client.token = None
        with self.assertRaises(worker_module.ExecutionError):
            worker_module.input_download_auth(self.worker, self.inp)
        public = dict(self.inp, url=ORIGIN + "/api/research-artifact/" + self.name)
        self.assertEqual(worker_module.input_download_auth(self.worker, public), {})
        wrong_origin = dict(self.inp, url=self.inp["url"].replace("hub.invalid", "other.invalid"))
        with self.assertRaises(worker_module.ExecutionError):
            worker_module.input_download_auth(self.worker, wrong_origin)

    def test_transport_credential_origin_scope_and_crlf_fail_closed(self):
        good = transport.request_headers(self.inp["url"], "fixture", "Bearer " + TOKEN, ORIGIN)
        self.assertEqual(good["Authorization"], "Bearer " + TOKEN)
        for url, token, origin in (
            (self.inp["url"], None, ORIGIN), (self.inp["url"], "Bearer " + TOKEN, "https://other.invalid"),
            (self.inp["url"], "Bearer " + TOKEN, ORIGIN + ":444"),
            (self.inp["url"] + "?token=x", "Bearer " + TOKEN, ORIGIN),
            (self.inp["url"] + "#x", "Bearer " + TOKEN, ORIGIN),
            (self.inp["url"].replace("https:", "http:"), "Bearer " + TOKEN, ORIGIN),
            (self.inp["url"], "Bearer " + TOKEN + "\r\nX:X", ORIGIN),
            (self.inp["url"], "Bearer " + TOKEN, ORIGIN + "/path"),
            (ORIGIN + "/api/research-artifact/" + self.name, "Bearer " + TOKEN, ORIGIN)):
            with self.assertRaises(ValueError):
                transport.request_headers(url, "fixture", token, origin)

    def test_transport_secret_stdin_only_and_failures_do_not_echo(self):
        events = []
        calls = []
        def run(command, **kwargs):
            self.assertNotIn(TOKEN, repr(command))
            job = json.loads(kwargs["input"])
            self.assertEqual(job["authorization"], "Bearer " + TOKEN)
            self.assertNotIn("env", kwargs)
            calls.append(command)
            Path(job["temporary"]).write_bytes(self.data)
            return SimpleNamespace(returncode=0, stdout=json.dumps({"ok": True, "bytes": len(self.data)}), stderr=TOKEN)
        result = transport.download_atomic(self.inp["url"], self.root / "download.json", sha(self.data),
            stage="manifest", ca_file="FIXTURE_CA_PATH", user_agent="fixture", max_bytes=len(self.data),
            total_seconds=3, observe=events.append, _run=run, authorization="Bearer " + TOKEN, auth_origin=ORIGIN)
        self.assertEqual(len(calls), 1)
        self.assertNotIn(TOKEN, json.dumps([result, events]))
        for path in self.root.rglob("*"):
            if path.is_file():
                self.assertNotIn(TOKEN.encode(), path.read_bytes())
        for exc in (RuntimeError(TOKEN), URLError(TOKEN), HTTPError(self.inp["url"], 403, TOKEN, {}, None)):
            self.assertNotIn(TOKEN, json.dumps(transport.classify(exc, "open")))
        def timeout(*args, **kwargs):
            raise subprocess.TimeoutExpired(args[0], 1, output=TOKEN, stderr=TOKEN)
        with self.assertRaises(transport.ArtifactDownloadError) as ctx:
            transport.download_atomic(self.inp["url"], self.root / "timeout.json", sha(self.data),
                stage="manifest", ca_file=None, user_agent="fixture", max_bytes=len(self.data),
                total_seconds=1, _run=timeout, authorization="Bearer " + TOKEN, auth_origin=ORIGIN)
        self.assertNotIn(TOKEN, json.dumps(ctx.exception.detail))

    def test_transport_redirects_never_follow_or_retry(self):
        self.assertIsNone(transport.NoRedirect().redirect_request(None, None, 302, None, None, "https://other.invalid/"))
        for code in (301, 302, 303, 307, 308, 401, 403, 404):
            with patch.object(transport.ssl, "create_default_context", return_value=object()), \
                 patch.object(transport, "build_opener") as opener:
                opener.return_value.open.side_effect = HTTPError(self.inp["url"], code, TOKEN, {}, None)
                result = transport.fetch_once({"url": self.inp["url"], "ca_file": None,
                    "user_agent": "fixture", "authorization": "Bearer " + TOKEN,
                    "auth_origin": ORIGIN, "attempt_seconds": 1})
                self.assertFalse(result["transient"])
                self.assertEqual(result["code"], "http_" + str(code))
                self.assertNotIn(TOKEN, json.dumps(result))
                self.assertEqual(opener.return_value.open.call_count, 1)
                self.assertTrue(any(isinstance(v, transport.NoRedirect) for v in opener.call_args.args))


class HubParityTests(unittest.TestCase):
    def fixture(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory(prefix="synthetic-hub-parity-", dir=HERE))
        f = fixtures.Fixture(Path(tmp))
        self.addCleanup(f.db.close)
        artifact_root = f.root / "11_packages/research_artifacts"
        _, _, inp = frozen_private(artifact_root, f.bundle, f.task["params"]["paired_input"]["pins"])
        f.task["params"]["paired_input"] = inp
        intent = gate.digest(gate.intent(f.task, f.program["program_id"]))
        f.allocation["execution_intent_sha256"] = f.reopen["execution_intent_sha256"] = intent
        f.refresh_authority()
        f.refresh_program()
        return f

    def test_private_hub_and_http_identical_frozen_bytes_and_pins(self):
        f = self.fixture()
        task = f.build()
        raw_input, expected = gate.input_bundle(task, f.root)
        self.assertEqual(raw_input, f.bundle)
        self.assertEqual(expected, task["params"]["paired_input"]["pins"])
        revision, name = private.PRIVATE_PATH.fullmatch(task["params"]["paired_input"]["url"].removeprefix(ORIGIN)).groups()
        env = api_namespace(f.root / "11_packages/research_artifacts")
        auth = env["auth_required"](env["verify_token"]("Bearer " + TOKEN))
        response = env["private_research_artifact_download"](revision, name, auth)
        self.assertEqual(response.content, raw_input)

    def test_private_contract_bad_pins_identity_and_revision_fail(self):
        f = self.fixture()
        task = f.build()
        for key in ("spec_sha256", "semantic_sha256", "lineage_sha256", "cost_spec_sha256"):
            modified = copy.deepcopy(task)
            modified["params"]["paired_input"]["pins"][key] = "0" * 64
            with self.subTest(key=key), self.assertRaises(ValueError):
                gate.input_bundle(modified, f.root)
        modified = copy.deepcopy(task)
        url = modified["params"]["paired_input"]["url"]
        matched = private.PRIVATE_PATH.fullmatch(url.removeprefix(ORIGIN))
        modified["params"]["paired_input"]["url"] = url.replace(matched[1], "0" * 64)
        with self.assertRaises(ValueError):
            gate.input_bundle(modified, f.root)

    def test_private_result_consumption_replay_one_dev_outcome(self):
        f = self.fixture()
        task, claim = f.history()
        ev = f.evidence(task, claim)
        f.receive(ev, task, claim)
        first = controller.program_runtime(f.program, f.root)
        self.assertEqual(first[0]["status"], "BUDGET_COMPLETE")
        self.assertEqual(first[0]["charged_attempts"], 1)
        self.assertFalse(first[1]["paired"]["development_interpretation"]["formal_acceptance"])
        f.receive(ev, task, claim)
        self.assertEqual(controller.program_runtime(f.program, f.root), first)

    def test_public_alias_to_private_rejected_by_hub_too(self):
        f = self.fixture()
        task = f.build()
        inp = task["params"]["paired_input"]
        revision, name = private.PRIVATE_PATH.fullmatch(inp["url"].removeprefix(ORIGIN)).groups()
        root = f.root / "11_packages/research_artifacts"
        alias = root / "qf_research_artifact_private_alias.json"
        alias.symlink_to(root / "private" / revision / name)
        inp["url"] = ORIGIN + "/api/research-artifact/" + alias.name
        with self.assertRaises(ValueError):
            gate.input_bundle(task, f.root)

    def test_public_hardlink_to_private_rejected_by_hub_too(self):
        f = self.fixture()
        task = f.build()
        inp = task["params"]["paired_input"]
        revision, name = private.PRIVATE_PATH.fullmatch(inp["url"].removeprefix(ORIGIN)).groups()
        root = f.root / "11_packages/research_artifacts"
        alias = root / "qf_research_artifact_private_hardlink.json"
        os.link(root / "private" / revision / name, alias)
        inp["url"] = ORIGIN + "/api/research-artifact/" + alias.name
        with self.assertRaises(ValueError):
            gate.input_bundle(task, f.root)


class PrivateRecoveryIntegration(unittest.TestCase):
    def test_private_cli_crash_custody_new_generation_consume_replay(self):
        # Reuse the prior controlled synthetic crash fixture, swapping only the
        # input route and candidate wrapper. No actual73 data is loaded here.
        integration = load("private_controlled_recovery", HUB / "test_paired_recovery_integration.py")
        original_temp = tempfile.TemporaryDirectory
        original_spec = importlib.util.spec_from_file_location

        class PrivateFixture(fixtures.Fixture):
            def __init__(self, root):
                super().__init__(root)
                _, _, inp = frozen_private(self.root / "11_packages/research_artifacts",
                    self.bundle, self.task["params"]["paired_input"]["pins"])
                self.task["params"]["paired_input"] = inp
                intent = gate.digest(gate.intent(self.task, self.program["program_id"]))
                self.allocation["execution_intent_sha256"] = self.reopen["execution_intent_sha256"] = intent
                self.refresh_authority()
                self.refresh_program()

        def namespace(**kwargs):
            if "ca_file" in kwargs:
                kwargs.update(token=TOKEN, base_url=ORIGIN)
            return SimpleNamespace(**kwargs)

        def loader(name, path, *args, **kwargs):
            if Path(path) == N / "worker/qf_paired_worker.py":
                path = CANDIDATE / "worker/qf_paired_worker.py"
            return original_spec(name, path, *args, **kwargs)

        integration.Fixture = PrivateFixture
        integration.SimpleNamespace = namespace
        with patch.object(tempfile, "TemporaryDirectory", lambda **kw: original_temp(dir=HERE, **kw)), \
             patch.object(importlib.util, "spec_from_file_location", loader):
            test = integration.ControlledRecoveryIntegration(
                "test_actual_cli_then_crash_new_generation_recovery_and_consumer")
            result = unittest.TestResult()
            test.run(result)
        self.assertEqual(result.testsRun, 1)
        self.assertEqual(result.errors + result.failures, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
