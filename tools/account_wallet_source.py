"""Read the wallet view returned by Binance using the existing account binding."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re
import runpy
import stat
import sys
import time

ROOT = Path("/opt/quant-fabric")
WALLET_BALANCE = "/sapi/v1/asset/wallet/balance"
ACCOUNT_SNAPSHOT = "/sapi/v1/accountSnapshot"
DAY_MS = 86_400_000
FUTURES_ACCOUNT = "/fapi/v3/account"
FUTURES_WALLET = "USDⓈ-M Futures"
QUOTE_ASSET = "USDT"
PRIVATE_ROOT = Path("/var/lib/quant-fabric-r51-engineering")
DETAIL_WINDOW_NS = 5_000_000_000


def _asset_detail_reader(base):
    class WalletDetailReads(base):
        _routes = {
            FUTURES_ACCOUNT: base._routes[FUTURES_ACCOUNT],
            WALLET_BALANCE: (base._routes[WALLET_BALANCE][0], frozenset({"quoteAsset", "needBalanceDetail"})),
        }

        def read(self, path, params=None):
            count = len(self.sources)
            sent = time.monotonic_ns()
            try:
                return super().read(path, params)
            finally:
                received = time.monotonic_ns()
                for source in self.sources[count:]:
                    source.update(request_parameters=dict(params or {}),
                                  monotonic_sent_ns=sent, monotonic_received_ns=received)

    return WalletDetailReads


def _wallet_amount(value):
    if type(value) is not str:
        raise ValueError("ACCOUNT_REPORT_WALLET_AMOUNT")
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ValueError("ACCOUNT_REPORT_WALLET_AMOUNT") from None
    if (not amount.is_finite() or amount.copy_abs() >= Decimal("1e20")
            or amount.as_tuple().exponent < -18):
        raise ValueError("ACCOUNT_REPORT_WALLET_AMOUNT")
    return amount


def _reader_for(selected, *, reader_type=None, asset_detail=False):
    path = ROOT / "06_services/research-executor-v1/readonly-tools/claude_field_exchange_counts.py"
    binding = runpy.run_path(str(path))["_binding"]
    _, scope, original = binding(ROOT)
    if selected != scope["package_sha256"]:
        raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")

    # Use this immutable read-only bundle. The live release supplies identity
    # through the existing Root helper, never Python imports for the wallet GET.
    executor = Path(__file__).resolve().parents[1] / "executor"
    for module, filename in (("executor", "__init__.py"),
                             ("executor.live_credentials_v1", "live_credentials_v1.py"),
                             ("executor.live_venue_v1", "live_venue_v1.py")):
        spec = find_spec(module)
        if spec is None or not spec.origin or Path(spec.origin).resolve() != executor / filename:
            raise ValueError("ACCOUNT_REPORT_WALLET_READER_SOURCE")

    from executor.live_venue_v1 import BinanceReads
    if asset_detail:
        reader_type = _asset_detail_reader(BinanceReads)
    pin = hashlib.sha256((executor / "live_venue_v1.py").read_bytes()).hexdigest()
    reader = (reader_type or BinanceReads)(scope["credentials_file"], credential_identity=scope["credentials_identity"])
    return reader, scope, binding, original, pin


def _source_pin(source):
    return {key: source[key] for key in ("endpoint", "received_at", "bytes", "sha256")}


def _usdt_account_amounts(account):
    fields = ("walletBalance", "unrealizedProfit", "marginBalance")
    assets = {}
    for row in account["assets"]:
        asset = row["asset"]
        if type(asset) is not str or asset in assets:
            raise ValueError("ACCOUNT_REPORT_WALLET_ASSET")
        assets[asset] = tuple(_wallet_amount(row[field]) for field in fields)
    if QUOTE_ASSET not in assets or any(any(amounts) for asset, amounts in assets.items() if asset != QUOTE_ASSET):
        return None
    wallet, unrealized, margin = assets[QUOTE_ASSET]
    with localcontext() as context:
        context.prec = 64
        if wallet + unrealized != margin:
            return None
    return wallet, unrealized, margin


def _compare_usdm(wallets, before, after, sources):
    """Classify one observation; this does not infer the exchange's pricing formula."""
    pins = [_source_pin(source) for source in sources]
    times = [datetime.fromisoformat(pin["received_at"].replace("Z", "+00:00")) for pin in pins]
    result = dict(status="UNKNOWN", quote_asset=QUOTE_ASSET, source_pins=pins)
    if (any(at.utcoffset() is None for at in times) or not times[0] <= times[1] <= times[2]
            or times[2] - times[0] > timedelta(seconds=5)):
        return dict(result, reason="ACCOUNT_REPORT_WALLET_SAMPLE_WINDOW")

    opening, closing = _usdt_account_amounts(before), _usdt_account_amounts(after)
    if opening is None or closing is None:
        return dict(result, reason="ACCOUNT_REPORT_WALLET_USDT_SCOPE_UNPROVEN")
    fields = ("collateral", "unrealized", "marked_margin")
    result["usdm_usdt_samples"] = [dict(zip(fields, map(str, values))) for values in (opening, closing)]
    if opening != closing:
        return dict(result, reason="ACCOUNT_REPORT_WALLET_SAMPLE_MOVED")
    row = wallets.get(FUTURES_WALLET)
    if row is None or row["active"] is not True:
        return dict(result, reason="ACCOUNT_REPORT_WALLET_USDM_ROW")

    collateral, unrealized, margin = opening
    if not unrealized:
        return dict(result, reason="ACCOUNT_REPORT_WALLET_BASIS_INDETERMINATE")
    balance = _wallet_amount(row["balance"])
    basis = {collateral: "WALLET_COLLATERAL_MATCH", margin: "MARKED_MARGIN_MATCH"}.get(balance)
    if basis is None:
        return dict(result, reason="ACCOUNT_REPORT_WALLET_BASIS_NO_MATCH")
    return dict(result, status="READ", basis=basis)


def _wallet_rows(rows):
    if type(rows) is not list or not rows:
        raise ValueError("ACCOUNT_REPORT_WALLET_RESPONSE")
    wallets = {}
    names = set()
    with localcontext() as context:
        context.prec = 64
        total = Decimal(0)
        for row in rows:
            name, active = row["walletName"], row["activate"]
            if (type(name) is not str or not name.strip() or name != name.strip()
                    or not name.isprintable() or type(active) is not bool):
                raise ValueError("ACCOUNT_REPORT_WALLET_ROW")
            folded = name.casefold()
            if folded in names:
                raise ValueError("ACCOUNT_REPORT_WALLET_DUPLICATE")
            names.add(folded)
            balance = _wallet_amount(row["balance"])
            wallets[name] = dict(active=active, balance=format(balance, "f"))
            total += balance

    return wallets, total


def collect(selected, *, compare_usdm=False):
    reader, scope, binding, original, reader_pin = _reader_for(selected)
    before = reader.read(FUTURES_ACCOUNT) if compare_usdm else None
    rows = reader.read(WALLET_BALANCE, {"quoteAsset": QUOTE_ASSET})
    after = reader.read(FUTURES_ACCOUNT) if compare_usdm else None
    expected = ([FUTURES_ACCOUNT, WALLET_BALANCE, FUTURES_ACCOUNT] if compare_usdm else [WALLET_BALANCE])
    if [source.get("endpoint") for source in reader.sources] != expected:
        raise ValueError("ACCOUNT_REPORT_WALLET_SOURCE_PIN")
    wallets, total = _wallet_rows(rows)

    if binding(ROOT)[2] != original:
        raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
    result = {
        "schema": "qf.report-wallet-observation.v1",
        "status": "READ",
        "coverage": "VENUE_RETURNED_WALLETS",
        "valuation": "VENUE_REPORTED_WALLET_BALANCE",
        "requested_quote_asset": QUOTE_ASSET,
        "wallets": wallets,
        "reported_wallet_rows_sum": format(total, "f"),
        "run_id": scope["run_id"],
        "selected_package_sha256": selected,
        "reader_module_sha256": reader_pin,
        "binding_record_sha256": hashlib.sha256(original.encode()).hexdigest()
        if type(original) is str else None,
        "source_pin": _source_pin(reader.sources[1 if compare_usdm else 0]),
    }
    if compare_usdm:
        result["usdm_basis_observation"] = _compare_usdm(wallets, before, after, reader.sources)
    return result


def _detail_basis(wallets, opening, closing, sources):
    # Only the detailed path has request bounds. The slow first GET is part
    # of the sample window even if the three response timestamps are close.
    intervals = [item[k] for item in sources
                 for k in ("monotonic_sent_ns", "monotonic_received_ns")]
    if (intervals != sorted(intervals) or intervals[-1] - intervals[0] > DETAIL_WINDOW_NS):
        return {"status": "UNKNOWN", "reason": "ACCOUNT_REPORT_WALLET_DETAIL_SAMPLE_WINDOW"}
    return _compare_usdm(wallets, opening, closing, sources)


def _asset_row_counts(rows):
    counts = {}
    for row in rows:
        assets = row.get("assetBalances")
        if type(assets) is list and all(type(item) is dict and type(item.get("asset")) is str
                                        and item["asset"].strip() for item in assets):
            unique = {item["asset"] for item in assets}
            counts[row["walletName"]] = len(assets) if len(unique) == len(assets) else None
        else:
            counts[row["walletName"]] = None
    return counts


@contextmanager
def _private_capture(name):
    directory = os.open(PRIVATE_ROOT, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        if os.geteuid() != 0 or info.st_uid != 0 or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError("ACCOUNT_REPORT_WALLET_DETAIL_DIRECTORY")
        try:
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=directory)
        except FileExistsError:
            raise ValueError("ACCOUNT_REPORT_WALLET_DETAIL_EXISTS") from None
        with os.fdopen(fd, "wb") as output:
            os.fsync(directory)
            yield output
    finally:
        os.close(directory)


def collect_detail(selected):
    """Get one paired asset-detail observation and publish only its coverage."""
    if re.fullmatch(r"[a-f0-9]{64}", selected) is None:
        raise ValueError("ACCOUNT_REPORT_WALLET_DETAIL_SELECTION")
    reader, scope, binding, original, reader_pin = _reader_for(selected, asset_detail=True)
    minute = int(time.time()) // 60
    name = f"account-wallet-detail-{selected}.json"
    with _private_capture(name) as output:
        status = "UNKNOWN"
        try:
            opening = reader.read(FUTURES_ACCOUNT)
            rows = reader.read(WALLET_BALANCE, {"quoteAsset": QUOTE_ASSET, "needBalanceDetail": "true"})
            closing = reader.read(FUTURES_ACCOUNT)
            if [item["endpoint"] for item in reader.sources] != [FUTURES_ACCOUNT, WALLET_BALANCE, FUTURES_ACCOUNT]:
                raise ValueError("ACCOUNT_REPORT_WALLET_SOURCE_PIN")
            wallets, _ = _wallet_rows(rows)
            counts = _asset_row_counts(rows)
            pair = _detail_basis(wallets, opening, closing, reader.sources)
            if binding(ROOT)[2] != original:
                raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
            status = "OBSERVED"
        finally:
            receipt = {
                "schema": "qf.account-wallet-asset-detail.v1", "status": status,
                "run_id": scope["run_id"], "selected_package_sha256": selected,
                "binding_record_sha256": hashlib.sha256(original.encode()).hexdigest(),
                "reader_module_sha256": reader_pin, "utc_minute": minute,
                "requested_quote_asset": QUOTE_ASSET, "sources": reader.sources,
            }
            raw = (json.dumps(receipt, sort_keys=True) + "\n").encode()
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())

    return {
        k: receipt[k] for k in ("status", "run_id", "selected_package_sha256", "binding_record_sha256",
                                "reader_module_sha256", "utc_minute", "requested_quote_asset")
    } | {
        "asset_rows_by_wallet": counts,
        "asset_detail_scope": "ROW_IDENTITY_ONLY",
        "source_pins": [{k: item[k] for k in ("endpoint", "received_at", "request_parameters")}
                        for item in reader.sources],
        "usdm_basis": {k: pair[k] for k in ("status", "basis", "reason") if k in pair},
        "whole_account_valuation": "UNKNOWN",
        "private_original": {"path": str(PRIVATE_ROOT / name), "bytes": len(raw),
                             "sha256": hashlib.sha256(raw).hexdigest()},
    }


def _spot_history_days(body, start, end):
    if type(body) is not dict or type(body.get("code")) is not int or body["code"] != 200:
        raise ValueError("ACCOUNT_REPORT_SPOT_SNAPSHOT_ENVELOPE")
    rows = body.get("snapshotVos")
    if type(rows) is not list or len(rows) > 30:
        raise ValueError("ACCOUNT_REPORT_SPOT_SNAPSHOT_ROWS")
    days = set()
    for row in rows:
        if (type(row) is not dict or type(row.get("type")) is not str or row["type"].lower() != "spot"
                or type(row.get("updateTime")) is not int or not start <= row["updateTime"] < end
                or type(row.get("data")) is not dict):
            raise ValueError("ACCOUNT_REPORT_SPOT_SNAPSHOT_ROW")
        day = row["updateTime"] // DAY_MS
        if day in days or _wallet_amount(row["data"].get("totalAssetOfBtc")) < 0:
            raise ValueError("ACCOUNT_REPORT_SPOT_SNAPSHOT_DUPLICATE_OR_VALUE")
        days.add(day)
    return days


def collect_spot_history(selected, start, end):
    """Capture one historical SPOT page with its account and range binding."""
    today = int(time.time() * 1000) // DAY_MS * DAY_MS
    if (re.fullmatch(r"[a-f0-9]{64}", selected) is None
            or type(start) is not int or type(end) is not int
            or start % DAY_MS or end % DAY_MS
            or not today - 29 * DAY_MS <= start < end <= today):
        raise ValueError("ACCOUNT_REPORT_SPOT_SNAPSHOT_WINDOW")

    from executor.live_venue_v1 import BinanceReads, SAPI

    class SpotHistoryReads(BinanceReads):
        _routes = {ACCOUNT_SNAPSHOT: (SAPI, frozenset({"type", "startTime", "endTime", "limit"}))}

    # Store the half-open UTC day range and pin the last millisecond sent.
    request = dict(type="SPOT", startTime=start, endTime=end - 1, limit=30)
    reader, scope, binding, original, reader_pin = _reader_for(selected, reader_type=SpotHistoryReads)
    name = f"account-spot-snapshot-{start}-{end}.json"
    with _private_capture(name) as output:
        status = "UNKNOWN"
        try:
            body = reader.read(ACCOUNT_SNAPSHOT, request)
            if len(reader.sources) != 1 or reader.sources[0]["endpoint"] != ACCOUNT_SNAPSHOT:
                raise ValueError("ACCOUNT_REPORT_SPOT_SNAPSHOT_SOURCE")
            days = _spot_history_days(body, start, end)
            if binding(ROOT)[2] != original:
                raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
            status = "OBSERVED" if days else "NO_ROWS"
        finally:
            receipt = dict(schema="qf.account-spot-daily-snapshot.v1", status=status,
                           run_id=scope["run_id"], selected_package_sha256=selected,
                           binding_record_sha256=hashlib.sha256(original.encode()).hexdigest(),
                           reader_module_sha256=reader_pin, request=request, sources=reader.sources)
            encoded = (json.dumps(receipt, sort_keys=True) + "\n").encode()
            output.write(encoded)
            output.flush()
            os.fsync(output.fileno())

    def date(day):
        return datetime.fromtimestamp(day * DAY_MS / 1000, timezone.utc).date().isoformat()

    expected = set(range(start // DAY_MS, end // DAY_MS))
    return dict(status=status, run_id=scope["run_id"], scope="HISTORICAL_SPOT_ONLY",
                valuation_quote_asset="BTC", covered_utc_days=[date(day) for day in sorted(days)],
                missing_utc_days=[date(day) for day in sorted(expected - days)],
                source_pin=_source_pin(reader.sources[0]), whole_account_valuation="UNKNOWN",
                private_original=dict(path=str(PRIVATE_ROOT / name), bytes=len(encoded),
                                      sha256=hashlib.sha256(encoded).hexdigest()))


def main():
    try:
        args = sys.argv[1:]
        if len(args) == 2 and args[0] == "--compare-usdm":
            reply = collect(args[1], compare_usdm=True)
        elif len(args) == 2 and args[0] == "--asset-detail":
            reply = collect_detail(args[1])
        elif len(args) == 4 and args[0] == "--spot-history":
            reply = collect_spot_history(args[1], int(args[2]), int(args[3]))
        else:
            selected, = args
            reply = collect(selected)
    except Exception as error:
        reason = str(error)
        if not re.fullmatch(r"ACCOUNT_REPORT_[A-Z0-9_]{1,100}|live_read_[a-z0-9_]{1,100}", reason):
            reason = type(error).__name__
        print(json.dumps({"status": "UNKNOWN", "reason": reason}, sort_keys=True))
        return 2
    print(json.dumps(reply, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
