"""One read-only observation of documented wallet and product exposures."""
from hashlib import sha256
import json
import re
import os

from executor.live_venue_v1 import BinanceReads, ReadError, SAPI
from tools import account_wallet_source as wallet

CROSS = "/sapi/v1/margin/account"
ISOLATED = "/sapi/v1/margin/isolated/account"
COIN = "/dapi/v1/account"
DAPI = "https://dapi.binance.com"
PRODUCTS = {CROSS: "Cross Margin", ISOLATED: "Isolated Margin", COIN: "COIN-M Futures"}
STOP_READ = {"live_read_http_401", "live_read_http_403", "live_read_http_418", "live_read_http_429",
             "live_read_network", "live_read_redirect"}
WALLET_PARAMS = {"quoteAsset": wallet.QUOTE_ASSET, "needBalanceDetail": "true"}


class ProductReads(wallet._asset_detail_reader(BinanceReads)):
    _routes = {
        wallet.FUTURES_ACCOUNT: BinanceReads._routes[wallet.FUTURES_ACCOUNT],
        wallet.WALLET_BALANCE: (SAPI, frozenset(WALLET_PARAMS)),
        CROSS: (SAPI, frozenset()),
        ISOLATED: (SAPI, frozenset()),
        COIN: (DAPI, frozenset()),
    }


def _unique(rows, identity):
    if type(rows) is not list:
        raise ValueError("ACCOUNT_REPORT_PRODUCT_SCHEMA")
    keys = [tuple(row[k] for k in identity) for row in rows]
    if any(type(part) is not str or not part for key in keys for part in key) or len(set(keys)) != len(keys):
        raise ValueError("ACCOUNT_REPORT_PRODUCT_IDENTITY")
    return rows


def _margin(data, route):
    if route == CROSS:
        rows = _unique(data["userAssets"], ("asset",))
    else:
        markets = _unique(data["assets"], ("symbol",))
        rows = [market[leg] for market in markets for leg in ("baseAsset", "quoteAsset")]
        if any(type(row["asset"]) is not str or not row["asset"] for row in rows):
            raise ValueError("ACCOUNT_REPORT_PRODUCT_IDENTITY")
    amounts = [[wallet._wallet_amount(row[key]) for key in ("borrowed", "interest", "free", "locked", "netAsset")]
               for row in rows]
    totals = [wallet._wallet_amount(data[key]) for key in ("totalLiabilityOfBtc", "totalAssetOfBtc", "totalNetAssetOfBtc")]
    supplemental = [wallet._wallet_amount(row["totalAsset"]) for row in rows] if route == ISOLATED else []
    if "TotalCollateralValueInUSDT" in data:
        supplemental.append(wallet._wallet_amount(data["TotalCollateralValueInUSDT"]))
    if any(value < 0 for row in amounts for value in row[:4]) or any(value < 0 for value in totals[:2] + supplemental):
        raise ValueError("ACCOUNT_REPORT_PRODUCT_AMOUNT_SIGN")
    if route == CROSS and not rows:
        return {"status": "UNKNOWN", "reason": "ACCOUNT_REPORT_PRODUCT_NO_ROWS"}
    return dict(
        status="READ", asset_rows=len(rows),
        basis="ROW_LEVEL" if rows else "NO_ISOLATED_PAIRS_REPORTED",
        liability="NONZERO_REPORTED" if totals[0] or any(row[0] or row[1] for row in amounts) else "ZERO_REPORTED",
        exposure="NONZERO_REPORTED" if any(totals + supplemental) or any(any(row) for row in amounts) else "ZERO_REPORTED",
    )


def _coin(data):
    assets = _unique(data["assets"], ("asset",))
    positions = _unique(data["positions"], ("symbol", "positionSide"))
    margin_fields = ("initialMargin", "openOrderInitialMargin", "positionInitialMargin", "maintMargin")
    asset_fields = ("walletBalance", "unrealizedProfit", "marginBalance", *margin_fields)
    pos_fields = ("positionAmt", "notionalValue", "isolatedWallet", "unrealizedProfit", *margin_fields)
    balance_or_margin = [wallet._wallet_amount(row[key]) for row in assets for key in asset_fields]
    position_or_order = [wallet._wallet_amount(row[key]) for row in positions for key in pos_fields]
    if not assets:
        return {"status": "UNKNOWN", "reason": "ACCOUNT_REPORT_PRODUCT_NO_ROWS"}
    return dict(status="READ", asset_rows=len(assets), position_rows=len(positions),
                basis="ROW_LEVEL",
                liability="DERIVATIVE_ACCOUNT_EXPOSURE_ONLY",
                exposure="NONZERO_REPORTED" if any(balance_or_margin + position_or_order) else "ZERO_REPORTED")


def _product_report(route, data):
    if type(data) is not dict or "code" in data:
        return {"status": "UNKNOWN", "reason": "ACCOUNT_REPORT_PRODUCT_SCHEMA"}
    try:
        return _coin(data) if route == COIN else _margin(data, route)
    except (ValueError, KeyError, TypeError, AttributeError):
        return {"status": "UNKNOWN", "reason": "ACCOUNT_REPORT_PRODUCT_SCHEMA"}


def _observe(reader):
    steps = [
        ("usdm_before", wallet.FUTURES_ACCOUNT, {}),
        ("wallet", wallet.WALLET_BALANCE, WALLET_PARAMS),
        *((name, route, {}) for route, name in PRODUCTS.items()),
        ("usdm_after", wallet.FUTURES_ACCOUNT, {}),
    ]
    seen, replies, results = [], {}, {}
    stopped = False
    for name, route, params in steps:
        if stopped:
            results[name] = {"status": "NOT_REQUESTED"}
            continue
        seen.append(route)
        pre = len(reader.sources)
        try:
            data = reader.read(route, params)
        except ReadError as exc:
            reason = str(exc)
            results[name] = {"status": "UNKNOWN", "reason": reason}
            if exc.venue_code is not None:
                results[name]["venue_code"] = exc.venue_code
            stopped = reason in STOP_READ
            continue
        if len(reader.sources) != pre + 1 or reader.sources[-1]["endpoint"] != route:
            raise ValueError("ACCOUNT_REPORT_PRODUCT_SOURCE_PIN")
        replies[name] = data
        results[name] = _product_report(route, data) if route in PRODUCTS else {"status": "READ"}
    return seen, replies, results


def collect(selected):
    if re.fullmatch(r"[a-f0-9]{64}", selected) is None:
        raise ValueError("ACCOUNT_REPORT_PRODUCT_SELECTION")
    reader, scope, binding, original, reader_pin = wallet._reader_for(selected, reader_type=ProductReads)
    if type(original) is not str:
        raise ValueError("ACCOUNT_REPORT_PRODUCT_BINDING")
    name = f"account-product-scope-{selected}.json"
    status = "UNKNOWN"
    with wallet._private_capture(name) as output:
        try:
            requests, replies, products = _observe(reader)
            if binding(wallet.ROOT)[2] != original:
                raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
            wallets, _ = wallet._wallet_rows(replies["wallet"]) if "wallet" in replies else ({}, None)
            counts = wallet._asset_row_counts(replies.get("wallet", []))
            active_other = sorted(label for label in PRODUCTS.values() if wallets.get(label, {}).get("active") is True)
            complete = len(reader.sources) == 6 and all(row["status"] == "READ" for row in products.values())
            if complete:
                bracket = wallet._detail_basis(
                    wallets, replies["usdm_before"], replies["usdm_after"],
                    [reader.sources[0], reader.sources[1], reader.sources[-1]],
                )
                times = [row[key] for row in reader.sources
                         for key in ("monotonic_sent_ns", "monotonic_received_ns")]
                span = times[-1] - times[0]
                if (times != sorted(times) or span > wallet.DETAIL_WINDOW_NS or
                        bracket.get("reason") in {
                            "ACCOUNT_REPORT_WALLET_SAMPLE_WINDOW",
                            "ACCOUNT_REPORT_WALLET_SAMPLE_MOVED",
                        }):
                    complete = False
            else:
                bracket, span = {"status": "UNKNOWN", "reason": "ACCOUNT_REPORT_PRODUCT_WINDOW"}, None
            status = "OBSERVED" if complete else "PARTIAL"
        finally:
            receipt = {
                "schema": "qf.account-product-scope.v1", "status": status,
                "run_id": scope["run_id"], "selected_package_sha256": selected,
                "binding_record_sha256": sha256(original.encode()).hexdigest(),
                "reader_module_sha256": reader_pin, "sources": reader.sources,
            }
            raw = (json.dumps(receipt, sort_keys=True) + "\n").encode()
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
    return {k: v for k, v in receipt.items() if k != "sources"} | {
        "signed_get_attempts": len(requests),
        "scope": "CLIENT_BOUNDED_NON_ATOMIC_ACCOUNT_PRODUCT_OBSERVATION",
        "products": {label: products[label] for label in PRODUCTS.values()},
        "active_observed_products": active_other,
        "asset_rows_by_wallet": counts, "monotonic_span_ns": span,
        "source_pins": [{k: value[k] for k in ("endpoint", "received_at", "request_parameters")}
                        for value in reader.sources],
        "usdm_basis": {k: bracket[k] for k in ("status", "basis", "reason") if k in bracket},
        "whole_account_valuation": "UNKNOWN",
        "private_original": {"path": str(wallet.PRIVATE_ROOT / name), "bytes": len(raw),
                             "sha256": sha256(raw).hexdigest()},
    }


def main(argv):
    try:
        option, selected = argv
        if option != "--product-scope":
            raise ValueError("ACCOUNT_REPORT_PRODUCT_USAGE")
        result = collect(selected)
    except Exception as error:
        reason = str(error)
        if not re.fullmatch(r"ACCOUNT_REPORT_[A-Z0-9_]{1,100}|live_read_[a-z0-9_]{1,100}", reason):
            reason = type(error).__name__
        print(json.dumps({"status": "UNKNOWN", "reason": reason}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0
