"""Current readonly native-paper boundaries for paper_forward_comparison.

Caller supplies actual capture time/prices/refs and the native SDK profit callback.
Each DB has one read transaction; there is no cross-DB atomic snapshot or historical
AS-OF reconstruction. Native SQLite naive trade dates are UTC. A later DB must
never be relabelled an earlier boundary: caller retains each original capture.
"""
from contextlib import closing
from datetime import datetime, timezone
import math
from pathlib import Path
import sqlite3

UNKNOWN = "UNKNOWN"


def _number(value):
    if isinstance(value, bool):raise ValueError("boolean_amount")
    value=float(value)
    if not math.isfinite(value):raise ValueError("nonfinite_amount")
    return value


def _time(value, *, native=False):
    at=datetime.fromisoformat(value.replace("Z", "+00:00"))
    if at.tzinfo is None:
        if not native:raise ValueError("timezone_required")
        at=at.replace(tzinfo=timezone.utc)
    return at.astimezone(timezone.utc)


def _source(value):
    if type(value)is not str or not value.strip() or value==UNKNOWN:
        raise ValueError("source_required")
    return value


def _component(value):
    try:return _number(value)
    except (TypeError, ValueError, OverflowError):return UNKNOWN


def capture(accounts, *, prices, price_at, as_of, price_source_ref, profit_for):
    """Stream only the supplied native trade DBs; no config/SDK/credential reads.

    profit_for(dict(row), rate) returns native calculate_profit's object with
    total_profit and profit_abs. Total already includes realized partial exits,
    fees/funding: components are retained, never added/subtracted again.
    None/missing native costs are UNKNOWN; explicit native zero remains zero.
    """
    at=_time(as_of)
    report=dict(as_of=as_of,price_at=price_at,price_timeframe="1m",prices=dict(prices),
        price_source_ref=price_source_ref,arms={})
    for name,account in accounts.items():
        cost=dict(complete=False,as_of=as_of,fee_source_ref=account.get("fee_source_ref",UNKNOWN),
            funding_source_ref=account.get("funding_source_ref",UNKNOWN))
        arm=dict(initial_wallet=account.get("initial_wallet",UNKNOWN),closed_profit_abs=UNKNOWN,
            open_positions=[],source_ref=account.get("source_ref",UNKNOWN),cost_source=cost)
        report["arms"][name]=arm
        try:
            _source(arm["source_ref"]);_source(cost["fee_source_ref"]);_source(cost["funding_source_ref"])
            wallet=_number(arm["initial_wallet"])
            if wallet<=0:raise ValueError("positive_wallet_required")
            path=Path(account["db_path"]).absolute()
            if path.resolve()!=path or path.is_symlink() or not path.is_file():
                raise ValueError("physical_database_required")
            closed=0.;positions=[]
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=.05))as db:
                db.row_factory=sqlite3.Row
                db.execute("PRAGMA query_only=ON");db.execute("PRAGMA trusted_schema=OFF")
                db.execute("BEGIN")
                kind=db.execute("SELECT type FROM sqlite_master WHERE name='trades'").fetchone()
                if kind is None or kind[0]!="table":raise ValueError("native_trade_table_required")
                for record in db.execute("SELECT * FROM trades ORDER BY id"):
                    row=dict(record);opened=row["is_open"]
                    if type(row["id"])is not int or row["id"]<=0 or opened not in (0,1):
                        raise ValueError("native_trade_identity")
                    if _time(row["open_date"],native=True)>at or (not opened and _time(row["close_date"],native=True)>at):
                        raise ValueError("later_database_not_historical_boundary")
                    for field in ("fee_open","fee_close","fee_open_cost"):
                        _number(row[field])
                    funding=_number(row["funding_fees"])
                    if not opened:
                        _number(row["fee_close_cost"])
                        closed=math.fsum((closed,_number(row["close_profit_abs"])))
                        continue
                    pair=row["pair"];rate=_number(prices[pair])
                    if rate<=0:raise ValueError("positive_mark_required")
                    profit=profit_for(row,rate)
                    positions.append(dict(trade_id=row["id"],pair=pair,rate=rate,
                        native_total_profit_abs=_number(profit.total_profit),
                        native_profit_abs=_component(getattr(profit,"profit_abs",None)),
                        native_realized_profit_abs=_component(row.get("realized_profit")),
                        native_fee_open_cost=_number(row["fee_open_cost"]),
                        native_fee_close_rate=_number(row["fee_close"]),
                        native_fee_close_cost=_component(row.get("fee_close_cost")),native_funding_fees=funding))
            arm.update(initial_wallet=wallet,closed_profit_abs=closed,open_positions=positions)
            cost["complete"]=True
        except Exception as error:
            # Preserve UNKNOWN, including callback/SQLite failures; never log row or error text.
            cost["error_type"]=type(error).__name__
    return report
