"""Bounded, read-only USD-M income and account sample for the daily report."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
from pathlib import Path
import re
import runpy
import sqlite3
import sys
import time

ROOT = Path("/opt/quant-fabric")
INCOME = "/fapi/v1/income"
ACCOUNT = "/fapi/v3/account"
ASSET_MODE = "/fapi/v1/multiAssetsMargin"
INCOME_LIMIT = 500
MAX_WINDOW_REQUESTS = 7
TRADING_TYPES = ("REALIZED_PNL", "COMMISSION", "FUNDING_FEE")


def _stamp(value):
    time = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if time.tzinfo is None:
        raise ValueError("ACCOUNT_REPORT_TIMESTAMP_ZONE")
    return time


def _millisecond(value):
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (value - epoch) // timedelta(milliseconds=1)


def _amount(value):
    if not isinstance(value, str):
        raise ValueError("ACCOUNT_REPORT_AMOUNT_TYPE")
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ValueError("ACCOUNT_REPORT_AMOUNT_FORMAT") from None
    if (not amount.is_finite() or amount.copy_abs() >= Decimal("1e20")
            or amount.as_tuple().exponent < -18):
        raise ValueError("ACCOUNT_REPORT_AMOUNT_RANGE")
    return amount


def read_window(reader, start, end, *, max_requests=None):
    """Collect all income types, retaining signs and transaction identity."""
    left, right = _millisecond(_stamp(start)), _millisecond(_stamp(end))
    if not 0 < right - left <= 31 * 86400_000:
        raise ValueError("ACCOUNT_REPORT_WINDOW")
    limit = MAX_WINDOW_REQUESTS if max_requests is None else max_requests
    rows = {}
    windows = [(left, right)]
    requests = 0
    while windows:
        if requests == limit:
            raise ValueError("ACCOUNT_REPORT_INCOME_WINDOW_AT_CAPACITY")
        first, stop = windows.pop()
        requests += 1
        batch = reader.read(INCOME, {
            "startTime": first, "endTime": stop - 1, "limit": INCOME_LIMIT,
        })
        if type(batch) is not list or len(batch) > INCOME_LIMIT:
            raise ValueError("ACCOUNT_REPORT_INCOME_RESPONSE")
        if len(batch) == INCOME_LIMIT:
            # A saturated slice says nothing about its unseen tail. Requery
            # disjoint time slices, using the venue's inclusive millisecond end.
            middle = (first + stop) // 2
            if middle == first:
                raise ValueError("ACCOUNT_REPORT_INCOME_WINDOW_AT_CAPACITY")
            windows.extend(((middle, stop), (first, middle)))
            continue
        for item in batch:
            kind, asset, at, ident = (item[k] for k in ("incomeType", "asset", "time", "tranId"))
            if (type(kind) is not str or not 0 < len(kind) <= 64 or not kind.isascii()
                    or type(asset) is not str or not 0 < len(asset) <= 32 or not asset.isascii()
                    or type(at) is not int or not first <= at < stop
                    or type(ident) not in (int, str) or not 0 < len(str(ident)) <= 32
                    or not str(ident).isascii() or not str(ident).isdecimal()):
                raise ValueError("ACCOUNT_REPORT_INCOME_ROW")
            row = {
                "type": kind, "asset": asset, "time_ms": at, "transaction": str(int(ident)),
                "amount": str(_amount(item["income"])),
            }
            identity = kind, row["transaction"]
            if identity in rows and rows[identity] != row:
                raise ValueError("ACCOUNT_REPORT_INCOME_DUPLICATE_CONFLICT")
            rows[identity] = row
    totals = defaultdict(Decimal)
    counts = Counter()
    with localcontext() as context:
        context.prec = 64
        for r in rows.values():
            key = r["asset"], r["type"]
            totals[key] += _amount(r["amount"])
            counts[key] += 1
        realized = sum(totals.get(("USDT", k), Decimal(0)) for k in TRADING_TYPES)
    return {
        "start": start, "end_exclusive": end, "requests": requests,
        "rows": sorted(rows.values(), key=lambda r: (r["time_ms"], r["type"], r["transaction"])),
        "totals": [dict(asset=a, type=k, amount=str(v), count=counts[(a, k)])
                   for (a, k), v in sorted(totals.items())],
        "usdt_realized_trade_cashflow": str(realized),
        "usdt_transfer": str(totals.get(("USDT", "TRANSFER"), Decimal(0))),
        "non_usdt_trade_groups": sum(a != "USDT" and k in TRADING_TYPES for a, k in totals),
    }


def _account_sample(reader):
    account = reader.read(ACCOUNT)
    return {
        "status": "READ", "at": reader.sources[-1]["received_at"],
        "equity": str(_amount(account["totalMarginBalance"])),
        "wallet": str(_amount(account["totalWalletBalance"])),
        "unrealized": str(_amount(account["totalUnrealizedProfit"])),
    }


def _reason(error):
    reason = str(error)
    if not reason.startswith(("ACCOUNT_REPORT_", "live_read_")):
        return type(error).__name__
    return reason


def _prior_live_scope(anchor, current):
    selected = anchor["selected_package_sha256"]
    if not re.fullmatch(r"[0-9a-f]{64}", selected):
        raise ValueError("ACCOUNT_REPORT_PRIOR_RUN_IDENTITY")
    db = ROOT / "14_ledgers/research_live_consumer_v1/consumer.sqlite3"
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.25)) as conn:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA trusted_schema=OFF")
        matches = conn.execute("SELECT record FROM runs WHERE digest=?", (selected,)).fetchall()
    if len(matches) != 1:
        raise ValueError("ACCOUNT_REPORT_PRIOR_RUN_IDENTITY")
    prior = json.loads(matches[0][0])
    scope = prior["account_gate_scope"]
    identity_fields = ("account_id", "credentials_file", "credentials_identity", "environment", "exchange")
    if (prior["mode"] != "LIVE" or prior["run_id"] != anchor["run_id"]
            or scope["run_id"] != prior["run_id"]
            or prior["package_sha256"] != selected or scope["package_sha256"] != selected
            or (scope["environment"], scope["exchange"]) != ("LIVE", "binance")
            or not isinstance(scope["credentials_identity"], dict)
            or not all(scope[k] == current[k] for k in identity_fields)
            or hashlib.sha256(str(scope["account_id"]).encode()).hexdigest()
            != anchor["account_scope_label_sha256"]):
        raise ValueError("ACCOUNT_REPORT_ACCOUNT_BINDING_CHANGED")


def _sample_time_bounds(sample, pins, cutoff):
    # The mode request finished before we sampled the account. The account
    # response pins the latest possible observation. Both use the same reader.
    for earlier, later in zip(pins, pins[1:]):
        if (earlier["endpoint"] == ASSET_MODE and later["endpoint"] == ACCOUNT
                and later["received_at"] == sample["at"]):
            lower, upper = _stamp(earlier["received_at"]), _stamp(sample["at"])
            if cutoff <= lower <= upper < cutoff + timedelta(minutes=5):
                return lower, upper
    raise ValueError("ACCOUNT_REPORT_SAMPLE_CLOCK_UNPROVEN")


def compare_equity(reader, anchor, scope, sample, income, started):
    if anchor is None or sample["status"] != "READ":
        return dict(status="UNKNOWN", reason="ACCOUNT_REPORT_MISSING_SAMPLE_PAIR")
    try:
        _prior_live_scope(anchor, scope)
        start, end = _stamp(income["start"]), _stamp(income["end_exclusive"])
        first, opened = _sample_time_bounds(anchor["sample"], anchor["source_pins"], start)
        last, closed = _sample_time_bounds(sample, reader.sources, end)
        if end - start != timedelta(days=1):
            raise ValueError("ACCOUNT_REPORT_SAMPLE_WINDOW")
        # Income uses millisecond timestamps and an inclusive API end. Read
        # through the millisecond bucket containing the final account response.
        covered_until = closed.replace(microsecond=closed.microsecond // 1000 * 1000) + timedelta(milliseconds=1)
        if time.monotonic() - started > 8 or income["requests"] >= MAX_WINDOW_REQUESTS:
            raise ValueError("ACCOUNT_REPORT_SAMPLE_TAIL_BUDGET")
        tail = read_window(reader, income["end_exclusive"], covered_until.isoformat(), max_requests=1)
        day_ids = {(row["type"], row["transaction"]) for row in income["rows"]}
        if any((row["type"], row["transaction"]) in day_ids for row in tail["rows"]):
            raise ValueError("ACCOUNT_REPORT_INCOME_DUPLICATE_CONFLICT")
        first_ms, opened_ms, last_ms = map(_millisecond, (first, opened, last))
        rows = [r for r in income["rows"] if first_ms <= r["time_ms"]] + tail["rows"]
        with localcontext() as context:
            context.prec = 64
            transfers = Decimal(0)
            for row in rows:
                amount = _amount(row["amount"])
                if not amount or row["type"] in TRADING_TYPES:
                    continue
                if (row["type"], row["asset"]) != ("TRANSFER", "USDT"):
                    raise ValueError("ACCOUNT_REPORT_SAMPLE_FLOW_UNCLASSIFIED")
                if row["time_ms"] <= opened_ms or row["time_ms"] >= last_ms:
                    raise ValueError("ACCOUNT_REPORT_TRANSFER_AT_SAMPLE_EDGE")
                transfers += amount
            change = _amount(sample["equity"]) - _amount(anchor["sample"]["equity"]) - transfers
        return dict(status="READ", scope="BETWEEN_ACCOUNT_OBSERVATIONS_WITH_MARK_TO_MARKET",
                    start=anchor["sample"]["at"], end=sample["at"],
                    start_request_bound=first.isoformat(), end_request_bound=last.isoformat(),
                    opening_equity_usdt=anchor["sample"]["equity"], usdt_transfer=str(transfers),
                    equity_change_excluding_transfer_usdt=str(change), prior_seal=anchor["seal"],
                    income_tail=tail)
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, RuntimeError, AttributeError) as error:
        return dict(status="UNKNOWN", reason=_reason(error))


def collect(start, end, selected, anchor=None):
    started = time.monotonic()
    # Reuse the installed Root-owned read-only binding while preserving the
    # counts command's fixed public output and no-argument contract.
    path = ROOT / "06_services/research-executor-v1/readonly-tools/claude_field_exchange_counts.py"
    binding = runpy.run_path(str(path))["_binding"]
    release, scope, original = binding(ROOT)
    if selected != scope["package_sha256"]:
        raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
    sys.path.insert(0, str(release))
    from executor.live_venue_v1 import BinanceReads
    reader = BinanceReads(scope["credentials_file"], credential_identity=scope["credentials_identity"])
    income = read_window(reader, start, end)
    try:
        mode = reader.read(ASSET_MODE)
        if mode.get("multiAssetsMargin") is not False:
            raise ValueError("ACCOUNT_REPORT_USDT_SCOPE_UNPROVEN")
        sample = _account_sample(reader)
    except (OSError, TypeError, KeyError, ValueError, RuntimeError, AttributeError) as error:
        sample = {"status": "UNKNOWN", "reason": _reason(error)}
    comparison = compare_equity(reader, anchor, scope, sample, income, started)
    if binding(ROOT)[2] != original:
        raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
    return {
        "schema": "qf.report-account-source.v1", "status": "READ", "cashflow": income,
        "sample": sample, "sample_comparison": comparison,
        "run_id": scope["run_id"], "selected_package_sha256": selected,
        # This is a configured label. It alone cannot identify a venue account.
        "account_scope_label_sha256": hashlib.sha256(
            str(scope["account_id"]).encode()).hexdigest(),
        "source_pins": [{k: src[k] for k in ("endpoint", "received_at", "bytes", "sha256")}
                        for src in reader.sources],
    }


def main():
    try:
        args = sys.argv[1:]
        if len(args) == 4:
            if len(args[-1]) > 4096:
                raise ValueError("ACCOUNT_REPORT_PRIOR_SEAL_BOUND")
            args[-1] = json.loads(args[-1])
        report = collect(*args)
    except (OSError, TypeError, KeyError, ValueError, RuntimeError, AttributeError) as error:
        report = {"status": "UNKNOWN", "reason": _reason(error)}
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
