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


def flat_wallet_before_entry(wallets, *, registry, binding):
    """Save the pre-plan original for one dedicated, flat native paper account.

    Call in the paper writer before native_plan. Wallet refresh uses the native
    ORM, while independent readonly SQLite queries verify the same committed
    state and check the paper gate for reservations the wallet cannot see.
    """
    import json
    import platform
    import re
    from executor.account_native_client import native_paper_engine
    from executor.position_policy import policy_for
    from freqtrade import __version__
    from freqtrade.enums import RunMode, TradingMode
    from freqtrade.persistence import Trade
    from freqtrade.wallets import Wallets
    from producer.freqai_research import _core_supply
    from producer.node_runtime_v1 import LOCAL_IMAGE

    core = _core_supply()
    registry = Path(registry)
    run_id, package_sha256 = binding['run_id'], binding['package_sha256']
    scope = binding['account_gate_scope']
    version, image = '2026.10', LOCAL_IMAGE
    if binding.get('freqtrade_version_required') == '2026.11':
        engine = native_paper_engine(binding)
        version, image = engine['freqtrade_version'], engine['image']
    account_scope = [scope[k] for k in ('environment', 'exchange', 'account_id')]
    scope_key = core.canonical(account_scope).decode()
    policy_hash = core.digest(policy_for(scope))
    if (type(wallets) is not Wallets or wallets._is_backtest or not Trade.use_db
            or platform.system() != 'Linux' or platform.machine() not in ('arm64', 'aarch64')
            or __version__ != version or wallets._config.get('dry_run') is not True
            or wallets._config.get('runmode') is not RunMode.DRY_RUN or account_scope[:2] != ['TEST','binance']
            or wallets._config.get('trading_mode') != TradingMode.FUTURES
            or wallets._config.get('margin_mode') != 'isolated'
            or wallets._config.get('stake_currency') != 'USDT'
            or not re.fullmatch('[0-9a-f]{64}', package_sha256)):
        raise ValueError('independent_native_dryrun_wallet_required')
    directory = registry.parent / package_sha256 / 'state'
    trades = directory / 'trades.dryrun.sqlite'
    journal = directory / 'entry_attempts.sqlite3'
    session = Trade.session()
    if session.new or session.dirty or session.deleted:
        raise ValueError('paper_wallet_uncommitted_orm_state')
    orm = session.get_bind().url
    if (orm.drivername != 'sqlite' or orm.database != str(trades)
            or wallets._config.get('db_url') != 'sqlite:///' + str(trades)
            or any(p != p.resolve() or not p.is_file() or p.stat().st_nlink != 1 for p in (registry, trades, journal))
            or registry.stat().st_mode & 0o022):
        raise ValueError('paper_wallet_run_database_binding')

    with closing(sqlite3.connect(registry.as_uri() + '?mode=ro', uri=True)) as db:
        for alias, path in (('native', trades), ('worker', journal)):
            db.execute('ATTACH DATABASE ? AS '+alias, (path.as_uri() + '?mode=ro',))
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA trusted_schema=OFF')

        def versions():
            return tuple(db.execute('PRAGMA '+name+'.data_version').fetchone()[0]
                         for name in ('main', 'native', 'worker'))
        before = versions()
        db.execute('BEGIN')
        run = db.execute('SELECT record FROM runs WHERE run_id=? AND digest=? AND status=?',
                         (run_id, package_sha256, 'RUNNING')).fetchone()
        if run is None:
            raise ValueError('paper_wallet_active_run_required')
        record = json.loads(run[0])
        engine = record['execution_profile']['engine']
        if (record != binding or record['run_id'] != run_id or record['package_sha256'] != package_sha256
                or record['mode'] != 'DRYRUN' or record['freqtrade_version_required'] != __version__
                or engine['platform'] != 'linux/arm64' or engine['image'] != image
                or core.digest(record['execution_profile']) != record['execution_profile_sha256']
                or scope['execution_profile_sha256'] != record['execution_profile_sha256']
                or core.digest(scope) != record['account_gate_config_sha256']
                or scope['run_id'] != run_id or scope['package_sha256'] != package_sha256
                or scope['live_enabled'] is not False or scope['legacy_run_ids']
                or db.execute('SELECT policy_hash FROM account_gate_scope WHERE scope=?',
                              (scope_key,)).fetchone() != (policy_hash,)):
            raise ValueError('paper_wallet_scope_binding')
        if db.execute("""SELECT 1 FROM runs WHERE run_id != ? AND
                json_extract(record,'$.account_gate_scope.environment')='TEST' AND
                json_extract(record,'$.account_gate_scope.exchange')='binance' AND
                json_extract(record,'$.account_gate_scope.account_id')=? LIMIT 1""",
                      (run_id, scope['account_id'])).fetchone():
            raise ValueError('paper_wallet_dedicated_account_required')
        held = db.execute("""SELECT intent_id FROM account_gate_intents WHERE scope=? AND
            (state IS NULL OR state NOT IN ('SETTLED','REJECTED','EXPIRED','NO_CREATE')) LIMIT 1""",
                          (scope_key,)).fetchall()
        pending = db.execute("""SELECT client_id FROM worker.account_native_requests AS r
            WHERE phase IS NULL OR (phase != 'ABORTED_BEFORE_CREATE' AND
              (phase != 'ORDER_RETURNED' OR NOT EXISTS (
                SELECT 1 FROM account_gate_intents AS i WHERE i.scope=? AND i.client_order_id=r.client_id
                  AND i.state='SETTLED'))) LIMIT 1""", (scope_key,)).fetchall()
        if held or pending:
            raise ValueError('paper_wallet_pending_reservation_or_dispatch')
        open_trades = db.execute('SELECT id FROM native.trades WHERE is_open IS NOT 0 LIMIT 1').fetchall()
        open_orders = db.execute("""SELECT o.order_id FROM native.orders AS o
            LEFT JOIN native.trades AS t ON t.id=o.ft_trade_id WHERE t.id IS NULL
            OR o.ft_is_open IS NOT 0 OR o.status IS NULL OR o.status NOT IN
            ('closed','canceled','cancelled','expired','rejected') LIMIT 1""").fetchall()
        if open_trades or open_orders:
            raise ValueError('paper_wallet_position_or_order_open')
        # The native trade stores one fee per side. Multiple fills need a
        # separate reconciliation before those columns can describe all fees.
        incomplete = db.execute("""SELECT 1 FROM native.trades t WHERE
            (SELECT count(*) FROM native.orders o WHERE o.ft_trade_id=t.id AND o.filled>0) != 2 OR
            (SELECT count(DISTINCT o.ft_order_side) FROM native.orders o
                WHERE o.ft_trade_id=t.id AND o.ft_order_side IN ('buy','sell') AND
                  o.status='closed' AND o.filled=t.amount AND o.filled>0 AND o.remaining=0) != 2 LIMIT 1""")
        if incomplete.fetchone():
            raise ValueError('paper_wallet_original_full_fills_required')
        count, settled, net, entry_fees, exit_fees, funding = db.execute(
            """SELECT count(*), count(CASE WHEN typeof(close_profit_abs) IN ('integer','real')
                 AND typeof(fee_open_cost) IN ('integer','real') AND fee_open_currency='USDT'
                 AND typeof(fee_close_cost) IN ('integer','real') AND fee_close_currency='USDT'
                 AND typeof(funding_fees) IN ('integer','real') THEN 1 END),
                 sum(close_profit_abs), sum(fee_open_cost), sum(fee_close_cost),
                 sum(funding_fees) FROM native.trades""").fetchone()
        if count != settled:
            raise ValueError('paper_wallet_native_fee_funding_or_profit_unknown')
        net, entry_fees, exit_fees, funding = (
            _number(value) if count else 0 for value in (net, entry_fees, exit_fees, funding))
        # The SDK credits closed profit net of both fees. With no open trades or
        # orders, the set of filled entries whose fees remain unpaid is empty.
        with session.no_autoflush:
            wallets.update(require_update=True)
            available = _number(wallets.get_available_stake_amount())
        row = wallets.get_all_balances()['USDT']
        seed = _number(wallets._start_cap['USDT'])
        free = _number(row.free)
        if (row.currency != 'USDT' or wallets.get_all_positions() or _number(row.used) != 0
                or not free > 0 or free != _number(row.total) or free != seed + net
                or available != free):
            raise ValueError('paper_wallet_balance_or_allocation_differs')
        db.rollback()
        if versions() != before:
            raise ValueError('paper_wallet_source_changed')

    observed = wallets._last_wallet_refresh
    if observed is None or observed.tzinfo is None:
        raise ValueError('paper_wallet_observation_clock')
    source = dict(source='NATIVE_DRYRUN_WALLET_AND_CONFIRMED_SQLITE_FILLS', run_id=run_id,
        package_sha256=package_sha256, engine=__version__, engine_platform='linux/arm64',
        registered_engine_image=engine['image'], account_scope=account_scope,
        account_policy_sha256=policy_hash, run_record_sha256=core.digest(record),
        observed_at=observed.astimezone(timezone.utc).isoformat().replace('+00:00','Z'),
        dry_run_wallet_seed=str(seed), closed_trade_count=count, native_closed_profit_abs=str(net),
        native_closed_entry_fees_usdt=str(entry_fees), native_closed_exit_fees_usdt=str(exit_fees),
        native_closed_funding_usdt=str(funding), open_trade_ids=open_trades, open_order_ids=open_orders,
        unreflected_intent_ids=held,
        pending_worker_request_ids=pending, raw_paper_wallet_free=str(free), raw_paper_wallet_used=str(row.used),
        filled_entry_fees_not_yet_debited='0', unreflected_reservations='0',
        equity=str(free), available_balance=str(free))
    source['source_sha256'] = core.digest(source)
    folder = directory / 'paper_wallet_before_entry'
    if folder != folder.resolve():
        raise ValueError('paper_wallet_receipt_directory')
    core.exclusive(folder / (source['source_sha256'] + '.json'), core.canonical(source))
    return source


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


def _verify_single_paper_settlement(row, entry, opened, closed, history, quantity):
    filled_at = _time(entry["order_filled_date"], native=True)
    funding_from = max(opened, filled_at)
    # Binance's native 2026.10 dry-run includes the settlement at the
    # start of the hour when its effective entry is in the first 15 seconds.
    if funding_from.minute == 0 and funding_from.second < 15:
        funding_from = funding_from.replace(second=0, microsecond=0)
    query = history["query"]
    if filled_at > closed or query["startTime"] > funding_from.timestamp() * 1000:
        raise ValueError("paper_funding_entry_coverage")
    eligible = [event for event in history["result"]
                if funding_from.timestamp() * 1000 <= event["fundingTime"] <= closed.timestamp() * 1000]
    if len(eligible) != 1:
        raise ValueError("funding_crossing_requires_cashflow_path")
    event = eligible[0]
    mark = _number(event["markPrice"])
    expected = quantity * mark * _number(event["fundingRate"]) * (1 if row["is_short"] else -1)
    native = _number(row["funding_fees"])
    if (mark <= 0 or (expected > 0) != (native > 0) or (expected == 0) != (native == 0)
            or not math.isclose(expected, native, rel_tol=0, abs_tol=1e-10)):
        raise ValueError("paper_funding_native_amount_changed")


def drawdown_bound(trades, orders, candles, funding_history, *, wallet, start, end, profit_for,
                   binance_paper_2026_10=False):
    """Conservative full-window bound for linear native-paper, full-fill rounds.

    Each completed minute combines only its active rounds' profit intervals and
    the fixed native profit of already closed rounds. Its lower equity divided
    by the largest upper equity reached so far bounds peak-to-trough drawdown.
    Intrabar extrema may occur in either order; no intra-candle path or measured
    equity trajectory is inferred from these intervals.
    Native profit_abs is the full round here; total_profit would double closed
    realized_profit. A verified single settlement on a closed Binance dry-run
    round can be bounded both before and after the funding amount was applied.
    Other funding paths and partial/rebalanced rounds remain UNKNOWN.
    """
    from bisect import bisect_left
    from datetime import timedelta
    from producer.paper_forward_comparison import _funding_projection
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
        verified_funding_pairs = set()
        funded_rounds = 0
        for row in trades:
            identity=row["id"];pair=row["pair"]
            opened=_time(row["open_date"],native=True)
            closed=_time(row["close_date"],native=True) if not row["is_open"] else last
            if (identity in identities or type(identity)is not int or identity<=0
                    or not pair.endswith("/USDT:USDT") or not first<=opened<closed<=last
                    or row["is_open"] not in (0,1) or row["is_short"] not in (0,1)
                    or row["trading_mode"] not in ("FUTURES","futures")
                    or _number(row["interest_rate"])!=0):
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
            if binance_paper_2026_10 and pair not in verified_funding_pairs and "pages" in history:
                original = _funding_projection(history["pages"], symbol, query["startTime"])
                if original["query"] != query or original["result"] != events:
                    raise ValueError("paper_funding_original_changed")
                verified_funding_pairs.add(pair)
            funding_from = opened
            if binance_paper_2026_10 and opened.minute == 0 and opened.second < 15:
                funding_from = opened.replace(second=0, microsecond=0)
            if query["startTime"] > funding_from.timestamp() * 1000:
                raise ValueError("paper_funding_entry_coverage")
            accrual = _number(row["funding_fees"])
            crosses = any(funding_from.timestamp()*1000 <= e["fundingTime"] <= closed.timestamp()*1000
                          for e in events)
            before_funding = None
            if accrual or crosses:
                if (pair not in verified_funding_pairs or row["is_open"]
                        or row.get("exchange") != "binance"):
                    raise ValueError("funding_crossing_requires_cashflow_path")
                entry_order, = (order for order in filled if order["ft_order_side"] == entry)
                _verify_single_paper_settlement(row, entry_order, opened, closed, history, quantity)
                funded_rounds += 1
                if accrual:
                    before_funding = dict(row, funding_fees=0.0)
                    if "funding_fee_running" in row:
                        before_funding["funding_fee_running"] = 0.0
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
                extrema = min(rates), max(rates)
                profits = [_number(profit_for(dict(row), rate).profit_abs) for rate in extrema]
                if before_funding is not None:
                    without = [_number(profit_for(dict(before_funding), rate).profit_abs) for rate in extrema]
                    if any(not math.isclose(after - before, accrual, rel_tol=0, abs_tol=1e-8)
                           for after, before in zip(profits, without)):
                        raise ValueError("paper_funding_profit_callback_mismatch")
                    # Cover both native rounding and the exact cash adjustment.
                    profits.extend(without + [after - accrual for after in profits])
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
            funding_scope=("VERIFIED_SINGLE_SETTLEMENT_CLOSED_ROUND_ENVELOPE" if funded_rounds
                           else "NO_SETTLEMENT_WITHIN_ANY_SUPPORTED_ROUND"),
            funded_rounds=funded_rounds,price_scope="FULL_1m_HIGH_LOW_ENVELOPE")
    except (KeyError,TypeError,ValueError,AttributeError,OverflowError) as error:
        result["reason"]=str(error)
    return result
