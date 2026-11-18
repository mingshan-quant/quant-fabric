"""Bounded, read-only USD-M income and account sample for the daily report."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
from pathlib import Path
import runpy
import sys

ROOT = Path("/opt/quant-fabric")
INCOME = "/fapi/v1/income"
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


def read_window(reader, start, end):
    """Collect all income types, retaining signs and transaction identity."""
    left, right = _millisecond(_stamp(start)), _millisecond(_stamp(end))
    if not 0 < right - left <= 31 * 86400_000:
        raise ValueError("ACCOUNT_REPORT_WINDOW")
    rows = {}
    windows = [(left, right)]
    requests = 0
    while windows:
        if requests == MAX_WINDOW_REQUESTS:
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
    account = reader.read("/fapi/v3/account")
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


def collect(start, end, selected):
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
        mode = reader.read("/fapi/v1/multiAssetsMargin")
        if mode.get("multiAssetsMargin") is not False:
            raise ValueError("ACCOUNT_REPORT_USDT_SCOPE_UNPROVEN")
        sample = _account_sample(reader)
    except (OSError, TypeError, KeyError, ValueError, RuntimeError, AttributeError) as error:
        sample = {"status": "UNKNOWN", "reason": _reason(error)}
    if binding(ROOT)[2] != original:
        raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
    return {
        "schema": "qf.report-account-source.v1", "status": "READ", "cashflow": income,
        "sample": sample, "run_id": scope["run_id"], "selected_package_sha256": selected,
        # This is a configured label. It alone cannot identify a venue account.
        "account_scope_label_sha256": hashlib.sha256(
            str(scope["account_id"]).encode()).hexdigest(),
        "source_pins": [{k: src[k] for k in ("endpoint", "received_at", "bytes", "sha256")}
                        for src in reader.sources],
    }


def main():
    try:
        report = collect(*sys.argv[1:])
    except (OSError, TypeError, KeyError, ValueError, RuntimeError, AttributeError) as error:
        report = {"status": "UNKNOWN", "reason": _reason(error)}
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
