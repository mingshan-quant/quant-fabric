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


def native_profit(row, rate):
    """Use the installed native SDK; SQLite stores SQLAlchemy enum names."""
    from freqtrade.persistence import Trade
    for column in Trade.__mapper__.columns:
        enum=getattr(column.type,"enum_class",None);value=row.get(column.key)
        if enum is not None and isinstance(value,str):
            row[column.key]=enum[value] if value in enum.__members__ else enum(value)
    return Trade(**row).calculate_profit(rate)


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


def drawdown_bound(trades, orders, candles, funding_history, *, wallet, start, end, profit_for):
    """Conservative full-window bound for linear native-paper, full-fill rounds.

    Each completed minute combines only its active rounds' profit intervals and
    the fixed native profit of already closed rounds. Its lower equity divided
    by the largest upper equity reached so far bounds peak-to-trough drawdown.
    Intrabar extrema may occur in either order; no intra-candle path or measured
    equity trajectory is inferred from these intervals.
    Native profit_abs is the full round here; total_profit would double closed
    realized_profit. Partial/rebalanced rounds or crossed funding need a richer
    original source and remain UNKNOWN. This never changes a trading gate.
    """
    from bisect import bisect_left
    from datetime import timedelta
    result=dict(status=UNKNOWN,scope="NATIVE_PAPER_CONSERVATIVE_EQUITY_BOUND_NOT_MEASURED_DRAWDOWN")
    try:
        first,last=_time(start),_time(end);seed=_number(wallet)
        if seed<=0 or last<=first:raise ValueError("ordered_window_and_wallet")
        index={}
        for pair,rows in candles.items():
            times=[];values=[]
            for row in rows:
                at=_time(row["date"]);lo,hi=_number(row["low"]),_number(row["high"])
                if at.second or at.microsecond or not 0<lo<=hi or (times and at<=times[-1]):
                    raise ValueError("ordered_complete_1m_extrema")
                times.append(at);values.append((lo,hi))
            index[pair]=(times,values)
        intervals={};settlements={};identities=set()
        for row in trades:
            identity=row["id"];pair=row["pair"]
            opened=_time(row["open_date"],native=True)
            closed=_time(row["close_date"],native=True) if not row["is_open"] else last
            if (identity in identities or type(identity)is not int or identity<=0
                    or not pair.endswith("/USDT:USDT") or not first<=opened<closed<=last
                    or row["is_open"] not in (0,1) or row["is_short"] not in (0,1)
                    or row["trading_mode"] not in ("FUTURES","futures")
                    or _number(row["funding_fees"])!=0 or _number(row["interest_rate"])!=0):
                raise ValueError("unsupported_round_or_window")
            identities.add(identity);quantity=_number(row["amount"])
            if quantity<=0:raise ValueError("positive_full_fill")
            related=[o for o in orders if o["ft_trade_id"]==identity]
            filled=[o for o in related if _number(o["filled"])>0]
            entry="sell" if row["is_short"] else "buy"
            expected=[entry] if row["is_open"] else [entry,"buy" if entry=="sell" else "sell"]
            if (sorted(o["ft_order_side"] for o in filled)!=sorted(expected)
                    or any(o["status"]!="closed" or o["ft_is_open"]
                        or _number(o["filled"])!=quantity or _number(o["remaining"])!=0 for o in filled)
                    or any(o["ft_is_open"] for o in related)):
                raise ValueError("partial_pending_or_rebalanced_round")
            history=funding_history[pair];query=history["query"];events=history["result"]
            symbol=pair.split("/",1)[0]+"USDT"
            if (query["symbol"]!=symbol or query["limit"]!=1000 or len(events)>=query["limit"]
                    or query["startTime"]>first.timestamp()*1000 or query["endTime"]<last.timestamp()*1000
                    or any(e["symbol"]!=symbol or type(e["fundingTime"])is not int
                        or not query["startTime"]<=e["fundingTime"]<=query["endTime"] for e in events)):
                raise ValueError("funding_history_coverage")
            if any(opened.timestamp()*1000<=e["fundingTime"]<=closed.timestamp()*1000 for e in events):
                raise ValueError("funding_crossing_requires_cashflow_path")
            times,values=index[pair];begin=opened.replace(second=0,microsecond=0)
            finish=closed.replace(second=0,microsecond=0)
            if closed==finish:finish-=timedelta(minutes=1)
            left,right=bisect_left(times,begin),bisect_left(times,finish)+1
            selected=times[left:right]
            if (not selected or selected[0]!=begin or selected[-1]!=finish
                    or len(selected)!=int((finish-begin).total_seconds()/60)+1
                    or selected[-1]+timedelta(minutes=1)>last):
                raise ValueError("missing_completed_bar_coverage")
            if not row["is_open"]:
                closed_profit=_number(row["close_profit_abs"])
                if _number(profit_for(dict(row),_number(row["close_rate"])).profit_abs)!=closed_profit:
                    raise ValueError("native_full_round_profit_mismatch")
                settlements.setdefault(finish+timedelta(minutes=1),[]).append(closed_profit)
            for at,(lo,hi) in zip(selected,values[left:right]):
                rates=[lo,hi]
                if at==begin:rates.append(_number(row["open_rate"]))
                if at==finish and not row["is_open"]:rates.append(_number(row["close_rate"]))
                profits=[_number(profit_for(dict(row),rate).profit_abs)for rate in(min(rates),max(rates))]
                if at==begin:profits.append(0.)  # Before this round's entry.
                low,high=intervals.setdefault(at,([],[]))
                low.append(min(profits));high.append(max(profits))
        if any(_number(o["filled"])>0 and o["ft_trade_id"]not in identities for o in orders):
            raise ValueError("filled_order_without_original_trade")
        lower=upper=peak=seed;drawdown=0.;realized=[]
        for at in sorted(intervals.keys()|settlements.keys()):
            realized.extend(settlements.get(at,[]))
            lows,highs=intervals.get(at,([],[]))
            lo=math.fsum((seed,*realized,*lows));hi=math.fsum((seed,*realized,*highs))
            if lo<0:raise ValueError("negative_equity_lower_bound_not_sufficient")
            lower=min(lower,lo);upper=max(upper,hi);peak=max(peak,hi)
            drawdown=max(drawdown,1-lo/peak)
        result.update(status="KNOWN",equity_lower_bound=lower,equity_upper_bound=upper,
            drawdown_upper_bound=drawdown,trade_count=len(identities),start=start,end=end,
            funding_scope="NO_SETTLEMENT_WITHIN_ANY_SUPPORTED_ROUND",price_scope="FULL_1m_HIGH_LOW_ENVELOPE")
    except (KeyError,TypeError,ValueError,AttributeError,OverflowError) as error:
        result["reason"]=str(error)
    return result
