"""Narrow pre-execution transport recovery; never retries an economic outcome.

The caller must first verify canonical task/claim/runtime and received-body
custody. This module cannot admit work and has no mutable state of its own.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def pre_execution_transport_failure(evidence):
    command = evidence.get("backtest_command") or {}
    artifact = evidence.get("research_input_artifact") or {}
    data = evidence.get("data_prepare") or {}
    structured = evidence.get("structured_backtest_result") or {}
    cash = structured.get("trade_cashflow_evidence") or {}
    if (evidence.get("status_ok") is not False or
            evidence.get("external_fetch_allowed") is not False or
            command.get("preflight_blocked") is not True or
            command.get("command") != "not_executed input_preflight_blocked" or
            command.get("preflight_reason") != "research_input_artifact_invalid" or
            data.get("source_mode") != "hub_prepared_offline_invalid" or
            artifact.get("requested") is not True or artifact.get("ok") is not False):
        return False
    if (evidence.get("backtest_result_file") or cash.get("valid") is True or
            cash.get("trades") or cash.get("transactions") or
            any(structured.get(k) is not None for k in
                ("total_trades", "trade_count", "profit_total", "profit_abs", "profit_total_abs"))):
        return False
    errors = artifact.get("errors")
    if errors != data.get("artifact_errors") or not isinstance(errors, list) or len(errors) != 1:
        return False
    # Exact legacy observation, not a substring search over arbitrary exceptions.
    # New Worker error codes remain explicit and require a transport-only stage.
    if errors == ["The read operation timed out"]:
        return True
    observation = artifact.get("transport_failure") or {}
    return (observation.get("schema_version") == "research_artifact_transport_failure_v1" and
            observation.get("retryable") is True and
            observation.get("stage") in {"manifest_download", "bundle_download"} and
            observation.get("error_code") in {"read_timeout", "connect_timeout", "connection_reset", "http_transient"} and
            errors == ["artifact_transport_retry_exhausted"])


def economic_execution_identity(task):
    """Only engineering transport/recovery envelope fields may differ."""
    params = copy.deepcopy(task.get("params") or {})
    for key in ("research_program_id", "research_program_sha256", "research_program_trial_id",
                "require_cashflow_worker_identity", "dedup_key", "pre_emit_gate",
                "research_identity_v7", "mechanism_lineage_id", "artifact_instance_id",
                "strategy_artifact_id",
                "experiment_id", "validation_window_id", "evidence_instance_id",
                "execution_attempt", "retry_of_task_id", "retry_reason",
                "retry_evidence_sha256"):
        params.pop(key, None)
    # The registry derives strategy_artifact_id from its own path. Strategy
    # source bytes, source hash, class and frozen contract remain in this hash.
    return fingerprint({"task_type": task.get("task_type"),
                        "target_node": task.get("target_node"), "params": params})


def pre_execution_local_materialization_failure(evidence):
    """A classified failure, not permission to retry or evidence of its OS cause."""
    if not isinstance(evidence, dict):
        return False
    artifact = evidence.get('research_input_artifact')
    command = evidence.get('backtest_command')
    data = evidence.get('data_prepare')
    if not all(isinstance(x, dict) for x in (artifact, command, data)):
        return False
    detail = artifact.get('download_failure')
    if not isinstance(detail, dict):
        return False
    if not all(isinstance(value, str) for value in
               (artifact.get('failure_stage'), detail.get('stage'), detail.get('phase'))):
        return False
    return (evidence.get('status_ok') is False and evidence.get('engine_started') is False
            and evidence.get('economic_outcome') is False
            and evidence.get('external_fetch_allowed') is False
            and evidence.get('no_trading_started') is True
            and evidence.get('structured_backtest_result') == {}
            and evidence.get('backtest_result_file') == ''
            and command.get('command') == 'not_executed input_preflight_blocked'
            and command.get('preflight_blocked') is True
            and command.get('preflight_reason') == 'research_input_artifact_invalid'
            and command.get('stdout') == '' and command.get('stderr') == 'research_input_artifact_invalid'
            and command.get('returncode') == 2
            and artifact.get('ok') is False and artifact.get('requested') is True
            and artifact.get('errors') == data.get('artifact_errors') == ['artifact_preparation_failed']
            and artifact.get('source_mode') == 'hub_prepared_offline'
            and data.get('source_mode') == 'hub_prepared_offline_invalid'
            and artifact.get('failure_family') == detail.get('family') == 'local_io'
            and artifact.get('failure_stage') in {'manifest_download', 'bundle_download'}
            and {'manifest': 'manifest_download', 'bundle': 'bundle_download'}.get(detail.get('stage')) == artifact.get('failure_stage')
            and detail.get('code') == 'local_io_failed'
            and detail.get('phase') in {'write', 'activate'}
            and detail.get('transient') is False and detail.get('engine_started') is False
            and detail.get('economic_outcome') is False
            and detail.get('retryable_same_economic_intent_only') is False)


def validate_materialization_repair(reference, previous, successor):
    """Control-plane-declared repair; native dispatch still verifies the capability."""
    cap = 'research_artifact_compact_workspace_v1'
    before = (previous.get('params') or {}).get('require_cashflow_worker_identity') or {}
    after = (successor.get('params') or {}).get('require_cashflow_worker_identity') or {}
    repair = reference.get('repair') or {}
    caps = successor.get('required_capabilities')
    if not all(isinstance(value, dict) for value in (before, after, repair)):
        raise ValueError('local_materialization_repair_not_bound')
    for identity in (before, after):
        if (not isinstance(identity.get('version'), str)
                or not re.fullmatch(r'[0-9]+(?:\.[0-9]+){3}', identity['version'])
                or any(not isinstance(identity.get(key), str)
                       or not re.fullmatch(r'[0-9a-f]{64}', identity[key])
                       for key in ('source_hash', 'package_hash', 'manifest_identity_hash'))):
            raise ValueError('local_materialization_repair_not_bound')
    if (not isinstance(caps, list) or not all(isinstance(value, str) for value in caps)
            or successor.get('require_worker_version') != 'V' + after['version']):
        raise ValueError('local_materialization_repair_not_bound')
    if (repair.get('schema') != 'explicit_local_materialization_repair_v1'
            or repair.get('required_capability') != cap
            or cap not in successor.get('required_capabilities', [])
            or repair.get('target_worker_identity') != after
            or not before.get('source_hash') or not after.get('source_hash')
            or before['source_hash'] == after['source_hash']
            or before.get('package_hash') == after.get('package_hash')
            or before.get('manifest_identity_hash') == after.get('manifest_identity_hash')
            or economic_execution_identity(previous) != economic_execution_identity(successor)):
        raise ValueError('local_materialization_repair_not_bound')


def retry_task(task, attempt, evidence_sha):
    if type(attempt) is not int or not 1 <= attempt <= 2:
        raise ValueError("transport_retry_attempt_budget")
    if len(evidence_sha) != 64 or any(c not in "0123456789abcdef" for c in evidence_sha):
        raise ValueError("transport_retry_evidence_hash")
    result = copy.deepcopy(task)
    original = result["task_id"]
    result["task_id"] = original + "-transport-retry-" + str(attempt)
    params = result["params"]
    params.update(execution_attempt=attempt, retry_of_task_id=original,
                  retry_reason="authenticated_pre_execution_transport_failure",
                  retry_evidence_sha256=evidence_sha, dedup_key=result["task_id"])
    return result
