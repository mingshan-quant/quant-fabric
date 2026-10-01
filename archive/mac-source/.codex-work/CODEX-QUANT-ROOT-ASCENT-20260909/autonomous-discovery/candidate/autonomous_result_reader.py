"""Bounded canonical reads for explicitly admitted development tasks; no writer."""
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from development_economic_interpretation import validated_cashflow, development_scope
from research_program_recovery import pre_execution_transport_failure
import research_governance_consumer as g


def rows(root, task_ids):
    if not task_ids:
        return [], []
    if len(task_ids) > 32:
        raise ValueError("canonical_read_task_budget")
    root = Path(root)
    database = root / "14_ledgers/v8_canonical_core.sqlite3"
    placeholders = ",".join("?" for _ in task_ids)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        deadline = time.monotonic() + 5
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        results = []
        for ledger in ("tasks.jsonl", "evidence_index.jsonl"):
            data = db.execute(
                f"SELECT payload_json,commit_seq FROM outbox WHERE ledger_path=? AND "
                f"json_extract(payload_json,'$.task_id') IN ({placeholders}) "
                "ORDER BY commit_seq,ordinal LIMIT 513",
                (str(root / "14_ledgers" / ledger), *task_ids)).fetchall()
            if len(data) > 512:
                raise ValueError("canonical_row_budget")
            results.append([{**json.loads(raw), "_canonical_seq": seq} for raw, seq in data])
    return results


def authenticated(root, task_ids, expected_params):
    """Every accepted result binds a claimed task, Worker, body, data and costs.

    expected_params is derived from an immutable admission/seed contract, not
    from an untrusted result. No status-only economic classification is used.
    """
    tasks, evidence_rows = rows(root, task_ids)
    latest = {}
    for task in tasks:
        params = task.get("params") or {}
        expected = expected_params[task["task_id"]]
        if not development_scope(params) or params.get("candidate_stage") != "discovery":
            raise ValueError("canonical_task_not_development")
        for key, value in expected.items():
            if params.get(key) != value:
                raise ValueError("canonical_task_contract_mismatch:" + key)
        latest[task["task_id"]] = task
    results = {}
    for row in evidence_rows:
        if row.get("evidence_type") != "freqtrade_min_backtest":
            continue
        task_id = row["task_id"]
        task = latest.get(task_id)
        if not task:
            raise ValueError("result_without_canonical_task")
        params = task["params"]
        att = row.get("producer_attestation") or {}
        lineage = att.get("lineage") or {}
        claims = [t for t in tasks if t["task_id"] == task_id and t.get("claim_id") and
                  t.get("claim_id") == lineage.get("claim_id")]
        if (att.get("attestation_status") != "VERIFIED" or att.get("runtime_identity_match") is not True or
                att.get("authenticated_scope") != "node_bound" or att.get("conflicts") or
                lineage.get("task_id") != task_id or not claims or
                row["_canonical_seq"] <= min(c["_canonical_seq"] for c in claims)):
            raise ValueError("result_claim_custody")
        identity = params["require_cashflow_worker_identity"]
        runtime = att.get("runtime_identity") or {}
        if runtime.get("worker_version", "").lstrip("Vv") != identity["version"]:
            raise ValueError("result_worker_version")
        for key in ("package_hash", "source_hash", "manifest_identity_hash"):
            if runtime.get(key) != identity[key]:
                raise ValueError("result_worker_hash")
        filename = str(row.get("stored_as", ""))
        if Path(filename).name != filename or "\\" in filename:
            raise ValueError("result_path_scope")
        path = g.scoped(root, "03_evidence/inbox/" + filename, ["03_evidence/inbox"])
        if g.sha(path) != row.get("content_sha256"):
            raise ValueError("result_body_hash")
        doc = g.read_json(path)
        ev = doc.get("evidence", doc)
        if ev.get("task_id") != task_id or ev.get("node_id") != task.get("target_node", "local-01"):
            raise ValueError("result_node_lineage")
        artifact = ev.get("research_input_artifact") or {}
        expected_artifact = params["research_input_artifact"]
        if any(artifact.get(k) != expected_artifact.get(k) for k in
               ("artifact_id", "artifact_version", "bundle_sha256", "manifest_sha256")):
            raise ValueError("result_input_identity")
        base = {"task_id": task_id, "evidence_sha256": row["content_sha256"],
                "kernel_commit_seq": row["_canonical_seq"], "claim_id": lineage["claim_id"],
                "economic_observation": False}
        if pre_execution_transport_failure(ev):
            result = {**base, "classification": "PRE_EXECUTION_TRANSPORT_FAILURE", "engine_executed": False}
        elif ev.get("status_ok") is not True:
            result = {**base, "classification": "ENGINEERING_FAILURE_NOT_ECONOMIC", "engine_executed": None}
        else:
            if (ev.get("external_fetch_allowed") is not False or ev.get("timerange") != params["timerange"] or
                    artifact.get("ok") is not True or artifact.get("research_identity") != expected_artifact["research_identity"]):
                raise ValueError("result_time_or_input_scope")
            structured = ev.get("structured_backtest_result") or {}
            if not structured.get('trade_cashflow_evidence'):
                result = {**base, 'classification': 'CASHFLOW_DELIVERY_INCOMPLETE_NOT_ECONOMIC',
                          'engine_executed': None, 'cashflow_observed': False}
            else:
                metadata = ev.get("deterministic_validator_metadata") or {}
                if (metadata.get("runtime_audit_valid") is not True or
                        metadata.get("execution_contract_sha256") != params["execution_contract_sha256"]):
                    raise ValueError("result_execution_contract")
                cash = validated_cashflow(structured, params)
                if structured["trade_cashflow_evidence"].get("strategy") != params["strategy_class"]:
                    raise ValueError("result_strategy_identity")
                result = {**base, "classification": "DEVELOPMENT_OUTCOME", "economic_observation": True,
                          "cashflow_sha256": cash["canonical_sha256"], "totals": cash["totals"],
                          "count": cash["count"], "independent_acceptance": False}
        if task_id in results:
            if results[task_id]["evidence_sha256"] != result["evidence_sha256"]:
                raise ValueError("conflicting_canonical_result")
            continue
        results[task_id] = result
    return latest, results
