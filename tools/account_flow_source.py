"""Capture bounded account-history pages using the existing protected binding."""
from hashlib import sha256
import json
import re
import sys
import time

from executor.live_venue_v1 import BinanceReads, ReadError, SAPI
from tools import account_wallet_source as wallet


DEPOSITS = "/sapi/v1/capital/deposit/hisrec"
WITHDRAWALS = "/sapi/v1/capital/withdraw/history"
FIAT = "/sapi/v1/fiat/orders"
FIAT_PAYMENTS = "/sapi/v1/fiat/payments"
P2P = "/sapi/v1/c2c/orderMatch/listUserOrderHistory"
PAY = "/sapi/v1/pay/transactions"
WALLET_TRANSFER = "/sapi/v1/asset/transfer"
PAGE_SIZE = 100
DAY_MS = 86_400_000
RAW_LIMIT = 128_000


class FlowReads(BinanceReads):
    # These routes are absent from the execution reader's allowlist.
    _routes = {
        DEPOSITS: (SAPI, frozenset({"startTime", "endTime", "limit", "offset"})),
        WITHDRAWALS: (SAPI, frozenset({"startTime", "endTime", "limit", "offset"})),
        FIAT: (SAPI, frozenset({"beginTime", "endTime", "page", "rows", "transactionType"})),
        FIAT_PAYMENTS: (SAPI, frozenset({"beginTime", "endTime", "page", "rows", "transactionType"})),
        P2P: (SAPI, frozenset({"startTimestamp", "endTimestamp", "page", "rows"})),
        PAY: (SAPI, frozenset({"startTime", "endTime", "limit"})),
        WALLET_TRANSFER: (SAPI, frozenset({"startTime", "endTime", "current", "size", "type"})),
    }


def queries(start, end):
    window = dict(startTime=start, endTime=end)
    capital = dict(window, offset=0, limit=PAGE_SIZE)
    fiat = dict(beginTime=start, endTime=end, page=1, rows=PAGE_SIZE)
    transfer = dict(window, current=1, size=PAGE_SIZE)
    return (
        ("capital_deposits", DEPOSITS, capital, None, False),
        ("capital_withdrawals", WITHDRAWALS, capital, None, False),
        ("fiat_deposits", FIAT, dict(fiat, transactionType="0"), "data", True),
        ("fiat_withdrawals", FIAT, dict(fiat, transactionType="1"), "data", True),
        ("fiat_buys", FIAT_PAYMENTS, dict(fiat, transactionType="0"), "data", True),
        ("fiat_sells", FIAT_PAYMENTS, dict(fiat, transactionType="1"), "data", True),
        ("p2p", P2P, dict(startTimestamp=start, endTimestamp=end, page=1, rows=PAGE_SIZE), "data", True),
        ("pay", PAY, dict(window, limit=PAGE_SIZE), "data", False),
        ("spot_to_usdm", WALLET_TRANSFER, dict(transfer, type="MAIN_UMFUTURE"), "rows", True),
        ("usdm_to_spot", WALLET_TRANSFER, dict(transfer, type="UMFUTURE_MAIN"), "rows", True),
    )


def page_result(body, rows_key, count_expected):
    """Describe the returned page, without asserting settlement-time coverage."""
    reported_total = None
    if rows_key is None:
        rows = body
    else:
        if (type(body) is not dict or body.get("success", True) is not True
                or (rows_key == "data" and body.get("code") != "000000")):
            return dict(status="UNKNOWN", reason="ACCOUNT_FLOW_ENVELOPE")
        reported_total = body.get("total")
        rows = body.get(rows_key)
    if type(rows) is not list or len(rows) > PAGE_SIZE or any(type(row) is not dict for row in rows):
        return dict(status="UNKNOWN", reason="ACCOUNT_FLOW_ROWS")
    if count_expected and (type(reported_total) is not int or reported_total < len(rows)):
        return dict(status="UNKNOWN", reason="ACCOUNT_FLOW_COUNT")
    return dict(status="PARTIAL_PAGE" if len(rows) == PAGE_SIZE
                or (count_expected and reported_total > len(rows)) else "PAGE_RETURNED",
                rows=len(rows), reported_total=reported_total if count_expected else None)


def collect(selected, start, end):
    now = int(time.time() * 1000)
    if (type(start) is not int or type(end) is not int
            or not now - 90 * DAY_MS < start < end <= now or end - start > DAY_MS):
        raise ValueError("ACCOUNT_FLOW_WINDOW")
    reader, scope, binding, original, reader_pin = wallet._reader_for(selected, reader_type=FlowReads)
    channels = {}
    stop_reason = None
    for name, endpoint, parameters, rows_key, count_expected in queries(start, end):
        if stop_reason is not None:
            channels[name] = dict(status="NOT_REQUESTED", reason=stop_reason)
            continue
        before = len(reader.sources)
        try:
            value = page_result(reader.read(endpoint, parameters), rows_key, count_expected)
        except ReadError as error:
            reason = str(error)
            value = dict(status="UNKNOWN", reason=reason)
            if reason in ("live_read_http_418", "live_read_http_429", "live_read_network", "live_read_redirect"):
                stop_reason = reason
        if len(reader.sources) != before:
            pin = reader.sources[-1]
            if len(reader.sources) != before + 1 or pin["endpoint"] != endpoint:
                raise ValueError("ACCOUNT_FLOW_SOURCE_PIN")
            value["source_pin"] = wallet._source_pin(pin)
            if "http_status" not in pin and pin["bytes"] <= RAW_LIMIT:
                value["private_response_base64"] = pin["body_base64"]
        channels[name] = value

    if binding(wallet.ROOT)[2] != original:
        raise ValueError("ACCOUNT_REPORT_SELECTED_CHANGED")
    return dict(schema="qf.account-flow-source.v1", status="OBSERVED",
                run_id=scope["run_id"], selected_package_sha256=selected,
                binding_record_sha256=sha256(original.encode()).hexdigest(),
                reader_module_sha256=reader_pin, query_start_ms=start, query_end_ms=end,
                channels=channels, whole_account_external_flow="UNKNOWN")


def main():
    try:
        selected, start, end = sys.argv[1:]
        if re.fullmatch(r"[a-f0-9]{64}", selected) is None:
            raise ValueError("ACCOUNT_FLOW_SELECTION")
        result = collect(selected, int(start), int(end))
    except Exception as error:
        reason = str(error)
        if not re.fullmatch(r"ACCOUNT_(FLOW|REPORT)_[A-Z0-9_]{1,100}|live_read_[a-z0-9_]{1,100}", reason):
            reason = type(error).__name__
        print(json.dumps(dict(status="UNKNOWN", reason=reason), sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
