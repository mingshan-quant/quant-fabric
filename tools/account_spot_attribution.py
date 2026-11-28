"""One bounded, private history comparison for two confirmed wallet snapshots."""

from base64 import b64decode
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal, localcontext
from hashlib import sha256
import json
import os
import re
import sqlite3
import stat
import sys

from executor.live_venue_v1 import BinanceReads, ReadError, SAPI
from tools import account_flow_source as flow
from tools import account_wallet_source as wallet


SPOT = "/api/v3/myTrades"
CONVERT = "/sapi/v1/convert/tradeFlow"
PAGE = 100
MAX_PRIVATE_BYTES = 256_000
HEX = re.compile(r"[0-9a-f]{64}")
BASE_ASSET = re.compile(r"[A-Z0-9]{1,18}")
ACCOUNT_FIELDS = ("environment", "exchange", "credentials_file", "credentials_identity")
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


class SpotHistoryReads(BinanceReads):
    _routes = {
        SPOT: (SAPI, frozenset({"symbol", "startTime", "endTime", "limit"})),
        CONVERT: (SAPI, frozenset({"startTime", "endTime", "limit"})),
    }


def _ms(stamp):
    value = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if value.utcoffset() is None:
        raise ValueError("ACCOUNT_SPOT_TIME")
    delta = value - EPOCH
    return (delta.days * 86400 + delta.seconds) * 1000 + delta.microseconds // 1000


def _source(item):
    raw = b64decode(item["body_base64"], validate=True)
    if len(raw) != item["bytes"] or sha256(raw).hexdigest() != item["sha256"]:
        raise ValueError("ACCOUNT_SPOT_SOURCE_DIGEST")
    return json.loads(raw)


def _wallet_point(selected, pin, *, product_scope=False):
    prefix, schema = (("account-product-scope", "qf.account-product-scope.v1") if product_scope
                      else ("account-wallet-detail", "qf.account-wallet-asset-detail.v1"))
    path = wallet.PRIVATE_ROOT / f"{prefix}-{selected}.json"
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_nlink != 1
                or stat.S_IMODE(info.st_mode) != 0o600 or not 0 < info.st_size <= MAX_PRIVATE_BYTES):
            raise ValueError("ACCOUNT_SPOT_POINT_PATH")
        raw = stream.read(MAX_PRIVATE_BYTES + 1)
    if len(raw) != info.st_size or sha256(raw).hexdigest() != pin:
        raise ValueError("ACCOUNT_SPOT_POINT_DIGEST")
    point = json.loads(raw)
    if (point["schema"] != schema or point["status"] != "OBSERVED"
            or point["selected_package_sha256"] != selected):
        raise ValueError("ACCOUNT_SPOT_POINT_SCOPE")

    sources = point["sources"]
    product_reads = ["/sapi/v1/margin/account", "/sapi/v1/margin/isolated/account", "/dapi/v1/account"] if product_scope else []
    expected = [wallet.FUTURES_ACCOUNT, wallet.WALLET_BALANCE, *product_reads, wallet.FUTURES_ACCOUNT]
    if [row["endpoint"] for row in sources] != expected:
        raise ValueError("ACCOUNT_SPOT_POINT_SOURCE_ROUTE")
    first, view, last = sources[0], sources[1], sources[-1]
    if (view["request_parameters"] != {"quoteAsset": "USDT", "needBalanceDetail": "true"}
            or first["sha256"] != last["sha256"]):
        raise ValueError("ACCOUNT_SPOT_POINT_BRACKET")
    timeline = [_ms(row["received_at"]) for row in sources]
    bound = timeline[1]
    if timeline != sorted(timeline) or timeline[-1] > timeline[0] + 5000:
        raise ValueError("ACCOUNT_SPOT_POINT_TIME")
    opened, closed = _source(first), _source(last)
    amounts = wallet._usdt_account_amounts(opened)
    if (opened != closed or opened["positions"] != [] or amounts is None or amounts[1] != 0):
        raise ValueError("ACCOUNT_SPOT_POINT_BRACKET")
    rows = _source(view)
    (cash,) = (row for row in rows if row["walletName"] == "Spot")
    (balance,) = cash["assetBalances"]
    asset = balance["asset"]
    free = wallet._wallet_amount(balance["free"])
    if (cash["activate"] is not True or not BASE_ASSET.fullmatch(asset) or free <= 0
            or any(wallet._wallet_amount(balance[key]) != 0
                   for key in ("locked", "freeze", "withdrawing"))):
        raise ValueError("ACCOUNT_SPOT_POINT_BALANCE")
    return dict(run_id=point["run_id"], selected=selected, point_sha256=pin,
                at=bound, asset=asset, quantity=free)


def _original_scope(point):
    db = wallet.ROOT / "14_ledgers/research_live_consumer_v1/consumer.sqlite3"
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True, timeout=3)) as connection:
        connection.execute("PRAGMA query_only=ON")
        (item,) = connection.execute("SELECT record FROM runs WHERE digest=?",
                                     (point["selected"],)).fetchall()
    record = json.loads(item[0])
    scope = record["account_gate_scope"]
    if (record["mode"] != "LIVE" or record["run_id"] != point["run_id"]
            or record["package_sha256"] != point["selected"]
            or scope["run_id"] != point["run_id"] or scope["package_sha256"] != point["selected"]
            or scope["environment"] != "LIVE" or scope["exchange"] != "binance"):
        raise ValueError("ACCOUNT_SPOT_POINT_ACCOUNT")
    return scope


def _amount(value, *, fee=False):
    if type(value) is not str or not re.fullmatch(r"[0-9]{1,20}(?:\.[0-9]{1,18})?", value):
        raise ValueError("ACCOUNT_SPOT_RECORD_AMOUNT")
    number = Decimal(value)
    if number == 0 and not fee:
        raise ValueError("ACCOUNT_SPOT_RECORD_AMOUNT")
    return number


def _fit(asset, start, stop, *, spot, convert, expected):
    if type(spot) is not list or len(spot) >= PAGE:
        return "SPOT_PAGE_INCOMPLETE"
    if (type(convert) is not dict or convert.get("moreData") is not False
            or [convert.get(k) for k in ("startTime", "endTime", "limit")] != [start, stop, PAGE]
            or type(convert.get("list")) is not list or len(convert["list"]) >= PAGE):
        return "CONVERT_PAGE_INCOMPLETE"
    active = [key for key, rows in (("SPOT", spot), ("CONVERT", convert["list"])) if rows]
    if len(active) != 1:
        return "CROSS_ROUTE_IDENTITY_UNPROVEN" if active else "NO_EXPLANATORY_RECORDS"
    (channel,) = active
    quote = "USDT"
    identity, rows = ("id", spot) if channel == "SPOT" else ("orderId", convert["list"])
    if (any(type(row) is not dict or type(row.get(identity)) is not int or row[identity] < 0 for row in rows)
            or len({row[identity] for row in rows}) != len(rows)):
        return "RECORD_IDENTITY_UNPROVEN"

    changes = defaultdict(Decimal)
    with localcontext() as calculation:
        calculation.prec = 64
        for row in rows:
            if channel == "SPOT":
                if (row["symbol"] != asset+quote or type(row["time"]) is not int
                        or not start < row["time"] <= stop or type(row["isBuyer"]) is not bool
                        or row["commissionAsset"] not in {asset, quote}):
                    return "SPOT_RECORD_UNBOUND"
                direction = 1 if row["isBuyer"] else -1
                changes[asset] += direction * _amount(row["qty"])
                changes[quote] -= direction * _amount(row["quoteQty"])
                changes[row["commissionAsset"]] -= _amount(row["commission"], fee=True)
            else:
                if (type(row["createTime"]) is not int or not start < row["createTime"] <= stop
                        or row["orderStatus"] != "SUCCESS"
                        or {row["fromAsset"], row["toAsset"]} != {asset, quote}):
                    return "CONVERT_RECORD_UNBOUND"
                changes[row["fromAsset"]] -= _amount(row["fromAmount"])
                changes[row["toAsset"]] += _amount(row["toAmount"])
    if changes != expected:
        return "ASSET_QUANTITY_RESIDUAL"
    return f"{channel}_QUANTITY_MATCH_CANDIDATE_ONLY"


def collect(selected, opening, opening_pin, closing, closing_pin):
    if any(type(arg) is not str or not HEX.fullmatch(arg)
           for arg in (selected, opening, opening_pin, closing, closing_pin)):
        raise ValueError("ACCOUNT_SPOT_ARGUMENTS")
    first = _wallet_point(opening, opening_pin)
    last = _wallet_point(closing, closing_pin, product_scope=True)
    base = first["asset"]
    start, stop = first["at"], last["at"]
    flow._validate_window(start, stop)
    if base == "USDT" or last["asset"] != "USDT":
        raise ValueError("ACCOUNT_SPOT_POINT_TRANSITION")
    historic = [_original_scope(point) for point in (first, last)]
    reader, scope, binding, original, source_pin = wallet._reader_for(selected, reader_type=SpotHistoryReads)
    if any(account[key] != scope[key] for account in historic for key in ACCOUNT_FIELDS):
        raise ValueError("ACCOUNT_SPOT_ACCOUNT_CHANGED")

    name = f"account-spot-history-{opening_pin}-{closing_pin}.json"
    receipt = dict(schema="qf.account-spot-history.v1", selected_package_sha256=selected,
                   run_id=scope["run_id"], bracket_ms=[start, stop], opening_pin=opening_pin,
                   closing_pin=closing_pin, reader_module_sha256=source_pin,
                   binding_record_sha256=sha256(original.encode()).hexdigest(),
                   status="UNKNOWN", whole_account_return="UNKNOWN")
    parameters = dict(startTime=start, endTime=stop, limit=PAGE)
    with wallet._private_capture(name) as output:
        try:
            spot = reader.read(SPOT, dict(parameters, symbol=base+"USDT"))
            if binding(wallet.ROOT)[2] != original:
                raise ValueError("ACCOUNT_SPOT_SELECTED_CHANGED")
            convert = reader.read(CONVERT, parameters)
            if binding(wallet.ROOT)[2] != original:
                raise ValueError("ACCOUNT_SPOT_SELECTED_CHANGED")
            if [item["endpoint"] for item in reader.sources] != [SPOT, CONVERT]:
                raise ValueError("ACCOUNT_SPOT_SOURCE_ROUTE")
            if any(item["bytes"] > flow.RAW_LIMIT for item in reader.sources):
                raise ValueError("ACCOUNT_SPOT_SOURCE_SIZE")
            receipt["status"] = _fit(base, start, stop, spot=spot, convert=convert,
                                     expected={base: -first["quantity"], "USDT": last["quantity"]})
        finally:
            sources = [item if item["bytes"] <= flow.RAW_LIMIT else wallet._source_pin(item)
                       for item in reader.sources]
            private = dict(receipt, query_symbol=base+"USDT", sources=sources)
            raw = (json.dumps(private, sort_keys=True) + "\n").encode()
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
    return dict(receipt, source_pins=[wallet._source_pin(item) for item in reader.sources],
                private_original=dict(path=str(wallet.PRIVATE_ROOT / name),
                                      bytes=len(raw), sha256=sha256(raw).hexdigest()))


def main():
    try:
        result = collect(*sys.argv[1:])
    except (ReadError, ValueError, TypeError, KeyError, OSError, sqlite3.Error) as exc:
        reason = str(exc)
        if not re.fullmatch(r"ACCOUNT_(SPOT|REPORT|FLOW)_[A-Z0-9_]{1,100}|live_read_[a-z0-9_]{1,100}", reason):
            reason = type(exc).__name__
        print(json.dumps(dict(status="UNKNOWN", reason=reason)))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
