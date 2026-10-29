"""Original status serializer -> adopted refresh/S.atomic -> board hash binding.

Only HTTP transport is replaced locally. The actual refresh function loads a
synthetic test key, signs its GET and calls the actual adopted atomic writer.
No production key, request, service or ledger is read or modified.
"""
import ast
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REPO = Path(os.environ.get("QF_BOARD_REPO", ROOT))
BASE = Path(os.environ.get("QF_BOARD_BASE", ROOT))
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests"))


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


api = module("r40_status_serializer", BASE / "executor/read_projection_v1.py")
view = module("r40_status_board", (BASE / ("core" if (BASE / "core").is_dir() else "producer/windows_runtime")) / 'dashboard/view_contract.py')
RUNTIME = (REPO / ("core" if (REPO / "core").is_dir() else "producer/windows_runtime")) / 'producer'
supply = module("r40_status_actual_supply", RUNTIME / "supply_core.py")
contract = module("r40_status_actual_contract", RUNTIME / "contract_v1.py")
with patch.dict(sys.modules, {"supply_core": supply, "contract_v1": contract}):
    writer = module("r40_status_actual_refresh", RUNTIME / "refresh_hub_status.py")

from test_read_projection_v1 import COMMIT, FastAPI, Ed25519PrivateKey, http
try:
    from cryptography.hazmat.primitives import serialization
except ImportError:
    serialization = None

if os.environ.get("QF_REQUIRE_ASGI") == "1" and (FastAPI is None or Ed25519PrivateKey is None):
    raise RuntimeError("required_ASGI_runtime_unavailable: CI must not silently skip the HTTP test")


@unittest.skipIf(Ed25519PrivateKey is None, "UNVERIFIED: existing cryptography unavailable")
class StatusWriterRoundtrip(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.now = datetime.now(timezone.utc)
        self.source_at = self.now.isoformat().replace("+00:00", "Z")
        self.key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
        pem = self.key.private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        (self.root / "handoff/keys").mkdir(parents=True)
        (self.root / "handoff/keys/producer_ed25519.pem").write_bytes(pem)
        supply.atomic(self.root / "handoff/HANDOFF.json", {"producer_id": "local-01-qfthin"})
        self.doc = {"schema_version": 1, "projection_kind": "hub_receipts_v1",
            "producer_id": "local-01-qfthin", "generated_at": self.source_at,
            "simulation": {"native_observations": []}, "note": "合成回放，非现场回证",
            "intake": {"state": "RECORDED", "source_at": None}}

    def actual_refresh(self, raw, app=None):
        owner = self
        response_bytes = {"raw": raw}
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, limit): return response_bytes["raw"][:limit]
        class Opener:
            def open(self, request, timeout):
                envelope = json.loads(request.get_header("X-qf-read-envelope"))
                signature = bytes.fromhex(envelope.pop("signature"))
                owner.key.public_key().verify(signature, contract.canonical_bytes(envelope))
                owner.assertEqual(envelope["producer_id"], "local-01-qfthin")
                owner.assertEqual((request.method, envelope["path"], timeout),
                    ("GET", "/api/research/status", 20))
                if app is not None:
                    code, body, headers = asyncio.run(http(app,
                        envelope=request.get_header("X-qf-read-envelope").encode("utf-8")))
                    owner.assertEqual(code, 200)
                    owner.assertEqual(headers[b"cache-control"], b"no-store")
                    response_bytes["raw"] = body
                return Response()
        with patch.object(writer, "opener", return_value=Opener()):
            result = writer.refresh(self.root)
        local = (self.root / "inbox/hub_status.json").read_bytes()
        feedback = supply.load(self.root / "state/hub_feedback.json")
        observed_at = datetime.now(timezone.utc)
        self.last_http_raw = response_bytes["raw"]
        self.assertEqual(result, json.loads(self.last_http_raw))
        self.assertEqual(feedback["source_sha256"], hashlib.sha256(self.last_http_raw).hexdigest())
        return local, feedback, observed_at

    def test_status_bytes_match_actual_atomic_for_unicode_and_nested_values(self):
        values = (self.doc, {"z": [None, True, -7, "é\\n中文"], "a": {"x": []}}, {})
        for value in values:
            with self.subTest(value=value):
                path = self.root / "atomic.json"
                supply.atomic(path, value)
                self.assertEqual(api._status_response_bytes(value), path.read_bytes())
        with self.assertRaises(ValueError): api._status_response_bytes({"invalid": float("nan")})

    def test_actual_refresh_signed_get_atomic_and_current_board_binding(self):
        raw = api._status_response_bytes(self.doc)
        local, feedback, now = self.actual_refresh(raw)
        self.assertEqual(raw, local)
        self.assertEqual(feedback["source_generated_at"], self.source_at)
        current = view.current_registration(feedback, hashlib.sha256(local).hexdigest(), now)
        self.assertTrue(current["registered"])
        self.assertEqual(current["source_at"], self.source_at)

    def test_old_serializer_real_writer_mismatch_remains_unknown(self):
        # The current refresh preserves exact wire bytes on every platform.
        # Reproduce the former reserialization separately with the real atomic
        # writer, rather than relying on Windows newline translation.
        old = json.dumps(self.doc, ensure_ascii=True, allow_nan=False,
            separators=(",", ":")).encode("utf-8")
        local, feedback, now = self.actual_refresh(old)
        self.assertEqual(old, local)
        supply.atomic(self.root / "inbox/hub_status.json", json.loads(old))
        local = (self.root / "inbox/hub_status.json").read_bytes()
        self.assertNotEqual(old, local)
        self.assertEqual(json.loads(old), json.loads(local))
        current = view.current_registration(feedback, hashlib.sha256(local).hexdigest(), now)
        self.assertIsNone(current["registered"])

    def test_tampered_local_bytes_cannot_clear_an_existing_fault(self):
        raw = api._status_response_bytes(self.doc)
        local, feedback, now = self.actual_refresh(raw)
        before = (self.now - timedelta(seconds=1)).isoformat().replace("+00:00", "Z")
        fault = view.current_registration({"state": "UNKNOWN", "http_status": 401,
            "collected_at": before}, None, now)
        self.assertEqual(fault["color"], "red")
        tampered = local + b" "
        self.assertEqual(view.current_registration(feedback,
            hashlib.sha256(tampered).hexdigest(), now, fault)["color"], "red")
        self.assertTrue(view.current_registration(feedback,
            hashlib.sha256(local).hexdigest(), now, fault)["registered"])

    def test_recollecting_older_server_source_does_not_clear_newer_fault(self):
        raw = api._status_response_bytes(self.doc)
        local, feedback, now = self.actual_refresh(raw)
        fault_at = (self.now + timedelta(seconds=1)).isoformat().replace("+00:00", "Z")
        later = now + timedelta(seconds=2)
        fault = view.current_registration({"state": "UNKNOWN", "http_status": 401,
            "collected_at": fault_at}, None, later)
        feedback["collected_at"] = later.isoformat().replace("+00:00", "Z")
        self.assertEqual(view.current_registration(feedback,
            hashlib.sha256(local).hexdigest(), later, fault)["color"], "red")

    def test_actual_route_uses_the_tested_bytes_and_checks_exact_response_limit(self):
        tree = ast.parse((BASE / "executor/read_projection_v1.py").read_text())
        route = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == "status_view")
        self.assertIn("body = _status_response_bytes(result)", ast.unparse(route))
        self.assertIn("if len(body) > MAX_BYTES:", ast.unparse(route))
        returns = [n for n in ast.walk(route) if isinstance(n, ast.Return)]
        self.assertEqual(ast.unparse(returns[-1].value.args[0]), "body")


    @unittest.skipIf(FastAPI is None,
        "UNVERIFIED: real ASGI roundtrip requires existing FastAPI")
    def test_real_asgi_actual_signed_refresh_atomic_and_board_binding(self):
        db = self.root / "intake.sqlite3"
        public = self.key.public_key().public_bytes(serialization.Encoding.Raw,
            serialization.PublicFormat.Raw).hex()
        with sqlite3.connect(db) as conn:
            conn.executescript("""CREATE TABLE producers(producer TEXT PRIMARY KEY,pubkey TEXT,evidence TEXT);
                CREATE TABLE packages(digest TEXT PRIMARY KEY,producer TEXT,receipt TEXT,status TEXT,
                    reason TEXT,checks TEXT,manifest BLOB,archive BLOB);
                CREATE TABLE events(id INTEGER PRIMARY KEY,receipt TEXT,status TEXT,at TEXT,evidence TEXT);""")
            conn.execute("INSERT INTO producers VALUES(?,?,?)", ("local-01-qfthin", public, "SYNTHETIC"))
        artifact = self.root / "PIPELINE.md"
        artifact.write_bytes(b"SYNTHETIC pipeline")
        app = FastAPI()
        api.attach_read_routes(app, db, producer_id="local-01-qfthin",
            artifact_files={"PIPELINE.md": artifact}, source_commit=COMMIT)
        local, feedback, now = self.actual_refresh(None, app=app)
        self.assertEqual(self.last_http_raw, local)
        current = view.current_registration(feedback, hashlib.sha256(local).hexdigest(), now)
        self.assertTrue(current["registered"])


if __name__ == "__main__": unittest.main()
