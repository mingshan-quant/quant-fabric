#!/usr/bin/env python3
"""Small, shared Binance public-request guard for Hub-side producers.

The guard is deliberately a local coordination primitive, not a second
scheduler or a claim on exchange truth.  All Hub processes share one locked
state file per host.  Exchange-provided usage headers and exchangeInfo limits
are observations; the fallback limit is only a conservative local safety
floor used until those observations exist.
"""

from __future__ import annotations

import contextlib
import email.utils
import fcntl
import hashlib
import json
import os
import re
import socket
import ssl
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
STATE_PATH = LEDGERS / "binance_futures_rate_limit_state.json"
LOCK_PATH = LEDGERS / ".binance_futures_rate_limit_state.lock"
LEGACY_MICROSTRUCTURE_STATE_PATH = LEDGERS / "usdm_microstructure_1h_state.json"
LEGACY_SCHEMA_VERSION = "binance_futures_rate_limit_state_v1"
SCHEMA_VERSION = "binance_futures_rate_limit_state_v2"
HEADROOM_RATIO = 0.20
MAX_INFLIGHT_PER_HOST = 2
RESERVATION_TTL_MS = 5 * 60 * 1000
EVENT_LIMIT = 128
QUOTA_REQUEST_RETENTION_MS = 5 * 60 * 1000
QUOTA_EVENT_LIMIT = 1200
ROUTE_418_GRACE_SECONDS = 2 * 60 * 60
ROUTE_418_GRACE_MAX_SECONDS = 24 * 60 * 60
SAFE_PROBE_URL = "https://fapi.binance.com/fapi/v1/time"
SAFE_PROBE_PRODUCER = "binance_guard_safe_probe_recovery"
SAFE_PROBE_FAILURE_BACKOFF_BASE_SECONDS = 10 * 60
SAFE_PROBE_FAILURE_BACKOFF_MAX_SECONDS = 60 * 60

# These are endpoint-published IP quotas, not guesses derived from the
# exchangeInfo REQUEST_WEIGHT table.  Keep the source and observation time in
# state so a future documentation change can supersede the policy explicitly.
ENDPOINT_FAMILY_POLICIES = {
    "futures_data_open_interest_hist": {
        "path": "/futures/data/openInterestHist",
        "limit": 1000,
        "external_limit": 1000,
        "limit_kind": "official_endpoint_limit",
        "window_ms": 5 * 60 * 1000,
        "headroom_ratio": HEADROOM_RATIO,
        "scope": "ip",
        "request_weight": 0,
        "limit_basis": "official_endpoint_documentation",
        "source_url": "https://binance.github.io/binance-connector-js/classes/_binance_derivatives-trading-usds-futures.DerivativesTradingUsdsFuturesRestAPI.MarketDataApi.html",
    },
    "futures_data_taker_buy_sell": {
        "path": "/futures/data/takerlongshortRatio",
        "limit": 1000,
        "external_limit": 1000,
        "limit_kind": "official_endpoint_limit",
        "window_ms": 5 * 60 * 1000,
        "headroom_ratio": HEADROOM_RATIO,
        "scope": "ip",
        "request_weight": 0,
        "limit_basis": "official_endpoint_documentation",
        "source_url": "https://binance.github.io/binance-connector-js/classes/_binance_derivatives-trading-usds-futures.DerivativesTradingUsdsFuturesRestAPI.MarketDataApi.html",
    },
    "futures_data_basis": {
        "path": "/futures/data/basis",
        # Binance publishes weight=0 for this endpoint but does not publish
        # the numeric family quota in the current reference.  A small local
        # cap is therefore fail-closed policy, never presented as exchange
        # truth, and is sufficient for the normal three-asset hourly refresh.
        "limit": 4,
        "external_limit": None,
        "limit_kind": "local_fail_closed_unknown_quota_cap",
        "window_ms": 5 * 60 * 1000,
        "headroom_ratio": HEADROOM_RATIO,
        "scope": "ip",
        "request_weight": 0,
        "limit_basis": "official_endpoint_weight_zero_endpoint_quota_unpublished",
        "source_url": "https://binance.github.io/binance-connector-js/classes/_binance_derivatives-trading-usds-futures.DerivativesTradingUsdsFuturesRestAPI.MarketDataApi.html",
    },
}


class GuardedRequestError(RuntimeError):
    """A request was rejected or failed with machine-readable network facts."""

    def __init__(
        self,
        category: str,
        reason: str,
        *,
        status: int | None = None,
        body: str = "",
        headers: dict[str, str] | None = None,
        retry_at_ms: int | None = None,
        response_observed: bool = False,
        scope: str | None = None,
        endpoint_family: str | None = None,
    ) -> None:
        self.category = category
        self.reason = reason
        self.status = status
        self.body = (body or "")[:1000]
        self.headers = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
        self.retry_at_ms = retry_at_ms
        self.response_observed = bool(response_observed)
        self.scope = scope
        self.endpoint_family = endpoint_family
        label = f"{category}:{reason}"
        if status is not None:
            label = f"http_{status}:{label}"
        super().__init__(label[:600])


def _now_ms() -> int:
    return int(time.time() * 1000)


def _iso(ms: int | None = None) -> str:
    return datetime.fromtimestamp((ms or _now_ms()) / 1000, tz=timezone.utc).isoformat()


def _atomic_write(path: Path, value: dict[str, Any]) -> None:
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
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp_name)


def _read_state() -> dict[str, Any]:
    try:
        raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and raw.get("schema_version") in {
            LEGACY_SCHEMA_VERSION,
            SCHEMA_VERSION,
        }:
            if raw.get("schema_version") == LEGACY_SCHEMA_VERSION:
                raw["schema_version"] = SCHEMA_VERSION
                raw["migrated_from"] = LEGACY_SCHEMA_VERSION
            raw.setdefault("hosts", {})
            raw.setdefault("reservations", {})
            raw.setdefault("recent_requests", {})
            raw.setdefault("events", [])
            for value in raw["hosts"].values():
                if isinstance(value, dict):
                    value.setdefault("quota_buckets", {})
                    value.setdefault("last_rate_limit_observation", None)
            return raw
    except (OSError, json.JSONDecodeError):
        pass
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "hub_host_egress_shared",
        "created_at": _iso(),
        "updated_at": _iso(),
        "hosts": {},
        "reservations": {},
        "recent_requests": {},
        "events": [],
        "legacy_seeded": False,
    }


@contextlib.contextmanager
def _locked_state(now_ms: int | None = None) -> Iterator[dict[str, Any]]:
    now_ms = now_ms or _now_ms()
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_PATH.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        state = _read_state()
        _reconcile_quota_policies(state)
        _prune(state, now_ms)
        _seed_legacy_circuit(state, now_ms)
        try:
            yield state
        finally:
            state["updated_at"] = _iso(now_ms)
            _atomic_write(STATE_PATH, state)
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _host(url: str) -> str:
    return (urllib.parse.urlsplit(url).hostname or "unknown").lower()


def _route_key(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    return f"{parsed.path or '/'}"


def _url_key(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def _fallback_limit(host: str) -> int:
    env_value = os.environ.get("QF_BINANCE_FALLBACK_WEIGHT_PER_MINUTE", "")
    try:
        configured = int(env_value)
        if configured > 0:
            return configured
    except ValueError:
        pass
    # This is a local safety floor, not an assertion about Binance's quota.
    return 60 if host == "fapi.binance.com" else 120


def _new_host_state(host: str) -> dict[str, Any]:
    return {
        "host": host,
        "fallback_soft_limit_per_minute": _fallback_limit(host),
        "limit_basis": "local_conservative_fallback_until_exchange_observation",
        "dynamic_limits": [],
        "current_window_start_ms": 0,
        "reserved_weight": 0,
        "inflight": 0,
        "last_used_weight": {},
        "last_response_headers": {},
        "last_response_at": None,
        "throttle_until_ms": 0,
        "throttle_streak": 0,
        "circuit": {
            "state": "closed",
            "ban_until_ms": 0,
            "ban_streak": 0,
            "probe_in_flight": False,
            "next_safe_probe_at_ms": 0,
            "safe_probe_failure_streak": 0,
            "last_safe_probe_at_ms": 0,
            "last_safe_probe_result": None,
        },
        "counters": {},
        "routes": {},
        "quota_buckets": {},
        "last_rate_limit_observation": None,
    }


def _circuit_state(host_state: dict[str, Any]) -> dict[str, Any]:
    circuit = host_state.setdefault("circuit", {})
    defaults = {
        "state": "closed",
        "ban_until_ms": 0,
        "ban_streak": 0,
        "probe_in_flight": False,
        "next_safe_probe_at_ms": 0,
        "safe_probe_failure_streak": 0,
        "last_safe_probe_at_ms": 0,
        "last_safe_probe_result": None,
    }
    for key, value in defaults.items():
        circuit.setdefault(key, value)
    return circuit


def _host_state(state: dict[str, Any], host: str) -> dict[str, Any]:
    hosts = state.setdefault("hosts", {})
    value = hosts.get(host)
    if not isinstance(value, dict):
        value = _new_host_state(host)
        hosts[host] = value
    value.setdefault("routes", {})
    value.setdefault("counters", {})
    value.setdefault("quota_buckets", {})
    value.setdefault("last_rate_limit_observation", None)
    _circuit_state(value)
    return value


def _route_state(host_state: dict[str, Any], route: str) -> dict[str, Any]:
    routes = host_state.setdefault("routes", {})
    value = routes.get(route)
    if not isinstance(value, dict):
        value = {
            "last_request_at_ms": 0,
            "last_success_at_ms": 0,
            "transient_until_ms": 0,
            "transient_streak": 0,
            "last_category": None,
            "counters": {},
            "rate_limit_streak": 0,
            "rate_limit_until_ms": 0,
            "rate_limit_grace_until_ms": 0,
        }
        routes[route] = value
    value.setdefault("rate_limit_streak", 0)
    value.setdefault("rate_limit_until_ms", 0)
    value.setdefault("rate_limit_grace_until_ms", 0)
    return value


def _endpoint_family(route: str) -> str | None:
    for family, policy in ENDPOINT_FAMILY_POLICIES.items():
        if route == policy["path"]:
            return family
    return None


def _endpoint_policy(family: str | None) -> dict[str, Any] | None:
    if not family:
        return None
    policy = ENDPOINT_FAMILY_POLICIES.get(family)
    return dict(policy) if isinstance(policy, dict) else None


def _apply_quota_policy(bucket: dict[str, Any], policy: dict[str, Any]) -> None:
    # Policy fields are declarations owned by this guard; request history and
    # rejection evidence remain observations and are intentionally preserved.
    for key in (
        "path",
        "scope",
        "limit",
        "external_limit",
        "limit_kind",
        "window_ms",
        "headroom_ratio",
        "request_weight",
        "limit_basis",
        "source_url",
    ):
        if key in policy:
            bucket[key] = policy[key]


def _reconcile_quota_policies(state: dict[str, Any]) -> None:
    for host_state in (state.get("hosts") or {}).values():
        if not isinstance(host_state, dict):
            continue
        buckets = host_state.get("quota_buckets") or {}
        if not isinstance(buckets, dict):
            continue
        for family, bucket in buckets.items():
            if not isinstance(bucket, dict):
                continue
            policy = _endpoint_policy(str(family))
            if policy:
                _apply_quota_policy(bucket, policy)


def _quota_bucket(host_state: dict[str, Any], family: str) -> dict[str, Any]:
    policy = _endpoint_policy(family) or {}
    buckets = host_state.setdefault("quota_buckets", {})
    bucket = buckets.get(family)
    if not isinstance(bucket, dict):
        bucket = {
            "family": family,
            "path": policy.get("path"),
            "scope": policy.get("scope", "ip"),
            "limit": policy.get("limit"),
            "external_limit": policy.get("external_limit", policy.get("limit")),
            "limit_kind": policy.get("limit_kind", "configured_policy"),
            "window_ms": policy.get("window_ms"),
            "headroom_ratio": policy.get("headroom_ratio", HEADROOM_RATIO),
            "request_weight": policy.get("request_weight"),
            "limit_basis": policy.get("limit_basis"),
            "source_url": policy.get("source_url"),
            "coverage_started_at": _iso(),
            "requests": [],
            "last_rejection": None,
        }
        buckets[family] = bucket
    _apply_quota_policy(bucket, policy)
    bucket.setdefault("requests", [])
    bucket.setdefault("coverage_started_at", _iso())
    return bucket


def _prune_quota_bucket(bucket: dict[str, Any], now_ms: int) -> None:
    window_ms = int(bucket.get("window_ms") or 0)
    if window_ms <= 0:
        return
    cutoff = now_ms - window_ms
    requests = [
        item for item in bucket.get("requests", [])
        if isinstance(item, dict) and int(item.get("at_ms") or 0) > cutoff
    ]
    if len(requests) > QUOTA_EVENT_LIMIT:
        requests = requests[-QUOTA_EVENT_LIMIT:]
    bucket["requests"] = requests


def _record_quota_request(
    bucket: dict[str, Any],
    *,
    now_ms: int,
    producer: str,
    route: str,
) -> None:
    _prune_quota_bucket(bucket, now_ms)
    bucket["requests"].append({
        "at_ms": now_ms,
        "producer": producer,
        "route": route,
    })
    if len(bucket["requests"]) > QUOTA_EVENT_LIMIT:
        del bucket["requests"][:-QUOTA_EVENT_LIMIT]


def _quota_usage(bucket: dict[str, Any], now_ms: int) -> int:
    _prune_quota_bucket(bucket, now_ms)
    return len(bucket.get("requests") or [])


def _safe_host_probe(route: str) -> bool:
    return route in {"/fapi/v1/time", "/fapi/v1/exchangeInfo"}


def _safe_probe_backoff_ms(streak: int) -> int:
    seconds = min(
        SAFE_PROBE_FAILURE_BACKOFF_MAX_SECONDS,
        SAFE_PROBE_FAILURE_BACKOFF_BASE_SECONDS * (2 ** min(max(0, streak - 1), 6)),
    )
    return int(seconds * 1000)


def _safe_probe_failed(
    circuit: dict[str, Any],
    *,
    now_ms: int,
    category: str,
    retry_at_ms: int | None = None,
    detail: str | None = None,
) -> dict[str, Any]:
    streak = int(circuit.get("safe_probe_failure_streak") or 0) + 1
    next_at_ms = max(
        now_ms + _safe_probe_backoff_ms(streak),
        int(retry_at_ms or 0),
    )
    circuit["probe_in_flight"] = False
    circuit["safe_probe_failure_streak"] = streak
    circuit["next_safe_probe_at_ms"] = next_at_ms
    circuit["last_safe_probe_at_ms"] = now_ms
    circuit["last_safe_probe_result"] = {
        "at": _iso(now_ms),
        "category": category,
        "outcome": "FAILED_OR_DEFERRED",
        "retry_at_ms": next_at_ms,
        "detail": (detail or "")[:240] or None,
    }
    return circuit["last_safe_probe_result"]


def _safe_probe_recovered(circuit: dict[str, Any], *, now_ms: int, status: int) -> dict[str, Any]:
    circuit["probe_in_flight"] = False
    circuit["next_safe_probe_at_ms"] = 0
    circuit["safe_probe_failure_streak"] = 0
    circuit["last_safe_probe_at_ms"] = now_ms
    circuit["last_safe_probe_result"] = {
        "at": _iso(now_ms),
        "category": "SAFE_PROBE_RECOVERED",
        "outcome": "RECOVERED",
        "status": int(status),
        "retry_at_ms": None,
    }
    return circuit["last_safe_probe_result"]


def _request_weight(url: str, supplied_weight: int) -> int:
    """Use the published zero-weight semantics for the Futures data routes."""
    family = _endpoint_family(_route_key(url))
    policy = _endpoint_policy(family)
    if policy and policy.get("request_weight") == 0:
        return 0
    return max(0, int(supplied_weight))


def _prune(state: dict[str, Any], now_ms: int) -> None:
    reservations = state.setdefault("reservations", {})
    for reservation_id, reservation in list(reservations.items()):
        started = int(reservation.get("started_at_ms") or 0)
        if started <= 0 or now_ms - started <= RESERVATION_TTL_MS:
            continue
        host_state = _host_state(state, str(reservation.get("host") or "unknown"))
        host_state["inflight"] = max(0, int(host_state.get("inflight") or 0) - 1)
        host_state["reserved_weight"] = max(
            0, int(host_state.get("reserved_weight") or 0) - int(
                reservation["weight"] if "weight" in reservation else 1
            )
        )
        reservations.pop(reservation_id, None)
        if bool(reservation.get("safe_probe")):
            circuit = _circuit_state(host_state)
            _safe_probe_failed(
                circuit,
                now_ms=now_ms,
                category="SAFE_PROBE_RESERVATION_EXPIRED",
                detail="reservation_ttl_expired_before_response",
            )
            _counter(host_state, "SAFE_PROBE_RESERVATION_EXPIRED")
            _event(state, {
                "at": _iso(now_ms),
                "host": host_state.get("host"),
                "route": reservation.get("route"),
                "producer": reservation.get("producer"),
                "category": "SAFE_PROBE_RESERVATION_EXPIRED",
                "scope": "local_guard_recovery",
                "response_observed": False,
                "retry_at_ms": circuit.get("next_safe_probe_at_ms"),
                "reservation_id": reservation_id,
            })
    for host, host_state in (state.get("hosts") or {}).items():
        if not isinstance(host_state, dict):
            continue
        circuit = _circuit_state(host_state)
        if circuit.get("state") == "half_open" and circuit.get("probe_in_flight"):
            has_live_probe = any(
                str(reservation.get("host") or "") == str(host)
                and bool(reservation.get("safe_probe"))
                for reservation in reservations.values()
                if isinstance(reservation, dict)
            )
            if not has_live_probe:
                _safe_probe_failed(
                    circuit,
                    now_ms=now_ms,
                    category="SAFE_PROBE_ORPHANED",
                    detail="half_open_probe_in_flight_without_live_reservation",
                )
                _counter(host_state, "SAFE_PROBE_ORPHANED")
                _event(state, {
                    "at": _iso(now_ms),
                    "host": host,
                    "route": "/fapi/v1/time",
                    "producer": SAFE_PROBE_PRODUCER,
                    "category": "SAFE_PROBE_ORPHANED",
                    "scope": "local_guard_recovery",
                    "response_observed": False,
                    "retry_at_ms": circuit.get("next_safe_probe_at_ms"),
                })
        for bucket in (host_state.get("quota_buckets") or {}).values():
            if isinstance(bucket, dict):
                _prune_quota_bucket(bucket, now_ms)
    recent = state.setdefault("recent_requests", {})
    for key, value in list(recent.items()):
        if now_ms - int(value or 0) > 3_600_000:
            recent.pop(key, None)


def _seed_legacy_circuit(state: dict[str, Any], now_ms: int) -> None:
    """Carry forward an active V7 cooldown during the first guard start."""
    if state.get("legacy_seeded"):
        return
    state["legacy_seeded"] = True
    try:
        legacy = json.loads(LEGACY_MICROSTRUCTURE_STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    candidates: list[tuple[int, int, str]] = []
    for value in (legacy.get("rate_limit_cooldowns") or {}).values():
        if not isinstance(value, dict):
            continue
        body_sha256 = str(value.get("body_sha256") or "")
        if body_sha256 == hashlib.sha256(b"").hexdigest():
            body_sha256 = ""
        if not (
            bool(value.get("response_observed"))
            or bool(value.get("response_headers"))
            or body_sha256
        ):
            continue
        status = int(value.get("status") or 0)
        blocked_until = int(value.get("blocked_until_ms") or 0)
        if status in {418, 429} and blocked_until > now_ms:
            candidates.append((status, blocked_until, "legacy_rate_limit_cooldown"))
    # Legacy fetch_errors contain no authenticated response evidence and may
    # have been produced by the old V7 local-denial attribution bug.  They
    # remain in the append-only history but cannot seed a live host circuit.
    if not candidates:
        return
    host_state = _host_state(state, "fapi.binance.com")
    for status, blocked_until, source in candidates:
        if status == 418:
            circuit = _circuit_state(host_state)
            circuit["state"] = "open"
            circuit["ban_until_ms"] = max(int(circuit.get("ban_until_ms") or 0), blocked_until)
            circuit["probe_in_flight"] = False
            circuit["next_safe_probe_at_ms"] = max(
                int(circuit.get("next_safe_probe_at_ms") or 0),
                blocked_until,
            )
        else:
            host_state["throttle_until_ms"] = max(int(host_state.get("throttle_until_ms") or 0), blocked_until)
        _event(state, {
            "at": _iso(now_ms),
            "host": "fapi.binance.com",
            "route": "legacy-v7-state",
            "producer": "binance_rate_limit_guard",
            "category": "LEGACY_COOLDOWN_SEEDED",
            "status": status,
            "retry_at_ms": blocked_until,
            "source": source,
        })


def _counter(host_state: dict[str, Any], category: str) -> None:
    counters = host_state.setdefault("counters", {})
    counters[category] = int(counters.get(category) or 0) + 1


def _event(state: dict[str, Any], payload: dict[str, Any]) -> None:
    events = state.setdefault("events", [])
    events.append(payload)
    del events[:-EVENT_LIMIT]


def _headers(headers: Any) -> dict[str, str]:
    try:
        items = headers.items()
    except AttributeError:
        items = (headers or {}).items()
    return {str(key).lower(): str(value) for key, value in items}


def _selected_headers(headers: dict[str, str]) -> dict[str, str]:
    return {
        key: value
        for key, value in headers.items()
        if key == "retry-after"
        or key == "server"
        or key == "via"
        or key == "date"
        or key.startswith("x-mbx-used-weight-")
    }


def _retry_after_ms(headers: dict[str, str], now_ms: int, fallback_seconds: int) -> int:
    value = str(headers.get("retry-after") or "").strip()
    if value:
        try:
            return now_ms + max(0, int(float(value)) * 1000)
        except ValueError:
            with contextlib.suppress(TypeError, ValueError, OverflowError):
                parsed = email.utils.parsedate_to_datetime(value)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                return max(now_ms, int(parsed.timestamp() * 1000))
    return now_ms + max(1, fallback_seconds) * 1000


def _banned_until_ms(body: str) -> int | None:
    match = re.search(r"banned until\s+(\d{10,16})", body or "", re.IGNORECASE)
    if not match:
        return None
    value = int(match.group(1))
    return value * 1000 if value < 10_000_000_000 else value


def _used_weights(headers: dict[str, str]) -> dict[str, int]:
    result: dict[str, int] = {}
    pattern = re.compile(r"^x-mbx-used-weight-(\d+)([a-z]+)$", re.IGNORECASE)
    for key, value in headers.items():
        match = pattern.match(key)
        if not match:
            continue
        with contextlib.suppress(ValueError):
            result[f"{match.group(1)}{match.group(2).lower()}"] = int(float(value))
    return result


def _interval_ms(number: Any, interval: Any) -> int | None:
    try:
        number = int(number)
    except (TypeError, ValueError):
        return None
    unit = str(interval or "").upper()
    multipliers = {"SECOND": 1000, "MINUTE": 60_000, "HOUR": 3_600_000, "DAY": 86_400_000}
    return number * multipliers.get(unit, 0) if unit in multipliers and number > 0 else None


def _effective_limit(host_state: dict[str, Any]) -> tuple[int, str]:
    choices: list[tuple[int, int, str]] = []
    for row in host_state.get("dynamic_limits") or []:
        if str(row.get("rateLimitType")) != "REQUEST_WEIGHT":
            continue
        window_ms = _interval_ms(row.get("intervalNum"), row.get("interval"))
        limit = row.get("limit")
        if window_ms and isinstance(limit, int) and limit > 0:
            choices.append((window_ms, limit, "exchange_info"))
    if choices:
        window_ms, limit, basis = sorted(choices)[0]
        if window_ms == 60_000:
            return limit, basis
    return int(host_state.get("fallback_soft_limit_per_minute") or 60), "local_conservative_fallback"


def _release(state: dict[str, Any], reservation_id: str | None) -> dict[str, Any] | None:
    if not reservation_id:
        return None
    reservation = state.setdefault("reservations", {}).pop(reservation_id, None)
    if not isinstance(reservation, dict):
        return None
    host_state = _host_state(state, str(reservation.get("host") or "unknown"))
    host_state["inflight"] = max(0, int(host_state.get("inflight") or 0) - 1)
    host_state["reserved_weight"] = max(
        0, int(host_state.get("reserved_weight") or 0) - int(
            reservation["weight"] if "weight" in reservation else 1
        )
    )
    return reservation


def reserve_request(
    url: str,
    *,
    producer: str,
    weight: int = 1,
    min_interval_seconds: int = 30,
    dedupe_key: str | None = None,
) -> dict[str, Any]:
    """Reserve one request or return a fail-closed defer decision."""
    now_ms = _now_ms()
    host = _host(url)
    route = _route_key(url)
    family = _endpoint_family(route)
    effective_weight = _request_weight(url, weight)
    dedupe_key = dedupe_key or _url_key(url)
    with _locked_state(now_ms) as state:
        host_state = _host_state(state, host)
        route_state = _route_state(host_state, route)
        circuit = _circuit_state(host_state)
        ban_until = int(circuit.get("ban_until_ms") or 0)
        if circuit.get("state") == "open" and ban_until > now_ms:
            reason = "HTTP_418_CIRCUIT_OPEN"
            _counter(host_state, reason)
            return {
                "allowed": False,
                "category": "RATE_LIMIT_418",
                "reason": reason,
                "status": None,
                "retry_at_ms": ban_until,
                "host": host,
                "route": route,
                "endpoint_family": family,
                "scope": "local_guard_host_circuit",
                "response_observed": False,
            }
        if circuit.get("state") == "open" and ban_until <= now_ms:
            circuit["state"] = "half_open"
            circuit["probe_in_flight"] = False
        if circuit.get("state") == "half_open" and not _safe_host_probe(route):
            return {
                "allowed": False,
                "category": "RATE_LIMIT_418",
                "reason": "HTTP_418_SAFE_PROBE_REQUIRED",
                "status": None,
                "retry_at_ms": now_ms + 5_000,
                "host": host,
                "route": route,
                "scope": "local_guard_host_circuit",
                "response_observed": False,
            }
        if circuit.get("state") == "half_open" and circuit.get("probe_in_flight"):
            return {
                "allowed": False,
                "category": "RATE_LIMIT_418",
                "reason": "HTTP_418_HALF_OPEN_PROBE_IN_FLIGHT",
                "status": None,
                "retry_at_ms": now_ms + 5_000,
                "host": host,
                "route": route,
                "scope": "local_guard_host_circuit",
                "response_observed": False,
            }
        route_grace_until = int(route_state.get("rate_limit_grace_until_ms") or 0)
        if route_grace_until > now_ms and not _safe_host_probe(route):
            return {
                "allowed": False,
                "category": "RATE_LIMIT_418",
                "reason": "HTTP_418_ROUTE_GRACE_ACTIVE",
                "status": None,
                "retry_at_ms": route_grace_until,
                "host": host,
                "route": route,
                "endpoint_family": family,
                "scope": "local_guard_route_circuit",
                "response_observed": False,
            }
        if int(host_state.get("inflight") or 0) >= MAX_INFLIGHT_PER_HOST:
            return {
                "allowed": False,
                "category": "RATE_LIMIT_NEAR_LIMIT",
                "reason": "HOST_CONCURRENCY_HEADROOM",
                "retry_at_ms": now_ms + 1_000,
                "host": host,
                "route": route,
                "max_inflight": MAX_INFLIGHT_PER_HOST,
                "scope": "local_guard_concurrency",
                "response_observed": False,
            }
        throttle_until = int(host_state.get("throttle_until_ms") or 0)
        if throttle_until > now_ms:
            return {
                "allowed": False,
                "category": "RATE_LIMIT_429",
                "reason": "HTTP_429_BACKOFF_ACTIVE",
                "status": None,
                "retry_at_ms": throttle_until,
                "host": host,
                "route": route,
                "scope": "local_guard_host_throttle",
                "response_observed": False,
            }
        transient_until = int(route_state.get("transient_until_ms") or 0)
        if transient_until > now_ms:
            return {
                "allowed": False,
                "category": str(route_state.get("last_category") or "HTTP_TRANSIENT_BACKOFF"),
                "reason": "ROUTE_TRANSIENT_BACKOFF_ACTIVE",
                "retry_at_ms": transient_until,
                "host": host,
                "route": route,
                "scope": "local_guard_route_backoff",
                "response_observed": False,
            }
        recent_at = int(state.setdefault("recent_requests", {}).get(dedupe_key) or 0)
        if recent_at and now_ms - recent_at < max(0, min_interval_seconds) * 1000:
            return {
                "allowed": False,
                "category": "DUPLICATE_REQUEST_SUPPRESSED",
                "reason": "EXACT_REQUEST_DEDUPLICATED",
                "retry_at_ms": recent_at + max(0, min_interval_seconds) * 1000,
                "host": host,
                "route": route,
                "scope": "local_guard_dedupe",
                "response_observed": False,
            }
        if any(str(value.get("dedupe_key")) == dedupe_key for value in state["reservations"].values()):
            return {
                "allowed": False,
                "category": "DUPLICATE_IN_FLIGHT",
                "reason": "EXACT_REQUEST_SINGLE_FLIGHT",
                "retry_at_ms": now_ms + 1_000,
                "host": host,
                "route": route,
                "scope": "local_guard_dedupe",
                "response_observed": False,
            }
        window_start = (now_ms // 60_000) * 60_000
        if int(host_state.get("current_window_start_ms") or 0) != window_start:
            host_state["current_window_start_ms"] = window_start
            host_state["reserved_weight"] = 0
            host_state["last_used_weight"] = {}
        limit, basis = _effective_limit(host_state)
        used = max(
            [int(value) for value in (host_state.get("last_used_weight") or {}).values() if isinstance(value, int)]
            or [0]
        )
        safe_limit = max(1, int(limit * (1.0 - HEADROOM_RATIO)))
        projected = used + int(host_state.get("reserved_weight") or 0) + effective_weight
        if projected > safe_limit:
            category = "RATE_LIMIT_NEAR_LIMIT"
            _counter(host_state, category)
            return {
                "allowed": False,
                "category": category,
                "reason": "REQUEST_WEIGHT_SAFETY_HEADROOM",
                "retry_at_ms": window_start + 60_000,
                "host": host,
                "route": route,
                "limit": limit,
                "limit_basis": basis,
                "used_weight": used,
                "safe_limit": safe_limit,
                "scope": "local_guard_request_weight",
                "response_observed": False,
            }
        quota = None
        if family:
            quota = _quota_bucket(host_state, family)
            usage = _quota_usage(quota, now_ms)
            family_limit = quota.get("limit")
            if isinstance(family_limit, int) and family_limit > 0:
                safe_family_limit = max(
                    1,
                    int(family_limit * (1.0 - float(quota.get("headroom_ratio") or HEADROOM_RATIO))),
                )
                if usage + 1 > safe_family_limit:
                    quota["last_rejection"] = {
                        "at": _iso(now_ms),
                        "reason": "ENDPOINT_FAMILY_SAFETY_HEADROOM",
                        "usage": usage,
                        "safe_limit": safe_family_limit,
                        "producer": producer,
                    }
                    _counter(host_state, "RATE_LIMIT_ENDPOINT_FAMILY_NEAR_LIMIT")
                    return {
                        "allowed": False,
                        "category": "RATE_LIMIT_ENDPOINT_FAMILY_NEAR_LIMIT",
                        "reason": "ENDPOINT_FAMILY_SAFETY_HEADROOM",
                        "retry_at_ms": now_ms + int(quota.get("window_ms") or QUOTA_REQUEST_RETENTION_MS),
                        "host": host,
                        "route": route,
                        "endpoint_family": family,
                        "family_usage": usage,
                        "family_limit": family_limit,
                        "family_safe_limit": safe_family_limit,
                        "scope": "local_guard_endpoint_family",
                        "response_observed": False,
                    }
        reservation_id = hashlib.sha256(
            f"{host}|{route}|{producer}|{dedupe_key}|{now_ms}|{os.getpid()}".encode()
        ).hexdigest()
        is_safe_probe = bool(
            circuit.get("state") == "half_open" and _safe_host_probe(route)
        )
        state["reservations"][reservation_id] = {
            "host": host,
            "route": route,
            "producer": producer,
            "weight": effective_weight,
            "endpoint_family": family,
            "dedupe_key": dedupe_key,
            "started_at_ms": now_ms,
            "safe_probe": is_safe_probe,
        }
        state.setdefault("recent_requests", {})[dedupe_key] = now_ms
        host_state["inflight"] = int(host_state.get("inflight") or 0) + 1
        host_state["reserved_weight"] = int(host_state.get("reserved_weight") or 0) + effective_weight
        if quota is not None:
            _record_quota_request(
                quota,
                now_ms=now_ms,
                producer=producer,
                route=route,
            )
        route_state["last_request_at_ms"] = now_ms
        if is_safe_probe:
            circuit["probe_in_flight"] = True
            circuit["last_safe_probe_at_ms"] = now_ms
            circuit["last_safe_probe_result"] = {
                "at": _iso(now_ms),
                "category": "SAFE_PROBE_IN_PROGRESS",
                "outcome": "IN_PROGRESS",
                "retry_at_ms": None,
            }
        return {
            "allowed": True,
            "reservation_id": reservation_id,
            "host": host,
            "route": route,
            "weight": effective_weight,
            "limit": limit,
            "limit_basis": basis,
            "safe_limit": safe_limit,
            "used_weight": used,
            "endpoint_family": family,
            "endpoint_family_limit": quota.get("limit") if quota else None,
            "endpoint_family_usage": _quota_usage(quota, now_ms) if quota else None,
            "scope": "hub_host_egress_shared",
            "response_observed": False,
        }


def observe_exchange_info(url: str, rate_limits: Any) -> dict[str, Any]:
    host = _host(url)
    normalized = []
    for row in rate_limits or []:
        if not isinstance(row, dict):
            continue
        window_ms = _interval_ms(row.get("intervalNum"), row.get("interval"))
        limit = row.get("limit")
        if window_ms and isinstance(limit, int) and limit > 0:
            normalized.append({
                "rateLimitType": str(row.get("rateLimitType") or ""),
                "intervalNum": row.get("intervalNum"),
                "interval": row.get("interval"),
                "limit": limit,
                "window_ms": window_ms,
            })
    with _locked_state() as state:
        host_state = _host_state(state, host)
        if normalized:
            host_state["dynamic_limits"] = normalized
            host_state["limit_basis"] = "exchange_info"
        return {
            "host": host,
            "dynamic_limits": normalized,
            "limit_basis": host_state.get("limit_basis"),
        }


def observe_response(
    url: str,
    *,
    producer: str,
    reservation_id: str | None,
    status: int,
    headers: Any = None,
    body: str = "",
) -> dict[str, Any]:
    now_ms = _now_ms()
    host = _host(url)
    route = _route_key(url)
    normalized = _headers(headers)
    selected = _selected_headers(normalized)
    used = _used_weights(normalized)
    category = "HTTP_OK" if 200 <= int(status) < 400 else f"HTTP_{int(status)}"
    retry_at_ms: int | None = None
    body_sha256 = hashlib.sha256((body or "").encode("utf-8")).hexdigest() if body else None
    with _locked_state(now_ms) as state:
        host_state = _host_state(state, host)
        route_state = _route_state(host_state, route)
        circuit = _circuit_state(host_state)
        was_half_open_safe_probe = bool(
            circuit.get("state") == "half_open" and _safe_host_probe(route)
        )
        reservation = _release(state, reservation_id)
        if used:
            host_state["last_used_weight"] = used
        host_state["last_response_headers"] = selected
        host_state["last_response_at"] = _iso(now_ms)
        if int(status) == 418:
            category = "RATE_LIMIT_418"
            circuit["state"] = "open"
            circuit["probe_in_flight"] = False
            streak = int(circuit.get("ban_streak") or 0) + 1
            circuit["ban_streak"] = streak
            fallback = min(3 * 86_400, 120 * (2 ** min(streak - 1, 11)))
            retry_at_ms = max(
                _retry_after_ms(normalized, now_ms, fallback),
                _banned_until_ms(body) or 0,
            )
            circuit["ban_until_ms"] = retry_at_ms
            circuit["next_safe_probe_at_ms"] = retry_at_ms
            rate_limit_streak = int(route_state.get("rate_limit_streak") or 0) + 1
            route_state["rate_limit_streak"] = rate_limit_streak
            route_state["rate_limit_until_ms"] = retry_at_ms
            grace_seconds = min(
                ROUTE_418_GRACE_MAX_SECONDS,
                ROUTE_418_GRACE_SECONDS * (2 ** min(rate_limit_streak - 1, 3)),
            )
            route_state["rate_limit_grace_until_ms"] = max(
                retry_at_ms,
                retry_at_ms + grace_seconds * 1000,
            )
            host_state["last_rate_limit_observation"] = {
                "observed_at": _iso(now_ms),
                "status": 418,
                "response_observed": True,
                "scope": "exchange_ip_ban",
                "host": host,
                "route": route,
                "endpoint_family": _endpoint_family(route),
                "producer": producer,
                "retry_at_ms": retry_at_ms,
                "ban_horizon_source": (
                    "response_body" if _banned_until_ms(body) is not None
                    else "retry_after" if normalized.get("retry-after")
                    else "fallback"
                ),
                "body_sha256": body_sha256,
                "response_headers": selected,
            }
        elif int(status) == 429:
            category = "RATE_LIMIT_429"
            streak = int(host_state.get("throttle_streak") or 0) + 1
            host_state["throttle_streak"] = streak
            fallback = min(15 * 60, 60 * (2 ** min(streak - 1, 5)))
            retry_at_ms = _retry_after_ms(normalized, now_ms, fallback)
            host_state["throttle_until_ms"] = retry_at_ms
            host_state["last_rate_limit_observation"] = {
                "observed_at": _iso(now_ms),
                "status": 429,
                "response_observed": True,
                "scope": "exchange_ip_throttle",
                "host": host,
                "route": route,
                "endpoint_family": _endpoint_family(route),
                "producer": producer,
                "retry_at_ms": retry_at_ms,
                "ban_horizon_source": "retry_after" if normalized.get("retry-after") else "fallback",
                "body_sha256": body_sha256,
                "response_headers": selected,
            }
        elif 500 <= int(status) < 600:
            category = "HTTP_5XX"
            streak = int(route_state.get("transient_streak") or 0) + 1
            route_state["transient_streak"] = streak
            fallback = min(5 * 60, 5 * (2 ** min(streak - 1, 5)))
            retry_at_ms = _retry_after_ms(normalized, now_ms, fallback)
            route_state["transient_until_ms"] = retry_at_ms
        elif 200 <= int(status) < 400:
            if circuit.get("state") == "half_open":
                circuit["state"] = "closed"
                circuit["ban_until_ms"] = 0
                circuit["ban_streak"] = 0
                circuit["probe_in_flight"] = False
            host_state["throttle_until_ms"] = 0
            host_state["throttle_streak"] = 0
            route_state["transient_until_ms"] = 0
            route_state["transient_streak"] = 0
            if int(route_state.get("rate_limit_grace_until_ms") or 0) <= now_ms:
                route_state["rate_limit_streak"] = 0
                route_state["rate_limit_until_ms"] = 0
                route_state["rate_limit_grace_until_ms"] = 0
            route_state["last_success_at_ms"] = now_ms
        safe_probe_result = None
        if was_half_open_safe_probe:
            if 200 <= int(status) < 400:
                safe_probe_result = _safe_probe_recovered(
                    circuit,
                    now_ms=now_ms,
                    status=int(status),
                )
            else:
                safe_probe_result = _safe_probe_failed(
                    circuit,
                    now_ms=now_ms,
                    category=category,
                    retry_at_ms=retry_at_ms,
                    detail="safe_probe_non_success_response",
                )
        route_state["last_category"] = category
        route_state.setdefault("counters", {})[category] = int(route_state.setdefault("counters", {}).get(category) or 0) + 1
        _counter(host_state, category)
        _event(state, {
            "at": _iso(now_ms),
            "host": host,
            "route": route,
            "producer": producer,
            "status": int(status),
            "category": category,
            "retry_at_ms": retry_at_ms,
            "headers": selected,
            "endpoint_family": _endpoint_family(route),
            "scope": (
                "exchange_ip_ban" if int(status) == 418
                else "exchange_ip_throttle" if int(status) == 429
                else "hub_host_egress_shared"
            ),
            "response_observed": True,
            "body_sha256": body_sha256,
            "reservation_released": bool(reservation),
            "safe_probe": was_half_open_safe_probe,
            "safe_probe_result": safe_probe_result,
        })
    return {
        "category": category,
        "status": int(status),
        "retry_at_ms": retry_at_ms,
        "headers": selected,
        "used_weight": used,
        "endpoint_family": _endpoint_family(route),
        "scope": (
            "exchange_ip_ban" if int(status) == 418
            else "exchange_ip_throttle" if int(status) == 429
            else "hub_host_egress_shared"
        ),
        "response_observed": True,
        "body_sha256": body_sha256,
    }


def classify_exception(exc: BaseException) -> str:
    if isinstance(exc, socket.gaierror):
        return "DNS"
    if isinstance(exc, ssl.SSLError):
        return "TLS"
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "HTTP_TIMEOUT"
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, socket.gaierror):
            return "DNS"
        if isinstance(reason, ssl.SSLError) or "ssl" in str(reason).lower():
            return "TLS"
        if "timed out" in str(reason).lower():
            return "HTTP_TIMEOUT"
        return "TCP"
    message = str(exc).lower()
    if "timed out" in message or "timeout" in message:
        return "HTTP_TIMEOUT"
    if "ssl" in message or "certificate" in message:
        return "TLS"
    return "TCP"


def observe_exception(
    url: str,
    *,
    producer: str,
    reservation_id: str | None,
    category: str,
    detail: str = "",
) -> dict[str, Any]:
    now_ms = _now_ms()
    host = _host(url)
    route = _route_key(url)
    family = _endpoint_family(route)
    with _locked_state(now_ms) as state:
        host_state = _host_state(state, host)
        route_state = _route_state(host_state, route)
        circuit = _circuit_state(host_state)
        was_half_open_safe_probe = bool(
            circuit.get("state") == "half_open" and _safe_host_probe(route)
        )
        reservation = _release(state, reservation_id)
        streak = int(route_state.get("transient_streak") or 0) + 1
        route_state["transient_streak"] = streak
        delay = min(5 * 60, 5 * (2 ** min(streak - 1, 5)))
        route_state["transient_until_ms"] = now_ms + delay * 1000
        route_state["last_category"] = category
        safe_probe_result = None
        if was_half_open_safe_probe:
            safe_probe_result = _safe_probe_failed(
                circuit,
                now_ms=now_ms,
                category=category,
                retry_at_ms=route_state["transient_until_ms"],
                detail=detail,
            )
        _counter(host_state, category)
        _event(state, {
            "at": _iso(now_ms),
            "host": host,
            "route": route,
            "endpoint_family": family,
            "producer": producer,
            "category": category,
            "scope": "hub_host_route_failure",
            "response_observed": False,
            "retry_at_ms": route_state["transient_until_ms"],
            "detail": detail[:240],
            "reservation_released": bool(reservation),
            "safe_probe": was_half_open_safe_probe,
            "safe_probe_result": safe_probe_result,
        })
        return {
            "category": category,
            "retry_at_ms": route_state["transient_until_ms"],
            "endpoint_family": family,
            "scope": "hub_host_route_failure",
            "response_observed": False,
        }


def fetch_bytes(
    url: str,
    *,
    producer: str,
    timeout: int = 20,
    user_agent: str = "quant-fabric-binance-rate-limit-guard/1",
    weight: int = 1,
    min_interval_seconds: int = 30,
) -> bytes:
    decision = reserve_request(
        url,
        producer=producer,
        weight=weight,
        min_interval_seconds=min_interval_seconds,
    )
    if not decision.get("allowed"):
        raise GuardedRequestError(
            str(decision.get("category") or "RATE_LIMIT_NEAR_LIMIT"),
            str(decision.get("reason") or "request_deferred"),
            status=decision.get("status"),
            retry_at_ms=decision.get("retry_at_ms"),
            response_observed=bool(decision.get("response_observed")),
            scope=decision.get("scope"),
            endpoint_family=decision.get("endpoint_family"),
        )
    reservation_id = str(decision["reservation_id"])
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read()
            status = int(getattr(response, "status", 200) or 200)
            observation = observe_response(
                url,
                producer=producer,
                reservation_id=reservation_id,
                status=status,
                headers=getattr(response, "headers", {}),
            )
            if status >= 400:
                raise GuardedRequestError(
                    observation["category"],
                    "http_error",
                    status=status,
                    headers=observation.get("headers"),
                    retry_at_ms=observation.get("retry_at_ms"),
                    response_observed=True,
                    scope=observation.get("scope"),
                    endpoint_family=observation.get("endpoint_family"),
                )
            return payload
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except OSError:
            body = ""
        observation = observe_response(
            url,
            producer=producer,
            reservation_id=reservation_id,
            status=int(exc.code),
            headers=exc.headers,
            body=body,
        )
        raise GuardedRequestError(
            observation["category"],
            str(exc.reason or "http_error"),
            status=int(exc.code),
            body=body,
            headers=observation.get("headers"),
            retry_at_ms=observation.get("retry_at_ms"),
            response_observed=True,
            scope=observation.get("scope"),
            endpoint_family=observation.get("endpoint_family"),
        ) from exc
    except Exception as exc:
        category = classify_exception(exc)
        observation = observe_exception(
            url,
            producer=producer,
            reservation_id=reservation_id,
            category=category,
            detail=str(exc),
        )
        raise GuardedRequestError(
            category,
            str(exc)[:500],
            retry_at_ms=observation.get("retry_at_ms"),
            response_observed=False,
            scope=observation.get("scope"),
            endpoint_family=observation.get("endpoint_family"),
        ) from exc


def fetch_json(
    url: str,
    *,
    producer: str,
    timeout: int = 12,
    user_agent: str = "quant-fabric-binance-rate-limit-guard/1",
    weight: int = 1,
    min_interval_seconds: int = 30,
) -> Any:
    payload = fetch_bytes(
        url,
        producer=producer,
        timeout=timeout,
        user_agent=user_agent,
        weight=weight,
        min_interval_seconds=min_interval_seconds,
    )
    value = json.loads(payload.decode("utf-8", errors="replace"))
    if _route_key(url).endswith("/exchangeInfo") and isinstance(value, dict):
        observe_exchange_info(url, value.get("rateLimits"))
    return value


def safe_probe_recovery_status(url: str = SAFE_PROBE_URL) -> dict[str, Any]:
    """Return the host-circuit recovery state without issuing a request.

    The state is intentionally derived from the locked local coordination
    record.  A caller must use ``run_safe_probe_recovery`` for the one allowed
    probe; ordinary producers continue to use ``fetch_json``/``fetch_bytes``.
    """
    now_ms = _now_ms()
    host = _host(url)
    with _locked_state(now_ms) as state:
        host_state = _host_state(state, host)
        circuit = _circuit_state(host_state)
        ban_until_ms = int(circuit.get("ban_until_ms") or 0)
        throttle_until_ms = int(host_state.get("throttle_until_ms") or 0)
        route_grace_until_ms = max(
            [int(row.get("rate_limit_grace_until_ms") or 0)
             for row in (host_state.get("routes") or {}).values()
             if isinstance(row, dict)]
            or [0]
        )
        result = {
            "host": host,
            "safe_probe_url": url,
            "checked_at": _iso(now_ms),
            "circuit_state": str(circuit.get("state") or "unknown"),
            "ban_until_ms": ban_until_ms,
            "throttle_until_ms": throttle_until_ms,
            "route_grace_until_ms": route_grace_until_ms,
            "probe_in_flight": bool(circuit.get("probe_in_flight")),
            "next_safe_probe_at_ms": int(circuit.get("next_safe_probe_at_ms") or 0),
            "last_safe_probe_result": circuit.get("last_safe_probe_result"),
            "response_observed": False,
        }
        if result["circuit_state"] == "closed" and route_grace_until_ms > now_ms:
            # A successful host-level probe proves only that the safe endpoint
            # recovered.  It must not erase an active route-specific grace
            # period established by a prior observed 418.
            result.update({
                "action": "NO_ACTION",
                "semantic_state": "GRACE",
                "retry_at_ms": route_grace_until_ms,
            })
        elif result["circuit_state"] == "closed":
            result.update({"action": "NO_ACTION", "semantic_state": "RECOVERED"})
        elif result["circuit_state"] == "open" and ban_until_ms > now_ms:
            result.update({
                "action": "NO_ACTION",
                "semantic_state": "REAL_EXCHANGE_418_ACTIVE",
                "retry_at_ms": ban_until_ms,
            })
        elif throttle_until_ms > now_ms:
            result.update({
                "action": "NO_ACTION",
                "semantic_state": "RATE_LIMIT_BACKOFF",
                "retry_at_ms": throttle_until_ms,
            })
        elif result["probe_in_flight"]:
            result.update({
                "action": "NO_ACTION",
                "semantic_state": "SAFE_PROBE_IN_PROGRESS",
                "retry_at_ms": now_ms + 5_000,
            })
        elif int(result["next_safe_probe_at_ms"] or 0) > now_ms:
            result.update({
                "action": "NO_ACTION",
                "semantic_state": "RATE_LIMIT_BACKOFF",
                "retry_at_ms": int(result["next_safe_probe_at_ms"]),
            })
        elif result["circuit_state"] in {"open", "half_open"}:
            result.update({
                "action": "SAFE_PROBE_ELIGIBLE",
                "semantic_state": "SAFE_PROBE_ELIGIBLE",
                "retry_at_ms": now_ms,
            })
        else:
            result.update({
                "action": "NO_ACTION",
                "semantic_state": "LOCAL_GUARD_DEFERRED",
                "retry_at_ms": now_ms + SAFE_PROBE_FAILURE_BACKOFF_BASE_SECONDS * 1000,
            })
        return result


def run_safe_probe_recovery(
    *,
    producer: str = SAFE_PROBE_PRODUCER,
    timeout: int = 8,
    url: str = SAFE_PROBE_URL,
) -> dict[str, Any]:
    """Perform one fail-closed recovery probe only when the circuit permits it."""
    before = safe_probe_recovery_status(url)
    if before.get("action") != "SAFE_PROBE_ELIGIBLE":
        return before
    try:
        payload = fetch_json(
            url,
            producer=producer,
            timeout=timeout,
            user_agent="quant-fabric-binance-safe-probe/1",
            weight=1,
            min_interval_seconds=60,
        )
    except GuardedRequestError as exc:
        after = safe_probe_recovery_status(url)
        return {
            **after,
            "action": "SAFE_PROBE_DEFERRED",
            "guard_category": exc.category,
            "guard_reason": exc.reason,
            "status": exc.status,
            "response_observed": exc.response_observed,
            "scope": exc.scope,
        }
    except (TypeError, ValueError) as exc:
        after = safe_probe_recovery_status(url)
        return {
            **after,
            "action": "SAFE_PROBE_RESPONSE_INVALID",
            "response_observed": True,
            "detail": str(exc)[:240],
        }
    after = safe_probe_recovery_status(url)
    return {
        **after,
        # The probe itself recovered the host circuit even when an observed
        # route-level 418 grace remains active.  Keep those facts separate:
        # action describes this completed probe, semantic_state describes the
        # request surface still available to ordinary producers.
        "action": "SAFE_PROBE_RECOVERED"
        if after.get("semantic_state") in {"RECOVERED", "GRACE"}
        else "SAFE_PROBE_COMPLETED",
        "host_probe_outcome": "RECOVERED",
        "response_observed": True,
        "server_time": payload.get("serverTime") if isinstance(payload, dict) else None,
    }


def state_snapshot() -> dict[str, Any]:
    with _locked_state() as state:
        return json.loads(json.dumps(state))
