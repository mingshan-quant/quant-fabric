"""Read the wallet view returned by Binance using the existing account binding."""
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
from importlib.util import find_spec
import json
from pathlib import Path
import re
import runpy
import sys

ROOT = Path("/opt/quant-fabric")
WALLET_BALANCE = "/sapi/v1/asset/wallet/balance"
FUTURES_ACCOUNT = "/fapi/v3/account"
FUTURES_WALLET = "USDⓈ-M Futures"
QUOTE_ASSET = "USDT"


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


def _reader_for(selected, *, reader_type=None):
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


def collect(selected, *, compare_usdm=False):
    reader, scope, binding, original, reader_pin = _reader_for(selected)
    before = reader.read(FUTURES_ACCOUNT) if compare_usdm else None
    rows = reader.read(WALLET_BALANCE, {"quoteAsset": QUOTE_ASSET})
    after = reader.read(FUTURES_ACCOUNT) if compare_usdm else None
    if type(rows) is not list or not rows:
        raise ValueError("ACCOUNT_REPORT_WALLET_RESPONSE")
    expected = ([FUTURES_ACCOUNT, WALLET_BALANCE, FUTURES_ACCOUNT] if compare_usdm else [WALLET_BALANCE])
    if [source.get("endpoint") for source in reader.sources] != expected:
        raise ValueError("ACCOUNT_REPORT_WALLET_SOURCE_PIN")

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


def main():
    try:
        args = sys.argv[1:]
        if len(args) == 2 and args[0] == "--compare-usdm":
            reply = collect(args[1], compare_usdm=True)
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
