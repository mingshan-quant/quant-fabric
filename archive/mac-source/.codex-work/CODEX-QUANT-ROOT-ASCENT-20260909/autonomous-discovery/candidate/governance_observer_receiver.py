#!/usr/bin/env python3
"""Observer-owned receipt/proposal intake, never a task or catalog writer.

The current compiler normalizes and identifies declarations. The current
proposer owns the existing proposal ledger append API. Only an EXACT frozen
trial reference can accompany the observer's already-selected program task.
All other declarations receive machine feedback to the bounded Hermes tick.
"""
from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path

import research_governance_consumer as g

STATE = "14_ledgers/research_governance_owner_state.json"
LEDGER = "14_ledgers/strategy_family_proposals.jsonl"
SCHEMA = "observer_governance_receipt_v1"
MAX_REPLAY_BYTES = 16 * 1024 * 1024
OWNER_FILES = {"compiler": "research_opportunity_compiler.py",
               "proposer": "strategy_family_proposer.py"}


def load_owners(root, policy):
    pins = policy.get("proposal_owner_sources") or {}
    owners = {}
    for name, filename in OWNER_FILES.items():
        path = g.scoped(root, "10_scripts/" + filename, ["10_scripts"])
        if g.sha(path) != pins.get(filename):
            raise ValueError("proposal_owner_source_changed:" + filename)
        if name == "compiler" and g.sha(path) != policy["typed_compiler_sha256"]:
            raise ValueError("compiler_review_receiver_revision_conflict")
        owners[name] = g.module_from(path, "governance_owner_" + name)
    return owners


def program_for(root, snapshot):
    registry = g.read_json(root / "09_configs/research_programs_v1.json")
    refs = [ref for ref in registry["programs"] if ref.get("enabled")]
    if len(refs) != 1 or refs[0]["sha256"] != snapshot["program_sha256"]:
        raise ValueError("active_program_changed")
    path = g.scoped(root, refs[0]["path"], ["04_reports", "09_configs", "11_packages"])
    if g.sha(path) != snapshot["program_sha256"]:
        raise ValueError("frozen_program_changed")
    program = g.read_json(path)
    if program["program_id"] != snapshot["program_id"]:
        raise ValueError("program_id_conflict")
    return program


def declaration(root, owners, controller, program, snapshot, proposal, candidate):
    normalized = owners["compiler"].normalize_typed_mechanism_dag(proposal["typed_mechanism_dag"])
    reference = proposal.get("frozen_trial")
    trial = next((t for t in program["trials"] if reference and
                  t["trial_id"] == reference.get("trial_id")), None)
    valid = bool(trial and set(reference) == {
        "trial_id", "task_payload_sha256", "research_identity_sha256"} and
        reference["task_payload_sha256"] == trial["task_payload_sha256"] and
        reference["research_identity_sha256"] == controller.digest(trial["research_identity"]) and
        proposal["experiment_kind"] == trial["experiment_kind"])
    expected = None
    if valid:
        selection = {"trial": trial, "research_semantic_sha256": reference["research_identity_sha256"]}
        selected = snapshot.get("next_selection") or {}
        if selected.get("trial_id") == trial["trial_id"]:
            selection.update({key: selected[key] for key in
                              ("transport_retry_attempt", "retry_evidence_sha256") if key in selected})
        expected = controller.build_task(program, selection, root)
    current = (candidate or {}).get("planned_task")
    matches = bool(expected and current and snapshot["status"] == "READY" and
                   controller.digest(expected) == controller.digest(current))
    # Identity construction is an actual compiler call, but it is NOT its
    # global build_state/propose/materialize path (which includes OOS stages).
    params = (expected or current or {}).get("params") or {}
    asset = str(params.get("pair") or "UNSPECIFIED_DEVELOPMENT_ASSET")
    identity = owners["compiler"].build_typed_identity(
        normalized, asset=asset, thresholds={}, knowledge_cutoff=None,
        cutoff_input_sha256=snapshot["program_sha256"], failure_condition_sha256=None,
        evidence_gap="development_semantic_proposal",
        execution_contract_sha256=params.get("execution_contract_sha256") if valid else None)
    if not valid:
        outcome = "OUTSIDE_FROZEN_SCOPE_NOT_ADMITTED"
    elif not matches:
        outcome = "IN_SCOPE_NO_CURRENT_SLOT_NOT_ADMITTED"
    else:
        outcome = "MATCHES_CURRENT_FROZEN_CANDIDATE_NOT_ADMITTED"
    proposal_id = g.digest({"program_sha256": snapshot["program_sha256"],
                            "typed_dag": normalized, "frozen_trial": reference,
                            "experiment_kind": proposal["experiment_kind"],
                            "parents": sorted(proposal["parent_trial_ids"])})
    return {"proposal_id": proposal_id, "proposal": proposal,
            "typed_declaration": normalized, "typed_identity": identity,
            "identity_authority": "DECLARATION_ONLY_NOT_CANONICAL_EXECUTION_IDENTITY",
            "semantic_review_source": "HERMES_BOUNDED_REVIEW_NOT_INDEPENDENT_ACCEPTANCE",
            "execution_authority_source": "EXACT_PREREGISTERED_TASK_ONLY" if valid else "NONE",
            "dag_execution_equivalence": "NOT_PROVEN_NO_DAG_OR_INPUT_SUBSTITUTION",
            "scope_result": outcome,
            "task_candidate_id": expected.get("task_id") if matches else None,
            "candidate_payload_sha256": g.digest(expected) if matches else None,
            "next_consumer": "observer_candidate_bridge.pre_emit_and_safe_task_ingestion"
                             if matches else "research_governance_consumer.tick",
            "retry_required": not matches}


def ledger_cursor(path):
    if not path.exists():
        return {"offset": 0, "inode": None}
    if path.is_symlink():
        raise ValueError("proposal_ledger_symlink")
    stat = path.stat()
    return {"offset": stat.st_size, "inode": stat.st_ino}


def replay_suffix(root, cursor):
    """Replay only the saved suffix; never rescan protected/global result stores."""
    path = root / LEDGER
    existing = {}
    if path.exists():
        stat = path.stat()
        if (path.is_symlink() or stat.st_size < cursor["offset"] or
                cursor["inode"] is not None and stat.st_ino != cursor["inode"]):
            raise ValueError("proposal_projection_replaced_or_truncated")
        if stat.st_size - cursor["offset"] > MAX_REPLAY_BYTES:
            raise ValueError("proposal_replay_budget_exceeded_fail_closed")
        with path.open("rb") as stream:
            stream.seek(cursor["offset"])
            for line in stream:
                row = json.loads(line)
                if row.get("event") == "strategy_governance_proposal_received":
                    existing[row["proposal_id"]] = row
    elif cursor["offset"]:
        raise ValueError("proposal_projection_missing")
    return existing


def append_unseen(root, rows, cursor, append):
    path = root / LEDGER
    existing = replay_suffix(root, cursor)
    for row in rows:
        if row["proposal_id"] in existing:
            if g.digest(existing[row["proposal_id"]]) != g.digest(row):
                raise ValueError("proposal_idempotency_conflict")
            continue
        append(path, row)
        existing[row["proposal_id"]] = row


def feedback_from(report):
    decisions = report.get("declarations") or []
    # Exclude receipt ids/timestamps so identical rejection feedback is a no-op.
    return {"program_sha256": report["program_sha256"], "input_digest": report["input_digest"],
            "retry_required": any(row["retry_required"] for row in decisions),
            "decisions": [{key: row[key] for key in
                            ("proposal_id", "scope_result", "next_consumer", "task_candidate_id")}
                           for row in decisions],
            "legal_frozen_trial_refs": report["legal_frozen_trial_refs"],
            "instruction": "Use only an exact preregistered frozen trial reference for executable scope. "
                           "Novel declarations remain PROPOSED, never admitted by prose. "
                           "A completed three-task program cannot acquire more execution credit. "
                           "Continue semantic discovery and report required successor scope explicitly."}


def receive_for_observer(root, program_candidate=None, *, owners=None, controller=None,
                         snapshot_loader=g.development_snapshot, clock=g.now_utc):
    """Called synchronously by the existing no-agent observer before admission.

    Does not alter program_candidate. It is already chosen by Main's controller
    and still must pass the unchanged pre-emit/ingestion gates below the hook.
    """
    root = Path(root).resolve()
    import autonomous_development as autonomous
    if autonomous.active(root) and not autonomous.program_busy(root, autonomous.policy(root)):
        # The existing frontend/compiler already consumes the receipt in this
        # observer cycle. Do not run a second frozen-only proposal receiver.
        return {"status": "NATIVE_FRONTEND_OWNS_AUTONOMOUS_RECEIPT", "changed": False}
    policy = g.policy_for(root)
    if policy is None or policy.get("proposal_receiver") != "observer_candidate_bridge":
        return {"status": "RECEIVER_DISABLED", "changed": False}
    consumer_lock = (root / g.STATE).with_suffix(".lock")
    if not consumer_lock.exists():
        return {"status": "NOT_REVIEWED", "changed": False}
    with consumer_lock.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"status": "REVIEW_IN_FLIGHT", "changed": False}
        owners = owners or load_owners(root, policy)
        snapshot = snapshot_loader(root, policy)
        if snapshot is None:
            return {"status": "NO_ACTIVE_PROGRAM", "changed": False}
        try:
            receipt = g.consume_latest(root, program_sha256=snapshot["program_sha256"],
                                       input_digest=g.digest(snapshot))
        except FileNotFoundError:
            return {"status": "NOT_REVIEWED", "changed": False}
        except ValueError:
            return {"status": "SOURCE_CHANGED_NO_ROUTE", "changed": False}
        if receipt["status"] != "REVIEWED":
            return {"status": "NO_VALID_REVIEW", "changed": False}
        path = g.scoped(root, "10_scripts/research_program_controller.py", ["10_scripts"])
        if g.sha(path) != policy["controller_sha256"]:
            raise ValueError("controller_pin_changed")
        controller = controller or g.load_controller(root, policy)
        program = program_for(root, snapshot)
        binding = next(b for b in policy["program_bindings"] if b["program_sha256"] == snapshot["program_sha256"])
        if binding.get("proposal_scope") != "FROZEN_TRIAL_REFERENCES_ONLY":
            return {"status": "PROPOSAL_SCOPE_NOT_PREREGISTERED", "changed": False}
        source_key = g.digest({"receipt": g.digest(receipt), "input": g.digest(snapshot),
                               "policy": policy, "candidate": program_candidate})
        state_path = root / STATE
        if state_path.exists():
            state = g.read_json(state_path)
            if state.get("schema_version") != SCHEMA:
                raise ValueError("owner_state_schema")
        else:
            if any((root / g.REPORTS).glob("*/owner-*.json")) or (root / STATE).with_suffix(".initialized").exists():
                raise ValueError("owner_state_missing_fail_closed")
            state = {"schema_version": SCHEMA, "seen": {}, "pending": None, "latest": None}
            g.atomic(state_path, state)
            g.atomic(state_path.with_suffix(".initialized"), {"schema_version": SCHEMA}, immutable=True)
        if state["latest"] and state["latest"]["source_key"] == source_key:
            report_path = g.scoped(root, state["latest"]["path"], [g.REPORTS])
            if g.sha(report_path) != state["latest"]["sha256"]:
                raise ValueError("owner_receipt_mutated")
            return {"status": "ALREADY_CONSUMED", "changed": False,
                    "receipt_path": str(report_path)}
        if state["pending"] and state["pending"]["source_key"] != source_key:
            # Any previous PROPOSED suffix remains nonadmitted. Never replay stale
            # declarations into a changed program/candidate/source revision.
            abandoned = state["pending"]
            existing = replay_suffix(root, abandoned["cursor"])
            for row in abandoned["rows"]:
                if row["proposal_id"] in existing:
                    if g.digest(existing[row["proposal_id"]]) != g.digest(row):
                        raise ValueError("stale_proposal_idempotency_conflict")
                    state["seen"][row["proposal_id"]] = {"first_receipt": abandoned["path"]}
            stale = dict(abandoned["report"], status="SOURCE_CHANGED_NO_ROUTE")
            stale_path = (root / abandoned["path"]).with_suffix(".stale.json")
            g.atomic(stale_path, stale, immutable=True)
            state["pending"] = None
            g.atomic(state_path, state)
        if not state["pending"]:
            declarations = [declaration(root, owners, controller, program, snapshot, p, program_candidate)
                            for p in receipt["review"]["next_development_proposals"]]
            legal = [{"trial_id": trial["trial_id"], "task_payload_sha256": trial["task_payload_sha256"],
                      "research_identity_sha256": controller.digest(trial["research_identity"])}
                     for trial in program["trials"]]
            report = {"schema_version": SCHEMA, "status": "RECEIVED_AND_SCHEMA_ROUTED",
                      "receiver": "observer_candidate_bridge", "source_key": source_key,
                      "program_id": snapshot["program_id"], "program_sha256": snapshot["program_sha256"],
                      "input_digest": g.digest(snapshot), "review_receipt_sha256": g.digest(receipt),
                      "review_receipt_path": str((root / g.REPORTS / receipt["attempt_id"] / "result_receipt.json").relative_to(root)),
                      "review_decision": receipt["review"]["decision"], "reopen_at": receipt["reopen_at"],
                      "review_scope": receipt["review_scope"],
                      "received_at": clock().isoformat(), "declarations": declarations,
                      "legal_frozen_trial_refs": legal, "canonical_acceptance": "NOT_GRANTED",
                      "economic_promotion": False, "task_admitted": False,
                      "actual_calls": ["research_opportunity_compiler.normalize_typed_mechanism_dag",
                                       "research_opportunity_compiler.build_typed_identity"] if declarations else [],
                      "proposal_ledger_owner": "strategy_family_proposer.append_jsonl"}
            rows = []
            for row in declarations:
                if row["proposal_id"] in state["seen"]:
                    continue
                rows.append({"event": "strategy_governance_proposal_received",
                             "proposal_status": "PROPOSED", "admission_status": "NOT_ADMITTED",
                             "timestamp": report["received_at"], **row,
                             "source_program_sha256": snapshot["program_sha256"],
                             "source_review_receipt_sha256": g.digest(receipt),
                             "research_only": True, "live_forbidden": True, "deploy_forbidden": True,
                             "dry_run_forbidden": True, "independent_mechanism_increment": False})
            report_path = f"{g.REPORTS}/{receipt['attempt_id']}/owner-{source_key}.json"
            if rows:
                report["actual_calls"].append("strategy_family_proposer.append_jsonl")
            state["pending"] = {"source_key": source_key, "report": report, "rows": rows,
                                "path": report_path, "cursor": ledger_cursor(root / LEDGER)}
            g.atomic(state_path, state)
        pending = state["pending"]
        # Recheck source immediately before publishing any proposal. This includes
        # registry hash, authenticated result, controller and frozen scope.
        if snapshot_loader(root, policy) != snapshot or g.read_json(root / g.POLICY) != policy:
            return {"status": "SOURCE_CHANGED_NO_ROUTE", "changed": False}
        if owners.get("verify_sources"):
            owners["verify_sources"]()
        elif all((root / "10_scripts" / name).is_file() for name in OWNER_FILES.values()):
            for filename, expected in policy["proposal_owner_sources"].items():
                if g.sha(root / "10_scripts" / filename) != expected:
                    raise ValueError("owner_changed_during_receive")
        append_unseen(root, pending["rows"], pending["cursor"], owners["proposer"].append_jsonl)
        g.atomic(root / pending["path"], pending["report"], immutable=True)
        for row in pending["rows"]:
            state["seen"][row["proposal_id"]] = {"first_receipt": pending["path"]}
        state["latest"] = {"source_key": source_key, "path": pending["path"],
                           "sha256": g.sha(root / pending["path"]),
                           "feedback": feedback_from(pending["report"])}
        state["pending"] = None
        g.atomic(state_path, state)
        return {"status": "RECEIVED_AND_SCHEMA_ROUTED", "changed": True,
                "receipt_path": str(root / state["latest"]["path"]),
                "proposal_ids": [row["proposal_id"] for row in pending["report"]["declarations"]],
                "task_admitted": False}


def current_feedback(root, snapshot):
    path = Path(root) / STATE
    if not path.exists():
        return None
    state = g.read_json(path)
    latest = state.get("latest") or {}
    feedback = latest.get("feedback")
    if (not feedback or feedback["program_sha256"] != snapshot["program_sha256"] or
            feedback["input_digest"] != g.digest(snapshot) or not feedback.get("retry_required")):
        return None
    report_path = g.scoped(Path(root), latest["path"], [g.REPORTS])
    if g.sha(report_path) != latest["sha256"] or feedback_from(g.read_json(report_path)) != feedback:
        raise ValueError("owner_feedback_hash_mismatch")
    return feedback
