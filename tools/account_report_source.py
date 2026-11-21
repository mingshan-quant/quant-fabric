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
import subprocess
import sys
import time

ROOT = Path("/opt/quant-fabric")
INCOME = "/fapi/v1/income"
ACCOUNT = "/fapi/v3/account"
ASSET_MODE = "/fapi/v1/multiAssetsMargin"
VENUE_TIME = "https://fapi.binance.com/fapi/v1/time"
INCOME_LIMIT = 500
MAX_WINDOW_REQUESTS = 7
MAX_COMPARISON_INPUT = 620_000
CLOCK_MARGIN_MS = 1_000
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


def _clock_millisecond(raw):
    if len(raw) > 256:
        raise ValueError("ACCOUNT_REPORT_VENUE_CLOCK_RESPONSE")
    value = json.loads(raw)
    if (type(value) is not dict or set(value) != {"serverTime"}
            or type(value["serverTime"]) is not int
            or not 0 < value["serverTime"] < 10**13):
        raise ValueError("ACCOUNT_REPORT_VENUE_CLOCK_RESPONSE")
    return value["serverTime"]


def _venue_clock_pin():
    # This public GET has a hard subprocess deadline independent of signed reads.
    try:
        result = subprocess.run(
            ["/usr/bin/curl", "--disable", "--fail", "--silent", "--noproxy", "*",
             "--proto", "=https", "--max-time", "1.5", "--max-filesize", "256",
             VENUE_TIME],
            capture_output=True, check=True, timeout=2,
        )
        raw = result.stdout
        _clock_millisecond(raw)
        return dict(response=raw.decode("ascii"),
                    received_at=datetime.now(timezone.utc).isoformat(),
                    sha256=hashlib.sha256(raw).hexdigest())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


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
    # Local times prove capture order and the report window. Only venue times
    # classify exchange income rows.
    at = _stamp(sample["at"])
    if not 0 <= (at - cutoff).total_seconds() < 300 or not any(
        earlier["endpoint"] == ASSET_MODE and later["endpoint"] == ACCOUNT
        and cutoff <= _stamp(earlier["received_at"]) <= at
        and later["received_at"] == sample["at"]
        for earlier, later in zip(pins, pins[1:])
    ):
        raise ValueError("ACCOUNT_REPORT_SAMPLE_SCOPE_UNPROVEN")
    clocks = sample.get("venue_clock")
    if type(clocks) is not dict or set(clocks) != {"before", "after"}:
        raise ValueError("ACCOUNT_REPORT_SAMPLE_CLOCK_UNPROVEN")
    before, after = clocks["before"], clocks["after"]
    if not _stamp(before["received_at"]) <= at <= _stamp(after["received_at"]):
        raise ValueError("ACCOUNT_REPORT_SAMPLE_CLOCK_UNPROVEN")
    times = []
    for pin in (before, after):
        raw = pin["response"].encode("ascii")
        if hashlib.sha256(raw).hexdigest() != pin["sha256"]:
            raise ValueError("ACCOUNT_REPORT_VENUE_CLOCK_PIN")
        times.append(_clock_millisecond(raw))
    if times[0] > times[1]:
        raise ValueError("ACCOUNT_REPORT_SAMPLE_CLOCK_UNPROVEN")
    return times


def compare_equity(reader, anchor, scope, readout):
    try:
        sample, income = readout["sample"], readout["cashflow"]
        if anchor is None or sample["status"] != "READ":
            raise ValueError("ACCOUNT_REPORT_MISSING_SAMPLE_PAIR")
        _prior_live_scope(anchor, scope)
        start, end = _stamp(income["start"]), _stamp(income["end_exclusive"])
        first, opened = _sample_time_bounds(anchor["sample"], anchor["source_pins"], start)
        last, closed = _sample_time_bounds(sample, readout["source_pins"], end)
        first, opened = first - CLOCK_MARGIN_MS, opened + CLOCK_MARGIN_MS
        last, closed = last - CLOCK_MARGIN_MS, closed + CLOCK_MARGIN_MS
        if (end - start != timedelta(days=1)
                or not _millisecond(start) <= first <= opened < last <= closed):
            raise ValueError("ACCOUNT_REPORT_SAMPLE_WINDOW")
        rows = income["rows"]
        tail = None
        end_ms = _millisecond(end)
        if closed >= end_ms:
            if income["requests"] >= MAX_WINDOW_REQUESTS:
                raise ValueError("ACCOUNT_REPORT_SAMPLE_TAIL_BUDGET")
            margin = timedelta(milliseconds=CLOCK_MARGIN_MS)
            after = _stamp(sample["venue_clock"]["after"]["received_at"])
            wait = (after + margin - datetime.now(timezone.utc)).total_seconds()
            if wait > margin.total_seconds():
                raise ValueError("ACCOUNT_REPORT_SAMPLE_CLOCK_UNPROVEN")
            if wait > 0:
                time.sleep(wait)
            covered_until = end + timedelta(milliseconds=closed + 1 - end_ms)
            overlap_start = end - margin
            tail = read_window(reader, overlap_start.isoformat(), covered_until.isoformat(), max_requests=1)
            if ([row for row in rows if row["time_ms"] >= _millisecond(overlap_start)]
                    != [row for row in tail["rows"] if row["time_ms"] < end_ms]):
                raise ValueError("ACCOUNT_REPORT_INCOME_OVERLAP_CHANGED")
            extension = [row for row in tail["rows"] if row["time_ms"] >= end_ms]
            day_ids = {(row["type"], row["transaction"]) for row in rows}
            if any((row["type"], row["transaction"]) in day_ids for row in extension):
                raise ValueError("ACCOUNT_REPORT_INCOME_DUPLICATE_CONFLICT")
            rows = rows + extension
        with localcontext() as context:
            context.prec = 64
            transfers = Decimal(0)
            for row in rows:
                if not first <= row["time_ms"] <= closed:
                    continue
                amount = _amount(row["amount"])
                if not amount or row["type"] in TRADING_TYPES:
                    continue
                if (row["type"], row["asset"]) != ("TRANSFER", "USDT"):
                    raise ValueError("ACCOUNT_REPORT_SAMPLE_FLOW_UNCLASSIFIED")
                if not opened < row["time_ms"] < last:
                    raise ValueError("ACCOUNT_REPORT_TRANSFER_AT_SAMPLE_EDGE")
                transfers += amount
            change = _amount(sample["equity"]) - _amount(anchor["sample"]["equity"]) - transfers
        return dict(status="READ", scope="BETWEEN_ACCOUNT_OBSERVATIONS_WITH_MARK_TO_MARKET",
                    start=anchor["sample"]["at"], end=sample["at"],
                    opening_venue_bounds_ms=[first, opened], closing_venue_bounds_ms=[last, closed],
                    venue_margin_ms=CLOCK_MARGIN_MS,
                    opening_equity_usdt=anchor["sample"]["equity"], usdt_transfer=str(transfers),
                    equity_change_excluding_transfer_usdt=str(change), prior_seal=anchor["seal"],
                    income_tail=tail)
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, RuntimeError, AttributeError) as error:
        return dict(status="UNKNOWN", reason=_reason(error))


def _reader_for(selected):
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
    return reader, scope, binding, original


def collect(start, end, selected):
    reader, scope, binding, original = _reader_for(selected)
    income = read_window(reader, start, end)
    try:
        mode = reader.read(ASSET_MODE)
        if mode.get("multiAssetsMargin") is not False:
            raise ValueError("ACCOUNT_REPORT_USDT_SCOPE_UNPROVEN")
        before = _venue_clock_pin()
        sample = _account_sample(reader)
        after = _venue_clock_pin() if before is not None else None
        if after is not None:
            sample["venue_clock"] = dict(before=before, after=after)
    except (OSError, TypeError, KeyError, ValueError, RuntimeError, AttributeError) as error:
        sample = {"status": "UNKNOWN", "reason": _reason(error)}
    if binding(ROOT)[2] != original:
        raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
    return {
        "schema": "qf.report-account-source.v1", "status": "READ", "cashflow": income,
        "sample": sample, "binding_sha256": hashlib.sha256(original.encode()).hexdigest()
        if type(original) is str else None,
        "run_id": scope["run_id"], "selected_package_sha256": selected,
        # This is a configured label. It alone cannot identify a venue account.
        "account_scope_label_sha256": hashlib.sha256(
            str(scope["account_id"]).encode()).hexdigest(),
        "source_pins": [{k: src[k] for k in ("endpoint", "received_at", "bytes", "sha256")}
                        for src in reader.sources],
    }


def _compare_input():
    raw = sys.stdin.buffer.read(MAX_COMPARISON_INPUT + 1)
    if len(raw) > MAX_COMPARISON_INPUT:
        raise ValueError("ACCOUNT_REPORT_COMPARISON_INPUT_BOUND")
    value = json.loads(raw)
    if type(value) is not dict or set(value) != {"readout", "anchor"}:
        raise ValueError("ACCOUNT_REPORT_COMPARISON_INPUT")
    readout = value["readout"]
    reader, scope, binding, original = _reader_for(readout["selected_package_sha256"])
    if type(original) is not str or readout["binding_sha256"] != hashlib.sha256(original.encode()).hexdigest():
        raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
    result = compare_equity(reader, value["anchor"], scope, readout)
    if binding(ROOT)[2] != original:
        raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
    return result


def main():
    try:
        args = sys.argv[1:]
        report = _compare_input() if args == ["--compare-samples"] else collect(*args)
    except (OSError, TypeError, KeyError, ValueError, RuntimeError, AttributeError) as error:
        report = {"status": "UNKNOWN", "reason": _reason(error)}
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
