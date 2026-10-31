"""Fixed legacy identity admission: real SQLite, signatures and ASGI routes."""
import asyncio
from pathlib import Path
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
from fastapi import FastAPI
import test_r41_capacity as fixture
from test_research_api_v1 import request
from executor.api_v1 import router
from executor import rejected_retention_v1 as R
from producer.contract_v1 import canonical, sha256, sign, verify


class IdentityFreeze(unittest.TestCase):
    make = fixture.Capacity.make
    result = fixture.Capacity.result
    tearDown = fixture.Capacity.tearDown

    def setUp(self):
        fixture.Capacity.setUp(self)
        self.original_result = canonical(self.result())
        self.first_result_receipt = self.store.research_result(self.original_result)
        self.app = FastAPI(); self.app.include_router(router(self.store))
        with self.store.connect() as c:
            self.old_key = c.execute("SELECT pubkey,evidence FROM producers WHERE producer=?",
                                     (R.PRODUCER,)).fetchone()
            c.executescript((ROOT / "deploy/r55_local01_new_writes_freeze.sql").read_text())

    def call(self, path, raw, content_type="application/json"):
        return asyncio.run(request(self.app, path, raw, content_type=content_type))

    def test_old_key_verification_receipts_and_existing_package_updates_survive(self):
        verify(self.manifest, self.store.key(R.PRODUCER))
        code, receipt = self.call("/api/research/result", self.original_result)
        self.assertEqual(code, 200); self.assertTrue(receipt["duplicate"])
        self.assertEqual(receipt["receipt_id"], self.first_result_receipt["receipt_id"])
        code, package = self.call("/api/research/package", self.raw, "application/zip")
        self.assertEqual(code, 200); self.assertTrue(package["duplicate"])
        self.assertEqual(package["receipt_id"], "package-" + self.digest)
        execution = {k: True for k in ("open", "close", "cancel", "reconcile", "circuit_breaker")}
        execution.update(isolation="PASS", market_source="SYNTHETIC_FROZEN_KEY_REGRESSION")
        self.assertEqual(self.store.mark_dryrun(self.digest, execution)["status"], "DRYRUN")
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT pubkey,evidence FROM producers WHERE producer=?",
                                      (R.PRODUCER,)).fetchone(), self.old_key)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM research_results_v1").fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM research_result_transports_v1").fetchone()[0], 1)

    def test_old_new_result_new_nonce_package_summary_refuse_but_new_identity_receives(self):
        new_result = self.result("new-body")
        new_result["result"]["candidate_sha256"] = "a" * 64
        new_result["result_sha256"] = sha256(canonical(new_result["result"]))
        new_result = canonical(sign(new_result, self.key))
        new_nonce = canonical(self.result("new-transport"))
        summary = dict(research_count=1, keep_count=0, reject_count=0, effective_bytes=0,
                       first_blocker="SYNTHETIC", next_step="SYNTHETIC")
        at = self.now.isoformat().replace("+00:00", "Z")
        summary = canonical(sign(dict(schema_version=1, producer_id=R.PRODUCER,
            date=self.now.date().isoformat(), summary=summary, body_sha256=sha256(canonical(summary)),
            generated_at=at, nonce="new-summary"), self.key))
        for path, raw, kind in (("/api/research/result", new_result, "application/json"),
                                ("/api/research/result", new_nonce, "application/json"),
                                ("/api/research/package", self.make("new-package"), "application/zip"),
                                ("/api/research/daily_summary", summary, "application/json")):
            with self.subTest(path=path, bytes=len(raw)):
                code, body = self.call(path, raw, kind)
                self.assertEqual(code, 422, body)
                self.assertEqual(body, {"detail": "producer_new_writes_frozen"})
        sample = sign(dict(self.manifest, producer_id="research-01"), self.key)
        self.store.register("research-01", self.old_key[0], sample,
                            trusted_receipt_sha256="b" * 64, receiver="Main")
        envelope = sign(dict(self.result("new-research"), producer_id="research-01"), self.key)
        code, receipt = self.call("/api/research/result", canonical(envelope))
        self.assertEqual(code, 200, receipt)
        self.assertFalse(receipt["duplicate"])
        self.assertEqual(receipt["execution_qualification"], "NOT_GRANTED")
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM research_results_v1").fetchone()[0], 2)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM research_result_transports_v1").fetchone()[0], 2)

    def test_sql_barrier_covers_all_new_legacy_producer_rows(self):
        tables = ("packages", "summaries", "summary_v2_documents", "summary_v2_transports",
                  "summary_v2_heads", "research_results_v1", "research_result_transports_v1",
                  "pairing_slot", "producers")
        for table in tables:
            with self.subTest(table=table), self.store.connect() as c:
                columns = c.execute("PRAGMA table_info(" + table + ")").fetchall()
                values = [("local-01" if table == "producers" else R.PRODUCER)
                    if row[1] == "producer" else 1 if row[2].upper() == "INTEGER"
                    else b"{}" if row[2].upper() == "BLOB" else "SYNTHETIC"
                    for row in columns]
                count = c.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                with self.assertRaises(sqlite3.IntegrityError) as error:
                    c.execute("INSERT INTO " + table + " VALUES(" + ",".join("?" for _ in values) + ")", values)
                self.assertEqual(str(error.exception), "producer_new_writes_frozen")
                self.assertEqual(error.exception.sqlite_errorcode, sqlite3.SQLITE_CONSTRAINT_TRIGGER)
                self.assertEqual(c.execute("SELECT COUNT(*) FROM " + table).fetchone()[0], count)


if __name__ == "__main__":
    unittest.main(verbosity=2)
