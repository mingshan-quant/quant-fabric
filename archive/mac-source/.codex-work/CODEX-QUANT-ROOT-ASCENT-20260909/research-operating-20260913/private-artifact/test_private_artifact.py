"""Actual FastAPI dependency/route and TLS Worker transport, isolated fixtures only."""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import hmac
import http.server
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from typing import Optional
import unittest
from urllib.parse import urlparse
from unittest.mock import patch

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import Response
from fastapi.testclient import TestClient

HERE = Path(__file__).resolve().parent
N = HERE.parent
SCRIPTS = HERE / "candidate/10_scripts"
WORKER = HERE / "candidate/worker"
sys.path[:0] = [str(SCRIPTS), str(WORKER)]
import private_paired_artifact as private
import paired_research_contract as contract
import qf_research_artifact_transport as transport


def raw(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


def extract(path, names, namespace):
    tree = ast.parse(path.read_bytes())
    nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
    assert {n.name for n in nodes} == set(names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), namespace)
    return namespace


def app_at(root, base=False):
    source = HERE / ("preimage" if base else "candidate") / "06_services/cloud-hub-api/main.py"
    names = {"credential_id", "derive_node_bound_token", "worker_credential_registry", "active_worker_nodes",
             "verify_token", "auth_required", "require_node_auth", "research_artifact_download"}
    if not base:
        names.add("private_research_artifact_download")
    tokens = {key: secrets.token_urlsafe(24) for key in ("local-01", "local-02", "admin", "bootstrap")}
    registry = root / "credentials-fixture.json"
    registry.write_bytes(raw({"nodes": {node: {"token_sha256": digest(tokens[node].encode()),
                         "credential_id": "fixture-" + node, "status": "active"}
                         for node in ("local-01", "local-02")}}))
    topology = root / "topology-fixture.json"
    topology.write_bytes(raw({"active_worker_nodes": ["local-01", "local-02"]}))
    namespace = dict(Path=Path, re=re, json=json, hmac=hmac, hashlib=hashlib,
        Optional=Optional, Depends=Depends, Header=Header, HTTPException=HTTPException, Response=Response,
        app=FastAPI(), RESEARCH_ARTIFACT_DIR=root / "11_packages/research_artifacts",
        WORKER_API_TOKEN=tokens["admin"], WORKER_BOOTSTRAP_TOKEN=tokens["bootstrap"],
        WORKER_BOOTSTRAP_TOKEN_ACCEPT=True, WORKER_DERIVED_NODE_TOKEN_ACCEPT=True,
        WORKER_NODE_IDS=("local-01", "local-02"), WORKER_NODE_CREDENTIALS=registry,
        TOPOLOGY_POLICY=topology, _WORKER_CREDENTIAL_CACHE={}, _WORKER_CREDENTIAL_CACHE_STAT=None,
        WORKER_NODE_TOKEN_CONTEXT="quant-fabric/node-bound-worker-token/v1")
    extract(source, names, namespace)
    namespace["RESEARCH_ARTIFACT_DIR"].mkdir(parents=True, exist_ok=True)
    return namespace, tokens


class Fixture:
    filename = "qf_research_artifact_SYNTHETIC_PRIVATE.json"

    def __init__(self, root):
        self.root = root
        self.api, self.tokens = app_at(root)
        self.client = TestClient(self.api["app"])
        self.store = self.api["RESEARCH_ARTIFACT_DIR"]
        self.body = raw({"research": {"semantic_sha256": "a" * 64},
            "spec": {"sha256": "b" * 64}, "execution": {"fee_rate": "0.0005", "base_slippage": "0.0005"},
            "fixture_only": "NO_MARKET_DATA_NO_ECONOMIC_RESULT"})
        self.pins = {"bundle_sha256": digest(self.body), "spec_sha256": "b" * 64,
            "schedule_sha256": "c" * 64, "cost_spec_sha256": "d" * 64,
            "research_id": "SYNTHETIC", "semantic_sha256": "a" * 64,
            "lineage_sha256": "e" * 64, "consumer_node": "local-01"}
        self.manifest = {"schema": "qf_private_paired_artifact_v1",
            "artifact_type": "research_paired_calibration_input", "filename": self.filename,
            "sha256": digest(self.body), "bytes": len(self.body), "pins": self.pins}
        self.publish()
        self.public_name = "qf_research_artifact_LEGACY.json"
        (self.store / self.public_name).write_bytes(b'{"legacy":true}\n')

    def publish(self, manifest_raw=None):
        encoded = manifest_raw if manifest_raw is not None else raw(self.manifest)
        self.revision = digest(encoded)
        self.directory = self.store / "private" / self.revision
        self.directory.mkdir(parents=True, exist_ok=True)
        (self.directory / "manifest.json").write_bytes(encoded)
        (self.directory / self.filename).write_bytes(self.body)
        self.path = "/api/research-artifact/private/" + self.revision + "/" + self.filename

    def get(self, role="local-01", path=None):
        headers = {"Authorization": "Bearer " + self.tokens[role]} if role else {}
        return self.client.get(path or self.path, headers=headers)

    def task(self, origin="https://hub.invalid"):
        engine = self.root / "10_scripts/qf_paired_calibration.py"
        engine.parent.mkdir(parents=True, exist_ok=True)
        engine.write_bytes(b"# INPUT-RESOLUTION FIXTURE. NEVER EXECUTED.\n")
        h = "1" * 64
        return {"task_type": contract.TASK_TYPE, "task_id": "SYNTHETIC-NO-DISPATCH", "target_node": "local-01",
            "require_worker_version": "V1.1.23.115", "required_capabilities": [contract.CAPABILITY],
            "params": {"research_only": True, "live_forbidden": True, "dry_run_forbidden": True,
                "external_fetch_forbidden": True, "candidate_stage": "discovery", "timeout_seconds": 60,
                "fee": 0.0005, "slippage_assumption": 0.0005, "research_semantic_sha256": "a" * 64,
                "require_cashflow_worker_identity": {"version": "1.1.23.115", "source_hash": h,
                    "package_hash": h, "manifest_identity_hash": h},
                "paired_input": {"url": origin + self.path, "bytes": len(self.body),
                                 "sha256": digest(self.body), "pins": copy.deepcopy(self.pins)},
                "paired_execution_contract": {"schema": contract.SCHEMA, "engine_sha256": digest(engine.read_bytes()),
                    "allocation_id": "SYNTHETIC-NOT-A-GRANT", "allocation_sha256": h, "reopen_sha256": h,
                    "max_executions": 1, "concurrency": 1, "max_seconds": 60,
                    "model_calls": 0, "external_paid": 0, "automatic_retry": False}}}


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE, prefix="fixture-")
        self.addCleanup(self.tmp.cleanup)
        self.f = Fixture(Path(self.tmp.name).resolve())
        self.addCleanup(self.f.client.close)

    def test_correct_node_exact_body_and_private_cache(self):
        response = self.f.get()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, self.f.body)
        self.assertEqual(response.headers["X-Content-SHA256"], digest(self.f.body))
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")
        self.assertEqual(response.headers["Vary"], "Authorization")

    def test_missing_bad_bootstrap_admin_and_other_node(self):
        for role, status in [(None, 401), ("admin", 403), ("bootstrap", 403), ("local-02", 404)]:
            with self.subTest(role=role):
                self.assertEqual(self.f.get(role).status_code, status)
        self.assertEqual(self.f.client.get(self.f.path, headers={"Authorization": "Bearer INVALID"}).status_code, 401)
        token = self.f.api["derive_node_bound_token"](self.f.tokens["admin"], "local-01")
        self.assertEqual(self.f.client.get(self.f.path, headers={"Authorization": "Bearer " + token}).status_code, 403)

    def test_auth_missing_configuration_fails_closed(self):
        self.f.api["WORKER_API_TOKEN"] = ""
        self.assertEqual(self.f.get().status_code, 401)

    def test_revoked_credential_after_success(self):
        self.assertEqual(self.f.get().status_code, 200)
        registry = self.f.api["WORKER_NODE_CREDENTIALS"]
        registry.write_bytes(raw({"nodes": {}}))
        self.assertEqual(self.f.get().status_code, 401)

    def test_body_mutation_no_public_fallback(self):
        (self.f.directory / self.f.filename).write_bytes(self.f.body[:-1] + b"X")
        (self.f.store / self.f.filename).write_bytes(self.f.body)
        self.assertEqual(self.f.get().status_code, 404)

    def test_manifest_mutation_even_valid_json_rejected(self):
        (self.f.directory / "manifest.json").write_bytes(raw(dict(self.f.manifest, filename="changed")))
        self.assertEqual(self.f.get().status_code, 404)

    def test_schema_pin_scope_size_and_receiver_fail_closed(self):
        original = copy.deepcopy(self.f.manifest)
        for field, value in [("schema", "wrong"), ("artifact_type", "public"), ("filename", "wrong"),
                             ("bytes", True), ("bytes", private.MAX_INPUT + 1), ("sha256", "0" * 64),
                             ("pins", {}), ("unexpected", "field")]:
            with self.subTest(field=field, value=str(value)[:30]):
                self.f.manifest = dict(copy.deepcopy(original), **{field: value})
                self.f.publish()
                self.assertEqual(self.f.get().status_code, 404)

    def test_duplicate_keys_malformed_and_oversized_manifest(self):
        for encoded in [b'{"schema":1,"schema":2}', b'not-json', b'[' + b'0,' * 10000 + b'0]']:
            self.f.publish(encoded)
            self.assertEqual(self.f.get().status_code, 404)

    def test_unknown_revision_missing_object_and_manifest(self):
        self.assertEqual(self.f.get(path=self.f.path.replace(self.f.revision, "0" * 64)).status_code, 404)
        (self.f.directory / self.f.filename).unlink()
        self.assertEqual(self.f.get().status_code, 404)
        self.f.publish()
        (self.f.directory / "manifest.json").unlink()
        self.assertEqual(self.f.get().status_code, 404)

    def test_manifest_not_downloadable(self):
        self.assertEqual(self.f.get(path=self.f.path.rsplit("/", 1)[0] + "/manifest.json").status_code, 404)

    def test_private_file_symlink_hardlink_fifo_blocked(self):
        target = self.f.directory / self.f.filename
        outside = self.f.root / "outside.json"
        outside.write_bytes(self.f.body)
        for mode in ("symlink", "hardlink", "fifo"):
            with self.subTest(mode=mode):
                target.unlink(missing_ok=True)
                if mode == "symlink": target.symlink_to(outside)
                elif mode == "hardlink": os.link(outside, target)
                else: os.mkfifo(target)
                self.assertEqual(self.f.get().status_code, 404)

    def test_symlink_revision_root_and_manifest_blocked(self):
        directory = self.f.directory
        moved = directory.with_name("saved")
        directory.rename(moved)
        directory.symlink_to(moved, target_is_directory=True)
        self.assertEqual(self.f.get().status_code, 404)
        directory.unlink(); moved.rename(directory)
        manifest = directory / "manifest.json"
        manifest.rename(directory / "old.json")
        manifest.symlink_to(directory / "old.json")
        self.assertEqual(self.f.get().status_code, 404)

    def test_public_legacy_matches_original_route(self):
        base, _ = app_at(self.f.root, base=True)
        with TestClient(base["app"]) as client:
            for filename, body in [(self.f.public_name, b'{"legacy":true}\n'),
                                   ("qf_research_artifact_LEGACY.zip", b"synthetic-zip-bytes")]:
                (self.f.store / filename).write_bytes(body)
                path = "/api/research-artifact/" + filename
                old = client.get(path)
                new = self.f.client.get(path)
                self.assertEqual(old.status_code, 200)
                self.assertEqual((new.status_code, new.content, dict(new.headers)),
                                 (old.status_code, old.content, dict(old.headers)))

    def test_public_cannot_alias_private_subdirectory(self):
        alias = self.f.store / "qf_research_artifact_ALIAS.json"
        alias.symlink_to(self.f.directory / self.f.filename)
        self.assertEqual(self.f.client.get("/api/research-artifact/" + alias.name).status_code, 404)
        self.assertEqual(self.f.get(None, "/api/research-artifact/" + self.f.filename).status_code, 404)

    def test_public_hardlink_alias_cannot_leak_private_bytes(self):
        alias = self.f.store / "qf_research_artifact_HARDLINK.json"
        os.link(self.f.directory / self.f.filename, alias)
        response = self.f.client.get("/api/research-artifact/" + alias.name)
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(self.f.body, response.content)

    def test_public_symlink_swap_between_open_and_read_stays_on_opened_file(self):
        path = self.f.store / self.f.public_name
        original = path.read_bytes()
        real_fdopen = os.fdopen
        def swap(fd, mode):
            path.unlink()
            path.symlink_to(self.f.directory / self.f.filename)
            return real_fdopen(fd, mode)
        with patch.object(private.os, "fdopen", swap):
            response = self.f.client.get("/api/research-artifact/" + self.f.public_name)
        # Unlink changes the open inode's nlink to zero, so the read is rejected.
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(self.f.body, response.content)

    def test_private_directory_replacement_does_not_follow_symlink(self):
        real_open = os.open
        def swap(name, flags, **kwargs):
            if name == self.f.revision:
                saved = self.f.directory.with_name("saved-dir")
                self.f.directory.rename(saved)
                self.f.directory.symlink_to(saved, target_is_directory=True)
            return real_open(name, flags, **kwargs)
        with patch.object(private.os, "open", swap):
            self.assertEqual(self.f.get().status_code, 404)

    def test_path_mutations_no_content(self):
        for suffix in ["../manifest.json", "%2e%2e%2fmanifest.json", "%2fetc%2fpasswd", "x.json",
                       self.f.filename + "/extra", "\\secret", self.f.filename + "%00"]:
            with self.subTest(suffix=suffix):
                response = self.f.get(path=self.f.path.rsplit("/", 1)[0] + "/" + suffix)
                self.assertNotEqual(response.status_code, 200)
                self.assertNotIn(self.f.body, response.content)

    def test_hub_resolver_same_bytes_and_task_pins(self):
        task = self.f.task()
        body, pins = contract.input_bundle(task, self.f.root, quality=False)
        self.assertEqual(body, self.f.get().content)
        self.assertEqual(pins, self.f.pins)
        for key in self.f.pins:
            with self.subTest(pin=key):
                changed = copy.deepcopy(task)
                changed["params"]["paired_input"]["pins"][key] = "0" * 64
                with self.assertRaises(ValueError):
                    contract.input_bundle(changed, self.f.root, quality=False)

    def test_hub_public_input_unchanged_and_no_private_fallback(self):
        task = self.f.task()
        task["params"]["paired_input"]["url"] = "https://hub.invalid/api/research-artifact/" + self.f.filename
        with self.assertRaises((ValueError, FileNotFoundError)):
            contract.input_bundle(task, self.f.root, quality=False)
        (self.f.store / self.f.filename).write_bytes(self.f.body)
        self.assertEqual(contract.input_bundle(task, self.f.root, quality=False)[0], self.f.body)

    def test_replay_restart_identical_no_writes(self):
        before = {str(p): digest(p.read_bytes()) for p in self.f.store.rglob("*") if p.is_file()}
        self.assertEqual(self.f.get().content, self.f.get().content)
        self.f.api["_WORKER_CREDENTIAL_CACHE_STAT"] = None
        self.assertEqual(self.f.get().content, self.f.body)
        after = {str(p): digest(p.read_bytes()) for p in self.f.store.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_preimage_restore_public_behavior_private_unavailable(self):
        api, _ = app_at(self.f.root, base=True)
        with TestClient(api["app"]) as restored:
            self.assertEqual(restored.get("/api/research-artifact/" + self.f.public_name).status_code, 200)
            self.assertEqual(restored.get(self.f.path).status_code, 404)


class TLSFixture:
    def __init__(self, fixture):
        self.fixture = fixture
        self.mode = "normal"
        self.hits = []
        cert = fixture.root / "fixture-ca.pem"
        key = fixture.root / "fixture-key.pem"
        config = fixture.root / "openssl.cnf"
        config.write_text("[req]\ndistinguished_name=dn\nx509_extensions=ext\nprompt=no\n[dn]\nCN=localhost\n[ext]\nsubjectAltName=DNS:localhost,IP:127.0.0.1\nbasicConstraints=critical,CA:TRUE\n")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-keyout", str(key), "-out", str(cert), "-config", str(config)],
                       capture_output=True, check=True, timeout=30)
        self.cert = cert
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                outer.hits.append({"path": self.path, "auth_present": bool(self.headers.get("Authorization"))})
                try:
                    if outer.mode == "slow":
                        time.sleep(1)
                    if outer.mode == "redirect":
                        self.send_response(302)
                        self.send_header("Location", "/api/research-artifact/" + fixture.public_name)
                        self.end_headers()
                        return
                    if outer.mode == "503":
                        self.send_response(503); self.end_headers(); return
                    response = fixture.client.get(self.path, headers={"Authorization": self.headers.get("Authorization", "")})
                    self.send_response(response.status_code)
                    for name, value in response.headers.items(): self.send_header(name, value)
                    self.end_headers()
                    self.wfile.write(response.content)
                except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
                    pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = False
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.origin = "https://127.0.0.1:" + str(self.server.server_port)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(3)


class TransportTests(RouteTests):
    # Do not duplicate all RouteTests in this subclass's suite; runner selects own methods.
    def setUp(self):
        super().setUp()
        self.tls = TLSFixture(self.f)
        self.addCleanup(self.tls.close)
        worker_namespace = {"require": lambda condition, reason: condition or (_ for _ in ()).throw(ValueError(reason))}
        extract(WORKER / "qf_paired_worker.py", {"input_download_auth"}, worker_namespace)
        self.auth = worker_namespace["input_download_auth"]
        tree = ast.parse((HERE / "preimage/publication114/worker-v114/local_worker_client.py").read_bytes())
        method = next(n for c in tree.body if isinstance(c, ast.ClassDef) for n in c.body
                      if isinstance(n, ast.FunctionDef) and n.name == "_research_artifact_url_allowed")
        ns = dict(urlparse=urlparse, Path=Path, re=re)
        exec(compile(ast.Module(body=[method], type_ignores=[]), "actual-worker-url-allow", "exec"), ns)
        self.worker = SimpleNamespace(api_url=self.tls.origin,
            client=SimpleNamespace(base_url=self.tls.origin, token=self.f.tokens["local-01"]))
        self.worker._research_artifact_url_allowed = lambda url: ns["_research_artifact_url_allowed"](self.worker, url)

    def download(self, **overrides):
        url = self.tls.origin + self.f.path
        args = dict(stage="manifest", ca_file=str(self.tls.cert), user_agent="synthetic-worker-test",
                    max_bytes=len(self.f.body), total_seconds=6,
                    **self.auth(self.worker, {"url": url}))
        args.update(overrides)
        return transport.download_atomic(url, self.f.root / "download.json", digest(self.f.body), **args)

    def test_tls_worker_hub_consumer_parity(self):
        receipt = self.download()
        self.assertEqual(receipt["attempts"], 1)
        body = (self.f.root / "download.json").read_bytes()
        self.assertEqual(body, contract.input_bundle(self.f.task(self.tls.origin), self.f.root, quality=False)[0])
        self.assertTrue(self.tls.hits[0]["auth_present"])
        self.assertFalse(any(token in json.dumps(receipt) for token in self.f.tokens.values()))

    def test_tls_401_no_retry_no_public_fallback(self):
        with self.assertRaises(transport.ArtifactDownloadError) as raised:
            self.download(authorization="Bearer INVALID")
        self.assertEqual(raised.exception.detail["attempts"], 1)
        self.assertEqual(raised.exception.detail["code"], "http_401")
        self.assertEqual(len(self.tls.hits), 1)
        self.assertFalse((self.f.root / "download.json").exists())

    def test_tls_redirect_rejected_no_credential_forwarding(self):
        self.tls.mode = "redirect"
        with self.assertRaises(transport.ArtifactDownloadError) as raised: self.download()
        self.assertEqual(raised.exception.detail["code"], "http_302")
        self.assertEqual(len(self.tls.hits), 1)

    def test_tls_403_and_404_do_not_retry(self):
        for role in ("admin", "local-02"):
            with self.subTest(role=role):
                before = len(self.tls.hits)
                with self.assertRaises(transport.ArtifactDownloadError) as raised:
                    self.download(authorization="Bearer " + self.f.tokens[role])
                self.assertEqual(raised.exception.detail["attempts"], 1)
                self.assertEqual(len(self.tls.hits) - before, 1)

    def test_tls_wrong_expected_hash_never_activates(self):
        with self.assertRaises(transport.ArtifactDownloadError) as raised:
            transport.download_atomic(self.tls.origin + self.f.path, self.f.root / "wrong.json", "0" * 64,
                stage="manifest", ca_file=str(self.tls.cert), user_agent="fixture", max_bytes=4096,
                total_seconds=5, **self.auth(self.worker, {"url": self.tls.origin + self.f.path}))
        self.assertEqual(raised.exception.detail["code"], "sha256_mismatch")
        self.assertEqual(len(self.tls.hits), 1)
        self.assertFalse((self.f.root / "wrong.json").exists())

    def test_tls_transient_retries_bounded(self):
        self.tls.mode = "503"
        with self.assertRaises(transport.ArtifactDownloadError) as raised: self.download()
        self.assertEqual(raised.exception.detail["attempts"], 3)
        self.assertEqual(len(self.tls.hits), 3)

    def test_tls_total_deadline_reaps_child(self):
        self.tls.mode = "slow"
        start = time.monotonic()
        with self.assertRaises(transport.ArtifactDownloadError): self.download(total_seconds=0.3)
        self.assertLess(time.monotonic() - start, 1.5)
        self.assertFalse(list(self.f.root.glob("*.partial")))

    def test_tls_public_legacy_no_auth(self):
        url = self.tls.origin + "/api/research-artifact/" + self.f.public_name
        self.assertEqual(self.auth(self.worker, {"url": url}), {})
        body = (self.f.store / self.f.public_name).read_bytes()
        receipt = transport.download_atomic(url, self.f.root / "legacy.json", digest(body), stage="manifest",
            ca_file=str(self.tls.cert), user_agent="fixture", max_bytes=1024, total_seconds=5)
        self.assertEqual(receipt["attempts"], 1)
        self.assertFalse(self.tls.hits[0]["auth_present"])

    def test_auth_scope_malformed_origin_and_public_header_rejected_before_request(self):
        for auth, origin in [(None, None), ("Bearer ok\r\nX:inject", self.tls.origin),
                             ("Bearer ok", "https://elsewhere.invalid"), ("Bearer ok", self.tls.origin + "/wrong"),
                             ("Bearer ok", self.tls.origin.replace("https:", "http:"))]:
            with self.subTest(origin=origin):
                with self.assertRaises(transport.ArtifactDownloadError): self.download(authorization=auth, auth_origin=origin)
        self.assertEqual(self.tls.hits, [])
        with self.assertRaises(ValueError):
            transport.request_headers(self.tls.origin + "/api/research-artifact/" + self.f.public_name,
                                      "fixture", "Bearer ok", self.tls.origin)


if __name__ == "__main__":
    suite = unittest.TestSuite()
    for cls in (RouteTests, TransportTests):
        suite.addTests(cls(name) for name in sorted(cls.__dict__) if name.startswith("test_"))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())
