#!/usr/bin/env python3
"""Turn one declared strategy artifact into a bounded research progression.

The engine does not invent profitability and does not dispatch tasks.  It
validates candidate contracts, consumes canonical task/structured evidence,
and exposes at most one information-gain-positive next stage to the observer.
"""

from __future__ import annotations

import argparse
import ast
import fcntl
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from canonical_research_evidence import canonicalize_records, is_economic_execution
from deterministic_hypothesis_dsl import ContractError, validate_execution_contract
from jsonl_safe_reader import read_jsonl_tail
from research_opportunity_compiler import (
    TYPED_DAG_GRAMMAR_VERSIONS,
    normalize_typed_mechanism_dag,
    research_identity_has_explicit_exception,
    research_identity_match,
    research_identity_projection,
    typed_execution_experiment_sha256,
)
from research_data_time_contract import validate_research_data_time_contract
from metadata_preflight_observability_contract import (
    METADATA_PREFLIGHT_STAGE_OBSERVABILITY_V90,
    admitted_capability,
    expected_failure_observation_schema,
    is_safe_materialization_stage,
    normalize_marker,
    retry_cohort_id,
)
from safe_task_ingestion import lookup_deterministic_validator_metadata_contract


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
CANDIDATES = ROOT / "11_packages" / "strategy_family_candidates"
PARKED_WAIT_STAGES = frozenset({
    "OOS_SEALED_WAIT_FOR_WINDOW",
    "OOS_EXTERNAL_MARKET_METADATA_WAIT",
    "OOS_DATA_CONTINUITY_WAIT",
})
TASKS = LEDGERS / "tasks.jsonl"
RESULTS = LEDGERS / "results.jsonl"
LATEST_NODE_STATE = LEDGERS / "latest_node_state.json"
STRUCTURED = LEDGERS / "structured_backtest_results.jsonl"
FACTORY = LEDGERS / "bnb_factory_state.json"
MARKET_STATE = LEDGERS / "multi_asset_factory_state_v7.json"
CONTINUITY_STATE = LEDGERS / "futures_data_continuity_state.json"
CONTINUITY_LEDGER = LEDGERS / "futures_data_continuity_ledger.jsonl"
RESEARCH_ARTIFACT_PUBLICATION_STATE = LEDGERS / "research_artifact_publication_state.json"
RESEARCH_OPPORTUNITY_COMPILER_STATE = LEDGERS / "research_opportunity_compiler_state.json"
STATE = LEDGERS / "strategy_family_candidate_state.json"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
FAILURES = LEDGERS / "failure_patterns.jsonl"
REPORT = REPORTS / "strategy_family_candidate_engine_latest.json"
HOT_ASSET = "BNB/USDT:USDT"
ASSET_UNIVERSE = (
    "BNB/USDT:USDT",
    "BTC/USDT:USDT",
    "ETH/USDT:USDT",
)
ACTIVE_TASK_STATES = {"pending", "claimed", "running"}
RECOVERABLE_TASK_STATES = {
    "abandoned",
    "lease_expired",
    "stale_claim",
    "stale_running",
    "worker_lost",
}
MAX_RECOVERABLE_DISCOVERY_ATTEMPTS = 2
MAX_RECOVERABLE_DATA_BACKFILL_ATTEMPTS = 2
MARKET_METADATA_PROBE_TASK_TYPE = "network_endpoint_p0_probe"
MARKET_METADATA_EXCHANGEINFO_URL = "https://fapi.binance.com/fapi/v1/exchangeInfo"
MARKET_METADATA_TIMEOUT_REASON = "binanceusdm_market_metadata_timeout"
MARKET_METADATA_TIMEOUT_DEPENDENCY = "binanceusdm_exchangeinfo_endpoint"
MARKET_METADATA_PROBE_MAX_AGE_SECONDS = 6 * 60 * 60
MARKET_METADATA_PROBE_STALE_REASON = "binanceusdm_market_metadata_probe_missing_or_stale"
def worker_version_tuple(value: Any) -> tuple[int, ...]:
    numbers = re.findall(r"\d+", str(value or ""))
    return tuple(int(number) for number in numbers)


def _canonical_identity(value: Any) -> str:
    """Compare small control-plane identity objects without mutable ordering."""
    return json.dumps(value or {}, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def current_metadata_preflight_observability_identity() -> dict[str, Any]:
    """Return a verified Worker release that can safely classify this failure.

    A manifest on the Hub is not enough: recovery may only be admitted after
    the canonical Worker snapshot proves the matching runtime is live.  The
    stable package tuple deliberately excludes the ephemeral process instance
    so an ordinary Worker restart cannot create a retry generation.
    """
    try:
        snapshot = json.loads(LATEST_NODE_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    workers = snapshot.get("workers") if isinstance(snapshot, dict) else {}
    worker = workers.get("local-01") if isinstance(workers, dict) else {}
    if not isinstance(worker, dict):
        return {}
    if not (
        worker.get("canonical_authoritative") is True
        and worker.get("canonical_runtime_freshness_proven") is True
        and worker.get("latest_observation_authoritative") is True
    ):
        return {}
    capabilities = worker.get("runtime_capabilities")
    if not isinstance(capabilities, list):
        capabilities = worker.get("capabilities")
    capability = admitted_capability(capabilities)
    if not capability:
        return {}
    identity = {
        "capability": capability,
        "worker_version": "V" + str(worker.get("worker_version") or "").lstrip("Vv"),
        "package_hash": str(worker.get("package_hash") or "").lower(),
        "source_hash": str(worker.get("source_hash") or "").lower(),
        "manifest_identity_hash": str(
            worker.get("manifest_identity_hash") or ""
        ).lower(),
    }
    return normalize_marker(identity)


def deterministic_metadata_preflight_failure(task: dict[str, Any]) -> bool:
    """Recognize a non-economic offline-metadata preflight failure."""
    details = task.get("result_details")
    details = details if isinstance(details, dict) else {}
    metadata = details.get("deterministic_validator_metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    return bool(
        metadata.get("required") is True
        and metadata.get("prepared") is not True
        and metadata.get("preflight_failure_class")
        == "deterministic_validator_metadata_preflight_failed"
    )


def metadata_preflight_materialization_stage(task: dict[str, Any]) -> str:
    """Read only the v90 safe stage token from a pinned Worker result."""
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    marker = normalize_marker(params.get("metadata_preflight_observability"))
    if marker.get("capability") != METADATA_PREFLIGHT_STAGE_OBSERVABILITY_V90:
        return ""
    details = task.get("result_details")
    details = details if isinstance(details, dict) else {}
    metadata = details.get("deterministic_validator_metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    if metadata.get("error_observation_schema_version") != (
        expected_failure_observation_schema(marker["capability"])
    ):
        return ""
    stage = str(metadata.get("materialization_stage") or "")
    return stage if is_safe_materialization_stage(stage) else ""


def metadata_preflight_observability_attempt_state(
    tasks: dict[Any, dict[str, Any]], identity: dict[str, Any]
) -> dict[str, Any]:
    """Find one current-release metadata attempt across the bounded cohort.

    One observed release is enough to prove that the transport/materialization
    boundary is healthy or unhealthy.  Sibling hypotheses therefore wait for
    that evidence instead of multiplying the same preflight failure.
    """
    best = {}
    for group in tasks.values():
        attempts = group.get("_attempt_rows") if isinstance(group, dict) else []
        if not isinstance(attempts, list):
            attempts = [group] if isinstance(group, dict) else []
        for row in attempts:
            params = row.get("params") if isinstance(row, dict) else {}
            marker = (
                params.get("metadata_preflight_observability")
                if isinstance(params, dict)
                else {}
            )
            if not isinstance(marker, dict) or _canonical_identity(marker) != _canonical_identity(identity):
                continue
            status = str(row.get("status") or "").lower()
            candidate = {
                "task_id": row.get("task_id"),
                "status": status,
                "candidate_id": params.get("candidate_id"),
            }
            details = row.get("result_details") if isinstance(row.get("result_details"), dict) else {}
            metadata = details.get("deterministic_validator_metadata")
            metadata = metadata if isinstance(metadata, dict) else {}
            if metadata.get("required") is True and metadata.get("prepared") is True:
                candidate["outcome"] = "prepared"
            elif deterministic_metadata_preflight_failure(row):
                candidate["outcome"] = "failed"
            elif status in ACTIVE_TASK_STATES:
                candidate["outcome"] = "active"
            else:
                candidate["outcome"] = "unknown"
            # The latest task is authoritative; task ids carry UTC creation
            # timestamps, so lexical order is a deterministic tie breaker.
            if not best or str(candidate.get("task_id") or "") > str(best.get("task_id") or ""):
                best = candidate
    return best


def metadata_preflight_runtime_recovery_state(
    task: dict[str, Any], tasks: dict[Any, dict[str, Any]], candidate_stage: str
) -> dict[str, Any]:
    """Permit one package-gated retry after safe failure observability exists.

    A v1.1.23.87 result with only ``metadata_materialization_failed`` does not
    identify an actionable fault.  A formally attested v1.1.23.88 runtime can
    make exactly one shared, non-economic preflight observation.  A task that
    has already used the exact release-pinned observation cohort never
    self-retries merely because its process restarts. A separately attested
    release is a different cohort: it receives one bounded proof attempt
    rather than being permanently masked by an old package result.
    """
    if not deterministic_metadata_preflight_failure(task):
        return {}
    identity = current_metadata_preflight_observability_identity()
    if not identity:
        return {}
    prefix = "OOS" if candidate_stage == "oos_validation" else "DISCOVERY"
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    previous = params.get("metadata_preflight_observability")
    previous_cohort = retry_cohort_id(previous)
    current_cohort = retry_cohort_id(identity)
    if previous_cohort and previous_cohort == current_cohort:
        materialization_stage = metadata_preflight_materialization_stage(task)
        if materialization_stage:
            return {
                "stage": f"{prefix}_METADATA_RUNTIME_ENGINEERING_REPAIR",
                "dispatch_ready": False,
                "wait_reason": (
                    "metadata_runtime_materialization_requires_node_local_repair"
                ),
                "repair_owner": "local-01_worker_runtime",
                "repair_interface": {
                    "schema_version": "metadata_preflight_local_repair_v1",
                    "capability": identity["capability"],
                    "worker_version": identity["worker_version"],
                    "materialization_stage": materialization_stage,
                    "error_observation_schema_version": (
                        expected_failure_observation_schema(identity["capability"])
                    ),
                    "raw_exception_disclosure": "forbidden",
                },
                "retry_policy": (
                    "no_retry_after_same_pinned_stage_observability_capability_v1"
                ),
                "candidate_stage": candidate_stage,
                "previous_task_id": task.get("task_id"),
                "metadata_preflight_observability": identity,
                "retry_generation": int(task.get("_attempt_count") or 1),
                "economic_evidence": False,
            }
        return {}
    shared = metadata_preflight_observability_attempt_state(tasks, identity)
    common = {
        "candidate_stage": candidate_stage,
        "previous_task_id": task.get("task_id"),
        "metadata_preflight_observability": identity,
        "metadata_preflight_retry_cohort_id": current_cohort,
        "retry_generation": int(task.get("_attempt_count") or 1),
        "economic_evidence": False,
    }
    if shared.get("outcome") == "active":
        return {
            "stage": f"{prefix}_METADATA_RUNTIME_OBSERVABILITY_ACTIVE",
            "dispatch_ready": False,
            "wait_reason": "shared_metadata_runtime_observation_in_progress",
            "shared_metadata_observation_task_id": shared.get("task_id"),
            "retry_policy": "wait_for_shared_hash_pinned_metadata_runtime_observation_v1",
            **common,
        }
    if shared.get("outcome") in {"failed", "unknown"}:
        return {
            "stage": f"{prefix}_METADATA_RUNTIME_OBSERVABILITY_ENGINEERING_REPAIR",
            "dispatch_ready": False,
            "wait_reason": "shared_metadata_runtime_observation_did_not_prepare",
            "shared_metadata_observation_task_id": shared.get("task_id"),
            "retry_policy": "no_retry_after_same_metadata_observability_capability_v1",
            **common,
        }
    return {
        "stage": (
            f"{prefix}_RETRY_READY_AFTER_SHARED_METADATA_RUNTIME_PROOF"
            if shared.get("outcome") == "prepared"
            else f"{prefix}_RETRY_READY_AFTER_METADATA_RUNTIME_OBSERVABILITY"
        ),
        "dispatch_ready": True,
        "retry_policy": (
            "bounded_shared_metadata_runtime_proof_v1"
            if shared.get("outcome") == "prepared"
            else "bounded_metadata_runtime_observability_release_v1"
        ),
        "shared_metadata_observation_task_id": shared.get("task_id") or None,
        **common,
    }


def gate_metadata_preflight_observability_cohorts(rows: list[dict[str, Any]]) -> None:
    """Allow exactly one initial probe for each release-pinned failure cohort.

    Before a current release has produced an observation, independent candidates
    sharing the same metadata-preflight boundary must not all be dispatched in
    the same observer pass.  The first deterministic candidate becomes the
    shared probe; its siblings remain visible but await that result.  Later
    state projection can release a sibling only after the shared evidence says
    preparation succeeded.
    """
    cohorts: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        marker = row.get("metadata_preflight_observability")
        if not isinstance(marker, dict) or not marker:
            continue
        if not row.get("dispatch_ready"):
            continue
        stage = str(row.get("stage") or "")
        if not stage.endswith("RETRY_READY_AFTER_METADATA_RUNTIME_OBSERVABILITY"):
            continue
        cohorts.setdefault(_canonical_identity(marker), []).append(row)

    for cohort in cohorts.values():
        if len(cohort) < 2:
            continue
        probe = min(cohort, key=lambda row: str(row.get("candidate_id") or ""))
        probe_id = str(probe.get("candidate_id") or "")
        for sibling in cohort:
            if sibling is probe:
                continue
            prefix = "OOS" if sibling.get("candidate_stage") == "oos_validation" else "DISCOVERY"
            sibling.update({
                "stage": f"{prefix}_METADATA_RUNTIME_OBSERVABILITY_AWAITING_SHARED_PROBE",
                "dispatch_ready": False,
                "wait_reason": "initial_metadata_runtime_observation_cohort_probe_pending",
                "shared_probe_candidate_id": probe_id,
                "retry_policy": "one_initial_shared_metadata_runtime_probe_per_release_identity_v1",
            })


def recoverable_engine_launcher_failure(task: dict[str, Any]) -> bool:
    """Recognize an execution-engine transport failure, not strategy evidence.

    Windows Application Control can block the generated ``freqtrade.exe``
    console launcher even while ``python -m freqtrade`` remains valid.  The
    failed run has no export or economic observation, so one package-gated
    retry is legitimate after the worker advertises the module launcher.
    """
    details = task.get("result_details")
    details = details if isinstance(details, dict) else {}
    strategy_precheck = details.get("strategy_precheck")
    strategy_precheck = (
        strategy_precheck if isinstance(strategy_precheck, dict) else {}
    )
    backtest_command = details.get("backtest_command")
    backtest_command = (
        backtest_command if isinstance(backtest_command, dict) else {}
    )
    export_diagnostics = details.get("export_diagnostics")
    export_diagnostics = (
        export_diagnostics if isinstance(export_diagnostics, dict) else {}
    )
    text = "\n".join(
        str(value or "")
        for value in (
            task.get("failure_reason"),
            details.get("failure_reason"),
            details.get("error"),
            strategy_precheck.get("list_strategies_stderr_tail"),
            strategy_precheck.get("stderr_tail"),
            backtest_command.get("stderr"),
            export_diagnostics.get("stderr_tail"),
        )
    ).lower()
    return any(
        signature in text
        for signature in (
            "winerror 4551",
            "application control policy has blocked",
            "应用程序控制策略已阻止",
        )
    )


def external_market_metadata_failure(task: dict[str, Any]) -> bool:
    """Keep exchange access failures out of both economic and code-repair lanes.

    A restricted-location response is a real execution prerequisite failure. It
    must remain diagnostic truth and reopen only after a new market-metadata
    probe or governed cache proof, rather than creating blind retries.
    """
    details = task.get("result_details")
    details = details if isinstance(details, dict) else {}
    command = details.get("backtest_command")
    command = command if isinstance(command, dict) else {}
    text = "\n".join(
        str(value or "")
        for value in (
            task.get("failure_reason"),
            details.get("failure_reason"),
            command.get("stderr"),
            details.get("stderr"),
        )
    ).lower()
    return bool(
        "exchange_market_metadata_unreachable" in text
        or MARKET_METADATA_TIMEOUT_REASON in text
        or "exchangeinfo" in text and "451" in text
        or "restricted location" in text and "binance" in text
    )


def feature_sidecar_integrity_failure(task: dict[str, Any]) -> dict[str, Any]:
    """Project a receiving-side data-contract failure without inventing a retry.

    The worker may have downloaded and checksum-verified every requested archive
    while the source itself still violates the preregistered continuity rule.
    Such a result is neither economic evidence nor a transient worker failure.
    Preserve its exact input identity and keep the candidate closed until a new
    source identity or a governed contract supersedes the failed execution.
    """
    details = task.get("result_details")
    details = details if isinstance(details, dict) else {}
    reason = str(
        task.get("failure_reason") or details.get("failure_reason") or ""
    ).strip()
    preparation = details.get("feature_sidecar_preparation")
    preparation = preparation if isinstance(preparation, dict) else {}
    if reason != "feature_sidecar_not_ready" or not preparation.get("required"):
        return {}

    summaries: list[dict[str, Any]] = []
    for item in preparation.get("sidecars") or []:
        if not isinstance(item, dict) or item.get("ok") is True:
            continue
        archives = [
            row for row in item.get("archive_results") or []
            if isinstance(row, dict)
        ]
        archive_checksums_verified = bool(archives) and all(
            row.get("ok") is True
            and str(row.get("actual_sha256") or "")
            == str(row.get("official_sha256") or "")
            for row in archives
        )
        summaries.append({
            "feature_id": item.get("feature_id"),
            "source": item.get("source"),
            "symbol": item.get("symbol"),
            "contract_sha256": item.get("contract_sha256"),
            "canonical_rows_sha256": item.get("canonical_rows_sha256"),
            "sidecar_file_sha256": item.get("sidecar_file_sha256"),
            "record_count": item.get("record_count"),
            "expected_output_bucket_count": item.get(
                "expected_output_bucket_count"
            ),
            "missing_five_minute_count": item.get(
                "missing_five_minute_count"
            ),
            "missing_five_minute_sample": item.get(
                "missing_five_minute_sample"
            ) or [],
            "missing_output_bucket_count": item.get(
                "missing_output_bucket_count"
            ),
            "missing_output_bucket_sample": item.get(
                "missing_output_bucket_sample"
            ) or [],
            "data_quality_schema_version": item.get(
                "data_quality_schema_version"
            ),
            "gap_policy": item.get("gap_policy"),
            "excluded_output_bucket_count": item.get(
                "excluded_output_bucket_count"
            ),
            "excluded_output_bucket_sample": item.get(
                "excluded_output_bucket_sample"
            ) or [],
            "exclusion_manifest_sha256": item.get(
                "exclusion_manifest_sha256"
            ),
            "all_expected_buckets_accounted": item.get(
                "all_expected_buckets_accounted"
            ),
            "unresolved_output_bucket_count": item.get(
                "unresolved_output_bucket_count"
            ),
            "archive_checksums_verified": archive_checksums_verified,
            "verified_archive_count": item.get("verified_archive_count"),
            "source_grid_continuity_passed": item.get(
                "source_grid_continuity_passed"
            ),
            "feature_continuity_passed": item.get(
                "feature_continuity_passed"
            ),
        })
    if not summaries:
        return {}

    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    identity = {
        "task_id": task.get("task_id"),
        "candidate_id": params.get("candidate_id"),
        "candidate_stage": params.get("candidate_stage"),
        "admission_contract_sha256": params.get("admission_contract_sha256"),
        "builder_translation_contract_sha256": params.get(
            "builder_translation_contract_sha256"
        ),
        "execution_contract_sha256": params.get("execution_contract_sha256"),
        "strategy_artifact_sha256": (
            params.get("strategy_file_sha256")
            or params.get("strategy_artifact_sha256")
        ),
        "strategy_contract_sha256": params.get("strategy_contract_sha256"),
        "timerange": params.get("timerange"),
        "input_dataset_sha256": details.get("input_dataset_sha256"),
        "sidecars": summaries,
    }
    return {
        **identity,
        "failure_fingerprint": stable_hash(identity),
        "failure_reason": reason,
        "economic_observation_produced": False,
        "automatic_retry_allowed": False,
        "reopen_conditions": [
            "official_source_archive_identity_changed",
            "feature_sidecar_contract_sha256_changed",
            "governed_missing_data_policy_or_window_supersedes_current_contract",
        ],
    }


def latest_market_metadata_probe() -> dict[str, Any]:
    """Return the newest canonical local-worker metadata probe.

    A previous exchangeInfo failure is not itself a permanent research state.
    This projection joins only the read-only probe result; it never treats a
    Hub-side request or a timeout as proof that the worker can run Freqtrade.
    """
    task_rows = read_jsonl_tail(
        TASKS, limit=12000, max_bytes=32 * 1024 * 1024, include_recovered=True
    ).get("records") or []
    probe_ids = {
        str(row.get("task_id"))
        for row in task_rows
        if str(row.get("task_type") or "").strip().lower()
        == MARKET_METADATA_PROBE_TASK_TYPE
        and str(row.get("target_node") or row.get("target") or "") == "local-01"
    }
    if not probe_ids:
        return {}
    latest: dict[str, Any] = {}
    for row in read_jsonl_tail(
        RESULTS, limit=12000, max_bytes=64 * 1024 * 1024, include_recovered=True
    ).get("records") or []:
        task_id = str(row.get("task_id") or "")
        if task_id not in probe_ids:
            continue
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        exchange = {}
        for item in details.get("endpoint_results") or []:
            if isinstance(item, dict) and str(item.get("url") or "") == MARKET_METADATA_EXCHANGEINFO_URL:
                exchange = item
                break
        curl = details.get("curl_comparison")
        curl = curl.get(MARKET_METADATA_EXCHANGEINFO_URL) if isinstance(curl, dict) else {}
        curl = curl if isinstance(curl, dict) else {}
        timestamp = str(
            row.get("timestamp")
            or row.get("completed_at")
            or details.get("created_at")
            or ""
        )
        if timestamp < str(latest.get("timestamp") or ""):
            continue
        http_status = exchange.get("http_status")
        try:
            http_451_count = int(details.get("http_451_count") or 0)
        except (TypeError, ValueError):
            http_451_count = 0
        endpoint_success = exchange.get("status") == "ok" and http_status == 200
        curl_success = curl.get("status") == "completed" and curl.get("returncode") == 0
        passed = bool(
            details.get("status_ok") is True
            and http_451_count == 0
            and (endpoint_success or curl_success)
        )
        endpoint_results = [
            item for item in details.get("endpoint_results") or []
            if isinstance(item, dict)
        ]
        all_timeout = bool(endpoint_results) and all(
            item.get("status") == "error"
            and "timeout" in str(item.get("error") or "").lower()
            for item in endpoint_results
        )
        if not all_timeout and isinstance(curl, dict) and curl:
            curl_returncodes = [
                value.get("returncode")
                for value in (details.get("curl_comparison") or {}).values()
                if isinstance(value, dict)
            ]
            all_timeout = bool(curl_returncodes) and all(code == 28 for code in curl_returncodes)
        classification = "success" if passed else "timeout" if all_timeout else "inconclusive"
        latest = {
            "task_id": task_id,
            "timestamp": timestamp,
            "result_status": str(row.get("status") or row.get("result_status") or "").lower(),
            "classification": classification,
            "passed": passed,
            "http_451_count": http_451_count,
            "exchangeinfo_http_status": http_status,
            "evidence_id": details.get("evidence_id"),
            "evidence_sha256": (details.get("evidence_upload") or {}).get("content_sha256")
            if isinstance(details.get("evidence_upload"), dict) else None,
            "result_details_hash": row.get("details_hash"),
        }
    return latest


def fresh_market_metadata_probe(task: dict[str, Any]) -> dict[str, Any]:
    """Return a probe newer than the failed candidate attempt, if any."""
    probe = latest_market_metadata_probe()
    if not probe:
        return {}
    timestamp = str(probe.get("timestamp") or "")
    try:
        observed_at = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        age_seconds = (datetime.now(timezone.utc) - observed_at).total_seconds()
    except (TypeError, ValueError):
        return {}
    if age_seconds < 0 or age_seconds > MARKET_METADATA_PROBE_MAX_AGE_SECONDS:
        return {}
    failed_at = str(
        task.get("result_timestamp")
        or task.get("completed_at")
        or task.get("timestamp")
        or task.get("created_at")
        or ""
    )
    return probe if timestamp > failed_at else {}


def market_metadata_wait_state(
    task: dict[str, Any], candidate_stage: str = "discovery"
) -> dict[str, Any]:
    """Classify a failed candidate using governed recovery evidence.

    A current local exchange probe is still required for tasks that genuinely
    need a live endpoint.  Historical deterministic validation can instead
    reopen exactly once when a separate, hash-pinned offline metadata contract
    is registered for the same candidate and contract identity.
    """
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    details = task.get("result_details") if isinstance(task.get("result_details"), dict) else {}
    existing_contract = params.get("deterministic_validator_metadata")
    if not isinstance(existing_contract, dict):
        existing_contract = details.get("deterministic_validator_metadata")
    prefix = "OOS" if candidate_stage == "oos_validation" else "DISCOVERY"
    if isinstance(existing_contract, dict):
        current_contract = lookup_deterministic_validator_metadata_contract(
            params.get("candidate_id"), params.get("strategy_contract_sha256")
        )
        previous_contract_sha = str(
            existing_contract.get("execution_contract_sha256") or ""
        ).lower()
        current_contract_sha = str(
            (current_contract or {}).get("execution_contract_sha256") or ""
        ).lower()
        # A registry-published execution-contract revision is an
        # outcome-blind engineering correction.  It may reopen exactly one
        # prior attempt, while an unchanged contract remains terminally
        # bounded to avoid retry storms.
        if current_contract_sha and current_contract_sha != previous_contract_sha:
            return {
                "stage": f"{prefix}_RETRY_READY_WITH_OFFLINE_METADATA_CONTRACT_REVISION",
                "dispatch_ready": True,
                "candidate_stage": candidate_stage,
                "retry_generation": int(task.get("_attempt_count") or 1),
                "previous_task_id": task.get("task_id"),
                "retry_policy": "bounded_hash_pinned_offline_metadata_contract_revision_v1",
                "previous_execution_contract_sha256": previous_contract_sha,
                "metadata_execution_contract_sha256": current_contract_sha,
                "metadata_bundle_sha256": current_contract.get("bundle_sha256"),
                "economic_evidence": False,
            }
        # The exact contract has already reached an execution attempt.  A new
        # endpoint failure must not create an unbounded replay loop; its result
        # is now a Worker/package or evidence-integrity repair signal.
        return {
            "stage": f"{prefix}_OFFLINE_METADATA_ENGINEERING_REPAIR",
            "dispatch_ready": False,
            "candidate_stage": candidate_stage,
            "previous_task_id": task.get("task_id"),
            "wait_reason": "hash_pinned_offline_metadata_attempt_did_not_close_execution",
            "retry_policy": "no_retry_until_metadata_contract_or_runtime_identity_changes",
            "execution_contract_sha256": existing_contract.get(
                "execution_contract_sha256"
            ),
            "economic_evidence": False,
        }
    metadata_contract = lookup_deterministic_validator_metadata_contract(
        params.get("candidate_id"), params.get("strategy_contract_sha256")
    )
    if metadata_contract:
        return {
            "stage": f"{prefix}_RETRY_READY_WITH_OFFLINE_METADATA",
            "dispatch_ready": True,
            "candidate_stage": candidate_stage,
            "retry_generation": int(task.get("_attempt_count") or 1),
            "previous_task_id": task.get("task_id"),
            "retry_policy": "bounded_hash_pinned_offline_metadata_replay_v1",
            "metadata_execution_contract_sha256": metadata_contract.get(
                "execution_contract_sha256"
            ),
            "metadata_bundle_sha256": metadata_contract.get("bundle_sha256"),
            "economic_evidence": False,
        }
    probe = fresh_market_metadata_probe(task)
    if probe.get("passed") is True:
        return {
            "stage": f"{prefix}_RETRY_READY_AFTER_MARKET_METADATA_PROBE",
            "dispatch_ready": True,
            "candidate_stage": candidate_stage,
            "retry_generation": int(task.get("_attempt_count") or 1),
            "previous_task_id": task.get("task_id"),
            "retry_policy": "bounded_market_metadata_probe_recovery_v1",
            "probe_proof": probe,
            "economic_evidence": False,
        }
    reason = MARKET_METADATA_PROBE_STALE_REASON
    dependency = "binanceusdm_exchangeinfo_probe"
    if probe.get("classification") == "timeout":
        # The probe proves an endpoint timeout only. It does not prove which
        # node, egress, proxy, or upstream layer caused it.
        reason = MARKET_METADATA_TIMEOUT_REASON
        dependency = MARKET_METADATA_TIMEOUT_DEPENDENCY
    return {
        "stage": f"{prefix}_EXTERNAL_MARKET_METADATA_WAIT",
        "dispatch_ready": False,
        "candidate_stage": candidate_stage,
        "evaluations": {},
        "previous_task_id": task.get("task_id"),
        "external_dependency": dependency,
        "external_failure_reason": reason,
        "retry_policy": "retry_only_after_successful_local_market_metadata_probe",
        "wake_conditions": [
            "new_successful_local_market_metadata_probe",
            "governed_market_metadata_cache_sha_change",
            "explicit_hub_external_dependency_recheck",
        ],
        "probe_proof": probe or None,
        "failure_attribution_scope": (
            "endpoint_only_until_node_and_egress_are_explicitly_proven"
            if probe else "no_current_probe_result;_node_and_egress_unproven"
        ),
        "probe_freshness_policy": {
            "max_age_seconds": MARKET_METADATA_PROBE_MAX_AGE_SECONDS,
            "state": "FRESH" if probe else "MISSING_OR_STALE",
        },
        "economic_evidence": False,
    }


def metadata_contract_revision_available(task: dict[str, Any]) -> bool:
    """Whether a failed task has a governed successor metadata contract.

    Older Worker releases could fail before preserving the actual metadata
    preflight code.  A changed immutable contract is sufficient to reopen its
    bounded recovery lane; it is not evidence that an exchange request failed.
    """
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    details = task.get("result_details") if isinstance(task.get("result_details"), dict) else {}
    existing = params.get("deterministic_validator_metadata")
    if not isinstance(existing, dict):
        existing = details.get("deterministic_validator_metadata")
    if not isinstance(existing, dict):
        return False
    current = lookup_deterministic_validator_metadata_contract(
        params.get("candidate_id"), params.get("strategy_contract_sha256")
    )
    previous_sha = str(existing.get("execution_contract_sha256") or "").lower()
    current_sha = str((current or {}).get("execution_contract_sha256") or "").lower()
    return bool(previous_sha and current_sha and previous_sha != current_sha)


def oos_data_continuity_failure(task: dict[str, Any]) -> bool:
    """Park an OOS attempt when the requested window was not present.

    A missing window is an input readiness failure, not a strategy failure and
    not permission to retry blindly. The original task/result remains the
    evidence; a fresh continuity proof is the only reopen trigger.
    """
    details = task.get("result_details")
    details = details if isinstance(details, dict) else {}
    text = "\n".join(
        str(value or "")
        for value in (
            task.get("failure_reason"),
            task.get("result_status"),
            task.get("result_summary"),
            details.get("failure_reason"),
            details.get("stderr"),
        )
    ).lower()
    return any(
        marker in text
        for marker in (
            "no_data_found",
            "no data found",
            "requested timerange has no data",
            "data continuity incomplete",
        )
    )


def missing_discovery_informative_inputs(
    task: dict[str, Any], contract: dict[str, Any]
) -> dict[str, Any]:
    """Identify exact declared informative series absent from one real run.

    A generic OHLCV backfill is not proof that a strategy's declared mark or
    funding inputs exist.  Only inspect a runtime-confirmed offline preflight
    and its immutable input manifest; missing or ambiguous identities remain
    fail-closed rather than being inferred from a producer summary.
    """
    details = task.get("result_details")
    details = details if isinstance(details, dict) else {}
    text = "\n".join(
        str(value or "")
        for value in (
            task.get("failure_reason"),
            task.get("result_status"),
            task.get("result_summary"),
            details.get("failure_reason"),
            details.get("stderr"),
        )
    ).lower()
    if not any(
        marker in text
        for marker in (
            "no_data_found",
            "no data found",
            "requested timerange has no data",
        )
    ):
        return {}

    metadata = details.get("deterministic_validator_metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    if not (
        metadata.get("prepared") is True
        and metadata.get("runtime_audit_valid") is True
    ):
        return {}

    requirements = contract.get("data_requirements")
    requirements = requirements if isinstance(requirements, dict) else {}
    declared = [
        item for item in requirements.get("informative_pairs") or []
        if isinstance(item, dict)
    ]
    if not declared:
        return {}

    manifest = details.get("input_dataset_manifest")
    manifest = manifest if isinstance(manifest, dict) else {}
    components = manifest.get("components")
    components = components if isinstance(components, list) else []
    if not manifest or not components:
        return {
            "reason": "input_dataset_manifest_missing_after_no_data",
            "input_dataset_sha256": "",
            "missing_informative_inputs": [],
            "unsupported_required_components": ["input_dataset_manifest"],
            "observed_component_kinds": [],
        }

    kind_aliases = {
        "funding_rate": {"funding", "funding_rate"},
        "mark": {"mark", "mark_price"},
    }
    missing: list[dict[str, str]] = []
    unsupported: list[str] = []
    observed_kinds = sorted(
        {
            str(component.get("kind") or "").strip().lower()
            for component in components
            if isinstance(component, dict) and component.get("kind")
        }
    )
    for item in declared:
        candle_type = str(item.get("candle_type") or "").strip().lower()
        pair = str(item.get("pair") or "").strip()
        timeframe = str(item.get("timeframe") or "").strip()
        aliases = kind_aliases.get(candle_type)
        if not candle_type or not pair or not timeframe or not aliases:
            unsupported.append(candle_type or "invalid_informative_pair")
            continue
        present = any(
            str(component.get("kind") or "").strip().lower() in aliases
            and str(component.get("pair") or "").strip() == pair
            and str(component.get("timeframe") or "").strip() == timeframe
            for component in components
            if isinstance(component, dict)
        )
        if not present:
            missing.append(
                {
                    "candle_type": candle_type,
                    "pair": pair,
                    "timeframe": timeframe,
                }
            )
    if not missing and not unsupported:
        return {}
    return {
        "reason": "missing_declared_informative_inputs_after_offline_preflight",
        "input_dataset_sha256": str(manifest.get("input_dataset_sha256") or ""),
        "missing_informative_inputs": missing,
        "unsupported_required_components": sorted(set(unsupported)),
        "observed_component_kinds": observed_kinds,
        "metadata_execution_contract_sha256": str(
            metadata.get("execution_contract_sha256") or ""
        ),
    }


def data_backfill_completion_proof(task: dict[str, Any]) -> dict[str, Any]:
    """Verify data delivery independently from a worker's summary status.

    A failed probe against a non-selected mirror is diagnostic noise when the
    selected official endpoint delivered every requested day and the payload
    was converted into a complete Freqtrade dataset.  The raw worker status is
    retained in the append-only ledger; this proof only controls whether the
    same hash-pinned discovery may continue.
    """
    details = task.get("result_details")
    details = details if isinstance(details, dict) else {}
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    download = details.get("binance_vision_download")
    download = download if isinstance(download, dict) else {}
    conversions = details.get("freqtrade_data_conversions")
    conversions = conversions if isinstance(conversions, dict) else {}

    expected = int(details.get("expected_files") or 0)
    available = int(details.get("available_files") or 0)
    total = int(download.get("total_count") or 0)
    successful = int(download.get("success_count") or 0)
    records = download.get("records") if isinstance(download.get("records"), list) else []
    missing = details.get("missing_dates")
    missing = missing if isinstance(missing, dict) else {}
    requested_timeframes = [
        str(value) for value in params.get("timeframes") or [] if str(value)
    ]
    if not requested_timeframes and params.get("timeframe"):
        requested_timeframes = [str(params.get("timeframe"))]
    if not requested_timeframes and download.get("timeframe"):
        requested_timeframes = [str(download.get("timeframe"))]

    failures: list[str] = []
    if details.get("backfill_complete") is not True:
        failures.append("backfill_complete_not_true")
    if safe_float(details.get("coverage_pct")) < 100.0:
        failures.append("coverage_below_100")
    if expected <= 0 or available != expected:
        failures.append("available_files_do_not_match_expected")
    if total <= 0 or successful != total:
        failures.append("download_success_count_mismatch")
    if records and (len(records) != total or any(not bool(row.get("ok")) for row in records)):
        failures.append("download_record_failure")
    if any(values for values in missing.values() if isinstance(values, list)):
        failures.append("missing_dates_present")

    for timeframe in requested_timeframes:
        conversion = conversions.get(timeframe)
        conversion = conversion if isinstance(conversion, dict) else {}
        if (
            conversion.get("ok") is not True
            or conversion.get("target_exists") is not True
            or int(conversion.get("converted_candles") or 0) <= 0
            or bool(conversion.get("errors"))
        ):
            failures.append(f"conversion_incomplete:{timeframe}")

    requested_ranges = params.get("historical_ranges")
    requested_ranges = requested_ranges if isinstance(requested_ranges, dict) else {}
    observed_ranges = details.get("historical_ranges")
    observed_ranges = observed_ranges if isinstance(observed_ranges, dict) else {}
    for timeframe in requested_timeframes:
        requested = requested_ranges.get(timeframe)
        requested = requested if isinstance(requested, dict) else {}
        observed = observed_ranges.get(timeframe)
        observed = observed if isinstance(observed, dict) else {}
        requested_start = str(requested.get("start_date") or "").replace("-", "")
        requested_end = str(requested.get("end_date") or "").replace("-", "")
        observed_start = str(observed.get("start_date") or "").replace("-", "")
        observed_end = str(observed.get("end_date") or "").replace("-", "")
        if requested_start and (not observed_start or observed_start > requested_start):
            failures.append(f"observed_start_after_requested:{timeframe}")
        if requested_end and (not observed_end or observed_end < requested_end):
            failures.append(f"observed_end_before_requested:{timeframe}")

    return {
        "passed": not failures,
        "reported_status": str(task.get("status") or "").lower(),
        "reported_failure_reason": str(task.get("failure_reason") or ""),
        "expected_files": expected,
        "available_files": available,
        "download_success_count": successful,
        "download_total_count": total,
        "requested_timeframes": requested_timeframes,
        "coverage_fingerprint": details.get("coverage_fingerprint"),
        "failures": failures,
        "status_policy": "verified_payload_over_nonselected_endpoint_probe_v1",
    }


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def published_research_artifact_for_contract(
    contract: dict[str, Any],
) -> dict[str, Any]:
    """Return the one formally published input revision for this contract.

    Publication is an input projection, not task admission. Matching the
    immutable research identity here prevents a current source revision from
    being selected merely because it is the newest file on disk.
    """
    state = read_json(RESEARCH_ARTIFACT_PUBLICATION_STATE)
    bindings = state.get("bindings") if isinstance(state, dict) else {}
    if isinstance(bindings, dict):
        binding_rows = list(bindings.values())
    elif isinstance(bindings, list):
        binding_rows = bindings
    else:
        binding_rows = []
    expected_candidate = str(contract.get("candidate_id") or "")
    expected_strategy = str(contract.get("artifact_sha256_actual") or "")
    expected_contract = str(contract.get("contract_sha256_actual") or "")
    windows = contract.get("windows") if isinstance(contract.get("windows"), dict) else {}
    expected_timerange = str(windows.get("discovery") or "")
    matches: list[dict[str, Any]] = []
    for binding in binding_rows:
        if not isinstance(binding, dict) or binding.get("enabled") is False:
            continue
        latest = binding.get("latest")
        if not isinstance(latest, dict) or binding.get("published") is not True:
            continue
        identity = latest.get("research_identity")
        if not isinstance(identity, dict):
            continue
        if str(identity.get("candidate_id") or "") != expected_candidate:
            continue
        if str(identity.get("strategy_artifact_sha256") or "") != expected_strategy:
            continue
        if str(identity.get("strategy_contract_sha256") or "") != expected_contract:
            continue
        if str(identity.get("timerange") or "") != expected_timerange:
            continue
        required = latest.get("required_components")
        if not latest.get("artifact_id") or not latest.get("artifact_version"):
            continue
        if not latest.get("manifest_sha256") or not latest.get("bundle_sha256"):
            continue
        if not isinstance(required, list) or not required:
            continue
        matches.append({
            **latest,
            "binding_id": latest.get("binding_id") or binding.get("binding_id"),
            "publication_state_schema_version": state.get("schema_version"),
            "publication_state_path": str(RESEARCH_ARTIFACT_PUBLICATION_STATE),
        })
    if not matches:
        return {}
    matches.sort(
        key=lambda row: (
            str(row.get("published_at_utc") or ""),
            str(row.get("artifact_version") or ""),
            str(row.get("manifest_sha256") or ""),
        )
    )
    return matches[-1]


def research_artifact_revision_key(artifact: dict[str, Any]) -> str:
    """Hash only immutable publication identity, never mutable task metadata."""
    return stable_hash({
        "artifact_id": artifact.get("artifact_id"),
        "artifact_version": artifact.get("artifact_version"),
        "manifest_sha256": artifact.get("manifest_sha256"),
        "bundle_sha256": artifact.get("bundle_sha256"),
        "material_signature_sha256": artifact.get("material_signature_sha256"),
        "research_identity_sha256": artifact.get("research_identity_sha256"),
        "publication_id": artifact.get("publication_id"),
    })


def task_research_artifact_revision_key(task: dict[str, Any]) -> str:
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    declared_revision = str(
        params.get("research_input_artifact_revision") or ""
    )
    artifact = params.get("research_input_artifact")
    computed_revision = (
        research_artifact_revision_key(artifact)
        if isinstance(artifact, dict)
        else ""
    )
    # Task projections intentionally retain the immutable revision key while
    # omitting the full artifact payload.  When both forms are present, reject
    # disagreement instead of allowing a producer claim to select a revision.
    if computed_revision and declared_revision and computed_revision != declared_revision:
        return ""
    if declared_revision and not re.fullmatch(r"[0-9a-f]{64}", declared_revision):
        return ""
    return computed_revision or declared_revision


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def parse_window(value: Any) -> tuple[str, str] | None:
    raw = str(value or "")
    if len(raw) != 17 or raw[8] != "-":
        return None
    left, right = raw.split("-", 1)
    try:
        datetime.strptime(left, "%Y%m%d")
        datetime.strptime(right, "%Y%m%d")
    except ValueError:
        return None
    return (left, right) if left < right else None


def artifact_ast_checks(path: Path, class_name: str) -> tuple[bool, list[str]]:
    errors: list[str] = []
    try:
        with path.open("r", encoding="utf-8") as handle:
            source = handle.read()
            tree = ast.parse(source, filename=str(path))
    except (OSError, SyntaxError, UnicodeError) as exc:
        return False, [f"artifact_parse_error:{exc}"]
    classes = {node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)}
    if class_name not in classes:
        errors.append("strategy_class_missing")
    restricted_sidecar_reader = bool(
        "QF_RESEARCH_FEATURE_SIDECAR" in source
        and "def _feature_sidecar_series" in source
    )
    forbidden_import_roots = {
        "os", "subprocess", "socket", "requests", "urllib", "http", "ftplib",
        "paramiko", "shutil", "pathlib",
    }
    if restricted_sidecar_reader:
        forbidden_import_roots -= {"os", "pathlib"}
        sidecar_assignments = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name)
                and target.id == "sidecar_path"
                for target in node.targets
            )
        ]
        assignment_value = (
            sidecar_assignments[0].value
            if len(sidecar_assignments) == 1
            else None
        )
        valid_assignment = bool(
            isinstance(assignment_value, ast.Call)
            and isinstance(assignment_value.func, ast.Attribute)
            and assignment_value.func.attr == "get"
            and ast.unparse(assignment_value.func.value) == "os.environ"
            and len(assignment_value.args) == 2
            and isinstance(assignment_value.args[0], ast.Constant)
            and assignment_value.args[0].value
            == "QF_RESEARCH_FEATURE_SIDECAR"
            and isinstance(assignment_value.args[1], ast.Constant)
            and assignment_value.args[1].value == ""
        )
        if not valid_assignment:
            errors.append("restricted_sidecar_path_assignment_invalid")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots = {alias.name.split(".", 1)[0] for alias in node.names}
            if roots & forbidden_import_roots:
                errors.append("forbidden_import:" + ",".join(sorted(roots & forbidden_import_roots)))
        elif isinstance(node, ast.ImportFrom):
            root = str(node.module or "").split(".", 1)[0]
            if root in forbidden_import_roots:
                errors.append(f"forbidden_import:{root}")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in {"eval", "exec", "compile", "open", "__import__"}:
                errors.append(f"forbidden_call:{node.func.id}")
            if restricted_sidecar_reader and node.func.id == "Path":
                if (
                    len(node.args) != 1
                    or not isinstance(node.args[0], ast.Name)
                    or node.args[0].id != "sidecar_path"
                ):
                    errors.append("restricted_sidecar_path_call_invalid")
        if restricted_sidecar_reader and isinstance(node, ast.Attribute):
            try:
                expression = ast.unparse(node)
            except Exception:
                expression = ""
            if expression.startswith("os.") and expression not in {
                "os.environ", "os.environ.get",
            }:
                errors.append("restricted_sidecar_os_access_invalid")
            path_owner = bool(
                isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name)
                and node.value.func.id == "Path"
            )
            if path_owner and node.attr in {
                "write_text", "write_bytes", "unlink", "rename", "replace",
                "rmdir", "mkdir", "open",
            }:
                errors.append(f"restricted_sidecar_file_mutation:{node.attr}")
            if node.attr == "read_text":
                owner = node.value
                if not (
                    isinstance(owner, ast.Call)
                    and isinstance(owner.func, ast.Name)
                    and owner.func.id == "Path"
                    and len(owner.args) == 1
                    and isinstance(owner.args[0], ast.Name)
                    and owner.args[0].id == "sidecar_path"
                ):
                    errors.append("restricted_sidecar_read_target_invalid")
    return not errors, sorted(set(errors))


def validate_contract(path: Path) -> dict[str, Any]:
    contract = read_json(path)
    errors: list[str] = []
    required = (
        "candidate_id", "strategy_class", "artifact_file", "artifact_sha256",
        "hot_asset", "timeframe", "declared_novelty", "windows", "gates",
    )
    for key in required:
        if not contract.get(key):
            errors.append(f"missing:{key}")
    artifact = path.parent / str(contract.get("artifact_file") or "")
    artifact_hash = sha256_file(artifact) if artifact.is_file() else ""
    if not artifact.is_file():
        errors.append("artifact_missing")
    elif artifact_hash != str(contract.get("artifact_sha256") or ""):
        errors.append("artifact_sha256_mismatch")
    execution_asset = str(contract.get("hot_asset") or "")
    if execution_asset not in ASSET_UNIVERSE:
        errors.append("hot_asset_outside_v7_universe")
    if contract.get("timeframe") != "1h":
        errors.append("timeframe_not_1h")
    for key in ("research_only", "live_forbidden", "deploy_forbidden", "dry_run_forbidden"):
        if contract.get(key) is not True:
            errors.append(f"{key}_must_be_true")
    windows = contract.get("windows") if isinstance(contract.get("windows"), dict) else {}
    discovery = parse_window(windows.get("discovery"))
    oos = parse_window(windows.get("oos_validation"))
    if not discovery:
        errors.append("discovery_window_invalid")
    if not oos:
        errors.append("oos_window_invalid")
    if discovery and oos and discovery[1] > oos[0]:
        errors.append("discovery_oos_overlap")
    plan = contract.get("validation_plan") if isinstance(contract.get("validation_plan"), dict) else {}
    if contract.get("schema_version") == "strategy_family_candidate_contract_v2":
        for key in (
            "lookahead_analysis_required_after_oos_pass",
            "recursive_analysis_required_after_oos_pass",
            "walk_forward_required_after_bias_checks",
        ):
            if plan.get(key) is not True:
                errors.append(f"validation_plan_missing:{key}")
        folds = plan.get("walk_forward_folds")
        if not isinstance(folds, list) or not (2 <= len(folds) <= 6):
            errors.append("walk_forward_folds_invalid")
        else:
            parsed_folds = [parse_window((fold or {}).get("timerange")) for fold in folds]
            if any(item is None for item in parsed_folds):
                errors.append("walk_forward_fold_window_invalid")
            elif oos:
                ordered = sorted(item for item in parsed_folds if item)
                if any(left[1] > right[0] for left, right in zip(ordered, ordered[1:])):
                    errors.append("walk_forward_fold_overlap")
                if any(item[0] < oos[0] or item[1] > oos[1] for item in ordered):
                    errors.append("walk_forward_fold_outside_oos")
        lifecycle = contract.get("artifact_lifecycle") if isinstance(contract.get("artifact_lifecycle"), dict) else {}
        if lifecycle.get("state") != "VALIDATED" or lifecycle.get("artifact_sha256") != artifact_hash:
            errors.append("artifact_lifecycle_invalid")
    if contract.get("generated_by") in {
        "strategy_family_proposer_v1", "strategy_family_proposer_v2",
        "strategy_family_proposer_v3",
        "research_opportunity_compiler_v1",
    }:
        for key in (
            "hypothesis_id", "single_innovation", "economic_mechanism", "expected_regime",
            "baseline_lineage_sha256", "feature_tags", "source_gaps", "source_cluster_ids",
            "parent_failure_memory_fingerprint", "knowledge_cutoff", "explicit_falsifier",
            "trial_budget", "resource_budget", "sealed_oos_id", "cost_model", "oos_seal",
        ):
            if not contract.get(key):
                errors.append(f"governor_metadata_missing:{key}")
        if not isinstance(contract.get("feature_tags"), list) or len(contract.get("feature_tags") or []) < 2:
            errors.append("feature_tags_invalid")
        try:
            if float(contract.get("orthogonality_score") or 0.0) < 0.60:
                errors.append("orthogonality_score_below_gate")
        except (TypeError, ValueError):
            errors.append("orthogonality_score_invalid")
        seal = contract.get("oos_seal") if isinstance(contract.get("oos_seal"), dict) else {}
        cutoff = str(contract.get("knowledge_cutoff") or "")
        seal_window = parse_window(seal.get("window"))
        try:
            cutoff_date = datetime.strptime(cutoff, "%Y%m%d")
        except ValueError:
            cutoff_date = None
            errors.append("knowledge_cutoff_invalid")
        if seal.get("state") != "SEALED_UNOBSERVED" or seal.get("one_shot") is not True:
            errors.append("oos_seal_policy_invalid")
        if seal_window != oos:
            errors.append("oos_seal_window_mismatch")
        if cutoff_date and oos and cutoff >= oos[0]:
            errors.append("oos_not_after_knowledge_cutoff")
        if oos and str(seal.get("not_before") or "") != oos[1]:
            errors.append("oos_not_before_mismatch")
        if contract.get("generated_by") in {
            "strategy_family_proposer_v2", "strategy_family_proposer_v3",
            "research_opportunity_compiler_v1",
        }:
            mechanism_spec = contract.get("mechanism_spec")
            if not isinstance(mechanism_spec, dict) or not mechanism_spec:
                errors.append("mechanism_spec_missing")
            elif stable_hash(mechanism_spec) != str(
                contract.get("mechanism_spec_sha256") or ""
            ):
                errors.append("mechanism_spec_sha256_mismatch")
            requirements = contract.get("data_requirements")
            requirements = requirements if isinstance(requirements, dict) else {}
            execution_pairs = requirements.get("execution_pairs") or []
            data_pairs = requirements.get("data_pairs") or []
            if execution_pairs != [execution_asset]:
                errors.append("execution_pairs_must_equal_hot_asset")
            if execution_asset not in data_pairs:
                errors.append("hot_asset_missing_from_data_pairs")
        if contract.get("generated_by") == "strategy_family_proposer_v3":
            mechanism_spec = contract.get("mechanism_spec") or {}
            dimensions = mechanism_spec.get("dimensions") or {}
            if mechanism_spec.get("grammar_version") != "bounded_compositional_mechanism_v3":
                errors.append("mechanism_grammar_version_mismatch")
            if sorted(contract.get("feature_tags") or []) != sorted(
                mechanism_spec.get("feature_tags") or []
            ):
                errors.append("mechanism_feature_tags_mismatch")
            data_pairs = (contract.get("data_requirements") or {}).get("data_pairs") or []
            semantic_sha = stable_hash({
                "asset": execution_asset,
                "timeframe": "1h",
                "dimensions": dimensions,
                "data_pairs": sorted(data_pairs),
            })
            if semantic_sha != str(contract.get("semantic_lineage_sha256") or ""):
                errors.append("semantic_lineage_sha256_mismatch")
            if semantic_sha != str(mechanism_spec.get("semantic_lineage_sha256") or ""):
                errors.append("mechanism_spec_semantic_lineage_mismatch")
            if str(contract.get("mechanism_lineage_id") or "") != f"mechanism_{semantic_sha[:20]}":
                errors.append("mechanism_lineage_id_mismatch")
            experiment_sha = stable_hash({
                "semantic_lineage_sha256": semantic_sha,
                "mechanism_spec_sha256": contract.get("mechanism_spec_sha256"),
                "development_window": windows.get("discovery"),
                "cost_model": contract.get("cost_model") or {},
            })
            if experiment_sha != str(contract.get("mechanism_experiment_sha256") or ""):
                errors.append("mechanism_experiment_sha256_mismatch")
        if contract.get("generated_by") == "research_opportunity_compiler_v1":
            mechanism_spec = contract.get("mechanism_spec") or {}
            dimensions = mechanism_spec.get("dimensions") or {}
            grammar_version = str(mechanism_spec.get("grammar_version") or "")
            if grammar_version not in {
                "typed_opportunity_compiler_v1",
                "typed_opportunity_compiler_v2",
                "typed_opportunity_compiler_v3",
                "deterministic_hypothesis_dsl_v1",
                "deterministic_hypothesis_dsl_v2",
            }:
                errors.append("typed_mechanism_grammar_version_mismatch")
            if sorted(contract.get("feature_tags") or []) != sorted(
                mechanism_spec.get("feature_tags") or []
            ):
                errors.append("typed_mechanism_feature_tags_mismatch")
            data_requirements = contract.get("data_requirements") or {}
            errors.extend(validate_research_data_time_contract(contract))
            sidecars = data_requirements.get("feature_sidecars") or []
            top_sidecars = contract.get("feature_sidecars") or []
            sidecar_required = bool(sidecars)
            if sidecar_required and (
                sidecars != top_sidecars or len(sidecars) != 1
            ):
                errors.append("feature_sidecar_contract_missing_or_mismatched")
            elif sidecar_required:
                sidecar = sidecars[0] if isinstance(sidecars[0], dict) else {}
                if sidecar.get("source") != "binance_vision_usdm_daily_metrics":
                    errors.append("feature_sidecar_source_invalid")
                if sidecar.get("source_period") != "5m":
                    errors.append("feature_sidecar_source_period_invalid")
                if sidecar.get("output_period") != "1h":
                    errors.append("feature_sidecar_output_period_invalid")
                if sidecar.get("availability_lag_buckets") != 1:
                    errors.append("feature_sidecar_lag_invalid")
                gap_policy = str(
                    sidecar.get("gap_policy") or "strict_fail_closed"
                )
                if gap_policy not in {
                    "strict_fail_closed", "exclude_incomplete_bucket",
                }:
                    errors.append("feature_sidecar_gap_policy_invalid")
                if (
                    gap_policy == "exclude_incomplete_bucket"
                    and sidecar.get("data_quality_schema_version")
                    != "feature_sidecar_data_quality_v2"
                ):
                    errors.append("feature_sidecar_data_quality_schema_invalid")
                if not re.fullmatch(
                    r"\d{4}-\d{2}-\d{2}",
                    str(sidecar.get("start_date") or ""),
                ) or not re.fullmatch(
                    r"\d{4}-\d{2}-\d{2}",
                    str(sidecar.get("end_date") or ""),
                ):
                    errors.append("feature_sidecar_window_invalid")
            elif sidecars != top_sidecars:
                errors.append("feature_sidecar_contract_mismatched")
            required_capabilities = set(
                data_requirements.get("required_worker_capabilities") or []
            )
            if sidecar_required:
                if not {
                    "futures_microstructure_sidecar_v1123_38",
                    "microstructure_source_quality_proof_v1123_38",
                    "microstructure_dataset_manifest_sha256_v1123_37",
                }.issubset(required_capabilities):
                    errors.append("feature_sidecar_capabilities_missing")
                if (
                    gap_policy == "exclude_incomplete_bucket"
                    and "futures_microstructure_sidecar_gap_exclusion_v1123_82"
                    not in required_capabilities
                ):
                    errors.append("feature_sidecar_gap_exclusion_capability_missing")
                minimum_worker_version = (
                    (1, 1, 23, 39)
                    if "freqtrade_python_module_launcher_v1123_39"
                    in required_capabilities
                    else (1, 1, 23, 38)
                )
                if gap_policy == "exclude_incomplete_bucket":
                    minimum_worker_version = max(
                        minimum_worker_version, (1, 1, 23, 82)
                    )
                if worker_version_tuple(
                    data_requirements.get("required_worker_version")
                ) < minimum_worker_version:
                    errors.append("feature_sidecar_worker_version_invalid")
            data_pairs = data_requirements.get("data_pairs") or []
            expected_family_sha = ""
            typed_dag_value = mechanism_spec.get("typed_mechanism_dag")
            typed_dag_present = bool(
                isinstance(typed_dag_value, dict) and typed_dag_value
            )
            if grammar_version in TYPED_DAG_GRAMMAR_VERSIONS and typed_dag_present:
                typed_dag = normalize_typed_mechanism_dag(typed_dag_value)
                typed_dag_sha = stable_hash(typed_dag)
                if typed_dag_sha != str(
                    mechanism_spec.get("typed_mechanism_dag_sha256") or ""
                ):
                    errors.append("typed_mechanism_dag_sha256_mismatch")
                expected_family_sha = stable_hash({
                    "identity_version": "typed_mechanism_identity_v1",
                    "market_type": "binance_usdm_futures_perpetual",
                    "timeframe": "1h",
                    "typed_mechanism_dag_sha256": typed_dag_sha,
                })
                semantic_sha = stable_hash({
                    "mechanism_family_lineage_sha256": expected_family_sha,
                    "execution_asset": execution_asset,
                })
                if semantic_sha != str(
                    mechanism_spec.get("asset_instance_sha256") or ""
                ):
                    errors.append("typed_asset_instance_sha256_mismatch")
                if semantic_sha != str(
                    mechanism_spec.get("semantic_lineage_sha256") or ""
                ):
                    errors.append("typed_spec_semantic_lineage_sha256_mismatch")
            else:
                semantic_sha = stable_hash({
                    "asset": execution_asset,
                    "timeframe": "1h",
                    "dimensions": dimensions,
                    "data_pairs": sorted(data_pairs),
                })
            if semantic_sha != str(contract.get("semantic_lineage_sha256") or ""):
                errors.append("typed_semantic_lineage_sha256_mismatch")
            if grammar_version == "typed_opportunity_compiler_v1":
                if expected_family_sha != str(
                    contract.get("mechanism_family_lineage_sha256") or ""
                ):
                    errors.append("typed_mechanism_family_lineage_sha256_mismatch")
                if expected_family_sha != str(
                    mechanism_spec.get("mechanism_family_lineage_sha256") or ""
                ):
                    errors.append(
                        "typed_spec_mechanism_family_lineage_sha256_mismatch"
                    )
                if str(contract.get("multiplicity_family_id") or "") != (
                    f"family_{expected_family_sha[:20]}"
                ):
                    errors.append("typed_multiplicity_family_id_mismatch")
                expected_experiment_sha = typed_execution_experiment_sha256(
                    asset_instance_sha256=semantic_sha,
                    compiler_experiment_sha256=mechanism_spec.get(
                        "mechanism_experiment_sha256"
                    ),
                    mechanism_spec_sha256=contract.get(
                        "mechanism_spec_sha256"
                    ),
                    development_window=windows.get("discovery"),
                    cost_model=contract.get("cost_model") or {},
                )
                if expected_experiment_sha != str(
                    contract.get("mechanism_experiment_sha256") or ""
                ):
                    errors.append("typed_execution_experiment_sha256_mismatch")
                if str(contract.get("mechanism_lineage_id") or "") != (
                    f"mechanism_{semantic_sha[:20]}"
                ):
                    errors.append("typed_mechanism_lineage_id_mismatch")
            if grammar_version in {
                "typed_opportunity_compiler_v2",
                "typed_opportunity_compiler_v3",
                "deterministic_hypothesis_dsl_v1",
                "deterministic_hypothesis_dsl_v2",
            }:
                if mechanism_spec.get("experiment_type") != "MECHANISM":
                    errors.append("typed_experiment_type_invalid")
                if mechanism_spec.get("selection_protocol") != (
                    "pre_registered_one_shot_no_parameter_search"
                ):
                    errors.append("typed_selection_protocol_invalid")
                if grammar_version in {
                    "typed_opportunity_compiler_v2",
                    "typed_opportunity_compiler_v3",
                } and not mechanism_spec.get("parent_candidate_ids"):
                    errors.append("typed_parent_candidate_ids_missing")
                for key in (
                    "mechanism_family_lineage_sha256",
                    "evidence_independence_class",
                    "multiplicity_family_id",
                    "family_trial_budget",
                ):
                    if not contract.get(key):
                        errors.append(f"typed_governance_metadata_missing:{key}")
                if int(contract.get("family_trial_count") or 0) >= int(
                    contract.get("family_trial_budget") or 0
                ):
                    errors.append("typed_mechanism_family_trial_budget_exhausted")
                if (
                    grammar_version == "typed_opportunity_compiler_v2"
                    and not typed_dag_present
                ):
                    expected_family_sha = stable_hash({
                        "market_type": "binance_usdm_futures_perpetual",
                        "timeframe": "1h",
                        "dimensions": dimensions,
                    })
                if expected_family_sha != str(
                    contract.get("mechanism_family_lineage_sha256") or ""
                ):
                    errors.append("typed_mechanism_family_lineage_sha256_mismatch")
                if (
                    grammar_version in {
                        "typed_opportunity_compiler_v3",
                        "deterministic_hypothesis_dsl_v1",
                        "deterministic_hypothesis_dsl_v2",
                    }
                    and expected_family_sha != str(
                        mechanism_spec.get(
                            "mechanism_family_lineage_sha256"
                        ) or ""
                    )
                ):
                    errors.append(
                        "typed_spec_mechanism_family_lineage_sha256_mismatch"
                    )
                if str(contract.get("multiplicity_family_id") or "") != (
                    f"family_{expected_family_sha[:20]}"
                ):
                    errors.append("typed_multiplicity_family_id_mismatch")
                expected_experiment_sha = (
                    typed_execution_experiment_sha256(
                        asset_instance_sha256=semantic_sha,
                        compiler_experiment_sha256=mechanism_spec.get(
                            "mechanism_experiment_sha256"
                        ),
                        mechanism_spec_sha256=contract.get(
                            "mechanism_spec_sha256"
                        ),
                        development_window=windows.get("discovery"),
                        cost_model=contract.get("cost_model") or {},
                    )
                    if grammar_version in TYPED_DAG_GRAMMAR_VERSIONS
                    else stable_hash({
                        "semantic_lineage_sha256": semantic_sha,
                        "mechanism_spec_sha256": contract.get(
                            "mechanism_spec_sha256"
                        ),
                        "development_window": windows.get("discovery"),
                        "cost_model": contract.get("cost_model") or {},
                    })
                )
                if expected_experiment_sha != str(
                    contract.get("mechanism_experiment_sha256") or ""
                ):
                    errors.append("typed_execution_experiment_sha256_mismatch")
                if str(contract.get("mechanism_lineage_id") or "") != (
                    f"mechanism_{semantic_sha[:20]}"
                ):
                    errors.append("typed_mechanism_lineage_id_mismatch")
            if grammar_version == "typed_opportunity_compiler_v3":
                parent_ids = sorted(
                    str(value)
                    for value in mechanism_spec.get("parent_candidate_ids") or []
                )
                if parent_ids != sorted(
                    str(value) for value in contract.get("parent_candidate_ids") or []
                ):
                    errors.append("typed_parent_candidate_ids_mismatch")
                proof = contract.get("parent_failure_proof") or []
                proof_ids = sorted(
                    str(row.get("candidate_id") or "")
                    for row in proof
                    if isinstance(row, dict)
                )
                if proof_ids != parent_ids:
                    errors.append("typed_parent_failure_proof_mismatch")
                expected_failure_sha = stable_hash({
                    "operator": mechanism_spec.get(
                        "failure_conditioned_operator"
                    ) or {},
                    "parents": [
                        {
                            "candidate_id": row.get("candidate_id"),
                            "alpha": row.get("alpha"),
                            "classification": row.get(
                                "failure_classification"
                            ),
                        }
                        for row in proof
                        if isinstance(row, dict)
                    ],
                })
                if expected_failure_sha != str(
                    mechanism_spec.get("failure_condition_sha256") or ""
                ):
                    errors.append("typed_failure_condition_sha256_mismatch")
            if grammar_version in {
                "deterministic_hypothesis_dsl_v1",
                "deterministic_hypothesis_dsl_v2",
            }:
                execution_contract = mechanism_spec.get("execution_contract")
                try:
                    normalized_execution_contract = validate_execution_contract(
                        execution_contract
                    )
                except ContractError as exc:
                    errors.append(f"execution_contract_invalid:{exc}")
                    normalized_execution_contract = {}
                execution_sha = (
                    stable_hash(normalized_execution_contract)
                    if normalized_execution_contract else ""
                )
                if execution_sha != str(
                    mechanism_spec.get("execution_contract_sha256") or ""
                ):
                    errors.append("execution_contract_sha256_mismatch")
                if execution_sha != str(
                    contract.get("execution_contract_sha256") or ""
                ):
                    errors.append("contract_execution_contract_sha256_mismatch")
                if str(mechanism_spec.get("admission_id") or "") != str(
                    contract.get("admission_id") or ""
                ):
                    errors.append("admission_id_mismatch")
                if stable_hash(
                    mechanism_spec.get("admission_contract") or {}
                ) != str(
                    mechanism_spec.get("admission_contract_sha256") or ""
                ):
                    errors.append("admission_contract_sha256_mismatch")
                for key in (
                    "admission_contract_sha256",
                    "builder_translation_contract_sha256",
                ):
                    value = str(mechanism_spec.get(key) or "")
                    if not re.fullmatch(r"[0-9a-f]{64}", value):
                        errors.append(f"{key}_invalid")
                    if value != str(contract.get(key) or ""):
                        errors.append(f"contract_{key}_mismatch")
                if stable_hash(
                    mechanism_spec.get("builder_translation_contract") or {}
                ) != str(
                    mechanism_spec.get(
                        "builder_translation_contract_sha256"
                    ) or ""
                ):
                    errors.append("builder_translation_contract_sha256_mismatch")
    if artifact.is_file() and contract.get("strategy_class"):
        _, ast_errors = artifact_ast_checks(artifact, str(contract["strategy_class"]))
        errors.extend(ast_errors)
    return {
        **contract,
        "contract_path": str(path),
        "contract_sha256_actual": sha256_file(path),
        "artifact_path": str(artifact),
        "artifact_sha256_actual": artifact_hash,
        "loadable_contract": not errors,
        "validation_errors": sorted(set(errors)),
    }


def load_contracts() -> list[dict[str, Any]]:
    return [validate_contract(path) for path in sorted(CANDIDATES.glob("*.contract.json"))]


def _contract_mechanism_family_signature(contract: dict[str, Any]) -> tuple[str, str]:
    """Derive the asset-independent family identity used by the compiler.

    Older package contracts may predate the explicit replication fields.  The
    runtime projection can still recover their identity from the typed DAG or
    legacy dimensions without rewriting the package or its historical hash.
    """
    spec = contract.get("mechanism_spec")
    spec = spec if isinstance(spec, dict) else {}
    dimensions = spec.get("dimensions")
    dimensions = dimensions if isinstance(dimensions, dict) else {}
    if dimensions:
        normalized_dimensions = {
            str(key): str(value)
            for key, value in sorted(dimensions.items())
        }
        return (
            "dimensions",
            stable_hash({
                "market_type": "binance_usdm_futures_perpetual",
                "timeframe": "1h",
                "dimensions": normalized_dimensions,
            }),
        )
    dag = spec.get("typed_mechanism_dag") or contract.get("typed_mechanism_dag")
    if isinstance(dag, dict) and dag:
        return (
            "typed_dag",
            stable_hash(normalize_typed_mechanism_dag(dag)),
        )
    family = str(contract.get("mechanism_family_lineage_sha256") or "")
    return ("declared_family", family) if family else ("", "")


def annotate_asset_transfer_identity(
    contracts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Align legacy package projections with compiler replication semantics.

    This is a derived runtime annotation only.  It never changes the package
    bytes, contract hash, historical evidence, or economic gate.
    """
    origins: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for contract in contracts:
        asset = str(
            contract.get("execution_asset")
            or contract.get("hot_asset")
            or HOT_ASSET
        )
        if asset != HOT_ASSET:
            continue
        signature = _contract_mechanism_family_signature(contract)
        if signature[1]:
            origins.setdefault(signature, []).append(contract)
    for candidates in origins.values():
        candidates.sort(key=lambda item: str(item.get("candidate_id") or ""))

    for contract in contracts:
        asset = str(
            contract.get("execution_asset")
            or contract.get("hot_asset")
            or HOT_ASSET
        )
        if asset == HOT_ASSET:
            continue
        signature = _contract_mechanism_family_signature(contract)
        origin = (origins.get(signature) or [None])[0]
        if not origin:
            continue
        contract.update({
            "evidence_independence_class": (
                "ASSET_TRANSFER_REPLICATION_NOT_NEW_MECHANISM"
            ),
            "replication_of_candidate_id": origin.get("candidate_id"),
            "experiment_type": "ASSET_REPLICATION",
            "asset_replication_identity_derived": True,
            "asset_replication_identity_basis": {
                "schema_version": "asset_transfer_identity_projection_v1",
                "origin_asset": HOT_ASSET,
                "origin_candidate_id": origin.get("candidate_id"),
                "family_signature_type": signature[0],
                "family_signature": signature[1],
            },
        })
    return contracts


def task_attempt_projection(row: dict[str, Any]) -> dict[str, Any]:
    params = row.get("params") if isinstance(row.get("params"), dict) else {}
    identity_keys = (
        "candidate_id",
        "candidate_stage",
        "admission_contract_sha256",
        "builder_translation_contract_sha256",
        "execution_contract_sha256",
        "mechanism_spec_sha256",
        "strategy_file_sha256",
        "strategy_artifact_sha256",
        "strategy_contract_sha256",
        "timerange",
        "dependency_readiness_fingerprint",
        "continuity_fingerprint",
        "post_continuity_rerun",
        "research_input_artifact_revision",
        "metadata_preflight_observability",
        "target_pair",
        "pair",
        "hot_asset",
        "asset",
        "timeframe",
        "windows",
        "data_requirements",
        "data_pairs",
        "informative_pairs",
        "feature_sidecars",
        "required_market_inputs",
        "time_boundary_contract",
        "mechanism_family_lineage_sha256",
        "semantic_lineage_sha256",
        "asset_instance_sha256",
        "mechanism_lineage_id",
        "mechanism_experiment_sha256",
        "experiment_type",
        "evidence_independence_class",
        "replication_of_candidate_id",
        "reopen_of_candidate_id",
        "research_reopen_reason",
        "reopen_reason",
        "logical_research_lineage_key",
        "research_identity_contract_version",
    )
    metadata = params.get("deterministic_validator_metadata")
    metadata_projection = (
        {
            key: metadata.get(key)
            for key in (
                "candidate_id",
                "strategy_contract_sha256",
                "execution_contract_sha256",
                "execution_contract_revision",
                "implementation_release",
                "bundle_sha256",
                "raw_exchange_info_sha256",
            )
            if key in metadata
        }
        if isinstance(metadata, dict)
        else {}
    )
    projected_params = {key: params.get(key) for key in identity_keys if key in params}
    if metadata_projection:
        # Keep only immutable, non-sensitive metadata-contract identity needed
        # to distinguish a governed correction from a blind replay.
        projected_params["deterministic_validator_metadata"] = metadata_projection
    return {
        "task_id": row.get("task_id"),
        "status": row.get("status"),
        "timestamp": row.get("timestamp"),
        "created_at": row.get("created_at"),
        "completed_at": row.get("completed_at"),
        "result_timestamp": row.get("result_timestamp"),
        "result_seen": row.get("result_seen"),
        "result_details": row.get("result_details"),
        "failure_reason": row.get("failure_reason"),
        "params": projected_params,
    }


def latest_task_rows() -> dict[tuple[str, str], dict[str, Any]]:
    result = read_jsonl_tail(TASKS, limit=12000, max_bytes=32 * 1024 * 1024, include_recovered=True)
    by_task: dict[str, dict[str, Any]] = {}
    for row in result.get("records") or []:
        task_id = str(row.get("task_id") or "")
        if not task_id:
            continue
        previous = by_task.get(task_id) or {}
        merged = dict(previous)
        merged.update(row)
        if not isinstance(row.get("params"), dict) and isinstance(previous.get("params"), dict):
            merged["params"] = previous["params"]
        by_task[task_id] = merged
    result_rows = read_jsonl_tail(
        RESULTS, limit=12000, max_bytes=64 * 1024 * 1024, include_recovered=True
    )
    for row in result_rows.get("records") or []:
        task_id = str(row.get("task_id") or "")
        if task_id not in by_task:
            continue
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        result_status = str(
            row.get("result_status") or row.get("status") or details.get("result_status") or ""
        ).lower()
        if result_status:
            by_task[task_id]["status"] = result_status
            by_task[task_id]["result_seen"] = True
            by_task[task_id]["result_timestamp"] = (
                row.get("completed_at") or row.get("timestamp") or row.get("created_at")
            )
            by_task[task_id]["failure_reason"] = (
                row.get("failure_reason") or details.get("failure_reason") or ""
            )
            by_task[task_id]["result_details"] = details
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in by_task.values():
        params = row.get("params") if isinstance(row.get("params"), dict) else {}
        candidate_id = str(params.get("candidate_id") or row.get("candidate_id") or "")
        stage = str(params.get("candidate_stage") or row.get("candidate_stage") or "")
        if candidate_id and stage:
            grouped.setdefault((candidate_id, stage), []).append(row)
    for key, rows in grouped.items():
        rows.sort(key=lambda row: str(row.get("timestamp") or row.get("created_at") or ""))
        dependency_fingerprints = [
            str((row.get("params") or {}).get("dependency_readiness_fingerprint") or "")
            for row in rows
            if isinstance(row.get("params"), dict)
            and (row.get("params") or {}).get("dependency_readiness_fingerprint")
        ]
        latest[key] = {
            **rows[-1],
            "_attempt_count": len(rows),
            "_attempt_rows": [task_attempt_projection(row) for row in rows],
            "_dependency_attempt_fingerprints": dependency_fingerprints,
        }
    return latest


def causal_attempt_rows(
    task: dict[str, Any],
    *,
    continuity_fingerprint: str,
    proof_completed_at: str,
    artifact_sha256: str,
    contract_sha256: str,
    timerange: str,
) -> list[dict[str, Any]]:
    """Return exact-identity attempts causally downstream of one prerequisite proof."""
    attempts: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in task.get("_attempt_rows") or []:
        params = row.get("params") if isinstance(row.get("params"), dict) else {}
        task_id = str(row.get("task_id") or "")
        if not task_id or task_id in seen:
            continue
        task_artifact = str(
            params.get("strategy_file_sha256")
            or params.get("strategy_artifact_sha256")
            or ""
        )
        if (
            task_artifact != artifact_sha256
            or str(params.get("strategy_contract_sha256") or "") != contract_sha256
            or str(params.get("timerange") or "") != timerange
        ):
            continue
        explicit_proof = bool(continuity_fingerprint) and bool(
            params.get("post_continuity_rerun")
        ) and str(
            params.get("continuity_fingerprint") or ""
        ) == continuity_fingerprint
        attempt_time = str(row.get("created_at") or row.get("timestamp") or "")
        after_proof = bool(
            proof_completed_at and attempt_time and attempt_time > proof_completed_at
        )
        if explicit_proof or after_proof:
            attempts.append(row)
            seen.add(task_id)
    attempts.sort(
        key=lambda row: str(row.get("created_at") or row.get("timestamp") or "")
    )
    return attempts


def latest_evidence_rows() -> dict[tuple[str, str], dict[str, Any]]:
    projection = canonical_evidence_projection()
    return projection["latest_by_candidate_stage"]


def canonical_evidence_projection() -> dict[str, Any]:
    result = read_jsonl_tail(
        STRUCTURED, limit=12000, max_bytes=64 * 1024 * 1024, include_recovered=True
    )
    return canonicalize_records(result.get("records") or [])


def all_economic_evidence_rows() -> list[dict[str, Any]]:
    """Return every canonical execution so identity matching is not candidate-ID bound."""
    projection = canonical_evidence_projection()
    return [
        row for row in projection.get("records") or []
        if isinstance(row, dict) and is_economic_execution(row)
    ]


def continuity_rows() -> list[dict[str, Any]]:
    result = read_jsonl_tail(
        CONTINUITY_LEDGER,
        limit=4000,
        max_bytes=32 * 1024 * 1024,
        include_recovered=True,
    )
    rows = [
        row for row in result.get("records") or [] if isinstance(row, dict)
    ]
    snapshot = read_json(CONTINUITY_STATE)
    if snapshot and not any(
        str(row.get("continuity_absorption_key") or "")
        == str(snapshot.get("continuity_absorption_key") or "")
        for row in rows
    ):
        rows.append(snapshot)
    return rows


def matching_continuity_state(
    rows: list[dict[str, Any]],
    *,
    candidate_id: str,
    artifact_sha256: str,
    contract_sha256: str,
    timerange: str,
) -> dict[str, Any]:
    for row in reversed(rows):
        if (
            str(row.get("candidate_id") or "") == candidate_id
            and str(row.get("strategy_artifact_sha256") or "") == artifact_sha256
            and str(row.get("strategy_contract_sha256") or "") == contract_sha256
            and str(row.get("timerange") or "") == timerange
        ):
            return row
    return {}


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def evaluate(row: dict[str, Any], contract: dict[str, Any], stage: str) -> dict[str, Any]:
    gates = (contract.get("gates") or {}).get(stage) or {}
    trades = int(row.get("total_trades") or row.get("closed_trades") or 0)
    net = safe_float(row.get("net_pnl") if row.get("net_pnl") is not None else row.get("profit_total_abs"))
    profit_factor = safe_float(row.get("profit_factor"))
    drawdown = safe_float(row.get("max_drawdown"))
    if drawdown > 1:
        drawdown /= 100.0
    unknown = safe_float(row.get("exit_reason_unknown_ratio"), 1.0)
    stake = safe_float(contract.get("stake_amount"), 100.0)
    slippage = safe_float(contract.get("slippage_assumption"), 0.0)
    stress_net = net - (trades * 2 * stake * slippage)
    data_continuity = row.get("data_continuity_gate")
    data_continuity = data_continuity if isinstance(data_continuity, dict) else {}
    data_continuity_passed = (
        bool(data_continuity.get("passed"))
        if "passed" in data_continuity
        else True
    )
    checks = {
        "sample_thickness": trades >= int(gates.get("minimum_trades") or 0),
        "profit_factor": profit_factor >= safe_float(gates.get("minimum_profit_factor")),
        "net_after_fee": net > safe_float(gates.get("minimum_net_pnl")),
        "slippage_stress_net": stress_net > safe_float(gates.get("minimum_slippage_stress_net")),
        "drawdown": drawdown <= safe_float(gates.get("maximum_drawdown"), 1.0),
        "exit_reason_completeness": unknown <= safe_float(gates.get("maximum_unknown_exit_ratio"), 1.0),
        "data_continuity": data_continuity_passed,
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "metrics": {
            "total_trades": trades,
            "net_after_fee": net,
            "profit_factor": profit_factor,
            "max_drawdown": drawdown,
            "unknown_exit_ratio": unknown,
            "slippage_stress_net": round(stress_net, 8),
            "data_continuity": data_continuity,
        },
        "source_task_id": row.get("source_task_id") or row.get("task_id"),
        "evidence_ref": row.get("evidence_ref") or row.get("source_evidence"),
        "canonical_execution_id": row.get("canonical_execution_id"),
        "observed_at": row.get("canonical_observed_at") or row.get("timestamp"),
        "canonical_source": row.get("canonical_source"),
    }


def stage_state(
    contract: dict[str, Any],
    tasks: dict,
    evidence: dict,
    continuity_proofs: list[dict[str, Any]] | None = None,
    economic_observations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    candidate_id = str(contract.get("candidate_id") or "")
    execution_asset = str(contract.get("hot_asset") or HOT_ASSET)
    artifact_sha = str(contract.get("artifact_sha256_actual") or contract.get("artifact_sha256") or "")
    windows = contract.get("windows") if isinstance(contract.get("windows"), dict) else {}
    continuity_state = matching_continuity_state(
        continuity_proofs if continuity_proofs is not None else continuity_rows(),
        candidate_id=candidate_id,
        artifact_sha256=artifact_sha,
        contract_sha256=str(contract.get("contract_sha256_actual") or ""),
        timerange=str(windows.get("discovery") or ""),
    )
    published_artifact = published_research_artifact_for_contract(contract)
    published_revision = (
        research_artifact_revision_key(published_artifact)
        if published_artifact
        else ""
    )
    all_task_attempts: list[dict[str, Any]] = []
    seen_task_ids: set[str] = set()
    for group in tasks.values():
        if not isinstance(group, dict):
            continue
        for row in group.get("_attempt_rows") or [group]:
            if not isinstance(row, dict):
                continue
            task_id = str(row.get("task_id") or "")
            if task_id and task_id in seen_task_ids:
                continue
            if task_id:
                seen_task_ids.add(task_id)
            all_task_attempts.append(row)
    all_task_attempts.sort(
        key=lambda row: str(row.get("created_at") or row.get("timestamp") or "")
    )
    economic_observations = (
        economic_observations
        if economic_observations is not None
        else all_economic_evidence_rows()
    )
    logical_match_stages = {
        "discovery",
        "oos_validation",
        "post_validation_review",
    }
    logical_exception = research_identity_has_explicit_exception(contract)

    def exact_task_match(
        row: dict[str, Any],
        *,
        stage: str,
        expected_timerange: str,
        expected_contract_shas: set[str],
        strict: bool,
    ) -> bool:
        params = row.get("params") if isinstance(row.get("params"), dict) else {}
        task_sha = str(
            params.get("strategy_file_sha256")
            or params.get("strategy_artifact_sha256")
            or ""
        )
        task_timerange = str(params.get("timerange") or "")
        task_contract_sha = str(params.get("strategy_contract_sha256") or "")
        if (strict and task_sha != artifact_sha) or (
            task_sha and task_sha != artifact_sha
        ):
            return False
        if expected_timerange and stage != "walk_forward" and (
            task_timerange != expected_timerange
            if strict
            else bool(task_timerange) and task_timerange != expected_timerange
        ):
            return False
        if (strict and task_contract_sha not in expected_contract_shas) or (
            task_contract_sha and task_contract_sha not in expected_contract_shas
        ):
            return False
        return True

    def matching_task(stage: str) -> dict[str, Any]:
        strict = contract.get("generated_by") in {
            "strategy_family_proposer_v1", "strategy_family_proposer_v2",
            "strategy_family_proposer_v3",
            "research_opportunity_compiler_v1",
        }
        expected_timerange = str(
            windows.get(stage)
            or (
                windows.get("oos_validation")
                if stage in {"lookahead_analysis", "recursive_analysis", "walk_forward"}
                else ""
            )
        )
        expected_contract_sha = str(contract.get("contract_sha256_actual") or "")
        accepted_task_contract_shas = {expected_contract_sha}
        supersedes = str(contract.get("supersedes_contract_sha256") or "")
        prior_execution_compatible = str(
            contract.get("execution_contract_revision_reason") or ""
        ) in {"active_topology_retired_worker_migration"}
        if supersedes and prior_execution_compatible:
            accepted_task_contract_shas.add(supersedes)
        matching_rows: list[dict[str, Any]] = []
        match_basis: list[str] = []
        for row in all_task_attempts:
            logical_match = bool(
                stage in logical_match_stages
                and not logical_exception
                and research_identity_match(
                    contract,
                    row,
                    stage=stage,
                    timerange=expected_timerange,
                )
            )
            if logical_match:
                matching_rows.append(row)
                match_basis.append("logical_research_identity_v2")
                continue
            if exact_task_match(
                row,
                stage=stage,
                expected_timerange=expected_timerange,
                expected_contract_shas=accepted_task_contract_shas,
                strict=strict,
            ):
                matching_rows.append(row)
                match_basis.append("candidate_artifact_contract_exact")
        if not matching_rows:
            return {}
        task = {
            **matching_rows[-1],
            "_attempt_rows": matching_rows,
            "_attempt_count": len(matching_rows),
            "_dependency_attempt_fingerprints": [
                str((row.get("params") or {}).get("dependency_readiness_fingerprint"))
                for row in matching_rows
                if isinstance(row.get("params"), dict)
                and (row.get("params") or {}).get("dependency_readiness_fingerprint")
            ],
            "_research_identity_match_basis": sorted(set(match_basis)),
        }
        return task

    def matching_evidence(stage: str) -> dict[str, Any]:
        strict = contract.get("generated_by") in {
            "strategy_family_proposer_v1", "strategy_family_proposer_v2",
            "strategy_family_proposer_v3",
            "research_opportunity_compiler_v1",
        }
        expected_timerange = str(windows.get(stage) or "")
        expected_contract_sha = str(contract.get("contract_sha256_actual") or "")
        accepted_contract_shas = {expected_contract_sha}
        supersedes = contract.get("supersedes_contract_sha256")
        backward_compatible_revision = str(
            contract.get("execution_contract_revision_reason") or ""
        ) in {
            "active_topology_retired_worker_migration",
        }
        if supersedes and backward_compatible_revision:
            accepted_contract_shas.add(str(supersedes))
        if backward_compatible_revision:
            accepted_contract_shas.update(
                str(value)
                for value in contract.get("superseded_contract_sha256s") or []
                if value
            )
        accepted_contract_shas.discard("")
        evidence_rows: list[dict[str, Any]] = []
        seen_evidence: set[str] = set()
        for row in [*economic_observations]:
            if not isinstance(row, dict):
                continue
            identity = str(
                row.get("canonical_execution_id")
                or row.get("evidence_instance_id")
                or row.get("evidence_ref")
                or stable_hash(row)
            )
            if identity in seen_evidence:
                continue
            seen_evidence.add(identity)
            evidence_rows.append(row)
        evidence_group = evidence.get((candidate_id, stage)) or {}
        for row in evidence_group.get("_evidence_rows") or [evidence_group]:
            if not isinstance(row, dict):
                continue
            identity = str(
                row.get("canonical_execution_id")
                or row.get("evidence_instance_id")
                or row.get("evidence_ref")
                or stable_hash(row)
            )
            if identity in seen_evidence:
                continue
            seen_evidence.add(identity)
            evidence_rows.append(row)
        evidence_rows.sort(
            key=lambda row: str(
                row.get("canonical_observed_at")
                or row.get("timestamp")
                or row.get("completed_at")
                or ""
            )
        )
        for row in reversed(evidence_rows):
            if not is_economic_execution(row):
                continue
            logical_match = bool(
                stage in logical_match_stages
                and not logical_exception
                and research_identity_match(
                    contract,
                    row,
                    stage=stage,
                    timerange=expected_timerange,
                )
            )
            if logical_match:
                matched = dict(row)
                matched["_research_identity_match_basis"] = (
                    "logical_research_identity_v2"
                )
                return matched
            row_sha = str(row.get("strategy_artifact_sha256") or "")
            row_contract_sha = str(row.get("strategy_contract_sha256") or "")
            if (strict and row_sha != artifact_sha) or (
                row_sha and row_sha != artifact_sha
            ):
                continue
            if expected_timerange and str(row.get("timerange") or "") != expected_timerange:
                continue
            if (strict and row_contract_sha not in accepted_contract_shas) or (
                row_contract_sha and row_contract_sha not in accepted_contract_shas
            ):
                continue
            return row
        return {}

    def contract_revision_recovery_state(
        task: dict[str, Any], stage: str
    ) -> dict[str, Any]:
        """Release a completed attempt when its immutable contract was revised.

        A materialized candidate can receive a deterministic contract revision
        while an older Worker attempt is still the newest observed result.  The
        old result remains historical evidence, but it cannot satisfy the new
        contract.  Without this bounded transition the candidate sits forever
        in ``*_AWAITING_EVIDENCE`` and blocks unrelated eligible research.
        """
        status = str(task.get("status") or "").lower()
        if status not in {"completed", "success"}:
            return {}
        expected_timerange = str(
            windows.get(stage)
            or (
                windows.get("oos_validation")
                if stage in {"lookahead_analysis", "recursive_analysis", "walk_forward"}
                else ""
            )
        )
        current_contract_sha = str(contract.get("contract_sha256_actual") or "")
        current_artifact_sha = artifact_sha
        attempts = task.get("_attempt_rows") or [task]
        current_attempt = False
        prior_contracts: set[str] = set()
        for attempt in attempts:
            params = attempt.get("params") if isinstance(attempt, dict) else {}
            params = params if isinstance(params, dict) else {}
            attempt_artifact = str(
                params.get("strategy_file_sha256")
                or params.get("strategy_artifact_sha256")
                or ""
            )
            attempt_contract = str(params.get("strategy_contract_sha256") or "")
            attempt_timerange = str(params.get("timerange") or "")
            if (
                attempt_artifact == current_artifact_sha
                and attempt_contract == current_contract_sha
                and (
                    not expected_timerange
                    or attempt_timerange == expected_timerange
                )
            ):
                current_attempt = True
            elif attempt_contract:
                prior_contracts.add(attempt_contract)
        if current_attempt or not prior_contracts or not current_contract_sha:
            return {}
        return {
            "stage": "DISCOVERY_RETRY_READY"
            if stage == "discovery"
            else "OOS_RETRY_READY",
            "dispatch_ready": True,
            "candidate_stage": stage,
            "retry_generation": int(task.get("_attempt_count") or 1) + 1,
            "previous_task_id": task.get("task_id"),
            "previous_contract_sha256": sorted(prior_contracts)[-1],
            "current_contract_sha256": current_contract_sha,
            "retry_policy": "bounded_contract_revision_recovery_v1",
            "revision_reason": "completed_result_bound_to_superseded_contract",
            "economic_evidence": False,
        }

    def discovery_continuity_recovery_state(
        discovery_task: dict[str, Any],
        evaluations: dict[str, Any],
        *,
        trigger: str,
        input_gap: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Route a failed frozen discovery through the exact continuity lane.

        This is intentionally shared by evidence-level continuity failures and
        input-manifest failures.  A valid exact-window proof is the sole
        reopen signal; generic data-backfill success is never substituted for
        the declared mark/funding contract.
        """
        repair = matching_task("data_continuity_repair")
        repair_status = str(repair.get("status") or "").lower()
        repair_revision = task_research_artifact_revision_key(repair)
        artifact_revision_changed = bool(
            published_revision and repair_revision != published_revision
        )
        proof_matches = bool(
            continuity_state.get("continuity_gate_passed") is True
            and continuity_state.get("evidence_file_verified") is True
            and str(continuity_state.get("candidate_id") or "") == candidate_id
            and str(continuity_state.get("strategy_artifact_sha256") or "")
            == artifact_sha
            and str(continuity_state.get("strategy_contract_sha256") or "")
            == str(contract.get("contract_sha256_actual") or "")
            and str(continuity_state.get("timerange") or "")
            == str(windows.get("discovery") or "")
            and (
                not published_revision
                or str(
                    continuity_state.get("research_input_artifact_revision") or ""
                ) == published_revision
            )
        )
        continuity_summary = {
            "proof_matches_candidate": proof_matches,
            "continuity_gate_passed": bool(
                continuity_state.get("continuity_gate_passed")
            ),
            "continuity_fingerprint": continuity_state.get(
                "continuity_fingerprint"
            ),
            "evidence_ref": continuity_state.get("evidence_ref"),
            "component_pass": continuity_state.get("component_pass") or {},
            "source_task_id": continuity_state.get("task_id"),
            "research_input_artifact_revision": continuity_state.get(
                "research_input_artifact_revision"
            ),
        }
        common = {
            "continuity_trigger": trigger,
            "continuity_proof": continuity_summary,
        }
        if input_gap:
            common["informative_input_gap"] = input_gap
        if not repair:
            return {
                "stage": "DISCOVERY_DATA_CONTINUITY_REPAIR_READY",
                "dispatch_ready": True,
                "candidate_stage": "data_continuity_repair",
                "repair_generation": 1,
                "evaluations": evaluations,
                "wait_reason": (
                    str(input_gap.get("reason") or "")
                    if input_gap
                    else "ohlcv_funding_mark_continuity_not_proven"
                ),
                "repair_owner": "Hub worker-package data continuity capability",
                "research_input_artifact_revision": published_revision,
                **common,
            }
        if repair_status in ACTIVE_TASK_STATES:
            return {
                "stage": "DISCOVERY_DATA_CONTINUITY_REPAIR_ACTIVE",
                "dispatch_ready": False,
                "candidate_stage": "data_continuity_repair",
                "evaluations": evaluations,
                **common,
            }
        all_repair_attempts = repair.get("_attempt_rows") or []
        if published_revision:
            repair_attempts = sum(
                1
                for row in all_repair_attempts
                if str((row.get("params") or {}).get("research_input_artifact_revision") or "")
                == published_revision
            )
        else:
            repair_attempts = int(repair.get("_attempt_count") or 0)
        repair_failure = str(repair.get("failure_reason") or "")
        latest_repair_generation = 0
        repair_params = repair.get("params") if isinstance(repair.get("params"), dict) else {}
        try:
            latest_repair_generation = int(repair_params.get("repair_generation") or 0)
        except (TypeError, ValueError):
            latest_repair_generation = 0
        next_repair_generation = max(repair_attempts + 1, latest_repair_generation + 1, 1)
        if artifact_revision_changed:
            return {
                "stage": "DISCOVERY_DATA_CONTINUITY_REPAIR_READY",
                "dispatch_ready": True,
                "candidate_stage": "data_continuity_repair",
                "repair_generation": 1,
                "evaluations": evaluations,
                "wait_reason": "research_input_artifact_revision_changed",
                "repair_owner": "Hub formal research artifact publication",
                "recovery_trigger": "research_input_artifact_revision_changed",
                "research_input_artifact_revision": published_revision,
                "previous_research_input_artifact_revision": repair_revision,
                **common,
            }
        if (
            repair_status in {"failed", "partial"}
            and repair_attempts < 2
            and repair_failure == "futures_data_continuity_incomplete:mark"
        ):
            return {
                "stage": "DISCOVERY_DATA_CONTINUITY_REPAIR_RETRY_READY",
                "dispatch_ready": True,
                "candidate_stage": "data_continuity_repair",
                "repair_generation": repair_attempts + 1,
                "evaluations": evaluations,
                "wait_reason": repair_failure,
                "repair_owner": "worker markPriceKlines official API gap repair",
                **common,
            }
        if proof_matches:
            continuity_fingerprint = str(
                continuity_state.get("continuity_fingerprint") or ""
            )
            post_continuity_attempts = causal_attempt_rows(
                discovery_task,
                continuity_fingerprint=continuity_fingerprint,
                proof_completed_at=str(
                    repair.get("result_timestamp")
                    or repair.get("completed_at")
                    or ""
                ),
                artifact_sha256=artifact_sha,
                contract_sha256=str(contract.get("contract_sha256_actual") or ""),
                timerange=str(windows.get("discovery") or ""),
            )
            post_continuity_attempt_count = len(post_continuity_attempts)
            if not post_continuity_attempts:
                return {
                    "stage": "DISCOVERY_RETRY_READY_AFTER_CONTINUITY",
                    "dispatch_ready": True,
                    "candidate_stage": "discovery",
                    "retry_generation": 1,
                    "post_continuity_attempt_count": 0,
                    "evaluations": evaluations,
                    **common,
                }
            latest_post_continuity = post_continuity_attempts[-1]
            discovery_status = str(
                latest_post_continuity.get("status") or ""
            ).lower()
            if discovery_status in ACTIVE_TASK_STATES:
                retry_stage = "DISCOVERY_RETRY_ACTIVE_AFTER_CONTINUITY"
            elif discovery_status in {"completed", "success"}:
                retry_stage = "DISCOVERY_RETRY_AWAITING_EVIDENCE"
            else:
                retry_stage = "DISCOVERY_RETRY_ENGINEERING_REPAIR"
            return {
                "stage": retry_stage,
                "dispatch_ready": False,
                "candidate_stage": "discovery",
                "retry_generation": post_continuity_attempt_count,
                "post_continuity_attempt_count": post_continuity_attempt_count,
                "post_continuity_task_id": latest_post_continuity.get("task_id"),
                "evaluations": evaluations,
                **common,
            }
        return {
            "stage": "DISCOVERY_DATA_CONTINUITY_ENGINEERING_REPAIR",
            "dispatch_ready": False,
            "candidate_stage": "data_continuity_repair",
            "evaluations": evaluations,
            "wait_reason": (
                repair.get("failure_reason")
                or "continuity_result_not_sha_verified_or_incomplete"
            ),
            **common,
        }

    def historical_evidence_for_invalid_contract(stage: str) -> dict[str, Any]:
        """Find a sealed canonical observation without trusting a stale contract."""
        expected_timerange = str(windows.get(stage) or "")
        candidates: list[dict[str, Any]] = []
        for row in economic_observations:
            if not isinstance(row, dict) or not is_economic_execution(row):
                continue
            if str(row.get("candidate_id") or "") != candidate_id:
                continue
            if str(row.get("candidate_stage") or "discovery") != stage:
                continue
            row_artifact = str(row.get("strategy_artifact_sha256") or "")
            if not row_artifact or row_artifact != artifact_sha:
                continue
            row_timerange = str(row.get("timerange") or "")
            if expected_timerange and row_timerange != expected_timerange:
                continue
            candidates.append(row)
        candidates.sort(
            key=lambda row: str(
                row.get("canonical_observed_at")
                or row.get("timestamp")
                or row.get("completed_at")
                or ""
            )
        )
        return candidates[-1] if candidates else {}

    if not contract.get("loadable_contract"):
        historical = historical_evidence_for_invalid_contract("discovery")
        if historical:
            historical_evaluation = evaluate(historical, contract, "discovery")
            historical_common = {
                "historical_contract_invalid": True,
                "historical_observation_identity": {
                    key: historical.get(key)
                    for key in (
                        "mechanism_family_lineage_sha256",
                        "semantic_lineage_sha256",
                        "asset_instance_sha256",
                        "asset",
                        "candidate_id",
                        "candidate_stage",
                        "timerange",
                        "strategy_artifact_sha256",
                        "evidence_independence_class",
                        "replication_of_candidate_id",
                        "experiment_type",
                    )
                    if historical.get(key)
                },
                "historical_evidence_ref": (
                    historical.get("evidence_instance_id")
                    or historical.get("evidence_ref")
                    or historical.get("canonical_execution_id")
                ),
                "historical_evidence_binding": (
                    "candidate_id+artifact_sha256+candidate_stage+timerange"
                ),
                "current_contract_validation_errors": list(
                    contract.get("validation_errors") or []
                ),
                "evaluations": {"discovery": historical_evaluation},
            }
            if historical_evaluation.get("checks", {}).get("data_continuity") is False:
                return {
                    "stage": "COLD_ARCHIVE_DISCOVERY_INCONCLUSIVE_DATA",
                    "dispatch_ready": False,
                    "candidate_stage": "discovery",
                    **historical_common,
                }
            if not historical_evaluation.get("passed"):
                return {
                    "stage": "COLD_ARCHIVE_DISCOVERY_REJECT",
                    "dispatch_ready": False,
                    "candidate_stage": "discovery",
                    **historical_common,
                }
        return {"stage": "BLOCKED_INVALID_ARTIFACT", "dispatch_ready": False}

    # A local Worker may consume a Hub-published, hash-pinned exchange-metadata
    # snapshot for futures validation.  Do not emit a new task that would fall
    # back to an undeclared live exchange request: the frontend supplier will
    # materialize an exact contract, then this same state projection reopens.
    metadata_required = (
        str(contract.get("market_type") or "").lower() == "futures"
        and bool(re.fullmatch(
            r"[A-Z0-9]+/[A-Z0-9]+:[A-Z0-9]+",
            str(contract.get("execution_asset") or ""),
        ))
    )
    metadata_contract = lookup_deterministic_validator_metadata_contract(
        candidate_id, str(contract.get("contract_sha256_actual") or "")
    ) if metadata_required else {}
    active_metadata_task = matching_task("discovery") if metadata_required else {}
    active_metadata_status = str(active_metadata_task.get("status") or "").lower()
    if metadata_required and not metadata_contract and active_metadata_status not in ACTIVE_TASK_STATES:
        return {
            "stage": "DISCOVERY_METADATA_ARTIFACT_SUPPLY_REQUIRED",
            "dispatch_ready": False,
            "candidate_stage": "discovery",
            "evaluations": {},
            "wait_reason": "no_current_hash_pinned_validator_metadata_contract",
            "repair_owner": "Hub formal validator metadata artifact supply",
            "retry_policy": "automatic_after_registry_contract_publication",
            "required_contract_binding": {
                "candidate_id": candidate_id,
                "strategy_contract_sha256": contract.get("contract_sha256_actual"),
            },
        }
    evaluations = {}
    for stage in ("discovery", "oos_validation"):
        row = matching_evidence(stage)
        if row:
            evaluations[stage] = evaluate(row, contract, stage)
    discovery = evaluations.get("discovery")
    oos = evaluations.get("oos_validation")
    if not discovery:
        task = matching_task("discovery")
        status = str(task.get("status") or "").lower()
        if status in ACTIVE_TASK_STATES:
            stage = "DISCOVERY_ACTIVE"
        elif task and str(task.get("failure_reason") or "").lower() in {
            "no_data_found", "data_gap", "insufficient_history"
        }:
            informative_input_gap = missing_discovery_informative_inputs(
                task, contract
            )
            if informative_input_gap:
                unsupported = informative_input_gap.get(
                    "unsupported_required_components"
                ) or []
                if unsupported:
                    return {
                        "stage": (
                            "DISCOVERY_INFORMATIVE_INPUT_CONTRACT_ENGINEERING_REPAIR"
                        ),
                        "dispatch_ready": False,
                        "candidate_stage": "discovery",
                        "evaluations": evaluations,
                        "wait_reason": informative_input_gap.get("reason"),
                        "repair_owner": (
                            "Hub discovery-to-validator input contract"
                        ),
                        "informative_input_gap": informative_input_gap,
                        "retry_policy": (
                            "no_retry_until_supported_input_contract_or_runtime_"
                            "manifest_identity_changes"
                        ),
                    }
                return discovery_continuity_recovery_state(
                    task,
                    evaluations,
                    trigger="runtime_input_manifest_missing_declared_informative_series",
                    input_gap=informative_input_gap,
                )
            requirements = contract.get("data_requirements")
            requirements = requirements if isinstance(requirements, dict) else {}
            informative_dependencies = sorted(
                str(pair) for pair in requirements.get("data_pairs") or []
                if str(pair) != execution_asset
            )
            if informative_dependencies:
                market_state = read_json(MARKET_STATE)
                input_state = market_state.get("research_input_state")
                input_state = input_state if isinstance(input_state, dict) else {}
                dependency_state = input_state.get("cross_asset_ohlcv_1h") or {}
                dependency_assets = (
                    dependency_state.get("assets")
                    if isinstance(dependency_state.get("assets"), dict)
                    else {}
                )
                dependency_ready = bool(informative_dependencies) and all(
                    bool((dependency_assets.get(pair) or {}).get("ready"))
                    for pair in informative_dependencies
                )
                dependency_proof = {
                    "input": "cross_asset_ohlcv_1h",
                    "pairs": {
                        pair: {
                            "ready": bool((dependency_assets.get(pair) or {}).get("ready")),
                            "range_checks": (dependency_assets.get(pair) or {}).get("range_checks") or {},
                        }
                        for pair in informative_dependencies
                    },
                }
                dependency_fingerprint = stable_hash(dependency_proof)
                attempts = int(task.get("_attempt_count") or 1)
                dependency_attempts = sum(
                    1 for value in task.get("_dependency_attempt_fingerprints") or []
                    if value == dependency_fingerprint
                )
                if dependency_ready and dependency_attempts < 1:
                    return {
                        "stage": "DISCOVERY_RETRY_READY",
                        "dispatch_ready": True,
                        "candidate_stage": "discovery",
                        "retry_generation": attempts,
                        "dependency_readiness_fingerprint": dependency_fingerprint,
                        "dependency_attempt_count": dependency_attempts,
                        "evaluations": evaluations,
                        "dependency_reason": task.get("failure_reason"),
                        "dependency_pairs": informative_dependencies,
                    }
                if dependency_ready:
                    return {
                        "stage": "DISCOVERY_DEPENDENCY_PROOF_FAILED_ENGINEERING_REPAIR",
                        "dispatch_ready": False,
                        "candidate_stage": "discovery",
                        "retry_generation": attempts,
                        "dependency_readiness_fingerprint": dependency_fingerprint,
                        "dependency_attempt_count": dependency_attempts,
                        "evaluations": evaluations,
                        "dependency_reason": task.get("failure_reason"),
                        "dependency_pairs": informative_dependencies,
                    }
                return {
                    "stage": "DISCOVERY_INFORMATIVE_DATA_BACKFILL_WAIT",
                    "dispatch_ready": False,
                    "candidate_stage": "data_backfill",
                    "retry_generation": attempts,
                    "dependency_readiness_fingerprint": dependency_fingerprint,
                    "dependency_attempt_count": dependency_attempts,
                    "evaluations": evaluations,
                    "dependency_reason": task.get("failure_reason"),
                    "dependency_pairs": informative_dependencies,
                    "dependency_owner": "v7_market_opportunity_engine",
                }
            backfill = matching_task("data_backfill")
            backfill_status = str(backfill.get("status") or "").lower()
            backfill_completion = data_backfill_completion_proof(backfill) if backfill else {}
            attempts = int(task.get("_attempt_count") or 1)
            if not backfill:
                return {
                    "stage": "DISCOVERY_DATA_BACKFILL_READY",
                    "dispatch_ready": True,
                    "candidate_stage": "data_backfill",
                    "retry_generation": attempts,
                    "evaluations": evaluations,
                    "dependency_reason": task.get("failure_reason"),
                }
            if backfill_status in ACTIVE_TASK_STATES:
                stage = "DISCOVERY_DATA_BACKFILL_ACTIVE"
            elif backfill_status in {"completed", "success"} or backfill_completion.get("passed"):
                post_backfill_attempts = causal_attempt_rows(
                    task,
                    continuity_fingerprint="",
                    proof_completed_at=str(
                        backfill.get("result_timestamp")
                        or backfill.get("completed_at")
                        or ""
                    ),
                    artifact_sha256=artifact_sha,
                    contract_sha256=str(
                        contract.get("contract_sha256_actual") or ""
                    ),
                    timerange=str(windows.get("discovery") or ""),
                )
                if not post_backfill_attempts:
                    return {
                        "stage": "DISCOVERY_RETRY_READY",
                        "dispatch_ready": True,
                        "candidate_stage": "discovery",
                        "retry_generation": 1,
                        "post_backfill_attempt_count": 0,
                        "evaluations": evaluations,
                        "dependency_evidence": {
                            "source_task_id": backfill.get("task_id"),
                            "result_timestamp": backfill.get("result_timestamp"),
                            "evidence_ref": (
                                (backfill.get("result_details") or {}).get("evidence_file")
                                if isinstance(backfill.get("result_details"), dict)
                                else None
                            ),
                            "completion_proof": backfill_completion,
                        },
                    }
                latest_post_backfill = post_backfill_attempts[-1]
                latest_status = str(
                    latest_post_backfill.get("status") or ""
                ).lower()
                stage = (
                    "DISCOVERY_RETRY_ACTIVE"
                    if latest_status in ACTIVE_TASK_STATES
                    else "DISCOVERY_AWAITING_EVIDENCE"
                    if latest_status in {"completed", "success"}
                    else "DISCOVERY_ENGINEERING_REPAIR"
                )
            elif (
                backfill_status in {"failed", *RECOVERABLE_TASK_STATES}
                and int(backfill.get("_attempt_count") or 1)
                < MAX_RECOVERABLE_DATA_BACKFILL_ATTEMPTS
            ):
                return {
                    "stage": "DISCOVERY_DATA_BACKFILL_RETRY_READY",
                    "dispatch_ready": True,
                    "candidate_stage": "data_backfill",
                    "retry_generation": int(backfill.get("_attempt_count") or 1) + 1,
                    "previous_task_id": backfill.get("task_id"),
                    "evaluations": evaluations,
                    "dependency_reason": task.get("failure_reason"),
                    "retry_policy": "bounded_data_backfill_recovery_v1",
                }
            else:
                stage = "DISCOVERY_DATA_BACKFILL_ENGINEERING_REPAIR"
        elif task:
            attempts = int(task.get("_attempt_count") or 1)
            runtime_recovery = metadata_preflight_runtime_recovery_state(
                task, tasks, "discovery"
            )
            if runtime_recovery:
                runtime_recovery["evaluations"] = evaluations
                return runtime_recovery
            if (
                metadata_contract_revision_available(task)
                or external_market_metadata_failure(task)
            ):
                state = market_metadata_wait_state(task, "discovery")
                state["evaluations"] = evaluations
                return state
            contract_revision_retry = contract_revision_recovery_state(
                task, "discovery"
            )
            if contract_revision_retry:
                contract_revision_retry["evaluations"] = evaluations
                return contract_revision_retry
            sidecar_failure = feature_sidecar_integrity_failure(task)
            if sidecar_failure:
                return {
                    "stage": "DISCOVERY_DATA_CONTRACT_BLOCKED_ENGINEERING_REPAIR",
                    "dispatch_ready": False,
                    "candidate_stage": "discovery",
                    "evaluations": evaluations,
                    "wait_reason": "feature_sidecar_not_ready",
                    "repair_owner": "research_governance_or_data_source_contract",
                    "retry_policy": "no_retry_until_failure_identity_changes",
                    "data_contract_blocker": sidecar_failure,
                }
            recoverable_launcher = recoverable_engine_launcher_failure(task)
            if (
                status in RECOVERABLE_TASK_STATES or recoverable_launcher
            ) and attempts < MAX_RECOVERABLE_DISCOVERY_ATTEMPTS:
                return {
                    "stage": "DISCOVERY_RETRY_READY",
                    "dispatch_ready": True,
                    "candidate_stage": "discovery",
                    "retry_generation": attempts,
                    "recoverable_task_status": status,
                    "previous_task_id": task.get("task_id"),
                    "evaluations": evaluations,
                    "retry_policy": (
                        "bounded_engine_launcher_recovery_v1"
                        if recoverable_launcher
                        else "bounded_lease_recovery_v1"
                    ),
                }
            stage = (
                "DISCOVERY_AWAITING_EVIDENCE"
                if status in {"completed", "success"}
                else "DISCOVERY_ENGINEERING_REPAIR"
            )
        else:
            stage = "DISCOVERY_READY"
        return {"stage": stage, "dispatch_ready": stage == "DISCOVERY_READY", "candidate_stage": "discovery", "evaluations": evaluations}
    if discovery["checks"].get("data_continuity") is False:
        economic_failures = sorted(
            key for key, passed in discovery["checks"].items()
            if key != "data_continuity" and passed is False
        )
        if economic_failures:
            return {
                "stage": "COLD_ARCHIVE_DISCOVERY_REJECT",
                "dispatch_ready": False,
                "candidate_stage": "discovery",
                "evaluations": evaluations,
                "continuity_repair_suppressed": True,
                "terminal_failure_reasons": economic_failures,
                "lifecycle_rule": (
                    "economic_or_sample_rejection_precedes_data_continuity_repair"
                ),
            }
        return discovery_continuity_recovery_state(
            matching_task("discovery"),
            evaluations,
            trigger="economic_evidence_data_continuity_gate_failed",
        )
    if not discovery["passed"]:
        return {"stage": "COLD_ARCHIVE_DISCOVERY_REJECT", "dispatch_ready": False, "candidate_stage": "discovery", "evaluations": evaluations}
    if not oos:
        seal = contract.get("oos_seal") if isinstance(contract.get("oos_seal"), dict) else {}
        not_before = str(seal.get("not_before") or "")
        today = datetime.now(timezone.utc).strftime("%Y%m%d")
        if seal.get("state") == "SEALED_UNOBSERVED" and not_before and today < not_before:
            return {
                "stage": "OOS_SEALED_WAIT_FOR_WINDOW",
                "dispatch_ready": False,
                "candidate_stage": "oos_validation",
                "evaluations": evaluations,
                "oos_seal": seal,
                "wait_reason": "sealed_oos_window_not_complete",
            }
        task = matching_task("oos_validation")
        status = str(task.get("status") or "").lower()
        if status in ACTIVE_TASK_STATES:
            stage = "OOS_ACTIVE"
        elif task:
            runtime_recovery = metadata_preflight_runtime_recovery_state(
                task, tasks, "oos_validation"
            )
            if runtime_recovery:
                runtime_recovery["evaluations"] = evaluations
                return runtime_recovery
            if (
                metadata_contract_revision_available(task)
                or external_market_metadata_failure(task)
            ):
                state = market_metadata_wait_state(task, "oos_validation")
                state["evaluations"] = evaluations
                return state
            contract_revision_retry = contract_revision_recovery_state(
                task, "oos_validation"
            )
            if contract_revision_retry:
                contract_revision_retry["evaluations"] = evaluations
                return contract_revision_retry
        elif task and oos_data_continuity_failure(task):
            return {
                "stage": "OOS_DATA_CONTINUITY_WAIT",
                "dispatch_ready": False,
                "candidate_stage": "oos_validation",
                "evaluations": evaluations,
                "previous_task_id": task.get("task_id"),
                "data_dependency": "bnb_ohlcv_1h",
                "data_failure_reason": "no_data_found",
                "retry_policy": "retry_only_after_oos_data_continuity_proof_changes",
                "wake_conditions": [
                    "new_oos_data_continuity_proof",
                    "governed_oos_dataset_cache_sha_change",
                    "explicit_hub_oos_data_recheck",
                ],
                "economic_evidence": False,
            }
        elif task:
            stage = "OOS_AWAITING_EVIDENCE" if status in {"completed", "success"} else "OOS_ENGINEERING_REPAIR"
        else:
            stage = "OOS_READY"
        return {"stage": stage, "dispatch_ready": stage == "OOS_READY", "candidate_stage": "oos_validation", "evaluations": evaluations}
    if not oos["passed"]:
        return {"stage": "COLD_ARCHIVE_OOS_REJECT", "dispatch_ready": False, "candidate_stage": "oos_validation", "evaluations": evaluations}

    validation_stages = (
        ("lookahead_analysis", "LOOKAHEAD", "analysis_passed"),
        ("recursive_analysis", "RECURSIVE", "analysis_passed"),
        ("walk_forward", "WALK_FORWARD", "walk_forward_passed"),
    )
    validation_evaluations: dict[str, Any] = {}
    for validation_stage, label, pass_field in validation_stages:
        task = matching_task(validation_stage)
        status = str(task.get("status") or "").lower()
        details = task.get("result_details") if isinstance(task.get("result_details"), dict) else {}
        if not task:
            return {
                "stage": f"{label}_READY",
                "dispatch_ready": True,
                "candidate_stage": validation_stage,
                "evaluations": evaluations,
                "validation_evaluations": validation_evaluations,
                "hard_gate_note": "Post-OOS validation is research-only and cannot open forward or live gates.",
            }
        if status in ACTIVE_TASK_STATES:
            return {
                "stage": f"{label}_ACTIVE",
                "dispatch_ready": False,
                "candidate_stage": validation_stage,
                "evaluations": evaluations,
                "validation_evaluations": validation_evaluations,
            }
        passed = bool(details.get(pass_field))
        validation_evaluations[validation_stage] = {
            "passed": passed,
            "source_task_id": task.get("task_id"),
            "result_status": status,
            "failure_reason": task.get("failure_reason") or details.get("failure_reason") or "",
            "details": {
                key: details.get(key)
                for key in (
                    "analysis_classification", "has_bias", "biased_entry_signals",
                    "biased_exit_signals", "max_indicator_variance_pct",
                    "completed_folds", "passing_folds", "total_folds",
                )
                if key in details
            },
        }
        if not passed:
            classification = str(details.get("analysis_classification") or "")
            if classification == "INSUFFICIENT_SIGNALS":
                return {
                    "stage": f"{label}_EVIDENCE_INSUFFICIENT",
                    "dispatch_ready": False,
                    "candidate_stage": validation_stage,
                    "evaluations": evaluations,
                    "validation_evaluations": validation_evaluations,
                }
            engineering_failure = bool(
                details.get("engineering_failure")
                or status in {"failed", "partial"} and not details.get("analysis_completed")
            )
            return {
                "stage": f"{label}_ENGINEERING_REPAIR" if engineering_failure else f"COLD_ARCHIVE_{label}_REJECT",
                "dispatch_ready": False,
                "candidate_stage": validation_stage,
                "evaluations": evaluations,
                "validation_evaluations": validation_evaluations,
            }
    return {
        "stage": "RESEARCH_VALIDATED_AWAITING_HUB_REVIEW",
        "dispatch_ready": False,
        "candidate_stage": "post_validation_review",
        "evaluations": evaluations,
        "validation_evaluations": validation_evaluations,
        "hard_gate_note": "Discovery, disjoint OOS, bias checks and walk-forward passed; verified/forward/live gates remain independently closed.",
    }


def apply_current_compiler_dispatch_gate(
    rows: list[dict[str, Any]], compiler_state: dict[str, Any]
) -> None:
    """Keep compiler-originated contracts subordinate to current admission.

    Contract history remains available in ``rows``.  Only a card currently
    selected and eligible by the authoritative opportunity compiler may keep
    a dispatch-ready projection.
    """
    selected_opportunity_ids = {
        str(value) for value in compiler_state.get("selected_opportunity_ids") or []
    }
    selected_compiler_candidates = {
        str(row.get("candidate_id") or "")
        for row in compiler_state.get("cards") or []
        if isinstance(row, dict)
        and row.get("eligible") is True
        and (
            row.get("selected") is True
            or str(row.get("opportunity_id") or "") in selected_opportunity_ids
        )
    }
    for row in rows:
        if (
            row.get("dispatch_ready")
            and row.get("generated_by") == "research_opportunity_compiler_v1"
            and str(row.get("candidate_id") or "") not in selected_compiler_candidates
        ):
            row["candidate_engine_stage_before_compiler_gate"] = row.get("stage")
            row["stage"] = "HISTORICAL_COMPILER_CONTRACT_NOT_SELECTED"
            row["dispatch_ready"] = False
            row["dispatch_suppressed_by_current_compiler"] = True


def build_state() -> dict[str, Any]:
    contracts = annotate_asset_transfer_identity(load_contracts())
    tasks = latest_task_rows()
    evidence_projection = canonical_evidence_projection()
    evidence = evidence_projection["latest_by_candidate_stage"]
    economic_observations = [
        row for row in evidence_projection.get("records") or []
        if isinstance(row, dict) and is_economic_execution(row)
    ]
    continuity_proofs = continuity_rows()
    rows = []
    for contract in contracts:
        staged = stage_state(
            contract,
            tasks,
            evidence,
            continuity_proofs,
            economic_observations,
        )
        published_artifact = published_research_artifact_for_contract(contract)
        row = {
            **contract,
            **staged,
        }
        if published_artifact:
            row.update({
                "research_input_artifact": published_artifact,
                "research_input_artifact_revision": research_artifact_revision_key(
                    published_artifact
                ),
                "research_identity": published_artifact.get("research_identity"),
                "research_artifact_publication_id": published_artifact.get(
                    "publication_id"
                ),
                "research_artifact_source": "formal_publication_state_v1",
            })
        rows.append(row)
    gate_metadata_preflight_observability_cohorts(rows)
    compiler_state = read_json(RESEARCH_OPPORTUNITY_COMPILER_STATE)
    apply_current_compiler_dispatch_gate(rows, compiler_state)
    ready_rows = [row for row in rows if row.get("dispatch_ready")]
    parked_rows = [
        row for row in rows
        if str(row.get("stage") or "") in PARKED_WAIT_STAGES
    ]

    def dispatch_key(row: dict[str, Any]) -> tuple[int, float, float, float, float, str, str]:
        evaluations = row.get("evaluations") if isinstance(row.get("evaluations"), dict) else {}
        discovery = evaluations.get("discovery") if isinstance(evaluations.get("discovery"), dict) else {}
        checks = discovery.get("checks") if isinstance(discovery.get("checks"), dict) else {}
        metrics = discovery.get("metrics") if isinstance(discovery.get("metrics"), dict) else {}
        non_continuity_failures = sum(
            value is False for key, value in checks.items() if key != "data_continuity"
        )
        return (
            -non_continuity_failures,
            safe_float(metrics.get("slippage_stress_net"), float("-inf")),
            safe_float(metrics.get("profit_factor"), float("-inf")),
            safe_float(metrics.get("net_after_fee"), float("-inf")),
            safe_float(row.get("information_gain_score"), float("-inf")),
            str(discovery.get("source_task_id") or ""),
            str(row.get("candidate_id") or ""),
        )

    ready = max(ready_rows, key=dispatch_key) if ready_rows else None
    focusable = [
        row for row in rows
        if row.get("loadable_contract")
        and not str(row.get("stage") or "").startswith("COLD_ARCHIVE")
        and str(row.get("stage") or "") != "RESEARCH_VALIDATED_AWAITING_HUB_REVIEW"
    ]

    def focus_key(row: dict[str, Any]) -> tuple[str, str, str]:
        evaluations = row.get("evaluations") if isinstance(row.get("evaluations"), dict) else {}
        source_task_ids = [
            str(value.get("source_task_id") or "")
            for value in evaluations.values()
            if isinstance(value, dict)
        ]
        lifecycle = row.get("artifact_lifecycle") if isinstance(row.get("artifact_lifecycle"), dict) else {}
        return (
            max(source_task_ids, default=""),
            str(lifecycle.get("validated_at") or ""),
            str(row.get("candidate_id") or ""),
        )

    historical_focus = (
        max(focusable, key=focus_key) if focusable else None
    )
    factory = read_json(FACTORY)
    core = {
        "event": "strategy_family_candidate_state",
        "schema_version": "v1",
        "asset": (ready or historical_focus or {}).get("hot_asset") or HOT_ASSET,
        "asset_scope": list(ASSET_UNIVERSE),
        "status": "CANDIDATE_READY" if ready else "NO_DISPATCHABLE_CANDIDATE",
        "active_candidate": ready or {},
        "dispatchable_candidate": ready or {},
        "historical_focus": historical_focus or {},
        "candidates": rows,
        "contract_count": len(contracts),
        "loadable_contract_count": sum(bool(row.get("loadable_contract")) for row in rows),
        "dispatchable_candidate_count": len(ready_rows),
        "parked_candidate_count": len(parked_rows),
        "parked_candidates": [
            {
                "candidate_id": row.get("candidate_id"),
                "stage": row.get("stage"),
                "sealed_oos_window": row.get("sealed_oos_window"),
                "semantic_lineage_sha256": row.get("semantic_lineage_sha256"),
            }
            for row in parked_rows
        ],
        "hard_gates": {
            "verified_positive": factory.get("verified_positive", 0),
            "forward_candidate": factory.get("forward_candidate", 0),
            "live_small_readiness": factory.get("live_small_readiness", "NOT_READY"),
        },
        "policy": {
            "one_active_candidate": True,
            "one_dispatchable_candidate": True,
            "active_means_dispatchable": True,
            "historical_focus_is_not_active": True,
            "parked_oos_does_not_consume_dispatch_slot": True,
            "discovery_cannot_promote": True,
            "oos_window_must_be_disjoint": True,
            "oos_cannot_open_forward_gate": True,
            "no_broad_hyperopt_before_oos": True,
        },
        "source_paths": [
            str(CANDIDATES), str(TASKS), str(RESULTS), str(STRUCTURED),
            str(FACTORY), str(RESEARCH_OPPORTUNITY_COMPILER_STATE),
        ],
    }
    core["state_fingerprint"] = stable_hash(core)
    core["generated_at"] = now_iso()
    return core


def _record_contract_failures(state: dict[str, Any], previous: dict[str, Any],
                              failures_path: Path, *, append: bool) -> None:
    """Same-cause dedupe: append a ledger row only on first observation or payload
    change; unchanged causes update an internal count/timestamp in the state file
    only (no repeated heavy log rows). A cleared cause records one recovery row."""
    invalid = [row for row in state.get("candidates", []) if not row.get("loadable_contract")]
    prev = previous.get("artifact_contract_failure") or {}
    if invalid:
        payload = {
            "pattern_id": "strategy_family_artifact_contract_invalid",
            "invalid_candidates": sorted(
                ({"candidate_id": row.get("candidate_id"), "errors": row.get("validation_errors")}
                 for row in invalid),
                key=lambda item: item.get("candidate_id") or "",
            ),
        }
        payload_hash = stable_hash(payload)
        if payload_hash != prev.get("payload_hash"):
            if append:
                append_jsonl(failures_path, {
                    "event": "failure_pattern_observed",
                    "timestamp": state["generated_at"],
                    **payload,
                    "immunity_rule": "No candidate enters observer dispatch before artifact AST/hash/window validation passes.",
                })
            state["artifact_contract_failure"] = {
                "payload_hash": payload_hash,
                "first_seen": state["generated_at"],
                "last_seen": state["generated_at"],
                "count": 1,
            }
        else:
            state["artifact_contract_failure"] = {
                **prev,
                "last_seen": state["generated_at"],
                "count": int(prev.get("count") or 0) + 1,
            }
    elif prev.get("payload_hash"):
        if append:
            append_jsonl(failures_path, {
                "event": "failure_pattern_cleared",
                "timestamp": state["generated_at"],
                "pattern_id": "strategy_family_artifact_contract_invalid",
                "last_count": int(prev.get("count") or 0),
                "immunity_rule": "No candidate enters observer dispatch before artifact AST/hash/window validation passes.",
            })
        state["artifact_contract_failure"] = {
            "payload_hash": None,
            "cleared_at": state["generated_at"],
            "count": 0,
        }


def refresh_state(*, write: bool = True, audit: bool = True) -> dict[str, Any]:
    """Refresh the derived candidate state without forcing callers through CLI."""
    state = build_state()
    previous = read_json(STATE)
    if write:
        _record_contract_failures(state, previous, FAILURES, append=audit)
    if write:
        atomic_json(STATE, state)
        atomic_json(REPORT, state)
    if write and audit and previous.get("state_fingerprint") != state["state_fingerprint"]:
        append_jsonl(SELF_AUDIT, {
            "event": "self_audit_action",
            "timestamp": state["generated_at"],
            "action_id": f"strategy-family-candidate-{state['state_fingerprint'][:16]}",
            "action_type": "strategy_family_candidate_state_refresh",
            "status": state["status"],
            "active_candidate": (state.get("active_candidate") or {}).get("candidate_id"),
            "output_path": str(STATE),
            "live_forbidden": True,
        })
    return state


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    state = refresh_state(write=not args.dry_run, audit=not args.dry_run)
    if args.dry_run:
        print(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if state["loadable_contract_count"] else 2
    print(json.dumps({
        "status": state["status"],
        "active_candidate": (state.get("active_candidate") or {}).get("candidate_id"),
        "candidate_stage": (state.get("active_candidate") or {}).get("candidate_stage"),
        "state_path": str(STATE),
        "hard_gates": state["hard_gates"],
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if state["loadable_contract_count"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
