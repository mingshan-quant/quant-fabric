#!/usr/bin/env python3
"""Produce hash-pinned offline Freqtrade metadata contracts for active research.

The Hub may retain a legal public exchangeInfo snapshot while a Worker cannot
reach that endpoint.  This module turns the retained snapshot into an exact,
research-only startup-metadata artifact for an already materialized futures
candidate.  It is intentionally not a proxy, task writer, or economic
acceptor: the existing observer invokes it before candidate selection and the
Worker still verifies the pinned bundle locally.
"""

from __future__ import annotations

import argparse
import copy
import fcntl
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonl_safe_reader import read_jsonl_tail


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric")).resolve()
PACKAGE_DIR = ROOT / "11_packages"
CANDIDATE_DIR = PACKAGE_DIR / "strategy_family_candidates"
SOURCE_REGISTRY = ROOT / "09_configs" / "deterministic_validator_metadata_source_registry_v1.json"
CONTRACT_REGISTRY = PACKAGE_DIR / "deterministic_validator_metadata_contract_registry_v1.json"
SOURCE_ARCHIVE_DIR = PACKAGE_DIR / "validator_metadata_sources"
RESULTS = ROOT / "14_ledgers" / "results.jsonl"
PUBLICATION_LEDGER = ROOT / "14_ledgers" / "deterministic_validator_metadata_publication_ledger.jsonl"
SOURCE_PUBLICATION_LEDGER = ROOT / "14_ledgers" / "deterministic_validator_metadata_source_publication_ledger.jsonl"
LOCK_PATH = Path(os.environ.get(
    "QF_DETERMINISTIC_VALIDATOR_METADATA_PRODUCER_LOCK",
    "/run/lock/quant-fabric-deterministic-validator-metadata-producer.lock",
))

SOURCE_REGISTRY_SCHEMA = "deterministic_validator_metadata_source_registry_v1"
CONTRACT_REGISTRY_SCHEMA = "deterministic_validator_metadata_contract_registry_v1"
CONTRACT_SCHEMA = "deterministic_validator_execution_contract_v1"
CONTRACT_HASH_ALGORITHM = "sha256_canonical_json_utf8_sort_keys_compact_v1"
BUNDLE_SCHEMA = "deterministic_validator_metadata_bundle_v1"
SOURCE_REFRESH_POLICY = "hub_guarded_when_stale_and_active_candidate_requires_metadata_v1"
IMPLEMENTATION_RELEASE = "V1.1.23.84"
EXECUTION_CONTRACT_REVISION = "2"
REQUIRED_WORKER_CAPABILITIES = {
    "freqtrade_offline_market_metadata_bundle_v1123_83",
    "freqtrade_offline_market_metadata_fail_closed_v1123_83",
    "deterministic_validator_metadata_semantics_v1",
    "freqtrade_offline_market_metadata_filename_contract_v1123_84",
    "freqtrade_offline_market_metadata_preflight_evidence_v1123_84",
}
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
PAIR_RE = re.compile(r"^[A-Z0-9]+/[A-Z0-9]+:[A-Z0-9]+$")
FREQTRADE_RE = re.compile(r"freqtrade(?:-client)?\s+([0-9]+(?:\.[0-9]+)+)", re.IGNORECASE)
CCXT_RE = re.compile(r"CCXT\s+Version:\s*([0-9]+(?:\.[0-9]+)+)", re.IGNORECASE)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def stable_hash(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError):
        return default


def atomic_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(payload)
    os.replace(temporary, path)


def atomic_json(path: Path, value: Any) -> None:
    atomic_bytes(path, json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True).encode("utf-8") + b"\n")


def append_once(path: Path, event: dict[str, Any]) -> bool:
    event_id = str(event.get("publication_id") or event.get("event_id") or "")
    if not event_id:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(event, ensure_ascii=True, sort_keys=True)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.seek(0)
        for previous in handle:
            try:
                row = json.loads(previous)
            except (TypeError, ValueError):
                continue
            if str(row.get("publication_id") or row.get("event_id") or "") == event_id:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                return False
        handle.seek(0, os.SEEK_END)
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return True


def valid_sha256(value: Any) -> bool:
    return bool(SHA256_RE.fullmatch(str(value or "").lower()))


def parse_iso(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None


def resolve_under_root(value: Any) -> Path | None:
    raw = Path(str(value or ""))
    path = raw if raw.is_absolute() else ROOT / raw
    try:
        resolved = path.resolve(strict=True)
        resolved.relative_to(ROOT)
    except (OSError, ValueError):
        return None
    return resolved if resolved.is_file() else None


def relative_path(path: Path) -> str:
    return str(path.resolve().relative_to(ROOT)).replace(os.sep, "/")


def pair_symbol_id(pair: Any) -> str:
    value = str(pair or "")
    if not PAIR_RE.fullmatch(value):
        raise ValueError("required_pair_invalid")
    return value.split(":", 1)[0].replace("/", "")


def candidate_requires_metadata(row: dict[str, Any]) -> bool:
    """Keep demand bounded to current, non-terminal futures validation lanes."""
    if not row.get("loadable_contract"):
        return False
    if str(row.get("market_type") or "").lower() != "futures":
        return False
    stage = str(row.get("stage") or "")
    if stage.startswith("COLD_ARCHIVE") or stage == "BLOCKED_INVALID_ARTIFACT":
        return False
    # Older audit-only contracts can describe a futures market while lacking a
    # formal perpetual execution identity.  They are not valid consumers of
    # this typed Worker contract and must not cause publication churn.
    if not PAIR_RE.fullmatch(str(row.get("execution_asset") or "")):
        return False
    return str(row.get("candidate_stage") or "discovery") in {
        "discovery", "oos_validation", "lookahead_analysis", "recursive_analysis", "walk_forward",
    }


def required_symbols(contract: dict[str, Any]) -> list[str]:
    requirements = contract.get("data_requirements")
    requirements = requirements if isinstance(requirements, dict) else {}
    pairs = requirements.get("execution_pairs") or [contract.get("execution_asset")]
    values = sorted({str(value) for value in pairs if str(value)})
    if not values:
        raise ValueError("execution_pairs_missing")
    for value in values:
        pair_symbol_id(value)
    return values


def load_source_registry() -> tuple[dict[str, Any], dict[str, Any], str | None]:
    registry = read_json(SOURCE_REGISTRY, {})
    if not isinstance(registry, dict) or registry.get("schema_version") != SOURCE_REGISTRY_SCHEMA:
        return {}, {}, "source_registry_missing_or_invalid"
    source_id = str(registry.get("active_source_id") or "")
    sources = registry.get("sources")
    if not source_id or not isinstance(sources, list):
        return registry, {}, "source_registry_active_source_missing"
    matches = [item for item in sources if isinstance(item, dict) and item.get("source_id") == source_id]
    if len(matches) != 1:
        return registry, {}, "source_registry_active_source_ambiguous"
    return registry, copy.deepcopy(matches[0]), None


def validate_source(source: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    if str(source.get("exchange") or "").lower() != "binanceusdm":
        return {}, "source_exchange_invalid"
    if str(source.get("source_url") or "") != "https://fapi.binance.com/fapi/v1/exchangeInfo":
        return {}, "source_url_invalid"
    if source.get("historical_truth") is not False:
        return {}, "source_historical_truth_claim_invalid"
    if source.get("snapshot_semantic_class") != "AS_OF_AUTHORITATIVE_SNAPSHOT":
        return {}, "source_semantic_class_invalid"
    if not valid_sha256(source.get("raw_exchange_info_sha256")):
        return {}, "source_raw_sha_invalid"
    raw_path = resolve_under_root(source.get("raw_artifact_path"))
    if raw_path is None:
        return {}, "source_raw_artifact_missing_or_outside_root"
    actual_sha = sha256_file(raw_path)
    if actual_sha != str(source.get("raw_exchange_info_sha256") or "").lower():
        return {}, "source_raw_artifact_hash_mismatch"
    try:
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError):
        return {}, "source_raw_artifact_unreadable"
    if not isinstance(raw, dict) or not isinstance(raw.get("symbols"), list):
        return {}, "source_raw_exchange_info_symbols_missing"
    observed_at = parse_iso(source.get("observed_at"))
    if observed_at is None:
        return {}, "source_observed_at_invalid"
    return {
        **source,
        "raw_artifact_path": relative_path(raw_path),
        "raw_exchange_info_sha256": actual_sha,
        "raw": raw,
        "observed_at": observed_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
    }, None


def source_is_fresh(source: dict[str, Any]) -> bool:
    observed_at = parse_iso(source.get("observed_at"))
    try:
        max_age = int(source.get("max_age_seconds") or 0)
    except (TypeError, ValueError):
        return False
    if observed_at is None or max_age <= 0:
        return False
    age = (datetime.now(timezone.utc) - observed_at).total_seconds()
    return 0 <= age <= max_age


def refresh_source_if_needed(
    registry: dict[str, Any], source: dict[str, Any], *, write: bool,
) -> tuple[dict[str, Any], dict[str, Any], str | None]:
    """Refresh only a stale, demanded public snapshot through the shared guard."""
    if source_is_fresh(source):
        return registry, source, None
    if source.get("refresh_policy") != SOURCE_REFRESH_POLICY:
        return registry, {}, "source_stale_refresh_policy_not_authorized"
    if not write:
        return registry, {}, "source_stale_would_require_hub_guarded_refresh"
    try:
        from binance_rate_limit_guard import GuardedRequestError, fetch_json
        raw = fetch_json(
            "https://fapi.binance.com/fapi/v1/exchangeInfo",
            producer="deterministic_validator_metadata_artifact_producer_v1",
            timeout=15,
            weight=1,
            min_interval_seconds=max(300, int(source.get("minimum_refresh_interval_seconds") or 3600)),
        )
    except Exception as exc:
        return registry, {}, f"source_hub_guarded_refresh_failed:{type(exc).__name__}:{str(exc)[:160]}"
    if not isinstance(raw, dict) or not isinstance(raw.get("symbols"), list):
        return registry, {}, "source_hub_guarded_refresh_schema_invalid"
    raw_bytes = canonical_bytes(raw)
    raw_sha = hashlib.sha256(raw_bytes).hexdigest()
    archive = SOURCE_ARCHIVE_DIR / f"qf_validator_metadata_raw_exchangeinfo_{raw_sha}.json"
    if archive.exists() and sha256_file(archive) != raw_sha:
        return registry, {}, "source_archive_hash_collision_fail_closed"
    if not archive.exists():
        atomic_bytes(archive, raw_bytes)
    observed_at = now_iso()
    source_id = f"binanceusdm_exchangeinfo_{raw_sha[:16]}"
    refreshed = {
        **{key: value for key, value in source.items() if key != "raw"},
        "source_id": source_id,
        "raw_artifact_path": relative_path(archive),
        "raw_exchange_info_sha256": raw_sha,
        "observed_at": observed_at,
        "producer": "deterministic_validator_metadata_artifact_producer_v1",
        "refresh_parent_source_id": source.get("source_id"),
    }
    sources = [item for item in registry.get("sources") or [] if isinstance(item, dict)]
    sources = [item for item in sources if item.get("source_id") != source_id]
    sources.append({key: value for key, value in refreshed.items() if key != "raw"})
    updated = {**registry, "active_source_id": source_id, "sources": sources, "updated_at": observed_at}
    atomic_json(SOURCE_REGISTRY, updated)
    append_once(SOURCE_PUBLICATION_LEDGER, {
        "publication_id": "validator-metadata-source:" + raw_sha[:32],
        "event": "deterministic_validator_metadata_source_refreshed",
        "schema_version": "deterministic_validator_metadata_source_publication_v1",
        "source_id": source_id,
        "raw_artifact_path": relative_path(archive),
        "raw_exchange_info_sha256": raw_sha,
        "observed_at": observed_at,
        "producer": "deterministic_validator_metadata_artifact_producer_v1",
        "network_fetch": "hub_guarded_public_snapshot",
        "economic_evidence": False,
        "task_writer": False,
        "canonical_acceptor": False,
    })
    checked, error = validate_source(refreshed)
    return updated, checked, error


def worker_runtime_evidence() -> tuple[dict[str, Any], str | None]:
    """Use a recent Worker result, never a Hub-side version assumption."""
    result = read_jsonl_tail(RESULTS, limit=12000, max_bytes=64 * 1024 * 1024, include_recovered=True)
    for row in reversed(result.get("records") or []):
        if not isinstance(row, dict):
            continue
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        raw_freqtrade = "\n".join(
            str(details.get(key) or "")
            for key in ("freqtrade_client_version", "freqtrade_version")
        )
        frequency = FREQTRADE_RE.search(raw_freqtrade)
        ccxt = str(details.get("ccxt_version") or "")
        ccxt_match = re.search(r"^[0-9]+(?:\.[0-9]+)+$", ccxt) or CCXT_RE.search(raw_freqtrade)
        if not frequency or not ccxt_match:
            continue
        observed_at = parse_iso(row.get("completed_at") or row.get("timestamp") or row.get("created_at"))
        if observed_at is None:
            continue
        if (datetime.now(timezone.utc) - observed_at).total_seconds() > 7 * 24 * 60 * 60:
            continue
        return {
            "freqtrade_version_expected": frequency.group(1),
            "ccxt_version_expected": ccxt_match.group(1),
            "runtime_evidence_task_id": row.get("task_id"),
            "runtime_evidence_result_id": row.get("result_id"),
            "runtime_evidence_observed_at": observed_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        }, None
    return {}, "worker_runtime_version_evidence_missing_or_stale"


def build_bundle(source: dict[str, Any], symbols: list[str], runtime: dict[str, Any]) -> tuple[bytes, dict[str, Any]]:
    raw = source.get("raw") if isinstance(source.get("raw"), dict) else {}
    source_symbols = raw.get("symbols") if isinstance(raw.get("symbols"), list) else []
    ids = {pair_symbol_id(value) for value in symbols}
    selected = [copy.deepcopy(item) for item in source_symbols if isinstance(item, dict) and str(item.get("symbol") or "") in ids]
    found = {str(item.get("symbol") or "") for item in selected}
    if found != ids:
        raise ValueError("source_missing_required_symbol")
    selected.sort(key=lambda item: str(item.get("symbol") or ""))
    bundle = {
        "schema_version": BUNDLE_SCHEMA,
        "artifact_type": "freqtrade_offline_market_metadata_bundle",
        "generated_at": source["observed_at"],
        "semantic_class": "AS_OF_AUTHORITATIVE_SNAPSHOT",
        "historical_truth": False,
        "network_mode": "offline_replay_fail_closed",
        "source": {
            "source_id": source.get("source_id"),
            "url": source.get("source_url"),
            "producer": source.get("producer"),
            "observed_at": source["observed_at"],
            "raw_exchange_info_sha256": source["raw_exchange_info_sha256"],
            "raw_exchange_info_schema": source.get("raw_exchange_info_schema"),
            "raw_artifact_path": source.get("raw_artifact_path"),
        },
        "exchange": {
            "ccxt_id": "binanceusdm",
            "freqtrade_version_expected": runtime["freqtrade_version_expected"],
            "ccxt_version_expected": runtime["ccxt_version_expected"],
            "symbols": selected,
            "required_symbols": symbols,
        },
        "execution_assumptions": {
            "semantic_class": "PRE_REGISTERED_EXECUTION_ASSUMPTION",
            "fee_source": "task_explicit_only",
            "leverage_tier_source": "freqtrade_builtin_static_file",
            "market_metadata_role": "pair_identity_precision_and_limits_startup_compatibility",
            "historical_economic_truth_claim": False,
        },
    }
    return canonical_bytes(bundle) + b"\n", bundle


def contract_for(
    candidate: dict[str, Any],
    *,
    candidate_contract_sha256: str,
    symbols: list[str],
    bundle_filename: str,
    bundle_sha256: str,
    source: dict[str, Any],
    runtime: dict[str, Any],
) -> dict[str, Any]:
    contract = {
        "schema_version": CONTRACT_SCHEMA,
        "contract_hash_algorithm": CONTRACT_HASH_ALGORITHM,
        "candidate_id": candidate["candidate_id"],
        "strategy_contract_sha256": candidate_contract_sha256,
        "metadata_bundle_schema_version": BUNDLE_SCHEMA,
        "bundle_filename": bundle_filename,
        "bundle_sha256": bundle_sha256,
        "raw_exchange_info_sha256": source["raw_exchange_info_sha256"],
        "metadata_semantic_class": "AS_OF_AUTHORITATIVE_SNAPSHOT",
        "historical_truth": False,
        "network_mode": "offline_replay_fail_closed",
        "execution_assumption_semantic_class": "PRE_REGISTERED_EXECUTION_ASSUMPTION",
        "fee_source": "task_explicit_only",
        "exchange": "binanceusdm",
        "market_type": "futures",
        "required_symbols": symbols,
        "freqtrade_version_expected": runtime["freqtrade_version_expected"],
        "ccxt_version_expected": runtime["ccxt_version_expected"],
        "implementation_release": IMPLEMENTATION_RELEASE,
        "execution_contract_revision": EXECUTION_CONTRACT_REVISION,
        "implementation_change_class": "automatic_content_addressed_metadata_supply_v1",
        "metadata_supply_schema_version": "deterministic_validator_metadata_supply_v1",
        "source_id": source.get("source_id"),
        "source_observed_at": source.get("observed_at"),
    }
    contract["execution_contract_sha256"] = stable_hash(contract)
    return contract


def load_contract_registry() -> tuple[dict[str, Any], str | None]:
    registry = read_json(CONTRACT_REGISTRY, {})
    if not isinstance(registry, dict) or registry.get("schema_version") != CONTRACT_REGISTRY_SCHEMA:
        return {}, "contract_registry_missing_or_invalid"
    if registry.get("contract_hash_algorithm") != CONTRACT_HASH_ALGORITHM:
        return {}, "contract_registry_hash_algorithm_invalid"
    if not isinstance(registry.get("entries"), list):
        return {}, "contract_registry_entries_invalid"
    return registry, None


def registry_entry_for(contract: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
    return {
        "candidate_id": contract["candidate_id"],
        "strategy_contract_sha256": contract["strategy_contract_sha256"],
        "execution_contract_sha256": contract["execution_contract_sha256"],
        "raw_artifact_path": source["raw_artifact_path"],
        "raw_artifact_sha256": source["raw_exchange_info_sha256"],
        "source_id": source.get("source_id"),
        "source_observed_at": source.get("observed_at"),
        "execution_contract": contract,
    }


def contract_matches(entry: dict[str, Any], contract: dict[str, Any]) -> bool:
    existing = entry.get("execution_contract") if isinstance(entry.get("execution_contract"), dict) else {}
    existing_identity = {key: value for key, value in existing.items() if key != "execution_contract_sha256"}
    return (
        existing.get("execution_contract_sha256") == stable_hash(existing_identity)
        and existing.get("execution_contract_sha256") == contract.get("execution_contract_sha256")
        and stable_hash(existing_identity) == stable_hash({key: value for key, value in contract.items() if key != "execution_contract_sha256"})
    )


def demand_from_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    demand: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        if not isinstance(row, dict) or not candidate_requires_metadata(row):
            continue
        candidate_id = str(row.get("candidate_id") or "")
        contract_path = resolve_under_root(row.get("contract_path"))
        if not candidate_id or contract_path is None:
            continue
        candidate = read_json(contract_path, {})
        if not isinstance(candidate, dict) or candidate.get("candidate_id") != candidate_id:
            continue
        contract_sha = sha256_file(contract_path)
        key = (candidate_id, contract_sha)
        if key in seen:
            continue
        seen.add(key)
        if str(candidate.get("market_type") or "").lower() != "futures":
            continue
        demand.append({
            "candidate": candidate,
            "candidate_id": candidate_id,
            "contract_path": relative_path(contract_path),
            "strategy_contract_sha256": contract_sha,
            "stage": row.get("stage"),
            "candidate_stage": row.get("candidate_stage"),
        })
    return demand


def ensure_contracts(candidate_rows: list[dict[str, Any]] | None = None, *, write: bool = True) -> dict[str, Any]:
    demand = demand_from_rows(candidate_rows or [])
    result: dict[str, Any] = {
        "event": "deterministic_validator_metadata_artifact_producer_run",
        "schema_version": "deterministic_validator_metadata_supply_v1",
        "producer": "deterministic_validator_metadata_artifact_producer_v1",
        "generated_at": now_iso(),
        "task_writer": False,
        "canonical_acceptor": False,
        "economic_evidence": False,
        "demand_count": len(demand),
        "decisions": [],
        "status": "NO_DEMAND" if not demand else "OK",
    }
    if not demand:
        return result
    registry, source, source_error = load_source_registry()
    if source_error:
        result.update(status="FAIL_CLOSED", reason=source_error)
        return result
    source, source_error = validate_source(source)
    if source_error:
        result.update(status="FAIL_CLOSED", reason=source_error)
        return result
    registry, source, source_error = refresh_source_if_needed(registry, source, write=write)
    if source_error:
        result.update(status="FAIL_CLOSED", reason=source_error)
        return result
    runtime, runtime_error = worker_runtime_evidence()
    if runtime_error:
        result.update(status="FAIL_CLOSED", reason=runtime_error)
        return result
    contract_registry, registry_error = load_contract_registry()
    if registry_error:
        result.update(status="FAIL_CLOSED", reason=registry_error)
        return result
    entries = [item for item in contract_registry.get("entries") or [] if isinstance(item, dict)]
    changed = False
    for item in demand:
        decision = {
            "candidate_id": item["candidate_id"],
            "strategy_contract_sha256": item["strategy_contract_sha256"],
            "contract_path": item["contract_path"],
            "stage": item.get("stage"),
            "status": "FAIL_CLOSED",
        }
        try:
            symbols = required_symbols(item["candidate"])
            bundle_bytes, _bundle = build_bundle(source, symbols, runtime)
            bundle_sha = hashlib.sha256(bundle_bytes).hexdigest()
            bundle_filename = f"validator_metadata_bundle_v1_{bundle_sha}.json"
            bundle_path = PACKAGE_DIR / bundle_filename
            contract = contract_for(
                item,
                candidate_contract_sha256=item["strategy_contract_sha256"],
                symbols=symbols,
                bundle_filename=bundle_filename,
                bundle_sha256=bundle_sha,
                source=source,
                runtime=runtime,
            )
            entry = registry_entry_for(contract, source)
            matches = [
                existing for existing in entries
                if existing.get("candidate_id") == item["candidate_id"]
                and str(existing.get("strategy_contract_sha256") or "").lower()
                == item["strategy_contract_sha256"]
            ]
            if len(matches) > 1:
                raise ValueError("registry_duplicate_current_binding_fail_closed")
            if bundle_path.exists() and sha256_file(bundle_path) != bundle_sha:
                raise ValueError("content_addressed_bundle_path_collision_fail_closed")
            if matches and contract_matches(matches[0], contract):
                decision.update(
                    status="UNCHANGED",
                    execution_contract_sha256=contract["execution_contract_sha256"],
                    bundle_filename=bundle_filename,
                    bundle_sha256=bundle_sha,
                )
            else:
                if write and not bundle_path.exists():
                    atomic_bytes(bundle_path, bundle_bytes)
                if write:
                    prior = matches[0] if matches else {}
                    entries = [existing for existing in entries if existing not in matches]
                    entries.append(entry)
                    changed = True
                    append_once(PUBLICATION_LEDGER, {
                        "publication_id": "validator-metadata:" + stable_hash({
                            "candidate_id": item["candidate_id"],
                            "strategy_contract_sha256": item["strategy_contract_sha256"],
                            "execution_contract_sha256": contract["execution_contract_sha256"],
                        })[:32],
                        "event": "deterministic_validator_metadata_contract_published",
                        "schema_version": "deterministic_validator_metadata_publication_v1",
                        "candidate_id": item["candidate_id"],
                        "strategy_contract_sha256": item["strategy_contract_sha256"],
                        "execution_contract_sha256": contract["execution_contract_sha256"],
                        "supersedes_execution_contract_sha256": prior.get("execution_contract_sha256") or None,
                        "bundle_filename": bundle_filename,
                        "bundle_sha256": bundle_sha,
                        "raw_exchange_info_sha256": source["raw_exchange_info_sha256"],
                        "source_id": source.get("source_id"),
                        "source_observed_at": source.get("observed_at"),
                        "required_symbols": symbols,
                        "runtime_evidence": runtime,
                        "publication_semantics": "research_only_outcome_blind_offline_metadata_supply",
                        "network_proxy": False,
                        "economic_evidence": False,
                        "task_writer": False,
                        "canonical_acceptor": False,
                        "published_at": now_iso(),
                    })
                decision.update(
                    status="PUBLISHED" if write else "WOULD_PUBLISH",
                    execution_contract_sha256=contract["execution_contract_sha256"],
                    bundle_filename=bundle_filename,
                    bundle_sha256=bundle_sha,
                    raw_exchange_info_sha256=source["raw_exchange_info_sha256"],
                    required_symbols=symbols,
                )
        except (OSError, TypeError, ValueError) as exc:
            decision["reason"] = f"{type(exc).__name__}:{str(exc)[:240]}"
            result["status"] = "FAIL_CLOSED"
        result["decisions"].append(decision)
    if write and changed:
        updated = {
            **contract_registry,
            "generated_at": now_iso(),
            "entries": sorted(
                entries,
                key=lambda entry: (
                    str(entry.get("candidate_id") or ""),
                    str(entry.get("strategy_contract_sha256") or ""),
                ),
            ),
        }
        atomic_json(CONTRACT_REGISTRY, updated)
        result["registry_sha256"] = sha256_file(CONTRACT_REGISTRY)
    result["published_count"] = sum(item.get("status") == "PUBLISHED" for item in result["decisions"])
    result["unchanged_count"] = sum(item.get("status") == "UNCHANGED" for item in result["decisions"])
    return result


def register_development_contract(root, data, candidate_id, candidate_contract_sha256):
    """Reuse a reviewed offline assumption through the existing registry owner."""
    import autonomous_development as owner
    from safe_task_ingestion import validate_deterministic_validator_metadata_contract
    root = Path(root)
    p = owner.policy(root)
    if data != owner.data_scope(root, p, data['scope_id']):
        raise ValueError('metadata_development_scope_changed')
    if not any(a['candidate_id'] == candidate_id for a in owner.admissions(root)):
        raise ValueError('metadata_development_not_admitted')
    original = data['task_template']['params']['deterministic_validator_metadata']
    if validate_deterministic_validator_metadata_contract(data['task_template']):
        raise ValueError('metadata_development_parent_invalid')
    contract = dict(original, candidate_id=candidate_id, strategy_contract_sha256=candidate_contract_sha256)
    contract.pop('execution_contract_sha256')
    contract['execution_contract_sha256'] = stable_hash(contract)
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_PATH.open('a') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        path = root / '11_packages/deterministic_validator_metadata_contract_registry_v1.json'
        registry = read_json(path, {})
        if registry.get('schema_version') != CONTRACT_REGISTRY_SCHEMA:
            raise ValueError('metadata_native_registry_missing')
        parents = [e for e in registry['entries'] if e.get('candidate_id') == original['candidate_id']
                   and e.get('strategy_contract_sha256') == original['strategy_contract_sha256']]
        if len(parents) != 1 or parents[0]['execution_contract'] != original:
            raise ValueError('metadata_parent_registry_changed')
        entry = dict(parents[0], candidate_id=candidate_id, strategy_contract_sha256=candidate_contract_sha256,
                     execution_contract_sha256=contract['execution_contract_sha256'], execution_contract=contract)
        matches = [e for e in registry['entries'] if e.get('candidate_id') == candidate_id]
        if matches and matches != [entry]:
            raise ValueError('metadata_development_identity_conflict')
        if not matches:
            atomic_json(path, {**registry, 'entries': [*registry['entries'], entry]})
    return contract


def run(*, candidate_rows: list[dict[str, Any]] | None = None, write: bool = True) -> dict[str, Any]:
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_PATH.open("w", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        result = ensure_contracts(candidate_rows, write=write)
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--candidate-state", default=str(ROOT / "14_ledgers/strategy_family_candidate_state.json"))
    args = parser.parse_args()
    state = read_json(Path(args.candidate_state), {})
    rows = state.get("candidates") if isinstance(state, dict) else []
    result = run(candidate_rows=rows if isinstance(rows, list) else [], write=not args.dry_run)
    print(json.dumps(result, ensure_ascii=True, indent=2, sort_keys=True))
    return 0 if result.get("status") in {"OK", "NO_DEMAND"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
