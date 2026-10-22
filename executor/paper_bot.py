"""Keyless deterministic paper execution; never imports a received strategy.

Public Binance USD-M best bid/ask is fetched independently of research uploads.
This tests order/risk plumbing only, not Freqtrade strategy isolation or profit.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
import json
from pathlib import Path
import sqlite3
import ssl
import time
import urllib.request
import uuid

D = Decimal
SYMBOLS = {"BNBUSDT", "BTCUSDT", "ETHUSDT"}


def book(symbol):
    if symbol not in SYMBOLS:
        raise ValueError("symbol_not_allowed")
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                    urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    url = "https://fapi.binance.com/fapi/v1/ticker/bookTicker?symbol=" + symbol
    with op.open(url, timeout=12) as response:
        raw = response.read(16_385)
    if len(raw) > 16_384:
        raise ValueError("market_response_limit")
    v = json.loads(raw)
    bid, ask = D(v["bidPrice"]), D(v["askPrice"])
    if not 0 < bid <= ask or int(v.get("time", 0)) <= 0:
        raise ValueError("market_book_invalid")
    age = time.time() - int(v["time"]) / 1000
    if not -5 <= age <= 60:
        raise ValueError("market_book_stale")
    return {"symbol": symbol, "bid": bid, "ask": ask, "exchange_ms": int(v["time"]),
            "observed_utc": datetime.now(timezone.utc).isoformat(), "source": url}


class PaperBot:
    def __init__(self, db: Path, capital="100", fee="0.0005"):
        db = Path(db)
        if "live" in db.name.casefold() or db.is_symlink():
            raise ValueError("separate_paper_database_required")
        self.db = db
        self.capital = D(capital)
        self.fee = D(fee)
        if not 0 < self.capital <= 500 or not 0 <= self.fee <= D("0.01"):
            raise ValueError("paper_risk_input")
        db.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as c:
            c.executescript('''
                CREATE TABLE IF NOT EXISTS paper_events(
                  id INTEGER PRIMARY KEY, request TEXT UNIQUE, kind TEXT, utc TEXT, payload TEXT);
                CREATE TABLE IF NOT EXISTS paper_state(
                  key TEXT PRIMARY KEY, value TEXT NOT NULL);
            ''')
            for k, v in {"quantity": "0", "entry": "0", "realized": "0", "fees": "0",
                         "funding": "0", "peak_equity": str(self.capital), "day_equity": str(self.capital),
                         "day": datetime.now(timezone.utc).date().isoformat(), "halt": "",
                         "capital": str(self.capital), "fee_rate": str(self.fee), "pending_order": ""}.items():
                c.execute("INSERT OR IGNORE INTO paper_state VALUES(?,?)", (k, v))
            frozen = dict(c.execute("SELECT key,value FROM paper_state"))
            if D(frozen["capital"]) != self.capital or D(frozen["fee_rate"]) != self.fee:
                raise ValueError("paper_frozen_risk_base_changed")

    def connect(self): return sqlite3.connect(self.db, timeout=3)

    @staticmethod
    def save(c, state):
        c.executemany("UPDATE paper_state SET value=? WHERE key=?", [(str(v), k) for k, v in state.items()])

    def action(self, request, kind, quote, *, margin="1", leverage=1, funding="0", fault=""):
        if kind not in ("OPEN", "PLACE_LIMIT", "CLOSE", "CANCEL", "RECONCILE", "RISK"):
            raise ValueError("paper_action")
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            old = c.execute("SELECT payload FROM paper_events WHERE request=?", (request,)).fetchone()
            if old: return {**json.loads(old[0]), "duplicate": True}
            s = dict(c.execute("SELECT key,value FROM paper_state"))
            q, entry = D(s["quantity"]), D(s["entry"])
            realized, fees = D(s["realized"]), D(s["fees"])
            funded = D(s["funding"]) + D(funding)
            equity = self.capital + realized - fees + funded + q * (quote["bid"] - entry)
            day = datetime.now(timezone.utc).date().isoformat()
            if s["day"] != day:
                s["day"] = day; s["day_equity"] = str(equity)
            peak = max(D(s["peak_equity"]), equity)
            daily = D(s["day_equity"])
            if equity <= daily * D("0.95"): s["halt"] = "DAILY_LOSS_5_PERCENT"
            if equity <= peak * D("0.80"): s["halt"] = "DRAWDOWN_20_PERCENT"
            if fault in ("reconciliation_mismatch", "market_stale"): s["halt"] = fault
            result = {"mode": "DRYRUN", "kind": kind, "request_id": request, "duplicate": False,
                      "utc": datetime.now(timezone.utc).isoformat(), "market_source": quote["source"],
                      "market_exchange_ms": quote["exchange_ms"], "halt_new_entries": s["halt"],
                      "qualification_or_profit": "NOT_PROVEN", "filled": False}
            if kind in ("OPEN", "PLACE_LIMIT"):
                amount = D(margin)
                if s["halt"] or q or s["pending_order"] or not 0 < amount <= self.capital * D("0.20") or type(leverage) is not int or not 1 <= leverage <= 3:
                    result["status"] = "REJECTED"
                elif kind == "PLACE_LIMIT":
                    s["pending_order"] = request
                    result.update(status="OPEN_ORDER", order_id=request, limit_price=str(quote["bid"] / 2))
                else:
                    q = (amount * leverage / quote["ask"]).quantize(D("0.00000001"), rounding=ROUND_DOWN)
                    if q <= 0: raise ValueError("paper_quantity")
                    entry = quote["ask"]; fees += q * entry * self.fee
                    result.update(status="FILLED", filled=True, quantity=str(q), price=str(entry))
            elif kind == "CLOSE":
                if q:
                    realized += q * (quote["bid"] - entry); fees += q * quote["bid"] * self.fee
                    result.update(status="FILLED", filled=True, quantity=str(q), price=str(quote["bid"]))
                    q = D(0); entry = D(0)
                else: result["status"] = "ALREADY_FLAT"
            elif kind == "CANCEL":
                result.update(status="CANCELED" if s["pending_order"] else "NO_OPEN_ORDER", order_id=s["pending_order"])
                s["pending_order"] = ""
            else: result["status"] = "RECONCILED" if kind == "RECONCILE" else "RISK_CHECKED"
            s.update(quantity=str(q), entry=str(entry), realized=str(realized), fees=str(fees),
                     funding=str(funded), peak_equity=str(peak))
            result.update(quantity_after=str(q), realized=str(realized), fees=str(fees), funding=str(funded))
            self.save(c, s)
            c.execute("INSERT INTO paper_events(request,kind,utc,payload)VALUES(?,?,?,?)",
                      (request, kind, result["utc"], json.dumps(result, sort_keys=True)))
        return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, required=True)
    p.add_argument("--symbol", choices=sorted(SYMBOLS), default="BNBUSDT")
    p.add_argument("--probe", action="store_true", help="One paper open/close/cancel/reconcile/fault cycle, then exit")
    p.add_argument("--observe-seconds", type=int, default=0)
    a = p.parse_args()
    if not a.probe and not 1 <= a.observe_seconds <= 3600:
        p.error("choose --probe or bounded --observe-seconds 1..3600")
    bot = PaperBot(a.db)
    if a.probe:
        run = "paper-probe-" + uuid.uuid4().hex; out = []
        for kind in ("PLACE_LIMIT", "CANCEL", "OPEN", "CLOSE", "RECONCILE"):
            out.append(bot.action(run + kind, kind, book(a.symbol)))
        out.append(bot.action(run + "FAULT", "RISK", book(a.symbol), fault="reconciliation_mismatch"))
        out.append(bot.action(run + "BLOCKED", "OPEN", book(a.symbol)))
        print(json.dumps({"mode": "DRYRUN", "receipts": out, "live_executed": False}, sort_keys=True))
        return
    deadline = time.monotonic() + a.observe_seconds
    while time.monotonic() < deadline:
        q = book(a.symbol)
        print(json.dumps(bot.action("observe-" + uuid.uuid4().hex, "RECONCILE", q)), flush=True)
        time.sleep(min(10, max(0, deadline-time.monotonic())))


if __name__ == "__main__": main()
