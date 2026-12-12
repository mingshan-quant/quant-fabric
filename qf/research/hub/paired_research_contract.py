"""Read-only admission and receipt checks for one-shot paired development.

This module never signs, publishes, dispatches, or writes an authority ledger.
The existing controlled program registration binds verified Owner-source and
governance-reopen receipts. These checks cannot cryptographically authenticate
an Owner conversation; that remains the existing registration authority's duty.
"""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import math
import re
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit

TASK_TYPE = "research_paired_calibration"
RECOVERY_TYPE = "research_paired_result_recovery"
CAPABILITY = "research_paired_calibration_v1"
SCHEMA = "qf_paired_execution_v1"
SAMPLE = "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS"
MAX_INPUT = 8 * 1024 * 1024
MAX_RECEIPT = 2 * 1024 * 1024
TERMINAL = {"completed", "success", "failed", "partial", "rejected", "cancelled", "expired", "superseded", "archived"}
CONTRACT_KEYS = set("schema engine_sha256 allocation_id allocation_sha256 reopen_sha256 max_executions max_seconds concurrency model_calls external_paid automatic_retry".split())
PREFLIGHT_KEY = "paired_live_preflight"
PREFLIGHT_CAPABILITY = "paired_live_preflight_v1"
PREFLIGHT_KEYS = set("schema original_task_id original_params_sha256 original_claim_id original_worker_generation original_worker_identity economic_execution_forbidden max_seconds".split())


def require(condition, reason):
    if not condition:
        raise ValueError("paired_" + reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(value):
    return sha(json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode())


def hash_value(value):
    require(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value), "hash_required")
    return value


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate_json_key")
        result[key] = value
    return result


def parse(raw):
    def nonfinite(value):
        raise ValueError("paired_nonfinite_json")
    result = json.loads(raw, object_pairs_hook=unique, parse_constant=nonfinite)
    require(type(result) is dict, "object_required")
    return result


def timestamp(value):
    result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    require(result.tzinfo is not None, "timezone_required")
    return result.astimezone(timezone.utc)


def read_file(path, root, limit=MAX_RECEIPT):
    root = Path(root).resolve(strict=True)
    path = Path(path)
    if not path.is_absolute():
        path = root / path
    require(".." not in path.parts, "path_scope")
    path.relative_to(root)
    for item in (path, *path.parents):
        require(not item.is_symlink(), "symlink_forbidden")
        if item == root:
            break
    before = path.stat()
    require(path.is_file() and 0 < before.st_size <= limit, "file_size_or_type")
    with path.open("rb") as handle:
        raw = handle.read(limit + 1)
    after = path.stat()
    require(len(raw) == before.st_size <= limit and
            (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
            (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns), "file_changed_during_read")
    return raw


def read_pin(ref, root, limit=MAX_RECEIPT):
    require(type(ref) is dict and set(ref) == {"path", "sha256"}, "reference_shape")
    raw = read_file(ref["path"], root, limit)
    require(sha(raw) == hash_value(ref["sha256"]), "reference_hash_mismatch")
    return raw


def contract(task):
    require(task.get("task_type") == TASK_TYPE and task.get("target_node") == "local-01", "receiver_contract")
    p = task.get("params") or {}
    require(type(p) is dict, "params_object")
    for key in ("research_only", "live_forbidden", "dry_run_forbidden", "external_fetch_forbidden"):
        require(p.get(key) is True, "boundary:" + key)
    require(p.get("candidate_stage") == "discovery" and not p.get("oos_timerange")
            and not p.get("forward_timerange"), "protected_outcomes_forbidden")
    require(p.get("independent_mechanism_increment", False) is False and
            p.get("evidence_authority_class", SAMPLE) == SAMPLE, "development_only")
    c = p.get("paired_execution_contract")
    require(type(c) is dict and set(c) == CONTRACT_KEYS and c["schema"] == SCHEMA, "execution_contract")
    for key in ("engine_sha256", "allocation_sha256", "reopen_sha256"):
        hash_value(c[key])
    require(type(c["allocation_id"]) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,160}", c["allocation_id"]), "allocation_identity")
    for key, value in (("max_executions", 1), ("concurrency", 1), ("model_calls", 0), ("external_paid", 0)):
        require(type(c[key]) is int and c[key] == value, "limit:" + key)
    require(c["automatic_retry"] is False, "automatic_retry_forbidden")
    require(type(c["max_seconds"]) is int and 60 <= c["max_seconds"] <= 1800, "time_limit")
    require(type(p.get("timeout_seconds")) is int and p["timeout_seconds"] == c["max_seconds"], "deadline_contract")
    inp = p.get("paired_input")
    require(type(inp) is dict and set(inp) == {"url", "sha256", "bytes", "pins"}, "input_contract")
    hash_value(inp["sha256"])
    pins = inp["pins"]
    require(type(pins) is dict and set(pins) == set("bundle_sha256 spec_sha256 schedule_sha256 cost_spec_sha256 research_id semantic_sha256 lineage_sha256 consumer_node".split()), "input_pins")
    for key, value in pins.items():
        if key.endswith("sha256"):
            hash_value(value)
        else:
            require(type(value) is str and 0 < len(value) <= 256, "input_pin_identity")
    require(pins["bundle_sha256"] == inp["sha256"] and
            pins["semantic_sha256"] == p.get("research_semantic_sha256") and
            pins["consumer_node"] == task["target_node"], "task_pin_binding")
    require(type(inp["bytes"]) is int and 0 < inp["bytes"] <= MAX_INPUT, "input_size")
    url = urlsplit(inp["url"])
    require(url.scheme == "https" and url.hostname and not url.username and not url.password
            and not url.query and not url.fragment and
            re.fullmatch(r"/api/research-artifact/(?:private/[0-9a-f]{64}/)?qf_research_artifact_[A-Za-z0-9][A-Za-z0-9_.-]{1,180}\.json", url.path), "formal_artifact_route")
    identity = p.get("require_cashflow_worker_identity")
    require(type(identity) is dict and set(identity) == {"version", "source_hash", "package_hash", "manifest_identity_hash"}, "worker_identity_required")
    require(type(identity["version"]) is str and re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", identity["version"]), "worker_version")
    for key in ("source_hash", "package_hash", "manifest_identity_hash"):
        hash_value(identity[key])
    require(task.get("require_worker_version") == "V" + identity["version"], "worker_version_binding")
    require(CAPABILITY in task.get("required_capabilities", []), "capability_required")
    require(not p.get("require_native_execution_contract_v1") and not p.get("require_trade_cashflows"), "not_native_freqtrade")
    return p, c


def input_bundle(task, root, *, quality=True):
    p, c = contract(task)
    inp = p["paired_input"]
    url_path = urlsplit(inp["url"]).path
    artifact_root = Path(root) / "11_packages/research_artifacts"
    if url_path.startswith("/api/research-artifact/private/"):
        from private_paired_artifact import PRIVATE_PATH, PrivateArtifactError, read_private
        matched = PRIVATE_PATH.fullmatch(url_path)
        require(matched is not None, "private_input_path")
        try:
            raw = read_private(artifact_root, *matched.groups(), task["target_node"], expected=inp)
        except PrivateArtifactError as exc:
            raise ValueError("paired_" + str(exc)) from None
    else:
        from private_paired_artifact import PrivateArtifactError, read_public
        try:
            raw = read_public(artifact_root, Path(url_path).name, limit=MAX_INPUT)
        except PrivateArtifactError as exc:
            raise ValueError("paired_" + str(exc)) from None
    require(len(raw) == inp["bytes"] and sha(raw) == inp["sha256"], "published_input_hash_or_size")
    b = parse(raw)
    research = b.get("research") or {}
    require(research.get("semantic_sha256") == p.get("research_semantic_sha256"), "research_semantic_binding")
    pins = inp["pins"]
    require((b.get("spec") or {}).get("sha256") == pins["spec_sha256"], "spec_binding")
    require(pins["consumer_node"] == task["target_node"], "consumer_node_binding")
    engine_path = Path(root) / "10_scripts/qf_paired_calibration.py"
    require(sha(read_file(engine_path, root)) == c["engine_sha256"], "hub_engine_identity")
    execution = b.get("execution") or {}
    for key, expected in (("fee_rate", p.get("fee")), ("base_slippage", p.get("slippage_assumption"))):
        require(expected is not None and Decimal(str(execution.get(key))) == Decimal(str(expected)), "frozen_cost:" + key)
    if quality:
        from qf_paired_calibration import validate_bundle
        validate_bundle(raw, pins, deadline_monotonic=time.monotonic() + 30)
    return raw, pins


def live_preflight_id(original_task_id, original_claim_id, identity):
    return "paired-live-preflight-" + digest([original_task_id, original_claim_id, identity])[:40]


def deadline_check(deadline):
    remaining = deadline - time.monotonic()
    require(remaining > 0, "runtime_deadline:history_deadline_exhausted")
    return remaining


def validate_live_preflight_task(task, root, *, states=None, historical=False,
                               deadline_monotonic=None, connection=None):
    """Read-only proof bound to one historical claim, never a new economic grant."""
    deadline = min(float("inf") if deadline_monotonic is None else deadline_monotonic,
                   time.monotonic() + 5)
    deadline_check(deadline)
    p, _ = contract(task)
    marker = p.get(PREFLIGHT_KEY)
    require(type(marker) is dict and set(marker) == PREFLIGHT_KEYS and
            marker.get("schema") == "qf_paired_live_preflight_v1", "preflight_shape")
    require(marker.get("economic_execution_forbidden") is True and
            type(marker.get("max_seconds")) is int and marker["max_seconds"] == 120,
            "preflight_economic_execution_forbidden")
    require(PREFLIGHT_CAPABILITY in task.get("required_capabilities", []), "preflight_capability")
    original_id = marker["original_task_id"]
    require(type(original_id) is str and re.fullmatch(r"[A-Za-z0-9_.:-]{1,180}", original_id), "preflight_original_id")
    identity = p["require_cashflow_worker_identity"]
    require(tuple(int(v) for v in identity["version"].split('.')) >= (1, 1, 23, 117), "preflight_worker_version")
    require(task.get("task_id") == live_preflight_id(original_id, marker["original_claim_id"], identity), "preflight_stable_identity")
    root = Path(root)
    own_connection = connection is None
    con = connection if connection is not None else sqlite3.connect(
        (root / "14_ledgers/v8_canonical_core.sqlite3").as_uri() + "?mode=ro",
        uri=True, timeout=min(5, deadline_check(deadline)))
    if own_connection:
        con.set_progress_handler(lambda: int(time.monotonic() >= deadline), 10000)
    try:
        deadline_check(deadline)
        rows = []
        for (raw,) in con.execute(
            "SELECT payload_json FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id')=? "
            "ORDER BY commit_seq,ordinal LIMIT 101", (str(root / "14_ledgers/tasks.jsonl"), original_id)):
            deadline_check(deadline)
            rows.append(parse(raw))
        deadline_check(deadline)
    finally:
        if own_connection:
            con.close()
    require(0 < len(rows) <= 100, "preflight_original_history")
    original = rows[-1]
    contract(original)
    require(original.get("status") in TERMINAL and PREFLIGHT_KEY not in original["params"], "preflight_original_not_terminal")
    require(all(r.get("params") == original["params"] for r in rows), "preflight_original_mutated")
    require(original.get("claim_id") == marker["original_claim_id"] and
            original.get("worker_generation") == marker["original_worker_generation"] and
            type(original.get("claim_id")) is str and bool(original["claim_id"]), "preflight_original_claim")
    require(all(r.get("claim_id") == marker["original_claim_id"] and
                r.get("worker_generation") == marker["original_worker_generation"]
                for r in rows if r.get("claim_id")), "preflight_original_claim_conflict")
    require(digest(original["params"]) == hash_value(marker["original_params_sha256"]) and
            original["params"]["require_cashflow_worker_identity"] == marker["original_worker_identity"],
            "preflight_original_binding")
    if states is not None:
        current = states.get(original_id, {})
        require(current.get("status") == original["status"] and current.get("params") == original["params"] and
                current.get("claim_id") == original["claim_id"], "preflight_canonical_projection_conflict")
    expected = dict(original["params"])
    expected["require_cashflow_worker_identity"] = identity
    expected[PREFLIGHT_KEY] = marker
    require(p == expected and task.get("target_node") == original["target_node"], "preflight_frozen_params_mutated")
    require(set(task["required_capabilities"]) == set(original["required_capabilities"]) | {PREFLIGHT_CAPABILITY},
            "preflight_capabilities_changed")
    if not historical:
        manifest = parse(read_file(root / "11_packages/local-worker-client_windows_v1_manifest.json", root))
        expected_identity = {"version": str(manifest["worker_version"]).lstrip("Vv"),
                             "source_hash": manifest["source_hash"], "package_hash": manifest["package_hash"],
                             "manifest_identity_hash": digest(manifest)}
        require(identity == expected_identity and PREFLIGHT_CAPABILITY in manifest.get("capabilities", []),
                "preflight_published_runtime_mismatch")
    deadline_check(deadline)
    return {"original_task_id": original_id, "original_claim_id": marker["original_claim_id"],
            "economic_execution_authorized": False, "allocation_consumption": 0}


def intent(task, program_id):
    p, c = contract(task)
    economic_contract = {key: value for key, value in c.items() if key not in {"allocation_sha256", "reopen_sha256"}}
    return {"program_id": program_id, "task_id": task["task_id"], "task_type": TASK_TYPE,
            "target_node": task["target_node"], "input": p["paired_input"],
            "research_semantic_sha256": p["research_semantic_sha256"],
            "execution": economic_contract, "worker_identity": p["require_cashflow_worker_identity"]}


def authorize(task, program, trial, root, *, valid_at=None, quality=True):
    p, c = contract(task)
    now = valid_at or datetime.now(timezone.utc)
    budget = program.get("budget") or {}
    require(budget.get("max_executions") == 1 and budget.get("max_task_seconds") == c["max_seconds"]
            and len(program.get("trials", [])) == 1 and not program.get("transport_retry_policy")
            and not program.get("engineering_predecessors"), "one_shot_program")
    require(trial.get("experiment_kind") == "EVALUATOR_CALIBRATION" and trial.get("parent_lineage")
            and trial.get("fresh_reason") and trial.get("independent_mechanism_increment") is False
            and not trial.get("depends_on") and not trial.get("when"), "explicit_calibration_reopen")
    governance = program.get("paired_governance")
    require(type(governance) is dict and set(governance) == {"allocation", "reopen"}, "governance_receipts_required")
    allocation = parse(read_pin(governance["allocation"], root))
    reopen = parse(read_pin(governance["reopen"], root))
    require(governance["allocation"]["sha256"] == c["allocation_sha256"] and
            governance["reopen"]["sha256"] == c["reopen_sha256"], "authority_hash_binding")
    intent_sha = digest(intent(task, program["program_id"]))
    require(allocation.get("authority") == "OWNER_EXPLICIT_ONE_ATTEMPT_GRANT" and
            allocation.get("allocation_id") == c["allocation_id"] and allocation.get("allocation") == 1 and
            allocation.get("execution_intent_sha256") == intent_sha and allocation.get("task_id") == task["task_id"], "owner_allocation_scope")
    for key, value in (("automatic_retries", 0), ("max_task_seconds", c["max_seconds"]),
                       ("worker_concurrency", 1), ("model_calls", 0), ("new_external_paid_spend", 0)):
        require(type(allocation.get(key)) is int and allocation[key] == value, "allocation_limit:" + key)
    require(allocation.get("real_funds") is False and
            timestamp(allocation["granted_at"]) <= now < timestamp(allocation["expires_at"]), "allocation_not_current")
    owner = program.get("owner_allocation") or {}
    owner_raw = read_file(owner.get("source", ""), root)
    owner_sha = sha(owner_raw)
    require(owner_sha == hash_value(owner.get("sha256")) == allocation.get("owner_grant_sha256"), "owner_source_binding")
    require(reopen.get("decision") == "REOPEN" and reopen.get("parent_lineage") == trial["parent_lineage"]
            and reopen.get("fresh_reason") == trial["fresh_reason"] and
            reopen.get("execution_intent_sha256") == intent_sha and
            reopen.get("research_semantic_sha256") == p["research_semantic_sha256"] and
            reopen.get("independent_mechanism_increment") is False and
            reopen.get("historical_evidence_preserved") is True and
            timestamp(reopen["decided_at"]) <= now < timestamp(reopen["expires_at"]), "legal_reopen_scope")
    require(reopen.get("issued_by") in {"cloud-hub-01 / Hermes", "cloud-hub-01/Hermes"}, "reopen_issuer")
    source_raw = read_pin(reopen.get("source_receipt"), root)
    require(reopen["source_receipt"]["path"] != governance["reopen"]["path"] and
            source_raw != read_pin(governance["reopen"], root), "reopen_source_required")
    receipt = {"allocation_id": c["allocation_id"], "allocation_sha256": c["allocation_sha256"],
               "owner_grant_sha256": owner_sha, "reopen_sha256": c["reopen_sha256"],
               "reopen_source_sha256": reopen["source_receipt"]["sha256"],
               "authority_basis": "existing_controlled_program_registration_not_cryptographic_attestation"}
    raw, pins = input_bundle(task, root, quality=quality)
    return raw, pins, receipt


def execution_binding(task, claim):
    p, c = contract(task)
    return {"schema": SCHEMA,
        "claim": {key: claim[key] for key in ("task_id", "claim_id", "worker_generation")},
        "input": p["paired_input"], "contract": c, "params_sha256": digest(p),
        "runtime_identity": {"worker_version": p["require_cashflow_worker_identity"]["version"],
            "runtime_source_hash": p["require_cashflow_worker_identity"]["source_hash"],
            "package_hash": p["require_cashflow_worker_identity"]["package_hash"],
            "manifest_identity_hash": p["require_cashflow_worker_identity"]["manifest_identity_hash"]}}


def consume(evidence, task, claim, program, trial, root, *, deadline_monotonic=None, original_result_recovery=False):
    """Called only after existing receiving-side authentication and claim checks."""
    p, c = contract(task)
    ev = evidence
    require(ev.get("schema") == "qf_paired_execution_evidence_v1", "result_schema")
    expected_binding = execution_binding(task, claim)
    require(ev.get("execution_binding") == expected_binding, "result_execution_binding")
    require(ev.get("external_fetch_allowed") is False and ev.get("automatic_retry") is False
            and ev.get("evidence_authority_class") == SAMPLE and
            ev.get("independent_mechanism_increment") is False, "result_scope")
    raw, pins, authorization = authorize(task, program, trial, root,
        valid_at=timestamp(claim.get("claimed_at") or claim["timestamp"]), quality=False)
    status = ev.get("result_status")
    require(status in {"success", "failed"}, "result_status")
    metering = ev.get("metering") or {}
    for key in ("model_calls", "external_paid_calls", "market_source_requests"):
        require(type(metering.get(key)) is int and metering[key] == 0, "metering:" + key)
    require(type(metering.get("execution_attempts")) is int and 0 <= metering["execution_attempts"] <= 1 and
            (metering.get("input_bytes") == p["paired_input"]["bytes"] or
             original_result_recovery and "input_bytes" not in metering), "attempt_input_metering")
    if status != "success":
        require(evidence.get("status_ok") is False and ev.get("paired_result") is None and ev.get("failure_reason"), "failure_without_economic_result")
        return {"status": "FAILED", "charged_attempts": 1, "remaining_allocation": 0,
                "economic_evidence": False, "classification": "ENGINEERING_FAILURE_NOT_ECONOMIC_REJECT",
                "authority_receipt": authorization}
    require(evidence.get("status_ok") is True and not ev.get("failure_reason") and
            ev.get("engine_started") is (not original_result_recovery) and
            metering["execution_attempts"] == (0 if original_result_recovery else 1), "completed_status")
    from qf_paired_calibration import verify_report, canonical_bytes, MAX_OUTPUT_BYTES
    output = ev.get("paired_result")
    require(type(output) is dict and set(output) == {"result", "result_sha256", "result_bytes", "metering", "execution_binding_sha256"}, "cli_result_shape")
    require(output["execution_binding_sha256"] == digest(expected_binding), "cli_execution_binding")
    require(sha(canonical_bytes(output, max_bytes=MAX_OUTPUT_BYTES)) == ev.get("result_sha256"), "cli_result_raw_hash")
    child = output["metering"]
    require(type(child) is dict and child.get("scope") == "paired_cli_process_only", "cli_metering_scope")
    for key in ("model_calls", "market_source_requests"):
        require(type(child.get(key)) is int and child[key] == 0, "cli_metering:" + key)
    require(child.get("input_bytes") == p["paired_input"]["bytes"], "cli_metering_input_bytes")
    for key in ("wall_seconds", "cpu_seconds"):
        value = Decimal(str(child.get(key)))
        require(value.is_finite() and value >= 0, "cli_metering:" + key)
    require(Decimal(str(child["wall_seconds"])) <= c["max_seconds"], "cli_deadline_exceeded")
    wall = metering.get("wall_seconds")
    if wall is None:
        require((original_result_recovery or ev.get("recovery") == "original_atomic_result_only_no_reexecution") and
                metering.get("scope") == "original_attempt_metering_in_paired_result", "missing_original_metering")
    else:
        require(type(wall) in (int, float) and math.isfinite(wall) and 0 <= wall <= c["max_seconds"], "completed_deadline")
    report = {key: output[key] for key in ("result", "result_sha256", "result_bytes")}
    deadline = min(deadline_monotonic or float("inf"), time.monotonic() + 30)
    require(time.monotonic() < deadline, "runtime_deadline")
    checked = verify_report(raw, pins, report, deadline_monotonic=deadline)
    return {"status": "COMPLETED", "charged_attempts": 1, "remaining_allocation": 0,
            "classification": SAMPLE, "independent_mechanism_increment": False,
            "formal_acceptance": False, "native_freqtrade_export": False,
            "result_sha256": checked["result_sha256"], "recomputed": True,
            "report": report, "execution_budget_conformance": "UNKNOWN_ORIGINAL_TOTAL_WALL" if wall is None else "WITHIN_LIMIT",
            "authority_receipt": authorization}


def select_existing(program, task_rows, outcomes):
    """A claim, timeout, or terminal failure spends the slot; never auto-retry."""
    latest = {}
    for task in task_rows:
        latest[task["task_id"]] = task
    ours = [task for task in latest.values() if task.get("params", {}).get("research_program_id") == program["program_id"]]
    if not ours:
        return None
    require(len(ours) == 1, "duplicate_program_tasks")
    task = ours[0]
    require(task.get("params", {}).get("research_program_sha256") == digest(program), "program_mutation_after_admission")
    if str(task.get("status", "")).lower() not in TERMINAL:
        return {"status": "WAIT_IN_FLIGHT", "task_ids": [task["task_id"]]}
    trial_id = task["params"]["research_program_trial_id"]
    outcome = outcomes.get(trial_id)
    return {"status": "BUDGET_COMPLETE" if outcome else "BUDGET_COMPLETE_RESULT_CUSTODY_GAP",
            "task_ids": [task["task_id"]], "next_consumer": program["review_consumer"],
            "charged_attempts": 1, "automatic_retry": False,
            "economic_outcome_present": bool(outcome and outcome.get("status") == "COMPLETED")}
