"""Actual protected factory, fixed capacity document and signed ASGI receipt."""
import asyncio
from datetime import datetime, timezone
import os
from pathlib import Path
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from fastapi import FastAPI
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from executor.api_v1 import application
from producer.contract_v1 import ContractError, canonical, sha256, sign
from test_research_api_v1 import request


class CapacityFactory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.path = self.root / "09_configs/research_intake_v1/result_capacity_v1.json"
        self.path.parent.mkdir(parents=True)
        self.policy = dict(schema_version=1, results=8192, transports=16384,
            logical_bytes=16000000, full_retained_bytes=64000000,
            physical_bytes=128000000, write_reserve_bytes=4000000, backup_paths=[])
        self.raw = canonical(self.policy)
        self.path.write_bytes(self.raw)
        current = ModuleType("qf_current_eligible_api_entry_r8_r2")
        def protected_factory():
            app = FastAPI()
            @app.get("/original-protected-wrapper-sentinel")
            def sentinel():
                return {"original_wrapper": True}
            return app
        current.create_app = protected_factory
        main = ModuleType("main")
        main.PROJECT_ROOT = self.root
        modules = patch.dict(sys.modules, {
            "qf_current_eligible_api_entry_r8_r2": current, "main": main})
        modules.start(); self.addCleanup(modules.stop)
        environment = patch.dict(os.environ, {"QF_RESEARCH_INTAKE_V1": "1"})
        environment.start(); self.addCleanup(environment.stop)
        os.environ.pop("QF_RESEARCH_RESULT_CAPACITY_SHA256", None)
        for name in ("QF_RESEARCH_TURNOVER_V1", "QF_RESEARCH_READ_V1", "QF_RESEARCH_ENGINEERING_V1"):
            os.environ.pop(name, None)

    def test_absent_opt_in_preserves_legacy_factory_and_protected_routes(self):
        app = application()
        self.assertIs(app.state.research_result_capacity, False)
        self.assertIsNone(app.state.research_result_capacity_sha256)
        self.assertIn("/original-protected-wrapper-sentinel", app.openapi()["paths"])

    def test_fixed_capacity_reaches_actual_store_signed_route_and_idempotent_receipt(self):
        os.environ["QF_RESEARCH_RESULT_CAPACITY_SHA256"] = sha256(self.raw)
        app = application()
        self.assertEqual(app.state.research_result_capacity, self.policy)
        self.assertEqual(app.state.research_result_capacity_sha256, sha256(self.raw))
        self.assertIn("/original-protected-wrapper-sentinel", app.openapi()["paths"])
        key = Ed25519PrivateKey.generate()
        pub = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        import sqlite3
        with sqlite3.connect(self.root / "14_ledgers/research_intake_v1/intake.sqlite3") as c:
            c.execute("INSERT INTO producers VALUES(?,?,?)", ("research-01", pub, "SYNTHETIC"))
        at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        result = dict(candidate_sha256="a" * 64, input_sha256="b" * 64,
            evaluation_sha256="c" * 64, result_file_sha256="d" * 64,
            original_decision="TEST", completed_at=at, original_ref="synthetic:insufficient")
        envelope = dict(schema_version=1, kind="RESEARCH_RESULT", producer_id="research-01",
            result=result, result_sha256=sha256(canonical(result)), sent_at=at, nonce="synthetic-nonce")
        raw = canonical(sign(envelope, key))
        code, first = asyncio.run(request(app, "/api/research/result", raw,
            content_type="application/json"))
        self.assertEqual(code, 200)
        code, again = asyncio.run(request(app, "/api/research/result", raw,
            content_type="application/json"))
        self.assertEqual(code, 200)
        self.assertEqual(first["receipt_id"], again["receipt_id"])
        self.assertFalse(first["duplicate"]); self.assertTrue(again["duplicate"])
        self.assertEqual(first["execution_qualification"], "NOT_GRANTED")
        with sqlite3.connect(self.root / "14_ledgers/research_intake_v1/intake.sqlite3") as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM research_results_v1").fetchone()[0], 1)

    def test_wrong_pin_symlink_or_invalid_document_refuses_before_store_creation(self):
        os.environ["QF_RESEARCH_RESULT_CAPACITY_SHA256"] = "0" * 64
        with self.assertRaisesRegex(ContractError, "capacity_release_pin"):
            application()
        self.assertFalse((self.root / "14_ledgers").exists())
        self.path.unlink(); original = self.path.with_name("original.json")
        original.write_bytes(self.raw); self.path.symlink_to(original)
        os.environ["QF_RESEARCH_RESULT_CAPACITY_SHA256"] = sha256(self.raw)
        with self.assertRaisesRegex(ContractError, "read_artifact_symlink"):
            application()
        self.path.unlink(); self.path.write_bytes(b"{}")
        os.environ["QF_RESEARCH_RESULT_CAPACITY_SHA256"] = sha256(b"{}")
        with self.assertRaisesRegex(ContractError, "capacity_policy"):
            application()
        self.assertFalse((self.root / "14_ledgers").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
