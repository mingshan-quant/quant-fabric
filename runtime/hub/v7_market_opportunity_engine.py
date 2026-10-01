#!/usr/bin/env python3
"""V7 multi-asset identity, role lease, and bounded opportunity engine.

This organ is intentionally small.  It does not own tasks, results, execution
quality, or trading gates.  It turns official market identity plus bounded
canonical evidence into low-cost candidates consumed by the existing observer.
"""
# LEDGER_READER_MODE: bounded_tail

from __future__ import annotations

import argparse
import csv
import fcntl
import hashlib
import io
import json
import os
import re
import tempfile
import urllib.error
import urllib.request
import zipfile
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from jsonl_safe_reader import read_jsonl_tail
from binance_rate_limit_guard import (
    GuardedRequestError,
    fetch_bytes as guarded_fetch_bytes,
    fetch_json as guarded_fetch_json,
)
from worker_dispatch_gate import evaluate_worker_dispatch

ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
ROOT_POINTER = ROOT / "00_root_seed" / "current_root_package.json"
STATE_PATH = LEDGERS / "multi_asset_factory_state_v7.json"
ROLE_PATH = LEDGERS / "asset_role_lease_v7.json"
MARKET_PATH = REPORTS / "binance_usdm_market_capability_v7.json"
MICROSTRUCTURE_LEDGER_PATH = LEDGERS / "usdm_microstructure_1h.jsonl"
MICROSTRUCTURE_STATE_PATH = LEDGERS / "usdm_microstructure_1h_state.json"
MICROSTRUCTURE_LOCK_PATH = LEDGERS / ".usdm_microstructure_1h.lock"
V81_INFORMATION_GAIN_LATEST = REPORTS / "v81_information_gain_latest.json"
FRONTEND_STATE_PATH = LEDGERS / "strategy_research_frontend_state.json"
CANDIDATE_STATE_PATH = LEDGERS / "strategy_family_candidate_state.json"
TRIAL_STATE_PATH = LEDGERS / "research_trial_ledger_state.json"
SUPPLY_STATE_PATH = LEDGERS / "strategy_hypothesis_supply_state.json"
EVIDENCE_INDEX_PATH = LEDGERS / "evidence_index.jsonl"
EVIDENCE_INBOX = ROOT / "03_evidence" / "inbox"

SOURCE = "v7_market_opportunity_engine_v3"
EXCHANGE_INFO_URL = "https://fapi.binance.com/fapi/v1/exchangeInfo"
PREMIUM_INDEX_URL = "https://fapi.binance.com/fapi/v1/premiumIndex"
TICKER_24H_URL = "https://fapi.binance.com/fapi/v1/ticker/24hr"
OPEN_INTEREST_URL = "https://fapi.binance.com/fapi/v1/openInterest"
OPEN_INTEREST_HISTORY_URL = "https://fapi.binance.com/futures/data/openInterestHist"
TAKER_BUY_SELL_URL = "https://fapi.binance.com/futures/data/takerlongshortRatio"
BASIS_HISTORY_URL = "https://fapi.binance.com/futures/data/basis"
BINANCE_PUBLIC_DATA_BASE = "https://data.binance.vision/data/futures/um/daily"
MICROSTRUCTURE_PERIOD = "1h"
MICROSTRUCTURE_RETENTION_DAYS = 30
MICROSTRUCTURE_QUERY_LOOKBACK_DAYS = 29
MICROSTRUCTURE_MIN_RESEARCH_DAYS = 28
MICROSTRUCTURE_MIN_COVERAGE_RATIO = 0.95
MICROSTRUCTURE_MAX_LAST_AGE_HOURS = 3.0
MICROSTRUCTURE_REFRESH_SECONDS = 3600
MICROSTRUCTURE_PAGE_LIMIT = 500
MICROSTRUCTURE_PAGE_HOURS = 7 * 24
MICROSTRUCTURE_MAX_PAGES = 8
MICROSTRUCTURE_ARCHIVE_REPAIR_DAYS = 7
MICROSTRUCTURE_ARCHIVE_PUBLICATION_HOUR_UTC = 10
RATE_LIMIT_DEFAULT_429_SECONDS = 120
RATE_LIMIT_DEFAULT_418_SECONDS = 6 * 3600
PASSIVE_COVERAGE_REFRESH_HOURS = 7 * 24
UNIVERSE = {
    "BNB/USDT:USDT": "BNBUSDT",
    "BTC/USDT:USDT": "BTCUSDT",
    "ETH/USDT:USDT": "ETHUSDT",
}
TERMINAL_TASK_STATES = {"success", "completed", "partial", "failed", "cancelled", "archived"}
ACTIVE_TASK_STATES = {"pending", "claimed", "running"}
DISPATCH_HEARTBEAT_TTL_SECONDS = 180


class HttpFetchError(RuntimeError):
    """Bounded public-data HTTP failure with rate-limit evidence attached."""

    def __init__(
        self,
        status: int | None,
        body: str,
        reason: str,
        headers: dict[str, str] | None = None,
        retry_at_ms: int | None = None,
        category: str | None = None,
        response_observed: bool = False,
        scope: str | None = None,
        endpoint_family: str | None = None,
    ) -> None:
        self.status = int(status) if status is not None else None
        self.body = body[:1000]
        self.reason = reason
        self.headers = headers or {}
        self.retry_at_ms = retry_at_ms
        self.category = category
        self.response_observed = bool(response_observed)
        self.scope = scope
        self.endpoint_family = endpoint_family
        label = f"http_{self.status}" if self.status is not None else "local_defer"
        super().__init__(f"{label}:{self.body[:300] or self.reason}")

    def blocked_until_ms(self, now: datetime) -> int | None:
        if not self.response_observed or self.status not in {418, 429}:
            return None
        if self.retry_at_ms is not None:
            return int(self.retry_at_ms)
        retry_after = str(self.headers.get("retry-after") or "").strip()
        if retry_after:
            try:
                return int((now.timestamp() + max(0.0, float(retry_after))) * 1000)
            except ValueError:
                try:
                    parsed = parsedate_to_datetime(retry_after)
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=timezone.utc)
                    return int(parsed.timestamp() * 1000)
                except (TypeError, ValueError, OverflowError):
                    pass
        match = re.search(r"banned until\s+(\d{10,16})", self.body, re.IGNORECASE)
        if match:
            value = int(match.group(1))
            return value * 1000 if value < 10_000_000_000 else value
        fallback = (
            RATE_LIMIT_DEFAULT_418_SECONDS
            if self.status == 418
            else RATE_LIMIT_DEFAULT_429_SECONDS
        )
        return int((now.timestamp() + fallback) * 1000)

    def defer_until_ms(self) -> int | None:
        """Return a local policy retry time without calling it an HTTP response."""
        return int(self.retry_at_ms) if self.status is None and self.retry_at_ms else None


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


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_ts(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def tail_jsonl(path: Path, max_bytes: int = 4_000_000) -> list[dict[str, Any]]:
    """Use the factory's bounded, quarantine-aware reader for every hot ledger."""
    result = read_jsonl_tail(
        path,
        limit=20_000,
        max_bytes=max_bytes,
        include_recovered=True,
    )
    return result.get("records") or []


def append_jsonl_locked(path: Path, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for row in rows:
        line = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        json.loads(line)
        lines.append(line)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write("\n".join(lines) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return len(lines)


def fetch_json(url: str, timeout: int = 12) -> Any:
    try:
        return guarded_fetch_json(
            url,
            producer=SOURCE,
            timeout=timeout,
            user_agent="quant-fabric-v7-market-memory/3",
            min_interval_seconds=30,
        )
    except GuardedRequestError as exc:
        raise HttpFetchError(
            exc.status,
            exc.body,
            str(exc.reason),
            exc.headers,
            retry_at_ms=exc.retry_at_ms,
            category=exc.category,
            response_observed=exc.response_observed,
            scope=exc.scope,
            endpoint_family=exc.endpoint_family,
        ) from exc


def fetch_bytes(url: str, timeout: int = 20) -> bytes:
    try:
        return guarded_fetch_bytes(
            url,
            producer=SOURCE,
            timeout=timeout,
            user_agent="quant-fabric-v9-public-archive/1",
            min_interval_seconds=30,
        )
    except GuardedRequestError as exc:
        raise HttpFetchError(
            exc.status,
            exc.body,
            str(exc.reason),
            exc.headers,
            retry_at_ms=exc.retry_at_ms,
            category=exc.category,
            response_observed=exc.response_observed,
            scope=exc.scope,
            endpoint_family=exc.endpoint_family,
        ) from exc


def current_root_version() -> str:
    pointer = read_json(ROOT_POINTER, {})
    return str(pointer.get("current_root_package_version") or pointer.get("version") or "UNKNOWN")


def current_root_identity() -> dict[str, str]:
    pointer = read_json(ROOT_POINTER, {})
    return {
        "version": str(
            pointer.get("current_root_package_version")
            or pointer.get("version")
            or "UNKNOWN"
        ),
        "revision": str(
            pointer.get("revision")
            or pointer.get("review_revision")
            or "UNKNOWN"
        ),
        "sha256": str(pointer.get("sha256") or ""),
    }


def is_supported_root_active() -> bool:
    return current_root_version().upper().startswith(("V7", "V8", "V9"))


def orthogonal_sample_wait_active() -> bool:
    report = read_json(V81_INFORMATION_GAIN_LATEST, {}) or {}
    return str(report.get("status") or "") == "ORTHOGONAL_SAMPLE_WAIT"


def microstructure_stream_key(pair: str, metric: str) -> str:
    return f"{pair}|{metric}|{MICROSTRUCTURE_PERIOD}"


def existing_microstructure_rows() -> list[dict[str, Any]]:
    result = read_jsonl_tail(
        MICROSTRUCTURE_LEDGER_PATH,
        limit=50_000,
        max_bytes=32 * 1024 * 1024,
        include_recovered=True,
    )
    return [
        row for row in (result.get("records") or [])
        if row.get("event") in {
            "usdm_microstructure_observation_v1",
            "usdm_microstructure_correction_v1",
        }
    ]


def microstructure_streams(
    rows: list[dict[str, Any]],
    now: datetime | None = None,
) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[int]] = {}
    invalid_counts: dict[str, int] = {}
    now_ms = int((now or now_utc()).timestamp() * 1000)
    step_ms = 3_600_000
    for row in rows:
        pair = str(row.get("pair") or "")
        metric = str(row.get("metric") or "")
        timestamp_ms = row.get("timestamp_ms")
        if pair not in UNIVERSE or metric not in {
            "open_interest", "taker_buy_sell", "basis"
        }:
            continue
        key = microstructure_stream_key(pair, metric)
        if (isinstance(timestamp_ms, bool) or not isinstance(timestamp_ms, int)
                or timestamp_ms <= 0 or timestamp_ms % step_ms or timestamp_ms > now_ms):
            invalid_counts[key] = invalid_counts.get(key, 0) + 1
            continue
        grouped.setdefault(key, []).append(timestamp_ms)
    streams: dict[str, dict[str, Any]] = {}
    expected_start_ms = now_ms - MICROSTRUCTURE_RETENTION_DAYS * 86_400_000
    closed_end_ms = now_ms // step_ms * step_ms - step_ms
    for pair in UNIVERSE:
        for metric in ("open_interest", "taker_buy_sell", "basis"):
            key = microstructure_stream_key(pair, metric)
            timestamps = sorted(set(grouped.get(key) or []))
            if timestamps:
                first_ms = timestamps[0]
                last_ms = timestamps[-1]
                closed_start_ms = ((max(first_ms, expected_start_ms) + step_ms - 1)
                                   // step_ms * step_ms)
                expected = max(0, (closed_end_ms - closed_start_ms) // step_ms + 1)
                observed = sum(closed_start_ms <= ts <= closed_end_ms for ts in timestamps)
                coverage_ratio = observed / expected if expected else 0.0
                span_days = max(0.0, (last_ms - first_ms) / 86_400_000)
                last_age_hours = max(0.0, (now_ms - last_ms) / 3_600_000)
            else:
                first_ms = None
                last_ms = None
                coverage_ratio = 0.0
                expected = 0
                observed = 0
                closed_start_ms = None
                span_days = 0.0
                last_age_hours = None
            streams[key] = {
                "pair": pair,
                "metric": metric,
                "period": MICROSTRUCTURE_PERIOD,
                "row_count": len(timestamps),
                "first_timestamp_ms": first_ms,
                "last_timestamp_ms": last_ms,
                "span_days": round(span_days, 3),
                "coverage_ratio": round(coverage_ratio, 6),
                "coverage_basis": "recent_closed_utc_slots_v1",
                "coverage_start_ms": closed_start_ms,
                "coverage_end_ms": closed_end_ms,
                "expected_closed_rows": expected,
                "observed_closed_rows": observed,
                "missing_closed_rows": expected - observed,
                "invalid_timestamp_rows": invalid_counts.get(key, 0),
                "last_age_hours": (
                    round(last_age_hours, 3)
                    if last_age_hours is not None
                    else None
                ),
                "research_input_ready": bool(
                    span_days >= MICROSTRUCTURE_MIN_RESEARCH_DAYS
                    and coverage_ratio >= MICROSTRUCTURE_MIN_COVERAGE_RATIO
                    and last_age_hours is not None
                    and last_age_hours <= MICROSTRUCTURE_MAX_LAST_AGE_HOURS
                    and not invalid_counts.get(key, 0)
                ),
            }
    return streams


def microstructure_fetch_start(
    rows: list[dict[str, Any]], pair: str, metric: str,
    retention_start_ms: int, end_ms: int,
) -> int:
    """Advance acquisition independently of readiness; never fill a historical gap."""
    timestamps = [row.get("timestamp_ms") for row in rows
                  if row.get("pair") == pair and row.get("metric") == metric]
    valid = [ts for ts in timestamps if isinstance(ts, int) and not isinstance(ts, bool)
             and ts > 0 and ts % 3_600_000 == 0 and ts <= end_ms]
    return max(retention_start_ms, max(valid) + 1) if valid else retention_start_ms


def metric_endpoint(metric: str, symbol: str) -> tuple[str, dict[str, Any]]:
    if metric == "open_interest":
        return OPEN_INTEREST_HISTORY_URL, {
            "symbol": symbol,
            "period": MICROSTRUCTURE_PERIOD,
        }
    if metric == "taker_buy_sell":
        return TAKER_BUY_SELL_URL, {
            "symbol": symbol,
            "period": MICROSTRUCTURE_PERIOD,
        }
    if metric == "basis":
        return BASIS_HISTORY_URL, {
            "pair": symbol,
            "contractType": "PERPETUAL",
            "period": MICROSTRUCTURE_PERIOD,
        }
    raise ValueError(f"unsupported_microstructure_metric:{metric}")


def normalize_microstructure_row(
    pair: str,
    symbol: str,
    metric: str,
    payload: dict[str, Any],
    fetched_at: str,
    endpoint: str,
) -> dict[str, Any] | None:
    try:
        timestamp_ms = int(payload["timestamp"])
    except (KeyError, TypeError, ValueError):
        return None
    fields = {
        "open_interest": (
            "sumOpenInterest",
            "sumOpenInterestValue",
            "CMCCirculatingSupply",
        ),
        "taker_buy_sell": ("buySellRatio", "buyVol", "sellVol"),
        "basis": (
            "indexPrice",
            "futuresPrice",
            "basis",
            "basisRate",
            "annualizedBasisRate",
            "contractType",
        ),
    }[metric]
    values = {key: payload.get(key) for key in fields}
    payload_sha256 = hashlib.sha256(
        json.dumps(values, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    observation_id = hashlib.sha256(
        f"{pair}|{metric}|{MICROSTRUCTURE_PERIOD}|{timestamp_ms}".encode()
    ).hexdigest()
    return {
        "event": "usdm_microstructure_observation_v1",
        "schema_version": "usdm_microstructure_observation_v1",
        "source": SOURCE,
        "observation_id": observation_id,
        "pair": pair,
        "symbol": symbol,
        "market_type": "Binance USDT-M Futures perpetual",
        "metric": metric,
        "period": MICROSTRUCTURE_PERIOD,
        "timestamp_ms": timestamp_ms,
        "values": values,
        "payload_sha256": payload_sha256,
        "fetched_at": fetched_at,
        "retrieved_at": fetched_at,
        "official_endpoint": endpoint,
        "source_endpoint": endpoint,
        "official_retention_limit_days": MICROSTRUCTURE_RETENTION_DAYS,
        "source_retention_days": MICROSTRUCTURE_RETENTION_DAYS,
        "research_semantics": "historical_input_not_trading_evidence",
        "live_forbidden": True,
    }


def normalize_archive_timestamp_ms(value: Any) -> int:
    timestamp = int(str(value))
    while timestamp > 100_000_000_000_000:
        timestamp //= 1000
    return timestamp


def archive_object_url(category: str, symbol: str, day: datetime) -> str:
    date_text = day.strftime("%Y-%m-%d")
    filename = f"{symbol}-1h-{date_text}.zip"
    return f"{BINANCE_PUBLIC_DATA_BASE}/{category}/{symbol}/1h/{filename}"


def archive_checksum(checksum_bytes: bytes) -> str:
    text = checksum_bytes.decode("utf-8", errors="strict").strip()
    checksum = text.split()[0].lower() if text else ""
    if not re.fullmatch(r"[0-9a-f]{64}", checksum):
        raise ValueError("invalid_archive_checksum")
    return checksum


def archive_open_prices(zip_bytes: bytes) -> dict[int, str]:
    prices: dict[int, str] = {}
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        members = [name for name in archive.namelist() if not name.endswith("/")]
        if len(members) != 1:
            raise ValueError(f"unexpected_archive_members:{len(members)}")
        with archive.open(members[0]) as raw:
            reader = csv.reader(io.TextIOWrapper(raw, encoding="utf-8", newline=""))
            for columns in reader:
                if len(columns) < 2 or str(columns[0]).strip().lower() == "open_time":
                    continue
                timestamp_ms = normalize_archive_timestamp_ms(columns[0])
                open_price = str(columns[1]).strip()
                Decimal(open_price)
                prior = prices.get(timestamp_ms)
                if prior is not None and prior != open_price:
                    raise ValueError(f"conflicting_archive_bucket:{timestamp_ms}")
                prices[timestamp_ms] = open_price
    if not prices:
        raise ValueError("empty_archive")
    return prices


def fetch_archive_open_prices(
    category: str,
    symbol: str,
    day: datetime,
) -> tuple[dict[int, str], dict[str, Any]]:
    url = archive_object_url(category, symbol, day)
    checksum_url = url + ".CHECKSUM"
    checksum = archive_checksum(fetch_bytes(checksum_url))
    content = fetch_bytes(url)
    actual = hashlib.sha256(content).hexdigest()
    if actual != checksum:
        raise ValueError(
            f"archive_checksum_mismatch:{category}:{symbol}:{day:%Y-%m-%d}"
        )
    prices = archive_open_prices(content)
    return prices, {
        "category": category,
        "url": url,
        "checksum_url": checksum_url,
        "sha256": actual,
        "row_count": len(prices),
    }


def archive_basis_rows(
    pair: str,
    symbol: str,
    day: datetime,
    fetched_at: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    futures, futures_lineage = fetch_archive_open_prices(
        "klines", symbol, day
    )
    index, index_lineage = fetch_archive_open_prices(
        "indexPriceKlines", symbol, day
    )
    day_start_ms = int(day.replace(tzinfo=timezone.utc).timestamp() * 1000)
    day_end_ms = day_start_ms + 86_400_000
    rows: list[dict[str, Any]] = []
    for timestamp_ms in sorted(set(futures) & set(index)):
        if not day_start_ms <= timestamp_ms < day_end_ms:
            continue
        try:
            futures_price = Decimal(futures[timestamp_ms])
            index_price = Decimal(index[timestamp_ms])
            if index_price == 0:
                raise InvalidOperation("zero_index_price")
            basis = futures_price - index_price
            basis_rate = (basis / index_price).quantize(Decimal("0.0001"))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"invalid_archive_basis:{timestamp_ms}") from exc
        if basis_rate == 0:
            basis_rate = abs(basis_rate)
        values = {
            "indexPrice": format(index_price, "f"),
            "futuresPrice": format(futures_price, "f"),
            "basis": format(basis, "f"),
            "basisRate": format(basis_rate, ".4f"),
            "annualizedBasisRate": "",
            "contractType": "PERPETUAL",
        }
        payload_sha256 = hashlib.sha256(
            json.dumps(values, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        observation_id = hashlib.sha256(
            f"{pair}|basis|{MICROSTRUCTURE_PERIOD}|{timestamp_ms}".encode()
        ).hexdigest()
        rows.append({
            "event": "usdm_microstructure_observation_v1",
            "schema_version": "usdm_microstructure_observation_v1",
            "source": SOURCE,
            "observation_id": observation_id,
            "pair": pair,
            "symbol": symbol,
            "market_type": "Binance USDT-M Futures perpetual",
            "metric": "basis",
            "period": MICROSTRUCTURE_PERIOD,
            "timestamp_ms": timestamp_ms,
            "values": values,
            "payload_sha256": payload_sha256,
            "fetched_at": fetched_at,
            "retrieved_at": fetched_at,
            "official_endpoint": "https://data.binance.vision",
            "source_endpoint": futures_lineage["url"],
            "source_endpoints": [
                futures_lineage["url"],
                index_lineage["url"],
            ],
            "source_archive_lineage": {
                "futures_kline": futures_lineage,
                "index_price_kline": index_lineage,
            },
            "archive_equivalence_contract": (
                "basis=futures_open-index_open;"
                "basisRate=round_4dp(basis/index_open)"
            ),
            "research_semantics": "historical_input_not_trading_evidence",
            "live_forbidden": True,
        })
    if len(rows) != 24:
        raise ValueError(
            f"incomplete_archive_day:{pair}:{day:%Y-%m-%d}:{len(rows)}"
        )
    return rows, {
        "pair": pair,
        "symbol": symbol,
        "date": day.strftime("%Y-%m-%d"),
        "derived_rows": len(rows),
        "futures_kline": futures_lineage,
        "index_price_kline": index_lineage,
    }


def archive_repair_dates(now: datetime) -> list[datetime]:
    latest_date = now.date() - timedelta(days=1)
    if now.hour < MICROSTRUCTURE_ARCHIVE_PUBLICATION_HOUR_UTC:
        latest_date -= timedelta(days=1)
    return [
        datetime.combine(
            latest_date - timedelta(days=offset),
            datetime.min.time(),
            tzinfo=timezone.utc,
        )
        for offset in reversed(range(MICROSTRUCTURE_ARCHIVE_REPAIR_DAYS))
    ]


def persisted_rate_limit_cooldowns(
    cached: dict[str, Any],
    now: datetime,
) -> dict[str, dict[str, Any]]:
    now_ms = int(now.timestamp() * 1000)
    cooldowns: dict[str, dict[str, Any]] = {}
    for metric, value in (cached.get("rate_limit_cooldowns") or {}).items():
        if not isinstance(value, dict):
            continue
        # A persisted cooldown is allowed to block fresh work only when the
        # receiving side retained evidence that an exchange response existed.
        # Older V7 snapshots used an empty body/hash and no headers for local
        # circuit denials; those remain historical data, not an active ban.
        body_sha256 = str(value.get("body_sha256") or "")
        response_headers = value.get("response_headers")
        observed = bool(value.get("response_observed")) or bool(response_headers)
        if body_sha256 == hashlib.sha256(b"").hexdigest():
            body_sha256 = ""
        if not observed and not body_sha256:
            continue
        blocked_until_ms = value.get("blocked_until_ms")
        if isinstance(blocked_until_ms, int) and blocked_until_ms > now_ms:
            cooldowns[str(metric)] = dict(value)
    # fetch_errors are retained as visible error history.  They are not an
    # authority for a live exchange ban because a local guard denial has no
    # HTTP status and older V7 encoded it as synthetic 418/429 text.
    return cooldowns


def queue_microstructure_row(
    row: dict[str, Any],
    existing_by_id: dict[str, dict[str, Any]],
    appended: list[dict[str, Any]],
) -> None:
    observation_id = str(row["observation_id"])
    prior = existing_by_id.get(observation_id)
    if prior:
        prior_sha = str(prior.get("payload_sha256") or "")
        if not prior_sha:
            prior_sha = hashlib.sha256(
                json.dumps(
                    prior.get("values") or {},
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode()
            ).hexdigest()
        if prior_sha == row["payload_sha256"]:
            return
        row["event"] = "usdm_microstructure_correction_v1"
        row["schema_version"] = "usdm_microstructure_correction_v1"
        row["supersedes_sha256"] = prior_sha
        row["correction_reason"] = "official_payload_changed_for_same_bucket"
    existing_by_id[observation_id] = row
    appended.append(row)


def fetch_microstructure_stream(
    pair: str,
    symbol: str,
    metric: str,
    start_ms: int,
    end_ms: int,
    fetched_at: str,
) -> tuple[list[dict[str, Any]], list[str], dict[str, Any] | None]:
    endpoint, base_params = metric_endpoint(metric, symbol)
    cursor = start_ms
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    rate_limit_signal: dict[str, Any] | None = None
    for _ in range(MICROSTRUCTURE_MAX_PAGES):
        page_end_ms = min(
            end_ms,
            cursor + MICROSTRUCTURE_PAGE_HOURS * 3_600_000 - 1,
        )
        params = {
            **base_params,
            "startTime": cursor,
            "endTime": page_end_ms,
            "limit": MICROSTRUCTURE_PAGE_LIMIT,
        }
        url = endpoint + "?" + urlencode(params)
        try:
            payload = fetch_json(url)
        except HttpFetchError as exc:
            blocked_until_ms = exc.blocked_until_ms(now_utc())
            if (
                exc.response_observed
                and exc.status in {418, 429}
                and blocked_until_ms is not None
            ):
                rate_limit_signal = {
                    "metric": metric,
                    "status": exc.status,
                    "blocked_until_ms": blocked_until_ms,
                    "detected_at": fetched_at,
                    "source": "official_rest_response",
                    "body_sha256": hashlib.sha256(exc.body.encode()).hexdigest(),
                    "response_observed": True,
                    "scope": exc.scope or "exchange_rate_limit",
                    "endpoint_family": exc.endpoint_family,
                    "producer": SOURCE,
                    "endpoint": endpoint,
                    "response_headers": {
                        key: value
                        for key, value in exc.headers.items()
                        if key == "retry-after"
                        or key == "server"
                        or key == "via"
                        or key.startswith("x-mbx-used-weight")
                    },
                }
                errors.append(
                    f"{metric}:rate_limited:http_{exc.status}:"
                    f"until_{blocked_until_ms}"
                )
            elif exc.status is None:
                defer_until_ms = exc.defer_until_ms()
                suffix = f":until_{defer_until_ms}" if defer_until_ms else ""
                errors.append(
                    f"{pair}:{metric}:local_guard_deferred:"
                    f"{exc.category or 'POLICY'}{suffix}"[:500]
                )
            else:
                errors.append(
                    f"{pair}:{metric}:HttpFetchError:{exc}"[:500]
                )
            break
        except Exception as exc:
            errors.append(
                f"{pair}:{metric}:{type(exc).__name__}:{exc}"[:500]
            )
            break
        if not isinstance(payload, list):
            errors.append(f"{pair}:{metric}:unexpected_payload")
            break
        page = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            normalized = normalize_microstructure_row(
                pair, symbol, metric, item, fetched_at, endpoint
            )
            if normalized and cursor <= normalized["timestamp_ms"] <= page_end_ms:
                page.append(normalized)
        page.sort(key=lambda item: int(item["timestamp_ms"]))
        rows.extend(page)
        cursor = page_end_ms + 1
        if cursor > end_ms:
            break
    return rows, errors, rate_limit_signal


def refresh_microstructure_history(
    now: datetime,
    *,
    write: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    cached = read_json(MICROSTRUCTURE_STATE_PATH, {})
    cached_at = parse_ts(cached.get("fetched_at")) if isinstance(cached, dict) else None
    age_seconds = (
        (now - cached_at).total_seconds() if cached_at else None
    )
    if (
        not force
        and age_seconds is not None
        and 0 <= age_seconds < MICROSTRUCTURE_REFRESH_SECONDS
    ):
        cached = dict(cached)
        cached["age_seconds"] = round(age_seconds, 3)
        cached["append_count"] = 0
        cached["refresh_mode"] = "cached_no_network"
        return cached
    if not write:
        cached = dict(cached) if isinstance(cached, dict) else {}
        cached["write_suppressed"] = True
        cached["age_seconds"] = round(age_seconds, 3) if age_seconds is not None else None
        cached["append_count"] = 0
        cached["refresh_mode"] = "read_only_no_write"
        return cached

    MICROSTRUCTURE_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with MICROSTRUCTURE_LOCK_PATH.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        existing = existing_microstructure_rows()
        existing_by_id = {
            str(row.get("observation_id") or ""): row
            for row in existing
            if row.get("observation_id")
        }
        fetched_at = now.isoformat()
        end_ms = int(now.timestamp() * 1000)
        # Binance rejects a startTime exactly on its rolling 30-day boundary
        # because server/client clocks differ. Keep the official 30-day
        # retention semantics, but query 29 days so the request is deterministic.
        retention_start_ms = (
            end_ms - MICROSTRUCTURE_QUERY_LOOKBACK_DAYS * 86_400_000
        )
        appended: list[dict[str, Any]] = []
        archive_provenance: list[dict[str, Any]] = []
        archive_errors: list[str] = []
        for pair, symbol in UNIVERSE.items():
            for day in archive_repair_dates(now):
                day_start_ms = int(day.timestamp() * 1000)
                expected_ids = {
                    hashlib.sha256(
                        f"{pair}|basis|{MICROSTRUCTURE_PERIOD}|"
                        f"{day_start_ms + hour * 3_600_000}".encode()
                    ).hexdigest()
                    for hour in range(24)
                }
                if expected_ids.issubset(existing_by_id):
                    continue
                try:
                    archive_rows, provenance = archive_basis_rows(
                        pair, symbol, day, fetched_at
                    )
                except Exception as exc:
                    archive_errors.append(
                        f"{pair}:{day:%Y-%m-%d}:{type(exc).__name__}:{exc}"[:500]
                    )
                    continue
                before_count = len(appended)
                for row in archive_rows:
                    queue_microstructure_row(row, existing_by_id, appended)
                provenance["append_or_correction_count"] = len(appended) - before_count
                archive_provenance.append(provenance)

        resume_rows = [*existing, *appended]
        cooldowns = persisted_rate_limit_cooldowns(cached, now)
        now_ms = int(now.timestamp() * 1000)
        network_deferred: list[dict[str, Any]] = []
        errors: list[str] = []
        for metric, cooldown in sorted(cooldowns.items()):
            errors.append(
                f"{metric}:rate_limited:http_{cooldown.get('status')}:"
                f"until_{cooldown.get('blocked_until_ms')}"
            )
        for pair, symbol in UNIVERSE.items():
            for metric in ("open_interest", "taker_buy_sell", "basis"):
                cooldown = cooldowns.get(metric) or {}
                blocked_until_ms = cooldown.get("blocked_until_ms")
                if (
                    isinstance(blocked_until_ms, int)
                    and blocked_until_ms > now_ms
                ):
                    network_deferred.append({
                        "pair": pair,
                        "metric": metric,
                        "reason": "persisted_rate_limit_circuit_open",
                        "status": cooldown.get("status"),
                        "blocked_until_ms": blocked_until_ms,
                    })
                    continue
                start_ms = microstructure_fetch_start(
                    resume_rows, pair, metric, retention_start_ms, end_ms
                )
                if start_ms > end_ms:
                    continue
                fetched, stream_errors, rate_limit_signal = fetch_microstructure_stream(
                    pair, symbol, metric, start_ms, end_ms, fetched_at
                )
                errors.extend(stream_errors)
                if rate_limit_signal is not None:
                    cooldowns[metric] = rate_limit_signal
                else:
                    cooldowns.pop(metric, None)
                for row in fetched:
                    queue_microstructure_row(row, existing_by_id, appended)
        appended.sort(
            key=lambda row: (
                int(row["timestamp_ms"]),
                str(row["pair"]),
                str(row["metric"]),
            )
        )
        append_count = append_jsonl_locked(MICROSTRUCTURE_LEDGER_PATH, appended)
        previous_errors = sorted(
            str(value) for value in (cached.get("fetch_errors") or [])
        )
        current_errors = sorted(set(str(value) for value in errors))
        if previous_errors != current_errors:
            if previous_errors and not current_errors:
                transition = "ERROR_RECOVERED"
            elif not previous_errors and current_errors:
                transition = "ERROR_STARTED"
            else:
                transition = "ERROR_CHANGED"
            transition_payload = {
                "event": "usdm_microstructure_refresh_transition_v1",
                "schema_version": "usdm_microstructure_refresh_transition_v1",
                "timestamp": fetched_at,
                "source": SOURCE,
                "transition": transition,
                "previous_fetched_at": cached.get("fetched_at"),
                "previous_errors": previous_errors,
                "current_errors": current_errors,
                "research_semantics": "input_health_not_trading_evidence",
                "live_forbidden": True,
            }
            transition_payload["transition_id"] = hashlib.sha256(
                json.dumps(
                    transition_payload,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode()
            ).hexdigest()
            append_jsonl_locked(
                MICROSTRUCTURE_LEDGER_PATH, [transition_payload]
            )
        all_rows = [*existing, *appended]
        streams = microstructure_streams(all_rows, now)
        asset_state: dict[str, dict[str, Any]] = {}
        for pair in UNIVERSE:
            pair_streams = {
                metric: streams[microstructure_stream_key(pair, metric)]
                for metric in ("open_interest", "taker_buy_sell", "basis")
            }
            asset_state[pair] = {
                "streams": pair_streams,
                "historical_input_ready": all(
                    bool(row.get("research_input_ready"))
                    for row in pair_streams.values()
                ),
                "historical_research_evidence": False,
            }
        state = {
            "event": "usdm_microstructure_1h_state",
            "source": SOURCE,
            "fetched_at": fetched_at,
            "period": MICROSTRUCTURE_PERIOD,
            "official_retention_limit_days": MICROSTRUCTURE_RETENTION_DAYS,
            "cursor_policy": "observed_watermark_independent_of_readiness_v1",
            "gap_policy": "no_fill_missing_closed_slots_remain_visible",
            "query_lookback_days": MICROSTRUCTURE_QUERY_LOOKBACK_DAYS,
            "minimum_research_span_days": MICROSTRUCTURE_MIN_RESEARCH_DAYS,
            "minimum_coverage_ratio": MICROSTRUCTURE_MIN_COVERAGE_RATIO,
            "maximum_last_age_hours": MICROSTRUCTURE_MAX_LAST_AGE_HOURS,
            "ledger_path": str(MICROSTRUCTURE_LEDGER_PATH),
            "append_count": append_count,
            "total_row_count": len(all_rows),
            "fetch_errors": current_errors,
            "rate_limit_cooldowns": cooldowns,
            "network_deferred": network_deferred,
            "archive_repair_dates": [
                value.strftime("%Y-%m-%d") for value in archive_repair_dates(now)
            ],
            "archive_provenance": archive_provenance,
            "archive_errors": archive_errors,
            "refresh_mode": (
                "official_rest_with_persisted_rate_limit_and_checksum_archive"
            ),
            "asset_state": asset_state,
            "all_assets_historical_input_ready": all(
                bool(row.get("historical_input_ready"))
                for row in asset_state.values()
            ),
            "historical_research_evidence": False,
            "current_snapshot_is_not_historical_evidence": True,
            "live_forbidden": True,
        }
        state["state_sha256"] = hashlib.sha256(
            json.dumps(state, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        atomic_write_json(MICROSTRUCTURE_STATE_PATH, state)
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        return state


def fetch_market_snapshot(
    now: datetime,
    refresh_seconds: int = 3600,
    *,
    write: bool = True,
) -> dict[str, Any]:
    cached = read_json(MARKET_PATH, {})
    cached_at = parse_ts(cached.get("fetched_at")) if isinstance(cached, dict) else None
    if cached_at and (now - cached_at).total_seconds() < refresh_seconds:
        return cached

    symbols: dict[str, dict[str, Any]] = {}
    error = ""
    market_metric_errors: list[str] = []
    try:
        payload = fetch_json(EXCHANGE_INFO_URL, timeout=12)
        by_symbol = {
            str(row.get("symbol")): row
            for row in payload.get("symbols", [])
            if isinstance(row, dict)
        }
        premium_payload: list[dict[str, Any]] = []
        try:
            premium_payload = fetch_json(PREMIUM_INDEX_URL, timeout=12)
        except Exception as exc:
            market_metric_errors.append(f"premium_index:{type(exc).__name__}:{exc}"[:300])
        premium_by_symbol = {
            str(row.get("symbol")): row
            for row in premium_payload if isinstance(row, dict)
        }
        ticker_payload: list[dict[str, Any]] = []
        try:
            ticker_payload = fetch_json(TICKER_24H_URL, timeout=12)
        except Exception as exc:
            market_metric_errors.append(f"ticker_24h:{type(exc).__name__}:{exc}"[:300])
        ticker_by_symbol = {
            str(row.get("symbol")): row
            for row in ticker_payload if isinstance(row, dict)
        }
        for pair, symbol in UNIVERSE.items():
            row = by_symbol.get(symbol) or {}
            premium = premium_by_symbol.get(symbol) or {}
            ticker = ticker_by_symbol.get(symbol) or {}
            open_interest: dict[str, Any] = {}
            try:
                url = OPEN_INTEREST_URL + "?" + urlencode({"symbol": symbol})
                open_interest = fetch_json(url, timeout=8)
            except Exception as exc:
                open_interest = {"fetch_error": f"{type(exc).__name__}:{exc}"[:300]}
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
                "current_market_metrics": {
                    "last_price": ticker.get("lastPrice"),
                    "price_change_percent_24h": ticker.get("priceChangePercent"),
                    "quote_volume_24h": ticker.get("quoteVolume"),
                    "mark_price": premium.get("markPrice"),
                    "index_price": premium.get("indexPrice"),
                    "last_funding_rate": premium.get("lastFundingRate"),
                    "next_funding_time": premium.get("nextFundingTime"),
                    "open_interest": open_interest.get("openInterest"),
                    "open_interest_error": open_interest.get("fetch_error"),
                },
            }
    except Exception as exc:  # network failure is a visible identity gate, not a crash
        error = f"{type(exc).__name__}:{exc}"[:500]
        if isinstance(cached, dict) and cached.get("symbols"):
            cached = dict(cached)
            cached["refresh_error"] = error
            cached["stale"] = True
            cached["last_refresh_attempt_at"] = now.isoformat()
            if write:
                atomic_write_json(MARKET_PATH, cached)
            return cached

    snapshot = {
        "event": "binance_usdm_market_capability_v7",
        "source": SOURCE,
        "official_endpoint": EXCHANGE_INFO_URL,
        "official_endpoints": [
            EXCHANGE_INFO_URL, PREMIUM_INDEX_URL, TICKER_24H_URL, OPEN_INTEREST_URL
        ],
        "fetched_at": now.isoformat(),
        "stale": False,
        "refresh_error": error,
        "market_metric_errors": market_metric_errors,
        "symbols": symbols,
        "sha256": hashlib.sha256(
            json.dumps(symbols, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
    }
    if write:
        atomic_write_json(MARKET_PATH, snapshot)
    return snapshot


def latest_task_state(
    task_rows: Iterable[dict[str, Any]], result_rows: Iterable[dict[str, Any]] = ()
) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in task_rows:
        task_id = str(row.get("task_id") or "")
        if task_id:
            latest[task_id] = row
    for row in result_rows:
        task_id = str(row.get("task_id") or "")
        if not task_id:
            continue
        merged = dict(latest.get(task_id) or {})
        task_params = merged.get("params") if isinstance(merged.get("params"), dict) else {}
        merged.update(row)
        if task_params and not isinstance(row.get("params"), dict):
            merged["params"] = task_params
        latest[task_id] = merged
    return latest


def pair_from_row(row: dict[str, Any]) -> str:
    params = row.get("params") if isinstance(row.get("params"), dict) else {}
    return str(row.get("pair") or row.get("asset") or params.get("pair") or "")


def parse_date(value: Any) -> datetime | None:
    raw = str(value or "").strip()
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def durable_coverage_evidence() -> dict[str, dict[str, Any]]:
    """Resolve exact data coverage from hash-pinned evidence, not an evictable result tail."""
    proofs: dict[str, dict[str, Any]] = {}
    for index_row in tail_jsonl(EVIDENCE_INDEX_PATH, max_bytes=64 * 1024 * 1024):
        if index_row.get("evidence_type") != "freqtrade_download_sample_data":
            continue
        stored_as = str(index_row.get("stored_as") or "")
        if not stored_as or Path(stored_as).name != stored_as:
            continue
        evidence_path = EVIDENCE_INBOX / stored_as
        expected_sha = str(index_row.get("content_sha256") or "")
        if not evidence_path.is_file() or not expected_sha:
            continue
        try:
            if sha256_file(evidence_path) != expected_sha:
                continue
            payload = read_json(evidence_path, {})
        except OSError:
            continue
        if not isinstance(payload, dict):
            continue
        pair = str(payload.get("pair") or "")
        task_id = str(payload.get("task_id") or index_row.get("task_id") or "")
        conversions = payload.get("freqtrade_data_conversions")
        historical_ranges = payload.get("historical_ranges")
        source_trust = str(
            ((payload.get("binance_vision_download") or {}).get("source_trust"))
            or ""
        )
        valid = bool(
            pair in UNIVERSE
            and task_id
            and task_id == str(index_row.get("task_id") or "")
            and payload.get("status_ok") is True
            and str(payload.get("result_status") or "").lower() == "success"
            and str(payload.get("market_type") or "").lower() == "futures"
            and payload.get("no_trading_started") is True
            and payload.get("backfill_complete") is True
            and source_trust.startswith("official_public_binance_vision")
            and isinstance(conversions, dict)
            and isinstance(historical_ranges, dict)
        )
        if not valid:
            continue
        proof = {
            "task_id": task_id,
            "status": "success",
            "timestamp": index_row.get("timestamp"),
            "historical_ranges": historical_ranges,
            "freqtrade_data_conversions": conversions,
            "stored_as": stored_as,
            "content_sha256": expected_sha,
            "size_bytes": index_row.get("size_bytes"),
            "source_trust": source_trust,
            "proof_source": "hash_pinned_evidence_index_and_inbox",
        }
        current = proofs.get(pair) or {}
        if str(proof.get("timestamp") or "") >= str(current.get("timestamp") or ""):
            proofs[pair] = proof
    return proofs


def _ts_ms(value: Any) -> int | None:
    """Normalize a timestamp field to epoch milliseconds (int). Accepts int ms or ISO-8601 str."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    s = str(value).strip()
    if not s:
        return None
    try:
        return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000)
    except Exception:
        return None


def durable_futures_continuity_evidence() -> dict[str, dict[str, Any]]:
    """Resolve OHLCV/mark/funding continuity from hash-pinned worker evidence."""
    proofs: dict[str, dict[str, Any]] = {}
    for index_row in tail_jsonl(EVIDENCE_INDEX_PATH, max_bytes=64 * 1024 * 1024):
        if index_row.get("evidence_type") != "freqtrade_futures_data_continuity":
            continue
        stored_as = str(index_row.get("stored_as") or "")
        expected_sha = str(index_row.get("content_sha256") or "")
        if not stored_as or not expected_sha:
            continue
        evidence_path = Path(stored_as) if Path(stored_as).is_absolute() else EVIDENCE_INBOX / stored_as
        if not evidence_path.is_file():
            continue
        try:
            if sha256_file(evidence_path) != expected_sha:
                continue
            payload = read_json(evidence_path, {})
        except OSError:
            continue
        continuity = payload.get("continuity_proof")
        identity = continuity.get("identity") if isinstance(continuity, dict) else {}
        components = continuity.get("components") if isinstance(continuity, dict) else {}
        pair = str(payload.get("pair") or identity.get("pair") or "")
        task_id = str(payload.get("task_id") or index_row.get("task_id") or "")
        valid = bool(
            pair in UNIVERSE
            and task_id
            and task_id == str(index_row.get("task_id") or "")
            and (payload.get("no_trading_started") is True or payload.get("live_forbidden") is True)
            and isinstance(continuity, dict)
            and continuity.get("passed") is True
            and isinstance(components, dict)
            and all(
                isinstance(components.get(name), dict)
                and components[name].get("passed") is True
                for name in ("ohlcv", "mark", "funding")
            )
        )
        if not valid:
            continue
        proof = {
            "task_id": task_id,
            "timestamp": index_row.get("timestamp"),
            "stored_as": stored_as,
            "content_sha256": expected_sha,
            "pair": pair,
            "timeframe": identity.get("timeframe"),
            "timerange": identity.get("timerange"),
            "continuity_fingerprint": continuity.get("continuity_fingerprint"),
            "component_hashes": continuity.get("component_hashes") or {},
            "component_rows": continuity.get("component_rows") or {},
            "components": {
                name: {
                    "passed": components[name].get("passed"),
                    "first_timestamp_ms": _ts_ms(components[name].get("first_timestamp_ms", components[name].get("timestamp_min"))),
                    "last_timestamp_ms": _ts_ms(components[name].get("last_timestamp_ms", components[name].get("timestamp_max"))),
                    "target_sha256": components[name].get("target_sha256"),
                }
                for name in ("ohlcv", "mark", "funding")
            },
            "proof_source": "hash_pinned_evidence_index_and_inbox",
        }
        current = proofs.get(pair) or {}
        if str(proof.get("timestamp") or "") >= str(current.get("timestamp") or ""):
            proofs[pair] = proof
    return proofs


def canonical_research_cutoff() -> datetime | None:
    trial_state = read_json(TRIAL_STATE_PATH, {})
    supply_state = read_json(SUPPLY_STATE_PATH, {})
    raw = (
        trial_state.get("max_observed_window_end")
        if isinstance(trial_state, dict)
        else None
    ) or (
        supply_state.get("knowledge_cutoff")
        if isinstance(supply_state, dict)
        else None
    )
    parsed = parse_date(raw)
    return parsed.astimezone(timezone.utc) if parsed else None


def component_covers_research_cutoff(
    component: str,
    last_timestamp_ms: Any,
    research_cutoff_ms: int | None,
) -> bool:
    if research_cutoff_ms is None:
        return True
    if not isinstance(last_timestamp_ms, int):
        return False
    maximum_lag_hours = {"funding": 12, "mark": 2}.get(component, 0)
    return last_timestamp_ms >= (
        research_cutoff_ms - maximum_lag_hours * 3_600_000
    )


def active_research_data_requirements() -> dict[str, dict[str, dict[str, str]]]:
    """Read the active hash-pinned contract instead of inventing a coverage window."""
    candidate_state = read_json(CANDIDATE_STATE_PATH, {})
    active_candidate = (
        candidate_state.get("active_candidate")
        if isinstance(candidate_state, dict)
        and isinstance(candidate_state.get("active_candidate"), dict)
        else {}
    )
    frontend = read_json(FRONTEND_STATE_PATH, {})
    materialization = frontend.get("materialization") if isinstance(frontend, dict) else {}
    contract_path = Path(str(
        active_candidate.get("contract_path")
        or (materialization or {}).get("contract_path")
        or ""
    ))
    if not contract_path.is_file():
        requirements = active_candidate.get("data_requirements") or {}
    else:
        contract = read_json(contract_path, {})
        requirements = contract.get("data_requirements") if isinstance(contract, dict) else {}
    data_pairs = requirements.get("data_pairs") if isinstance(requirements, dict) else []
    historical = requirements.get("historical_ranges") if isinstance(requirements, dict) else {}
    if not isinstance(data_pairs, list) or not isinstance(historical, dict):
        return {}
    normalized_ranges: dict[str, dict[str, str]] = {}
    for timeframe, spec in historical.items():
        if not isinstance(spec, dict):
            continue
        start = parse_date(spec.get("start_date"))
        end = parse_date(spec.get("end_date"))
        if start and end and start <= end:
            normalized_ranges[str(timeframe)] = {
                "start_date": start.strftime("%Y-%m-%d"),
                "end_date": end.strftime("%Y-%m-%d"),
            }
    if not normalized_ranges:
        return {}
    return {
        str(pair): normalized_ranges
        for pair in data_pairs
        if str(pair) in UNIVERSE and str(pair) != "BNB/USDT:USDT"
    }


def task_coverage(
    tasks: dict[str, dict[str, Any]], pair: str, now: datetime,
    required_ranges: dict[str, dict[str, str]] | None = None,
    durable_proof: dict[str, Any] | None = None,
) -> dict[str, Any]:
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
    active_matches = [
        row for row in matches
        if str(row.get("status") or "").lower() in ACTIVE_TASK_STATES
    ]
    durable_proof = durable_proof if isinstance(durable_proof, dict) else {}
    use_proof = bool(durable_proof.get("freqtrade_data_conversions"))
    effective_status = (
        str(durable_proof.get("status") or "success")
        if use_proof
        else str(latest.get("status") or "MISSING")
    )
    effective_timestamp = (
        durable_proof.get("timestamp")
        if use_proof
        else latest.get("timestamp") or latest.get("created_at")
    )
    timestamp = parse_ts(effective_timestamp)
    age_hours = round((now - timestamp).total_seconds() / 3600, 2) if timestamp else None
    required_ranges = required_ranges if isinstance(required_ranges, dict) else {}
    params = latest.get("params") if isinstance(latest.get("params"), dict) else {}
    details = latest.get("details") if isinstance(latest.get("details"), dict) else {}
    conversions = (
        durable_proof.get("freqtrade_data_conversions")
        if use_proof
        else details.get("freqtrade_data_conversions")
    )
    conversions = conversions if isinstance(conversions, dict) else {}
    range_checks: dict[str, dict[str, Any]] = {}
    for timeframe, spec in required_ranges.items():
        conversion = conversions.get(timeframe)
        conversion = conversion if isinstance(conversion, dict) else {}
        start = parse_date((spec or {}).get("start_date"))
        end = parse_date((spec or {}).get("end_date"))
        required_first_ms = int(start.timestamp() * 1000) if start else None
        required_last_ms = int((end + timedelta(days=1, hours=-1)).timestamp() * 1000) if end else None
        actual_first_ms = conversion.get("first_candle_ms")
        actual_last_ms = conversion.get("last_candle_ms")
        ready = bool(
            conversion.get("ok")
            and required_first_ms is not None
            and required_last_ms is not None
            and actual_first_ms is not None
            and actual_last_ms is not None
            and int(actual_first_ms) <= required_first_ms
            and int(actual_last_ms) >= required_last_ms
        )
        range_checks[timeframe] = {
            "ready": ready,
            "required_first_candle_ms": required_first_ms,
            "required_last_candle_ms": required_last_ms,
            "actual_first_candle_ms": actual_first_ms,
            "actual_last_candle_ms": actual_last_ms,
        }
    requested_window_ready = bool(range_checks) and all(
        item.get("ready") for item in range_checks.values()
    )
    if not required_ranges:
        requested_window_ready = effective_status.lower() in {"success", "completed"}
    normalized_latest_ranges = (
        durable_proof.get("historical_ranges")
        if use_proof
        else params.get("historical_ranges")
    )
    normalized_latest_ranges = normalized_latest_ranges if isinstance(normalized_latest_ranges, dict) else {}
    requirement_signature = hashlib.sha256(
        json.dumps(required_ranges, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest() if required_ranges else ""
    latest_requirement_signature = hashlib.sha256(
        json.dumps(normalized_latest_ranges, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest() if normalized_latest_ranges else ""
    return {
        "task_id": durable_proof.get("task_id") if use_proof else latest.get("task_id"),
        "status": effective_status,
        "timestamp": effective_timestamp,
        "age_hours": age_hours,
        "has_active_task": bool(active_matches),
        "active_task_ids": [str(row.get("task_id") or "") for row in active_matches],
        "terminal_observed": effective_status.lower() in TERMINAL_TASK_STATES,
        "requested_ranges": required_ranges,
        "range_checks": range_checks,
        "requested_window_ready": requested_window_ready,
        "requirement_signature": requirement_signature,
        "latest_requirement_signature": latest_requirement_signature,
        "requirement_already_attempted": bool(
            requirement_signature and requirement_signature == latest_requirement_signature
        ),
        "proof_source": durable_proof.get("proof_source") if use_proof else "bounded_task_result_tail",
        "evidence_stored_as": durable_proof.get("stored_as") if use_proof else None,
        "evidence_content_sha256": durable_proof.get("content_sha256") if use_proof else None,
        "source_trust": durable_proof.get("source_trust") if use_proof else None,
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
        evidence_recency_diagnostic = 0.0
        if latest_at:
            age_hours = max(0.0, (now - latest_at).total_seconds() / 3600)
            evidence_recency_diagnostic = round(
                max(0.0, 6.0 - min(age_hours / 24.0, 6.0)), 3
            )
        components[pair] = {
            "base_identity_score": 30.0,
            "bounded_evidence_continuity": evidence_continuity,
            "independent_evidence_quality": independent_quality,
            "verified_fee_after_evidence": verified_quality,
            # Evidence age is diagnostic.  Time passing during a legitimate
            # sealed-OOS/WAIT window must not silently demote an asset role.
            "research_evidence_recency_diagnostic": evidence_recency_diagnostic,
        }
        scores[pair] = round(
            components[pair]["base_identity_score"]
            + components[pair]["bounded_evidence_continuity"]
            + components[pair]["independent_evidence_quality"]
            + components[pair]["verified_fee_after_evidence"],
            3,
        )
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
    gates = {
        node_id: evaluate_worker_dispatch(
            node_id,
            required_capabilities=sorted(required),
            require_idle=True,
            heartbeat_fresh_seconds=DISPATCH_HEARTBEAT_TTL_SECONDS,
            observed_at=now,
            task_risk_class='DATA_BACKFILL',
        )
        for node_id in (preferred, "local-01")
    }
    preferred_gate = gates[preferred]
    selected = None
    if preferred_gate.get("dispatch_eligible"):
        selected = preferred
    elif preferred_gate.get("decision") != "DEFER_EXTERNAL_BLOCKER":
        if gates["local-01"].get("dispatch_eligible"):
            selected = "local-01"
    worker = workers.get(selected or preferred) or {}
    selected_gate = gates.get(selected or preferred) or preferred_gate
    capabilities = set(worker.get("capabilities") or [])
    missing = sorted(required - capabilities)
    age_seconds = selected_gate.get("canonical_runtime_age_seconds")
    healthy = bool(selected)
    return {
        "selected_node": selected,
        "preferred_data_location": preferred,
        "required_capabilities": sorted(required),
        "missing_capabilities": missing,
        "heartbeat_age_seconds": round(age_seconds, 3) if age_seconds is not None else None,
        "dispatch_heartbeat_ttl_seconds": DISPATCH_HEARTBEAT_TTL_SECONDS,
        "current_load": {
            "cpu_percent": worker.get("cpu_percent"),
            "memory_used_gb": worker.get("memory_used_gb"),
            "disk_free_gb": worker.get("disk_free_gb"),
            "current_task": worker.get("current_task") or "",
        },
        "value_reason": "keep prerequisite data on the same node that owns structured validation",
        "fallback_policy": "WAIT_WITH_REASON_IF_PREFERRED_DATA_NODE_UNAVAILABLE",
        "route_gate": "PASS" if healthy else "WAIT_WITH_REASON",
        "dispatch_gate": selected_gate,
        "worker_gate_evaluations": gates,
    }


def build_state(
    now: datetime,
    refresh_market: bool = True,
    *,
    write_external: bool = True,
    force_market: bool = False,
) -> dict[str, Any]:
    root_identity = current_root_identity()
    root_version = root_identity["version"]
    market = (
        fetch_market_snapshot(
            now,
            0 if force_market else MICROSTRUCTURE_REFRESH_SECONDS,
            write=write_external,
        )
        if refresh_market
        else read_json(MARKET_PATH, {})
    )
    microstructure = (
        refresh_microstructure_history(
            now,
            write=write_external,
            force=force_market,
        )
        if refresh_market
        else read_json(MICROSTRUCTURE_STATE_PATH, {})
    )
    task_rows = tail_jsonl(LEDGERS / "tasks.jsonl", max_bytes=3_000_000)
    result_rows = tail_jsonl(LEDGERS / "results.jsonl", max_bytes=4_000_000)
    tasks = latest_task_state(task_rows, result_rows)
    eq_rows = tail_jsonl(LEDGERS / "execution_quality_ledger.jsonl", max_bytes=4_000_000)
    latest_nodes = read_json(LEDGERS / "latest_node_state.json", {}) or {}
    workers = latest_nodes.get("workers", latest_nodes)
    data_route = route_for_data_locality(workers, now)
    profiles = {pair: evidence_profile(eq_rows, pair) for pair in UNIVERSE}
    scores, score_components = compute_role_scores(profiles, now)
    hot_pair = max(scores, key=scores.get)
    previous_roles = read_json(ROLE_PATH, {})
    role_rows: dict[str, dict[str, Any]] = {}
    candidates: list[dict[str, Any]] = []
    market_symbols = market.get("symbols") if isinstance(market.get("symbols"), dict) else {}
    active = is_supported_root_active()
    research_requirements = active_research_data_requirements()
    coverage_proofs = durable_coverage_evidence()
    continuity_proofs = durable_futures_continuity_evidence()
    research_cutoff = canonical_research_cutoff()
    research_cutoff_ms = (
        int(research_cutoff.timestamp() * 1000)
        if research_cutoff
        else None
    )
    start_date = (now - timedelta(days=180)).strftime("%Y%m%d")
    end_date = (now - timedelta(days=2)).strftime("%Y%m%d")
    timerange = f"{start_date}-{end_date}"

    for pair in UNIVERSE:
        identity = market_symbols.get(pair) if isinstance(market_symbols.get(pair), dict) else {}
        required_ranges = research_requirements.get(pair) or {}
        explicit_research_requirement = bool(required_ranges)
        if pair != hot_pair and not required_ranges:
            required_ranges = {
                "1h": {
                    "start_date": "2025-05-15",
                    "end_date": datetime.strptime(
                        end_date, "%Y%m%d"
                    ).strftime("%Y-%m-%d"),
                }
            }
        coverage = task_coverage(
            tasks, pair, now, required_ranges, durable_proof=coverage_proofs.get(pair)
        )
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
        if coverage.get("requested_window_ready"):
            continue
        age = coverage.get("age_hours")
        same_requirement = bool(coverage.get("requirement_already_attempted"))
        if (
            orthogonal_sample_wait_active()
            and not explicit_research_requirement
            and isinstance(age, (int, float))
            and float(age) < PASSIVE_COVERAGE_REFRESH_HOURS
        ):
            role_rows[pair]["data_coverage_value_gate"] = {
                "state": "SUPPRESSED_LOW_INFORMATION_REFRESH",
                "reason": (
                    "current controller consumes Hub microstructure ledger; "
                    "passive Freqtrade coverage proof remains fresh for seven days"
                ),
                "proof_age_hours": round(float(age), 3),
                "reopen_after_hours": PASSIVE_COVERAGE_REFRESH_HOURS,
                "immediate_reopen_conditions": [
                    "explicit_hash_pinned_research_requirement",
                    "current_controller_leaves_orthogonal_sample_wait",
                    "coverage_proof_missing",
                ],
            }
            continue
        cooldown_open = age is None or float(age) >= 24.0 or not same_requirement
        if coverage.get("has_active_task") or not cooldown_open:
            continue
        if data_route.get("route_gate") != "PASS":
            role_rows[pair]["data_gate_route"] = data_route
            role_rows[pair]["data_gate_status"] = "WAIT_WITH_REASON"
            continue
        candidate_ranges = required_ranges or {
            "1h": {
                "start_date": datetime.strptime(start_date, "%Y%m%d").strftime("%Y-%m-%d"),
                "end_date": datetime.strptime(end_date, "%Y%m%d").strftime("%Y-%m-%d"),
            }
        }
        candidate_timeframes = sorted(candidate_ranges)
        starts = sorted(spec["start_date"] for spec in candidate_ranges.values())
        ends = sorted(spec["end_date"] for spec in candidate_ranges.values())
        candidate_timerange = (
            datetime.strptime(starts[0], "%Y-%m-%d").strftime("%Y%m%d")
            + "-"
            + datetime.strptime(ends[-1], "%Y-%m-%d").strftime("%Y%m%d")
        )
        range_fingerprint = hashlib.sha256(
            json.dumps(candidate_ranges, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        dedup = "v7-coverage-" + hashlib.sha256(
            f"{pair}|{','.join(candidate_timeframes)}|{range_fingerprint}".encode()
        ).hexdigest()[:20]
        candidates.append({
            "candidate": "v7_asset_data_coverage",
            "target_pair": pair,
            "timeframe": "1h",
            "timeframes": candidate_timeframes,
            "timerange": candidate_timerange,
            "historical_ranges": candidate_ranges,
            "range_fingerprint": range_fingerprint,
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
                "reason": "active hash-pinned research contract requires this exact informative window",
            },
            "resource_gate": {
                "state": "PASS",
                "mode": "check_only",
                "maximum_tasks_per_asset_per_24h": 1,
            },
            "identity_gate": identity,
        })

    bnb_profile = profiles.get("BNB/USDT:USDT") or {}
    bnb_ready = bool(
        ((market_symbols.get("BNB/USDT:USDT") or {}).get("identity_ok"))
        and int(bnb_profile.get("eq_rows_bounded") or 0) > 0
    )
    cross_asset_details: dict[str, Any] = {}
    cross_asset_ready = True
    for pair in ("BTC/USDT:USDT", "ETH/USDT:USDT"):
        coverage = (role_rows.get(pair) or {}).get("data_coverage") or {}
        pair_ready = bool(
            ((market_symbols.get(pair) or {}).get("identity_ok"))
            and coverage.get("requested_window_ready")
        )
        cross_asset_details[pair] = {
            "ready": pair_ready,
            "coverage_status": coverage.get("status"),
            "requested_window_ready": coverage.get("requested_window_ready"),
            "range_checks": coverage.get("range_checks") or {},
            "eq_rows_bounded": (profiles.get(pair) or {}).get("eq_rows_bounded", 0),
        }
        cross_asset_ready = cross_asset_ready and pair_ready
    research_input_state = {
        "bnb_ohlcv_1h": {
            "ready": bnb_ready,
            "source": "execution_quality_bounded_and_official_asset_identity",
        },
        "cross_asset_ohlcv_1h": {
            "ready": bool(bnb_ready and cross_asset_ready),
            "source": "active_contract_exact_window_coverage_and_official_asset_identity",
            "assets": cross_asset_details,
        },
        "futures_microstructure_current": {
            "ready": all(
                bool(((market_symbols.get(pair) or {}).get("current_market_metrics") or {}).get("mark_price"))
                for pair in UNIVERSE
            ),
            "source": "Binance_USDM_official_public_endpoints_hourly_cache",
            "historical_research_evidence": False,
        },
        "futures_microstructure_1h": {
            "ready": bool(
                microstructure.get("all_assets_historical_input_ready")
            ),
            "source": "Binance_USDM_official_short_retention_append_only",
            "ledger_path": str(MICROSTRUCTURE_LEDGER_PATH),
            "state_path": str(MICROSTRUCTURE_STATE_PATH),
            "official_retention_limit_days": MICROSTRUCTURE_RETENTION_DAYS,
            "historical_research_input": True,
            "historical_research_evidence": False,
            "current_snapshot_is_not_historical_evidence": True,
            "fetch_errors": microstructure.get("fetch_errors") or [],
            "assets": microstructure.get("asset_state") or {},
        },
    }
    for pair in UNIVERSE:
        slug = pair.split("/", 1)[0].lower()
        role = role_rows.get(pair) or {}
        coverage = role.get("data_coverage") or {}
        research_input_state[f"{slug}_ohlcv_1h"] = {
            "ready": bool(
                ((market_symbols.get(pair) or {}).get("identity_ok"))
                and (
                    coverage.get("requested_window_ready")
                    or int((profiles.get(pair) or {}).get("eq_rows_bounded") or 0)
                    > 0
                )
            ),
            "source": (
                "v7_asset_data_coverage_and_official_asset_identity"
                if pair != "BNB/USDT:USDT"
                else "execution_quality_bounded_and_official_asset_identity"
            ),
            "asset": pair,
            "coverage_status": coverage.get("status"),
            "range_checks": coverage.get("range_checks") or {},
        }
        continuity = continuity_proofs.get(pair) or {}
        components = continuity.get("components") or {}
        for component in ("mark", "funding"):
            proof = components.get(component) or {}
            last_timestamp_ms = proof.get("last_timestamp_ms")
            covers_research_cutoff = component_covers_research_cutoff(
                component,
                last_timestamp_ms,
                research_cutoff_ms,
            )
            maximum_cutoff_lag_hours = {
                "funding": 12,
                "mark": 2,
            }[component]
            research_input_state[f"{slug}_{component}_1h"] = {
                "ready": bool(
                    continuity
                    and continuity.get("timeframe") == "1h"
                    and proof.get("passed") is True
                    and covers_research_cutoff
                ),
                "source": "hash_pinned_futures_continuity_evidence",
                "asset": pair,
                "task_id": continuity.get("task_id"),
                "evidence_content_sha256": continuity.get("content_sha256"),
                "continuity_fingerprint": continuity.get("continuity_fingerprint"),
                "component_sha256": proof.get("target_sha256"),
                "timerange": continuity.get("timerange"),
                "last_timestamp_ms": last_timestamp_ms,
                "research_cutoff": (
                    research_cutoff.strftime("%Y%m%d")
                    if research_cutoff
                    else None
                ),
                "covers_research_cutoff": covers_research_cutoff,
                "maximum_cutoff_lag_hours": maximum_cutoff_lag_hours,
                "historical_research_input": True,
                "historical_research_evidence": False,
            }
        micro_asset = ((microstructure.get("asset_state") or {}).get(pair) or {})
        research_input_state[f"{slug}_microstructure_1h"] = {
            "ready": bool(micro_asset.get("historical_input_ready")),
            "source": "Binance_USDM_official_short_retention_append_only",
            "asset": pair,
            "ledger_path": str(MICROSTRUCTURE_LEDGER_PATH),
            "streams": micro_asset.get("streams") or {},
            "historical_research_input": True,
            "historical_research_evidence": False,
        }

    candidate_snapshot = read_json(CANDIDATE_STATE_PATH, {})
    candidate_counts: dict[str, int] = {}
    for row in candidate_snapshot.get("candidates") or []:
        if isinstance(row, dict):
            asset = str(row.get("hot_asset") or "BNB/USDT:USDT")
            candidate_counts[asset] = candidate_counts.get(asset, 0) + 1
    research_supply_candidates = []
    for pair, role in role_rows.items():
        profile = role.get("evidence_profile") or {}
        identity = role.get("identity") or {}
        input_state = research_input_state.get(
            f"{pair.split('/', 1)[0].lower()}_ohlcv_1h"
        ) or {}
        if (
            role.get("role") == "WARM_CHALLENGER"
            and identity.get("identity_ok") is True
            and input_state.get("ready") is True
            and candidate_counts.get(pair, 0) < 2
        ):
            research_supply_candidates.append({
                "candidate": "v7_asset_native_research_gap",
                "target_asset": pair,
                "role": role.get("role"),
                "lease_id": role.get("lease_id"),
                "gap": (
                    "NO_CANONICAL_ASSET_NATIVE_EQ_EVIDENCE"
                    if int(profile.get("eq_rows_bounded") or 0) == 0
                    else "ASSET_NATIVE_REVIEWED_MECHANISM_COVERAGE_INCOMPLETE"
                ),
                "existing_candidate_count": candidate_counts.get(pair, 0),
                "maximum_reviewed_asset_native_candidates": 2,
                "mechanism_scope": "reviewed_asset_native_mechanisms_only",
                "evidence_independence_semantics": (
                    "asset replication does not create a new mechanism family"
                ),
                "consumer": "strategy_family_proposer",
                "direct_task_dispatch_forbidden": True,
                "research_only": True,
                "live_forbidden": True,
            })
    research_supply_candidates.sort(key=lambda row: str(row["target_asset"]))

    hard_gate = read_json(LEDGERS / "level_gate_v2.json", {})
    state = {
        "event": "multi_asset_factory_state_v7",
        "source": SOURCE,
        "timestamp": now.isoformat(),
        "root_version": root_version,
        "root_revision": root_identity["revision"],
        "root_sha256": root_identity["sha256"],
        "mode": "ACTIVE" if active else "SHADOW",
        "universe": list(UNIVERSE),
        "market_type": "Binance USDT-M Futures perpetual",
        "hot_asset": hot_pair,
        "asset_roles": role_rows,
        "opportunity_candidates": candidates,
        "candidate_count": len(candidates),
        "research_supply_candidates": research_supply_candidates,
        "research_supply_candidate_count": len(research_supply_candidates),
        "research_input_state": research_input_state,
        "data_proof_registry": {
            "owner": SOURCE,
            "read_mode": "bounded_evidence_index_plus_hash_pinned_inbox",
            "proof_count": len(coverage_proofs),
            "proof_assets": sorted(coverage_proofs),
            "futures_continuity_proof_count": len(continuity_proofs),
            "futures_continuity_proof_assets": sorted(continuity_proofs),
            "canonical_research_cutoff": (
                research_cutoff.strftime("%Y%m%d")
                if research_cutoff
                else None
            ),
            "results_tail_is_not_durable_coverage_truth": True,
        },
        "research_opportunity_space": {
            "mechanism_grammar_consumer": "strategy_family_proposer_v3",
            "mechanism_grammar_mode": "bounded_reviewed_composition",
            "semantic_lineage_separate_from_experiment": True,
            "task_owner": "observer_candidate_bridge",
            "research_supply_owner": "strategy_family_proposer",
            "arbitrary_runtime_code_generation": False,
            "current_market_snapshot_is_not_backtest_evidence": True,
            "short_retention_market_history_is_input_not_evidence": True,
            "microstructure_history_owner": SOURCE,
        },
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
        "microstructure_state_path": str(MICROSTRUCTURE_STATE_PATH),
        "microstructure_ledger_path": str(MICROSTRUCTURE_LEDGER_PATH),
        "previous_role_state_sha256": hashlib.sha256(
            json.dumps(previous_roles, sort_keys=True).encode()
        ).hexdigest() if previous_roles else None,
    }
    return state


def refresh(
    write: bool = True,
    refresh_market: bool = True,
    force_market: bool = False,
) -> dict[str, Any]:
    state = build_state(
        now_utc(),
        refresh_market=refresh_market,
        write_external=write,
        force_market=force_market,
    )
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
    state = (
        refresh(write=True, refresh_market=True)
        if refresh_state
        else read_json(STATE_PATH, {})
    )
    candidates = state.get("opportunity_candidates") if isinstance(state, dict) else []
    return candidates if isinstance(candidates, list) else []


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-write", action="store_true")
    parser.add_argument("--cached-market", action="store_true")
    parser.add_argument("--force-market-refresh", action="store_true")
    args = parser.parse_args()
    state = refresh(
        write=not args.no_write,
        refresh_market=not args.cached_market,
        force_market=args.force_market_refresh,
    )
    print(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
