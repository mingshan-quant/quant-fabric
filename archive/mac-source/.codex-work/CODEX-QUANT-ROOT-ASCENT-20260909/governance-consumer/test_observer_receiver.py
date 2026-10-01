import ast
import copy
import fcntl
import hashlib
import json
import os
import sys
import types
import unittest
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import governance_observer_receiver as receiver
import research_governance_consumer as g
import stage_observer_hook as hook
import test_governance_consumer as fixtures
from test_governance_consumer import HERE, proposal


def native_functions(filename, functions, assignments=(), extra=None):
    """Execute exact inspected native pure/append functions, not handwritten mocks.

    Global registry refresh and protected stores are deliberately not imported.
    Model response and observer candidate are fixtures; these owner APIs are real.
    """
    source = HERE / "owner-source" / filename
    tree = ast.parse(source.read_text())
    body = [node for node in tree.body if
            isinstance(node, ast.FunctionDef) and node.name in functions or
            isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in assignments for t in node.targets)]
    found = {node.name for node in body if isinstance(node, ast.FunctionDef)}
    if found != set(functions):
        raise AssertionError("native source contract changed")
    scope = {"json": json, "hashlib": hashlib, "fcntl": fcntl, "os": os, "Path": Path, "Any": Any,
             **(extra or {})}
    exec(compile(ast.Module(body=body, type_ignores=[]), str(source), "exec"), scope)
    return types.SimpleNamespace(**scope)


class ReceiverTests(unittest.TestCase):
    run_model = fixtures.MainControllerIntegrationTests.run_model
    tick = fixtures.MainControllerIntegrationTests.tick
    consume = fixtures.MainControllerIntegrationTests.consume

    def setUp(self):
        fixtures.MainControllerIntegrationTests.setUp(self)
        self.policy = fixtures.MainControllerIntegrationTests.install_fixture(self)
        self.program = g.read_json(self.root / "04_reports/program.json")
        self.doc = g.development_snapshot(self.root, self.policy)
        self.reply["evidence_citations"] = [self.doc["outcomes"]["carry"]["cashflow_sha256"]]
        native_hash = native_functions("canonical_research_evidence.py", ["stable_hash"]).stable_hash
        self.compiler = native_functions("research_opportunity_compiler.py",
            ["_normalize_dag_value", "normalize_typed_mechanism_dag", "build_typed_identity"],
            ["_COSMETIC_DAG_KEYS"], {"stable_hash": native_hash})
        self.proposer = native_functions("strategy_family_proposer.py", ["append_jsonl"])
        self.owners = {"compiler": self.compiler, "proposer": self.proposer}
        self.policy.update(proposal_receiver="observer_candidate_bridge", proposal_owner_sources={})
        self.policy["program_bindings"][0]["proposal_scope"] = "FROZEN_TRIAL_REFERENCES_ONLY"
        g.atomic(self.root / g.POLICY, self.policy)
        self.candidate = None

    def receive(self, **kwargs):
        return receiver.receive_for_observer(self.root, self.candidate, owners=self.owners,
            controller=self.controller, snapshot_loader=kwargs.get("loader", lambda *a: copy.deepcopy(self.doc)),
            clock=lambda: self.now)

    def propose(self, frozen=False):
        p = proposal()
        if frozen:
            p["experiment_kind"] = "BASELINE"
            p["frozen_trial"] = self.doc["trials"][0]["frozen_trial_ref"]
        self.reply["decision"] = "PROPOSE_DEVELOPMENT"
        self.reply["next_development_proposals"] = [p]

    def rows(self):
        path = self.root / receiver.LEDGER
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def report(self):
        state = g.read_json(self.root / receiver.STATE)
        return g.read_json(self.root / state["latest"]["path"])

    def ready_candidate_fixture(self):
        # Unit fixture: selection is supplied by observer. Actual Main reader is
        # tested separately against authenticated SQLite rows and full cashflow.
        self.doc["status"] = "READY"
        self.candidate = {"candidate": "governed_research_program",
            "planned_task": self.controller.build_task(self.program, {
                "trial": self.program["trials"][0],
                "research_semantic_sha256": self.controller.digest(self.program["trials"][0]["research_identity"])}, self.root)}

    def test_wait_receipt_is_actually_consumed_without_proposal_or_acceptance(self):
        self.tick()
        self.assertEqual(self.receive()["status"], "RECEIVED_AND_SCHEMA_ROUTED")
        report = self.report()
        self.assertEqual(report["review_decision"], "WAIT")
        self.assertEqual(report["canonical_acceptance"], "NOT_GRANTED")
        self.assertEqual(report["reopen_at"], self.consume()["reopen_at"])
        self.assertEqual(self.rows(), [])

    def test_native_compiler_and_existing_proposer_journal_proposed_nonadmitted(self):
        self.propose()
        self.tick()
        self.receive()
        row, = self.rows()
        self.assertEqual(row["proposal_status"], "PROPOSED")
        self.assertEqual(row["admission_status"], "NOT_ADMITTED")
        self.assertEqual(row["scope_result"], "OUTSIDE_FROZEN_SCOPE_NOT_ADMITTED")
        self.assertEqual(len(row["typed_identity"]["mechanism_family_lineage_sha256"]), 64)
        self.assertIn("strategy_family_proposer.append_jsonl", self.report()["actual_calls"])
        self.assertFalse((self.root / "14_ledgers/tasks.jsonl").exists())
        self.assertFalse((self.root / "11_packages").exists())

    def test_exact_frozen_candidate_keeps_same_payload_and_ordinary_ingestion_owner(self):
        self.ready_candidate_fixture()
        self.propose(frozen=True)
        before = copy.deepcopy(self.candidate)
        self.tick()
        self.receive()
        row, = self.rows()
        self.assertEqual(row["scope_result"], "MATCHES_CURRENT_FROZEN_CANDIDATE_NOT_ADMITTED")
        self.assertEqual(row["next_consumer"], "observer_candidate_bridge.pre_emit_and_safe_task_ingestion")
        self.assertEqual(self.candidate, before)
        self.assertFalse(self.report()["task_admitted"])

    def test_completed_budget_cannot_route_even_if_caller_supplies_old_candidate(self):
        self.ready_candidate_fixture()
        self.doc["status"] = "BUDGET_COMPLETE"
        self.propose(frozen=True)
        self.tick()
        self.receive()
        self.assertEqual(self.rows()[0]["scope_result"], "IN_SCOPE_NO_CURRENT_SLOT_NOT_ADMITTED")

    def test_owner_feedback_is_next_automated_review_input_and_does_not_loop(self):
        self.propose()
        self.tick()
        self.receive()
        self.now += timedelta(minutes=10)
        self.tick()
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.calls[-1]["trigger"], "OWNER_FEEDBACK_STATE_CHANGE")
        self.assertTrue(self.calls[-1]["owner_feedback"]["retry_required"])
        self.receive()
        self.assertEqual(self.tick()["status"], "UNCHANGED")
        self.assertEqual(len(self.rows()), 1)

    def test_different_feedback_still_obeys_two_call_limit(self):
        self.propose()
        self.tick()
        self.receive()
        self.reply["next_development_proposals"][0]["typed_mechanism_dag"]["response"] = "new_response"
        self.now += timedelta(minutes=10)
        self.tick()
        self.receive()
        self.assertEqual(self.tick()["status"], "BUDGET_WAIT")
        self.assertEqual(len(self.calls), 2)

    def test_duplicate_receiver_and_restart_are_no_write(self):
        self.propose()
        self.tick()
        self.receive()
        before = (self.root / receiver.STATE).read_bytes()
        self.assertEqual(self.receive()["status"], "ALREADY_CONSUMED")
        self.assertEqual((self.root / receiver.STATE).read_bytes(), before)
        self.assertEqual(len(self.rows()), 1)

    def test_reworded_declaration_deduplicates_across_review_receipts(self):
        self.propose()
        self.tick()
        self.receive()
        self.reply["next_development_proposals"][0]["hypothesis"] += " Reworded."
        self.now += timedelta(hours=12)
        self.tick()
        self.receive()
        self.assertEqual(len(self.rows()), 1)

    def test_crash_after_append_recovers_without_duplicate(self):
        self.propose()
        self.tick()
        original = g.atomic
        def crash(path, value, **kwargs):
            if path.name.startswith("owner-"):
                raise RuntimeError("fixture crash after append")
            return original(path, value, **kwargs)
        with patch.object(g, "atomic", side_effect=crash):
            with self.assertRaises(RuntimeError):
                self.receive()
        self.assertEqual(len(self.rows()), 1)
        self.receive()
        self.assertEqual(len(self.rows()), 1)

    def test_changed_candidate_with_published_pending_report_never_overwrites_or_duplicates(self):
        self.propose()
        self.tick()
        original = g.atomic
        def crash(path, value, **kwargs):
            if path == self.root / receiver.STATE and value.get("latest"):
                raise RuntimeError("fixture crash after report")
            return original(path, value, **kwargs)
        with patch.object(g, "atomic", side_effect=crash):
            with self.assertRaises(RuntimeError):
                self.receive()
        pending = g.read_json(self.root / receiver.STATE)["pending"]
        before = (self.root / pending["path"]).read_bytes()
        self.candidate = {"candidate": "new_unrelated_candidate"}
        self.receive()
        self.assertEqual((self.root / pending["path"]).read_bytes(), before)
        self.assertEqual(len(self.rows()), 1)
        self.assertTrue((self.root / pending["path"]).with_suffix(".stale.json").exists())

    def test_lost_owner_state_fails_closed(self):
        self.propose()
        self.tick()
        self.receive()
        (self.root / receiver.STATE).unlink()
        with self.assertRaisesRegex(ValueError, "owner_state_missing"):
            self.receive()
        self.assertEqual(len(self.rows()), 1)

    def test_changed_input_never_routes_old_review(self):
        self.propose()
        self.tick()
        self.doc["status"] = "WAIT_RESULT_CUSTODY_OR_REPAIR"
        self.assertEqual(self.receive()["status"], "SOURCE_CHANGED_NO_ROUTE")
        self.assertEqual(self.rows(), [])

    def test_source_changes_before_journal_append_fail_closed(self):
        self.propose()
        self.tick()
        count = 0
        def source(*args):
            nonlocal count
            count += 1
            return self.doc if count == 1 else dict(self.doc, status="PROGRAM_EXPIRED")
        self.assertEqual(self.receive(loader=source)["status"], "SOURCE_CHANGED_NO_ROUTE")
        self.assertEqual(self.rows(), [])

    def test_native_owner_change_before_append_is_rejected(self):
        self.propose()
        self.tick()
        def reject():
            raise ValueError("owner_changed")
        self.owners["verify_sources"] = reject
        with self.assertRaisesRegex(ValueError, "owner_changed"):
            self.receive()
        self.assertEqual(self.rows(), [])

    def test_controller_dependency_is_hash_bound(self):
        dependency = next(iter(self.policy["controller_dependencies"]))
        g.atomic(self.root / "10_scripts" / dependency, {"changed": True})
        with self.assertRaisesRegex(ValueError, "dependency_unpinned"):
            g.load_controller(self.root, self.policy)

    def test_feedback_report_tamper_rejected(self):
        self.propose()
        self.tick()
        self.receive()
        state = g.read_json(self.root / receiver.STATE)
        g.atomic(self.root / state["latest"]["path"], {"forged": True})
        with self.assertRaisesRegex(ValueError, "feedback_hash"):
            self.tick()

    def test_false_frozen_reference_is_feedback_not_execution(self):
        self.ready_candidate_fixture()
        self.propose(frozen=True)
        self.reply["next_development_proposals"][0]["frozen_trial"] = dict(
            self.doc["trials"][0]["frozen_trial_ref"], task_payload_sha256="f" * 64)
        self.tick()
        self.receive()
        self.assertEqual(self.rows()[0]["execution_authority_source"], "NONE")


class HookTests(unittest.TestCase):
    def test_patch_has_actual_receiver_call_before_unchanged_candidate_and_ingestion(self):
        before = (HERE / "owner-source/observer_candidate_bridge.py").read_text()
        after = hook.transform(before)
        self.assertEqual(after.replace(hook.REPLACEMENT, hook.ANCHOR), before)
        self.assertLess(after.index("governance_intake = receive_for_observer("),
                        after.index("candidates = [program_candidate] + candidates"))
        self.assertLess(after.index("candidates = [program_candidate] + candidates"),
                        after.index("ingestion = ingest_tasks("))
        tree = ast.parse(after)
        receiver_try = next(node for node in ast.walk(tree) if isinstance(node, ast.Try) and
            any(isinstance(n, ast.ImportFrom) and n.module == "governance_observer_receiver" for n in node.body))
        calls = []
        scope = {"Path": Path, "program_candidate": {"planned_task": {"task_id": "t"}},
                 "record_bridge_event": lambda *a, **kw: calls.append((a, kw))}
        with patch.object(receiver, "receive_for_observer", return_value={"changed": True}) as method:
            exec(compile(ast.Module(body=[receiver_try], type_ignores=[]), "staged_hook", "exec"), scope)
        method.assert_called_once_with(Path("/opt/quant-fabric"), program_candidate=scope["program_candidate"])
        self.assertEqual(calls[0][0][0], "governance_review_received")

    def test_changed_main_anchor_requires_rebase(self):
        with self.assertRaisesRegex(ValueError, "anchor_changed"):
            hook.transform("def main():\n    pass\n")


if __name__ == "__main__":
    unittest.main()
