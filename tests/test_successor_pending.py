"""Synthetic feedback responsibility tests; no real successor execution claimed."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

RUNTIME = Path(os.environ.get("QF_WINDOWS_RUNTIME", (Path(__file__).resolve().parents[1] / ("core" if (Path(__file__).resolve().parents[1] / "core").is_dir() else "producer/windows_runtime"))))
sys.path.insert(0, str(RUNTIME / "producer"))
import consume_feedback as F
import supply_core as S


def event():
    return {"event_id": "round-"+S.digest({"run_id":"synthetic-run","event_type":"ROUND_CLOSED","sequence":1}),
            "run_id": "synthetic-run", "sequence": 1,
            "trade_id": 1, "result_type": "ROUND_CLOSED", "event_type": "ROUND_CLOSED", "reconcile": "PASS",
            "package_sha256": "a" * 64, "strategy_class": "FrozenTest",
            "entry_order_id": "dry_run_entry-1", "exit_order_id": "dry_run_exit-1",
            "entry_order_ids": ["dry_run_entry-1"], "exit_order_ids": ["dry_run_exit-1"],
            "pair":"ETH/USDT:USDT", "mode":"DRYRUN", "qualification":"NOT_EVALUATED",
            "snapshot_sha256":"b"*64, "observed_at":"2026-10-23T19:03:00Z",
            "closed_at": "2026-10-23T19:02:56.100000Z"}


class PendingSuccessorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.path = self.root / "state/feedback_consumed.json"
        self.row = event(); self.hub = {"simulation": {"result_events": [self.row]}}
        self.key = S.digest([self.row["run_id"], "ROUND_CLOSED", 1])
    def tearDown(self): self.tmp.cleanup()
    def read(self): return S.load(self.path)
    def old_no_candidate(self):
        old = {"event_id": self.row["event_id"], "run_id": self.row["run_id"], "sequence": 1,
               "consumed_at": "2026-10-23T19:03:15.922812Z", "successor_batches": [],
               "successor_candidates": [], "result": "NO_UNTRIED_FROZEN_IS_CANDIDATE"}
        S.atomic(self.path, {"consumed": [{"status": "RUNNING", "successor": "B9"}],
               "result_events": {self.key: old}, "cursor_by_run": {self.row["run_id"]: 1}})
        return old
    @staticmethod
    def reserved(*args, **kw):
        return [{"batch_id": "synthetic-B21", "candidate_hash": "synthetic-new-input-bound"}]

    def test_no_candidate_receives_complete_event_but_does_not_apply_or_create_singleton(self):
        report = F.consume(self.root, self.hub, lambda *a, **k: [])
        state = self.read()
        self.assertEqual(report["new_results"], 0)
        self.assertEqual(state["result_events"], {})
        self.assertEqual(state["cursor_by_run"], {self.row["run_id"]:0})
        self.assertNotIn("pending_result",state)
        self.assertEqual(state["receptions"][self.key]["event"],self.row)
        self.assertEqual(state["receptions"][self.key]["application"],"NOT_APPLIED")
        self.assertEqual((report["durably_received"],report["applied_results"]),(1,0))
        self.assertEqual(state["successor_followups"][self.key]["status"], "WAITING_LEGAL_CANDIDATE")
    def test_repeated_poll_preserves_wait_start_source_time_and_parent(self):
        F.consume(self.root, self.hub, lambda *a, **k: [])
        before = self.read()
        F.consume(self.root, {}, lambda *a, **k: [])
        after = self.read()
        self.assertEqual(before["receptions"][self.key], after["receptions"][self.key])
        self.assertEqual(before["successor_followups"][self.key]["parent"],
                         after["successor_followups"][self.key]["parent"])
        self.assertEqual(before["successor_followups"][self.key]["waiting_since"],
                         after["successor_followups"][self.key]["waiting_since"])
    def test_next_legal_supply_resumes_stored_event_without_new_hub_row(self):
        F.consume(self.root, self.hub, lambda *a, **k: [])
        captured = []
        def ready(*a, **kw):
            captured.append(kw["parent_feedback"]); return self.reserved()
        report = F.consume(self.root, {}, ready)
        self.assertEqual(report["new_results"], 1)
        self.assertEqual(captured[0]["event_id"], self.row["event_id"])
        self.assertEqual(self.read()["cursor_by_run"][self.row["run_id"]], 0)
        reserved=self.read()["successor_followups"][self.key]
        self.assertEqual(reserved["application"],"RESERVED_NOT_YET_APPLIED")
        # This callback returns a synthetic reservation without a real job.
        # The new observer must keep it unknown rather than claim execution.
        self.assertEqual(reserved["successor_completion"],"UNKNOWN")
        self.assertEqual(reserved["successor_observation"]["state"],"UNKNOWN")
        self.assertFalse(reserved["G2_improvement"])
        self.assertEqual(report["applied_results"],0)
        self.assertNotIn("pending_result", self.read())
        self.assertEqual(F.consume(self.root, self.hub, ready)["new_results"], 0)
        self.assertEqual(len(captured), 1)
    def test_historical_no_candidate_is_forward_corrected_without_overwrite(self):
        old = self.old_no_candidate()
        F.consume(self.root, self.hub, lambda *a, **k: [])
        self.assertEqual(self.read()["result_events"][self.key], old)
        self.assertEqual(self.read()["cursor_by_run"][self.row["run_id"]], 1)
        report = F.consume(self.root, {}, self.reserved)
        state = self.read()
        self.assertEqual((report["new_results"], report["resumed_results"]), (0, 1))
        self.assertEqual(state["result_events"][self.key], old)
        self.assertEqual(state["consumed"], [{"status": "RUNNING", "successor": "B9"}])
        self.assertEqual(state["successor_followups"][self.key]["status"], "SUCCESSOR_RESERVED")
        self.assertEqual(report["unresolved_historical_results"], 0)
        self.assertEqual(F.consume(self.root, self.hub, self.reserved)["resumed_results"], 0)
    def test_historical_partial_record_never_fabricates_missing_source(self):
        old = self.old_no_candidate()
        with patch.object(S, "replenish", side_effect=AssertionError("no_source")):
            report = F.consume(self.root, {}, S.replenish)
        self.assertEqual(report["unresolved_historical_results"], 1)
        self.assertEqual(self.read()["result_events"][self.key], old)
        self.assertNotIn("pending_result", self.read())
    def test_running_or_incomplete_source_never_promotes_old_wait(self):
        self.old_no_candidate()
        for update in ({"result_type": "RUNNING"}, {"reconcile": "UNKNOWN"}, {"strategy_class": ""}):
            with self.subTest(update=update):
                row = dict(self.row, **update)
                report = F.consume(self.root, {"simulation": {"result_events": [row]}},
                                   lambda *a, **k: self.fail("invalid_source_created_successor"))
                self.assertEqual(report["unresolved_historical_results"], 1)
    def test_queue_full_keeps_pending(self):
        def full(*a, **k): raise BlockingIOError("bounded_ready_queue_full")
        report = F.consume(self.root, self.hub, full)
        self.assertEqual(report["waiting"], "bounded_ready_queue_full")
        self.assertEqual(self.read()["receptions"][self.key]["event"],self.row)
        self.assertEqual(self.read()["successor_followups"][self.key]["status"],"WAITING_READY_CAPACITY")
        self.assertNotIn("pending_result",self.read())
        self.assertEqual(self.read()["result_events"], {})
    def test_crash_after_reservation_resumes_same_parent_and_does_not_double_create(self):
        created = {}
        def reserve_then_crash(*a, **kw):
            key = S.digest(kw["parent_feedback"])
            if key not in created:
                created[key] = self.reserved(); raise RuntimeError("synthetic_after_reservation")
            return created[key]
        with self.assertRaises(RuntimeError): F.consume(self.root, self.hub, reserve_then_crash)
        self.assertEqual(self.read()["successor_followups"][self.key]["status"],"RESERVATION_INTENT")
        self.assertEqual(self.read()["receptions"][self.key]["event"],self.row)
        report = F.consume(self.root, {}, reserve_then_crash)
        self.assertEqual(report["new_results"], 1); self.assertEqual(len(created), 1)
        self.assertEqual(report["applied_results"],0)
        self.assertEqual(F.consume(self.root,self.hub,reserve_then_crash)["new_results"],0)
        self.assertEqual(len(created),1)
    def test_duplicate_rows_reserve_once(self):
        calls = []
        def ready(*a, **kw): calls.append(kw); return self.reserved()
        report = F.consume(self.root, {"simulation": {"result_events": [self.row, self.row]}}, ready)
        self.assertEqual(report["new_results"], 1); self.assertEqual(len(calls), 1)

    def test_historical_cursor_never_moves_backward_when_old_rows_are_missing(self):
        self.old_no_candidate()
        state=self.read();state["cursor_by_run"][self.row["run_id"]]=5
        S.atomic(self.path,state)
        F.consume(self.root,{},lambda *a,**k:self.fail("no complete source"))
        self.assertEqual(self.read()["cursor_by_run"][self.row["run_id"]],5)
    def test_invalid_historical_cursor_refused_including_boolean(self):
        for bad in (True,-1,"5",None):
            self.old_no_candidate()
            state=self.read();state["cursor_by_run"][self.row["run_id"]]=bad
            S.atomic(self.path,state)
            with self.assertRaisesRegex(ValueError,"historical_cursor_invalid"):
                F.consume(self.root,self.hub,lambda *a,**k:self.fail("invalid cursor must be checked before reservation"))
            self.assertEqual(self.read()["cursor_by_run"][self.row["run_id"]],bad)
    def test_historical_event_identity_conflict_never_creates_successor(self):
        old=self.old_no_candidate();old["event_id"]="historical-conflicting-event"
        state=self.read();state["result_events"][self.key]=old;S.atomic(self.path,state)
        # Current source remains canonical; the conflict is in the old record.
        report=F.consume(self.root,self.hub,
                         lambda *a,**k:self.fail("conflicting source"))
        self.assertEqual(report["source_identity_conflicts"][0]["fields"],["event_id"])
        self.assertEqual(self.read()["result_events"][self.key],old)
        self.assertNotIn("pending_result",self.read())
    def test_waiting_parent_identity_cannot_be_replaced(self):
        F.consume(self.root,self.hub,lambda *a,**k:[])
        state=self.read();self.assertNotIn("pending_result",state)
        parent=dict(state["successor_followups"][self.key]["parent"])
        original_source=dict(state["receptions"][self.key]["source_ref"])
        row=dict(self.row,package_sha256="b"*64)
        calls=[]
        def wait_original(*a,**kw):
            calls.append(kw["parent_feedback"]);return []
        report=F.consume(self.root,{"simulation":{"result_events":[row]}},
                         wait_original)
        self.assertEqual(report["source_identity_conflicts"][0]["fields"],["package_sha256"])
        self.assertEqual(self.read()["successor_followups"][self.key]["status"],"WAITING_LEGAL_CANDIDATE")
        self.assertEqual(calls,[parent])
        self.assertEqual(self.read()["successor_followups"][self.key]["parent"],parent)
        self.assertEqual(self.read()["receptions"][self.key]["source_ref"],original_source)
    def test_missing_historical_identity_is_held_without_backfilling(self):
        old=self.old_no_candidate();state=self.read()
        del state["result_events"][self.key]["event_id"];S.atomic(self.path,state)
        report=F.consume(self.root,self.hub,lambda *a,**k:self.fail("unknown old event cannot be rebound"))
        self.assertEqual(report["source_identity_conflicts"][0]["reason"],"historical_identity_missing")
        self.assertNotIn("event_id",self.read()["result_events"][self.key])
        self.assertNotIn("pending_result",self.read())
    def test_preserved_cursor_never_becomes_an_inferred_contiguous_transport_watermark(self):
        state={"result_events":{"six":{"run_id":"r","sequence":6},"eight":{"run_id":"r","sequence":8}},
               "cursor_by_run":{"r":5}}
        self.assertEqual(F.advance_cursor(state,"r"),5)
        self.assertEqual(state["cursor_by_run"]["r"],5)
        S.atomic(self.path,state)
        report=F.consume(self.root,{},lambda *a,**k:self.fail("no complete source"))
        self.assertEqual(self.read()["cursor_by_run"]["r"],5)
        self.assertEqual(self.read()["result_events"],state["result_events"])
        self.assertEqual(self.read()["transport"]["global_coverage"],"UNKNOWN_NO_FULL_STREAM_PAGINATION_V1")
        self.assertEqual(report["cursor_semantics"],"LEGACY_PRESERVED_NOT_A_TRANSPORT_WATERMARK")

    def test_existing_legacy_pending_is_preserved_while_waiting_after_new_reception(self):
        pending={"event":self.row,"legacy_marker":"original-reservation-unresolved"}
        S.atomic(self.path,{"pending_result":pending,"cursor_by_run":{self.row["run_id"]:7}})
        report=F.consume(self.root,self.hub,lambda *a,**k:[])
        self.assertEqual(self.read()["pending_result"],pending)
        self.assertEqual(self.read()["cursor_by_run"][self.row["run_id"]],7)
        self.assertEqual(report["received_from_legacy_pending"],1)
        self.assertEqual(report["applied_results"],0)
        self.assertEqual(self.read()["receptions"][self.key]["event"],self.row)
        self.assertEqual(self.read()["successor_followups"][self.key]["status"],"WAITING_LEGAL_CANDIDATE")


if __name__ == "__main__": unittest.main()
