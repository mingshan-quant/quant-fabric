"""One read-only observation of documented wallet and product exposures."""
from hashlib import sha256
import json
import re
import os
from types import SimpleNamespace
from urllib.request import Request

from executor.live_venue_v1 import BinanceReads, ReadError, SAPI
from tools import account_wallet_source as wallet

CROSS = "/sapi/v1/margin/account"
ISOLATED = "/sapi/v1/margin/isolated/account"
COIN = "/dapi/v1/account"
DAPI = "https://dapi.binance.com"
EARN_ACCOUNT = "/sapi/v1/simple-earn/account"
EARN_FLEXIBLE = "/sapi/v1/simple-earn/flexible/position"
EARN_LOCKED = "/sapi/v1/simple-earn/locked/position"
ONCHAIN_ACCOUNT = "/sapi/v1/onchain-yields/account"
ONCHAIN_LOCKED = "/sapi/v1/onchain-yields/locked/position"
ONCHAIN_LOCKED_STATES = {"HOLDING", "REDEEMING", "RENEWING", "NEW_TRANSFERRING"}
ETH_STAKING_ACCOUNT = "/sapi/v2/eth-staking/account"
SOL_STAKING_ACCOUNT = "/sapi/v1/sol-staking/account"
EARN_PAGE = {"current": 1, "size": 100}
EARN_FIELDS = ("totalAmountInBTC", "totalAmountInUSDT",
               "totalFlexibleAmountInBTC", "totalFlexibleAmountInUSDT",
               "totalLockedInBTC", "totalLockedInUSDT")
DUAL_ACCOUNT = "/sapi/v1/dci/product/accounts"
DUAL_POSITIONS = "/sapi/v1/dci/product/positions"
DUAL_PAGE = {"pageIndex": 1, "pageSize": 100}
DUAL_ONGOING = {"PENDING", "PURCHASE_SUCCESS", "SETTLING", "REFUNDING"}
DUAL_FINISHED = {"SETTLED", "PURCHASE_FAIL", "REFUND_SUCCESS"}
FUNDING_QUERY = "/sapi/v1/asset/get-funding-asset"
FUNDING_WALLET = "Funding"
FUNDING_ASSET_FIELDS = ("free", "locked", "freeze", "withdrawing")
FUNDING_SIGNED_FORM = re.compile(r"timestamp=[0-9]{13}&recvWindow=5000&signature=[a-f0-9]{64}")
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


class EarnReads(wallet._asset_detail_reader(BinanceReads)):
    _routes = {
        EARN_ACCOUNT: (SAPI, frozenset()),
        EARN_FLEXIBLE: (SAPI, frozenset(EARN_PAGE)),
        EARN_LOCKED: (SAPI, frozenset(EARN_PAGE)),
    }


class DualInvestmentReads(wallet._asset_detail_reader(BinanceReads)):
    _routes = {
        DUAL_ACCOUNT: (SAPI, frozenset()),
        DUAL_POSITIONS: (SAPI, frozenset(DUAL_PAGE)),
    }


class OnchainYieldsReads(wallet._asset_detail_reader(BinanceReads)):
    _routes = {
        ONCHAIN_ACCOUNT: (SAPI, frozenset()),
        ONCHAIN_LOCKED: (SAPI, frozenset(EARN_PAGE)),
    }


class StakingReads(wallet._asset_detail_reader(BinanceReads)):
    _routes = {
        ETH_STAKING_ACCOUNT: (SAPI, frozenset()),
        SOL_STAKING_ACCOUNT: (SAPI, frozenset()),
    }


class FundingReads(wallet._asset_detail_reader(BinanceReads)):
    _routes = {
        wallet.WALLET_BALANCE: (SAPI, frozenset(WALLET_PARAMS)),
        FUNDING_QUERY: (SAPI, frozenset()),
    }

    def __init__(self, credentials_file, **options):
        super().__init__(credentials_file, **options)
        original_opener = self.opener

        def open_query(request, timeout):
            url, _, signature_form = request.full_url.partition("?")
            if url == SAPI + FUNDING_QUERY:
                if request.method != "GET" or not FUNDING_SIGNED_FORM.fullmatch(signature_form):
                    raise ReadError("live_read_funding_form")
                # Binance documents POST for this one USER_DATA query. Move
                # the exact signed bytes to the form; the origin never varies.
                headers = dict(request.header_items())
                headers["Content-Type"] = "application/x-www-form-urlencoded"
                request = Request(url, data=signature_form.encode("ascii"), headers=headers, method="POST")
            return original_opener.open(request, timeout=timeout)

        self.opener = SimpleNamespace(open=open_query)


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


def _observe(reader, steps, report):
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
            stopped = reason in STOP_READ or exc.venue_code in {-2014, -2015, -1003}
            continue
        if len(reader.sources) != pre + 1 or reader.sources[-1]["endpoint"] != route:
            raise ValueError("ACCOUNT_REPORT_PRODUCT_SOURCE_PIN")
        replies[name] = data
        results[name] = report(route, data)
    return seen, replies, results


def collect(selected):
    if re.fullmatch(r"[a-f0-9]{64}", selected) is None:
        raise ValueError("ACCOUNT_REPORT_PRODUCT_SELECTION")
    reader, scope, binding, original, reader_pin = wallet._reader_for(selected, reader_type=ProductReads)
    if type(original) is not str:
        raise ValueError("ACCOUNT_REPORT_PRODUCT_BINDING")
    name = f"account-product-scope-{selected}.json"
    status = "UNKNOWN"
    steps = [
        ("usdm_before", wallet.FUTURES_ACCOUNT, {}),
        ("wallet", wallet.WALLET_BALANCE, WALLET_PARAMS),
        *((label, route, {}) for route, label in PRODUCTS.items()),
        ("usdm_after", wallet.FUTURES_ACCOUNT, {}),
    ]

    def report(route, data):
        return _product_report(route, data) if route in PRODUCTS else {"status": "READ"}

    with wallet._private_capture(name) as output:
        try:
            requests, replies, products = _observe(reader, steps, report)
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


def _earn_summary(data):
    totals = tuple(wallet._wallet_amount(data[key]) for key in EARN_FIELDS)
    if any(value < 0 for value in totals):
        raise ValueError("ACCOUNT_REPORT_EARN_NEGATIVE")
    return totals


def _earn_report(route, data):
    try:
        if type(data) is not dict or "code" in data:
            raise ValueError("ACCOUNT_REPORT_EARN_ENVELOPE")
        if route == EARN_ACCOUNT:
            totals = _earn_summary(data)
            return {"status": "READ", "exposure": "NONZERO_REPORTED" if any(totals) else "ZERO_REPORTED"}
        rows, total = data["rows"], data["total"]
        if type(rows) is not list or type(total) is not int or not 0 <= len(rows) <= total:
            raise ValueError("ACCOUNT_REPORT_EARN_PAGE")
        if total > len(rows) or len(rows) >= EARN_PAGE["size"]:
            return {"status": "PARTIAL", "reason": "ACCOUNT_REPORT_EARN_PAGE_INCOMPLETE"}
        if route == EARN_FLEXIBLE:
            _unique(rows, ("asset", "productId"))
            fields = ("totalAmount", "collateralAmount")
        else:
            identities = [row["positionId"] for row in rows]
            if (any(type(value) is not int or value <= 0 for value in identities)
                    or len(set(identities)) != len(rows)):
                raise ValueError("ACCOUNT_REPORT_EARN_IDENTITY")
            fields = ("amount", "redeemingAmt")
        amounts = []
        for row in rows:
            if type(row["asset"]) is not str or not row["asset"].strip():
                raise ValueError("ACCOUNT_REPORT_EARN_ASSET")
            amounts.append(wallet._wallet_amount(row[fields[0]]))
            if fields[1] in row:
                amounts.append(wallet._wallet_amount(row[fields[1]]))
        if any(value < 0 for value in amounts):
            raise ValueError("ACCOUNT_REPORT_EARN_NEGATIVE")
        return {"status": "READ", "position_rows": len(rows),
                "exposure": "NONZERO_REPORTED" if any(amounts) else "ZERO_REPORTED"}
    except (ValueError, KeyError, TypeError, AttributeError):
        return {"status": "UNKNOWN", "reason": "ACCOUNT_REPORT_EARN_SCHEMA"}


def collect_earn(selected):
    """Get the current Simple Earn bracket; never extrapolate to the entire Earn wallet."""
    if re.fullmatch(r"[a-f0-9]{64}", selected) is None:
        raise ValueError("ACCOUNT_REPORT_EARN_SELECTION")
    reader, scope, binding, original, reader_pin = wallet._reader_for(selected, reader_type=EarnReads)
    steps = (
        ("summary_before", EARN_ACCOUNT, {}),
        ("flexible", EARN_FLEXIBLE, EARN_PAGE),
        ("locked", EARN_LOCKED, EARN_PAGE),
        ("summary_after", EARN_ACCOUNT, {}),
    )
    name = f"account-simple-earn-scope-{selected}.json"
    status, span = "UNKNOWN", None
    with wallet._private_capture(name) as output:
        try:
            requests, replies, results = _observe(reader, steps, _earn_report)
            if binding(wallet.ROOT)[2] != original:
                raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
            reason = "ACCOUNT_REPORT_EARN_SOURCE_INCOMPLETE"
            if len(reader.sources) == len(steps) and all(row["status"] == "READ" for row in results.values()):
                times = [item[key] for item in reader.sources for key in ("monotonic_sent_ns", "monotonic_received_ns")]
                span = times[-1] - times[0]
                opening = _earn_summary(replies["summary_before"])
                sleeve_exposure = tuple(results[name]["exposure"] == "NONZERO_REPORTED"
                                        for name in ("flexible", "locked"))
                if times != sorted(times) or span > wallet.DETAIL_WINDOW_NS:
                    reason = "ACCOUNT_REPORT_EARN_WINDOW"
                elif opening != _earn_summary(replies["summary_after"]):
                    reason = "ACCOUNT_REPORT_EARN_SUMMARY_MOVED"
                elif (any(opening[:2]) != any(sleeve_exposure)
                      or (any(opening[2:4]), any(opening[4:])) != sleeve_exposure):
                    reason = "ACCOUNT_REPORT_EARN_SCOPE_DISAGREES"
                else:
                    reason = None
            status = "OBSERVED" if reason is None else "PARTIAL"
        finally:
            receipt = {
                "schema": "qf.account-simple-earn-scope.v1", "status": status,
                "run_id": scope["run_id"], "selected_package_sha256": selected,
                "binding_record_sha256": sha256(original.encode()).hexdigest(),
                "reader_module_sha256": reader_pin, "sources": reader.sources,
            }
            raw = (json.dumps(receipt, sort_keys=True) + "\n").encode()
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
    return {key: value for key, value in receipt.items() if key != "sources"} | {
        "scope": "CURRENT_SIMPLE_EARN_FLEXIBLE_AND_LOCKED_ONLY",
        "signed_get_attempts": len(requests), "reason": reason, "reads": results,
        "monotonic_span_ns": span, "whole_account_valuation": "UNKNOWN",
        "source_pins": [wallet._source_pin(source) for source in reader.sources],
        "private_original": {"path": str(wallet.PRIVATE_ROOT / name), "bytes": len(raw),
                             "sha256": sha256(raw).hexdigest()},
    }


def _funding_overview(data):
    wallets, _ = wallet._wallet_rows(data)
    item = wallets[FUNDING_WALLET]
    amount = wallet._wallet_amount(item["balance"])
    if item["active"] is not True or amount < 0:
        raise ValueError("ACCOUNT_REPORT_FUNDING_OVERVIEW")
    return amount


def _funding_report(route, data):
    try:
        if route == wallet.WALLET_BALANCE:
            return {"status": "READ", "overview_nonzero": bool(_funding_overview(data))}
        rows = _unique(data, ("asset",))
        amounts = [wallet._wallet_amount(row[key]) for row in rows for key in FUNDING_ASSET_FIELDS]
        if any(value < 0 for value in amounts):
            raise ValueError("ACCOUNT_REPORT_FUNDING_NEGATIVE")
        # These fields report different states of the same asset, so expose
        # only whether any balance was reported.
        return {"status": "READ", "asset_rows": len(rows), "direct_nonzero": any(amounts)}
    except (ValueError, KeyError, TypeError, AttributeError):
        return {"status": "UNKNOWN", "reason": "ACCOUNT_REPORT_FUNDING_SCHEMA"}


def collect_funding(selected):
    """Capture current Funding business assets within its own wallet bracket."""
    if re.fullmatch(r"[a-f0-9]{64}", selected) is None:
        raise ValueError("ACCOUNT_REPORT_FUNDING_SELECTION")
    reader, scope, binding, original, reader_pin = wallet._reader_for(selected, reader_type=FundingReads)
    if type(original) is not str or not original:
        raise ValueError("ACCOUNT_REPORT_FUNDING_BINDING")
    steps = (
        ("overview_before", wallet.WALLET_BALANCE, WALLET_PARAMS),
        ("funding_query", FUNDING_QUERY, {}),
        ("overview_after", wallet.WALLET_BALANCE, WALLET_PARAMS),
    )
    name = f"account-funding-scope-{selected}.json"
    status, span = "UNKNOWN", None
    with wallet._private_capture(name) as output:
        try:
            requests, replies, results = _observe(reader, steps, _funding_report)
            if binding(wallet.ROOT)[2] != original:
                raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
            reason = "ACCOUNT_REPORT_FUNDING_SOURCE_INCOMPLETE"
            if len(reader.sources) == len(steps) and all(row["status"] == "READ" for row in results.values()):
                times = [item[key] for item in reader.sources for key in ("monotonic_sent_ns", "monotonic_received_ns")]
                span = times[-1] - times[0]
                opening = _funding_overview(replies["overview_before"])
                if times != sorted(times) or span > wallet.DETAIL_WINDOW_NS:
                    reason = "ACCOUNT_REPORT_FUNDING_WINDOW"
                elif opening != _funding_overview(replies["overview_after"]):
                    reason = "ACCOUNT_REPORT_FUNDING_OVERVIEW_MOVED"
                elif bool(opening) != results["funding_query"]["direct_nonzero"]:
                    reason = "ACCOUNT_REPORT_FUNDING_SCOPE_DISAGREES"
                else:
                    reason = None
            status = "OBSERVED" if reason is None else "PARTIAL"
        finally:
            for source in reader.sources:
                source["http_method"] = "POST" if source["endpoint"] == FUNDING_QUERY else "GET"
            receipt = {
                "schema": "qf.account-funding-scope.v1", "status": status,
                "run_id": scope["run_id"], "selected_package_sha256": selected,
                "binding_record_sha256": sha256(original.encode()).hexdigest(),
                "reader_module_sha256": reader_pin, "sources": reader.sources,
            }
            raw = (json.dumps(receipt, sort_keys=True) + "\n").encode()
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
    return {key: value for key, value in receipt.items() if key != "sources"} | {
        "scope": "DOCUMENTED_FUNDING_BUSINESS_ASSETS_CURRENT_ONLY",
        "request_attempts": [{"endpoint": route, "http_method": "POST" if route == FUNDING_QUERY else "GET"}
                             for route in requests],
        "reason": reason, "reads": results, "monotonic_span_ns": span,
        "whole_account_valuation": "UNKNOWN",
        "source_pins": [wallet._source_pin(source) for source in reader.sources],
        "private_original": {"path": str(wallet.PRIVATE_ROOT / name), "bytes": len(raw),
                             "sha256": sha256(raw).hexdigest()},
    }


def _dual_totals(data):
    totals = tuple(wallet._wallet_amount(data[key]) for key in ("totalAmountInBTC", "totalAmountInUSDT"))
    if any(value < 0 for value in totals):
        raise ValueError("ACCOUNT_REPORT_DUAL_NEGATIVE")
    return totals


def _dual_report(route, data):
    try:
        if type(data) is not dict or "code" in data:
            raise ValueError("ACCOUNT_REPORT_DUAL_ENVELOPE")
        if route == DUAL_ACCOUNT:
            return {"status": "READ", "summary_nonzero": any(_dual_totals(data))}
        rows, total = data["list"], data["total"]
        if type(rows) is not list or type(total) is not int or not 0 <= len(rows) <= total:
            raise ValueError("ACCOUNT_REPORT_DUAL_PAGE")
        if len(rows) != total or len(rows) >= DUAL_PAGE["pageSize"]:
            return {"status": "PARTIAL", "reason": "ACCOUNT_REPORT_DUAL_PAGE_INCOMPLETE"}
        ongoing = 0
        for row in _unique(rows, ("id",)):
            state = row["purchaseStatus"]
            amount = wallet._wallet_amount(row["subscriptionAmount"])
            if state not in DUAL_ONGOING | DUAL_FINISHED or amount < 0 or (state in DUAL_ONGOING and not amount):
                raise ValueError("ACCOUNT_REPORT_DUAL_POSITION")
            ongoing += state in DUAL_ONGOING
        return {"status": "READ", "position_rows": total, "ongoing_rows": ongoing}
    except (ValueError, KeyError, TypeError, AttributeError):
        return {"status": "UNKNOWN", "reason": "ACCOUNT_REPORT_DUAL_SCHEMA"}


def collect_dual_investment(selected):
    """Capture one bounded Dual Investment observation on the selected account."""
    if re.fullmatch(r"[a-f0-9]{64}", selected) is None:
        raise ValueError("ACCOUNT_REPORT_DUAL_SELECTION")
    reader, scope, binding, original, reader_pin = wallet._reader_for(selected, reader_type=DualInvestmentReads)
    if type(original) is not str or not original:
        raise ValueError("ACCOUNT_REPORT_DUAL_BINDING")
    steps = (("summary_before", DUAL_ACCOUNT, {}), ("positions", DUAL_POSITIONS, DUAL_PAGE),
             ("summary_after", DUAL_ACCOUNT, {}))
    name = f"account-dual-investment-scope-{selected}.json"
    status, span = "UNKNOWN", None
    with wallet._private_capture(name) as output:
        try:
            requests, replies, results = _observe(reader, steps, _dual_report)
            if binding(wallet.ROOT)[2] != original:
                raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
            reason = "ACCOUNT_REPORT_DUAL_SOURCE_INCOMPLETE"
            if len(reader.sources) == len(steps) and all(row["status"] == "READ" for row in results.values()):
                times = [row[key] for row in reader.sources for key in ("monotonic_sent_ns", "monotonic_received_ns")]
                span = times[-1] - times[0]
                opening = _dual_totals(replies["summary_before"])
                if times != sorted(times) or span > wallet.DETAIL_WINDOW_NS:
                    reason = "ACCOUNT_REPORT_DUAL_WINDOW"
                elif opening != _dual_totals(replies["summary_after"]):
                    reason = "ACCOUNT_REPORT_DUAL_SUMMARY_MOVED"
                elif any(opening) != bool(results["positions"]["ongoing_rows"]):
                    reason = "ACCOUNT_REPORT_DUAL_SCOPE_DISAGREES"
                else:
                    reason = None
            status = "OBSERVED" if reason is None else "PARTIAL"
        finally:
            receipt = {
                "schema": "qf.account-dual-investment-scope.v1", "status": status,
                "run_id": scope["run_id"], "selected_package_sha256": selected,
                "binding_record_sha256": sha256(original.encode()).hexdigest(),
                "reader_module_sha256": reader_pin, "sources": reader.sources,
            }
            raw = (json.dumps(receipt, sort_keys=True) + "\n").encode()
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
    return {key: value for key, value in receipt.items() if key != "sources"} | {
        "scope": "CURRENT_DUAL_INVESTMENT_ONLY", "signed_get_attempts": len(requests),
        "reason": reason, "reads": results, "monotonic_span_ns": span,
        "whole_account_valuation": "UNKNOWN",
        "source_pins": [wallet._source_pin(source) for source in reader.sources],
        "private_original": {"path": str(wallet.PRIVATE_ROOT / name), "bytes": len(raw),
                             "sha256": sha256(raw).hexdigest()},
    }


def _onchain_report(route, data):
    try:
        if type(data) is not dict or "code" in data:
            raise ValueError("ACCOUNT_REPORT_ONCHAIN_ENVELOPE")
        if route == ONCHAIN_ACCOUNT:
            totals = _earn_summary(data)
            return {"status": "READ", "summary_nonzero": any(totals[:2]),
                    "flexible_nonzero": any(totals[2:4]), "locked_nonzero": any(totals[4:])}
        rows, total = data["rows"], data["total"]
        if type(rows) is not list or type(total) is not int or not 0 <= len(rows) <= total:
            raise ValueError("ACCOUNT_REPORT_ONCHAIN_PAGE")
        if total != len(rows) or len(rows) >= EARN_PAGE["size"]:
            return {"status": "PARTIAL", "reason": "ACCOUNT_REPORT_ONCHAIN_PAGE_INCOMPLETE"}
        for row in _unique(rows, ("positionId",)):
            if (type(row["asset"]) is not str or not row["asset"].strip()
                    or row["status"] not in ONCHAIN_LOCKED_STATES):
                raise ValueError("ACCOUNT_REPORT_ONCHAIN_POSITION")
            principal = wallet._wallet_amount(row["amount"])
            redeeming = wallet._wallet_amount(row.get("redeemingAmt", "0"))
            if min(principal, redeeming) < 0 or not (principal or redeeming):
                raise ValueError("ACCOUNT_REPORT_ONCHAIN_POSITION_AMOUNT")
        return {"status": "READ", "locked_rows": total}
    except (ValueError, KeyError, TypeError, AttributeError):
        return {"status": "UNKNOWN", "reason": "ACCOUNT_REPORT_ONCHAIN_SCHEMA"}


def _onchain_status(reader, steps, replies, results):
    if len(reader.sources) != len(steps) or any(row["status"] != "READ" for row in results.values()):
        return "ACCOUNT_REPORT_ONCHAIN_SOURCE_INCOMPLETE", None
    times = [item[key] for item in reader.sources for key in ("monotonic_sent_ns", "monotonic_received_ns")]
    span = times[-1] - times[0]
    if times != sorted(times) or span > wallet.DETAIL_WINDOW_NS:
        return "ACCOUNT_REPORT_ONCHAIN_WINDOW", span
    if _earn_summary(replies["summary_before"]) != _earn_summary(replies["summary_after"]):
        return "ACCOUNT_REPORT_ONCHAIN_SUMMARY_MOVED", span
    summary = results["summary_before"]
    if (summary["locked_nonzero"] != bool(results["locked"]["locked_rows"])
            or summary["summary_nonzero"] != (summary["flexible_nonzero"] or summary["locked_nonzero"])):
        return "ACCOUNT_REPORT_ONCHAIN_SCOPE_DISAGREES", span
    if summary["flexible_nonzero"]:
        return "ACCOUNT_REPORT_ONCHAIN_FLEXIBLE_DETAIL_UNOBSERVED", span
    return None, span


def collect_onchain_yields(selected):
    """Observe the On-chain Yields account and its documented locked positions."""
    if re.fullmatch(r"[a-f0-9]{64}", selected) is None:
        raise ValueError("ACCOUNT_REPORT_ONCHAIN_SELECTION")
    reader, scope, binding, original, reader_pin = wallet._reader_for(selected, reader_type=OnchainYieldsReads)
    if type(original) is not str or not original:
        raise ValueError("ACCOUNT_REPORT_ONCHAIN_BINDING")
    steps = (("summary_before", ONCHAIN_ACCOUNT, {}), ("locked", ONCHAIN_LOCKED, EARN_PAGE),
             ("summary_after", ONCHAIN_ACCOUNT, {}))
    name = f"account-onchain-yields-scope-{selected}.json"
    status = "UNKNOWN"
    with wallet._private_capture(name) as output:
        try:
            requests, replies, results = _observe(reader, steps, _onchain_report)
            if binding(wallet.ROOT)[2] != original:
                raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
            reason, span = _onchain_status(reader, steps, replies, results)
            status = "OBSERVED" if reason is None else "PARTIAL"
        finally:
            receipt = {
                "schema": "qf.account-onchain-yields-scope.v1", "status": status,
                "run_id": scope["run_id"], "selected_package_sha256": selected,
                "binding_record_sha256": sha256(original.encode()).hexdigest(),
                "reader_module_sha256": reader_pin, "sources": reader.sources,
            }
            raw = (json.dumps(receipt, sort_keys=True) + "\n").encode()
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
    return {key: value for key, value in receipt.items() if key != "sources"} | {
        "scope": "CURRENT_ONCHAIN_YIELDS_ACCOUNT_AND_LOCKED_ONLY",
        "signed_get_attempts": len(requests), "reason": reason, "reads": results,
        "monotonic_span_ns": span, "whole_account_valuation": "UNKNOWN",
        "source_observations": [{key: entry[key] for key in ("endpoint", "received_at", "bytes")}
                                for entry in reader.sources],
        "private_original": {"path": str(wallet.PRIVATE_ROOT / name), "bytes": len(raw),
                             "sha256": sha256(raw).hexdigest()},
    }


def _staking_holdings(route, data):
    if type(data) is not dict or "code" in data:
        raise ValueError("ACCOUNT_REPORT_STAKING_ENVELOPE")
    if route == ETH_STAKING_ACCOUNT:
        fields = (data["holdingInETH"], data["holdings"]["wbethAmount"], data["holdings"]["bethAmount"])
    elif route == SOL_STAKING_ACCOUNT:
        fields = (data["holdingInSOL"], data["bnsolAmount"])
    else:
        raise ValueError("ACCOUNT_REPORT_STAKING_ROUTE")
    amounts = tuple(map(wallet._wallet_amount, fields))
    if any(amount < 0 for amount in amounts):
        raise ValueError("ACCOUNT_REPORT_STAKING_NEGATIVE")
    return amounts


def _staking_report(route, data):
    try:
        equivalent, *tokens = _staking_holdings(route, data)
    except (ValueError, KeyError, TypeError, AttributeError):
        return {"status": "UNKNOWN", "reason": "ACCOUNT_REPORT_STAKING_SCHEMA"}
    equivalent_nonzero, tokens_nonzero = bool(equivalent), any(tokens)
    return {
        "status": "READ" if equivalent_nonzero == tokens_nonzero else "PARTIAL",
        "reported_equivalent_nonzero": equivalent_nonzero,
        "receipt_tokens_nonzero": tokens_nonzero,
    }


def _staking_status(reader, steps, replies, results):
    if len(reader.sources) != len(steps) or any(row["status"] != "READ" for row in results.values()):
        return "ACCOUNT_REPORT_STAKING_SOURCE_INCOMPLETE", None
    times = [entry[key] for entry in reader.sources for key in ("monotonic_sent_ns", "monotonic_received_ns")]
    span = times[-1] - times[0]
    if times != sorted(times) or span > wallet.DETAIL_WINDOW_NS:
        return "ACCOUNT_REPORT_STAKING_WINDOW", span
    for asset, route in (("eth", ETH_STAKING_ACCOUNT), ("sol", SOL_STAKING_ACCOUNT)):
        if _staking_holdings(route, replies[asset + "_before"]) != _staking_holdings(route, replies[asset + "_after"]):
            return "ACCOUNT_REPORT_STAKING_HOLDINGS_MOVED", span
    return None, span


def collect_staking(selected):
    """Capture product holdings without valuing receipt tokens a second time."""
    if re.fullmatch(r"[a-f0-9]{64}", selected) is None:
        raise ValueError("ACCOUNT_REPORT_STAKING_SELECTION")
    reader, scope, binding, original, reader_pin = wallet._reader_for(selected, reader_type=StakingReads)
    if type(original) is not str or not original:
        raise ValueError("ACCOUNT_REPORT_STAKING_BINDING")
    steps = (("eth_before", ETH_STAKING_ACCOUNT, {}), ("sol_before", SOL_STAKING_ACCOUNT, {}),
             ("eth_after", ETH_STAKING_ACCOUNT, {}), ("sol_after", SOL_STAKING_ACCOUNT, {}))
    name = f"account-staking-scope-{selected}.json"
    status = "UNKNOWN"
    with wallet._private_capture(name) as output:
        try:
            requests, replies, results = _observe(reader, steps, _staking_report)
            if binding(wallet.ROOT)[2] != original:
                raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
            reason, span = _staking_status(reader, steps, replies, results)
            status = "OBSERVED" if reason is None else "PARTIAL"
        finally:
            receipt = {
                "schema": "qf.account-staking-scope.v1", "status": status,
                "run_id": scope["run_id"], "selected_package_sha256": selected,
                "binding_record_sha256": sha256(original.encode()).hexdigest(),
                "reader_module_sha256": reader_pin, "sources": reader.sources,
            }
            raw = (json.dumps(receipt, sort_keys=True) + "\n").encode()
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
    return {key: value for key, value in receipt.items() if key != "sources"} | {
        "scope": "CURRENT_ETH_AND_SOL_STAKING_ACCOUNT_HOLDINGS_ONLY",
        "signed_get_attempts": len(requests), "reason": reason, "reads": results,
        "monotonic_span_ns": span, "whole_account_valuation": "UNKNOWN",
        "source_observations": [{key: entry[key] for key in ("endpoint", "received_at", "bytes")}
                                for entry in reader.sources],
        "private_original": {"path": str(wallet.PRIVATE_ROOT / name), "bytes": len(raw),
                             "sha256": sha256(raw).hexdigest()},
    }


def main(argv):
    try:
        option, selected = argv
        if option == "--product-scope":
            result = collect(selected)
        elif option == "--earn-scope":
            result = collect_earn(selected)
        elif option == "--funding-scope":
            result = collect_funding(selected)
        elif option == "--dual-investment-scope":
            result = collect_dual_investment(selected)
        elif option == "--onchain-yields-scope":
            result = collect_onchain_yields(selected)
        elif option == "--staking-scope":
            result = collect_staking(selected)
        else:
            raise ValueError("ACCOUNT_REPORT_PRODUCT_USAGE")
    except Exception as error:
        reason = str(error)
        if not re.fullmatch(r"ACCOUNT_REPORT_[A-Z0-9_]{1,100}|live_read_[a-z0-9_]{1,100}", reason):
            reason = type(error).__name__
        print(json.dumps({"status": "UNKNOWN", "reason": reason}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0
