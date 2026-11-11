"""Exact pinned original read-only functions; no order writer."""
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import ssl
import stat
import urllib.request
from producer.contract_v1 import AUTHORIZED_USDM_PAIRS
class ContractError(ValueError): pass
def _decimal(value):
    d = Decimal(str(value if value is not None else 0))
    if not d.is_finite():
        raise ContractError("nonfinite_native_ledger")
    return d

def collect_native(state, binding, *, limit=5000):
    """Consistent bounded SELECTs only. No ORM imports, no trading DB writes."""
    state = Path(state)
    from executor.execution_environment import database_name, order_id_valid
    db = state / database_name(binding)
    if (db.is_symlink() or not db.is_file()
            or not stat.S_ISREG(db.lstat().st_mode) or db.stat().st_nlink != 1
            or db.stat().st_size > 160_000_000):
        raise ContractError("native_dryrun_database_unavailable")
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=5)) as c:
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA query_only=ON")
        c.execute("PRAGMA trusted_schema=OFF")
        c.set_progress_handler(lambda: 1, 2_000_000)
        c.execute("BEGIN")
        for table in ("trades", "orders"):
            schema = c.execute("SELECT type,rootpage,sql FROM sqlite_schema WHERE name=?", (table,)).fetchone()
            if (schema is None or schema[0] != "table" or schema[1] <= 0
                    or not schema[2].lstrip().upper().startswith("CREATE TABLE")):
                raise ContractError("native_ordinary_tables_required")
        trades = [dict(r) for r in c.execute("SELECT * FROM trades LIMIT ?", (limit + 1,))]
        orders = [dict(r) for r in c.execute("SELECT * FROM orders LIMIT ?", (limit + 1,))]
    if len(trades) > limit or len(orders) > limit:
        raise ContractError("native_collection_capacity_no_truncation")
    by_trade = {r["id"]: r for r in trades}
    if (len(by_trade) != len(trades) or any(r["strategy"] != binding["strategy_class"]
            or r["pair"] not in binding["pairs"] for r in trades)):
        raise ContractError("native_trade_binding")
    events = []
    for order in orders:
        trade = by_trade.get(order["ft_trade_id"])
        if (trade is None or order["ft_pair"] != trade["pair"]
                or not order_id_valid(str(order["order_id"]), binding['mode'])
                or _decimal(order.get("filled")) < 0):
            raise ContractError("native_order_binding")
        events.append({"pair": order["ft_pair"], "order_id": str(order["order_id"]),
                       "trade_id": int(order["ft_trade_id"]), "status": order["status"],
                       "filled": str(_decimal(order.get("filled"))),
                       "order_at": str(order.get("order_date", "UNKNOWN"))})
    completed_rounds = 0
    for trade in trades:
        relevant = [o for o in orders if o["ft_trade_id"] == trade["id"]]
        entry_side = "sell" if trade.get("is_short") else "buy"
        entered = sum((_decimal(o.get("filled")) for o in relevant if o.get("ft_order_side") == entry_side), Decimal(0))
        exited = sum((_decimal(o.get("filled")) for o in relevant if o.get("ft_order_side") != entry_side), Decimal(0))
        remaining = entered - exited
        tolerance = max(Decimal("0.00000001"), entered * Decimal("0.000001"))
        if remaining < -tolerance or (not trade["is_open"] and abs(remaining) > tolerance):
            raise ContractError("native_filled_position_mismatch")
        # Native pending entry may store requested amount before first fill.
        if trade["is_open"] and entered > 0 and abs(remaining - _decimal(trade["amount"])) > tolerance:
            raise ContractError("native_filled_position_mismatch")
        if not trade["is_open"] and entered > 0 and exited > 0 and abs(remaining) <= tolerance:
            completed_rounds += 1
    snapshot = {"trades": trades, "orders": orders}
    snapshot_sha = sha256(_json(snapshot))
    # Binding DB is produced by trusted engine hooks, never substituted orders.
    signal_map = {}
    signal_db = state / "entry_attempts.sqlite3"
    if signal_db.exists() and not signal_db.is_symlink():
        with closing(sqlite3.connect(signal_db.as_uri() + "?mode=ro", uri=True, timeout=5)) as c:
            c.execute("PRAGMA query_only=ON")
            c.execute("PRAGMA trusted_schema=OFF")
            c.set_progress_handler(lambda: 1, 2_000_000)
            for pair, oid, signal, kind in c.execute("SELECT pair,order_id,signal_at,kind FROM order_bindings LIMIT ?", (limit + 1,)):
                signal_map[(pair, oid)] = (signal, kind)
        if len(signal_map) > limit:
            raise ContractError("signal_collection_capacity_no_truncation")
    for event in events:
        event["signal_at"], event["kind"] = signal_map.get((event["pair"], event["order_id"]), ("UNKNOWN", "UNKNOWN"))
        event.update({"package_sha256": binding["package_sha256"], "run_id": binding["run_id"],
                      "strategy_class": binding["strategy_class"], "snapshot_sha256": snapshot_sha})
    return {"trades": trades, "orders": orders, "events": events, "snapshot_sha256": snapshot_sha,
            "closed_trades": sum(not bool(t["is_open"]) for t in trades), "completed_rounds": completed_rounds,
            "canceled_orders": sum(str(o["status"]) == "canceled" for o in orders),
            "source": "native_freqtrade_sqlite_readonly", "qualification": "NOT_EVALUATED"}

def public_quotes(pairs):
    """Independent fixed Binance public endpoint; never account credentials."""
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                    urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    result = {}
    for pair in pairs:
        if pair not in AUTHORIZED_USDM_PAIRS:
            raise ContractError("quote_pair")
        symbol = pair.split("/")[0] + "USDT"
        url = "https://fapi.binance.com/fapi/v1/ticker/bookTicker?symbol=" + symbol
        with op.open(url, timeout=10) as response:
            raw = response.read(50_001)
        if len(raw) > 50_000:
            raise ContractError("quote_size")
        value = json.loads(raw)
        bid, ask = _decimal(value["bidPrice"]), _decimal(value["askPrice"])
        if value.get("symbol") != symbol or not 0 < bid <= ask:
            raise ContractError("quote_market")
        collected = datetime.now(timezone.utc)
        if type(value.get("time")) is not int:
            raise ContractError("quote_exchange_time_required")
        exchange_at = datetime.fromtimestamp(value["time"] / 1000, timezone.utc)
        if not 0 <= (collected - exchange_at).total_seconds() <= 20:
            raise ContractError("quote_exchange_stale_or_future")
        result[pair] = {"mark": (bid + ask) / 2, "source": url,
                        "observed_at": exchange_at.isoformat().replace("+00:00", "Z"),
                        "collected_at": collected.isoformat().replace("+00:00", "Z"),
                        "raw_sha256": sha256(raw)}
    return result

def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode()

def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def utc(value: str) -> datetime:
    if type(value) is not str or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", value):
        raise ContractError("utc_z_required")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as e:
        raise ContractError("invalid_utc") from e
