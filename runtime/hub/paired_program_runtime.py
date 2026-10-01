"""One existing-program reader and bounded original-result maintenance successor.

No task/evidence writer lives here. Observer proposes; existing atomic intake
rechecks canonical history. A maintenance claim never grants economic execution.
"""
from datetime import datetime, timezone
from pathlib import Path
import time

import paired_research_contract as gate


def original_snapshot(task, claim):
    return {**{key: task[key] for key in ("task_id", "task_type", "target_node", "params",
             "require_worker_version", "required_capabilities")},
            **{key: claim[key] for key in ("claim_id", "worker_generation")}}


def recovery_id(task, claim):
    return "paired-custody-" + gate.digest([task["task_id"], claim["claim_id"]])[:40]


def original_context(program, tasks, root):
    history = [t for t in tasks if (t.get("params") or {}).get("research_program_id") == program["program_id"]]
    gate.require(len({t["task_id"] for t in history}) == 1, "original_task_unique")
    latest = history[-1]
    gate.require(latest.get("task_type") == gate.TASK_TYPE and
                 latest["params"].get("research_program_sha256") == gate.digest(program), "original_program_binding")
    gate.require(all(t.get("params") == latest["params"] for t in history), "canonical_task_params_mutated")
    claims = [t for t in history if t.get("claim_id")]
    gate.require(len({t["claim_id"] for t in claims}) == 1, "original_claim_unique")
    claim = claims[0]
    gate.require(all(t.get("worker_generation") == claim["worker_generation"] for t in claims), "original_generation_conflict")
    trial = next(t for t in program["trials"] if t["trial_id"] == latest["params"]["research_program_trial_id"])
    from research_program_controller import validate_program
    claimed_at = gate.timestamp(claim.get("claimed_at") or claim["timestamp"])
    validate_program(program, claimed_at)
    gate.authorize(latest, program, trial, root, valid_at=claimed_at, quality=False)
    return latest, claim, trial


def build_recovery(program, original, claim, root):
    """Current receiver identity can change; original execution identity cannot."""
    gate.require(original.get("status") in gate.TERMINAL, "original_execution_not_terminal")
    path = Path(root) / "11_packages/local-worker-client_windows_v1_manifest.json"
    manifest = gate.parse(gate.read_file(path, root))
    identity = {"version": str(manifest["worker_version"]).lstrip("Vv"),
                "source_hash": manifest["source_hash"], "package_hash": manifest["package_hash"],
                "manifest_identity_hash": gate.digest(manifest)}
    for key in ("source_hash", "package_hash", "manifest_identity_hash"):
        gate.hash_value(identity[key])
    return {"task_id": recovery_id(original, claim), "task_type": gate.RECOVERY_TYPE,
            "target_node": original["target_node"], "require_worker_version": "V" + identity["version"],
            "required_capabilities": [gate.CAPABILITY],
            "params": {"paired_recovery_program_id": program["program_id"],
                "paired_recovery_program_sha256": gate.digest(program),
                "original_task": original_snapshot(original, claim),
                "require_cashflow_worker_identity": identity,
                "research_only": True, "live_forbidden": True, "dry_run_forbidden": True,
                "external_fetch_forbidden": True, "candidate_stage": "discovery",
                "evidence_authority_class": gate.SAMPLE, "independent_mechanism_increment": False,
                "economic_execution_forbidden": True, "automatic_retry": False,
                "timeout_seconds": 180, "max_recoveries": 1,
                "pair": original["params"]["pair"]}}


def validate_recovery(task, root):
    from research_program_controller import load, resolve, file_sha, program_runtime, canonical_program_rows
    gate.require(task.get("task_type") == gate.RECOVERY_TYPE, "recovery_type")
    params = task.get("params") or {}
    registry = load(Path(root) / "09_configs/research_programs_v1.json")
    gate.require(registry.get("schema_version") == "governed_research_program_registry_v1", "recovery_registry_schema")
    matches = []
    for ref in registry.get("programs", []):
        path = resolve(ref["path"], root)
        program = load(path)
        if program.get("program_id") == params.get("paired_recovery_program_id"):
            gate.require(file_sha(path) == ref["sha256"] and
                         gate.digest(program) == params.get("paired_recovery_program_sha256"), "recovery_program_hash")
            matches.append(program)
    gate.require(len(matches) == 1, "recovery_registered_program_required")
    program = matches[0]
    selection, _ = program_runtime(program, root)
    gate.require(selection["status"] == "RESULT_RECOVERY_READY", "recovery_not_currently_admissible")
    rows, _ = canonical_program_rows(program, root)
    original, claim, _ = original_context(program, rows, root)
    expected = build_recovery(program, original, claim, root)
    gate.require(all(task.get(key) == value for key, value in expected.items()), "recovery_contract_mutation")


def authenticated_receipt(row, tasks):
    history = [t for t in tasks if t["task_id"] == row["task_id"]]
    gate.require(bool(history), "receipt_task_unknown")
    latest = history[-1]
    claims = [t for t in history if t.get("claim_id")]
    att = row.get("producer_attestation") or {}
    lineage = att.get("lineage") or {}
    gate.require(att.get("attestation_status") == "VERIFIED" and
                 att.get("runtime_identity_match") is True and
                 att.get("authenticated_scope") == "node_bound" and not att.get("conflicts") and
                 lineage.get("task_id") == latest["task_id"] and
                 len({t["claim_id"] for t in claims}) == 1 and
                 lineage.get("claim_id") == claims[0]["claim_id"], "result_authenticated_claim_binding")
    claim = claims[0]
    gate.require(int(row["kernel_commit_seq"]) > int(claim["_v8_commit_seq"]), "evidence_precedes_execution_claim")
    gate.require(all(t.get("params") == latest.get("params") and
                     t.get("worker_generation") == claim.get("worker_generation") for t in claims), "receipt_history_conflict")
    identity = latest["params"]["require_cashflow_worker_identity"]
    observed = att.get("runtime_identity") or {}
    gate.require(str(observed.get("worker_version", "")).lstrip("Vv") == identity["version"] and
                 all(observed.get(k) == identity[k] for k in ("source_hash", "package_hash", "manifest_identity_hash")),
                 "result_worker_identity_mismatch")
    return latest, claim, att


def consume_recovery(ev, maintenance, receipt_claim, original, original_claim, program, trial, root, deadline):
    gate.require(maintenance["task_id"] == recovery_id(original, original_claim) and
                 maintenance["params"].get("original_task") == original_snapshot(original, original_claim) and
                 maintenance["params"].get("paired_recovery_program_sha256") == gate.digest(program), "recovery_original_contract")
    gate.require(ev.get("schema") == "qf_paired_result_recovery_evidence_v1" and
                 ev.get("original_task_id") == original["task_id"] and
                 ev.get("original_execution_binding") == gate.execution_binding(original, original_claim) and
                 ev.get("execution_binding") == ev.get("original_execution_binding") and
                 ev.get("recovery_claim") == {k: receipt_claim[k] for k in ("task_id", "claim_id", "worker_generation")} and
                 ev.get("economic_execution_performed") is False, "recovery_receipt_binding")
    if ev.get("status_ok") is not True:
        gate.require(ev.get("result_status") == "failed" and ev.get("failure_reason") and not ev.get("paired_result"),
                     "recovery_failure_contract")
        return None
    # This normalized view is never persisted as an original authenticated
    # receipt. Its evidence reference retains BOTH identities separately.
    normalized = dict(ev, schema="qf_paired_execution_evidence_v1",
                      task_id=original["task_id"], task_type=gate.TASK_TYPE,
                      execution_binding=ev["original_execution_binding"])
    return gate.consume(normalized, original, original_claim, program, trial, root,
                        deadline_monotonic=deadline, original_result_recovery=True)


def runtime(program, tasks, received_evidence, root, *, deadline_monotonic=None):
    from research_program_controller import select_trial, load, resolve
    deadline = min(deadline_monotonic or float("inf"), time.monotonic() + 35)
    gate.require(time.monotonic() < deadline, "runtime_deadline")
    trial = program["trials"][0]
    payload = load(resolve(trial["task_payload_path"], root))
    _, execution = gate.contract(payload)
    others = [t for t in tasks if (t.get("params", {}).get("paired_execution_contract") or {}).get("allocation_id") == execution["allocation_id"]
              and t.get("params", {}).get("research_program_id") != program["program_id"]]
    if others:
        return {"status": "ALLOCATION_ALREADY_USED", "automatic_retry": False, "next_consumer": program["review_consumer"]}, {}
    ours = [t for t in tasks if t.get("params", {}).get("research_program_id") == program["program_id"]]
    if not ours:
        selection = select_trial(program, tasks, {}, datetime.now(timezone.utc))
        if selection["status"] == "OBSERVED_IDENTITY_REQUIRES_SUCCESSOR":
            semantic = payload["params"]["research_semantic_sha256"]
            latest_observed = {}
            for task in tasks:
                if task.get("params", {}).get("research_semantic_sha256") == semantic:
                    latest_observed[task["task_id"]] = task
            if any(task.get("status") not in gate.TERMINAL for task in latest_observed.values()):
                return {"status": "WAIT_PRIOR_SEMANTIC_IN_FLIGHT",
                        "next_consumer": program["review_consumer"], "automatic_retry": False}, {}
            # Exposed calibration may reuse semantics only under a new exact
            # allocation and legal REOPEN. Never erase or ignore prior rows.
            gate.authorize(payload, program, trial, root)
            selection = {"status": "READY", "trial": trial,
                         "research_semantic_sha256": semantic}
        return selection, {}
    latest = ours[-1]
    if not any(t.get("claim_id") for t in ours):
        gate.require(not any(row.get("task_id") == latest["task_id"] and
                             row.get("evidence_type") == gate.TASK_TYPE for row in received_evidence),
                     "result_authenticated_claim_binding")
        return gate.select_existing(program, tasks, {}), {}
    original, claim, trial = original_context(program, tasks, root)
    recovery_rows = [t for t in tasks if t.get("params", {}).get("paired_recovery_program_id") == program["program_id"]]
    gate.require(all(t["task_id"] == recovery_id(original, claim) for t in recovery_rows), "multiple_recovery_tasks")
    outcomes, refs, verified = {}, {}, {}
    recovery_failed = False
    for row in received_evidence:
        gate.require(time.monotonic() < deadline, "runtime_deadline")
        is_recovery = row.get("task_id") == recovery_id(original, claim)
        expected_type = gate.RECOVERY_TYPE if is_recovery else gate.TASK_TYPE
        if row.get("task_id") not in {original["task_id"], recovery_id(original, claim)} or row.get("evidence_type") != expected_type:
            continue
        task, received_claim, att = authenticated_receipt(row, tasks)
        gate.require(task.get("task_type") == expected_type, "receipt_task_type")
        name = str(row.get("stored_as", ""))
        gate.require(Path(name).name == name and "/" not in name and "\\" not in name, "evidence_path_scope")
        ep = Path(root) / "03_evidence/inbox" / name
        raw = gate.read_file(ep, root, 16 * 1024 * 1024)
        gate.require(gate.sha(raw) == row.get("content_sha256"), "received_evidence_hash_mismatch")
        ev = gate.parse(raw)
        ev = ev.get("evidence", ev)
        gate.require(ev.get("task_id") == task["task_id"] and ev.get("node_id") == original["target_node"], "result_lineage_mismatch")
        gate.require(ev.get("producer_attestation") is None or ev["producer_attestation"] == att,
                     "producer_attestation_conflicts_with_receiving_side")
        key = (task["task_id"], received_claim["claim_id"], gate.digest(ev))
        if key in verified:
            continue
        if is_recovery:
            gate.require(original.get("status") in gate.TERMINAL, "recovery_before_terminal")
            settled = consume_recovery(ev, task, received_claim, original, claim, program, trial, root, deadline)
            recovery_failed = recovery_failed or settled is None
        else:
            settled = gate.consume(ev, original, claim, program, trial, root, deadline_monotonic=deadline)
        verified[key] = True
        if settled is None:
            continue
        trial_id = trial["trial_id"]
        if trial_id in outcomes:
            gate.require(outcomes[trial_id].get("result_sha256") == settled.get("result_sha256") and
                         outcomes[trial_id]["status"] == settled["status"], "conflicting_result_for_trial")
            continue
        outcomes[trial_id] = settled
        refs[trial_id] = {"path": str(ep), "sha256": row["content_sha256"], "evidence_id": row.get("evidence_id"),
            "kernel_commit_seq": row["kernel_commit_seq"], "committed_at": row.get("kernel_committed_at"),
            "received_at": row.get("received_at") or row.get("timestamp"),
            "task_id": original["task_id"], "claim_id": claim["claim_id"],
            "receipt_task_id": task["task_id"], "receipt_claim_id": received_claim["claim_id"],
            "original_execution_binding": gate.execution_binding(original, claim),
            "research_program_id": program["program_id"], "research_program_trial_id": trial_id, "trial_id": trial_id,
            "development_interpretation": settled}
    selection = gate.select_existing(program, tasks, outcomes)
    if selection["status"] == "BUDGET_COMPLETE_RESULT_CUSTODY_GAP":
        if recovery_rows:
            terminal = recovery_rows[-1].get("status") in gate.TERMINAL
            selection["status"] = "RESULT_RECOVERY_EXHAUSTED" if terminal or recovery_failed else "WAIT_RESULT_RECOVERY"
        else:
            selection.update(status="RESULT_RECOVERY_READY", original_task_id=original["task_id"], original_claim_id=claim["claim_id"])
        selection.update(next_consumer=program["review_consumer"], economic_retry=False)
    return selection, refs
