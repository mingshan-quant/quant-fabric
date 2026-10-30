"""Real old-manifest/callsite regressions; synthetic local data, no execution."""
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import importlib.util
import json
import sys
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("cost_chain_fixture", HERE / "test_r41_cost_application_chain.py")
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
S, C, H, I, Loop = fixture.S, fixture.C, fixture.H, fixture.I, fixture.Loop
# Exact historical source from the already reviewed 1927 base. Not a new pin.
OLD_HISTORY_SHA = "997d6d1e0e5c0c20f313478822c31140cfdda9e7f3ffd75e84d37531f7cc2c09"


@contextmanager
def old_history_loaded():
    real = S.file_hash
    target = Path(H.__file__).resolve()
    with patch.object(S, "file_hash", side_effect=lambda p: OLD_HISTORY_SHA if Path(p).resolve() == target else real(p)):
        yield


class OptionalHistoryContainment(unittest.TestCase):
    def setUp(self):
        self.f = fixture.Chain("runTest")
        self.addCleanup(self.f.doCleanups)
        with old_history_loaded():
            self.f.setUp()
        self.root = self.f.root
        self.original = {p: p.read_bytes() for p in self.root.rglob("*")
                         if p.is_file() and ("history" in p.parts or p in self.f.original_bytes)}

    def ordinary(self, item="95"):
        job = {**self.f.original_job, "item": item, "candidate_hash": item.zfill(64), "stage": "IS", "status": "RESERVED"}
        job.pop("historical_version")
        state = S.load(self.root / "state/continuation.json")
        state["supply"]["jobs"].append(job)
        S.save_state(self.root, state)
        return job

    def dispatch(self, item="95"):
        seen = []
        def no_execution(root, job):
            seen.append(job["item"])
            S.update_job(root, job["candidate_hash"], status="FAILED", reason="SYNTHETIC_NO_ENGINE_EXECUTION")
            return 1
        self.assertEqual(Loop.iteration(self.root, guard=lambda _: dict(ok=True),
            run=no_execution), "PROGRESS")
        self.assertEqual(seen, [item])
        state = S.load(self.root / "state/continuation.json")
        self.assertEqual(state["historical_research"], self.f.old_history)
        self.assertEqual(state["cost_application"]["applied"], 0)
        for path, raw in self.original.items():
            self.assertEqual(path.read_bytes(), raw)
        self.assertFalse(list(self.root.glob("items/94/result.json")))
        self.assertFalse(list(self.root.glob("outbox/*")))
        return state

    def test_old_manifest_optional_poll_does_not_stop_ordinary_job(self):
        with self.assertRaisesRegex(ValueError, "history_loaded_source_changed"):
            I.resolve(self.root, self.f.original_job)
        self.ordinary("94")
        state = self.dispatch("94")
        self.assertEqual(state["cost_application"]["reason"], "history_loaded_source_changed")
        self.assertEqual(len(state["supply"]["jobs"]), 2)

    def test_reserved_cost_is_held_without_rebinding_or_execution(self):
        with old_history_loaded():
            reserved = self.f.reserve()
        frozen = {p: p.read_bytes() for p in (self.root / reserved["cost_context"]["relative"]).iterdir()}
        self.ordinary()
        state = self.dispatch()
        held = next(j for j in state["supply"]["jobs"] if j["candidate_hash"] == reserved["candidate_hash"])
        self.assertEqual(held["status"], "WAIT_HISTORY_BINDING")
        self.assertEqual(held["cost_wait"]["source"], "UNKNOWN")
        self.assertEqual(held["cost_context"], reserved["cost_context"])
        self.assertEqual(held["cost_rule_slot"], reserved["cost_rule_slot"])
        for path, raw in frozen.items(): self.assertEqual(path.read_bytes(), raw)

    def test_pending_cost_commits_only_held_reservation_and_preserves_full_intent(self):
        finish = S._finish_intent
        with old_history_loaded(), patch.object(S, "_finish_intent", side_effect=lambda root, state:
                None if state["supply"].get("pending_batch") else finish(root, state)):
            reserved = self.f.reserve()
        original_intent = deepcopy(S.load(self.root / "state/continuation.json")["supply"]["pending_batch"])
        (self.root / "state/hub_feedback.json").unlink()
        (self.root / "inbox/hub_status.json").unlink()
        self.ordinary()
        state = self.dispatch()
        self.assertNotIn("pending_batch", state["supply"])
        batch = self.root / ("freeze/batch%d.json" % original_intent["number"])
        self.assertEqual(batch.read_bytes(), S.canonical(original_intent["batch"]) + b"\n")
        held = next(j for j in state["supply"]["jobs"] if j["candidate_hash"] == reserved["candidate_hash"])
        self.assertEqual(held["status"], "WAIT_HISTORY_BINDING")
        self.assertEqual(held["cost_context"], reserved["cost_context"])
        self.assertEqual(len(S.jobs(self.root)), 3)
        # The original singular intent slot is reusable; no unknown cost intent
        # is silently overwritten by the original producer's next transaction.
        candidate = dict(row=H.frozen_row("trend"), legacy_param_id="UntriedSource", family="trend",
            stage="IS", timerange=self.f.rules["ranges"]["in_sample"])
        with patch.object(S, "catalogue", return_value=([candidate], self.f.rules, {})):
            next_jobs = S.replenish(self.root, include_continuing=False, identity=self.f.original_job["data_sha256"])
        self.assertEqual(len(next_jobs), 1)
        self.assertEqual(next_jobs[0]["stage"], "IS")
        self.assertNotEqual(next_jobs[0]["candidate_hash"], held["candidate_hash"])
        self.assertTrue((self.root / "freeze/batch11.json").exists())
        self.assertNotIn("pending_batch", S.load(self.root / "state/continuation.json")["supply"])
        self.assertEqual(batch.read_bytes(), S.canonical(original_intent["batch"]) + b"\n")

    def test_malformed_pending_cannot_be_downgraded_as_optional_source_wait(self):
        finish = S._finish_intent
        with old_history_loaded(), patch.object(S, "_finish_intent", side_effect=lambda root, state:
                None if state["supply"].get("pending_batch") else finish(root, state)):
            self.f.reserve()
        state = S.load(self.root / "state/continuation.json")
        state["supply"]["pending_batch"]["batch"]["generator"] = "unrecognized-writer"
        S.save_state(self.root, state)
        with self.assertRaisesRegex(ValueError, "cost_hold_original_intent_required"):
            S.jobs(self.root)
        self.assertEqual(S.load(self.root / "state/continuation.json"), state)

    def test_frozen_context_corruption_and_core_state_fault_still_propagate(self):
        with old_history_loaded():
            reserved = self.f.reserve()
            path = self.root / reserved["cost_context"]["relative"] / "source.http"
            path.write_bytes(path.read_bytes() + b" ")
            with self.assertRaises(C.FrozenStateError): Loop.ready_job(self.root, [reserved])
        with patch.object(C, "poll", side_effect=ValueError("synthetic Core state fault")):
            with self.assertRaisesRegex(ValueError, "synthetic Core state fault"):
                Loop.iteration(self.root, guard=lambda _: dict(ok=True), run=lambda *_: self.fail("no child"))

    def complete_cost_result(self):
        # Real Cost.reserve -> original runner.main -> finish path. The seven
        # engine calls are the existing explicit synthetic engine seam, no FT.
        with old_history_loaded():
            job = self.f.reserve()
            calls, result = self.f.run_job(job)
        self.assertEqual(len(calls), 7)
        current = next(j for j in S.jobs(self.root) if j["candidate_hash"] == job["candidate_hash"])
        self.assertEqual(current["status"], "RESULT_READY")
        return current, result

    def test_completed_cost_packaging_source_wait_preserves_result_and_original_research(self):
        job, result = self.complete_cost_result()
        result_path = self.root/"items"/job["item"]/"result.json"
        preserved = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()
                     and ("freeze" in p.parts or "items" in p.parts or "outbox" in p.parts)}
        result_sha = S.file_hash(result_path)
        # The real current packager proves the exact typed error at this edge;
        # no package_fn stand-in can manufacture the result-ready condition.
        with self.assertRaisesRegex(C.OriginalSourceUnavailable, "history_loaded_source_changed"):
            fixture.Pack.package(self.root, job["item"], job["param_id"])
        self.ordinary()
        ran = []
        def ordinary_only(root, row):
            ran.append(row["item"])
            S.update_job(root, row["candidate_hash"], status="FAILED", reason="SYNTHETIC_NO_ENGINE_EXECUTION")
            return 1
        self.assertEqual(Loop.iteration(self.root, guard=lambda _: dict(ok=True), run=ordinary_only), "PROGRESS")
        self.assertEqual(ran, [])
        held = next(j for j in S.jobs(self.root) if j["candidate_hash"] == job["candidate_hash"])
        self.assertEqual(held["status"], "WAIT_HISTORY_BINDING")
        self.assertEqual(held["cost_wait"]["source"], "UNKNOWN")
        self.assertEqual(held["cost_wait"]["operation"], "PACKAGE_EXISTING_RESULT")
        self.assertEqual(held["cost_wait"]["result_sha256"], result_sha)
        self.assertEqual(held["cost_context"], job["cost_context"])
        self.assertEqual(held["cost_rule_slot"], job["cost_rule_slot"])
        # Restoring the old source never turns this completed artifact into
        # an executable reservation. A later explicit packaging recovery owns it.
        with old_history_loaded():
            self.assertIsNone(Loop.ready_job(self.root, [held]))
            # The existing result independently proves this is completed work;
            # losing/corrupting its wait marker must never re-admit a runner.
            for marker in (None, {}, {"operation": "OTHER", "result_sha256": result_sha},
                           {"operation": "PACKAGE_EXISTING_RESULT"}):
                malformed = deepcopy(held)
                malformed["cost_wait"] = marker
                with self.subTest(marker=marker), self.assertRaises(C.FrozenStateError):
                    Loop.ready_job(self.root, [malformed])
            missing = result_path.with_suffix(".preserved-test-original")
            result_path.rename(missing)
            try:
                with self.assertRaises(C.FrozenStateError):
                    Loop.ready_job(self.root, [held])
                # Even loss of both the file and marker cannot erase the real
                # finish_research exit evidence and create a fresh reservation.
                no_marker = deepcopy(held)
                no_marker.pop("cost_wait")
                with self.assertRaises(C.FrozenStateError):
                    Loop.ready_job(self.root, [no_marker])
            finally:
                missing.rename(result_path)
            original = result_path.read_bytes()
            result_path.write_bytes(original+b" ")
            try:
                with self.assertRaisesRegex(C.FrozenStateError, "cost_completed_result_wait_changed"):
                    Loop.ready_job(self.root, [held])
            finally:
                result_path.write_bytes(original)
        self.assertEqual(Loop.iteration(self.root, guard=lambda _: dict(ok=True), run=ordinary_only), "PROGRESS")
        self.assertEqual(ran, ["95"])
        self.assertEqual(S.load(self.root/"state/continuation.json")["historical_research"], self.f.old_history)
        self.assertEqual(S.load(self.root/"state/continuation.json")["cost_application"]["applied"], 0)
        for path, raw in preserved.items():
            self.assertEqual(path.read_bytes(), raw)
        self.assertFalse(list((self.root/"packages").glob("*")))
        self.assertFalse(list((self.root/"outbox").iterdir()))

    def test_recovered_completed_cost_missing_artifact_never_dispatches(self):
        job, result = self.complete_cost_result()
        # Controlled private interruption state: the real runner's COMPLETE
        # file exists, but finish_research metadata was not committed yet.
        with S.lock(self.root/"state/.core-write.lock"):
            state = S.state_locked(self.root)
            interrupted = next(j for j in state["supply"]["jobs"] if j["candidate_hash"] == job["candidate_hash"])
            interrupted.update(status="RESEARCHING")
            interrupted.pop("research_exit", None)
            interrupted.pop("ended_at", None)
            S.save_state(self.root, state)
        recovered = Loop.recover(self.root, interrupted)
        self.assertEqual(recovered["status"], "RESULT_READY")
        self.assertIn("recovered_at", recovered)
        self.assertNotIn("research_exit", recovered)
        self.assertNotIn("ended_at", recovered)
        self.assertEqual(Loop.iteration(self.root, guard=lambda _: dict(ok=True),
            run=lambda *_: self.fail("completed result cannot execute")), "PROGRESS")
        held = next(j for j in S.jobs(self.root) if j["candidate_hash"] == job["candidate_hash"])
        self.assertEqual(held["cost_wait"]["operation"], "PACKAGE_EXISTING_RESULT")
        result_path = self.root/"items"/job["item"]/"result.json"
        original = result_path.read_bytes()
        missing = result_path.with_suffix(".preserved-test-original")
        result_path.rename(missing)
        try:
            no_marker = deepcopy(held)
            no_marker["cost_wait"] = {}
            with old_history_loaded(), self.assertRaises(C.FrozenStateError):
                Loop.ready_job(self.root, [no_marker])
        finally:
            missing.rename(result_path)
        self.assertEqual(result_path.read_bytes(), original)
        self.assertFalse(list((self.root/"packages").glob("*")))
        self.assertFalse(list((self.root/"outbox").iterdir()))

    def test_completed_cost_frozen_context_corruption_is_not_source_wait(self):
        job, result = self.complete_cost_result()
        path = self.root/job["cost_context"]["relative"]/"source.http"
        path.write_bytes(path.read_bytes()+b" ")
        with old_history_loaded(), self.assertRaises(C.FrozenStateError):
            Loop.iteration(self.root, guard=lambda _: dict(ok=True), run=lambda *_: self.fail("no child"))
        current = next(j for j in S.jobs(self.root) if j["candidate_hash"] == job["candidate_hash"])
        self.assertEqual(current["status"], "RESULT_READY")
        self.assertNotEqual(current.get("cost_wait", {}).get("operation"), "PACKAGE_EXISTING_RESULT")

    def test_unsupported_or_missing_oos_history_waits_without_false_identity(self):
        for source in ("class Old:\n def f(self):\n  if True: return 1\n", "class Old:\n label = '旧策略'\n", None):
            with self.subTest(source=source):
                path = self.root / "strategies/qfthin_oldoos.py"
                if source is None:
                    if path.exists(): path.unlink()
                else: path.write_text(source, encoding="utf-8")
                before = (self.root / "state/continuation.json").read_bytes()
                attempted = {("OldOOS", "OOS", self.f.rules["ranges"]["out_of_sample_reserved"])}
                with patch.object(S, "catalogue", return_value=([], self.f.rules, {})), \
                     patch.object(S, "legacy_attempts", return_value=attempted), \
                     patch.object(S, "keep_validation_options", side_effect=AssertionError("unknown history cannot be treated as empty")), \
                     patch.object(I, "current", return_value=None), \
                     patch.object(fixture.HR, "replenish_locked", return_value=[]):
                    self.assertEqual(S.replenish(self.root, include_continuing=False, identity={}), [])
                state = S.load(self.root / "state/continuation.json")
                self.assertEqual(state["oos_semantic_wait"]["source"], "UNKNOWN")
                self.assertEqual(state["action"], "IDLE_FROZEN_RANGE_EXHAUSTED")
                self.assertEqual(state["oos_semantic_wait"]["state"], "WAIT_OOS_SEMANTIC_EVIDENCE")
                self.assertEqual(state["supply"]["jobs"], json.loads(before)["supply"]["jobs"])
                self.assertEqual(state["historical_research"], self.f.old_history)
                if source is not None: self.assertEqual(path.read_text(encoding="utf-8"), source)

    def test_real_loop_oos_wait_keeps_new_utc_input_channel_open(self):
        path = self.root / "strategies/qfthin_oldoos.py"
        path.write_text("class Old:\n def f(self):\n  if True: return 1\n", encoding="utf-8")
        # Complete the original fixed three-market identity fixture; the cost
        # chain alone only needed ETH. These are synthetic local bytes.
        data = Path(self.f.cfg["datadir"])/"futures"
        for name in S.DATA_NAMES:
            if not (data/name).exists():
                S.exclusive(data/name, b"[[1,1]]\n")
        before = S.load(self.root / "state/continuation.json")
        artifacts = {p: p.read_bytes() for p in self.root.rglob("*")
                     if p.is_file() and ("history" in p.parts or "items" in p.parts or "strategies" in p.parts or "data" in p.parts)}
        attempted = {("OldOOS", "OOS", self.f.rules["ranges"]["out_of_sample_reserved"])}
        published = {"state": "PUBLISHED", "input_version": "b"*64}
        with patch.object(S, "catalogue", return_value=([], self.f.rules, {})), \
             patch.object(S, "legacy_attempts", return_value=attempted), \
             patch.object(S, "keep_validation_options", side_effect=AssertionError("unknown is not empty")), \
             patch.object(I, "current", return_value=None), \
             patch.object(I, "advance", return_value=published) as advance, \
             patch.object(fixture.HR, "replenish_locked", return_value=[]), \
             patch.object(Loop, "cost_source_present", return_value=False):
            # Cost's separate known old-source failure belongs to slice2. This
            # exercises the real loop/replenish input scheduling edge only.
            outcome = Loop.iteration(self.root, guard=lambda _: {"ok": True},
                                     run=lambda *_: self.fail("unknown OOS cannot run"))
        self.assertEqual(outcome, "WAIT_FROZEN_RANGE")
        advance.assert_called_once_with(self.root, Loop.PY)
        state = S.load(self.root / "state/continuation.json")
        self.assertEqual(state["input_update_observation"], published)
        self.assertEqual(state["oos_semantic_wait"]["state"], "WAIT_OOS_SEMANTIC_EVIDENCE")
        self.assertEqual(state["oos_semantic_wait"]["source"], "UNKNOWN")
        self.assertEqual(state["action"], "IDLE_FROZEN_RANGE_EXHAUSTED")
        self.assertEqual(state["supply"]["jobs"], before["supply"]["jobs"])
        self.assertEqual(state["historical_research"], before["historical_research"])
        self.assertEqual({p: p.read_bytes() for p in artifacts}, artifacts)
        self.assertFalse(list((self.root / "packages").glob("*")))
        self.assertFalse(list((self.root / "outbox").iterdir()))


if __name__ == "__main__": unittest.main(verbosity=2)
