"""USER-RUN single market order, disabled by default. Main never executes LIVE.

No continuous mode. Before each new order use current exchange filters/account
configuration. Persist intent before POST; ambiguity always reconciles, never
resubmits. The Owner's fixed rule system must produce enablement/risk receipts.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal as D, ROUND_DOWN
import fcntl
import hashlib
import hmac
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import ssl
import stat
import time
import urllib.error
import urllib.parse
import urllib.request


class Halt(ValueError): pass


class ExchangeError(Exception):
    def __init__(self, code): self.code = code


def owner_file(path):
    p = Path(path).absolute(); st = p.lstat()
    if (p.resolve() != p or not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
            or st.st_mode & 0o077 or st.st_size > 8192):
        raise Halt("owner_only_physical_file_required")
    return json.loads(p.read_bytes())


class Binance:
    BASE = "https://fapi.binance.com"
    def __init__(self, keys):
        self.keys = keys
        self.op = urllib.request.build_opener(urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=ssl.create_default_context()))

    def call(self, method, path, params=None, *, signed=False):
        args = dict(params or {}); headers = {}
        if signed:
            args.update(timestamp=int(time.time()*1000), recvWindow=5000)
            query = urllib.parse.urlencode(args)
            args["signature"] = hmac.new(self.keys["secret"].encode(), query.encode(), hashlib.sha256).hexdigest()
            headers["X-MBX-APIKEY"] = self.keys["api_key"]
        data = urllib.parse.urlencode(args).encode()
        url = self.BASE + path
        if method == "GET": url += "?" + data.decode(); data = None
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with self.op.open(request, timeout=15) as response: raw = response.read(2_000_001)
        except urllib.error.HTTPError as e:
            try: code = int(json.loads(e.read(8192)).get("code", -1))
            except Exception: code = -1
            # Never include the signed URL, request, body or exception string.
            raise ExchangeError(code) from None
        if len(raw) > 2_000_000: raise Halt("exchange_response_limit")
        return json.loads(raw)


def quantity(notional, price, filters):
    lots = [x for x in filters if x["filterType"] in ("LOT_SIZE", "MARKET_LOT_SIZE")]
    steps = [D(x["stepSize"]) for x in lots if D(x["stepSize"]) > 0]
    if not steps: raise Halt("exchange_step_missing")
    precision = max(max(0, -x.as_tuple().exponent) for x in steps)
    if precision > 18: raise Halt("exchange_step_precision")
    scale = 10**precision
    step = D(math.lcm(*(int(s*scale) for s in steps))) / scale
    q = (D(notional)/D(price)/step).to_integral_value(rounding=ROUND_DOWN)*step
    for f in lots:
        if not D(f["minQty"]) <= q <= D(f["maxQty"]): raise Halt("quantity_filter")
    for f in filters:
        if f["filterType"] in ("MIN_NOTIONAL", "NOTIONAL"):
            if q*D(price) < D(f.get("notional", f.get("minNotional", "0"))): raise Halt("minimum_notional")
    if q <= 0: raise Halt("zero_quantity")
    return format(q, "f")


def receipt(order):
    return {k: order.get(k) for k in ("symbol", "orderId", "clientOrderId", "status", "side",
        "type", "origQty", "executedQty", "avgPrice", "reduceOnly", "updateTime")}


def once(exchange, limits, db, request_id, symbol, action):
    if (not re.fullmatch(r"qf-[A-Za-z0-9_-]{1,30}", request_id)
            or symbol not in ("BNBUSDT", "BTCUSDT", "ETHUSDT") or action not in ("open", "close")):
        raise Halt("request_or_symbol")
    if limits.get("enable_once") is not True or limits.get("enable_continuous") is not False:
        raise Halt("explicit_once_only_enablement_required")
    if (limits.get("withdrawal_disabled_confirmed") is not True
            or not limits.get("owner_rule_system_receipt") or limits["owner_rule_system_receipt"].startswith("USER_")
            or not limits.get("simulated_chain_receipt") or limits["simulated_chain_receipt"].startswith("USER_")):
        raise Halt("owner_and_simulation_receipts_required")
    capital = D(limits["capital_usdt"]); notional = D(limits["notional_usdt"])
    if not 0 < capital <= 500 or not 0 < notional <= capital*D("0.10"):
        raise Halt("capital_or_single_order_cap")
    if type(limits["max_leverage"]) is not int or not 1 <= limits["max_leverage"] <= 3:
        raise Halt("leverage_cap")
    db = Path(db).absolute()
    if "live" not in db.name.casefold() or db.is_symlink(): raise Halt("separate_live_database_required")
    db.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if db.parent.resolve() != db.parent or stat.S_IMODE(db.parent.stat().st_mode) != 0o700: raise Halt("live_database_directory")
    if db.exists():
        with sqlite3.connect(db) as c:
            exists = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='intents'").fetchone()
            old = c.execute("SELECT params FROM intents WHERE id=?", (request_id,)).fetchone() if exists else None
        if old:
            prior = json.loads(old[0])
            if prior["symbol"] != symbol or (prior.get("reduceOnly") == "true") != (action == "close"):
                raise Halt("request_id_binding_changed")
            try: return {"status": "RECONCILED_PREVIOUS_INTENT", "order_sent": False,
                         "exchange": receipt(exchange.call("GET", "/fapi/v1/order", {"symbol": symbol, "origClientOrderId": request_id}, signed=True))}
            except Exception: return {"status": "UNKNOWN_PREVIOUS_INTENT_NO_RESUBMIT", "order_sent": False}
    stamp = exchange.call("GET", "/fapi/v1/time")["serverTime"]
    if abs(int(stamp)-int(time.time()*1000)) > 5000: raise Halt("clock_skew")
    config = exchange.call("GET", "/fapi/v1/symbolConfig", {"symbol": symbol}, signed=True)
    config = next((x for x in config if x["symbol"] == symbol), None)
    if not config or config["marginType"] != "ISOLATED" or not 1 <= int(config["leverage"]) <= limits["max_leverage"]:
        raise Halt("actual_isolated_margin_and_leverage_required")
    if exchange.call("GET", "/fapi/v1/positionSide/dual", signed=True)["dualSidePosition"]:
        raise Halt("one_way_position_mode_required")
    positions = exchange.call("GET", "/fapi/v3/positionRisk", {"symbol": symbol}, signed=True)
    amount = sum((D(x["positionAmt"]) for x in positions if x["symbol"] == symbol), D(0))
    if action == "close" and amount == 0: return {"status": "ALREADY_FLAT", "order_sent": False}
    if action == "open":
        if limits.get("day_utc") != datetime.now(timezone.utc).date().isoformat():
            raise Halt("current_frozen_utc_day_required")
        if amount or exchange.call("GET", "/fapi/v1/openOrders", {"symbol": symbol}, signed=True):
            raise Halt("position_or_pending_order_exists")
        account = exchange.call("GET", "/fapi/v3/account", signed=True)
        equity = D(account["totalMarginBalance"])
        day, peak = D(limits["day_start_equity_usdt"]), D(limits["peak_equity_usdt"])
        if day <= 0 or peak <= 0 or equity <= day*D("0.95") or equity <= peak*D("0.80"):
            raise Halt("risk_circuit_openings_halted")
        if notional / int(config["leverage"]) > min(capital*D("0.20"), D(account["availableBalance"])):
            raise Halt("margin_allocation")
        info = exchange.call("GET", "/fapi/v1/exchangeInfo")
        market = next((x for x in info["symbols"] if x["symbol"] == symbol), None)
        if not market or market["status"] != "TRADING" or market["contractType"] != "PERPETUAL": raise Halt("market_not_trading")
        quote = exchange.call("GET", "/fapi/v1/ticker/bookTicker", {"symbol": symbol})
        if abs(time.time()-int(quote["time"])/1000) > 60: raise Halt("market_stale")
        qty = quantity(notional, quote["askPrice"], market["filters"])
        params = {"symbol": symbol, "side": "BUY", "type": "MARKET", "quantity": qty,
                  "newClientOrderId": request_id, "newOrderRespType": "RESULT"}
    else:
        # Exit the existing signed position only. No target quantity or reverse.
        params = {"symbol": symbol, "side": "SELL" if amount > 0 else "BUY", "type": "MARKET",
                  "quantity": format(abs(amount), "f"), "reduceOnly": "true",
                  "newClientOrderId": request_id, "newOrderRespType": "RESULT"}
    with (db.parent / "live-once.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        c = sqlite3.connect(db);os.chmod(db,0o600)
        c.execute("CREATE TABLE IF NOT EXISTS intents(id TEXT PRIMARY KEY, params TEXT NOT NULL)")
        c.execute("BEGIN IMMEDIATE")
        old = c.execute("SELECT params FROM intents WHERE id=?", (request_id,)).fetchone()
        if old:
            c.close()
            prior = json.loads(old[0])
            if prior["symbol"] != symbol or (prior.get("reduceOnly") == "true") != (action == "close"):
                raise Halt("request_id_binding_changed")
            try: return {"status": "RECONCILED_PREVIOUS_INTENT", "order_sent": False,
                         "exchange": receipt(exchange.call("GET", "/fapi/v1/order", {"symbol": symbol, "origClientOrderId": request_id}, signed=True))}
            except Exception: return {"status": "UNKNOWN_PREVIOUS_INTENT_NO_RESUBMIT", "order_sent": False}
        # Recheck under the single-writer lock after the network preflight.
        # Two separately started commands must not open from the same flat read.
        current = exchange.call("GET", "/fapi/v3/positionRisk", {"symbol": symbol}, signed=True)
        current_amount = sum((D(x["positionAmt"]) for x in current if x["symbol"] == symbol), D(0))
        if action == "open" and (current_amount or exchange.call("GET", "/fapi/v1/openOrders", {"symbol": symbol}, signed=True)):
            c.close();raise Halt("position_changed_before_order")
        if action == "open":
            final_config = exchange.call("GET", "/fapi/v1/symbolConfig", {"symbol": symbol}, signed=True)
            final_config = next((x for x in final_config if x["symbol"] == symbol), None)
            account = exchange.call("GET", "/fapi/v3/account", signed=True)
            if (not final_config or final_config["marginType"] != "ISOLATED"
                    or int(final_config["leverage"]) != int(config["leverage"])):
                c.close();raise Halt("configuration_changed_before_order")
            equity = D(account["totalMarginBalance"])
            if (equity <= day*D("0.95") or equity <= peak*D("0.80")
                    or notional/int(config["leverage"]) > min(capital*D("0.20"), D(account["availableBalance"]))):
                c.close();raise Halt("risk_changed_before_order")
        if action == "close":
            if current_amount == 0: c.close();return {"status": "ALREADY_FLAT", "order_sent": False}
            if current_amount != amount: c.close();raise Halt("position_changed_before_close")
        c.execute("INSERT INTO intents VALUES(?,?)", (request_id, json.dumps(params, sort_keys=True)))
        c.commit();c.close()
        try:
            out = exchange.call("POST", "/fapi/v1/order", params, signed=True)
            return {"status": "SINGLE_ORDER_RETURNED", "order_sent": True, "exchange": receipt(out)}
        except Exception:
            # Timeout/-1007/unknown: one query, then exit. Never repeat POST.
            try: return {"status": "RECONCILED_AFTER_UNKNOWN", "order_sent": "UNKNOWN",
                "exchange": receipt(exchange.call("GET", "/fapi/v1/order", {"symbol": symbol, "origClientOrderId": request_id}, signed=True))}
            except Exception: return {"status": "UNKNOWN_NO_RESUBMIT", "order_sent": "UNKNOWN"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--owner-enable-once", action="store_true")
    p.add_argument("--keys", type=Path);p.add_argument("--limits", type=Path)
    p.add_argument("--db", type=Path);p.add_argument("--request-id")
    p.add_argument("--symbol", choices=("BNBUSDT", "BTCUSDT", "ETHUSDT"), default="BNBUSDT")
    p.add_argument("--action", choices=("open", "close"), default="open")
    a = p.parse_args()
    if not a.owner_enable_once:
        print(json.dumps({"status": "LIVE_DISABLED", "order_sent": False}));return
    if not all((a.keys, a.limits, a.db, a.request_id)): p.error("explicit_once_inputs_required")
    try:
        limits = owner_file(a.limits)
        ipaddress.ip_address(limits["allowed_egress_ip"])
        with urllib.request.urlopen("https://api.ipify.org?format=json", timeout=10) as response:
            actual = json.loads(response.read(1024))["ip"]
        if actual != limits["allowed_egress_ip"]: raise Halt("actual_egress_ip_mismatch")
        out = once(Binance(owner_file(a.keys)), limits, a.db, a.request_id, a.symbol, a.action)
        print(json.dumps(out, sort_keys=True))
    except Exception as e:
        print(json.dumps({"status": "HALTED", "reason": str(e) if type(e) is Halt else type(e).__name__, "resubmission": False}))
        raise SystemExit(1)


if __name__ == "__main__": main()
