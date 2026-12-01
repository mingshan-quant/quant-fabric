"""Actual Ed25519 plus temporary original-schema account tables; no network."""
from contextlib import closing
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
REPO = Path(os.environ.get("QF_BOARD_REPO", ROOT))
BASE = Path(os.environ.get("QF_BOARD_BASE", ROOT))
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests"))
from test_read_projection_v1 import Fixtures, NOW, DIGEST, PRODUCER, encoded, Ed25519PrivateKey
from executor.account_gate_v1 import AccountGate, POLICY
spec = importlib.util.spec_from_file_location("account_projection_candidate", BASE / "executor/read_projection_v1.py")
candidate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(candidate)


@unittest.skipIf(Ed25519PrivateKey is None, "UNVERIFIED: existing cryptography unavailable")
class AccountProjection(Fixtures, unittest.TestCase):
    def setUp(self):
        self.setup_fixture(); self.add_package(); self.add_consumer()
        self.projection = candidate.ReadProjection(self.db, producer_id=PRODUCER, consumer_db=self.consumer, clock=lambda: NOW)
        self.cfg = {"environment": "TEST", "exchange": "binance", "account_id": "synthetic-test",
                    "source_commit": "1"*40, "adapter_status": "TEST_NATIVE_SHARED_BRIDGE_V2"}
        self.record_change(account_gate_scope=self.cfg)
        self.account = AccountGate(self.consumer, environment="TEST", exchange="binance", account_id="synthetic-test", policy=POLICY, clock=lambda: NOW)
        self.obs = {"environment": "TEST", "exchange": "binance", "account_id": "synthetic-test",
                    "source_kind": "SIMULATOR_ALL_RUNS", "source_sha256": "2"*64, "observed_at": "2026-10-23T11:59:55Z",
                    "equity": "500", "position_margin": "0", "pair_notionals": {}, "unknown_orders": 0,
                    "reconciled": True, "execution_version": "1"*40}
        self.account.observe_account(self.obs)
        self.control = self.root / DIGEST / "control/entry_gate.json"
        self.control.parent.mkdir(parents=True)
        self.gate = {"schema_version": 1, "package_sha256": DIGEST, "run_id": "SYNTHETIC-run",
                     "observed_at": "2026-10-23T11:59:55Z", "valid_until": "2026-10-23T12:00:10Z",
                     "reconciliation": "PASS", "new_entries_allowed": True, "snapshot_sha256": "3"*64,
                     "account_gate": {"scope": self.account.scope, "observed_at": self.obs["observed_at"],
                                      "source_sha256": self.obs["source_sha256"], "permit_state": "WAIT"}}
        self.write_gate()

    def tearDown(self):
        self.tmp.cleanup()

    def record_change(self, **changes):
        with sqlite3.connect(self.consumer) as db:
            raw = json.loads(db.execute("SELECT record FROM runs").fetchone()[0]); raw.update(changes)
            db.execute("UPDATE runs SET record=?,status='RUNNING'", (encoded(raw),))

    def write_gate(self):
        self.control.write_bytes(encoded(self.gate)); self.control.chmod(0o600)

    def read(self):
        return self.projection.snapshot(self.envelope())

    def observation(self):
        return self.read()["simulation"]["native_observations"][0]["account_reconciliation"]

    def reserve(self, key="one", *, state="RESERVED", run="SYNTHETIC-run"):
        body = {"intent_id": key, "client_order_id": "qf-"+key, "signal_id": "signal-"+key,
                "signal_at": "2026-10-23T12:00:00Z", "run_id": run, "package_sha256": DIGEST,
                "execution_version": "1"*40, "strategy_id": "SYNTHETICDiagnosticStrategy", "pair": "ETH/USDT:USDT",
                "notional": "50", "leverage": "1"}
        self.account.reserve_intent(body)
        with sqlite3.connect(self.consumer) as db:
            db.execute("UPDATE account_gate_intents SET state=?,reason=? WHERE intent_id=?", (state, "SYNTHETIC_STATE", key))

    def test_policy_identity_follows_original_run_and_bound_scope(self):
        def assert_original():
            with sqlite3.connect(self.consumer) as db:
                raw = db.execute("SELECT CAST(record AS BLOB) FROM runs WHERE digest=?", (DIGEST,)).fetchone()[0]
                policy = db.execute("SELECT policy_hash FROM account_gate_scope WHERE scope=?", (self.account.scope,)).fetchone()[0]
            result = self.observation()
            self.assertEqual(result["run_record_sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(result["account_policy_sha256"], policy)
            return result["run_record_sha256"]

        before = assert_original()
        self.record_change(original_extension="new revision")
        self.assertNotEqual(before, assert_original())
        self.gate["account_gate"]["scope"] = "wrong"
        self.write_gate()
        self.assertNotIn("account_policy_sha256", self.observation())

    def test_live_run_record_budget_preserves_selection_and_both_bound_hashes(self):
        cfg = dict(self.cfg, environment="LIVE", adapter_status="LIVE_NATIVE_SHARED_BRIDGE_V1")
        account = AccountGate(self.consumer, environment="LIVE", exchange=cfg["exchange"],
                              account_id=cfg["account_id"], policy=POLICY, clock=lambda: NOW)
        account.observe_account(dict(self.obs, environment="LIVE", source_kind="OWNER_ACCOUNT_ALL_WRITERS"))
        self.gate["account_gate"]["scope"] = account.scope
        self.write_gate()
        self.record_change(mode="LIVE", account_gate_scope=cfg,
                           native_prepared_files={f"source{i}":"a"*64 for i in range(13)},
                           execution_profile={"engine":"2026.10","source":"b"*40,"extra":{}},
                           pairs=["ETH/USDT:USDT","SOL/USDT:USDT"])
        with closing(sqlite3.connect(self.consumer)) as db, db:
            record = json.loads(db.execute("SELECT record FROM runs WHERE digest=?", (DIGEST,)).fetchone()[0])
            policy = db.execute("SELECT policy_hash FROM account_gate_scope WHERE scope=?", (account.scope,)).fetchone()[0]
        base = encoded(dict(record, extension=""))
        for size in (8192, 8193, 8437, 50000):
            with self.subTest(size=size):
                raw = encoded(dict(record, extension="x"*(size-len(base))))
                self.assertEqual(len(raw),size)
                with closing(sqlite3.connect(self.consumer)) as db, db:
                    db.execute("UPDATE runs SET record=? WHERE digest=?", (raw,DIGEST))
                simulation = self.read()["simulation"]
                self.assertEqual(simulation["consumer_source"], "AVAILABLE")
                self.assertEqual([(r["run_id"],r["mode"],r["status"]) for r in simulation["prepared_runs"]],
                                 [("SYNTHETIC-run","LIVE","RUNNING")])
                account_result, = (r["account_reconciliation"] for r in simulation["native_observations"])
                self.assertEqual(account_result["state"],"PASS")
                self.assertEqual(account_result["run_record_sha256"],hashlib.sha256(raw).hexdigest())
                self.assertEqual(account_result["account_policy_sha256"],policy)
                self.assertNotIn("native_prepared_files",simulation["prepared_runs"][0])
        oversized = encoded(dict(record, extension="x"*(50001-len(base))))
        wide_text = encoded(dict(record, extension="界"*17000)).decode()
        for case, raw in (("oversized_blob", oversized), ("oversized_text", wide_text),
                          ("duplicate_key", b'{"bad":0,"bad":1}'+b" "*8437)):
            with self.subTest(case=case):
                with closing(sqlite3.connect(self.consumer)) as db, db:
                    db.execute("UPDATE runs SET record=? WHERE digest=?", (raw,DIGEST))
                simulation = self.read()["simulation"]
                self.assertEqual(simulation["prepared_runs"],[])
                self.assertEqual(simulation["native_observations"],[])
        # The shared decoder for order events and all other documents keeps its smaller budget.
        with self.assertRaisesRegex(candidate.ContractError,"read_source_row_limit"):
            candidate._json(b"{}"+b" "*8191)

    def test_wait_without_unknown_is_not_a_fault(self):
        result = self.observation()
        self.assertEqual(result["state"], "PASS")
        self.assertTrue(result["fresh"])
        self.assertEqual(result["unknown_intents"], 0)
        self.assertEqual(result["source_at"], self.obs["observed_at"])
        self.assertEqual(result["ledger_observed_at"], "2026-10-23T12:00:00Z")

    def test_run_local_pass_and_wait_cannot_hide_original_scope_unknown(self):
        self.reserve(state="UNKNOWN")
        raw = self.read(); native = raw["simulation"]["native_observations"][0]
        self.assertEqual(native["reconciliation"], "PASS")  # explicitly still run-local
        result = native["account_reconciliation"]
        self.assertEqual(result["state"], "UNKNOWN_HELD")
        self.assertEqual(result["unknown_intents"], 1)
        self.assertEqual(result["scope"], self.account.scope)
        self.assertEqual(result["reason"], "UNKNOWN_ORDER_RESERVATION_HELD")

    def test_same_scope_unknown_from_another_run_is_not_filtered_away(self):
        self.reserve(state="UNKNOWN", run="SYNTHETIC-retained-run")
        self.assertEqual(self.observation()["state"], "UNKNOWN_HELD")

    def test_known_pending_is_pending_not_an_unknown_fault(self):
        self.reserve(state="ORDER_KNOWN")
        result = self.observation()
        self.assertEqual(result["state"], "PENDING")
        self.assertEqual(result["unknown_intents"], 0)
        self.assertEqual(result["held_intents"], 1)

    def test_missing_scope_table_or_field_never_means_zero_unknown(self):
        self.record_change(account_gate_scope=None)
        result = self.observation()
        self.assertEqual(result["state"], "UNKNOWN")
        self.assertIsNone(result["unknown_intents"])
        self.record_change(account_gate_scope=self.cfg)
        with sqlite3.connect(self.consumer) as db: db.execute("DROP TABLE account_gate_intents")
        self.assertEqual(self.observation()["state"], "UNKNOWN")

    def test_wrong_scope_execution_generation_or_nested_hash_is_unknown(self):
        for field, value in (("scope", '["TEST","other","other"]'), ("source_sha256", "4"*64), ("observed_at", "2026-10-23T11:59:54Z")):
            old = self.gate["account_gate"][field]; self.gate["account_gate"][field] = value; self.write_gate()
            self.assertEqual(self.observation()["state"], "UNKNOWN")
            self.gate["account_gate"][field] = old
        self.record_change(account_gate_scope={**self.cfg, "source_commit": "5"*40})
        self.assertEqual(self.observation()["state"], "UNKNOWN")

    def test_stale_account_source_is_not_refreshed_by_the_collector(self):
        with sqlite3.connect(self.consumer) as db:
            body = json.loads(db.execute("SELECT body FROM account_gate_scope").fetchone()[0])
            body["observation"]["observed_at"] = "2026-10-23T11:58:00Z"
            db.execute("UPDATE account_gate_scope SET body=?", (encoded(body),))
        self.gate["account_gate"]["observed_at"] = "2026-10-23T11:58:00Z"; self.write_gate()
        result = self.observation()
        self.assertEqual(result["state"], "STALE")
        self.assertEqual(result["source_at"], "2026-10-23T11:58:00Z")

    def test_confirmed_unknown_remains_a_fault_with_stale_or_missing_scope_observation(self):
        self.reserve(state="UNKNOWN")
        with sqlite3.connect(self.consumer) as db:
            body = json.loads(db.execute("SELECT body FROM account_gate_scope").fetchone()[0]); body["observation"] = None
            db.execute("UPDATE account_gate_scope SET body=?", (encoded(body),))
        result = self.observation()
        self.assertEqual(result["state"], "UNKNOWN_HELD")
        self.assertIsNone(result["source_at"])

    def test_foreign_account_unknown_does_not_contaminate_bound_scope(self):
        with sqlite3.connect(self.consumer) as db:
            db.execute("INSERT INTO account_gate_intents VALUES(?,?,?,?,?,?,?,?,?,?)",
                       ('["TEST","binance","another-account"]', "foreign", "{}", "UNKNOWN", "other", None, None, "qf-foreign", "other", "other"))
        self.assertEqual(self.observation()["state"], "PASS")

    def test_read_only_and_no_raw_secrets_or_private_record_extensions(self):
        before = {str(p): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = self.read()
        self.assertNotIn(b"SYNTHETIC-MUST-NOT-LEAK", encoded(result))
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_over_bound_or_malformed_held_body_is_unknown_not_silently_filtered(self):
        self.reserve(state="UNKNOWN")
        with sqlite3.connect(self.consumer) as db:
            db.execute("UPDATE account_gate_intents SET body=?", ("x"*9000,))
        self.assertEqual(self.observation()["state"], "UNKNOWN")

    def test_held_count_over_bound_is_unknown_not_a_truncated_clean_account(self):
        with sqlite3.connect(self.consumer) as db:
            for i in range(129):
                body = {"scope": self.account.scope, "policy_sha256": self.account.policy_hash,
                        "intent_id": "many-"+str(i), "run_id": "SYNTHETIC-run", "strategy_id": "SYNTHETICDiagnosticStrategy",
                        "signal_id": "signal-"+str(i), "package_sha256": DIGEST}
                db.execute("INSERT INTO account_gate_intents VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (self.account.scope, body["intent_id"], encoded(body), "RESERVED", "SYNTHETIC_LIMIT", None, None,
                     "qf-many-"+str(i), body["strategy_id"], body["signal_id"]))
        result = self.observation()
        self.assertEqual(result["state"], "UNKNOWN")
        self.assertIsNone(result["unknown_intents"])
        self.assertEqual(result["reason"], "read_account_held_limit")


if __name__ == "__main__":
    unittest.main()
