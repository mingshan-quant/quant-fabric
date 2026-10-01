#!/usr/bin/env python3
"""V7 multi-asset identity, role lease, and bounded opportunity engine.

This organ is intentionally small.  It does not own tasks, results, execution
quality, or trading gates.  It turns official market identity plus bounded
canonical evidence into low-cost candidates consumed by the existing observer.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
ROOT_POINTER = ROOT / "00_root_seed" / "current_root_package.json"
STATE_PATH = LEDGERS / "multi_asset_factory_state_v7.json"
ROLE_PATH = LEDGERS / "asset_role_lease_v7.json"
MARKET_PATH = REPORTS / "binance_usdm_market_capability_v7.json"

SOURCE = "v7_market_opportunity_engine_v1"
EXCHANGE_INFO_URL = "https://fapi.binance.com/fapi/v1/exchangeInfo"
UNIVERSE = {
    "BNB/USDT:USDT": "BNBUSDT",
    "BTC/USDT:USDT": "BTCUSDT",
    "ETH/USDT:USDT": "ETHUSDT",
}
TERMINAL_TASK_STATES = {"success", "completed", "partial", "failed", "cancelled", "archived"}
ACTIVE_TASK_STATES = {"pending", "claimed", "running"}


def now_utc() -> datetime:
    override = os.environ.get("V7_NOW")
    if override:
        return datetime.fromisoformat(override.replace("Z", "+00:00")).astimezone(timezone.utc)
    return datetime.now(timezone.utc)


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {} if default is None else default


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    finally:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass


def parse_ts(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def tail_jsonl(path: Path, max_bytes: int = 4_000_000) -> list[dict[str, Any]]:
    """Read a bounded suffix and ignore only a possible leading partial row."""
    try:
        with path.open("rb") as handle:
            size = handle.seek(0, os.SEEK_END)
            start = max(0, size - max_bytes)
            handle.seek(start)
            raw = handle.read()
    except OSError:
        return []
    lines = raw.splitlines()
    if start and lines:
        lines = lines[1:]
    rows: list[dict[str, Any]] = []
    for line in lines:
        try:
            item = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if isinstance(item, dict):
            rows.append(item)
    return rows


def current_root_version() -> str:
    pointer = read_json(ROOT_POINTER, {})
    return str(pointer.get("current_root_package_version") or pointer.get("version") or "UNKNOWN")


def is_v7_active() -> bool:
    return current_root_version().upper().startswith("V7")


def fetch_market_snapshot(now: datetime, refresh_seconds: int = 3600) -> dict[str, Any]:
    cached = read_json(MARKET_PATH, {})
    cached_at = parse_ts(cached.get("fetched_at")) if isinstance(cached, dict) else None
    if cached_at and (now - cached_at).total_seconds() < refresh_seconds:
        return cached

    symbols: dict[str, dict[str, Any]] = {}
    error = ""
    try:
        request = urllib.request.Request(
            EXCHANGE_INFO_URL,
            headers={"User-Agent": "quant-fabric-v7-market-identity/1"},
        )
        with urllib.request.urlopen(request, timeout=12) as response:
            payload = json.load(response)
        by_symbol = {
            str(row.get("symbol")): row
            for row in payload.get("symbols", [])
            if isinstance(row, dict)
        }
        for pair, symbol in UNIVERSE.items():
            row = by_symbol.get(symbol) or {}
            checks = {
                "symbol_present": bool(row),
                "status_trading": row.get("status") == "TRADING",
                "contract_perpetual": row.get("contractType") == "PERPETUAL",
                "quote_usdt": row.get("quoteAsset") == "USDT",
                "margin_usdt": row.get("marginAsset") == "USDT",
            }
            symbols[pair] = {
                "pair": pair,
                "symbol": symbol,
                "status": row.get("status"),
                "contract_type": row.get("contractType"),
                "quote_asset": row.get("quoteAsset"),
                "margin_asset": row.get("marginAsset"),
                "onboard_date": row.get("onboardDate"),
                "identity_checks": checks,
                "identity_ok": all(checks.values()),
            }
    except Exception as exc:  # network failure is a visible identity gate, not a crash
        error = f"{type(exc).__name__}:{exc}"[:500]
        if isinstance(cached, dict) and cached.get("symbols"):
            cached = dict(cached)
            cached["refresh_error"] = error
            cached["stale"] = True
            cached["last_refresh_attempt_at"] = now.isoformat()
            atomic_write_json(MARKET_PATH, cached)
            return cached

    snapshot = {
        "event": "binance_usdm_market_capability_v7",
        "source": SOURCE,
        "official_endpoint": EXCHANGE_INFO_URL,
        "fetched_at": now.isoformat(),
        "stale": False,
        "refresh_error": error,
        "symbols": symbols,
        "sha256": hashlib.sha256(
            json.dumps(symbols, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
    }
    atomic_write_json(MARKET_PATH, snapshot)
    return snapshot


def latest_task_state(rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        task_id = str(row.get("task_id") or "")
        if task_id:
            latest[task_id] = row
    return latest


def pair_from_row(row: dict[str, Any]) -> str:
    params = row.get("params") if isinstance(row.get("params"), dict) else {}
    return str(row.get("pair") or row.get("asset") or params.get("pair") or "")


def task_coverage(tasks: dict[str, dict[str, Any]], pair: str, now: datetime) -> dict[str, Any]:
    matches = []
    for row in tasks.values():
        params = row.get("params") if isinstance(row.get("params"), dict) else {}
        if pair_from_row(row) != pair:
            continue
        if str(row.get("source_metric") or params.get("purpose") or "") != "v7_asset_data_coverage":
            continue
        matches.append(row)
    matches.sort(key=lambda row: str(row.get("timestamp") or row.get("created_at") or ""))
    latest = matches[-1] if matches else {}
    timestamp = parse_ts(latest.get("timestamp") or latest.get("created_at"))
    age_hours = round((now - timestamp).total_seconds() / 3600, 2) if timestamp else None
    return {
        "task_id": latest.get("task_id"),
        "status": str(latest.get("status") or "MISSING"),
        "timestamp": latest.get("timestamp") or latest.get("created_at"),
        "age_hours": age_hours,
        "has_active_task": str(latest.get("status") or "").lower() in ACTIVE_TASK_STATES,
        "terminal_observed": str(latest.get("status") or "").lower() in TERMINAL_TASK_STATES,
    }


def evidence_profile(eq_rows: list[dict[str, Any]], pair: str) -> dict[str, Any]:
    rows = [row for row in eq_rows if pair_from_row(row) == pair]
    independent = [
        row for row in rows
        if row.get("sealed_oos_id")
        or "oos" in str(row.get("candidate_stage") or row.get("research_axis") or "").lower()
        or "walk_forward" in str(row.get("research_axis") or "").lower()
    ]
    positive = [
        row for row in rows
        if float(row.get("net_pnl") or row.get("pnl") or 0) > 0
        and float(row.get("profit_factor") or 0) > 1
    ]
    verified = [
        row for row in independent
        if int(row.get("verified_positive") or 0) == 1
    ]
    latest = rows[-1] if rows else {}
    return {
        "eq_rows_bounded": len(rows),
        "positive_rows_bounded": len(positive),
        "verified_rows_bounded": len(verified),
        "independent_rows_bounded": len(independent),
        "latest_evidence_at": latest.get("timestamp") or latest.get("absorbed_at"),
        "latest_net_pnl": latest.get("net_pnl") or latest.get("pnl"),
        "latest_profit_factor": latest.get("profit_factor"),
    }


def compute_role_scores(
    profiles: dict[str, dict[str, Any]], now: datetime
) -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    scores: dict[str, float] = {}
    components: dict[str, dict[str, float]] = {}
    for pair, profile in profiles.items():
        evidence_continuity = float(min(int(profile.get("eq_rows_bounded") or 0), 20))
        independent_quality = float(
            min(int(profile.get("independent_rows_bounded") or 0), 5) * 4
        )
        verified_quality = float(min(int(profile.get("verified_rows_bounded") or 0), 5) * 2)
        latest_at = parse_ts(profile.get("latest_evidence_at"))
        freshness = 0.0
        if latest_at:
            age_hours = max(0.0, (now - latest_at).total_seconds() / 3600)
            freshness = round(max(0.0, 6.0 - min(age_hours / 24.0, 6.0)), 3)
        components[pair] = {
            "base_identity_score": 30.0,
            "bounded_evidence_continuity": evidence_continuity,
            "independent_evidence_quality": independent_quality,
            "verified_fee_after_evidence": verified_quality,
            "freshness": freshness,
        }
        scores[pair] = round(sum(components[pair].values()), 3)
    return scores, components


def latest_worker_states(rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        node_id = str(row.get("node_id") or "")
        if node_id in {"local-01", "local-02"}:
            latest[node_id] = row
    return latest


def route_for_data_locality(
    workers: dict[str, dict[str, Any]], now: datetime
) -> dict[str, Any]:
    required = {
        "binance_vision_public_data",
        "incremental_split_download",
        "freqtrade_native_windows",
    }
    preferred = "local-02"
    worker = workers.get(preferred) or {}
    seen_at = parse_ts(worker.get("timestamp") or worker.get("last_seen"))
    age_seconds = (now - seen_at).total_seconds() if seen_at else None
    capabilities = set(worker.get("capabilities") or [])
    missing = sorted(required - capabilities)
    healthy = bool(
        worker
        and not missing
        and age_seconds is not None
        and age_seconds <= 900
        and not str(worker.get("current_task") or "")
    )
    return {
        "selected_node": preferred if healthy else None,
        "preferred_data_location": preferred,
        "required_capabilities": sorted(required),
        "missing_capabilities": missing,
        "heartbeat_age_seconds": round(age_seconds, 3) if age_seconds is not None else None,
        "current_load": {
            "cpu_percent": worker.get("cpu_percent"),
            "memory_used_gb": worker.get("memory_used_gb"),
            "disk_free_gb": worker.get("disk_free_gb"),
            "current_task": worker.get("current_task") or "",
        },
        "value_reason": "keep prerequisite data on the same node that owns structured validation",
        "fallback_policy": "WAIT_WITH_REASON_IF_PREFERRED_DATA_NODE_UNAVAILABLE",
        "route_gate": "PASS" if healthy else "WAIT_WITH_REASON",
    }


def build_state(now: datetime, refresh_market: bool = True) -> dict[str, Any]:
    root_version = current_root_version()
    market = (
        fetch_market_snapshot(now, 0)
        if refresh_market
        else read_json(MARKET_PATH, {})
    )
    task_rows = tail_jsonl(LEDGERS / "tasks.jsonl", max_bytes=3_000_000)
    tasks = latest_task_state(task_rows)
    eq_rows = tail_jsonl(LEDGERS / "execution_quality_ledger.jsonl", max_bytes=4_000_000)
    heartbeat_rows = tail_jsonl(LEDGERS / "heartbeats.jsonl", max_bytes=2_000_000)
    workers = latest_worker_states(heartbeat_rows)
    data_route = route_for_data_locality(workers, now)
    profiles = {pair: evidence_profile(eq_rows, pair) for pair in UNIVERSE}
    scores, score_components = compute_role_scores(profiles, now)
    hot_pair = max(scores, key=scores.get)
    previous_roles = read_json(ROLE_PATH, {})
    role_rows: dict[str, dict[str, Any]] = {}
    candidates: list[dict[str, Any]] = []
    market_symbols = market.get("symbols") if isinstance(market.get("symbols"), dict) else {}
    active = is_v7_active()
    start_date = (now - timedelta(days=180)).strftime("%Y%m%d")
    end_date = (now - timedelta(days=2)).strftime("%Y%m%d")
    timerange = f"{start_date}-{end_date}"

    for pair in UNIVERSE:
        identity = market_symbols.get(pair) if isinstance(market_symbols.get(pair), dict) else {}
        coverage = task_coverage(tasks, pair, now)
        if (
            pair == hot_pair
            and coverage.get("status") == "MISSING"
            and int(profiles[pair].get("eq_rows_bounded") or 0) > 0
        ):
            coverage.update({
                "status": "CANONICAL_EVIDENCE_PRESENT_COVERAGE_NOT_RECHECKED",
                "source": "execution_quality_bounded",
                "evidence_rows_bounded": int(profiles[pair]["eq_rows_bounded"]),
                "coverage_assertion": "UNKNOWN_NOT_RECHECKED",
            })
        role = "HOT_ALPHA" if pair == hot_pair else "WARM_CHALLENGER"
        if not identity.get("identity_ok"):
            role = "ASSET_IDENTITY_BLOCKED"
        lease_seed = f"{pair}|{role}|{now:%Y-%m-%d}"
        lease_id = "v7-lease-" + hashlib.sha256(lease_seed.encode()).hexdigest()[:16]
        old_role = ((previous_roles.get("asset_roles") or {}).get(pair) or {}) if isinstance(previous_roles, dict) else {}
        preserve_lease = old_role.get("lease_id") == lease_id and old_role.get("role") == role
        started_at = old_role.get("started_at") if preserve_lease else now.isoformat()
        expires_at = old_role.get("expires_at") if preserve_lease else (now + timedelta(hours=24)).isoformat()
        role_rows[pair] = {
            "asset": pair,
            "role": role,
            "role_score": scores[pair],
            "role_score_components": score_components[pair],
            "lease_id": lease_id,
            "started_at": started_at,
            "expires_at": expires_at,
            "reason": "highest bounded evidence quality and continuity score" if role == "HOT_ALPHA" else "low-cost independent evidence gap",
            "identity": identity,
            "evidence_profile": profiles[pair],
            "data_coverage": coverage,
            "compute_budget": "HOT_BOUNDED" if role == "HOT_ALPHA" else "WARM_LOW_COST_ONLY",
            "exit_gate": "lease_expiry_or_higher_information_gain_challenger",
        }
        if not active or pair == hot_pair or not identity.get("identity_ok"):
            continue
        age = coverage.get("age_hours")
        cooldown_open = age is None or float(age) >= 24.0
        if coverage.get("has_active_task") or not cooldown_open:
            continue
        if data_route.get("route_gate") != "PASS":
            role_rows[pair]["data_gate_route"] = data_route
            role_rows[pair]["data_gate_status"] = "WAIT_WITH_REASON"
            continue
        dedup = "v7-coverage-" + hashlib.sha256(f"{pair}|1h,4h|{timerange}".encode()).hexdigest()[:20]
        candidates.append({
            "candidate": "v7_asset_data_coverage",
            "target_pair": pair,
            "timeframe": "1h",
            "timeframes": ["1h", "4h"],
            "timerange": timerange,
            "dedup_key": dedup,
            "target_node": data_route["selected_node"],
            "route_decision": data_route,
            "role": role,
            "lease_id": role_rows[pair]["lease_id"],
            "opportunity_id": "v7-gap-" + hashlib.sha256(f"{pair}|data_coverage".encode()).hexdigest()[:16],
            "research_only": True,
            "live_forbidden": True,
            "deploy_forbidden": True,
            "value_gate": {
                "state": "PASS",
                "reason": "challenger has no bounded execution-quality lineage; data gate is prerequisite",
            },
            "resource_gate": {
                "state": "PASS",
                "mode": "check_only",
                "maximum_tasks_per_asset_per_24h": 1,
            },
            "identity_gate": identity,
        })

    hard_gate = read_json(LEDGERS / "level_gate_v2.json", {})
    state = {
        "event": "multi_asset_factory_state_v7",
        "source": SOURCE,
        "timestamp": now.isoformat(),
        "root_version": root_version,
        "mode": "ACTIVE" if active else "SHADOW",
        "universe": list(UNIVERSE),
        "market_type": "Binance USDT-M Futures perpetual",
        "hot_asset": hot_pair,
        "asset_roles": role_rows,
        "opportunity_candidates": candidates,
        "candidate_count": len(candidates),
        "role_policy": {
            "maximum_hot_assets": 1,
            "hot_is_lease_not_constitution": True,
            "ranking_metric": "bounded_evidence_continuity_then_information_gain",
            "canonical_owner": "v7_market_opportunity_engine",
            "decision_function": "asset_role_auction",
            "hub_heavy_compute_forbidden": True,
        },
        "worker_route_state": {
            "latest_workers": {
                node: {
                    "timestamp": row.get("timestamp") or row.get("last_seen"),
                    "status": row.get("status"),
                    "current_task": row.get("current_task") or "",
                    "worker_version": row.get("worker_version"),
                    "package_hash": row.get("package_hash"),
                }
                for node, row in workers.items()
            },
            "data_locality_route": data_route,
        },
        "hard_gates": {
            "verified_positive": hard_gate.get("verified_positive", 0),
            "forward_candidate": hard_gate.get("forward_candidate", 0),
            "live_small_readiness": hard_gate.get("live_small_readiness", "NOT_READY"),
            "authorization_scope_changed": False,
        },
        "market_snapshot_path": str(MARKET_PATH),
        "previous_role_state_sha256": hashlib.sha256(
            json.dumps(previous_roles, sort_keys=True).encode()
        ).hexdigest() if previous_roles else None,
    }
    return state


def refresh(write: bool = True, refresh_market: bool = True) -> dict[str, Any]:
    state = build_state(now_utc(), refresh_market=refresh_market)
    if write:
        atomic_write_json(STATE_PATH, state)
        atomic_write_json(ROLE_PATH, {
            "event": "asset_role_lease_v7",
            "timestamp": state["timestamp"],
            "source": SOURCE,
            "root_version": state["root_version"],
            "mode": state["mode"],
            "hot_asset": state["hot_asset"],
            "asset_roles": state["asset_roles"],
            "hard_gates": state["hard_gates"],
        })
    return state


def observer_candidates(refresh_state: bool = True) -> list[dict[str, Any]]:
    state = refresh(write=True, refresh_market=False) if refresh_state else read_json(STATE_PATH, {})
    candidates = state.get("opportunity_candidates") if isinstance(state, dict) else []
    return candidates if isinstance(candidates, list) else []


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-write", action="store_true")
    parser.add_argument("--cached-market", action="store_true")
    args = parser.parse_args()
    state = refresh(write=not args.no_write, refresh_market=not args.cached_market)
    print(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
