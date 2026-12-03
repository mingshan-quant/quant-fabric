"""Synthetic lifecycle/consumer counterexamples, with one original-source check.

Run: python run_regression.py --source-root /path/to/frozen-checkout
No credentials, exchange calls, production database or network are used. The
SQLite claim below is a test consumer specification, not an installed writer.
The runner sets QF_FROZEN_SOURCE after checking all four original dependency
blobs. Direct unittest invocation uses that variable or the current directory.
"""
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest

from signal_revalidation import digest, revalidate_entry


ATTEMPT_AT = "2026-12-03T00:01:07Z"
CONTRACT = {"kind": "SYNTHETIC_REGISTERED_ENTRY_RULE", "max_round_trip_cost_bps": "18"}
SOURCE_PINS = {
    "executor/account_native_client.py": "c1a980b1e9ab15881690b50388a48638ef914bb9",
    "executor/daily_probe_ctl.py": "4977d6dda8031e84d4496bd71f07bb7cbeee5ddb",
    "executor/position_policy.py": "e1cb2a1870ab6bd61fec84f600f55180ee60b1b5",
    "executor/execution_environment.py": "a83c22bf9ce5054b32873614964fc4f1f625057d",
}


def registered_rule(opportunity, current, remaining):
    """A frozen example rule without a per-trade return forecast."""
    costs = current["costs"]
    total = sum(Decimal(costs[name]) for name in
                ("entry_fee_bps", "exit_fee_bps", "slippage_bps", "funding_bps"))
    valid = (current["signal"]["entry_valid"] is True
             and current["signal"]["side"] == opportunity["side"]
             and total <= Decimal(opportunity["rule_contract"]["max_round_trip_cost_bps"]))
    return {"state": "VALID" if valid else "INVALID",
            "reason": "REGISTERED_RULE_PASS" if valid else "REGISTERED_SIGNAL_OR_COST_NO_LONGER_APPLIES",
            "contract_sha256": digest(opportunity["rule_contract"]),
            "snapshot_sha256": digest(current), "valid_until": current["evaluation_valid_until"]}


def fixture():
    opportunity = {"opportunity_id": "hourly-opportunity-09", "scope": '["TEST","binance","fixture"]',
        "run_id": "dry-" + "a" * 32, "package_sha256": "a" * 64,
        "execution_version": "c6f467f3db52e605e2b6016af286c44bfa34cc46",
        "rule_contract_sha256": digest(CONTRACT), "rule_contract": deepcopy(CONTRACT),
        "pair": "ETH/USDT:USDT", "side": "long", "origin_signal_at": "2026-12-03T00:00:00Z",
        "opportunity_valid_until": "2026-12-03T00:10:00Z", "package_valid_until": "2026-12-03T01:00:00Z",
        "original_target_quantity": "0.05", "target_revision": 3}
    old_body = {"intent_id": "qf-original", "client_order_id": "qf-original",
                "signal_at": opportunity["origin_signal_at"], "signal_id": "sig-original",
                **{k: opportunity[k] for k in ("run_id", "package_sha256", "pair", "execution_version")},
                "notional": "100", "leverage": "1"}
    proof = {"source": "ORIGINAL_NATIVE_CONFIRMED_NO_CREATE", "source_sha256": "b" * 64,
        "scope": opportunity["scope"], **{k: old_body[k] for k in
            ("intent_id", "client_order_id", "run_id", "package_sha256")},
        "observed_at": "2026-12-03T00:01:05Z", "worker_phase": "ABORTED_BEFORE_CREATE",
        "native_dispatch_state": "ABSENT", "native_matching_orders": 0}
    previous = {"opportunity_id": opportunity["opportunity_id"], "body": old_body,
        "request_expires_at": "2026-12-03T00:01:00Z", "worker_phase": "ABORTED_BEFORE_CREATE",
        "gate_state": "NO_CREATE", "order_id": None, "target_revision": 3, "no_create_proof": proof}
    current = {k: opportunity[k] for k in ("opportunity_id", "scope", "run_id", "package_sha256",
                                          "execution_version", "rule_contract_sha256", "pair")}
    current.update(evaluated_at="2026-12-03T00:01:05Z", evaluation_valid_until="2026-12-03T00:03:00Z",
        account={"observed_at": "2026-12-03T00:01:05Z", "source_sha256": "c" * 64,
            "reconciled": True, "target_revision": 3, "unknown_orders": 0, "new_entries_allowed": True, "ledger_revision": 7,
            "position_signed_quantity": "0", "confirmed_inflight_signed_quantity": "0",
            "opportunity_filled_quantity": "0", "opportunity_inflight_quantity": "0"},
        market={"observed_at": "2026-12-03T00:01:05Z", "source_sha256": "d" * 64,
                "executable_price": "2000"},
        costs={"observed_at": "2026-12-03T00:01:05Z", "source_sha256": "e" * 64,
               "entry_fee_bps": "4", "exit_fee_bps": "4", "slippage_bps": "3", "funding_bps": "2"},
        signal={"entry_valid": True, "side": "long"},
        order_plan={"notional": "100", "amount": "0.05", "price": "2000", "ordertype": "market"},
        position_plan={"notional": "100", "margin": "100", "leverage": "1"})
    limits = {"request_ttl_seconds": 60, "account_max_age_seconds": 20,
              "market_max_age_seconds": 15, "costs_max_age_seconds": 20,
              "evaluation_max_age_seconds": 20, "no_create_max_age_seconds": 20}
    return opportunity, previous, current, limits


class RevalidationCounterexamples(unittest.TestCase):
    def call(self, values=None, evaluator=registered_rule, attempt_at=ATTEMPT_AT):
        return revalidate_entry(*(values or fixture()), evaluator, attempt_at=attempt_at)

    def test_after_60_seconds_new_attempt_preserves_origin_and_old_body(self):
        values = fixture()
        before = deepcopy(values)
        result = self.call(values)
        self.assertEqual(result["state"], "NEW_ATTEMPT_CANDIDATE")
        candidate = result["candidate"]
        self.assertFalse(result["executable"])
        self.assertEqual(candidate["origin_signal_at"], "2026-12-03T00:00:00Z")
        self.assertEqual(candidate["evaluated_at"], "2026-12-03T00:01:05Z")
        self.assertEqual(candidate["attempt_at"], ATTEMPT_AT)
        self.assertEqual(candidate["request_expires_at"], "2026-12-03T00:02:07Z")
        self.assertNotEqual(candidate["attempt_id"], values[1]["body"]["intent_id"])
        self.assertEqual(candidate["predecessor_attempt_id"], "qf-original")
        self.assertEqual(values, before)
        self.assertEqual(result, self.call(values))

    def test_rule_without_return_forecast_remains_eligible(self):
        values = fixture()
        self.assertNotIn("gross_edge", json.dumps(values))
        self.assertEqual(self.call(values)["state"], "NEW_ATTEMPT_CANDIDATE")

    def test_unchanged_price_but_registered_complete_costs_fail(self):
        values = fixture()
        price = values[2]["market"]["executable_price"]
        values[2]["costs"]["funding_bps"] = "100"
        result = self.call(values)
        self.assertEqual(values[2]["market"]["executable_price"], price)
        self.assertEqual(result["state"], "NO_CHANGE")
        self.assertIn("COST_NO_LONGER_APPLIES", result["reason"])

    def test_unknown_or_maybe_dispatched_never_gets_successor(self):
        for phase, gate in (("UNKNOWN", "UNKNOWN"), ("CREATE_ATTEMPTED", "SUBMITTING"),
                            ("ORDER_RETURNED", "ORDER_KNOWN"), ("ARMED", "SUBMITTING"),
                            ("ABORTED_BEFORE_CREATE", "UNKNOWN")):
            with self.subTest(phase=phase, gate=gate):
                values = fixture()
                values[1].update(worker_phase=phase, gate_state=gate)
                result = self.call(values)
                self.assertEqual(result["state"], "WAIT_RECONCILIATION")
                self.assertNotIn("candidate", result)

    def test_conflicting_absent_or_stale_original_proof_cannot_pass(self):
        for mutation in (lambda p: p.pop("no_create_proof"),
                         lambda p: p["no_create_proof"].update(client_order_id="qf-other"),
                         lambda p: p["no_create_proof"].update(observed_at="2026-12-03T00:01:08Z"),
                         lambda p: p["no_create_proof"].update(native_matching_orders=False),
                         lambda p: p.update(order_id="unexpected-order")):
            values = fixture()
            mutation(values[1])
            self.assertEqual(self.call(values)["state"], "WAIT_RECONCILIATION")

    def test_persisted_no_create_terminal_proof_does_not_expire(self):
        values = fixture()
        values[1]["no_create_proof"]["observed_at"] = "2026-12-03T00:00:10Z"
        values[3].pop("no_create_max_age_seconds")
        before = deepcopy(values[1]["no_create_proof"])
        self.assertEqual(self.call(values)["state"], "NEW_ATTEMPT_CANDIDATE")
        self.assertEqual(values[1]["no_create_proof"], before)

    def test_dynamic_absence_observation_must_remain_current(self):
        values = fixture()
        values[1]["gate_state"] = "ABSENT"
        values[1]["no_create_proof"]["observed_at"] = "2026-12-03T00:00:10Z"
        self.assertEqual(self.call(values)["reason"], "DYNAMIC_NO_CREATE_OBSERVATION_STALE")

    def test_target_subtracts_current_position_and_confirmed_inflight(self):
        values = fixture()
        values[2]["account"].update(position_signed_quantity="0.02", confirmed_inflight_signed_quantity="0.0125",
                                    opportunity_filled_quantity="0.02", opportunity_inflight_quantity="0.0125")
        result = self.call(values)
        self.assertEqual(result["remaining_quantity"], "0.0175")
        self.assertEqual(result["state"], "ADAPTER_REQUIRED")
        self.assertEqual(result["reason"], "CURRENT_GATE_REQUIRES_TARGET_ADJUSTMENT_ADAPTER")

    def test_short_target_uses_signed_exposure(self):
        values = fixture()
        values[0]["side"] = "short"
        values[2]["signal"]["side"] = "short"
        values[2]["account"].update(position_signed_quantity="-0.02", confirmed_inflight_signed_quantity="-0.005",
                                    opportunity_filled_quantity="0.02", opportunity_inflight_quantity="0.005")
        result = self.call(values)
        self.assertEqual(result["remaining_quantity"], "0.025")
        self.assertEqual(result["state"], "ADAPTER_REQUIRED")

    def test_closing_position_does_not_reset_original_consumed_target(self):
        values = fixture()
        values[2]["account"].update(position_signed_quantity="0", opportunity_filled_quantity="0.05")
        result = self.call(values)
        self.assertEqual(result["state"], "NO_CHANGE")
        self.assertEqual(result["remaining_quantity"], "0")

    def test_current_native_plan_must_not_exceed_remaining_budget(self):
        values = fixture()
        values[2]["account"]["opportunity_filled_quantity"] = "0.015"
        result = self.call(values)
        self.assertEqual(result["remaining_quantity"], "0.035")
        self.assertEqual(result["reason"], "NATIVE_PLAN_MUST_USE_REMAINING_TARGET")

    def test_price_drop_cannot_expand_original_base_quantity(self):
        values = fixture()
        values[2]["market"]["executable_price"] = "1000"
        values[2]["order_plan"].update(price="1000", amount="0.1", notional="100")
        result = self.call(values)
        self.assertEqual(result["remaining_quantity"], "0.05")
        self.assertEqual(result["reason"], "NATIVE_PLAN_MUST_USE_REMAINING_TARGET")

    def test_target_revision_cannot_change_inside_retry(self):
        values = fixture()
        values[2]["account"]["target_revision"] = 4
        self.assertEqual(self.call(values)["reason"], "FROZEN_TARGET_REVISION_CHANGED")

    def test_original_opportunity_and_package_deadlines_never_extended(self):
        for field in ("opportunity_valid_until", "package_valid_until"):
            values = fixture()
            values[0][field] = "2026-12-03T00:01:20Z"
            self.assertEqual(self.call(values)["candidate"]["request_expires_at"], values[0][field])
            values[0][field] = ATTEMPT_AT
            self.assertEqual(self.call(values)["state"], "NO_CHANGE")

    def test_reversed_signal_and_closed_control_do_not_create(self):
        values = fixture()
        values[2]["signal"]["side"] = "short"
        self.assertEqual(self.call(values)["state"], "NO_CHANGE")
        values = fixture()
        values[2]["account"]["new_entries_allowed"] = False
        self.assertEqual(self.call(values)["state"], "NO_CHANGE")

    def test_stale_future_and_unreconciled_current_inputs_do_not_create(self):
        for source in ("account", "market", "costs"):
            for time in ("2026-12-03T00:00:00Z", "2026-12-03T00:01:08Z"):
                values = fixture()
                values[2][source]["observed_at"] = time
                self.assertNotEqual(self.call(values)["state"], "NEW_ATTEMPT_CANDIDATE")
        values = fixture()
        values[2]["account"]["unknown_orders"] = 1
        self.assertEqual(self.call(values)["state"], "WAIT_RECONCILIATION")

    def test_missing_contract_and_mismatched_verdict_are_explicit(self):
        self.assertEqual(self.call(evaluator=None)["state"], "CONTRACT_REQUIRED")
        def unbound(opportunity, current, remaining):
            out = registered_rule(opportunity, current, remaining)
            out["snapshot_sha256"] = "f" * 64
            return out
        self.assertEqual(self.call(evaluator=unbound)["reason"], "RULE_VERDICT_NOT_BOUND_TO_CURRENT_INPUT")

    def test_rule_evaluator_cannot_mutate_input_or_frozen_plan(self):
        def mutator(opportunity, current, remaining):
            verdict = registered_rule(opportunity, current, remaining)
            opportunity["original_target_quantity"] = "99999"
            current["order_plan"]["notional"] = "99999"
            return verdict
        values = fixture()
        before = deepcopy(values)
        result = self.call(values, evaluator=mutator)
        self.assertEqual(result["candidate"]["order_plan"]["notional"], "100")
        self.assertEqual(values, before)

    def test_two_evaluations_require_one_atomic_original_writer_claim(self):
        first = self.call()["candidate"]
        values = fixture()
        values[2]["evaluated_at"] = "2026-12-03T00:01:06Z"
        second = self.call(values)["candidate"]
        self.assertNotEqual(first["attempt_id"], second["attempt_id"])
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("CREATE TABLE opportunities(id TEXT PRIMARY KEY, revision INTEGER, last_attempt TEXT);"
                         "CREATE TABLE attempts(id TEXT PRIMARY KEY, opportunity TEXT, predecessor TEXT, body TEXT,"
                         "UNIQUE(opportunity, predecessor));")
        db.execute("INSERT INTO opportunities VALUES(?,?,?)", (first["opportunity_id"], 7, "qf-original"))
        db.execute("INSERT INTO attempts VALUES(?,?,?,?)", ("qf-original", first["opportunity_id"], None, "ORIGINAL"))
        db.commit()

        def claim(candidate):
            with db:
                changed = db.execute("UPDATE opportunities SET revision=revision+1,last_attempt=? "
                    "WHERE id=? AND revision=? AND last_attempt=?", (candidate["attempt_id"],
                    candidate["opportunity_id"], candidate["expected_ledger_revision"],
                    candidate["predecessor_attempt_id"])).rowcount
                if not changed:
                    return False
                db.execute("INSERT INTO attempts VALUES(?,?,?,?)", (candidate["attempt_id"],
                    candidate["opportunity_id"], candidate["predecessor_attempt_id"], json.dumps(candidate)))
            return True

        self.assertTrue(claim(first))
        self.assertFalse(claim(second))
        self.assertFalse(claim(first))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0], 2)
        self.assertEqual(db.execute("SELECT body FROM attempts WHERE id='qf-original'").fetchone()[0], "ORIGINAL")

    def test_actual_frozen_worker_expires_original_request_even_with_no_price_drift(self):
        root = Path(os.environ.get("QF_FROZEN_SOURCE", str(Path.cwd())))
        source = root / "executor/account_native_client.py"
        if not source.is_file():
            self.fail("Run run_regression.py --source-root /path/to/c6f467f3-checkout")
        raw = source.read_bytes()
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        self.assertEqual(blob, "c1a980b1e9ab15881690b50388a48638ef914bb9")
        sys.path.insert(0, str(root))
        from executor.account_native_client import WorkerPermit
        from executor.daily_probe_ctl import Blocked
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory).resolve()
            db = state / "entry_attempts.sqlite3"
            with sqlite3.connect(db) as connection:
                connection.executescript("CREATE TABLE signals(key TEXT PRIMARY KEY, at TEXT);"
                                         "CREATE TABLE order_bindings(pair TEXT, order_id TEXT);")
            scope = {"environment": "TEST", "exchange": "binance", "account_id": "fixture",
                "run_id": "dry-" + "a" * 32, "package_sha256": "a" * 64, "source_commit": "b" * 40,
                "adapter_status": "TEST_NATIVE_SHARED_BRIDGE_V2", "signal_ttl_seconds": 60,
                "leverage": "1", "max_order_notional": "50", "entry_mode": "STRATEGY"}
            binding = {"account_gate_scope": scope, "mode": "DRYRUN", "run_id": scope["run_id"],
                "package_sha256": scope["package_sha256"], "pairs": ["ETH/USDT:USDT"],
                "strategy_class": "SyntheticOnly", "expires_at": "2026-12-03T01:00:00Z"}
            guard = SimpleNamespace(db=db, state=state, control=state / "entry_gate.json")
            worker = WorkerPermit(binding, guard, control_owner=os.getuid(),
                clock=lambda: datetime.fromisoformat(ATTEMPT_AT.replace("Z", "+00:00")))
            with sqlite3.connect(db) as connection:
                with self.assertRaisesRegex(Blocked, "account_signal_expired"):
                    worker.predispatch(connection, client_id="qf-original", slot="2026-12-03T00:00:00Z",
                                       pair="ETH/USDT:USDT")
                row = worker.row(connection, "qf-original")
            self.assertEqual(row["phase"], "ABORTED_BEFORE_CREATE")
            self.assertIsNone(row["order_id"])
            self.assertFalse((state / "account_request.json").exists())


if __name__ == "__main__":
    unittest.main()
