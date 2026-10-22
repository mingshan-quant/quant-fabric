#!/usr/bin/env python3
"""Bounded development programs over the existing task and evidence authorities.

This module proposes tasks. It never writes tasks, accepts economics, or opens a
trading gate. Program branches and artifacts are frozen before observing results.
Independent-mechanism counting is separate from useful development experiments.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
import fcntl
from research_program_recovery import (pre_execution_transport_failure,
                                      economic_execution_identity, retry_task,
                                      pre_execution_local_materialization_failure,
                                      validate_materialization_repair)
from strategy_compatibility import (legacy_indicator_failure, legacy_custody,
                                    prove_intent, V5, V6, V5_SHA, FAILURE_SHA)
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from development_economic_interpretation import (
    cashflow_branch, development_scope, interpretation, validated_cashflow,
    exact_R4_cost_interpretation_view,
)

ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
SCHEMA = "governed_research_program_v1"
REGISTRY = ROOT / "09_configs/research_programs_v1.json"
STATE = ROOT / "14_ledgers/research_program_state.json"
KINDS = {"MECHANISM", "MECHANISM_IMPROVEMENT", "EVALUATOR_CALIBRATION", "REPLICATION", "BASELINE"}
TERMINAL = {"completed", "success", "failed", "partial", "rejected", "cancelled", "expired", "superseded", "archived"}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def timestamp(value):
    result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("timezone_required")
    return result.astimezone(timezone.utc)


def resolve(reference, root=ROOT):
    path = (root / reference).resolve(strict=True)
    path.relative_to(root.resolve())
    if not path.is_file():
        raise ValueError("reference_not_file")
    return path


def validate_program_contract(program):
    if program.get("schema_version") != SCHEMA:
        raise ValueError("program_schema")
    if not program.get("program_id") or not program.get("owner_contract"):
        raise ValueError("program_identity_authority_missing")
    timestamp(program["expires_at"])
    for key in ("research_only", "no_real_funds", "no_automatic_promotion"):
        if program.get(key) is not True:
            raise ValueError("program_boundary:" + key)
    if program.get("sample_class") != "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS":
        raise ValueError("development_sample_class_required")
    budget = program.get("budget") or {}
    trials = program.get("trials") or []
    if not 1 <= int(budget.get("max_executions", 0)) <= 8:
        raise ValueError("execution_budget")
    if not 60 <= int(budget.get("max_task_seconds", 0)) <= 3600:
        raise ValueError("task_time_budget")
    if not 1 <= len(trials) <= 12:
        raise ValueError("trial_count")
    retry = program.get("transport_retry_policy")
    if retry is not None and (not isinstance(retry, dict) or
            retry.get("schema_version") != "pre_execution_transport_retry_v1" or
            type(retry.get("max_retries_per_trial")) is not int or
            not 1 <= retry["max_retries_per_trial"] <= 2 or
            not 60 <= retry.get("cooldown_seconds", 0) <= 3600):
        raise ValueError("transport_retry_policy_invalid")
    predecessors = program.get("engineering_predecessors", [])
    if not isinstance(predecessors, list) or len(predecessors) > 4:
        raise ValueError("engineering_predecessor_limit")
    identities = set()
    names = set()
    for trial in trials:
        if trial["trial_id"] in names:
            raise ValueError("duplicate_trial_id")
        names.add(trial["trial_id"])
        if trial.get("experiment_kind") not in KINDS:
            raise ValueError("experiment_kind")
        identity = trial.get("research_identity") or {}
        required = ("mechanism", "information_source", "intervention", "window", "cost_model")
        if program.get("execution_task_type") == "research_paired_calibration":
            # Paired costs are sealed separately in cost_spec and checked against
            # task/program rates by build_task and the core input validator.
            # Adding a cost_model key here would mutate the sealed semantic SHA.
            required = ("mechanism", "information_source", "intervention", "window")
            cost_model = program.get("cost_model")
            if not isinstance(cost_model, dict):
                raise ValueError("paired_program_cost_model_required")
            for key in ("fee_per_side", "slippage_per_side"):
                value = cost_model.get(key)
                if (type(value) not in (int, float) or value < 0
                        or value != value or value in (float("inf"), -float("inf"))):
                    raise ValueError("paired_program_cost_model_invalid:" + key)
        if any(not identity.get(key) for key in required):
            raise ValueError("semantic_identity_incomplete")
        marker = digest(identity)
        if marker in identities:
            raise ValueError("duplicate_semantic_trial")
        identities.add(marker)
        if trial["experiment_kind"] in {"REPLICATION", "MECHANISM_IMPROVEMENT"}:
            if not trial.get("parent_lineage") or not trial.get("fresh_reason"):
                raise ValueError("reopen_or_replication_provenance_required")
        if trial.get("independent_mechanism_increment") is not False:
            raise ValueError("development_program_cannot_self_claim_independence")
        if any(dep not in names - {trial["trial_id"]} for dep in trial.get("depends_on", [])):
            raise ValueError("dependency_not_earlier_trial")
        when = trial.get("when")
        if when and (when.get("trial_id") not in trial.get("depends_on", []) or
                     when.get("class") not in {"PRICE_RISK_DOMINATES", "COST_OR_CARRY_DOMINATES"}):
            raise ValueError("branch_contract_invalid")
    return program


def validate_program(program, now):
    validate_program_contract(program)
    if timestamp(program["expires_at"]) <= now:
        raise ValueError("program_expired")
    return program


def evidence_outcome(evidence, params=None):
    # The old receiver invokes native recompute_received only for its v1 flag.
    # FT9 has a different D_FT9_kernel/capsule-reference return. Until its
    # original received capsule and claim context are actually wired, do NOT
    # turn a schema-compatible aggregate into an accepted program outcome.
    if isinstance(params, dict) and params.get("freqtrade_version") == "2026.9":
        return None
    return source_candidate_evidence_outcome(evidence, params)


def source_candidate_evidence_outcome(evidence, params=None):
    """Read only this program's development result, never protected outcomes."""
    if evidence.get("status_ok") is not True or not development_scope(params):
        return None
    structured = evidence.get("structured_backtest_result") or {}
    cash = structured.get("trade_cashflow_evidence") or {}
    if (cash.get("status") != "VALID" or cash.get("valid") is not True or
            cash.get("complete") is not True or cash.get("schema") != (
                "cashflow_evidence_v2" if isinstance(params, dict) and params.get("freqtrade_version") == "2026.9"
                else "cashflow_evidence_v1")):
        return None
    if cash.get("canonical_sha256") != digest({key: value for key, value in cash.items() if key != "canonical_sha256"}):
        raise ValueError("cashflow_report_hash_mismatch")
    try:
        validated_cashflow(structured, params)
    except (ValueError, TypeError, KeyError):
        return None
    return cash


def branch_class(cash):
    return cashflow_branch(cash)


def select_trial(program, task_rows, outcomes, now, failures=None):
    """Deterministic state selection, replayed from existing authoritative rows."""
    if program.get("execution_task_type") == "research_paired_calibration":
        from paired_research_contract import select_existing
        existing = select_existing(program, task_rows, outcomes)
        if existing is not None:
            return existing
    validate_program(program, now)
    failures = failures or {}
    predecessor_ids = {p["task_id"] for p in program.get("engineering_predecessors", [])
                       if failures.get(p["task_id"], {}).get("sha256") == p.get("evidence_sha256")}
    latest = {}
    prior_semantics = set()
    program_tasks = {}
    for task in task_rows:
        params = task.get("params") or {}
        if params.get("research_program_id") == program["program_id"]:
            program_tasks[task["task_id"]] = task
            latest[params.get("research_program_trial_id")] = task
        if params.get("research_semantic_sha256") and task["task_id"] not in predecessor_ids:
            prior_semantics.add(params["research_semantic_sha256"])
    if any(str(task.get("status", "")).lower() not in TERMINAL for task in program_tasks.values()):
        return {"status": "WAIT_IN_FLIGHT", "task_ids": sorted(program_tasks)}
    if any((task.get("params") or {}).get("research_program_sha256") != digest(program)
           for task in program_tasks.values()):
        raise ValueError("program_mutation_after_execution")
    incomplete = [tid for tid in latest if tid not in outcomes]
    if incomplete:
        retry = program.get("transport_retry_policy") or {}
        if len(incomplete) == 1 and retry:
            tid = incomplete[0]
            previous = latest[tid]
            failure = failures.get(previous["task_id"])
            attempts = [t for t in program_tasks.values()
                        if t.get("params", {}).get("research_program_trial_id") == tid]
            if (failure and str(previous.get("status", "")).lower() == "failed" and
                    len(attempts) <= retry["max_retries_per_trial"] and
                    len(program_tasks) < program["budget"]["max_executions"]):
                age = (now - timestamp(previous["timestamp"])).total_seconds()
                if age < retry["cooldown_seconds"]:
                    return {"status": "WAIT_TRANSPORT_RETRY_COOLDOWN", "dependencies": incomplete}
                trial = next(t for t in program["trials"] if t["trial_id"] == tid)
                return {"status": "READY", "trial": trial,
                        "research_semantic_sha256": digest(trial["research_identity"]),
                        "transport_retry_attempt": len(attempts),
                        "retry_evidence_sha256": failure["sha256"]}
        return {"status": "WAIT_RESULT_CUSTODY_OR_REPAIR", "dependencies": incomplete,
                "next_consumer": program["review_consumer"]}
    if len(program_tasks) >= program["budget"]["max_executions"]:
        return {"status": "BUDGET_COMPLETE", "next_consumer": program["review_consumer"]}
    for trial in program["trials"]:
        tid = trial["trial_id"]
        if tid in latest:
            continue
        deps = trial.get("depends_on", [])
        missing = [dep for dep in deps if dep not in outcomes]
        if missing:
            return {"status": "WAIT_RESULT_CUSTODY", "dependencies": missing}
        when = trial.get("when")
        if when and outcomes[when["trial_id"]].get("count", {}).get("emitted", 0) == 0:
            return {"status": "WAIT_ZERO_SIGNAL_REVIEW", "next_consumer": program["review_consumer"]}
        if when and branch_class(outcomes[when["trial_id"]]) != when["class"]:
            continue
        semantic = digest(trial["research_identity"])
        if semantic in prior_semantics:
            return {"status": "OBSERVED_IDENTITY_REQUIRES_SUCCESSOR", "trial_id": tid}
        return {"status": "READY", "trial": trial, "research_semantic_sha256": semantic}
    return {"status": "PROGRAM_COMPLETE", "next_consumer": program["review_consumer"]}


def build_task(program, selection, root=ROOT):
    trial = selection["trial"]
    task_path = resolve(trial["task_payload_path"], root)
    if file_sha(task_path) != trial["task_payload_sha256"]:
        raise ValueError("task_payload_hash_mismatch")
    task = load(task_path)
    params = task.get("params") or {}
    paired = task.get("task_type") == "research_paired_calibration"
    if paired != (program.get("execution_task_type") == "research_paired_calibration"):
        raise ValueError("program_execution_task_type_mismatch")
    if task.get("task_type") not in {"freqtrade_min_backtest", "research_paired_calibration"} or task.get("target_node") != "local-01":
        raise ValueError("receiver_contract")
    if params.get("research_only") is not True or (not paired and params.get("require_trade_cashflows") is not True):
        raise ValueError("execution_evidence_contract")
    if params.get("live_forbidden") is not True or params.get("dry_run_forbidden") is not True:
        raise ValueError("execution_scope")
    if params.get("candidate_stage") != "discovery" or params.get("oos_timerange"):
        raise ValueError("protected_outcomes_forbidden")
    if params.get("fee") != program["cost_model"]["fee_per_side"]:
        raise ValueError("fee_contract_mismatch")
    if params.get("slippage_assumption") != program["cost_model"]["slippage_per_side"]:
        raise ValueError("slippage_contract_mismatch")
    if int(params.get("timeout_seconds", 0)) > program["budget"]["max_task_seconds"]:
        raise ValueError("task_budget_mismatch")
    params.update(research_program_id=program["program_id"],
                  research_program_trial_id=trial["trial_id"],
                  research_program_sha256=digest(program),
                  research_semantic_sha256=selection["research_semantic_sha256"],
                  experiment_kind=trial["experiment_kind"],
                  experiment_type="PARAMETER",
                  independent_mechanism_increment=False,
                  evidence_authority_class=program["sample_class"],
                  dedup_key=task["task_id"])
    task["params"] = params
    task["source_metric"] = "governed_research_program"
    if paired:
        params["deploy_forbidden"] = True
        from paired_research_contract import authorize
        authorize(task, program, trial, root)
    if selection.get("transport_retry_attempt"):
        task = retry_task(task, selection["transport_retry_attempt"], selection["retry_evidence_sha256"])
    if 'deterministic_grant' in program:
        from research_deterministic_grant import obj, SCHEMA as GRANT_SCHEMA
        policy = obj(root,program['deterministic_grant'])
        if policy.get('schema_version') != GRANT_SCHEMA:
            raise ValueError('deterministic_program_grant_schema')
        task['params'].update(deterministic_grant=program['deterministic_grant'],
            deterministic_resource_reservation={
                'output_bytes':policy['limits']['max_output_bytes_per_execution'],
                'worker_seconds':task['params']['timeout_seconds'],'model_calls':0})
    return task


def validate_registered_task(task, root=ROOT, *, pending_claim=False):
    """Admission checks a hash-bound program, not an unchecked new task family."""
    if task.get("task_type") == "research_paired_calibration" and 'paired_live_preflight' in (task.get('params') or {}):
        from paired_research_contract import validate_live_preflight_task
        return validate_live_preflight_task(task, root)
    if pending_claim and (task.get("task_type") != "research_paired_calibration" or
                          task.get("status") != "pending" or task.get("claim_id")):
        raise ValueError("paired_pending_claim_required")
    if task.get("task_type") == "research_paired_result_recovery":
        from paired_program_runtime import validate_recovery
        return validate_recovery(task, root)
    params = task.get("params") or {}
    if task.get("task_type") == "research_paired_calibration" and not params.get("research_program_id"):
        raise ValueError("paired_registered_program_required")
    if not params.get("research_program_id") and params.get("generated_by") != SCHEMA:
        return
    registry = load(root / "09_configs/research_programs_v1.json")
    refs = [ref for ref in registry["programs"] if ref.get("enabled")]
    if len(refs) != 1:
        raise ValueError("program_admission_registry_ambiguous")
    path = resolve(refs[0]["path"], root)
    if file_sha(path) != refs[0]["sha256"]:
        raise ValueError("program_admission_hash")
    program = validate_program(load(path), datetime.now(timezone.utc))
    if 'deterministic_grant' in program or 'deterministic_grant' in params:
        from research_deterministic_grant import admission
        admission(root,task)
    if program["program_id"] != params.get("research_program_id"):
        raise ValueError("program_admission_identity")
    trial = next((trial for trial in program["trials"]
                  if trial["trial_id"] == params.get("research_program_trial_id")), None)
    if trial is None:
        raise ValueError("program_trial_unknown")
    selection, _ = program_runtime(program, root)
    if pending_claim:
        # The pending task already spent its admission slot. Recheck its exact
        # frozen contract and current grants, without treating this as a retry.
        if selection.get("status") != "WAIT_IN_FLIGHT" or selection.get("task_ids") != [task["task_id"]]:
            raise ValueError("paired_pending_claim_not_current")
        rows, _ = canonical_program_rows(program, root)
        history = [row for row in rows if row["task_id"] == task["task_id"]]
        if not history or history[-1].get("status") != "pending" or any(row.get("claim_id") for row in history):
            raise ValueError("paired_pending_claim_history")
        selection = {"status": "READY", "trial": trial,
                     "research_semantic_sha256": digest(trial["research_identity"])}
    if selection.get("status") != "READY" or selection["trial"]["trial_id"] != trial["trial_id"]:
        raise ValueError("program_trial_not_currently_admissible:" + selection["status"])
    expected = build_task(program, selection, root)
    observational_keys = {"pre_emit_gate", "research_identity_v7", "mechanism_lineage_id",
                          "artifact_instance_id", "experiment_id", "validation_window_id", "evidence_instance_id"}
    if set(params) - set(expected["params"]) - observational_keys:
        raise ValueError("unfrozen_program_execution_parameters")
    for key, value in expected.items():
        if key == "params":
            for k, v in value.items():
                if k == "strategy_artifact_id" and params.get(k) != v:
                    from hypothesis_execution_gate import stable_id
                    contract_path = resolve(trial["strategy_contract_path"], root)
                    source_path = contract_path.parent / load(contract_path)["artifact_file"]
                    derived = stable_id("strategy", {"strategy_class": params["strategy_class"],
                                        "source_path": str(source_path), "sha256": params["strategy_file_sha256"]})
                    if params.get(k) not in {v, derived}:
                        raise ValueError("program_strategy_registry_identity")
                elif params.get(k) != v:
                    raise ValueError("program_task_parameter_mutation:" + k)
        elif task.get(key) != value:
            raise ValueError("program_task_envelope_mutation:" + key)
    if task.get("task_type") == "research_paired_calibration":
        return
    from safe_task_ingestion import validate_deterministic_validator_metadata_contract
    errors = validate_deterministic_validator_metadata_contract(task)
    if params.get("deterministic_validator_metadata") is None or errors:
        raise ValueError("program_metadata_contract:" + str(errors))
    worker_identity = params.get("require_cashflow_worker_identity") or {}
    version = worker_identity.get("version")
    # Historical envelopes use V; the current frozen publisher uses bare digits.
    # Compare the same exact version, after the full frozen-task check above.
    if (not isinstance(version, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", version) or
            task.get("require_worker_version") not in (version, "V" + version, "v" + version) or
            tuple(int(p) for p in version.split(".")) < (1, 1, 23, 103)):
        raise ValueError("program_cashflow_worker_required")
    if "freqtrade_trade_cashflow_evidence_v1" not in task.get("required_capabilities", []):
        raise ValueError("program_cashflow_capability_required")


@contextmanager
def admission_guard(raw_tasks, root=ROOT):
    program_tasks = [task for task in raw_tasks if isinstance(task, dict) and
                     (task.get("task_type") in {"research_paired_calibration", "research_paired_result_recovery"} or
                      (task.get("params") or {}).get("research_program_id") or
                      (task.get("params") or {}).get("generated_by") == SCHEMA)]
    if not program_tasks:
        yield
        return
    if len({task.get("task_id") for task in program_tasks}) != 1:
        raise ValueError("one_program_trial_per_atomic_admission")
    lock = root / "14_ledgers/.research_program_admission.lock"
    # The materialization path validates resources while admission is held.
    # Take the original claim lock first; never reverse the API T->A order.
    with (root / "14_ledgers/task_claim.lock").open("rb") as claim_lock:
        before = os.fstat(claim_lock.fileno())
        claim_path = root / "14_ledgers/task_claim.lock"
        if (before.st_dev, before.st_ino) != (claim_path.stat().st_dev, claim_path.stat().st_ino):
            raise ValueError("program_admission_claim_lock_identity")
        fcntl.flock(claim_lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        try:
            with lock.open("a") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX)
                yield
        finally:
            after = os.fstat(claim_lock.fileno())
            if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino) or (after.st_dev, after.st_ino) != (claim_path.stat().st_dev, claim_path.stat().st_ino):
                raise ValueError("program_admission_claim_lock_changed")


def registered_contract_paths(root=ROOT):
    registry_path = root / "09_configs/research_programs_v1.json"
    if not registry_path.exists():
        return []
    try:
        registry = load(registry_path)
    except (OSError, ValueError):
        return []
    paths = []
    for ref in registry.get("programs", []):
        if not ref.get("enabled"):
            continue
        try:
            path = resolve(ref["path"], root)
            if file_sha(path) != ref["sha256"]:
                continue
            program = validate_program(load(path), datetime.now(timezone.utc))
            for trial in program["trials"]:
                contract = resolve(trial["strategy_contract_path"], root)
                if file_sha(contract) == trial["strategy_contract_sha256"]:
                    paths.append(contract)
        except (OSError, ValueError, KeyError):
            # Unloadable program artifacts fail their own pre-emit gate. The
            # observer records the error; unrelated research stays available.
            continue
    return paths


def canonical_program_rows(program, root=ROOT, *, deadline_monotonic=None):
    """Read the existing canonical outbox, not a second experiment ledger."""
    from paired_research_contract import deadline_check
    database = root / "14_ledgers/v8_canonical_core.sqlite3"
    deadline = min(float("inf") if deadline_monotonic is None else deadline_monotonic,
                   time.monotonic() + 12)
    connection = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True,
                                 timeout=min(5, deadline_check(deadline)))
    connection.set_progress_handler(lambda: int(time.monotonic() >= deadline), 10000)
    try:
        # Parent history, probe lineage and evidence share one read-only snapshot.
        connection.execute("BEGIN")
        semantics = [digest(trial["research_identity"]) for trial in program["trials"]]
        placeholders = ",".join("?" for _ in semantics)
        allocation_sql, allocation_values = "", ()
        if program.get("execution_task_type") == "research_paired_calibration":
            trial = program["trials"][0]
            payload = resolve(trial["task_payload_path"], root)
            if file_sha(payload) != trial["task_payload_sha256"]:
                raise ValueError("task_payload_hash_mismatch")
            from paired_research_contract import contract
            _, execution = contract(load(payload))
            allocation_sql = (" OR json_extract(payload_json,'$.params.paired_execution_contract.allocation_id')=?"
                              " OR json_extract(payload_json,'$.params.paired_recovery_program_id')=?")
            allocation_values = (execution["allocation_id"], program["program_id"])
        tasks = []
        deadline_check(deadline)
        raw_rows = list(connection.execute(
            "SELECT payload_json,commit_seq FROM outbox NOT INDEXED WHERE ledger_path=? AND "
            "(json_extract(payload_json,'$.params.research_program_id')=? OR "
            f"json_extract(payload_json,'$.params.research_semantic_sha256') IN ({placeholders}){allocation_sql}) "
            "ORDER BY commit_seq, ordinal LIMIT 1001",
            (str(root / "14_ledgers/tasks.jsonl"), program["program_id"], *semantics, *allocation_values)))
        deadline_check(deadline)
        if len(raw_rows) > 1000:
            raise ValueError("program_history_budget_exceeded")
        for payload, seq in raw_rows:
            deadline_check(deadline)
            task = json.loads(payload)
            if 'paired_live_preflight' in (task.get('params') or {}):
                # A canonical non-economic quality probe is not an allocation
                # attempt. Validate its lineage before excluding it from P&L.
                from paired_research_contract import validate_live_preflight_task
                validate_live_preflight_task(task, root, historical=True,
                                            deadline_monotonic=deadline, connection=connection)
                continue
            if '_v8_commit_seq' in task and task['_v8_commit_seq'] != seq:
                raise ValueError('canonical_task_sequence_contradiction')
            task['_v8_commit_seq'] = seq
            tasks.append(task)
        if len(tasks) > 1000:
            raise ValueError("program_history_budget_exceeded")
        task_ids = sorted({task["task_id"] for task in tasks})
        if not task_ids:
            deadline_check(deadline)
            return tasks, []
        placeholders = ",".join("?" for _ in task_ids)
        evidence = []
        for payload, seq, committed_at in connection.execute(
            "SELECT o.payload_json,o.commit_seq,c.created_at FROM outbox o NOT INDEXED LEFT JOIN commits c ON c.commit_seq=o.commit_seq WHERE o.ledger_path=? AND "
            f"json_extract(payload_json,'$.task_id') IN ({placeholders}) "
            "ORDER BY o.commit_seq,o.ordinal LIMIT 1001",
            (str(root / "14_ledgers/evidence_index.jsonl"), *task_ids)):
            deadline_check(deadline)
            row = json.loads(payload)
            row["kernel_commit_seq"] = seq
            row["kernel_committed_at"] = committed_at
            evidence.append(row)
        if len(evidence) > 1000:
            raise ValueError("program_evidence_budget_exceeded")
        # New v2 only: final namespace custody is bound by the original generic
        # TaskResult acceptance, in this same existing read-only transaction.
        owned_ids=sorted({task['task_id']for task in tasks if
            ((task.get('params')or{}).get('source_revision')or{}).get('schema')==
                'r19_owned_worker_leaf_execution_contract_v2'})
        if owned_ids:
            marks=','.join('?'for _ in owned_ids);results={task_id:[]for task_id in owned_ids}
            for payload,seq,committed_at in connection.execute(
                'SELECT o.payload_json,o.commit_seq,c.created_at FROM outbox o NOT INDEXED '
                'LEFT JOIN commits c ON c.commit_seq=o.commit_seq WHERE o.ledger_path=? AND '
                f"json_extract(payload_json,'$.task_id') IN ({marks}) "
                'ORDER BY o.commit_seq,o.ordinal LIMIT 1001',
                (str(root/'14_ledgers/results.jsonl'),*owned_ids)):
                deadline_check(deadline)
                if sum(map(len,results.values()))>=1000 or len(payload.encode('utf-8'))>65536:
                    raise ValueError('owned_final_result_snapshot_budget_exceeded')
                record=json.loads(payload)
                if any(k in record for k in ('kernel_commit_seq','kernel_committed_at')):
                    raise ValueError('owned_result_reserved_projection_field')
                record['kernel_commit_seq']=seq;record['kernel_committed_at']=committed_at
                results[record['task_id']].append(record)
            latest={task['task_id']:task for task in tasks if task['task_id']in results}
            for row in evidence:
                if row.get('task_id')in results:
                    if '_owned_final_result_context'in row:
                        raise ValueError('owned_result_reserved_snapshot_field')
                    row['_owned_final_result_context']={'schema':'original_canonical_owned_final_result_snapshot_v2',
                        'results':results[row['task_id']],'latest_task':latest[row['task_id']],
                        'accepted_task_projections':[t for t in tasks if t['task_id']==row['task_id'] and
                            t.get('result_id')and t.get('result_details_hash')]}
        deadline_check(deadline)
        return tasks, evidence
    finally:
        connection.close()


def compatibility_parent(program, root=ROOT):
    policy = program.get("strategy_compatibility_policy")
    if policy is None:
        return None
    if (program["program_id"] != V6 or policy.get("schema") != "utc_ns_two_assignments_only_v1"
            or policy.get("maximum_compatibility_successors") != 1
            or policy.get("legacy_failure_sha256") != FAILURE_SHA
            or policy.get("parent_program_sha256") != V5_SHA):
        raise ValueError("strategy_compatibility_policy_not_proven")
    path = resolve("11_packages/research_programs/" + V5 + "/program.json", root)
    if file_sha(path) != V5_SHA:
        raise ValueError("compatibility_parent_mutated")
    parent = load(path)
    if program["budget"] != parent["budget"] or program["cost_model"] != parent["cost_model"]:
        raise ValueError("compatibility_economic_rules_changed")
    if len(program["trials"]) != len(parent["trials"]):
        raise ValueError("compatibility_trial_set_changed")
    for trial, old in zip(program["trials"], parent["trials"]):
        expected = dict(old)
        for key in ("task_payload_path", "task_payload_sha256", "strategy_contract_path", "strategy_contract_sha256"):
            expected[key] = trial[key]
        if expected != trial:
            raise ValueError("compatibility_trial_intent_changed")
        payloads = []
        contracts = []
        for item in (old, trial):
            task_path = resolve(item["task_payload_path"], root)
            contract_path = resolve(item["strategy_contract_path"], root)
            if file_sha(task_path) != item["task_payload_sha256"] or file_sha(contract_path) != item["strategy_contract_sha256"]:
                raise ValueError("compatibility_frozen_binding_changed")
            payloads.append(load(task_path))
            contracts.append(load(contract_path))
        prove_intent(*payloads, *contracts)
    return parent


def program_runtime(program, root=ROOT, *, deadline_monotonic=None):
    return _program_runtime(program, root, deadline_monotonic=deadline_monotonic)


def observed_program_evidence(program, root=ROOT, *, deadline_monotonic=None):
    """Verified development observations, never current execution permission."""
    validate_program_contract(program)
    if program.get("execution_task_type") == "research_paired_calibration":
        raise ValueError("observed_dsl_evidence_requires_non_paired_program")
    return _program_runtime(program, root, deadline_monotonic=deadline_monotonic,
                            evidence_only=True)[1]



def owned_received_identity_view(ev, row, params, claim, reference, root):
    """Hub-derived join after original recompute, never Worker metadata/authority.

    Only _program_runtime calls this with its fresh original recompute return.
    Held files/range do not claim that the legacy input ZIP was materialized.
    """
    from qf_ft9_received_cost_r1 import cost, read_received, sha, digest as received_digest, MAX_CAPSULE
    def need(ok, code):
        if not ok:
            raise ValueError('owned_received_identity:' + code)
    def valid_sha(value):
        return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None
    revision = params.get('source_revision')
    parent = ev.get('D_FT9_kernel')
    need(type(revision) is dict and
         revision.get('schema') == 'r19_owned_worker_leaf_execution_contract_v2' and
         params.get('freqtrade_version') == '2026.9' and ev.get('schema') == 'typed_FT9_received_result_v1' and
         ev.get('status_ok') is True and type(parent) is dict and
         parent.get('parent_execution_contract') == 'owned-worker-job-fixed-leaf-v2',
         'EXPLICIT_OWNED_RESULT')
    receipt = parent.get('owned_leaf_process')
    need(type(receipt) is dict and type(reference) is dict and reference.get('hub_recomputed') is True and
         all(reference.get(k) == claim.get(k) for k in ('claim_id', 'worker_generation')) and
         all(receipt.get(k) == claim.get(k) for k in ('task_id', 'claim_id', 'worker_generation')) and
         receipt.get('params_sha256') == received_digest(params), 'SAME_RECOMPUTED_CLAIM')
    resource = reference.get('owned_leaf_resource_join')
    final = reference.get('owned_leaf_final_result_join')
    need(type(resource) is dict and resource.get('schema') == 'owned_leaf_received_resource_join_v2' and
         all(resource.get(k) == claim.get(k) for k in ('task_id', 'claim_id', 'worker_generation')) and
         resource.get('process_ref_sha256') == received_digest(receipt) and
         type(final) is dict and final.get('generic_result_accepted') is True and
         final.get('semantic_cost_consumed') is False and
         valid_sha(final.get('details_hash')) and valid_sha(final.get('final_owned_manifest_sha256')),
         'ORIGINAL_RESOURCE_AND_FINAL_RESULT_JOIN')
    results = (row.get('_owned_final_result_context') or {}).get('results')
    need(type(results) is list, 'ORIGINAL_FINAL_CONTEXT')
    committed = [r for r in results if type(r) is dict and
                 (r.get('producer_attestation') or {}).get('lineage', {}).get('claim_id') == claim['claim_id']]
    need(len(committed) == 1 and committed[0].get('result_id') == final.get('result_id') and
         committed[0].get('details_hash') == final['details_hash'] and
         type(final.get('kernel_commit_seq')) is int and
         committed[0].get('kernel_commit_seq') == final['kernel_commit_seq'] and
         type(row.get('kernel_commit_seq')) is int and row['kernel_commit_seq'] < final['kernel_commit_seq'],
         'SAME_CANONICAL_FINAL_COMMIT')
    inputs = receipt.get('input_custody')
    ranges = receipt.get('range_qualification')
    need(type(inputs) is dict and type(ranges) is dict and
         inputs.get('status') == 'HELD_NOT_RUNTIME_ACCEPTED' and
         type(inputs.get('input_manifest_ref')) is dict and
         type(inputs.get('records')) is list and len(inputs['records']) == 3 and
         ranges.get('schema') == 'owned_leaf_held_input_range_qualification_v2' and
         type(ranges.get('records')) is list and len(ranges['records']) == 3,
         'ORIGINAL_VERIFIED_INPUT_AND_RANGE_RECEIPTS')
    pointer = parent.get('received_capsule')
    sources = reference.get('sources')
    need(type(pointer) is dict and set(pointer) == {'bytes', 'sha256'} and
         type(pointer['bytes']) is int and 0 < pointer['bytes'] <= MAX_CAPSULE and valid_sha(pointer['sha256']) and
         type(sources) is list and 1 <= len(sources) <= 4, 'ORIGINAL_CAPSULE_SOURCES')
    for item in sources:
        need(type(item) is dict and set(item) == {'evidence_id', 'kernel_commit_seq',
             'stored_as', 'content_sha256', 'size_bytes'} and
             item.get('content_sha256') == pointer['sha256'] and item.get('size_bytes') == pointer['bytes'] and
             type(item.get('kernel_commit_seq')) is int and type(claim.get('_v8_commit_seq')) is int and
             0 < claim['_v8_commit_seq'] < item['kernel_commit_seq'] < row['kernel_commit_seq'],
             'SAME_AUTHENTICATED_CAPSULE_RECEIPT')
    raw = read_received(root, sources[0], MAX_CAPSULE)
    need(len(raw) == pointer['bytes'] and sha(raw) == pointer['sha256'], 'SAME_CAPSULE_BYTES')
    capsule, _ = cost()
    source, parts = capsule.read_capsule(raw)
    need(source['context'] == parent.get('source_context') and
         all(source['context'].get(k) == claim.get(k) for k in ('task_id', 'claim_id', 'worker_generation')) and
         source['context'].get('params_sha256') == received_digest(params) and
         source['execution_window_seconds'] == parent.get('capture_identity', {}).get('execution_window_seconds'),
         'SAME_CAPSULE_CONTEXT_AND_WINDOW')
    audit_raw = parts['runtime_audit.json']
    audit = capsule.audit_object(capsule.decode(audit_raw, capsule.PART_LIMITS['runtime_audit.json']))
    expected = params.get('deterministic_validator_metadata')
    need(type(expected) is dict and audit['bundle_sha256'] == expected.get('bundle_sha256') and
         audit['contract_sha256'] == expected.get('execution_contract_sha256') == params.get('execution_contract_sha256') and
         audit['freqtrade_version'] == expected.get('freqtrade_version_expected'), 'ACTUAL_AUDIT_CONTRACT')
    installed = timestamp(audit['installed_at'])
    window = source['execution_window_seconds']
    need(window[0] <= installed.timestamp() <= window[1], 'ACTUAL_AUDIT_EXECUTION_WINDOW')
    return {
        'schema': 'hub_verified_owned_input_metadata_join_v1',
        'origin': 'ORIGINAL_HUB_RECEIVED_CAPSULE_AND_OWNED_RECEIPT_RECOMPUTATION',
        'task_id': claim['task_id'], 'claim_id': claim['claim_id'],
        'worker_generation': claim['worker_generation'],
        'canonical_params_sha256': received_digest(params),
        'received_document_sha256': row['content_sha256'],
        'received_document_evidence_id': row['evidence_id'],
        'received_document_commit_seq': row['kernel_commit_seq'],
        'capsule_sha256': pointer['sha256'],
        'capsule_evidence_id': sources[0]['evidence_id'],
        'capsule_commit_seq': sources[0]['kernel_commit_seq'],
        'process_ref_sha256': resource['process_ref_sha256'],
        'input_manifest_ref': dict(inputs['input_manifest_ref']),
        'input_custody_sha256': received_digest(inputs),
        'range_qualification_sha256': received_digest(ranges),
        'expected_research_input_contract_sha256': received_digest(params['research_input_artifact']),
        'expected_validator_contract_sha256': received_digest(expected),
        'runtime_audit_sha256': sha(audit_raw), 'runtime_audit_bytes': len(audit_raw),
        'runtime_audit_installed_at': audit['installed_at'],
        'execution_contract_sha256': audit['contract_sha256'],
        'final_result_id': final['result_id'], 'final_result_commit_seq': final['kernel_commit_seq'],
        'legacy_input_bundle_materialized': False,
        'input_scope': 'ORIGINAL_OWNED_HELD_FILES_AND_ACTUAL_RANGE',
        'metadata_scope': 'RECEIVED_OFFLINE_AUDIT_ASSOCIATION_NOT_MAPPED_BINARY_ATTESTATION',
        'formal_acceptance': False, 'economic_promotion': False, 'execution_eligible': False,
    }


def _program_runtime(program, root=ROOT, *, deadline_monotonic=None, evidence_only=False):
    tasks, received_evidence = canonical_program_rows(program, root, deadline_monotonic=deadline_monotonic)
    paired_program = program.get("execution_task_type") == "research_paired_calibration"
    if paired_program:
        from paired_program_runtime import runtime
        return runtime(program, tasks, received_evidence, root, deadline_monotonic=deadline_monotonic)
    compat_parent = compatibility_parent(program, root)
    registered = {trial['trial_id'] for trial in program['trials']}
    for task in tasks:
        params = task.get('params') or {}
        if params.get('research_program_id') == program['program_id']:
            if params.get('research_program_sha256') != digest(program):
                raise ValueError('program_mutation_after_execution')
            if params.get('research_program_trial_id') not in registered:
                raise ValueError('unregistered_program_trial')
    predecessor_map = {p["task_id"]: p for p in program.get("engineering_predecessors", [])}
    task_params = {task["task_id"]: task.get("params") or {} for task in tasks}
    task_ids = {task["task_id"]: (task.get("params") or {}).get("research_program_trial_id")
                for task in tasks if ((task.get("params") or {}).get("research_program_id") == program["program_id"]
                                     or task["task_id"] in predecessor_map)}
    outcomes, evidence_refs, failures = {}, {}, {}
    recovered_cache = {}
    for row in received_evidence:
        expected_type = "freqtrade_min_backtest"
        if row.get("task_id") not in task_ids or row.get("evidence_type") != expected_type:
            continue
        params = task_params[row["task_id"]]
        if not development_scope(params):
            raise ValueError("program_result_not_development_scope")
        inbox = root / "03_evidence/inbox"
        stored_as = str(row["stored_as"])
        if Path(stored_as).name != stored_as or "/" in stored_as or "\\" in stored_as:
            raise ValueError("evidence_path_scope")
        ep = resolve(stored_as, inbox)
        ft9_received = params.get('freqtrade_version') == '2026.9'
        def received_file_bytes():
            if ft9_received:
                from qf_ft9_received_cost_r1 import read_received, MAX_DOCUMENT
                return read_received(root, row, MAX_DOCUMENT)
            return ep.read_bytes()
        def received_file_sha():
            if ft9_received:
                from qf_ft9_received_cost_r1 import read_received, sha, MAX_DOCUMENT
                return sha(read_received(root, row, MAX_DOCUMENT))
            return file_sha(ep)
        if received_file_sha() != row.get("content_sha256"):
            raise ValueError("received_evidence_hash_mismatch")
        if ft9_received:
            from qf_ft9_received_cost_r1 import read_received, cost, MAX_DOCUMENT
            capsule, _ = cost()
            ev = capsule.decode(read_received(root, row, MAX_DOCUMENT), MAX_DOCUMENT)
        else:
            ev = load(ep)
            ev = ev.get("evidence", ev)
        if ev.get("task_id") != row["task_id"] or ev.get("node_id") != "local-01":
            raise ValueError("result_lineage_mismatch")
        task_history = [task for task in tasks if task["task_id"] == row["task_id"]]
        claims = [task for task in task_history if task.get("claim_id")]
        latest = task_history[-1]
        params = latest["params"]
        attestation = row.get("producer_attestation") or {}
        claim_id = (attestation.get("lineage") or {}).get("claim_id")
        if (attestation.get("attestation_status") != "VERIFIED" or
                attestation.get("runtime_identity_match") is not True or
                attestation.get("authenticated_scope") != "node_bound" or
                attestation.get("conflicts") or
                (attestation.get("lineage") or {}).get("task_id") != row["task_id"] or
                not claim_id or not any(task.get("claim_id") == claim_id for task in claims)):
            raise ValueError("result_authenticated_claim_binding")
        claim = next(task for task in claims if task["claim_id"] == claim_id)
        if int(row["kernel_commit_seq"]) <= int(claim.get("_v8_commit_seq", 0)):
            raise ValueError("evidence_precedes_execution_claim")
        if ft9_received and 'typed_R4_execution' in params:
            # Original canonical claim/evidence and complete receipt custody.
            from qf_ft9_received_cost_r1 import authenticate
            authenticate(row, claim, params)
        else:
            runtime = attestation.get("runtime_identity") or {}
            if runtime.get("worker_version", "").lstrip("Vv") != params["require_cashflow_worker_identity"]["version"]:
                raise ValueError("result_worker_version_mismatch")
            for key in ("package_hash", "source_hash", "manifest_identity_hash"):
                if runtime.get(key) != params["require_cashflow_worker_identity"][key]:
                    raise ValueError("result_worker_identity_mismatch:" + key)
        predecessor = predecessor_map.get(row['task_id']) or {}
        if predecessor.get('reason') == 'pre_execution_local_materialization_repair':
            if (not pre_execution_local_materialization_failure(ev)
                    or received_file_sha() != predecessor.get('evidence_sha256')):
                raise ValueError('engineering_predecessor_exposed_or_unproven_failure')
            if row['task_id'] in failures and failures[row['task_id']].get('claim_id') != claim_id:
                raise ValueError('engineering_predecessor_conflicting_claim')
        if pre_execution_transport_failure(ev):
            failed_artifact = ev["research_input_artifact"]
            if any(failed_artifact.get(k) != params["research_input_artifact"].get(k)
                   for k in ("artifact_id", "artifact_version", "bundle_sha256", "manifest_sha256")):
                raise ValueError("failed_transport_artifact_identity")
            failures[row["task_id"]] = {"sha256": received_file_sha(), "path": str(ep),
                                        "kernel_commit_seq": row["kernel_commit_seq"],
                                        "reason": "pre_execution_transport_repair"}
        elif row['task_id'] in predecessor_map and pre_execution_local_materialization_failure(ev):
            failed_artifact = ev['research_input_artifact']
            if any(failed_artifact.get(k) != params['research_input_artifact'].get(k)
                   for k in ('artifact_id', 'artifact_version', 'bundle_sha256', 'manifest_sha256')):
                raise ValueError('failed_local_materialization_artifact_identity')
            failures[row['task_id']] = {'sha256': received_file_sha(), 'path': str(ep),
                                       'kernel_commit_seq': row['kernel_commit_seq'],
                                       'claim_id': claim_id,
                                       'reason': 'pre_execution_local_materialization_repair'}
        elif compat_parent is not None and legacy_indicator_failure(received_file_bytes()):
            related = [r for r in received_evidence if r.get("task_id") in predecessor_map
                       and r.get("evidence_type") == "freqtrade_min_backtest"]
            legacy_custody(received_file_bytes(), row, claim, latest, related, history_complete=True)
            failures[row["task_id"]] = {"sha256": received_file_sha(), "path": str(ep),
                                        "kernel_commit_seq": row["kernel_commit_seq"],
                                        "reason": "exact_legacy_indicator_timeunit_compatibility"}
        if row["task_id"] in predecessor_map:
            if row["task_id"] not in failures:
                raise ValueError("engineering_predecessor_exposed_or_unproven_failure")
            continue
        revision=params.get('source_revision')or{}
        if revision.get('schema')=='r19_owned_worker_leaf_execution_contract_v2' and ev.get('status_ok')is True:
            from qf_owned_leaf_received_v2 import commit_ready
            if not commit_ready(row,claim):
                return ({'status':'WAIT_RESULT_CUSTODY','dependencies':[row['task_id']],
                    'reason':'owned_leaf_original_TaskResult_not_yet_canonically_accepted'},evidence_refs)
        ft9_native_reference = None
        owned_identity = None
        if params.get('freqtrade_version') == '2026.9' and ev.get('status_ok') is True:
            from qf_ft9_received_cost_r1 import recompute_received as recompute_ft9_received
            ft9_native_reference = recompute_ft9_received(ev, row, received_evidence, params, claim, root)
            if revision.get('schema') == 'r19_owned_worker_leaf_execution_contract_v2':
                owned_identity = owned_received_identity_view(ev, row, params, claim, ft9_native_reference, root)
            ev = dict(ev, structured_backtest_result=ft9_native_reference.pop('structured'))
            cash = source_candidate_evidence_outcome(ev, params)
            if cash is None:
                raise ValueError('FT9_received_cost_not_development_candidate')
        else:
            cash = evidence_outcome(ev, params)
        if cash is None:
            # A fully authenticated, reviewed single-trial failure needs no
            # source-recovery attempt before its unchanged terminal gate.
            if (not evidence_only and compat_parent is None and not predecessor_map
                    and len(program['trials']) == 1
                    and type(program['budget']['max_executions']) is int
                    and program['budget']['max_executions'] == 1
                    and len({t['task_id'] for t in tasks
                             if (t.get('params') or {}).get('research_program_id') == program['program_id']}) == 1
                    and sum(r.get('task_id') in task_ids and r.get('evidence_type') == expected_type
                            for r in received_evidence) == 1):
                if params.get('fee') != program['cost_model']['fee_per_side']:
                    raise ValueError('reviewed_terminal_fee_contract_mismatch')
                if params.get('slippage_assumption') != program['cost_model']['slippage_per_side']:
                    raise ValueError('reviewed_terminal_slippage_contract_mismatch')
                from research_program_review import reviewed_termination
                reviewed = reviewed_termination(root, program, tasks, outcomes,
                                                 received_evidence=received_evidence)
                if reviewed is not None:
                    value, reference = reviewed
                    return ({'status': 'BUDGET_COMPLETE', 'review_disposition': reference,
                             'review_settled_trials': sorted(c['trial_id'] for c in value['covered_trials']),
                             'next_consumer': program['review_consumer'],
                             'no_refund_or_automatic_budget_refill': True}, evidence_refs)
            from normal_run_recovered_consumer import eligible, recovered_outcome
            if eligible(latest, ev):
                recovery_key = (row['task_id'], row['content_sha256'])
                if recovery_key not in recovered_cache:
                    if len(recovered_cache) >= 8:
                        raise ValueError('normal_recovery_projection_budget_exceeded')
                    recovered_cache[recovery_key] = recovered_outcome(
                        program, latest, row, ev, root, deadline_monotonic=deadline_monotonic)
                recovered = recovered_cache[recovery_key]
                if recovered is not None:
                    cash, reference = recovered
                    trial_id = task_ids[row['task_id']]
                    if trial_id in outcomes and digest(outcomes[trial_id]) != digest(cash):
                        raise ValueError('recovered_cashflow_conflicts_with_original_result')
                    branch_class(cash)
                    outcomes[trial_id] = cash
                    evidence_refs.setdefault(trial_id, reference)
                    continue
        if cash is not None:
            if cash.get("strategy") != params["strategy_class"] or cash.get("contract_sha256") != digest(exact_R4_cost_interpretation_view(params)["cashflow_evidence_contract"]):
                raise ValueError("cashflow_strategy_cost_identity")
            if owned_identity is None:
                artifact = ev.get("research_input_artifact") or {}
                expected_artifact = params["research_input_artifact"]
                if artifact.get("ok") is not True or artifact.get("research_identity") != expected_artifact["research_identity"]:
                    raise ValueError("result_research_input_identity")
                for key in ("artifact_id", "artifact_version", "bundle_sha256", "manifest_sha256"):
                    if artifact.get(key) != expected_artifact[key]:
                        raise ValueError("result_research_input_identity:" + key)
                metadata = ev.get("deterministic_validator_metadata") or {}
                if metadata.get("runtime_audit_valid") is not True or metadata.get("execution_contract_sha256") != params["execution_contract_sha256"]:
                    raise ValueError("result_validator_identity")
            if ev.get("timerange") != params["timerange"] or ev.get("external_fetch_allowed") is not False:
                raise ValueError("result_window_or_network_scope")
            native_reference = ft9_native_reference
            if params.get('require_native_execution_contract_v1') is True and not (ft9_native_reference is not None and 'typed_R4_execution' in params):
                from native_execution_result_custody import recompute_received
                native_reference = recompute_received(ev, row, received_evidence, params, claim, root)
            trial_id = task_ids[row["task_id"]]
            if trial_id in outcomes and digest(outcomes[trial_id]) != digest(cash):
                raise ValueError("conflicting_result_for_trial")
            branch_class(cash)
            outcomes[trial_id] = cash
            evidence_refs[trial_id] = {"path": str(ep), "sha256": received_file_sha(),
                                      "kernel_commit_seq": row["kernel_commit_seq"],
                                      "evidence_id": row.get("evidence_id") or ev.get("evidence_id"),
                                      "development_interpretation": interpretation(
                                          ev["structured_backtest_result"], params,
                                          "DEVELOPMENT_ONLY", None, {}, row, ev)}
            if owned_identity is not None:
                native_reference = dict(native_reference, owned_input_metadata_conformance=owned_identity)
            if native_reference is not None:
                evidence_refs[trial_id]['native_execution_conformance'] = native_reference
    for task_id, reference in predecessor_map.items():
        previous = next((t for t in reversed(tasks) if t["task_id"] == task_id), None)
        failure = failures.get(task_id)
        trial = next((t for t in program["trials"] if t["trial_id"] == reference.get("trial_id")), None)
        if (not previous or previous.get("status") != "failed" or not failure or not trial or
                reference.get("reason") not in {"pre_execution_transport_repair",
                                               "exact_legacy_indicator_timeunit_compatibility",
                                               "pre_execution_local_materialization_repair"} or
                reference.get("reason") != failure.get("reason") or
                reference.get("evidence_sha256") != failure["sha256"]):
            raise ValueError("engineering_predecessor_custody_unproven")
        target_program = compat_parent or program
        target_trial = next(t for t in target_program["trials"] if t["trial_id"] == trial["trial_id"])
        successor = build_task(target_program, {"trial": target_trial,
                                        "research_semantic_sha256": digest(target_trial["research_identity"])}, root)
        if reference.get('reason') == 'pre_execution_local_materialization_repair':
            validate_materialization_repair(reference, previous, successor)
        if economic_execution_identity(previous) != economic_execution_identity(successor):
            raise ValueError("engineering_successor_economic_intent_changed")
    if any(task.get('task_id') == 'root-ascent-20260909-carry-001-r1-compat1' for task in tasks):
        from original_export_consumer import recovered_outcome
        recovered = recovered_outcome(program, root)
        if recovered is not None:
            cash, reference = recovered
            if cash.get('valid') is not True or cash.get('complete') is not True or cash.get('status') != 'VALID':
                raise ValueError('recovered_cashflow_not_valid')
            trial_id = task_ids['root-ascent-20260909-carry-001-r1-compat1']
            if trial_id in outcomes and digest(outcomes[trial_id]) != digest(cash):
                raise ValueError('recovered_cashflow_conflicts_with_original_result')
            settings = reference.get('native_execution_settings') or {}
            matched = settings.get('starting_balance_matches_requested')
            no_sample = cash['count']['emitted'] == 0
            evidence_refs[trial_id] = reference
            if no_sample or matched is not True:
                return ({
                    'status': 'WAIT_ZERO_SIGNAL_REVIEW' if no_sample else 'WAIT_EXECUTION_SPEC_REVIEW',
                    'trial_id': trial_id,
                    'sample_classification': 'DEVELOPMENT_NO_SAMPLE' if no_sample else 'DEVELOPMENT_BOUNDARY_OBSERVATION',
                    'cashflow_arithmetic_status': cash['status'],
                    'initial_balance_conformance': 'MATCH' if matched is True else 'MISMATCH' if matched is False else 'UNKNOWN',
                    'native_execution_settings': settings,
                    'preregistered_result_eligible': False,
                    'next_consumer': program['review_consumer'],
                }, evidence_refs)
            branch_class(cash)
            outcomes[trial_id] = cash
    if evidence_only:
        return None, evidence_refs
    from research_program_review import reviewed_termination
    reviewed = reviewed_termination(root, program, tasks, outcomes, received_evidence=received_evidence)
    if reviewed is not None:
        value, reference = reviewed
        selection = {"status": "BUDGET_COMPLETE", "review_disposition": reference,
                     "review_settled_trials": sorted(c["trial_id"] for c in value["covered_trials"]),
                     "next_consumer": program["review_consumer"],
                     "no_refund_or_automatic_budget_refill": True}
    else:
        selection = select_trial(program, tasks, outcomes, datetime.now(timezone.utc), failures)
    return selection, evidence_refs


def state_evidence_projection(evidence_refs):
    """Keep consumer summaries; reference the full recomputed paired report."""
    projected = {}
    for trial_id, reference in evidence_refs.items():
        entry = dict(reference)
        interpretation = entry.get("development_interpretation")
        if isinstance(interpretation, dict) and "report" in interpretation:
            report = interpretation["report"]
            result_sha = interpretation.get("result_sha256")
            source_sha = entry.get("sha256")
            source_path = entry.get("path")
            valid_sha = lambda value: (isinstance(value, str) and len(value) == 64
                                      and all(c in "0123456789abcdef" for c in value))
            if (not isinstance(report, dict) or not valid_sha(result_sha)
                    or report.get("result_sha256") != result_sha
                    or not valid_sha(source_sha) or not isinstance(source_path, str)
                    or not Path(source_path).is_absolute()):
                raise ValueError("program_state_report_reference_invalid")
            # Shallow copies deliberately avoid traversing or hashing the large
            # report again. The runtime already verified these source/result pins.
            summary = {key: value for key, value in interpretation.items() if key != "report"}
            summary["state_projection"] = {
                "schema_version": "research_program_state_interpretation_v1",
                "scope": "SUMMARY_AND_REFERENCE_NOT_FULL_REPORT",
                "omitted_fields": ["report"],
                "report_reference": {"path": source_path, "sha256": source_sha,
                                     "result_sha256": result_sha},
                "full_report_api": "research_program_controller.program_runtime",
            }
            entry["development_interpretation"] = summary
        projected[trial_id] = entry
    return projected


def _resource_admission_baseline(task, root=ROOT):
    """Internal observation, not a Task field, authorization or native sample rewrite."""
    from research_deterministic_grant import raw_file, physical, decode
    value=decode(raw_file(physical(root,'14_ledgers/latest_node_state.json'),16777216))
    node=value.get('workers',value).get(task.get('target_node'))
    if type(node)is not dict:
        raise ValueError('original_admission_resource_identity_missing')
    params=task.get('params') or {}
    observation=dict(schema='original_resource_admission_baseline_v1',root=str(root),
        task_id=task['task_id'],target_node=task['target_node'],
        deterministic_grant=params.get('deterministic_grant'),
        research_program_id=params.get('research_program_id'),
        research_program_sha256=params.get('research_program_sha256'),node=node,
        evaluated_at=datetime.now(timezone.utc).isoformat(),monotonic_at=time.monotonic())
    # Canonical integrity detects accidental mutation; this is not an HMAC or grant.
    raw=json.dumps(observation,sort_keys=True,separators=(',', ':'),allow_nan=False).encode()
    return dict(observation=observation,integrity_sha256=hashlib.sha256(raw).hexdigest())


def observer_candidate():
    now = datetime.now(timezone.utc)
    if not REGISTRY.exists():
        return None
    registry = load(REGISTRY)
    if registry.get("schema_version") != "governed_research_program_registry_v1":
        raise ValueError("program_registry_schema")
    # One active program, one Worker execution slot, existing canonical task ledger.
    refs = [ref for ref in registry.get("programs", []) if ref.get("enabled")]
    if len(refs) > 1:
        raise ValueError("multiple_active_research_programs")
    state = {"generated_at": now.isoformat(), "schema_version": SCHEMA,
             "task_owner": "observer_candidate_bridge", "programs": []}
    candidate = None
    for ref in refs:
        path = resolve(ref["path"])
        if file_sha(path) != ref["sha256"]:
            raise ValueError("program_spec_hash_mismatch")
        program = load(path)
        if program.get("execution_task_type") != "research_paired_calibration":
            validate_program(program, now)
        selection, evidence_refs = program_runtime(program)
        state["programs"].append({"program_id": program["program_id"],
                                   "status": selection["status"], "evidence": state_evidence_projection(evidence_refs),
                                   "next_consumer": program["review_consumer"]})
        if selection["status"] == "READY":
            task = build_task(program, selection)
            admission_baseline=None
            if 'deterministic_grant' in program:
                from research_deterministic_grant import admission
                admission_baseline=_resource_admission_baseline(task)
                try:
                    admission(ROOT,task,generation=admission_baseline['observation']['node'].get('runtime_instance_id'))
                except Exception as error:
                    try:
                        from qf_current_eligible_issuer_r8 import _resource_failure_note
                        value=admission_baseline['observation']
                        _resource_failure_note(error,'observer_first_admission',
                            (value['node'],datetime.fromisoformat(value['evaluated_at'])),None,value['monotonic_at'])
                    except Exception:
                        pass
                    raise
            candidate = {"candidate": "governed_research_program", "planned_task": task,
                         "target_pair": task["params"]["pair"], "program_id": program["program_id"]}
            if admission_baseline is not None:
                candidate['admission_baseline']=admission_baseline
        elif selection["status"] == "RESULT_RECOVERY_READY":
            from paired_program_runtime import original_context, build_recovery
            rows, _ = canonical_program_rows(program)
            original, claim, _ = original_context(program, rows, ROOT)
            task = build_recovery(program, original, claim, ROOT)
            candidate = {"candidate": "governed_research_program", "planned_task": task,
                         "target_pair": task["params"]["pair"], "program_id": program["program_id"]}
    state_text = json.dumps(state, indent=2, sort_keys=True) + "\n"
    if len(state_text.encode("utf-8")) > 4 * 1024 * 1024:
        raise ValueError("program_state_projection_size_limit")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(state_text, encoding="utf-8")
    os.replace(tmp, STATE)
    return candidate
